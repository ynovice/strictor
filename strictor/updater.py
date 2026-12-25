"""GitHub Releases lookup, verified download and staging for desktop updates."""
from __future__ import annotations

import hashlib
import os
import re
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Callable

from . import __version__

# Optional Ed25519 public key (32 bytes hex) embedded at build time. When set,
# SHA256SUMS.txt must have a valid detached signature asset SHA256SUMS.txt.sig.
RELEASE_PUBLIC_KEY_HEX = ""

USER_AGENT = "Strictor-Updater/1.0"
DOWNLOAD_CHUNK = 1024 * 1024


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


GITHUB_BASE = "https://github.com"
RELEASE_ASSET_NAMES = ("Strictor.exe", "SHA256SUMS.txt", "SHA256SUMS.txt.sig")


def _request(url: str, *, accept: str | None = None, timeout: float = 25.0) -> urllib.request.Request:
    headers = {"User-Agent": USER_AGENT}
    headers["Accept"] = accept or "*/*"
    return urllib.request.Request(url, headers=headers)


def _http_get(url: str, timeout: float = 25.0) -> bytes:
    try:
        with urllib.request.urlopen(_request(url, timeout=timeout), timeout=timeout) as resp:
            return resp.read()
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise UpdateError(f"Релиз не найден (HTTP 404): {url}") from exc
        if exc.code == 403:
            raise UpdateError("GitHub ограничил запросы (HTTP 403). Попробуйте позже.") from exc
        raise UpdateError(f"GitHub вернул ошибку HTTP {exc.code}.") from exc
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"Нет соединения с GitHub: {exc}") from exc


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401, ANN001
        return None


def _release_tag_from_location(location: str, repo: str) -> str:
    path = urllib.parse.urlparse(location).path
    prefix = f"/{repo.strip('/')}/releases/tag/"
    if prefix not in path:
        raise UpdateError("На GitHub пока нет опубликованных релизов.")
    tag = urllib.parse.unquote(path.split(prefix, 1)[1].split("/", 1)[0]).strip()
    if not tag or not re.search(r"\d+(?:\.\d+)+", tag):
        raise UpdateError("GitHub вернул некорректный тег релиза.")
    return tag


def fetch_latest_release(repo: str, *, github_base: str = GITHUB_BASE, timeout: float = 25.0) -> dict[str, Any]:
    """Resolve the latest GitHub Release via the public web redirect.

    Uses ``GET https://github.com/<repo>/releases/latest`` and reads the tag
    from the ``Location`` header instead of calling ``api.github.com``, so
    updates do not depend on the 60 requests/hour unauthenticated API quota.
    """
    if not repo or "/" not in repo or "your-github-username" in repo:
        raise UpdateError("В конфигурации не указан GitHub-репозиторий обновлений ([updates] repo).")
    base = github_base.rstrip("/")
    repo = repo.strip("/")
    # Unique query bypasses GitHub CDN caching of the redirect target.
    url = f"{base}/{repo}/releases/latest?ts={int(time.time() * 1000)}"
    opener = urllib.request.build_opener(_NoRedirect())
    location = ""
    try:
        with opener.open(_request(url, accept="text/html", timeout=timeout), timeout=timeout) as resp:
            location = resp.headers.get("Location") or resp.geturl() or ""
    except urllib.error.HTTPError as exc:
        if exc.code in (301, 302, 303, 307, 308):
            location = exc.headers.get("Location") or ""
        elif exc.code == 404:
            raise UpdateError("Репозиторий обновлений не найден (HTTP 404).") from exc
        elif exc.code == 403:
            raise UpdateError("GitHub ограничил запросы (HTTP 403). Попробуйте позже.") from exc
        else:
            raise UpdateError(f"GitHub вернул ошибку HTTP {exc.code}.") from exc
    except UpdateError:
        raise
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"Нет соединения с GitHub: {exc}") from exc
    tag = _release_tag_from_location(location, repo)
    download_base = f"{base}/{repo}/releases/download/{urllib.parse.quote(tag, safe='')}"
    assets = [
        {"name": name, "browser_download_url": f"{download_base}/{name}"}
        for name in RELEASE_ASSET_NAMES
    ]
    return {
        "tag_name": tag,
        "html_url": f"{base}/{repo}/releases/tag/{urllib.parse.quote(tag, safe='')}",
        "assets": assets,
        "body": "",
        "published_at": "",
    }


def release_version(release: dict[str, Any]) -> str:
    return str(release.get("tag_name") or release.get("name") or "").strip().lstrip("vV")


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
    except Exception:  # noqa: BLE001
        return False


def pick_assets(release: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None, dict[str, Any] | None]:
    assets = release.get("assets") or []
    exe = next((a for a in assets if str(a.get("name", "")).lower() == "strictor.exe"), None)
    if exe is None:
        exe = next((a for a in assets if str(a.get("name", "")).lower().endswith(".exe")), None)
    sums = next((a for a in assets if str(a.get("name", "")).lower() == "sha256sums.txt"), None)
    sig = next((a for a in assets if str(a.get("name", "")).lower() in ("sha256sums.txt.sig", "sha256sums.sig")), None)
    return exe, sums, sig


def _asset_url(asset: dict[str, Any]) -> str:
    return str(asset.get("browser_download_url") or asset.get("url") or "").strip()


