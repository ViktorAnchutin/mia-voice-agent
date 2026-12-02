"""Offline tests of the GPT-Live talker (interview/talker_gptlive.py) with fake sessions."""

from __future__ import annotations

import asyncio
import logging
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from interview import talker_gptlive as tg  # noqa: E402
from interview.framework import PHASE_SNIPPETS, render_move, startup_prompt  # noqa: E402
from interview.runner import PlannerRunner  # noqa: E402
from interview.state import Move, PlannerState  # noqa: E402


class Emitter:
    def __init__(self) -> None:
        self.handlers: dict[str, list] = {}

    def on(self, event, cb):
        self.handlers.setdefault(event, []).append(cb)
        return cb

    def off(self, event, cb):
        if cb in self.handlers.get(event, []):
            self.handlers[event].remove(cb)

    def emit(self, event, *args):
        for cb in list(self.handlers.get(event, [])):
            cb(*args)


class FakeSession(Emitter):
    def __init__(self) -> None:
        super().__init__()
        self.agent_state = "listening"
        self.user_state = "listening"

    def set_state(self, state: str) -> None:
        old, self.agent_state = self.agent_state, state
        self.emit("agent_state_changed", SimpleNamespace(old_state=old, new_state=state))


class FakeDuplex(Emitter):
    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, str]] = []

    def append_thinking(self, text):
        self.calls.append(("thinking", text))

    def append_instructions(self, text):
        self.calls.append(("instructions", text))

    def append_commentary(self, text):
        self.calls.append(("commentary", text))


class FakeAgent:
    def __init__(self, instructions: str | None = None) -> None:
        # agent.py builds the agent with modes.duplex.planner_instructions(mode) or INSTRUCTIONS
        self.instructions = startup_prompt() if instructions is None else instructions
        self.duplex: FakeDuplex | None = None

    @property
    def duplex_session(self):
        if self.duplex is None:
            raise RuntimeError("no duplex session")
        return self.duplex


class FakePlanner:
    model = "fake"

    def __init__(self) -> None:
        self.queue: list[tuple[Move, PlannerState]] = []

    async def plan(self, transcript, state, partial=None):
        await asyncio.sleep(0)
        return self.queue.pop(0)


def mv(**kw) -> Move:
    base = dict(phase="warmup", theme="A", goal="learn their first name", question_type="introducing")
    return Move(**(base | kw))


def st(phase: str) -> PlannerState:
    return PlannerState(phase=phase)


def setup(mode="on", started=True, timeout=0.05):
    session, agent = FakeSession(), FakeAgent()
    planner = FakePlanner()
    runner = PlannerRunner(planner, debounce=0.01)
    talker = tg.attach(session, agent, runner, mode, phase_wait_timeout=timeout)
    if started:
        agent.duplex = FakeDuplex()
    return session, agent, planner, runner, talker


async def push(runner, planner, move, phase, text="hi there"):
    planner.queue.append((move, st(phase)))
    runner.on_agent_final(text)
    for _ in range(5):
        await asyncio.sleep(0)


def run(coro):
    return asyncio.run(coro)


# ----------------------------------------------------------------------
def test_duplex_planner_instructions_only_when_on():
    import modes.duplex as duplex

    assert duplex.planner_instructions("on") == startup_prompt()
    assert len(startup_prompt()) / 4 < 16000
    assert duplex.planner_instructions("shadow") is None
    assert duplex.planner_instructions("off") is None


def test_attach_never_touches_instructions_and_warns_if_not_startup_prompt(caplog):
    caplog.set_level(logging.WARNING, logger="onboarding.planner.gptlive")
    _, agent, *_ = setup("on", started=False)
    assert agent.instructions == startup_prompt() and caplog.text == ""
    session, agent2 = FakeSession(), FakeAgent("OLD")
    tg.attach(session, agent2, PlannerRunner(FakePlanner(), debounce=0.01), "on")
    assert agent2.instructions == "OLD" and "startup_prompt" in caplog.text
    caplog.clear()
    tg.attach(FakeSession(), FakeAgent("OLD"), PlannerRunner(FakePlanner(), debounce=0.01), "shadow")
    assert caplog.text == ""  # shadow: the default INSTRUCTIONS are expected


