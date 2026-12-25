"""Static configuration schema, validation and TOML persistence.

This module is part of the core: it knows types, ranges and severity
directions, but no user-facing labels or messages. Validation problems are
returned as structured `ConfigIssue` records and rendered by presentation
layers.
"""

from __future__ import annotations

import copy
import json
import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .constants import CATEGORIES, LEISURE_CATEGORIES

# Old default list shipped before Windows shell/inbox defaults were added.
# It is only used to upgrade untouched legacy configs on load (see
# `upgrade_legacy_trusted_processes`), so that existing installations receive
# the new built-in defaults while user-customized lists remain intact.
LEGACY_DEFAULT_TRUSTED_PROCESSES = [
    "code.exe", "cursor.exe", "windsurf.exe", "devenv.exe", "idea64.exe", "pycharm64.exe",
    "webstorm64.exe", "golang64.exe", "clion64.exe", "rider64.exe", "studio64.exe",
    "androidstudio64.exe", "zed.exe", "sublime_text.exe", "winword.exe", "excel.exe",
    "powerpnt.exe", "outlook.exe", "onenote.exe", "mspub.exe", "visio.exe", "acrord32.exe",
    "acrobat.exe", "foxitpdfreader.exe", "figma.exe", "illustrator.exe", "photoshop.exe",
    "blender.exe", "autocad.exe", "windowsterminal.exe", "powershell.exe", "pwsh.exe",
    "cmd.exe", "wt.exe", "conhost.exe", "notepad.exe", "notepad++.exe", "calculatorapp.exe",
    "calc.exe", "snippingtool.exe", "docker desktop.exe", "postman.exe", "dbeaver.exe",
    "7zfm.exe", "winrar.exe",
]

# Process names checked against the foreground window; ".exe" and case are
# optional at matching time.  Besides work/IDE apps this includes Windows
# shell components (task switching, Quick Settings, Start, Search, Settings),
# OS utilities/accessibility tools and built-in inbox productivity apps.
# Browsers, Store, media players, Game Bar/Xbox and built-in games are
# deliberately NOT trusted: they are channels for leisure/procrastination.
PREVIOUS_DEFAULT_TRUSTED_PROCESSES = [
    # IDE, terminals, engineering and other work tools
    "code.exe", "cursor.exe", "windsurf.exe", "devenv.exe", "idea64.exe", "pycharm64.exe",
    "webstorm64.exe", "goland64.exe", "clion64.exe", "rider64.exe", "studio64.exe",
    "androidstudio64.exe", "zed.exe", "sublime_text.exe", "notepad++.exe", "postman.exe",
    "dbeaver.exe", "docker desktop.exe", "windowsterminal.exe", "powershell.exe",
    "powershell_ise.exe", "pwsh.exe", "cmd.exe", "wt.exe", "conhost.exe", "openconsole.exe",
    # office, PDF, creative and archive tools
    "winword.exe", "excel.exe", "powerpnt.exe", "outlook.exe", "onenote.exe", "mspub.exe",
    "visio.exe", "acrord32.exe", "acrobat.exe", "foxitpdfreader.exe", "figma.exe",
    "illustrator.exe", "photoshop.exe", "blender.exe", "autocad.exe", "7zfm.exe", "winrar.exe",
    # Windows shell: task switching, Quick Settings, Start, Search, input, system UI
    "explorer.exe", "shellhost.exe", "shellexperiencehost.exe", "startmenuexperiencehost.exe",
    "searchhost.exe", "searchapp.exe", "searchui.exe", "applicationframehost.exe",
    "textinputhost.exe", "lockapp.exe", "logonui.exe", "dwm.exe", "sihost.exe",
    "taskhostw.exe", "ctfmon.exe", "runtimebroker.exe", "dllhost.exe", "rundll32.exe",
    "backgroundtaskhost.exe", "openwith.exe", "pickerhost.exe", "filepicker.exe",
    "consent.exe", "credentialuibroker.exe", "useraccountcontrolsettings.exe",
    "systemsettings.exe", "screenclippinghost.exe", "phoneexperiencehost.exe",
    # Windows accessories, accessibility, diagnostics and admin tools
    "notepad.exe", "wordpad.exe", "write.exe", "mspaint.exe", "paint3d.exe", "calc.exe",
    "calculatorapp.exe", "snippingtool.exe", "taskmgr.exe", "control.exe", "mmc.exe",
    "eventvwr.exe", "regedit.exe", "msconfig.exe", "msinfo32.exe", "perfmon.exe",
    "resmon.exe", "dfrgui.exe", "cleanmgr.exe", "charmap.exe", "osk.exe", "magnify.exe",
    "narrator.exe", "voiceaccess.exe", "livecaptions.exe", "utilman.exe", "msra.exe",
    "psr.exe", "mdsched.exe", "mstsc.exe", "iscsicpl.exe", "odbcad32.exe",
    "recoverydrive.exe", "msiexec.exe",
    # Built-in inbox apps (utilities and productivity)
    "photos.exe", "microsoft.photos.exe", "time.exe", "windowscamera.exe", "soundrec.exe",
    "soundrecorder.exe", "windowsoundrecorder.exe", "gethelp.exe", "tips.exe",
    "feedbackhub.exe", "sechealthui.exe", "olk.exe", "hxoutlook.exe",
    "hxcalendarappimm.exe", "devhome.exe", "microsoft.notes.exe", "todo.exe", "maps.exe",
    "windowsmaps.exe", "people.exe", "peopleexperiencehost.exe", "microsoft.people.exe",
    "printdialog.exe", "fileexplorer.exe", "appresolverux.exe",
]


