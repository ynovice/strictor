import builtins
import hashlib

import pytest

from stoic_overseer import cli, confirm as confirm_mod, installer, updater
from stoic_overseer.config import default_config, dump_toml, parse_toml, validate_config
from stoic_overseer.core import CoreService
from stoic_overseer.store import StateStore, default_policy, default_runtime


def setup_dir(tmp_path, *, mode="demo"):
    store = StateStore(tmp_path)
    store.save_setup(default_config(), default_policy([]), {"mode": mode, "enabled": True, "created_at": ""}, "sk-test")
    return store


# --------------------------------------------------------------------------- updater


def test_version_compare_and_checksum_parse():
    assert updater.is_newer("1.2.0", "1.0.0")
    assert updater.is_newer("v1.10.0", "1.9.9")
    assert not updater.is_newer("1.0.0", "1.0.0")
    assert not updater.is_newer("0.9.9", "1.0.0")
    parsed = updater.parse_checksums("aa" * 32 + "  overseer.exe\n" + "bb" * 32 + " *SHA256SUMS.txt\n")
    assert parsed["overseer.exe"] == "aa" * 32 and parsed["sha256sums.txt"] == "bb" * 32


def test_ed25519_signature_verification():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    data = b"deadbeef  overseer.exe\n"
    sig = priv.sign(data)
    assert updater.verify_ed25519(data, sig, pub) is True
    assert updater.verify_ed25519(data + b"x", sig, pub) is False
    assert updater.verify_ed25519(data, sig, "") is True  # not configured


def _release(version="9.9.9", with_sig=False):
    assets = [
        {"name": "overseer.exe", "browser_download_url": "https://example.test/overseer.exe", "size": 2048},
        {"name": "SHA256SUMS.txt", "browser_download_url": "https://example.test/SHA256SUMS.txt", "size": 80},
    ]
    if with_sig:
        assets.append({"name": "SHA256SUMS.txt.sig", "browser_download_url": "https://example.test/SHA256SUMS.txt.sig", "size": 64})
    return {"tag_name": "v" + version, "published_at": "2027-01-02T00:00:00Z", "body": "- новое правило\n- исправления", "assets": assets}


def test_update_no_update(tmp_path, monkeypatch, capsys):
    setup_dir(tmp_path)
    monkeypatch.setattr(updater, "fetch_latest_release", lambda repo, **kw: _release("0.1.0"))
    assert updater.run_update_cli(tmp_path) == 0
    out = capsys.readouterr().out
    assert "Установлена последняя версия" in out


def test_update_check_only_shows_notes(tmp_path, monkeypatch, capsys):
    setup_dir(tmp_path)
    called = []
    monkeypatch.setattr(updater, "fetch_latest_release", lambda repo, **kw: _release("9.9.9"))
    monkeypatch.setattr(updater, "_http_get", lambda *a, **kw: called.append(1))
    assert updater.run_update_cli(tmp_path, check_only=True) == 0
    out = capsys.readouterr().out
    assert "Доступна новая версия: 9.9.9" in out and "новое правило" in out and "Файл: overseer.exe" in out
    assert called == []


def test_update_download_verifies_sha_and_cancels(tmp_path, monkeypatch, capsys):
    store = setup_dir(tmp_path)
    exe_bytes = b"NEW-OVERSEER-EXE-CONTENT"
    sums = hashlib.sha256(exe_bytes).hexdigest() + "  overseer.exe\n"
    monkeypatch.setattr(updater, "fetch_latest_release", lambda repo, **kw: _release("9.9.9"))
    monkeypatch.setattr(updater, "_http_get", lambda url, **kw: sums.encode() if "SHA256SUMS" in url else exe_bytes)
    # cancel confirmation -> nothing downloaded
    monkeypatch.setattr(updater, "quote_confirm_local", lambda *a, **kw: False)
    assert updater.run_update_cli(tmp_path) == 1
    out = capsys.readouterr().out
    assert "Обновление отменено" in out
    # confirm -> checksum verified; non-frozen mode prints path
    monkeypatch.setattr(updater, "quote_confirm_local", lambda *a, **kw: True)
    assert updater.run_update_cli(tmp_path) == 0
    out = capsys.readouterr().out
    assert "Проверка SHA-256... OK" in out and "Автоустановка доступна только в exe-сборке" in out
    # mismatch -> rejected
    monkeypatch.setattr(updater, "_http_get", lambda url, **kw: sums.replace("  overseer", "  other").encode() if "SHA256SUMS" in url else exe_bytes)
    # make the checksum still present but wrong for overseer.exe
    wrong = "0" * 64 + "  overseer.exe\n"
    monkeypatch.setattr(updater, "_http_get", lambda url, **kw: wrong.encode() if "SHA256SUMS" in url else exe_bytes)
    assert updater.run_update_cli(tmp_path) == 1
    out = capsys.readouterr().out
    assert "НЕ ПРОЙДЕНА" in out


