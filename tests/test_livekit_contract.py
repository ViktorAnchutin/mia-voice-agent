"""The LiveKit behaviour this project depends on, checked against the installed version.

Some of it is documented API (Agent node overrides); the rest are accepted private
dependencies (see interview/talker_cascade.py, interview/talker_gptlive.py, modes/duplex.py).
pyproject.toml pins livekit-agents and its plugins to ==1.9.0; when that pin is raised, these
tests say which assumption to re-check.
"""

from __future__ import annotations

import inspect
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import livekit.agents as lk  # noqa: E402
from livekit.agents import Agent, llm  # noqa: E402

from interview.livekit_glue import TalkerAgent  # noqa: E402


def test_pinned_livekit_version():
    # Raising the pin? Re-check every test in this file, then update this number.
    assert lk.__version__ == "1.9.0"


def test_talker_agent_overrides_match_documented_node_signatures():
    for name in ("llm_node", "on_user_turn_completed"):
        base = inspect.signature(getattr(Agent, name))
        ours = inspect.signature(getattr(TalkerAgent, name))
        assert list(base.parameters) == list(ours.parameters), name
    assert inspect.iscoroutinefunction(Agent.on_user_turn_completed)
    # the talker calls the default node with the agent as first argument
    assert list(inspect.signature(Agent.default.llm_node).parameters)[:2] == ["agent", "chat_ctx"]


def test_late_system_message_becomes_inline_user_note():
    """Accepted dependency of the cascade talker: a system message after the first item is
    rewritten in place as a user-role <instructions> note (behaviour tested end to end in
    test_cascade_talker.test_google_format_keeps_system_prompt_and_puts_note_last)."""
    from livekit.agents.llm._provider_format.utils import convert_mid_conversation_instructions

    ctx = llm.ChatContext.empty()
    ctx.add_message(role="system", content=["PROMPT"])
    ctx.add_message(role="user", content=["hi"])
    ctx.add_message(role="system", content=["NOTE"])
    out = convert_mid_conversation_instructions(ctx)
    roles = [it.role for it in out.items if it.type == "message"]
    assert roles == ["system", "user", "user"]
    assert "NOTE" in out.items[-1].text_content and "<instructions>" in out.items[-1].text_content


def test_preemptive_draft_reuse_check_still_compares_chat_ctx():
    """Accepted dependency of the cascade talker's draft invalidation: LiveKit reuses a
    preemptive draft only if the turn's chat_ctx is still equivalent after
    on_user_turn_completed, so appending an item there discards the draft."""
    from livekit.agents.voice import agent_activity

    src = inspect.getsource(agent_activity)
    assert "_transcripts_equivalent(" in src
    assert "preemptive.chat_ctx.is_equivalent(temp_mutable_chat_ctx)" in src
    a = llm.ChatContext.empty()
    a.add_message(role="user", content=["x"])
    b = a.copy()
    assert a.is_equivalent(b)
    b.add_message(role="system", content=["note"])
    assert not a.is_equivalent(b)


def test_close_now_wording_mirrors_gpt_live_ask_instructed():
    """talker_gptlive.CLOSE_NOW_COMMENTARY copies the plugin's private _ASK_INSTRUCTED."""
    from livekit.agents.llm._realtime import gpt_live

    from interview.talker_gptlive import CLOSE_NOW_COMMENTARY

    # Our copy keeps the speak-now part and leaves out the plugin's trailing "After that,
    # pause and listen." (Mia hangs up after the goodbye), so compare that part.
    ours = CLOSE_NOW_COMMENTARY.split("\n\n", 1)[0]
    assert gpt_live._ASK_INSTRUCTED.startswith(ours), (ours, gpt_live._ASK_INSTRUCTED)


def test_duplex_timing_overrides_still_hook_real_methods():
    """modes/duplex.py's latency timing subclasses private GPT-Live sessions and overrides
    private methods; if any disappears the override silently stops being called."""
    from livekit.agents.inference.realtime.gpt_live import DuplexSession
    from livekit.agents.llm._realtime.gpt_live import GPTLiveSession

    for cls in (GPTLiveSession, DuplexSession):
        for name in ("push_audio", "_handle_output_audio_delta", "_emit_delegation"):
            assert callable(getattr(cls, name, None)), f"{cls.__name__}.{name}"
    # _Timing replaces the input chunker that push_audio writes to
    assert "self._bstream" in inspect.getsource(GPTLiveSession.push_audio)
    assert "self._bstream =" in inspect.getsource(GPTLiveSession.__init__)
    params = list(inspect.signature(GPTLiveSession._emit_delegation).parameters)
    assert params[:2] == ["self", "delegation_id"]
