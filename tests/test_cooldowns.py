"""Unified relaxation cooldown and migration from the legacy four-duration config."""

from __future__ import annotations

import pytest

from strictor.config import default_config
from strictor.core.config import (
    CONFIG_SCHEMA,
    ConfigError,
    dump_toml,
    parse_toml,
    validate_config,
    validate_legacy_config,
)
from strictor.core.store import IntegrityError
from strictor.store import StateStore, default_policy, default_runtime


def _make_legacy_dir(tmp_path, *, relax_hours: int = 12):
    """Create a data dir whose signed config uses the old four cooldown keys."""
    store = StateStore(tmp_path)
    store.save_setup(default_config(), default_policy([]), default_runtime(), "sk-test")
    cfg_path = tmp_path / store.CONFIG_FILE
    sig_path = tmp_path / store.CONFIG_SIG
    text = cfg_path.read_text(encoding="utf-8")
    old_section = "[cooldowns]\nhours = 24\n"
    assert old_section in text
    legacy_section = (
        "[cooldowns]\n"
        f"relax_hours = {relax_hours}\n"
        "schedule_hours = 48\n"
        "config_relax_hours = 24\n"
        "strict_exit_hours = 48\n"
    )
    legacy_text = text.replace(old_section, legacy_section)
    legacy_norm = validate_legacy_config(parse_toml(legacy_text))
    key = store._hmac_key(create=False)
    sig_path.write_text(store._sign(legacy_norm, key), encoding="ascii")
    cfg_path.write_text(legacy_text, encoding="utf-8")
    return store


def test_only_unified_cooldown_key_is_in_schema():
    cooldown_keys = [k for k in CONFIG_SCHEMA if k.startswith("cooldowns.")]
    assert cooldown_keys == ["cooldowns.hours"]
    assert CONFIG_SCHEMA["cooldowns.hours"]["default"] == 24
    assert CONFIG_SCHEMA["cooldowns.hours"]["direction"] == "cooldown"
    cfg = default_config()
    assert cfg["cooldowns"] == {"hours": 24}
    text = dump_toml(cfg)
    assert "hours = 24" in text
    for old in ("relax_hours", "schedule_hours", "config_relax_hours", "strict_exit_hours"):
        assert old not in text


def test_store_migrates_legacy_cooldown_config_and_resigns(tmp_path):
    _make_legacy_dir(tmp_path, relax_hours=12)

    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    st = loaded.get_state()
    assert st.config["cooldowns"] == {"hours": 12}
    # Migrated file is rewritten in the new shape and re-signed.
    text = (tmp_path / StateStore.CONFIG_FILE).read_text(encoding="utf-8")
    assert "hours = 12" in text
    assert "relax_hours" not in text
    # A fresh store verifies the new signature without needing migration.
    again = StateStore(tmp_path)
    assert again.load() is True
    assert again.get_state().config["cooldowns"] == {"hours": 12}


def test_migration_uses_default_when_legacy_relax_hours_missing(tmp_path):
    _make_legacy_dir(tmp_path, relax_hours=24)
    loaded = StateStore(tmp_path)
    assert loaded.load() is True
    assert loaded.get_state().config["cooldowns"] == {"hours": 24}


def test_tampered_legacy_config_is_rejected(tmp_path):
    _make_legacy_dir(tmp_path, relax_hours=12)
    cfg_path = tmp_path / StateStore.CONFIG_FILE
    cfg_path.write_text(cfg_path.read_text(encoding="utf-8").replace("relax_hours = 12", "relax_hours = 1"), encoding="utf-8")
    with pytest.raises(IntegrityError):
        StateStore(tmp_path).load()


def test_legacy_migration_survives_read_only_load_then_persists(tmp_path, monkeypatch):
    _make_legacy_dir(tmp_path, relax_hours=12)

    readonly = StateStore(tmp_path)

    def _deny(_config):
        raise PermissionError("read-only data dir")

    monkeypatch.setattr(readonly, "_write_config", _deny)
    assert readonly.load() is True
    assert readonly.get_state().config["cooldowns"] == {"hours": 12}
    # File is still legacy on disk until a writable load happens.
    assert "relax_hours" in (tmp_path / StateStore.CONFIG_FILE).read_text(encoding="utf-8")

    writable = StateStore(tmp_path)
    assert writable.load() is True
    assert writable.get_state().config["cooldowns"] == {"hours": 12}
    text = (tmp_path / StateStore.CONFIG_FILE).read_text(encoding="utf-8")
    assert "hours = 12" in text and "relax_hours" not in text


def test_new_config_with_legacy_keys_is_invalid(tmp_path):
    raw = parse_toml(dump_toml(default_config()))
    raw["cooldowns"] = {"relax_hours": 24, "schedule_hours": 48, "config_relax_hours": 24, "strict_exit_hours": 48}
    with pytest.raises(ConfigError):
        validate_config(raw)
