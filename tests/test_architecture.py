"""Architectural guards for the CLI / core separation.

These tests fail if core starts importing adapters/UI modules, printing, or
handling quote verification, or if the CLI starts writing state directly.
"""

from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "stoic_overseer"
CORE = ROOT / "core"

# Top-level packages/modules core is allowed to import from outside `core`.
CORE_ALLOWED_TOP_LEVEL = {"contract", "runtime_win"}


def _imports(path: Path) -> list[tuple[int, str, tuple[str, ...]]]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    out: list[tuple[int, str, tuple[str, ...]]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                out.append((0, alias.name, ()))
        elif isinstance(node, ast.ImportFrom):
            names = tuple(a.name for a in node.names)
            out.append((node.level, node.module or "", names))
    return out


def test_core_does_not_import_adapters_or_ui():
    forbidden = {
        "cli", "presentation", "agent", "overlay", "confirm", "content", "installer", "updater",
        "setup_wizard", "sysops", "client", "api", "ipc", "logging_setup", "winutil",
        # compatibility shims of the core itself must not be used internally
        "config", "policy", "store", "usage", "deepseek", "classifier", "monitor", "rules_ai", "integrity",
    }
    for path in sorted(CORE.glob("*.py")):
        for level, module, names in _imports(path):
            top = module.split(".")[0]
            if level == 0:
                if top == "stoic_overseer":
                    raise AssertionError(f"{path.name}: absolute package import {module}")
                assert top != "tkinter", f"{path.name}: core imports tkinter"
                continue
            if level == 1:
                # import inside the core package (e.g. `.config`, `.policy`)
                continue
            if module:
                if top in forbidden:
                    raise AssertionError(f"{path.name}: core imports forbidden module {module!r}")
                if level == 2 and top not in CORE_ALLOWED_TOP_LEVEL:
                    raise AssertionError(f"{path.name}: core imports outside package: {module!r}")
            elif level == 2:
                for n in names:
                    if n not in ("__version__",):
                        raise AssertionError(f"{path.name}: core imports package attribute {n!r}")


def test_core_has_no_print_input_or_quote_verification():
    quote_markers = ("quote_matches", "quote_from_config", "quote_confirm_local", "normalize_quote")
    for path in sorted(CORE.glob("*.py")):
        src = path.read_text(encoding="utf-8")
        tree = ast.parse(src, filename=str(path))
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
                assert node.func.id not in ("print", "input", "getpass"), f"{path.name}: calls {node.func.id}()"
        for marker in quote_markers:
            assert marker not in src, f"{path.name}: contains client-side quote logic marker {marker}"


def test_core_has_no_ui_formatting_helpers():
    policy_src = (CORE / "policy.py").read_text(encoding="utf-8")
    config_src = (CORE / "config.py").read_text(encoding="utf-8")
    deepseek_src = (CORE / "deepseek.py").read_text(encoding="utf-8")
    for src, name in ((policy_src, "policy.py"), (config_src, "config.py"), (deepseek_src, "deepseek.py")):
        for fn in ("render_pending", "describe_allowance", "format_schedule", "format_balance", "CATEGORY_LABELS"):
            assert fn not in src, f"{name}: still contains presentation helper {fn}"
    # Core modules must not contain Cyrillic user-facing prose, except LLM prompts/vocabulary in rules_ai/classifier.
    for path in sorted(CORE.glob("*.py")):
        if path.name in ("rules_ai.py", "classifier.py"):
            continue
        src = path.read_text(encoding="utf-8")
        assert not re.search("[А-Яа-яЁё]", src), f"{path.name}: contains Cyrillic text"


def test_cli_is_thin_and_does_not_mutate_state_directly():
    cli_src = (ROOT / "cli.py").read_text(encoding="utf-8")
    for forbidden in (
        "StateStore", "UsageStore", "validate_ops", "apply_plan", "attach_pending", "make_pending",
        "confirm_pending_data", "DeepSeekClient", ".set_state(", ".save_setup(", ".save_cache(",
    ):
        assert forbidden not in cli_src, f"cli.py must not reference core internals/state writes: {forbidden}"
    # The CLI talks to core only via the public core façade, the typed client, and presentation.
    tree = ast.parse(cli_src)
    imported_core = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module == "core":
            imported_core.update(a.name for a in node.names)
    assert imported_core <= {
        "CONFIG_SCHEMA", "CoreService", "get_cfg", "is_configured", "load_state_snapshot",
    }, imported_core


def test_agent_delegates_to_core_service_not_old_command_handlers():
    agent_src = (ROOT / "agent.py").read_text(encoding="utf-8")
    assert "CoreService" in agent_src
    assert "def _cmd_chat" not in agent_src and "def _cmd_status" not in agent_src
    # Quote confirmation/challenge must not live in the daemon.
    for marker in ("confirm_start", "confirm_attempt", "_challenge", "quote_matches"):
        assert marker not in agent_src


def test_setup_wizard_uses_core_bootstrap_not_store_writes():
    src = (ROOT / "setup_wizard.py").read_text(encoding="utf-8")
    assert "bootstrap_setup" in src
    assert "StateStore" not in src and ".save_setup(" not in src