def test_update_ed25519_required_when_key_configured(tmp_path, monkeypatch, capsys):
    setup_dir(tmp_path)
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat

    priv = Ed25519PrivateKey.generate()
    pub = priv.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw).hex()
    exe_bytes = b"EXE"
    sums = (hashlib.sha256(exe_bytes).hexdigest() + "  overseer.exe\n").encode()
    bad_sig = b"0" * 64
    monkeypatch.setattr(updater, "RELEASE_PUBLIC_KEY_HEX", pub)
    monkeypatch.setattr(updater, "fetch_latest_release", lambda repo, **kw: _release("9.9.9", with_sig=True))
    monkeypatch.setattr(updater, "_http_get", lambda url, **kw: bad_sig if url.endswith(".sig") else (sums if "SHA256SUMS.txt" in url else exe_bytes))
    monkeypatch.setattr(updater, "quote_confirm_local", lambda *a, **kw: True)
    assert updater.run_update_cli(tmp_path) == 1
    assert "подписи релиза НЕ ПРОЙДЕНА" in capsys.readouterr().out
    # valid signature passes
    good_sig = priv.sign(sums)
    monkeypatch.setattr(updater, "_http_get", lambda url, **kw: good_sig if url.endswith(".sig") else (sums if "SHA256SUMS.txt" in url else exe_bytes))
    assert updater.run_update_cli(tmp_path) == 0
    assert "Проверка подписи релиза... OK" in capsys.readouterr().out


def test_installer_helpers_content(tmp_path):
    exe = tmp_path / "overseer.exe"
    data = tmp_path / "data"
    vbs = installer.vbs_content(exe, data)
    assert "_agent" in vbs and str(exe) in vbs and str(data) in vbs
    assert installer.shim_content(exe).startswith("@echo off")
    assert "overseer.exe" in installer.shim_content(exe)


# --------------------------------------------------------------------------- reconfigure


def _use_service(monkeypatch, tmp_path, mode="demo"):
    setup_dir(tmp_path, mode=mode)
    svc = CoreService(tmp_path)
    monkeypatch.setattr(cli, "_make_client", lambda _d: svc)
    return svc


def _edit_with(monkeypatch, transform):
    def fake_editor(path):
        text = path.read_text(encoding="utf-8")
        path.write_text(transform(text), encoding="utf-8")
    monkeypatch.setattr(cli, "_edit_in_editor", fake_editor)


def test_reconfigure_demo_applies_immediately_and_warns(tmp_path, monkeypatch, capsys):
    _use_service(monkeypatch, tmp_path, mode="demo")
    # tightening: poll 0.7 -> 0.5
    _edit_with(monkeypatch, lambda t: t.replace("poll_interval_seconds = 0.7", "poll_interval_seconds = 0.5"))
    assert cli._do_reconfigure(tmp_path) == 0
    out = capsys.readouterr().out
    assert "Проверка изменений... OK" in out and "[ужесточение]" in out
    assert "Применено сразу (демо-режим)" in out and "без паузы" in out
    st = StateStore(tmp_path); st.load(); assert st.get_state().config["monitor"]["poll_interval_seconds"] == 0.5
    # relaxation in demo: poll 0.5 -> 1.0 (still demo) applies immediately, warns about 24h
    _edit_with(monkeypatch, lambda t: t.replace("poll_interval_seconds = 0.5", "poll_interval_seconds = 1.0"))
    assert cli._do_reconfigure(tmp_path) == 0
    out = capsys.readouterr().out
    assert "[послабление]" in out and "Применено сразу (демо-режим)" in out and "охлаждения 24 ч" in out
    st = StateStore(tmp_path); st.load(); assert st.get_state().config["monitor"]["poll_interval_seconds"] == 1.0
    assert st.get_state().pending is None


def test_reconfigure_strict_relaxation_pending_and_tightening_quote(tmp_path, monkeypatch, capsys):
    _use_service(monkeypatch, tmp_path, mode="strict")
    # relaxation: poll 0.7 -> 1.0 => pending, no quote prompt
    _edit_with(monkeypatch, lambda t: t.replace("poll_interval_seconds = 0.7", "poll_interval_seconds = 1.0"))
    asked = []
    monkeypatch.setattr(confirm_mod, "quote_confirm_local", lambda *a, **kw: asked.append(1) or True)
    assert cli._do_reconfigure(tmp_path) == 0
    out = capsys.readouterr().out
    assert "[послабление]" in out and "отложено" in out and "Текущая конфигурация не изменена" in out
    assert asked == []
    st = StateStore(tmp_path); st.load(); s = st.get_state()
    assert s.config["monitor"]["poll_interval_seconds"] == 0.7 and s.pending is not None
    assert s.pending["cooldown_hours"] == 24.0
    # while pending, reconfigure is refused
    assert cli._do_reconfigure(tmp_path) == 1
    assert "Есть отложенное изменение" in capsys.readouterr().out
    # cancel pending, then a pure tightening requires quote and applies immediately
    s.pending = None
    st.set_state(s)
    _edit_with(monkeypatch, lambda t: t.replace("poll_interval_seconds = 0.7", "poll_interval_seconds = 0.5"))
    assert cli._do_reconfigure(tmp_path) == 0
    out = capsys.readouterr().out
    assert "Пауза охлаждения не требуется" in out and "Изменения применены" in out and asked == [1]
    st = StateStore(tmp_path); st.load(); assert st.get_state().config["monitor"]["poll_interval_seconds"] == 0.5


