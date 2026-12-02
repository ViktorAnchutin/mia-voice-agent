"""Offline tests of the cascade talker (interview/talker_cascade.py, modes/pipeline.py).

No network: a fake planner, a fake session and a real (never started) TalkerAgent. LiveKit's
default llm_node (Agent.default.llm_node, what the talker hands each request to) is replaced
by a recorder, so the tests see exactly what would reach the LLM.
"""

from __future__ import annotations

import asyncio
import logging
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from livekit.agents import Agent, llm  # noqa: E402

from interview.framework import render_move, startup_prompt  # noqa: E402
from interview.livekit_glue import TalkerAgent  # noqa: E402
from interview.runner import PlannerRunner  # noqa: E402
from interview.state import Move, PlannerState  # noqa: E402
from interview.talker_cascade import (  # noqa: E402
    MOVE_MSG_ID,
    CascadeTalker,
    attach,
    inject_move,
)


def run(coro):
    return asyncio.run(coro)


class FakePlanner:
    def __init__(self, delay: float = 0.0):
        self.delay = delay
        self.calls = 0

    async def plan(self, transcript, state, partial_user_text=None):
        n = self.calls
        self.calls += 1
        await asyncio.sleep(self.delay)
        new = PlannerState.from_dict(state.to_dict())
        new.phase = "themes"
        return Move(phase="themes", goal=f"goal {n}", question_type="probing"), new


class FakeSession:
    def __init__(self):
        self.handlers: dict[str, list] = {}
        self.said: list[tuple[str, bool]] = []
        self.shutdowns: list[bool] = []

    def on(self, event, cb=None):
        self.handlers.setdefault(event, []).append(cb)
        return cb

    def off(self, event, cb):
        self.handlers.get(event, []).remove(cb)

    def emit(self, event, ev):
        for cb in list(self.handlers.get(event, [])):
            cb(ev)

    def say(self, text, *, add_to_chat_ctx=True, **_):
        self.said.append((text, add_to_chat_ctx))
        return SimpleNamespace(done=lambda: False)

    def shutdown(self, *, drain=True):
        self.shutdowns.append(drain)
        self.emit("close", SimpleNamespace())


class RecordingAgent(TalkerAgent):
    """A TalkerAgent with no node overrides; `seen` / `turn_hook_calls` are filled by the
    patched LiveKit defaults below."""

    def __init__(self, instructions: str | None = None):
        super().__init__(instructions=startup_prompt() if instructions is None else instructions)
        self.seen: list[llm.ChatContext] = []
        self.turn_hook_calls = 0


@pytest.fixture(autouse=True)
def record_livekit_defaults(monkeypatch):
    """Agent.default.llm_node needs a running activity; record what reaches it instead. Also
    count calls of the base Agent.on_user_turn_completed (a no-op in LiveKit)."""

    def default_llm_node(agent, chat_ctx, tools, model_settings):
        agent.seen.append(chat_ctx)
        return "reply"

    async def base_turn_completed(self, turn_ctx, new_message):
        self.turn_hook_calls += 1

    monkeypatch.setattr(Agent.default, "llm_node", staticmethod(default_llm_node))
    monkeypatch.setattr(Agent, "on_user_turn_completed", base_turn_completed)


def history(*turns: tuple[str, str]) -> llm.ChatContext:
    ctx = llm.ChatContext.empty()
    ctx.add_message(role="system", content=["SYSTEM PROMPT"])
    for role, text in turns:
        ctx.add_message(role=role, content=[text])
    return ctx


def move_notes(ctx: llm.ChatContext) -> list:
    return [it for it in ctx.items if str(it.id).startswith(MOVE_MSG_ID)]


def setup(planner_delay: float = 0.0, **kw):
    session = FakeSession()
    agent = RecordingAgent()
    runner = PlannerRunner(FakePlanner(planner_delay), debounce=10)
    talker = attach(session, agent, runner, **kw)
    return session, agent, runner, talker