def test_thinking_per_changed_move_and_dedup():
    async def main():
        session, agent, planner, runner, _ = setup()
        m = mv()
        await push(runner, planner, m, "warmup", "a")
        await push(runner, planner, mv(), "warmup", "b")  # same move -> no second thinking
        await push(runner, planner, mv(question_type="follow_up"), "warmup", "c")
        thinking = [t for k, t in agent.duplex.calls if k == "thinking"]
        assert thinking == [render_move(m, compact=True), render_move(mv(question_type="follow_up"), compact=True)]
        await runner.aclose()

    run(main())


def test_phase_instruction_on_phase_change_and_waits_for_mia_to_stop():
    async def main():
        session, agent, planner, runner, _ = setup(timeout=5)
        session.agent_state = "speaking"
        await push(runner, planner, mv(), "warmup", "a")
        # thinking goes straight away, the instruction waits
        assert [k for k, _ in agent.duplex.calls] == ["thinking"]
        session.set_state("listening")
        assert agent.duplex.calls[-1] == ("instructions", f"From now on: {PHASE_SNIPPETS['warmup']}")
        await push(runner, planner, mv(phase="themes", theme="C"), "themes", "b")
        await push(runner, planner, mv(phase="themes", theme="C", goal="y"), "themes", "c")
        await push(runner, planner, mv(phase="warmup", theme="A", goal="x"), "warmup", "d")
        instr = [t for k, t in agent.duplex.calls if k == "instructions"]
        # warmup, themes (once, not again for the same phase), then warmup again on the way back
        assert instr == [tg.phase_instruction("warmup"), tg.phase_instruction("themes"), tg.phase_instruction("warmup")]
        await runner.aclose()

    run(main())


def test_phase_instruction_timeout_sends_anyway():
    async def main():
        session, agent, planner, runner, _ = setup(timeout=0.05)
        session.agent_state = "speaking"
        await push(runner, planner, mv(), "warmup", "a")
        assert not [c for c in agent.duplex.calls if c[0] == "instructions"]
        await asyncio.sleep(0.1)
        assert [c for c in agent.duplex.calls if c[0] == "instructions"]
        await runner.aclose()

    run(main())


def test_commentary_permission_debrief_close():
    async def main():
        session, agent, planner, runner, talker = setup()
        await push(runner, planner, mv(phase="themes", theme="E", goal="ask about religion", ask_permission=True), "themes", "a")
        await push(runner, planner, mv(phase="themes", theme="E", goal="ask about religion", ask_permission=True, depth="medium"), "themes", "b")
        com = [t for k, t in agent.duplex.calls if k == "commentary"]
        assert len(com) == 1 and "ask about religion" in com[0] and "skip" in com[0]
        await push(runner, planner, mv(phase="debrief", theme="stay", goal="recap"), "debrief", "c")
        await push(runner, planner, mv(mode="close", phase="debrief", goal="goodbye"), "debrief", "d")
        await push(runner, planner, mv(mode="close", phase="debrief", goal="goodbye!"), "debrief", "e")
        com = [t for k, t in agent.duplex.calls if k == "commentary"]
        # nobody is talking: the goodbye goes out with the speak-now ask
        assert com[1] == tg.DEBRIEF_COMMENTARY and com[2] == tg.CLOSE_NOW_COMMENTARY and len(com) == 3
        # no planner vocabulary in what Mia is asked to say
        for text in [*com, tg.CLOSE_COMMENTARY]:
            assert not [v for v in tg.check_reply(text) if v.startswith("leak:")], text
        await runner.aclose()

    run(main())


def test_shadow_injects_nothing():
    async def main():
        session, agent, planner, runner, talker = setup("shadow")
        await push(runner, planner, mv(ask_permission=True), "warmup", "a")
        await push(runner, planner, mv(mode="close"), "debrief", "b")
        assert agent.duplex.calls == []
        assert {k for k, _ in talker.sent} >= {"thinking", "instructions", "commentary"}
        await runner.aclose()

    run(main())


