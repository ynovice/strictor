"""Self-update from GitHub Releases (`overseer update`)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any, Callable

from . import __version__
from .confirm import quote_confirm_local
from .core import load_state_snapshot
from .installer import apply_exe_update, default_install_dir, default_prod_data_dir
from .sysops import run_as_admin

# Optional Ed25519 public key (32 bytes hex) embedded at build time. When set,
# SHA256SUMS.txt must have a valid detached signature asset SHA256SUMS.txt.sig.
RELEASE_PUBLIC_KEY_HEX = ""

USER_AGENT = "StoicOverseer-Updater/1.0"


class UpdateError(Exception):
    pass


def parse_version(text: str) -> tuple[int, ...]:
    m = re.search(r"(\d+(?:\.\d+)+)", (text or "").strip())
    if not m:
        raise UpdateError(f"Не удалось разобрать версию: {text!r}")
    return tuple(int(x) for x in m.group(1).split("."))


def is_newer(latest: str, current: str = __version__) -> bool:
    a, b = list(parse_version(latest)), list(parse_version(current))
    n = max(len(a), len(b))
    a += [0] * (n - len(a))
    b += [0] * (n - len(b))
    return tuple(a) > tuple(b)


def _http_get(url: str, timeout: float = 25.0) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/vnd.github+json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError(f"Релиз не найден (HTTP 404): {url}") from exc
        if exc.code == 403:
            raise UpdateError("GitHub API ограничил запросы (HTTP 403). Попробуйте позже.") from exc
        raise UpdateError(f"GitHub вернул ошибку HTTP {exc.code}.") from exc
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"Нет соединения с GitHub: {exc}") from exc


def fetch_latest_release(repo: str, *, api_base: str = "https://api.github.com", timeout: float = 25.0) -> dict[str, Any]:
    if not repo or "/" not in repo or "your-github-username" in repo:
        raise UpdateError("В конфигурации не указан GitHub-репозиторий обновлений ([updates] repo).")
    url = f"{api_base.rstrip('/')}/repos/{repo}/releases/latest"
    raw = _http_get(url, timeout=timeout)
    try:
        data = json.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise UpdateError("GitHub вернул некорректный ответ.") from exc
    if not isinstance(data, dict) or "tag_name" not in data:
        raise UpdateError("В ответе GitHub нет данных о релизе.")
    return data


def parse_checksums(text: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in text.splitlines():
        m = re.match(r"^\s*([0-9a-fA-F]{64})\s+\*?(.+?)\s*$", line)
        if m:
            out[m.group(2).strip().lower()] = m.group(1).lower()
    return out


def verify_ed25519(data: bytes, signature: bytes, public_key_hex: str) -> bool:
    if not public_key_hex:
        return True
    try:
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey

        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key_hex.strip()))
        key.verify(signature, data)
        return True
    except Exception:
        return False


def pick_assets(release: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    assets = release.get("assets") or []
    exe = next((a for a in assets if str(a.get("name", "")).lower() == "overseer.exe"), None)
    if exe is None:
        exe = next((a for a in assets if str(a.get("name", "")).lower().endswith(".exe")), None)
    sums = next((a for a in assets if str(a.get("name", "")).lower() == "sha256sums.txt"), None)
    sig = next((a for a in assets if str(a.get("name", "")).lower() in ("sha256sums.txt.sig", "sha256sums.sig")), None)
    return exe, sums, sig


def run_update_cli(
    data_dir: Path,
    *,
    check_only: bool = False,
    input_fn: Callable[[str], str] = input,
    print_fn: Callable[[str], None] = print,
    api_base: str = "https://api.github.com",
) -> int:
    try:
        cfg = load_state_snapshot(data_dir).config
    except Exception as exc:  # noqa: BLE001
        if getattr(exc, "code", None) == "not_configured":
            print_fn("Stoic Overseer не настроен. Сначала выполните overseer install / setup.")
        else:
            print_fn(f"Ошибка конфигурации: {exc}")
        return 1
    repo = cfg.get("updates", {}).get("repo", "")
    print_fn(f"Проверка обновлений GitHub ({repo})...")
    try:
        rel = fetch_latest_release(repo, api_base=api_base)
    except UpdateError as exc:
        print_fn(f"Не удалось проверить обновления: {exc}")
        print_fn("Установленная версия не изменена.")
        return 1
    tag = str(rel.get("tag_name") or "")
    try:
        latest = tag.lstrip("vV")
        parse_version(latest)
    except UpdateError as exc:
        print_fn(str(exc))
        return 1
    print_fn(f"Установлена версия: {__version__}")
    if not is_newer(latest, __version__):
        print_fn(f"Установлена последняя версия {__version__}. Обновление не требуется.")
        return 0
    published = str(rel.get("published_at") or "")[:10]
    body = (str(rel.get("body") or "").strip() or "(описание не указано)")
    if len(body) > 1800:
        body = body[:1800].rstrip() + "…"
    exe_asset, sums_asset, sig_asset = pick_assets(rel)
    print_fn(f"Доступна новая версия: {latest}" + (f" ({published})" if published else ""))
    print_fn("")
    print_fn("Что нового:")
    for line in body.splitlines():
        print_fn("  " + line)
    print_fn("")
    if exe_asset is None or sums_asset is None:
        print_fn("В релизе отсутствуют необходимые файлы (overseer.exe / SHA256SUMS.txt).")
        return 1
    if RELEASE_PUBLIC_KEY_HEX and sig_asset is None:
        print_fn("В релизе отсутствует подпись SHA256SUMS.txt.sig, а в программе задан публичный ключ. Обновление отклонено.")
        return 1
    print_fn(f"Файл: {exe_asset.get('name')} ({int(exe_asset.get('size') or 0) / 1048576.0:.1f} МБ)")
    if check_only:
        return 0
    if not quote_confirm_local("Для установки обновления перепечатайте цитату:", cfg, input_fn=input_fn, print_fn=print_fn):
        print_fn("Обновление отменено. Установленная версия не изменена.")
        return 1
    tmp_dir = Path(tempfile.gettempdir()) / f"stoic-overseer-update-{os.getpid()}"
    tmp_dir.mkdir(parents=True, exist_ok=True)
    try:
        print_fn("Скачивание SHA256SUMS.txt...")
        sums_bytes = _http_get(str(sums_asset["browser_download_url"]))
        if RELEASE_PUBLIC_KEY_HEX:
            sig_bytes = _http_get(str(sig_asset["browser_download_url"]))
            if not verify_ed25519(sums_bytes, sig_bytes, RELEASE_PUBLIC_KEY_HEX):
                print_fn("Проверка подписи релиза НЕ ПРОЙДЕНА. Обновление отклонено.")
                return 1
            print_fn("Проверка подписи релиза... OK")
        checks = parse_checksums(sums_bytes.decode("utf-8", "replace"))
        asset_name = str(exe_asset["name"])
        expected = checks.get(asset_name.lower()) or checks.get("overseer.exe")
        if not expected:
            print_fn("В SHA256SUMS.txt нет хэша для overseer.exe. Обновление отклонено.")
            return 1
        print_fn(f"Скачивание {asset_name}...")
        exe_bytes = _http_get(str(exe_asset["browser_download_url"]), timeout=120.0)
        actual = hashlib.sha256(exe_bytes).hexdigest()
        if actual.lower() != expected.lower():
            print_fn("Проверка SHA-256 НЕ ПРОЙДЕНА. Обновление отклонено.")
            return 1
        print_fn("Проверка SHA-256... OK")
        downloaded = tmp_dir / "overseer.exe"
        downloaded.write_bytes(exe_bytes)
    except UpdateError as exc:
        print_fn(f"Ошибка загрузки: {exc}")
        print_fn("Установленная версия не изменена.")
        return 1

    if not getattr(sys, "frozen", False):
        print_fn("Автоустановка доступна только в exe-сборке. Скачанный файл проверен и сохранён:")
        print_fn(f"  {downloaded}")
        print_fn("Запустите его вручную: overseer.exe install")
        return 0
    print_fn("Запрашиваю права администратора (UAC) и запускаю установщик обновления...")
    data_arg = data_dir if data_dir else default_prod_data_dir()
    inst_arg = default_install_dir()
    params = f'--data-dir "{data_arg}" _apply-update --install-dir "{inst_arg}" --elevated'
    if not run_as_admin(str(downloaded), params):
        print_fn("Повышение прав отклонено. Обновление отменено, установленная версия не изменена.")
        return 1
    print_fn("Установщик обновления запущен в отдельном окне. Дождитесь завершения и проверьте: overseer --version")
    return 0
