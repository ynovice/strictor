"""Compatibility shim: core policy lives in `stoic_overseer.core.policy`."""
from .core.policy import *  # noqa: F401,F403
from .core.timeutil import *  # noqa: F401,F403
from .core.validators import *  # noqa: F401,F403
from .presentation import (  # noqa: F401
    describe_allowance, describe_deny_rule, format_cooldown_hours, format_days,
    format_local_ts, format_remaining, format_schedule, render_pending,
)