# Current built-in defaults: the previous Windows set plus Strictor's own
# process and Happ, kept in alphabetical order for deterministic UI lists.
DEFAULT_TRUSTED_PROCESSES = sorted(
    set(PREVIOUS_DEFAULT_TRUSTED_PROCESSES) | {"happ.exe", "strictor.exe"}
)
DEFAULT_API_BASE_URL = "https://api.deepseek.com"
DEFAULT_API_MODEL = "deepseek-flash"
DEFAULT_UPDATE_REPO = "ynovice/strictor"
# Placeholder shipped in earlier builds; upgraded to DEFAULT_UPDATE_REPO on load.
LEGACY_UPDATE_REPOS = frozenset({"your-github-username/strictor"})

# direction:
#   up_tight         — increasing the value tightens control
#   down_tight       — decreasing the value tightens control
#   bool_true_tight  — false -> true tightens, true -> false relaxes
#   neutral          — no effect on strictness
#   trusted          — adding processes relaxes, removing tightens
#   cooldown         — increasing tightens; decreasing relaxes after a pause equal to the OLD value
#   fixed            — stored in the file but not editable through reconfigure/chat
CONFIG_SCHEMA: dict[str, dict[str, Any]] = {
    "api.base_url": {"type": "str", "default": DEFAULT_API_BASE_URL, "editable": False, "direction": "fixed"},
    "api.model": {"type": "str", "default": DEFAULT_API_MODEL, "editable": False, "direction": "fixed"},
    "api.timeout_seconds": {"type": "float", "min": 10, "max": 120, "default": 45.0, "editable": True, "direction": "neutral"},
    "api.max_retries": {"type": "int", "min": 0, "max": 3, "default": 1, "editable": True, "direction": "neutral"},
    "api.classifier_max_tokens": {"type": "int", "min": 60, "max": 400, "default": 180, "editable": True, "direction": "neutral"},
    "api.chat_max_tokens": {"type": "int", "min": 300, "max": 3000, "default": 1000, "editable": True, "direction": "neutral"},
    "api.guardian_max_tokens": {"type": "int", "min": 80, "max": 500, "default": 180, "editable": True, "direction": "neutral"},
    "api.chat_history_messages": {"type": "int", "min": 0, "max": 20, "default": 8, "editable": True, "direction": "neutral"},
    "vision.screenshot_max_width": {"type": "int", "min": 480, "max": 1280, "default": 960, "editable": True, "direction": "up_tight"},
    "vision.screenshot_jpeg_quality": {"type": "int", "min": 40, "max": 90, "default": 70, "editable": True, "direction": "up_tight"},
    "monitor.poll_interval_seconds": {"type": "float", "min": 0.2, "max": 2.0, "default": 0.7, "editable": True, "direction": "down_tight"},
    "monitor.idle_threshold_seconds": {"type": "int", "min": 30, "max": 600, "default": 90, "editable": True, "direction": "down_tight"},
    "monitor.min_cpu_percent": {"type": "float", "min": 0.5, "max": 20.0, "default": 2.0, "editable": True, "direction": "down_tight"},
    "monitor.min_rss_mb": {"type": "float", "min": 10.0, "max": 500.0, "default": 50.0, "editable": True, "direction": "down_tight"},
    "monitor.session_gap_seconds": {"type": "int", "min": 60, "max": 1800, "default": 300, "editable": True, "direction": "neutral"},
    "monitor.cache_ttl_gaming_seconds": {"type": "int", "min": 60, "max": 7200, "default": 1800, "editable": True, "direction": "down_tight"},
    "monitor.cache_ttl_entertainment_seconds": {"type": "int", "min": 60, "max": 3600, "default": 600, "editable": True, "direction": "down_tight"},
    "monitor.cache_ttl_browser_seconds": {"type": "int", "min": 30, "max": 600, "default": 75, "editable": True, "direction": "down_tight"},
    "monitor.cache_ttl_work_seconds": {"type": "int", "min": 30, "max": 1800, "default": 300, "editable": True, "direction": "down_tight"},
    "monitor.cache_ttl_neutral_seconds": {"type": "int", "min": 30, "max": 1800, "default": 240, "editable": True, "direction": "down_tight"},
    "monitor.cache_ttl_trusted_seconds": {"type": "int", "min": 60, "max": 3600, "default": 600, "editable": True, "direction": "down_tight"},
    "monitor.trusted_processes": {"type": "list_str", "default": DEFAULT_TRUSTED_PROCESSES, "editable": True, "direction": "trusted"},
    "overlay.lock_seconds": {"type": "int", "min": 3, "max": 30, "default": 5, "editable": True, "direction": "up_tight"},
    "overlay.terminate_by_default": {"type": "bool", "default": True, "editable": True, "direction": "bool_true_tight"},
    "overlay.recheck_delay_seconds": {"type": "int", "min": 3, "max": 60, "default": 10, "editable": True, "direction": "down_tight"},
    "overlay.kill_timeout_seconds": {"type": "float", "min": 1, "max": 15, "default": 3.0, "editable": True, "direction": "neutral"},
    "fail_closed.grace_seconds": {"type": "int", "min": 60, "max": 900, "default": 300, "editable": True, "direction": "down_tight"},
    "fail_closed.backoff_initial_seconds": {"type": "float", "min": 1, "max": 30, "default": 5.0, "editable": True, "direction": "neutral"},
    "fail_closed.backoff_max_seconds": {"type": "float", "min": 5, "max": 300, "default": 60.0, "editable": True, "direction": "neutral"},
    "confirmation.max_attempts": {"type": "int", "min": 1, "max": 10, "default": 5, "editable": True, "direction": "neutral"},
    "confirmation.quote_min_chars": {"type": "int", "min": 20, "max": 120, "default": 30, "editable": True, "direction": "neutral"},
    "confirmation.quote_max_chars": {"type": "int", "min": 60, "max": 400, "default": 180, "editable": True, "direction": "neutral"},
    "cooldowns.hours": {"type": "int", "min": 0, "max": 720, "default": 24, "editable": True, "direction": "cooldown"},
    "updates.repo": {"type": "str", "default": DEFAULT_UPDATE_REPO, "editable": False, "direction": "fixed"},
}