def test_reconfigure_fixed_key_and_validation_errors(tmp_path, monkeypatch, capsys):
    _use_service(monkeypatch, tmp_path, mode="strict")
    # fixed key
    _edit_with(monkeypatch, lambda t: t.replace('base_url = "https://api.deepseek.com"', 'base_url = "https://other.example"'))
    assert cli._do_reconfigure(tmp_path) == 1
    out = capsys.readouterr().out
    assert "зафиксирован" in out and "не применены" in out
    st = StateStore(tmp_path); st.load(); assert st.get_state().config["api"]["base_url"] == "https://api.deepseek.com"
    # invalid value: prompts to re-edit; answer n -> not applied
    _edit_with(monkeypatch, lambda t: t.replace("lock_seconds = 5", "lock_seconds = 999"))
    monkeypatch.setattr(builtins, "input", lambda _p="": "n")
    assert cli._do_reconfigure(tmp_path) == 1
    out = capsys.readouterr().out
    assert "ОШИБКА" in out and "Изменения не применены" in out
    st = StateStore(tmp_path); st.load(); assert st.get_state().config["overlay"]["lock_seconds"] == 5


def test_reconfigure_no_changes(tmp_path, monkeypatch, capsys):
    _use_service(monkeypatch, tmp_path, mode="demo")
    _edit_with(monkeypatch, lambda t: t)
    assert cli._do_reconfigure(tmp_path) == 0
    assert "Изменений нет" in capsys.readouterr().out


def test_reconfigure_cooldown_decrease_uses_old_cooldown(tmp_path, monkeypatch, capsys):
    _use_service(monkeypatch, tmp_path, mode="strict")
    _edit_with(monkeypatch, lambda t: t.replace("\nrelax_hours = 24\n", "\nrelax_hours = 3\n"))
    assert cli._do_reconfigure(tmp_path) == 0
    out = capsys.readouterr().out
    assert "[послабление]" in out and "24 ч" in out
    st = StateStore(tmp_path); st.load(); s = st.get_state()
    assert s.config["cooldowns"]["relax_hours"] == 24 and s.pending["cooldown_hours"] == 24.0
    assert s.pending["ops"] == [{"op": "set_config", "key": "cooldowns.relax_hours", "value": 3}]


# --------------------------------------------------------------------------- double-click launcher


def test_launcher_first_run_offers_install(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(installer, "run_install", lambda *a, **kw: calls.append((a, kw)) or 0)
    monkeypatch.setattr(builtins, "input", lambda _p="": "")
    assert cli.cmd_launcher(tmp_path) == 0
    out = capsys.readouterr().out
    assert "ещё не установлен" in out
    assert len(calls) == 1


def test_launcher_first_run_decline(tmp_path, monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(installer, "run_install", lambda *a, **kw: calls.append(1) or 0)
    monkeypatch.setattr(builtins, "input", lambda _p="": "n")
    assert cli.cmd_launcher(tmp_path) == 0
    out = capsys.readouterr().out
    assert "Установка отменена" in out and calls == []


def test_launcher_configured_not_installed_offers_update(tmp_path, monkeypatch, capsys):
    setup_dir(tmp_path, mode="strict")
    calls = []
    monkeypatch.setattr(installer, "run_install", lambda *a, **kw: calls.append((a, kw)) or 0)

    class FakeInstallDir:
        def __truediv__(self, other):
            return tmp_path / "no-such-install-dir" / other

    monkeypatch.setattr(installer, "default_install_dir", lambda: FakeInstallDir())
    monkeypatch.setattr(builtins, "input", lambda _p="": "y")
    assert cli.cmd_launcher(tmp_path) == 0
    out = capsys.readouterr().out
    assert "Установленная версия в Program Files" in out and "Версия этого файла" in out
    assert len(calls) == 1


def test_launcher_installed_copy_shows_status(tmp_path, monkeypatch, capsys):
    store = setup_dir(tmp_path, mode="demo")
    install_dir = tmp_path / "fake-install"
    install_dir.mkdir()
    installed_exe = install_dir / "overseer.exe"
    installed_exe.write_bytes(b"stub")
    monkeypatch.setattr(cli.sys, "executable", str(installed_exe))
    monkeypatch.setattr(installer, "default_install_dir", lambda: install_dir)
    calls = []
    monkeypatch.setattr(installer, "run_install", lambda *a, **kw: calls.append(1) or 0)
    monkeypatch.setattr(cli, "_fetch_balance", lambda _conn: {"balances": [{"currency": "CNY", "total_balance": "30.60"}]})
    assert cli.cmd_launcher(tmp_path) == 0
    out = capsys.readouterr().out
    assert "State: on." in out and "API balance: 30.60 CNY." in out
    assert "Для управления откройте терминал" in out and calls == []