def _download_file(url: str, dest: Path, *, timeout: float = 120.0,
                   progress: Callable[[int, int | None], None] | None = None) -> int:
    if not url:
        raise UpdateError("В релизе нет ссылки на файл обновления.")
    try:
        req = _request(url, accept="application/octet-stream", timeout=timeout)
        with urllib.request.urlopen(req, timeout=timeout) as resp, dest.open("wb") as fh:
            total_raw = resp.headers.get("Content-Length") if resp.headers else None
            total = int(total_raw) if total_raw and str(total_raw).isdigit() else None
            written = 0
            while True:
                chunk = resp.read(DOWNLOAD_CHUNK)
                if not chunk:
                    break
                fh.write(chunk)
                written += len(chunk)
                if progress is not None:
                    progress(written, total)
        return written
    except UpdateError:
        raise
    except urllib.error.HTTPError as exc:
        raise UpdateError(f"Не удалось скачать обновление (HTTP {exc.code}).") from exc
    except Exception as exc:  # noqa: BLE001
        raise UpdateError(f"Не удалось скачать обновление: {exc}") from exc


def download_release_exe(
    repo: str,
    release: dict[str, Any],
    *,
    dest_dir: str | os.PathLike[str] | None = None,
    timeout: float = 120.0,
    progress: Callable[[int, int | None], None] | None = None,
    github_base: str = GITHUB_BASE,
) -> dict[str, Any]:
    """Download and verify Strictor.exe from a GitHub release.

    Returns metadata including the absolute ``exe_path``.  The file is verified
    against SHA256SUMS.txt (and, when RELEASE_PUBLIC_KEY_HEX is configured, its
    Ed25519 signature) before it is returned; on any failure the downloaded
    file is removed.
    """
    exe_asset, sums_asset, sig_asset = pick_assets(release)
    if exe_asset is None or not _asset_url(exe_asset):
        raise UpdateError("В релизе нет файла Strictor.exe.")
    if sums_asset is None or not _asset_url(sums_asset):
        raise UpdateError("В релизе нет SHA256SUMS.txt — не удаётся проверить целостность обновления.")
    exe_name = str(exe_asset.get("name") or "Strictor.exe")
    sums_bytes = _http_get(_asset_url(sums_asset), timeout=min(timeout, 30.0))
    checksums = parse_checksums(sums_bytes.decode("utf-8", "replace"))
    expected = checksums.get(exe_name.lower()) or checksums.get("strictor.exe")
    if not expected:
        raise UpdateError(f"В SHA256SUMS.txt нет хеша для {exe_name}.")
    signature_verified = False
    if RELEASE_PUBLIC_KEY_HEX:
        if sig_asset is None or not _asset_url(sig_asset):
            raise UpdateError("В релизе нет подписи SHA256SUMS.txt.sig.")
        signature = _http_get(_asset_url(sig_asset), timeout=min(timeout, 30.0))
        if not verify_ed25519(sums_bytes, signature, RELEASE_PUBLIC_KEY_HEX):
            raise UpdateError("Подпись обновления недействительна. Установка отменена.")
        signature_verified = True

    stage_dir = Path(dest_dir) if dest_dir is not None else Path(tempfile.mkdtemp(prefix="strictor-update-"))
    created_dir = dest_dir is None
    try:
        stage_dir.mkdir(parents=True, exist_ok=True)
        dest = stage_dir / "Strictor.exe"
        _download_file(_asset_url(exe_asset), dest, timeout=timeout, progress=progress)
        digest = hashlib.sha256()
        with dest.open("rb") as fh:
            for chunk in iter(lambda: fh.read(DOWNLOAD_CHUNK), b""):
                digest.update(chunk)
        actual = digest.hexdigest().lower()
        if actual != expected.lower():
            raise UpdateError("Контрольная сумма обновления не совпала. Скачивание отменено.")
        with dest.open("rb") as fh:
            magic = fh.read(2)
        if magic != b"MZ":
            raise UpdateError("Скачанный файл не является исполняемым файлом Windows.")
        size = dest.stat().st_size
        if size < 1024 * 1024:
            raise UpdateError("Скачанный файл обновления повреждён или слишком мал.")
        version = release_version(release)
        return {
            "ok": True,
            "repo": repo,
            "version": version,
            "tag": str(release.get("tag_name") or ""),
            "exe_path": str(dest.resolve()),
            "asset_name": exe_name,
            "sha256": actual,
            "size": size,
            "signature_verified": signature_verified,
            "release_url": str(release.get("html_url") or ""),
            "published_at": str(release.get("published_at") or ""),
            "body": str(release.get("body") or "")[:1200],
            "github_base": github_base,
        }
    except Exception:
        try:
            if created_dir:
                import shutil

                shutil.rmtree(stage_dir, ignore_errors=True)
            else:
                candidate = stage_dir / "Strictor.exe"
                if candidate.exists():
                    candidate.unlink()
        except Exception:  # noqa: BLE001
            pass
        raise


def format_size(num: int) -> str:
    value = float(max(0, int(num)))
    for unit in ("Б", "КБ", "МБ", "ГБ"):
        if value < 1024 or unit == "ГБ":
            return f"{value:.1f} {unit}" if unit != "Б" else f"{int(value)} {unit}"
        value /= 1024.0
    return f"{value:.1f} ГБ"