CONFIG_SECTIONS = ("api", "vision", "monitor", "overlay", "fail_closed", "confirmation", "cooldowns", "updates")

# Shipped before cooldowns were unified into a single `cooldowns.hours` value.
# Kept only to verify and migrate existing signed strictor.toml files on load.
LEGACY_COOLDOWN_SCHEMA: dict[str, dict[str, Any]] = {
    "cooldowns.relax_hours": {"type": "int", "min": 0, "max": 720, "default": 24},
    "cooldowns.schedule_hours": {"type": "int", "min": 0, "max": 720, "default": 48},
    "cooldowns.config_relax_hours": {"type": "int", "min": 0, "max": 720, "default": 24},
    "cooldowns.strict_exit_hours": {"type": "int", "min": 0, "max": 720, "default": 48},
}
_LEGACY_COOLDOWN_LEAVES = tuple(k.split(".", 1)[1] for k in LEGACY_COOLDOWN_SCHEMA)
_LEGACY_CONFIG_SCHEMA: dict[str, dict[str, Any]] = {
    **{k: v for k, v in CONFIG_SCHEMA.items() if not k.startswith("cooldowns.")},
    **LEGACY_COOLDOWN_SCHEMA,
}


@dataclass
class ConfigIssue:
    code: str
    params: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "params": dict(self.params)}