def test_before_start_queues_until_session_exists():
    async def main():
        session, agent, planner, runner, _ = setup(started=False, timeout=0.02)
        await push(runner, planner, mv(), "warmup", "a")
        agent.duplex = FakeDuplex()
        session.set_state("listening")
        kinds = [k for k, _ in agent.duplex.calls]
        assert "thinking" in kinds and "instructions" in kinds
        await runner.aclose()

    run(main())


def test_reconnect_resends_phase_rule_and_latest_move():
    async def main():
        session, agent, planner, runner, _ = setup()
        session.set_state("listening")  # binds the reconnect handler
        await push(runner, planner, mv(phase="debrief", theme="stay", goal="recap"), "debrief", "z")
        m = mv(phase="themes", theme="C", goal="hear about a weekend")
        await push(runner, planner, m, "themes", "a")  # back from debrief to themes
        agent.duplex.calls.clear()
        agent.duplex.emit("session_reconnected", object())
        assert agent.duplex.calls == [
            ("thinking", render_move(m, compact=True)),
            ("instructions", f"From now on: {PHASE_SNIPPETS['themes']}"),
        ]
        # a brand-new duplex object (new activity) is treated the same way
        agent.duplex = FakeDuplex()
        session.set_state("thinking")
        assert ("instructions", f"From now on: {PHASE_SNIPPETS['themes']}") in agent.duplex.calls
        await runner.aclose()

    run(main())


def test_rule_violations_logged_from_mia_output(caplog):
    caplog.set_level(logging.WARNING, "onboarding.planner.gptlive")

    async def main():
        session, agent, planner, runner, talker = setup()
        runner.on_user_message("I love hiking")
        bad = SimpleNamespace(item=SimpleNamespace(role="assistant", text_content="What is your name? And your age?"))
        good = SimpleNamespace(item=SimpleNamespace(role="assistant", text_content="Hiking sounds lovely. Where do you go?"))
        session.emit("conversation_item_added", bad)
        session.emit("conversation_item_added", good)
        assert len(talker.violations) == 1 and "multiple_questions" in talker.violations[0]["violations"]
        logged = [r for r in caplog.records if "talker rule violations" in r.getMessage()]
        assert len(logged) == 1 and "What is your name?" in logged[0].getMessage()
        await runner.aclose()

    run(main())


def test_detach_on_close_and_failing_append_never_raises():
    async def main():
        session, agent, planner, runner, talker = setup()

        def boom(_t):
            raise RuntimeError("x")

        agent.duplex.append_thinking = boom
        await push(runner, planner, mv(), "warmup", "a")  # logged, not raised
        session.emit("close", None)
        assert talker.on_move not in runner.subscribers
        assert not session.handlers.get("agent_state_changed")
        await runner.aclose()

    run(main())


def test_duplex_mode_import_is_side_effect_free_and_has_hook():
    # a fresh interpreter: this test module itself imports talker_gptlive
    code = (
        "import sys, modes.duplex as d; "
        "assert callable(d.attach_planner); "
        "assert 'interview.talker_gptlive' not in sys.modules, 'talker imported at module load'; "
        "assert not hasattr(d, 'GPTLiveTalker') and not hasattr(d, 'attach')"
    )
    root = Path(__file__).resolve().parents[1]
    r = subprocess.run([sys.executable, "-c", code], cwd=root, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]


# ----------------------------------------------------------------------
# Speculative moves: thinking only; rules and commentary wait for committed input
# ----------------------------------------------------------------------
async def ticks(n=5):
    for _ in range(n):
        await asyncio.sleep(0)


async def speculate(runner, planner, move, phase, text):
    planner.queue.append((move, st(phase)))
    runner.on_user_partial(text)
    await asyncio.sleep(0.05)  # past the debounce: pause -> speculative run
    await ticks()