# --------------------------------------------------------------------------
# install + injection
# --------------------------------------------------------------------------
def test_install_hooks_talker_through_subclass_overrides():
    session, agent, runner, talker = setup()
    assert agent.instructions == startup_prompt()  # unchanged: built with it
    assert agent.talker is talker
    # no instance-attribute patching: LiveKit calls the class's overrides
    assert "llm_node" not in vars(agent) and "on_user_turn_completed" not in vars(agent)
    assert type(agent).llm_node is TalkerAgent.llm_node
    assert type(agent).on_user_turn_completed is TalkerAgent.on_user_turn_completed
    assert session.handlers["conversation_item_added"]
    ctx = history(("user", "hi"))
    agent.llm_node(ctx, [], None)
    assert agent.seen[-1] is not ctx and move_notes(agent.seen[-1])  # went through the talker


def test_without_talker_nodes_are_livekit_defaults():
    agent = RecordingAgent("OLD PROMPT")
    ctx = history(("user", "hi"))
    assert agent.talker is None
    assert agent.llm_node(ctx, [], None) == "reply"
    assert agent.seen == [ctx]  # the very same context, nothing injected

    async def go():
        await agent.on_user_turn_completed(ctx, llm.ChatMessage(role="user", content=["hi"]))

    run(go())
    assert agent.turn_hook_calls == 1


def test_install_needs_a_talker_agent_and_warns_on_other_instructions(caplog):
    with pytest.raises(TypeError):
        attach(FakeSession(), Agent(instructions="x"), PlannerRunner(FakePlanner(), debounce=10))
    caplog.set_level(logging.WARNING, logger="onboarding.planner")
    agent = RecordingAgent("OLD PROMPT")
    attach(FakeSession(), agent, PlannerRunner(FakePlanner(), debounce=10))
    assert "startup_prompt" in caplog.text
    assert agent.instructions == "OLD PROMPT"  # the talker never rewrites instructions


def test_llm_node_injects_one_note_after_last_user_message_on_a_copy():
    session, agent, runner, talker = setup()
    runner.planned_on = lambda text: True  # planned on these words (no stale line)
    ctx = history(("assistant", "Hi, I'm Mia. Ready?"), ("user", "Yes, I'm ready."))
    before = [it.id for it in ctx.items]
    assert agent.llm_node(ctx, [], None) == "reply"
    sent = agent.seen[-1]
    assert [it.id for it in ctx.items] == before  # caller's context untouched
    notes = move_notes(sent)
    assert len(notes) == 1
    assert sent.items[-1] is notes[0]
    assert sent.items[-2].role == "user"
    assert notes[0].role == "system"
    assert notes[0].text_content == render_move(runner.latest_move())
    assert sent.items[0].text_content == "SYSTEM PROMPT"


def test_note_goes_after_user_message_even_if_items_follow():
    ctx = history(("user", "hello"))
    ctx.add_message(role="system", content=["per-call instructions"])
    out = inject_move(ctx, Move(goal="x"), 1)
    roles = [(it.role, str(it.id).startswith(MOVE_MSG_ID)) for it in out.items]
    assert roles == [("system", False), ("user", False), ("system", True), ("system", False)]


def test_greeting_without_user_message_appends_at_end_and_replaces_old_note():
    ctx = history()
    ctx.add_message(role="system", content=["Greet the user"])
    once = inject_move(ctx, Move(goal="a"), 0)
    twice = inject_move(once, Move(goal="b"), 0)
    notes = move_notes(twice)
    assert len(notes) == 1 and "b" in notes[0].text_content
    assert twice.items[-1] is notes[0]