class ConfigError(Exception):
    """Validation/parse error carrying structured, translatable issues."""

    def __init__(self, issues: Any):
        if isinstance(issues, ConfigIssue):
            issues = [issues]
        elif isinstance(issues, str):
            issues = [ConfigIssue("config_error", {"detail": issues})]
        self.issues: list[ConfigIssue] = list(issues)
        super().__init__("; ".join(i.code for i in self.issues) or "config_error")

    def to_dict(self) -> dict[str, Any]:
        return {"issues": [i.to_dict() for i in self.issues]}


def default_config() -> dict[str, Any]:
    cfg: dict[str, Any] = {s: {} for s in CONFIG_SECTIONS}
    for key, spec in CONFIG_SCHEMA.items():
        sec, leaf = key.split(".", 1)
        cfg[sec][leaf] = copy.deepcopy(spec["default"])
    return cfg


def _legacy_trusted_key_set(entries: list[str]) -> set[str]:
    keys: set[str] = set()
    for item in entries:
        name = item.strip().lower()
        if name == "golang64.exe":  # typo in the shipped legacy default
            name = "goland64.exe"
        if name:
            keys.add(name)
    return keys


_LEGACY_TRUSTED_KEYS = _legacy_trusted_key_set(LEGACY_DEFAULT_TRUSTED_PROCESSES)
_PREVIOUS_TRUSTED_KEYS = {key for key in _legacy_trusted_key_set(PREVIOUS_DEFAULT_TRUSTED_PROCESSES)}


def upgrade_legacy_trusted_processes(cfg: dict[str, Any]) -> bool:
    """Upgrade an untouched earlier default trusted list to the current defaults.

    Only a list that exactly matches a previously shipped default is replaced,
    so custom additions/removals made by the user are never touched.
    Returns True when the config was modified.
    """
    mon = cfg.get("monitor") if isinstance(cfg, dict) else None
    if not isinstance(mon, dict):
        return False
    current = mon.get("trusted_processes")
    if not isinstance(current, list) or not all(isinstance(x, str) for x in current):
        return False
    if _legacy_trusted_key_set(current) not in (_LEGACY_TRUSTED_KEYS, _PREVIOUS_TRUSTED_KEYS):
        return False
    mon["trusted_processes"] = list(DEFAULT_TRUSTED_PROCESSES)
    return True


def upgrade_update_repo(cfg: dict[str, Any]) -> bool:
    """Replace the untouched placeholder update repository with the current default."""
    upd = cfg.get("updates") if isinstance(cfg, dict) else None
    if not isinstance(upd, dict):
        return False
    repo = upd.get("repo")
    if not isinstance(repo, str) or repo.strip() not in LEGACY_UPDATE_REPOS:
        return False
    upd["repo"] = DEFAULT_UPDATE_REPO
    return True


