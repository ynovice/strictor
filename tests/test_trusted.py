"""Trusted-process defaults, name matching and legacy config migration."""

from __future__ import annotations

from strictor.config import (
    DEFAULT_TRUSTED_PROCESSES,
    LEGACY_DEFAULT_TRUSTED_PROCESSES,
    PREVIOUS_DEFAULT_TRUSTED_PROCESSES,
    default_config,
    dump_toml,
    upgrade_legacy_trusted_processes,
    validate_config,
)
from strictor.core.trusted import process_key, trusted_keys
from strictor.store import StateStore, default_policy, default_runtime


WINDOWS_SYSTEM_DEFAULTS = {
    "shellhost.exe",        # Quick Settings / Notification Center host
    "explorer.exe",         # Task switching (Alt+Tab / Task View), File Explorer
    "shellexperiencehost.exe",
    "startmenuexperiencehost.exe",
    "searchhost.exe",
    "applicationframehost.exe",
    "textinputhost.exe",
    "systemsettings.exe",
    "screenclippinghost.exe",
    "taskmgr.exe",
    "control.exe",
    "regedit.exe",
    "mspaint.exe",
    "notepad.exe",
    "calculatorapp.exe",
    "snippingtool.exe",
    "photos.exe",
    "sechealthui.exe",
}
NOT_TRUSTED_BY_DESIGN = {
    "chrome.exe", "msedge.exe", "firefox.exe", "yandex.exe",
    "winstore.app.exe", "store.exe",
    "microsoft.media.player.exe", "wmplayer.exe", "video.ui.exe",
    "gamebar.exe", "gamebarft.exe", "xboxgameui.exe",
    "solitairecollection.exe", "microsoftsolitairecollection.exe",
}


def test_default_trusted_list_covers_windows_shell_and_inbox_apps():
    trusted = set(default_config()["monitor"]["trusted_processes"])
    assert trusted == set(DEFAULT_TRUSTED_PROCESSES)
    assert WINDOWS_SYSTEM_DEFAULTS <= trusted
    assert "goland64.exe" in trusted and "golang64.exe" not in trusted
    assert not (NOT_TRUSTED_BY_DESIGN & trusted)
    assert len(trusted) == len(DEFAULT_TRUSTED_PROCESSES)  # no duplicates
    assert all(name == name.lower() for name in DEFAULT_TRUSTED_PROCESSES)
    assert list(DEFAULT_TRUSTED_PROCESSES) == sorted(DEFAULT_TRUSTED_PROCESSES)
    assert {"strictor.exe", "happ.exe", "searchhost.exe"} <= trusted


def test_process_key_accepts_case_path_and_optional_exe_suffix():
    assert process_key("ShellHost.exe") == "shellhost"
    assert process_key("Explorer.EXE") == "explorer"
    assert process_key("C:\\Windows\\System32\\ShellHost.exe") == "shellhost"
    assert process_key("  'explorer'  ") == "explorer"
    assert process_key("") == ""
    keys = trusted_keys(["ShellHost", "EXPLORER.EXE", "code.exe"])
    assert {"shellhost", "explorer", "code"} == keys


def _legacy_cfg(variant: str = "golang64.exe"):
    cfg = default_config()
    cfg["monitor"]["trusted_processes"] = [
        variant if item == "golang64.exe" else item for item in LEGACY_DEFAULT_TRUSTED_PROCESSES
    ]
    return cfg


def test_upgrade_replaces_untouched_legacy_list_only():
    cfg = _legacy_cfg("golang64.exe")
    assert upgrade_legacy_trusted_processes(cfg) is True
    assert cfg["monitor"]["trusted_processes"] == DEFAULT_TRUSTED_PROCESSES

    cfg2 = _legacy_cfg("goland64.exe")  # spelling used by some existing installs
    assert upgrade_legacy_trusted_processes(cfg2) is True
    assert cfg2["monitor"]["trusted_processes"] == DEFAULT_TRUSTED_PROCESSES

    custom = default_config()
    custom["monitor"]["trusted_processes"] = ["code.exe", "firefox.exe"]
    assert upgrade_legacy_trusted_processes(custom) is False
    assert custom["monitor"]["trusted_processes"] == ["code.exe", "firefox.exe"]

    already_new = default_config()
    assert upgrade_legacy_trusted_processes(already_new) is False

    previous = default_config()
    previous["monitor"]["trusted_processes"] = list(PREVIOUS_DEFAULT_TRUSTED_PROCESSES)
    assert upgrade_legacy_trusted_processes(previous) is True
    assert previous["monitor"]["trusted_processes"] == DEFAULT_TRUSTED_PROCESSES


