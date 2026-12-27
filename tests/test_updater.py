import hashlib
import json
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

from strictor import updater
from strictor.core.config import DEFAULT_UPDATE_REPO, default_config
from strictor.core.models import default_policy, default_runtime
from strictor.store import StateStore
from strictor.gui import installer
from strictor.updater import UpdateError, download_release_exe, is_newer, parse_checksums, release_version


PAYLOAD = b"MZ" + (b"strictor-new-version" * 60000)  # > 1 MiB and looks like a PE

class AssetServer:
    def __init__(self):
        self.files: dict[str, bytes] = {}
        self.hits: dict[str, int] = {}
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.hits[self.path] = outer.hits.get(self.path, 0) + 1
                data = outer.files.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def release(self, payload: bytes = PAYLOAD, *, include_sums: bool = True, checksum_payload: bytes | None = None,
                include_sig: bool = False, signature: bytes | None = None) -> dict:
        self.files["/Strictor.exe"] = payload
        assets = [{"name": "Strictor.exe", "browser_download_url": self.base + "/Strictor.exe", "size": len(payload)}]
        if include_sums:
            digest = hashlib.sha256(checksum_payload if checksum_payload is not None else payload).hexdigest()
            self.files["/SHA256SUMS.txt"] = f"{digest}  Strictor.exe\n".encode()
            assets.append({"name": "SHA256SUMS.txt", "browser_download_url": self.base + "/SHA256SUMS.txt"})
        if include_sig and signature is not None:
            self.files["/SHA256SUMS.txt.sig"] = signature
            assets.append({"name": "SHA256SUMS.txt.sig", "browser_download_url": self.base + "/SHA256SUMS.txt.sig"})
        return {"tag_name": "v9.9.9", "html_url": "https://github.com/example/strictor/releases/tag/v9.9.9", "assets": assets, "body": "notes"}

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


@pytest.fixture
def asset_server():
    srv = AssetServer()
    try:
        yield srv
    finally:
        srv.stop()


def test_version_helpers_and_checksum_parser():
    assert is_newer("1.0.1", "1.0.0") and not is_newer("1.0.0", "1.0.0")
    assert is_newer("v2.0", "1.9.9")
    assert release_version({"tag_name": "v1.2.3"}) == "1.2.3"
    assert parse_checksums("ABC" * 21 + "  Strictor.exe\n") == {}
    line = hashlib.sha256(b"x").hexdigest() + " *Strictor.exe\n"
    assert parse_checksums(line) == {"strictor.exe": hashlib.sha256(b"x").hexdigest()}


def test_download_release_exe_verifies_checksum_and_cleans_stage(tmp_path, asset_server):
    rel = asset_server.release()
    seen = []
    out = download_release_exe("ynovice/strictor", rel, dest_dir=tmp_path, progress=lambda w, t: seen.append((w, t)))
    dest = Path(out["exe_path"])
    assert dest.is_file() and dest.read_bytes() == PAYLOAD
    assert out["version"] == "9.9.9" and out["sha256"] == hashlib.sha256(PAYLOAD).hexdigest()
    assert out["signature_verified"] is False
    assert seen and seen[-1][0] == len(PAYLOAD)


def test_download_release_exe_rejects_bad_checksum_and_removes_file(tmp_path, asset_server):
    rel = asset_server.release(checksum_payload=b"some-other-file")
    with pytest.raises(UpdateError, match="Контрольная сумма"):
        download_release_exe("ynovice/strictor", rel, dest_dir=tmp_path)
    assert not (tmp_path / "Strictor.exe").exists()


def test_download_release_exe_requires_sums_asset(tmp_path, asset_server):
    rel = asset_server.release(include_sums=False)
    with pytest.raises(UpdateError, match="SHA256SUMS"):
        download_release_exe("ynovice/strictor", rel, dest_dir=tmp_path)
    assert list(tmp_path.iterdir()) == []


def test_download_release_exe_rejects_non_pe_and_small_file(tmp_path, asset_server):
    bad = asset_server.release(payload=b"not-a-pe" + b"x" * (1024 * 1024 + 10))
    with pytest.raises(UpdateError, match="Windows"):
        download_release_exe("ynovice/strictor", bad, dest_dir=tmp_path)
    small = b"MZ" + b"tiny"
    rel_small = asset_server.release(payload=small)
    with pytest.raises(UpdateError, match="повреждён"):
        download_release_exe("ynovice/strictor", rel_small, dest_dir=tmp_path)