def test_google_format_keeps_system_prompt_and_puts_note_last():
    from livekit.agents.llm._provider_format import google as gfmt

    session, agent, runner, talker = setup()
    for user in ("Yes, ready.", "I'm Tom, I work night shifts."):
        ctx = history(("assistant", "Hi, I'm Mia."), ("user", user))
        agent.llm_node(ctx, [], None)
    systems, lasts = [], []
    for sent in agent.seen:
        turns, data = gfmt.to_chat_ctx(sent)
        systems.append(data.system_messages)
        lasts.append(turns[-1])
    assert systems[0] == systems[1] == ["SYSTEM PROMPT"]
    assert all(t["role"] == "user" for t in lasts)
    assert "<instructions>" in lasts[0]["parts"][-1]["text"]
    assert "Private note" in lasts[0]["parts"][-1]["text"]


def test_injection_failure_falls_back_to_plain_reply(monkeypatch):
    session, agent, runner, talker = setup()

    def boom(_ctx):
        raise RuntimeError("x")

    monkeypatch.setattr(talker, "prepare", boom)
    ctx = history(("user", "hi"))
    assert agent.llm_node(ctx, [], None) == "reply"
    assert agent.seen[-1] is ctx


# --------------------------------------------------------------------------
# snapshot
# --------------------------------------------------------------------------
def test_snapshot_same_turn_same_words_keeps_move():
    session, agent, runner, talker = setup()
    runner._move = Move(goal="first")
    ctx = history(("assistant", "hi"), ("user", "I like hiking."))
    agent.llm_node(ctx, [], None)  # preemptive draft
    runner._move = Move(goal="second")  # a newer move lands meanwhile
    agent.llm_node(history(("assistant", "hi"), ("user", "I like hiking")), [], None)  # final
    texts = [move_notes(c)[0].text_content for c in agent.seen]
    assert "first" in texts[0] and "first" in texts[1]
    # the user kept talking: new words in the same turn get the newest move
    agent.llm_node(history(("assistant", "hi"), ("user", "I like hiking and climbing.")), [], None)
    assert "second" in move_notes(agent.seen[-1])[0].text_content
    # next turn: newest move
    runner._move = Move(goal="third")
    agent.llm_node(
        history(("assistant", "hi"), ("user", "I like hiking."), ("assistant", "nice"), ("user", "yes")),
        [],
        None,
    )
    assert "third" in move_notes(agent.seen[-1])[0].text_content


# --------------------------------------------------------------------------
# blocking
# --------------------------------------------------------------------------
def test_no_block_passes_through():
    async def go():
        session, agent, runner, talker = setup()
        ctx = history(("assistant", "hi"))
        before = [it.id for it in ctx.items]
        await agent.on_user_turn_completed(ctx, llm.ChatMessage(role="user", content=["hey"]))
        assert agent.turn_hook_calls == 1
        assert [it.id for it in ctx.items] == before
        assert session.said == [] and talker.stats["blocks"] == 0
        await runner.aclose()

    run(go())


def test_block_plays_bridge_and_uses_fresh_move():
    async def go():
        session, agent, runner, talker = setup(planner_delay=0.15, block_timeout=1.0, bridge_after=0.05)
        runner._move = Move(transition="bridge", goal="stale")
        runner.on_user_final("I think that's me covered.")
        runner._tasks.clear()  # pretend the speculative run was lost, so fresh_move starts one
        runner._started.clear()
        assert runner.should_block()
        ctx = history(("assistant", "hi"))
        t0 = time.monotonic()
        await agent.on_user_turn_completed(ctx, llm.ChatMessage(role="user", content=["x"]))
        waited = time.monotonic() - t0
        assert waited < 1.0
        assert len(session.said) == 1 and session.said[0][1] is False  # not in chat history
        assert runner.latest_move().goal.startswith("goal")
        assert agent.turn_hook_calls == 1
        assert move_notes(ctx) == []  # no draft to invalidate
        agent.llm_node(history(("assistant", "hi"), ("user", "x")), [], None)
        assert runner.latest_move().goal in move_notes(agent.seen[-1])[0].text_content
        await runner.aclose()

    run(go())


