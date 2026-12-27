"""Installer registration in Windows «Installed apps» (HKCU Uninstall key)."""

from __future__ import annotations

import sys

import pytest

from strictor import __version__
from strictor.gui import installer

UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\Strictor"


class _FakeKey:
    def __init__(self, path: str):
        self.path = path

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


class FakeWinreg:
    """In-memory winreg double: tests never touch the real registry."""

    HKEY_CURRENT_USER = 0x80000001
    KEY_READ = 0x20019
    KEY_SET_VALUE = 0x0002
    KEY_WOW64_64KEY = 0x0100
    REG_SZ = 1
    REG_DWORD = 4

    def __init__(self):
        self.keys: dict[str, dict[str, tuple[object, int]]] = {}

    def CreateKeyEx(self, key, sub_key, reserved=0, access=0):
        assert key == self.HKEY_CURRENT_USER
        self.keys.setdefault(sub_key, {})
        return _FakeKey(sub_key)

    def OpenKey(self, key, sub_key, reserved=0, access=0):
        if sub_key not in self.keys:
            raise FileNotFoundError(sub_key)
        return _FakeKey(sub_key)

    def QueryValueEx(self, key, name):
        values = self.keys[key.path]
        if name not in values:
            raise FileNotFoundError(name)
        return values[name]

    def SetValueEx(self, key, name, reserved, kind, value):
        self.keys.setdefault(key.path, {})[name] = (value, kind)

    def DeleteValue(self, key, name):
        values = self.keys[key.path]
        if name not in values:
            raise FileNotFoundError(name)
        del values[name]

    def DeleteKeyEx(self, key, sub_key, access=0, reserved=0):
        if sub_key not in self.keys:
            raise FileNotFoundError(sub_key)
        del self.keys[sub_key]


@pytest.fixture
def fake_winreg(monkeypatch):
    fake = FakeWinreg()
    monkeypatch.setitem(sys.modules, "winreg", fake)
    return fake


@pytest.fixture
def install_dir(tmp_path):
    inst = tmp_path / "Programs" / "Strictor"
    inst.mkdir(parents=True)
    (inst / "Strictor.exe").write_bytes(b"MZ" + b"\x00" * 2500)
    return inst


def test_register_installed_app_lists_app_without_uninstall_command(fake_winreg, install_dir):
    fake_winreg.keys[UNINSTALL_KEY] = {
        "UninstallString": ("old.exe", fake_winreg.REG_SZ),
        "QuietUninstallString": ("old.exe /q", fake_winreg.REG_SZ),
    }

    assert installer.register_installed_app(install_dir, version="1.0.9") is True

    values = fake_winreg.keys[UNINSTALL_KEY]
    assert values["DisplayName"] == ("Strictor", fake_winreg.REG_SZ)
    assert values["DisplayVersion"] == ("1.0.9", fake_winreg.REG_SZ)
    assert values["Publisher"] == (installer.PUBLISHER_NAME, fake_winreg.REG_SZ)
    assert values["DisplayIcon"] == (f"{install_dir / 'Strictor.exe'},0", fake_winreg.REG_SZ)
    assert values["InstallLocation"] == (str(install_dir), fake_winreg.REG_SZ)
    assert values["EstimatedSize"] == (3, fake_winreg.REG_DWORD)
    assert values["InstallDate"][0].isdigit() and len(values["InstallDate"][0]) == 8
    assert values["NoModify"] == (1, fake_winreg.REG_DWORD)
    assert values["NoRemove"] == (1, fake_winreg.REG_DWORD)
    # No uninstall command means no uninstall button in Windows.
    assert "UninstallString" not in values and "QuietUninstallString" not in values


def test_register_installed_app_uses_current_version_by_default(fake_winreg, install_dir):
    installer.register_installed_app(install_dir)
    assert fake_winreg.keys[UNINSTALL_KEY]["DisplayVersion"] == (__version__, fake_winreg.REG_SZ)