def test_download_release_exe_ed25519_signature_is_verified(tmp_path, asset_server, monkeypatch):
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives import serialization

    key = Ed25519PrivateKey.generate()
    pub_hex = key.public_key().public_bytes(serialization.Encoding.Raw, serialization.PublicFormat.Raw).hex()
    checksum = hashlib.sha256(PAYLOAD).hexdigest().encode()
    sums = checksum + b"  Strictor.exe\n"
    good_sig = key.sign(sums)
    monkeypatch.setattr(updater, "RELEASE_PUBLIC_KEY_HEX", pub_hex)

    rel_ok = asset_server.release(include_sig=True, signature=good_sig)
    out = download_release_exe("ynovice/strictor", rel_ok, dest_dir=tmp_path)
    assert out["signature_verified"] is True

    rel_bad = asset_server.release(include_sig=True, signature=b"\x00" * 64)
    with pytest.raises(UpdateError, match="Подпись"):
        download_release_exe("ynovice/strictor", rel_bad, dest_dir=tmp_path / "bad")
    assert not (tmp_path / "bad" / "Strictor.exe").exists()

    rel_missing = asset_server.release(include_sig=False)
    with pytest.raises(UpdateError, match="подпис"):
        download_release_exe("ynovice/strictor", rel_missing, dest_dir=tmp_path / "missing")


def test_fetch_latest_release_rejects_placeholder_repo(tmp_path):
    with pytest.raises(UpdateError):
        updater.fetch_latest_release("your-github-username/strictor")


class ReleaseWebServer:
    """Simulates github.com/<repo>/releases/latest redirect + download URLs."""

    def __init__(self):
        self.hits: list[str] = []
        self.other_paths: list[str] = []
        self.files: dict[str, bytes] = {}
        self.latest_location = "/ynovice/strictor/releases/tag/v9.9.9"
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *a):
                pass

            def do_GET(self):
                outer.hits.append(self.path)
                if self.path.split("?", 1)[0] == "/ynovice/strictor/releases/latest" and outer.latest_location:
                    self.send_response(302)
                    self.send_header("Location", outer.latest_location)
                    self.end_headers()
                    return
                if self.path.split("?", 1)[0] != "/ynovice/strictor/releases/latest":
                    outer.other_paths.append(self.path)
                data = outer.files.get(self.path)
                if data is None:
                    self.send_response(404)
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self):
        self.httpd.shutdown()
        self.httpd.server_close()


def test_fetch_latest_release_uses_public_redirect_without_api(tmp_path):
    srv = ReleaseWebServer()
    try:
        tag = "v9.9.9"
        prefix = f"/ynovice/strictor/releases/download/{tag}/"
        srv.files[prefix + "Strictor.exe"] = PAYLOAD
        srv.files[prefix + "SHA256SUMS.txt"] = (hashlib.sha256(PAYLOAD).hexdigest() + "  Strictor.exe\n").encode()
        rel = updater.fetch_latest_release("ynovice/strictor", github_base=srv.base)
        assert len(srv.hits) == 1 and srv.hits[0].startswith("/ynovice/strictor/releases/latest?ts=")
        assert srv.other_paths == []
        assert rel["tag_name"] == tag and release_version(rel) == "9.9.9"
        assert rel["html_url"] == srv.base + f"/ynovice/strictor/releases/tag/{tag}"
        assets = {a["name"]: a["browser_download_url"] for a in rel["assets"]}
        assert assets["Strictor.exe"] == srv.base + prefix + "Strictor.exe"
        assert assets["SHA256SUMS.txt"] == srv.base + prefix + "SHA256SUMS.txt"
        out = download_release_exe("ynovice/strictor", rel, dest_dir=tmp_path)
        assert Path(out["exe_path"]).read_bytes() == PAYLOAD
        assert out["version"] == "9.9.9" and out["tag"] == tag
    finally:
        srv.stop()


def test_fetch_latest_release_handles_missing_release_and_bad_location():
    srv = ReleaseWebServer()
    try:
        srv.latest_location = "/ynovice/strictor/releases"
        with pytest.raises(UpdateError, match="нет опубликованных"):
            updater.fetch_latest_release("ynovice/strictor", github_base=srv.base)
        srv.latest_location = "/ynovice/strictor/releases/tag/not-a-version"
        with pytest.raises(UpdateError, match="некорректный тег"):
            updater.fetch_latest_release("ynovice/strictor", github_base=srv.base)
        srv.latest_location = ""
        with pytest.raises(UpdateError, match="не найден"):
            updater.fetch_latest_release("ynovice/strictor", github_base=srv.base)
    finally:
        srv.stop()


def test_legacy_update_repo_is_migrated_and_resigned(tmp_path):
    cfg = default_config()
    cfg["updates"]["repo"] = "your-github-username/strictor"
    store = StateStore(tmp_path)
    store.save_setup(cfg, default_policy([]), default_runtime(), "sk-test")
    store2 = StateStore(tmp_path)
    assert store2.load() is True
    st = store2.get_state()
    assert st.config["updates"]["repo"] == DEFAULT_UPDATE_REPO == "ynovice/strictor"
    assert 'repo = "ynovice/strictor"' in store2.read_config_text()
    # The upgraded file was re-signed and loads cleanly a second time.
    store3 = StateStore(tmp_path)
    assert store3.load() is True
    assert store3.get_state().config["updates"]["repo"] == DEFAULT_UPDATE_REPO