def test_block_never_exceeds_timeout():
    async def go():
        session, agent, runner, talker = setup(planner_delay=5.0, block_timeout=0.2, bridge_after=0.05)
        runner._move = Move(ask_permission=True, goal="stale")
        runner.on_user_partial("well")
        t0 = time.monotonic()
        await agent.on_user_turn_completed(history(), llm.ChatMessage(role="user", content=["well"]))
        assert time.monotonic() - t0 < 0.35
        assert runner.latest_move().goal == "stale"
        assert talker.block_log[-1]["fresh"] is False
        await runner.aclose()

    run(go())


def test_fast_fresh_move_needs_no_bridge():
    async def go():
        session, agent, runner, talker = setup(planner_delay=0.0, block_timeout=1.0, bridge_after=0.2)
        runner._move = Move(transition="explicit")
        runner.on_user_partial("done")
        await agent.on_user_turn_completed(history(), llm.ChatMessage(role="user", content=["done"]))
        assert session.said == []
        await runner.aclose()

    run(go())


def test_block_invalidates_draft_that_used_an_older_move():
    async def go():
        session, agent, runner, talker = setup(planner_delay=0.05, block_timeout=1.0, bridge_after=0.5)
        runner._move = Move(transition="bridge", goal="stale")
        # preemptive draft for turn 1 runs the stale move
        agent.llm_node(history(("assistant", "hi"), ("user", "ok")), [], None)
        assert "stale" in move_notes(agent.seen[-1])[0].text_content
        runner.on_user_partial("ok")
        turn_ctx = history(("assistant", "hi"))
        await agent.on_user_turn_completed(turn_ctx, llm.ChatMessage(role="user", content=["ok"]))
        fresh = runner.latest_move()
        assert fresh.goal != "stale"
        assert len(move_notes(turn_ctx)) == 1  # changes turn_ctx -> LiveKit drops the draft
        assert talker.stats["invalidated"] == 1
        # the regenerated reply (turn_ctx + user message) gets one note, the fresh one, last
        regen = turn_ctx.copy()
        regen.items.append(llm.ChatMessage(role="user", content=["ok"]))
        agent.llm_node(regen, [], None)
        sent = agent.seen[-1]
        notes = move_notes(sent)
        assert len(notes) == 1 and fresh.goal in notes[0].text_content
        assert sent.items[-1] is notes[0] and sent.items[-2].role == "user"
        await runner.aclose()

    run(go())


# --------------------------------------------------------------------------
# rule check, close move, mode hook
# --------------------------------------------------------------------------
def test_rule_violations_are_logged(caplog):
    session, agent, runner, talker = setup()
    caplog.set_level(logging.WARNING, logger="onboarding.planner")
    item = lambda role, text: SimpleNamespace(item=llm.ChatMessage(role=role, content=[text]))  # noqa: E731
    session.emit("conversation_item_added", item("user", "I'm Tom."))
    session.emit("conversation_item_added", item("assistant", "Nice to meet you, Tom! Where do you live?"))
    assert talker.stats["violations"] == 0
    session.emit("conversation_item_added", item("assistant", "What city? And how old are you?"))
    assert talker.stats["violations"] == 1
    assert "multiple_questions" in caplog.text


def test_close_move_renders_goodbye():
    session, agent, runner, talker = setup()
    runner._move = Move(mode="close", goal="explain the app is 18+ only and say goodbye kindly")
    agent.llm_node(history(("user", "I'm 16.")), [], None)
    note = move_notes(agent.seen[-1])[0].text_content
    assert "goodbye" in note.lower() and "Ask no new questions" in note


