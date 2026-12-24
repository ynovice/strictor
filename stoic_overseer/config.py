"""Compatibility shim: core configuration lives in `stoic_overseer.core.config`."""
from .core.config import *  # noqa: F401,F403
from .presentation import CATEGORY_LABELS, format_config_value  # noqa: F401
