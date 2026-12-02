"""agent.py builds Mia's agent with the right instructions before session.start, and
PLANNER=off is exactly the agent it always was."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import agent as app  # noqa: E402
from livekit.agents import Agent, llm  # noqa: E402

from interview.framework import startup_prompt  # noqa: E402
from interview.livekit_glue import TalkerAgent  # noqa: E402


def job(meta: dict | None = None):
    return SimpleNamespace(job=SimpleNamespace(metadata=json.dumps(meta or {})))


def test_planner_off_builds_the_original_agent(monkeypatch):
    seen = []
    monkeypatch.setattr(
        Agent.default, "llm_node", staticmethod(lambda a, ctx, tools, ms: seen.append(ctx) or "reply")
    )
    for mode in app.MODES:
        a = app.build_agent(mode, "off")
        assert type(a) is app.OnboardingAgent and isinstance(a, TalkerAgent)
        assert a.instructions == app.INSTRUCTIONS
        assert a.talker is None
        assert a.id == "onboarding_agent"
        ctx = llm.ChatContext.empty()
        ctx.add_message(role="user", content=["hi"])
        assert a.llm_node(ctx, [], None) == "reply"
        assert seen[-1] is ctx  # LiveKit's default node, given the context untouched
    assert app.OnboardingAgent().instructions == app.INSTRUCTIONS


def test_shadow_keeps_instructions_on_uses_startup_prompt_where_the_mode_asks():
    for mode in app.MODES:
        assert app.build_agent(mode, "shadow").instructions == app.INSTRUCTIONS
    assert app.build_agent("pipeline", "on").instructions == startup_prompt()
    assert app.build_agent("duplex", "on").instructions == startup_prompt()
    # a mode without its own talker prompt keeps the default instructions
    assert app.build_agent("gemini", "on").instructions == app.INSTRUCTIONS


@pytest.mark.parametrize(
    "meta,env,key,expected",
    [
        ({}, None, "k", "off"),
        ({"planner": "on"}, None, "k", "on"),
        ({}, "shadow", "k", "shadow"),
        ({"planner": "on"}, None, None, "off"),  # no Gemini key: planner off
    ],
)
def test_planner_mode_for_job(monkeypatch, meta, env, key, expected):
    for var in ("PLANNER", "GEMINI_API_KEY", "GOOGLE_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    if env:
        monkeypatch.setenv("PLANNER", env)
    if key:
        monkeypatch.setenv("GEMINI_API_KEY", key)
    assert app.planner_mode_for_job(job(meta)) == expected