def test_pipeline_attach_planner_modes():
    import modes.pipeline as pipeline

    assert pipeline.planner_instructions("on") == startup_prompt()
    assert pipeline.planner_instructions("shadow") is None
    assert pipeline.planner_instructions("off") is None
    for mode in ("shadow", "off"):
        session, agent = FakeSession(), RecordingAgent("OLD PROMPT")
        runner = PlannerRunner(FakePlanner(), debounce=10)
        pipeline.attach_planner(session, agent, runner, mode)
        assert agent.instructions == "OLD PROMPT"
        assert agent.talker is None and session.handlers == {}
    session, agent = FakeSession(), RecordingAgent()
    pipeline.attach_planner(session, agent, PlannerRunner(FakePlanner(), debounce=10), "on")
    assert agent.instructions == startup_prompt()
    assert isinstance(agent.talker, CascadeTalker)
    assert "llm_node" not in vars(agent)


def test_block_keeps_draft_whose_final_words_used_the_fresh_move():
    """Two drafts in one turn: 'Yes.' ran a stale move, 'Yes, I'm ready.' ran the newer one.
    LiveKit only reuses the newest draft, so the stale earlier one must not invalidate it."""

    async def go():
        session, agent, runner, talker = setup(planner_delay=5.0, block_timeout=0.1, bridge_after=0.5)
        runner._move = Move(transition="bridge", goal="stale")
        agent.llm_node(history(("assistant", "hi"), ("user", "Yes.")), [], None)
        runner._move = Move(transition="bridge", goal="newer")  # speculative run landed
        agent.llm_node(history(("assistant", "hi"), ("user", "Yes, I'm ready.")), [], None)
        runner.on_user_partial("Yes, I'm ready.")
        assert runner.should_block()
        turn_ctx = history(("assistant", "hi"))
        await agent.on_user_turn_completed(
            turn_ctx, llm.ChatMessage(role="user", content=["Yes, I'm ready."])
        )
        assert runner.latest_move().goal == "newer"  # fresh run timed out
        assert move_notes(turn_ctx) == [] and talker.stats["invalidated"] == 0
        assert talker.block_log[-1]["invalidated_draft"] is False
        await runner.aclose()

    run(go())


def test_bridging_flag_follows_bridge_handle():
    session, agent, runner, talker = setup()
    assert talker.bridging is False
    talker._bridge()
    assert talker.bridging is True
    talker._bridge_handle = SimpleNamespace(done=lambda: True)
    assert talker.bridging is False


def item_ev(role, text, interrupted=False):
    return SimpleNamespace(item=llm.ChatMessage(role=role, content=[text], interrupted=interrupted))


def test_close_move_ends_call_after_finished_goodbye():
    session, agent, runner, talker = setup()
    runner._move = Move(mode="close", goal="explain 18+ only and say goodbye")
    agent.llm_node(history(("user", "I'm 16.")), [], None)
    session.emit("conversation_item_added", item_ev("user", "I'm 16."))
    # interrupted goodbye: the call goes on
    session.emit("conversation_item_added", item_ev("assistant", "Oh, sorry, this app", True))
    assert session.shutdowns == []
    session.emit("conversation_item_added", item_ev("assistant", "This app is 18+ only. Take care, bye!"))
    assert session.shutdowns == [True]  # drain: the goodbye finishes
    session.emit("conversation_item_added", item_ev("assistant", "Bye again."))
    assert session.shutdowns == [True]  # only once


def test_interview_move_never_ends_call():
    session, agent, runner, talker = setup()
    runner._move = Move(mode="interview", goal="ask their city")
    agent.llm_node(history(("user", "I'm Tom.")), [], None)
    session.emit("conversation_item_added", item_ev("assistant", "Nice, Tom. Where are you based?"))
    assert session.shutdowns == []