def get_cfg(cfg: dict[str, Any], key: str) -> Any:
    sec, leaf = key.split(".", 1)
    return cfg[sec][leaf]


def set_cfg(cfg: dict[str, Any], key: str, value: Any) -> None:
    sec, leaf = key.split(".", 1)
    cfg[sec][leaf] = value


def normalize_config_value(key: str, value: Any) -> Any:
    return _normalize_value(key, value, CONFIG_SCHEMA[key])


def _normalize_value(key: str, value: Any, spec: dict[str, Any]) -> Any:
    typ = spec["type"]
    if typ == "int":
        if isinstance(value, bool) or not isinstance(value, int):
            raise ConfigError(ConfigIssue("expected_int", {"key": key}))
        v = int(value)
        if not (spec["min"] <= v <= spec["max"]):
            raise ConfigError(ConfigIssue("int_range", {"key": key, "value": v, "min": spec["min"], "max": spec["max"]}))
        return v
    if typ == "float":
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            raise ConfigError(ConfigIssue("expected_number", {"key": key}))
        v = float(value)
        if not (spec["min"] <= v <= spec["max"]):
            raise ConfigError(ConfigIssue("number_range", {"key": key, "value": float(v), "min": spec["min"], "max": spec["max"]}))
        return v
    if typ == "bool":
        if not isinstance(value, bool):
            raise ConfigError(ConfigIssue("expected_bool", {"key": key}))
        return value
    if typ == "str":
        if not isinstance(value, str):
            raise ConfigError(ConfigIssue("expected_str", {"key": key}))
        v = value.strip()
        if key == "updates.repo" and not re.fullmatch(r"[\w.-]+/[\w.-]+", v):
            raise ConfigError(ConfigIssue("repo_format", {"key": key}))
        if key == "api.base_url" and not re.match(r"^https?://", v):
            raise ConfigError(ConfigIssue("url_format", {"key": key}))
        if not v:
            raise ConfigError(ConfigIssue("empty_string", {"key": key}))
        return v
    if typ == "list_str":
        if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
            raise ConfigError(ConfigIssue("expected_str_list", {"key": key}))
        out: list[str] = []
        for x in value:
            s = x.strip().lower()
            if s and s not in out:
                out.append(s)
        if len(out) > 500:
            raise ConfigError(ConfigIssue("too_many_items", {"key": key, "max": 500}))
        return out
    raise ConfigError(ConfigIssue("unknown_type", {"key": key}))


def validate_config(cfg: Any) -> dict[str, Any]:
    """Validate a complete config dict; returns a normalized deep copy or raises ConfigError."""
    return _validate_config_with_schema(cfg, CONFIG_SCHEMA)


def validate_legacy_config(cfg: Any) -> dict[str, Any]:
    """Validate the pre-unification config shape (four cooldown durations)."""
    return _validate_config_with_schema(cfg, _LEGACY_CONFIG_SCHEMA)