def test_speculative_close_is_not_acted_on_until_committed():
    async def main():
        session, agent, planner, runner, talker = setup()
        close = mv(mode="close", phase="debrief", goal="under 18, goodbye")
        await speculate(runner, planner, close, "debrief", "I'm 17.")
        assert runner.latest_move() is close
        kinds = [k for k, _ in agent.duplex.calls]
        assert kinds == ["thinking"]  # no rule, no goodbye from a guess
        # the user goes on: "...no, kidding, 27" -> the committed move is an interview move
        planner.queue.append((mv(phase="warmup"), st("warmup")))
        runner.on_user_final("I'm 17. No, kidding, 27.")
        session.emit("user_input_transcribed", SimpleNamespace(is_final=True, transcript="..."))
        await ticks()
        com = [t for k, t in agent.duplex.calls if k == "commentary"]
        assert com == []
        assert ("instructions", tg.phase_instruction("warmup")) in agent.duplex.calls
        assert ("instructions", tg.phase_instruction("debrief")) not in agent.duplex.calls
        await runner.aclose()

    run(main())


def test_speculative_move_confirmed_by_identical_final_transcript():
    async def main():
        session, agent, planner, runner, talker = setup()
        close = mv(mode="close", phase="debrief", goal="under 18, goodbye")
        await speculate(runner, planner, close, "debrief", "I'm 17.")
        runner.on_user_final("I'm 17")  # same words: the runner doesn't plan them again
        assert runner.is_fresh()
        session.emit("user_input_transcribed", SimpleNamespace(is_final=True, transcript="I'm 17"))
        await ticks()
        com = [t for k, t in agent.duplex.calls if k == "commentary"]
        assert com == [tg.CLOSE_NOW_COMMENTARY]
        await runner.aclose()

    run(main())


def test_close_waits_for_next_turn_while_user_talks():
    async def main():
        session, agent, planner, runner, talker = setup()
        session.user_state = "speaking"
        await push(runner, planner, mv(mode="close", phase="debrief", goal="bye"), "debrief", "a")
        assert [t for k, t in agent.duplex.calls if k == "commentary"] == [tg.CLOSE_COMMENTARY]
        await runner.aclose()

    run(main())


def test_permission_asked_once_per_topic_even_when_moves_alternate():
    async def main():
        session, agent, planner, runner, talker = setup()
        ask = dict(phase="themes", theme="E", goal="ask about religion", ask_permission=True)
        await push(runner, planner, mv(**ask), "themes", "a")
        await push(runner, planner, mv(phase="themes", theme="C", goal="weekend story"), "themes", "b")
        await push(runner, planner, mv(**ask), "themes", "c")
        # speculative ones never ask at all
        await speculate(runner, planner, mv(**(ask | {"goal": "ask about politics"})), "themes", "Sure, fine.")
        com = [t for k, t in agent.duplex.calls if k == "commentary"]
        assert len(com) == 1 and "religion" in com[0]
        await runner.aclose()

    run(main())


def test_queued_commentary_dropped_when_newer_move_no_longer_wants_it():
    async def main():
        session, agent, planner, runner, talker = setup(timeout=5)
        session.agent_state = "speaking"
        ask = dict(phase="themes", theme="E", goal="ask about religion", ask_permission=True)
        await push(runner, planner, mv(**ask), "themes", "a")
        await push(runner, planner, mv(mode="close", phase="debrief", goal="bye"), "debrief", "b")
        session.set_state("listening")
        com = [t for k, t in agent.duplex.calls if k == "commentary"]
        assert com == [tg.CLOSE_NOW_COMMENTARY]  # the stale permission ask never went out
        # and a queued ask the user already answered (no ask_permission any more) is dropped
        session2, agent2, planner2, runner2, _ = setup(timeout=5)
        session2.agent_state = "speaking"
        await push(runner2, planner2, mv(**ask), "themes", "a")
        await push(runner2, planner2, mv(phase="themes", theme="C", goal="weekend"), "themes", "b")
        session2.set_state("listening")
        assert [t for k, t in agent2.duplex.calls if k == "commentary"] == []
        await runner.aclose()
        await runner2.aclose()

    run(main())


def test_shadow_ignores_speculative_too():
    async def main():
        session, agent, planner, runner, talker = setup("shadow")
        await speculate(runner, planner, mv(mode="close", phase="debrief"), "debrief", "I'm 17.")
        assert agent.duplex.calls == []
        assert [k for k, _ in talker.sent] == ["thinking"]
        await runner.aclose()

    run(main())