def test_stale_move_gets_anchor_line_fresh_move_does_not():
    from interview.talker_cascade import STALE_LINE

    async def go():
        session, agent, runner, talker = setup(planner_delay=5.0)
        runner._move = Move(goal="planned on the previous answer")
        # the user message is committed, its planner run is still in flight -> not fresh
        runner.on_user_message("I'm 31 and live in Lisbon.")
        assert not runner.is_fresh()
        agent.llm_node(history(("assistant", "hi"), ("user", "I'm 31 and live in Lisbon.")), [], None)
        assert STALE_LINE in move_notes(agent.seen[-1])[0].text_content
        # a retry of the same request keeps the same note
        agent.llm_node(history(("assistant", "hi"), ("user", "I'm 31 and live in Lisbon.")), [], None)
        assert STALE_LINE in move_notes(agent.seen[-1])[0].text_content
        await runner.aclose()

    run(go())

    # greeting (no user message yet) and a fresh move: no stale line
    session, agent, runner, talker = setup()
    agent.llm_node(history(), [], None)
    assert STALE_LINE not in move_notes(agent.seen[-1])[0].text_content
    runner.planned_on = lambda text: True
    agent.llm_node(history(("assistant", "hi"), ("user", "ok")), [], None)
    assert STALE_LINE not in move_notes(agent.seen[-1])[0].text_content


def test_close_move_never_gets_stale_line():
    from interview.talker_cascade import STALE_LINE, move_message

    note = move_message(Move(mode="close", goal="bye"), 3, stale=True).text_content
    assert STALE_LINE not in note


def test_stale_detected_when_runner_has_not_seen_the_words_yet():
    """Text input: llm_node runs before the user item reaches the runner, so is_fresh() is
    still True for the previous input; the words the applied run saw decide."""
    from interview.talker_cascade import STALE_LINE

    session, agent, runner, talker = setup()
    runner._applied_key = (2, "assistant", "nice to meet you")
    runner.is_fresh = lambda: True
    agent.llm_node(history(("assistant", "hi"), ("user", "I live in Lisbon.")), [], None)
    assert STALE_LINE in move_notes(agent.seen[-1])[0].text_content
    runner._applied_key = (3, "user", "i live in lisbon and i'm 31")
    agent.llm_node(
        history(("assistant", "hi"), ("user", "x"), ("assistant", "y"), ("user", "I live in Lisbon, and I'm 31.")),
        [],
        None,
    )
    assert STALE_LINE not in move_notes(agent.seen[-1])[0].text_content


def test_drafts_and_spoken_reply_are_reported_separately():
    """Preemptive drafts are "talker_draft"; only the reply Mia starts saying is
    "talker_start" (once per turn)."""
    import asyncio as _a

    from interview.talker_cascade import CascadeTalker
    from interview.livekit_glue import TalkerAgent
    from interview.framework import startup_prompt
    from livekit.agents import llm as _llm

    class S:
        def __init__(self):
            self.h = {}
            self.agent_state = "listening"

        def on(self, name, cb):
            self.h.setdefault(name, []).append(cb)

        def fire(self, name, ev):
            for cb in self.h.get(name, []):
                cb(ev)

    class Ev:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    async def go():
        runner = PlannerRunner(FakePlanner(), debounce=10)
        events = []
        runner.observe(lambda k, d: events.append((k, d)))
        session = S()
        talker = CascadeTalker(session, TalkerAgent(instructions=startup_prompt()), runner).install()

        def ctx(text):
            c = _llm.ChatContext()
            c.add_message(role="assistant", content="Hi, ready?")
            c.add_message(role="user", content=text)
            return c

        talker.prepare(ctx("my name is"))  # draft 1 (user kept talking)
        talker._report_start(talker._last_used or runner.latest_move())
        talker.prepare(ctx("my name is Bob and I am sad"))  # draft 2, spoken
        talker._report_start(runner.latest_move())
        session.fire("agent_state_changed", Ev(new_state="speaking", old_state="thinking"))
        session.fire("agent_state_changed", Ev(new_state="speaking", old_state="listening"))
        await runner.aclose()
        return events

    events = _a.run(go())
    kinds = [k for k, _ in events if k.startswith("talker_")]
    assert kinds == ["talker_draft", "talker_draft", "talker_start"]
    spoken = [d for k, d in events if k == "talker_start"][0]
    assert spoken["said"] == "my name is Bob and I am sad"
