"""Compatibility shim: DeepSeek client lives in `strictor.core.deepseek`."""
from .core.deepseek import *  # noqa: F401,F403
from .presentation import format_balance  # noqa: F401