def _validate_config_with_schema(cfg: Any, schema: dict[str, dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(cfg, dict):
        raise ConfigError(ConfigIssue("not_table"))
    issues: list[ConfigIssue] = []
    out: dict[str, Any] = {}
    for sec in CONFIG_SECTIONS:
        if sec not in cfg or not isinstance(cfg.get(sec), dict):
            issues.append(ConfigIssue("missing_section", {"section": sec}))
            out[sec] = {}
            continue
        out[sec] = {}
        for k, _v in cfg[sec].items():
            full = f"{sec}.{k}"
            if full not in schema:
                issues.append(ConfigIssue("unknown_param", {"section": sec, "param": k}))
    for key in schema:
        sec, leaf = key.split(".", 1)
        if not isinstance(cfg.get(sec), dict) or leaf not in cfg[sec]:
            issues.append(ConfigIssue("missing_param", {"key": key}))
            continue
        try:
            out[sec][leaf] = _normalize_value(key, cfg[sec][leaf], schema[key])
        except ConfigError as exc:
            issues.extend(exc.issues)
    if issues:
        raise ConfigError(issues)
    if out["api"]["model"] not in ("deepseek-flash",):
        raise ConfigError(ConfigIssue("model_unsupported", {"model": out["api"]["model"]}))
    if out["confirmation"]["quote_min_chars"] >= out["confirmation"]["quote_max_chars"]:
        raise ConfigError(ConfigIssue("quote_bounds"))
    if out["fail_closed"]["backoff_initial_seconds"] > out["fail_closed"]["backoff_max_seconds"]:
        raise ConfigError(ConfigIssue("backoff_bounds"))
    return out


def is_legacy_cooldown_config(raw: Any) -> bool:
    """True for a raw parsed config that still uses the four legacy cooldown keys."""
    if not isinstance(raw, dict):
        return False
    cd = raw.get("cooldowns")
    if not isinstance(cd, dict) or "hours" in cd:
        return False
    return any(k in cd for k in _LEGACY_COOLDOWN_LEAVES)


def migrate_legacy_cooldowns(raw: dict[str, Any]) -> dict[str, Any]:
    """Return a new-schema config from a legacy one.

    The single unified cooldown is taken from the old general relaxation
    duration (`relax_hours`, default 24 h); the other legacy durations are
    dropped. The caller must have verified the legacy signature first.
    """
    legacy = validate_legacy_config(raw)
    hours = int(legacy["cooldowns"].get("relax_hours", CONFIG_SCHEMA["cooldowns.hours"]["default"]))
    migrated = {sec: dict(raw.get(sec, {})) for sec in CONFIG_SECTIONS if sec != "cooldowns"}
    migrated["cooldowns"] = {"hours": hours}
    return validate_config(migrated)


def _fmt_toml_value(v: Any) -> str:
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return repr(v)
    if isinstance(v, str):
        return json.dumps(v, ensure_ascii=False)
    if isinstance(v, list):
        return "[" + ", ".join(json.dumps(x, ensure_ascii=False) if isinstance(x, str) else _fmt_toml_value(x) for x in v) + "]"
    raise ConfigError(ConfigIssue("unsupported_toml_type", {"type": type(v).__name__}))


def dump_toml(cfg: dict[str, Any]) -> str:
    lines: list[str] = ["# Strictor configuration (signed; edit via `strictor reconfigure`).", ""]
    for sec in CONFIG_SECTIONS:
        lines.append(f"[{sec}]")
        keys = [k for k in CONFIG_SCHEMA if k.startswith(sec + ".")]
        for full in keys:
            leaf = full.split(".", 1)[1]
            v = cfg.get(sec, {}).get(leaf, CONFIG_SCHEMA[full]["default"])
            if sec == "monitor" and leaf == "trusted_processes":
                lines.append(f"{leaf} = [")
                for item in v:
                    lines.append(f"    {json.dumps(item, ensure_ascii=False)},")
                lines.append("]")
            else:
                lines.append(f"{leaf} = {_fmt_toml_value(v)}")
        lines.append("")
    return "\n".join(lines).rstrip() + "\n"


def parse_toml(text: str) -> dict[str, Any]:
    try:
        return tomllib.loads(text)
    except Exception as exc:  # noqa: BLE001
        raise ConfigError(ConfigIssue("toml_syntax", {"detail": str(exc)})) from exc


def load_toml(path: str | Path) -> dict[str, Any]:
    try:
        raw = Path(path).read_bytes()
    except OSError as exc:
        raise ConfigError(ConfigIssue("toml_read", {"path": str(path), "detail": str(exc)})) from exc
    try:
        return tomllib.loads(raw.decode("utf-8"))
    except Exception as exc:  # noqa: BLE001
        raise ConfigError(ConfigIssue("toml_syntax", {"detail": str(exc)})) from exc