def test_register_installed_app_keeps_original_install_date(fake_winreg, install_dir):
    fake_winreg.keys[UNINSTALL_KEY] = {"InstallDate": ("20250102", fake_winreg.REG_SZ)}
    installer.register_installed_app(install_dir, version="1.0.9")
    assert fake_winreg.keys[UNINSTALL_KEY]["InstallDate"] == ("20250102", fake_winreg.REG_SZ)


def test_register_installed_app_is_best_effort(monkeypatch, install_dir):
    class DeniedWinreg(FakeWinreg):
        def CreateKeyEx(self, *a, **k):
            raise PermissionError("access denied")

    monkeypatch.setitem(sys.modules, "winreg", DeniedWinreg())
    assert installer.register_installed_app(install_dir) is False


def test_unregister_installed_app_removes_entry_and_is_idempotent(fake_winreg, install_dir):
    installer.register_installed_app(install_dir)
    assert UNINSTALL_KEY in fake_winreg.keys
    assert installer.unregister_installed_app() is True
    assert UNINSTALL_KEY not in fake_winreg.keys
    assert installer.unregister_installed_app() is True


def test_uninstall_removes_installed_app_entry(fake_winreg, install_dir, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(installer, "_stop_agent", lambda d: None)
    monkeypatch.setattr(installer, "_kill_installed_processes", lambda i, d: None)
    monkeypatch.setattr(installer, "start_menu_folder", lambda: tmp_path / "StartMenu" / "Strictor")
    monkeypatch.setattr(installer, "startup_shortcut", lambda: tmp_path / "Startup" / "Strictor.lnk")
    monkeypatch.setattr(installer, "_localappdata", lambda: tmp_path)
    monkeypatch.setattr(installer.time, "sleep", lambda s: None)
    installer.register_installed_app(install_dir)

    res = installer.uninstall(purge=False, data_dir=data, install=install_dir)

    assert res["ok"] is True and not install_dir.exists()
    assert UNINSTALL_KEY not in fake_winreg.keys


def test_uninstall_holds_maintenance_marker_while_stopping_processes(fake_winreg, install_dir, tmp_path, monkeypatch):
    from strictor import guardian

    data = tmp_path / "data"
    data.mkdir()
    seen = []
    monkeypatch.setattr(installer, "_stop_agent", lambda d: seen.append(guardian.maintenance_active(data)))
    monkeypatch.setattr(installer, "_kill_installed_processes", lambda i, d: seen.append(guardian.maintenance_active(data)))
    monkeypatch.setattr(installer, "start_menu_folder", lambda: tmp_path / "StartMenu" / "Strictor")
    monkeypatch.setattr(installer, "startup_shortcut", lambda: tmp_path / "Startup" / "Strictor.lnk")
    monkeypatch.setattr(installer, "_localappdata", lambda: tmp_path)
    monkeypatch.setattr(installer.time, "sleep", lambda s: None)

    res = installer.uninstall(purge=False, data_dir=data, install=install_dir)

    assert res["ok"] is True
    assert seen and all(seen)
    assert guardian.maintenance_active(data) is False


def test_install_from_running_exe_registers_installed_app(tmp_path, monkeypatch):
    src = tmp_path / "download" / "Strictor.exe"
    src.parent.mkdir()
    src.write_bytes(b"NEW EXE")
    inst = tmp_path / "Programs" / "Strictor"
    dst = inst / "Strictor.exe"
    registered = []
    monkeypatch.setattr(installer.sys, "frozen", True, raising=False)
    monkeypatch.setattr(installer, "_running_exe", lambda: src)
    monkeypatch.setattr(installer, "installed_exe", lambda: dst)
    monkeypatch.setattr(installer, "default_data_dir", lambda: tmp_path / "data")
    monkeypatch.setattr(installer, "_stop_agent", lambda d: None)
    monkeypatch.setattr(installer, "_kill_installed_processes", lambda i, d: None)
    monkeypatch.setattr(installer, "create_shortcuts", lambda autostart=True: {"autostart": True, "start_menu": "x"})
    monkeypatch.setattr(installer, "register_installed_app", lambda install=None, version=None: registered.append(install) or True)

    res = installer.install_from_running_exe(autostart=True)

    assert dst.read_bytes() == b"NEW EXE"
    assert registered == [inst]
    assert res["exe"] == str(dst)
