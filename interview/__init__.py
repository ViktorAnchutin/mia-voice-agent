"""Interview planner + talker (docs/interview-planner-spec.md).

The planner decides what each of Mia's turns should do; the talker (each voice pipeline)
says it. This package is the shared core; LiveKit wiring is only in livekit_glue.py.
"""

from __future__ import annotations

import os

PLANNER_MODES = ("off", "shadow", "on")


def planner_mode_for(meta: dict | None = None) -> str:
    """"off" | "shadow" | "on": dispatch metadata {"planner": ...} wins, then the PLANNER
    env var, then "off". Invalid values are ignored."""
    value = (meta or {}).get("planner") if isinstance(meta, dict) else None
    if isinstance(value, str) and value.strip().lower() in PLANNER_MODES:
        return value.strip().lower()
    env = os.getenv("PLANNER", "off").strip().lower()
    return env if env in PLANNER_MODES else "off"