def test_replace_installed_exe_swaps_file_and_cleans_stale_files(tmp_path):
    src = tmp_path / "download" / "Strictor.exe"
    src.parent.mkdir()
    src.write_bytes(b"NEW EXE")
    inst = tmp_path / "install"
    inst.mkdir()
    (inst / "Strictor.exe").write_bytes(b"OLD EXE")
    (inst / "old-helper.dll").write_bytes(b"stale")
    (inst / "old-dir").mkdir()
    (inst / "old-dir" / "leftover.txt").write_text("old")

    dst = installer.replace_installed_exe(src, inst)
    assert dst == (inst / "Strictor.exe").resolve()
    assert (inst / "Strictor.exe").read_bytes() == b"NEW EXE"
    assert sorted(p.name for p in inst.iterdir()) == ["Strictor.exe"]


def test_run_update_worker_replaces_exe_and_launches_new_version(tmp_path, monkeypatch):
    src = tmp_path / "download" / "Strictor.exe"
    src.parent.mkdir()
    src.write_bytes(b"NEW EXE")
    inst = tmp_path / "install"
    inst.mkdir()
    (inst / "Strictor.exe").write_bytes(b"OLD EXE")
    (inst / "stale.tmp").write_text("x")
    calls = []
    monkeypatch.setattr(installer, "_wait_for_pid_exit", lambda pid, timeout=0: calls.append(("wait", pid)))
    monkeypatch.setattr(installer, "_stop_agent", lambda data: calls.append(("stop_agent", data)))
    monkeypatch.setattr(installer, "_kill_installed_processes", lambda i, d: calls.append(("kill", i)))
    monkeypatch.setattr(installer, "autostart_enabled", lambda: True)
    monkeypatch.setattr(installer, "cleanup_update_temp_dirs", lambda keep=None: calls.append(("cleanup", keep)))
    monkeypatch.setattr(installer, "create_shortcuts", lambda autostart=True: calls.append(("shortcuts", autostart)) or {"autostart": True})
    monkeypatch.setattr(installer, "register_installed_app", lambda install=None, version=None: calls.append(("register", install)) or True)
    monkeypatch.setattr(installer, "launch_installed", lambda: calls.append(("launch", None)) or True)
    monkeypatch.setattr(installer, "_schedule_dir_delete", lambda d, delay_seconds=4: calls.append(("schedule_delete", d)))
    data = tmp_path / "data"
    data.mkdir()
    rc = installer.run_update_worker(data, inst, wait_pid=1234, source_exe=src)
    assert rc == 0
    assert (inst / "Strictor.exe").read_bytes() == b"NEW EXE"
    assert [p.name for p in inst.iterdir()] == ["Strictor.exe"]
    assert ("wait", 1234) in calls and ("stop_agent", data) in calls and ("kill", inst) in calls
    assert ("shortcuts", True) in calls and ("register", inst) in calls and ("launch", None) in calls
    # worker exits with 0 and doesn't leave extra files in install dir
    assert not any(p.name.endswith(".new") for p in inst.iterdir())


def test_run_update_worker_holds_maintenance_marker_while_restarting(tmp_path, monkeypatch):
    from strictor import guardian

    src = tmp_path / "download" / "Strictor.exe"
    src.parent.mkdir()
    src.write_bytes(b"NEW EXE")
    inst = tmp_path / "install"
    inst.mkdir()
    (inst / "Strictor.exe").write_bytes(b"OLD EXE")
    data = tmp_path / "data"
    data.mkdir()
    seen = []
    monkeypatch.setattr(installer, "_wait_for_pid_exit", lambda pid, timeout=0: seen.append(("wait", guardian.maintenance_active(data))))
    monkeypatch.setattr(installer, "_stop_agent", lambda d: seen.append(("stop_agent", guardian.maintenance_active(data))))
    monkeypatch.setattr(installer, "_kill_installed_processes", lambda i, d: seen.append(("kill", guardian.maintenance_active(data))))
    monkeypatch.setattr(installer, "autostart_enabled", lambda: True)
    monkeypatch.setattr(installer, "cleanup_update_temp_dirs", lambda keep=None: None)
    monkeypatch.setattr(installer, "create_shortcuts", lambda autostart=True: {"autostart": True})
    monkeypatch.setattr(installer, "register_installed_app", lambda install=None, version=None: True)
    monkeypatch.setattr(installer, "launch_installed", lambda: seen.append(("launch", guardian.maintenance_active(data))) or True)
    monkeypatch.setattr(installer, "_schedule_dir_delete", lambda d, delay_seconds=4: None)

    rc = installer.run_update_worker(data, inst, wait_pid=1, source_exe=src)

    assert rc == 0
    assert ("wait", True) in seen
    assert all(flag for name, flag in seen if name in ("stop_agent", "kill", "launch"))
    assert guardian.maintenance_active(data) is False