def test_trusted_process_list_is_sorted_alphabetically(tmp_path):
    store = StateStore(tmp_path)
    cfg = default_config()
    cfg["monitor"]["trusted_processes"] = ["Zed.exe", "Happ.exe", " a.exe "]
    store.save_setup(cfg, default_policy([]), default_runtime(), "sk-test")
    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    assert loaded.get_state().config["monitor"]["trusted_processes"] == ["a.exe", "happ.exe", "zed.exe"]


def test_old_signed_unsorted_default_config_still_loads_and_upgrades(tmp_path):
    store = StateStore(tmp_path)
    store.save_setup(default_config(), default_policy([]), default_runtime(), "sk-test")
    key = store._hmac_key(create=False)
    old_cfg = default_config()
    old_cfg["monitor"]["trusted_processes"] = list(PREVIOUS_DEFAULT_TRUSTED_PROCESSES)
    normalized = validate_config(old_cfg)  # preserves the old stored order for signature check
    (tmp_path / "strictor.toml").write_text(dump_toml(normalized), encoding="utf-8")
    (tmp_path / "strictor.toml.sig").write_text(store._sign(normalized, key), encoding="ascii")
    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    assert loaded.get_state().config["monitor"]["trusted_processes"] == DEFAULT_TRUSTED_PROCESSES


def test_store_migrates_untouched_legacy_config_and_keeps_edits(tmp_path):
    legacy = StateStore(tmp_path)
    legacy.save_setup(_legacy_cfg("goland64.exe"), default_policy([]), default_runtime(), "sk-test")

    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    st = loaded.get_state()
    assert "shellhost.exe" in st.config["monitor"]["trusted_processes"]
    assert "explorer.exe" in st.config["monitor"]["trusted_processes"]
    assert st.config["monitor"]["trusted_processes"] == DEFAULT_TRUSTED_PROCESSES

    # The migrated config is re-signed and loads cleanly in a fresh instance.
    again = StateStore(tmp_path)
    assert again.load() is True
    assert again.get_state().config["monitor"]["trusted_processes"] == DEFAULT_TRUSTED_PROCESSES

    # A later user removal is respected: untouched-legacy migration runs once.
    state = again.get_state()
    state.config["monitor"]["trusted_processes"] = [
        p for p in state.config["monitor"]["trusted_processes"] if p != "explorer.exe"
    ]
    again.set_state(state)
    final = StateStore(tmp_path)
    assert final.load() is True
    assert "explorer.exe" not in final.get_state().config["monitor"]["trusted_processes"]


def test_store_does_not_touch_customized_trusted_list(tmp_path):
    store = StateStore(tmp_path)
    cfg = default_config()
    cfg["monitor"]["trusted_processes"] = ["code.exe", "firefox.exe"]
    store.save_setup(cfg, default_policy([]), default_runtime(), "sk-test")

    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    assert loaded.get_state().config["monitor"]["trusted_processes"] == ["code.exe", "firefox.exe"]


def test_load_uses_upgraded_defaults_even_if_read_only(tmp_path, monkeypatch):
    legacy = StateStore(tmp_path)
    legacy.save_setup(_legacy_cfg(), default_policy([]), default_runtime(), "sk-test")

    readonly = StateStore(tmp_path)

    def _deny(_config):
        raise PermissionError("read-only data dir")

    monkeypatch.setattr(readonly, "_write_config", _deny)
    assert readonly.load() is True
    in_memory = readonly.get_state().config["monitor"]["trusted_processes"]
    assert "shellhost.exe" in in_memory and "explorer.exe" in in_memory

    # A later writable load persists the migration.
    writable = StateStore(tmp_path)
    assert writable.load() is True
    assert writable.get_state().config["monitor"]["trusted_processes"] == DEFAULT_TRUSTED_PROCESSES