def test_run_update_worker_clears_maintenance_marker_on_failure(tmp_path, monkeypatch):
    from strictor import guardian

    src = tmp_path / "download" / "Strictor.exe"
    src.parent.mkdir()
    src.write_bytes(b"NEW EXE")
    inst = tmp_path / "install"
    inst.mkdir()
    (inst / "Strictor.exe").write_bytes(b"OLD EXE")
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(installer, "_wait_for_pid_exit", lambda pid, timeout=0: None)
    monkeypatch.setattr(installer, "_stop_agent", lambda d: None)
    monkeypatch.setattr(installer, "_kill_installed_processes", lambda i, d: None)
    monkeypatch.setattr(installer, "autostart_enabled", lambda: True)
    monkeypatch.setattr(installer, "cleanup_update_temp_dirs", lambda keep=None: None)
    monkeypatch.setattr(installer, "create_shortcuts", lambda autostart=True: {"autostart": True})
    monkeypatch.setattr(installer, "register_installed_app", lambda install=None, version=None: True)
    monkeypatch.setattr(installer, "launch_installed", lambda: False)
    monkeypatch.setattr(installer, "_schedule_dir_delete", lambda d, delay_seconds=4: None)
    monkeypatch.setattr(installer, "_message_box", lambda *a, **k: 0)

    rc = installer.run_update_worker(data, inst, wait_pid=1, source_exe=src)

    assert rc == 1
    assert guardian.maintenance_active(data) is False


def test_spawn_update_worker_launches_downloaded_exe_hidden(tmp_path, monkeypatch):
    exe = tmp_path / "Strictor.exe"
    exe.write_bytes(b"MZnew")
    captured = {}

    class FakeProc:
        pid = 4321

    def fake_popen(cmd, **kw):
        captured["cmd"] = cmd
        captured["kw"] = kw
        return FakeProc()

    monkeypatch.setattr(installer.subprocess, "Popen", fake_popen)
    data = tmp_path / "data"
    inst = tmp_path / "inst"
    pid = installer.spawn_update_worker(exe, data, wait_pid=987, install=inst)
    assert pid == 4321
    cmd = captured["cmd"]
    assert cmd[0] == str(exe.resolve())
    assert "--update-worker" in cmd and "--data-dir" in cmd and "--install-dir" in cmd
    assert cmd[cmd.index("--wait-pid") + 1] == "987"
    assert captured["kw"]["cwd"] == str(exe.resolve().parent)


def test_cleanup_update_temp_dirs_removes_stale_staging(tmp_path, monkeypatch):
    monkeypatch.setattr(installer.tempfile, "gettempdir", lambda: str(tmp_path))
    old = tmp_path / "strictor-update-old"
    keep = tmp_path / "strictor-update-keep"
    other = tmp_path / "unrelated"
    for d in (old, keep, other):
        d.mkdir()
        (d / "file.txt").write_text("x")
    installer.cleanup_update_temp_dirs(keep=keep)
    assert not old.exists() and keep.exists() and other.exists()


def test_create_shortcuts_creates_only_strictor_and_removes_legacy_uninstall(tmp_path, monkeypatch):
    folder = tmp_path / "StartMenu" / "Strictor"
    folder.mkdir(parents=True)
    inst = tmp_path / "install"
    inst.mkdir()
    exe = inst / "Strictor.exe"
    exe.write_bytes(b"MZ")
    legacy = folder / "Удалить Strictor.lnk"
    legacy.write_bytes(b"old")
    created = []
    autostart_calls = []
    monkeypatch.setattr(installer, "installed_exe", lambda: exe)
    monkeypatch.setattr(installer, "start_menu_folder", lambda: folder)
    monkeypatch.setattr(installer, "start_menu_shortcut", lambda: folder / "Strictor.lnk")
    monkeypatch.setattr(installer, "legacy_uninstall_shortcut", lambda: folder / "Удалить Strictor.lnk")
    monkeypatch.setattr(installer, "_create_shortcut", lambda lnk, *a, **k: (created.append(lnk), lnk.write_bytes(b"new")))
    monkeypatch.setattr(installer, "set_autostart", lambda enabled: autostart_calls.append(enabled) or enabled)

    res = installer.create_shortcuts(autostart=True)

    assert created == [folder / "Strictor.lnk"]
    assert [p.name for p in folder.iterdir()] == ["Strictor.lnk"]
    assert res == {"start_menu": str(folder / "Strictor.lnk"), "autostart": True}
    assert autostart_calls == [True]
