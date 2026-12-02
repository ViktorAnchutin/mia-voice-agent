"""Offline tests of the interview planner core (the Gemini call is mocked)."""

from __future__ import annotations

import asyncio
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from interview import planner_mode_for  # noqa: E402
from interview import framework  # noqa: E402
from interview.framework import render_move, startup_prompt  # noqa: E402
from interview.planner import (  # noqa: E402
    RESPONSE_SCHEMA,
    Planner,
    PlannerError,
    parse_planner_output,
)
from interview.rules import check_reply  # noqa: E402
from interview.runner import PlannerRunner  # noqa: E402
from interview.state import Acknowledge, Move, PlannerState, initial_state, opening_move  # noqa: E402


def run(coro):
    return asyncio.run(coro)


def good_output(**move_over) -> dict:
    move = {
        "rationale": "They are ready; start warm-up.",
        "mode": "interview",
        "phase": "warmup",
        "theme": "A",
        "goal": "learn their first name",
        "question_type": "introducing",
        "anchor_candidates": ["long shift"],
        "acknowledge": {"focus": "they're ready", "type": "simple"},
        "depth": "light",
        "ask_permission": False,
        "transition": "none",
    } | move_over
    state = {
        "phase": "warmup",
        "rapport": "medium",
        "covered": [],
        "in_progress": [{"theme": "A", "note": "name known"}],
        "open": ["B", "C", "D", "E"],
        "tensions": [],
        "declined": [],
        "facts": {"first_name": "Tom", "age": None},
    }
    return {"state": state, "move": move}


class FakePlanner:
    """Async planner whose runs finish when the test says so (or after a delay)."""

    def __init__(self, delay: float = 0.0, goals=None):
        self.delay = delay
        self.calls: list[dict] = []
        self.goals = goals  # optional list of per-call delays

    async def plan(self, transcript, state, partial_user_text=None):
        n = len(self.calls)
        self.calls.append({"transcript": list(transcript), "partial": partial_user_text})
        delay = self.goals[n] if self.goals and n < len(self.goals) else self.delay
        await asyncio.sleep(delay)
        move = Move(phase="themes", goal=f"goal {n}", question_type="follow_up")
        new = PlannerState.from_dict(state.to_dict())
        new.phase = "themes"
        return move, new


# --------------------------------------------------------------------------
# state
# --------------------------------------------------------------------------
def test_move_roundtrip():
    m = Move(
        phase="themes",
        theme="C",
        goal="hear about a weekend",
        question_type="specifying",
        anchor_candidates=["hiking"],
        acknowledge=Acknowledge("the hiking trip", "complex"),
        depth="medium",
        ask_permission=True,
        transition="bridge",
        rationale="x",
    )
    assert Move.from_json(m.to_json()) == m
    assert m.same_as(Move.from_dict(m.to_dict() | {"rationale": "other"}))


def test_state_roundtrip_and_defaults():
    s = initial_state()
    assert s.phase == "briefing" and s.coverage.open == ["A", "B", "C", "D", "E"]
    s.coverage.facts["age"] = 30
    s.coverage.in_progress["C"] = "has a story; meaning not confirmed"
    s.recent_moves.append({"type": "introducing", "theme": "C"})
    s.turn = 7
    assert PlannerState.from_json(s.to_json()) == s
    assert "age" not in s.missing_required()


def test_bad_move_json_is_repaired():
    issues: list[str] = []
    m = Move.from_dict(
        {
            "mode": "banana",
            "phase": "Themes",
            "question_type": "follow-up",
            "anchor_candidates": ["a", "b", "c", "d"],
            "acknowledge": "their dog",
            "depth": 3,
            "ask_permission": "yes",
            "transition": None,
        },
        issues,
    )
    assert m.mode == "interview" and m.phase == "themes" and m.question_type == "follow_up"
    assert m.anchor_candidates == ["a", "b", "c"]
    assert m.acknowledge.focus == "their dog" and m.acknowledge.type == "simple"
    assert m.depth == "light" and m.ask_permission is True and m.transition == "none"
    assert any("mode" in i for i in issues) and any("anchor" in i for i in issues)


def test_bad_state_json_is_repaired():
    issues: list[str] = []
    s = PlannerState.from_dict(
        {
            "phase": "nope",
            "rapport": "HIGH",
            "coverage": {"covered": ["A", "Z"], "in_progress": "x", "facts": {"age": "abc", "foo": 1}},
            "turn": "x",
        },
        issues,
    )
    assert s.phase == "briefing" and s.rapport == "high"
    assert s.coverage.covered == ["A"] and s.coverage.in_progress == {}
    assert s.coverage.facts["age"] is None and "foo" not in s.coverage.facts
    assert s.turn == 0 and issues


@pytest.mark.parametrize("bad", ["not json", "[1, 2]", json.dumps({"state": {}})])
def test_parse_planner_output_rejects_garbage(bad):
    with pytest.raises(ValueError):
        parse_planner_output(bad, initial_state())


def test_parse_planner_output_merges_and_guards():
    prev = initial_state()
    prev.coverage.facts["city"] = "Berlin"
    prev.coverage.declined = ["religion"]
    prev.recent_moves = [{"type": "direct", "theme": "B"}]
    prev.turn = 4
    prev.phase = "themes"
    out = good_output(phase="warmup", question_type="direct", depth="deep")
    move, state = parse_planner_output(json.dumps(out), prev)
    assert move.phase == "themes"  # phases only move forward
    assert move.question_type == "follow_up"  # never two direct in a row
    assert move.depth == "medium"  # deep needs high rapport
    assert state.coverage.facts["city"] == "Berlin" and state.coverage.facts["first_name"] == "Tom"
    assert state.coverage.declined == ["religion"]
    assert state.coverage.in_progress == {"A": "name known"}
    assert state.turn == 4 and state.recent_moves == prev.recent_moves


def test_under_18_closes():
    out = good_output()
    out["state"]["facts"]["age"] = 16
    move, state = parse_planner_output(out, initial_state())
    assert move.mode == "close" and state.under_age()


# --------------------------------------------------------------------------
# planner (Gemini mocked)
# --------------------------------------------------------------------------
class _Resp:
    def __init__(self, text):
        self.text = text
        self.usage_metadata = None


class _FakeModels:
    def __init__(self, text=None, delay=0.0, exc=None):
        self.text, self.delay, self.exc = text, delay, exc
        self.kwargs = None

    async def generate_content(self, **kw):
        self.kwargs = kw
        await asyncio.sleep(self.delay)
        if self.exc:
            raise self.exc
        return _Resp(self.text)


class _FakeClient:
    def __init__(self, models):
        self.aio = type("Aio", (), {"models": models})()


def test_planner_plan_with_mocked_gemini():
    models = _FakeModels(text=json.dumps(good_output()))
    p = Planner(client=_FakeClient(models), timeout=1)
    move, state = run(p.plan([("assistant", "Ready?"), ("user", "Yes")], initial_state(), "and"))
    assert move.phase == "warmup" and state.phase == "warmup"
    assert state.coverage.facts["first_name"] == "Tom"
    parts = models.kwargs["contents"][0]["parts"]
    # stable prefix: transcript part first, state + "decide" last
    assert parts[0]["text"].startswith("TRANSCRIPT") and "still speaking" in parts[0]["text"]
    assert parts[-1]["text"].rstrip().endswith("return the updated state.")
    cfg = models.kwargs["config"]
    assert cfg.response_mime_type == "application/json" and cfg.response_json_schema is RESPONSE_SCHEMA
    assert "nine" in cfg.system_instruction.lower() or "NINE" in cfg.system_instruction


def test_planner_timeout_and_errors_raise_planner_error():
    slow = Planner(client=_FakeClient(_FakeModels(text="{}", delay=0.5)), timeout=0.05)
    with pytest.raises(PlannerError):
        run(slow.plan([], initial_state()))
    broken = Planner(client=_FakeClient(_FakeModels(exc=RuntimeError("503"))), timeout=1)
    with pytest.raises(PlannerError):
        run(broken.plan([], initial_state()))
    garbage = Planner(client=_FakeClient(_FakeModels(text="not json")), timeout=1)
    with pytest.raises(PlannerError):
        run(garbage.plan([], initial_state()))


def test_planner_system_prompt_encodes_framework():
    from interview.planner import PLANNER_SYSTEM

    for t in framework.QUESTION_TYPE_IDS:
        assert t in PLANNER_SYSTEM
    for k in framework.THEME_IDS:
        assert f"- {k}:" in PLANNER_SYSTEM
    for f in framework.REQUIRED_FACTS:
        assert f in PLANNER_SYSTEM
    assert "18" in PLANNER_SYSTEM and 'mode="close"' in PLANNER_SYSTEM
    for n in range(1, 9):
        assert f"\n{n}. " in PLANNER_SYSTEM


# --------------------------------------------------------------------------
# runner
# --------------------------------------------------------------------------
def test_runner_starts_on_opening_move():
    r = PlannerRunner(FakePlanner())
    assert r.latest_move() == opening_move() and r.phase == "briefing"


def test_post_reply_run_and_subscribers():
    async def go():
        r = PlannerRunner(FakePlanner())
        updates = []
        r.subscribe(updates.append)
        r.on_agent_final("Hi, I'm Mia. Ready?")
        r.on_user_message("Yes, ready.")
        await asyncio.sleep(0.05)
        r.on_agent_final("Great! What's your name?")
        await asyncio.sleep(0.05)
        await r.aclose()
        return r, updates

    r, updates = run(go())
    assert [u.trigger for u in updates] == ["post_reply", "user_message", "post_reply"]
    assert updates[0].phase_changed and updates[0].previous_phase == "briefing"
    assert not updates[1].phase_changed
    assert r.state.turn == 1
    # the briefing move ran first, then the move planned after the user message
    assert r.state.recent_moves == [
        {"type": "introducing", "theme": "stay"},
        {"type": "follow_up", "theme": "stay"},
    ]
    log = r.session_log()
    assert len(log["moves"]) == 3 and log["final_state"]["turn"] == 1
    json.dumps(log)


def test_speculative_on_word_growth():
    async def go():
        fp = FakePlanner(delay=0.01)
        r = PlannerRunner(fp, debounce=10, spec_words=35)
        r.on_agent_final("Tell me about yourself.")
        await asyncio.sleep(0.03)
        n0 = len(fp.calls)
        words = " ".join(f"w{i}" for i in range(34))
        r.on_user_partial(words)
        assert len(fp.calls) == n0  # 34 words: not yet
        r.on_user_partial(words + " w34")
        await asyncio.sleep(0)
        assert len(fp.calls) == n0 + 1 and fp.calls[-1]["partial"].endswith("w34")
        r.on_user_partial(words + " w34 w35")  # +1 word: no new run
        await asyncio.sleep(0)
        assert len(fp.calls) == n0 + 1
        await r.aclose()

    run(go())


def test_speculative_on_pause_without_punctuation():
    """Flux interims have no reliable sentence ends and keep coming during silence with
    the same text: a pause is the text not changing for `debounce` s."""

    async def go():
        fp = FakePlanner()
        r = PlannerRunner(fp, debounce=0.05, spec_words=50)
        r.on_user_partial("I work as a")
        await asyncio.sleep(0.02)
        r.on_user_partial("I work as a nurse")  # still talking: debounce restarts
        for _ in range(4):  # silence: Flux repeats the same text
            await asyncio.sleep(0.02)
            r.on_user_partial("I work as a nurse")
        await asyncio.sleep(0.05)
        assert len(fp.calls) == 1 and fp.calls[0]["partial"] == "I work as a nurse"
        # the committed message with the same text doesn't plan again
        r.on_user_message("I work as a nurse.")
        await asyncio.sleep(0.02)
        assert len(fp.calls) == 1 and r.is_fresh()
        await r.aclose()

    run(go())


def test_speculative_runs_back_to_back_while_talking():
    """One speculative run at a time, never cancelled by new words; the next starts as soon
    as it finishes, on everything said so far."""

    async def go():
        fp = FakePlanner(delay=0.1)
        r = PlannerRunner(fp, debounce=10, spec_words=3)
        r.on_user_partial("one two three")
        await asyncio.sleep(0)
        first = r._spec_task
        r.on_user_partial("one two three four five six")
        r.on_user_partial("one two three four five six seven")
        await asyncio.sleep(0)
        assert r._spec_task is first and not first.cancelled() and len(fp.calls) == 1
        await asyncio.sleep(0.15)  # first done -> second starts on all seven words
        assert len(fp.calls) == 2 and fp.calls[1]["partial"].endswith("seven")
        await asyncio.sleep(0.15)
        assert r.stats["cancelled"] == 0 and r.stats["applied"] == 2
        await r.aclose()

    run(go())


def test_pause_during_busy_run_plans_after_it():
    async def go():
        fp = FakePlanner(delay=0.1)
        r = PlannerRunner(fp, debounce=0.03, spec_words=3)
        r.on_user_partial("one two three")  # run 1
        await asyncio.sleep(0)
        r.on_user_partial("one two three four")  # +1 word, then a pause while run 1 is busy
        await asyncio.sleep(0.2)
        assert len(fp.calls) == 2 and fp.calls[1]["partial"].endswith("four")
        await r.aclose()

    run(go())


def test_stale_result_is_dropped():
    async def go():
        # run 1 (post_reply) is slow, run 2 (user_message) is fast
        fp = FakePlanner(goals=[0.2, 0.01])
        r = PlannerRunner(fp)
        r.on_agent_final("Hello!")
        r.on_user_message("Hi there.")
        await asyncio.sleep(0.05)
        assert r.generation == 2 and r.latest_move().goal == "goal 1"
        await asyncio.sleep(0.25)
        assert r.generation == 2 and r.latest_move().goal == "goal 1"  # older run dropped
        assert r.stats["stale"] == 1
        await r.aclose()

    run(go())


def test_failed_run_keeps_previous_move():
    class Boom:
        async def plan(self, *a):
            raise RuntimeError("down")

    async def go():
        r = PlannerRunner(Boom())
        before = r.latest_move()
        r.on_agent_final("Hello!")
        await asyncio.sleep(0.01)
        assert r.latest_move() is before and r.stats["failed"] == 1
        await r.aclose()

    run(go())


def test_fresh_move_waits_and_times_out():
    async def go():
        fp = FakePlanner(delay=0.05)
        r = PlannerRunner(fp, debounce=10)
        r.on_user_message("I'm ready.")
        m = await r.fresh_move(1.0)
        assert m.goal == "goal 0" and r.is_fresh()
        assert await r.fresh_move(0.01) is m  # already fresh: immediate

        slow = PlannerRunner(FakePlanner(delay=1.0), debounce=10)
        before = slow.latest_move()
        slow.on_user_message("Hi")
        t0 = asyncio.get_running_loop().time()
        m2 = await slow.fresh_move(0.05)
        assert m2 is before and asyncio.get_running_loop().time() - t0 < 0.5
        await slow.aclose()

        # nothing in flight for the newest input: fresh_move starts a run itself
        r2 = PlannerRunner(FakePlanner(delay=0.01), debounce=10)
        r2.on_user_partial("so yeah")
        m3 = await r2.fresh_move(0.5)
        assert m3.goal == "goal 0"
        await r.aclose()
        await r2.aclose()

    run(go())


def test_planned_on_matches_the_words_the_applied_run_saw():
    async def go():
        r = PlannerRunner(FakePlanner(delay=0.01), debounce=10)
        assert not r.planned_on("")  # opening move: planned on nothing
        r.on_user_message("I'm 31, and I live in Lisbon.")
        assert not r.planned_on("I'm 31, and I live in Lisbon.")  # run still in flight
        await r.fresh_move(1.0)
        assert r.planned_on("I'm 31, and I live in Lisbon.")
        assert r.planned_on("i'm 31 and i live in lisbon")  # case and punctuation ignored
        assert not r.planned_on("I'm 31.")
        # new words that haven't reached the runner yet (text input): is_fresh() still says
        # True for the old input, planned_on says the move is from older words
        assert r.is_fresh() and not r.planned_on("Actually I live in Porto.")
        # a post-reply run is planned on Mia's words, not on any user text
        r.on_agent_final("Lisbon, lovely!")
        await r.fresh_move(1.0)
        assert not r.planned_on("I'm 31, and I live in Lisbon.")
        await r.aclose()

    run(go())


def test_should_block():
    async def go():
        r = PlannerRunner(FakePlanner(delay=0.5), debounce=10)
        assert not r.should_block()  # opening move, nothing to wait for
        r._move = Move(transition="bridge")
        r.on_user_partial("hmm")
        assert r.should_block()
        r._move = Move(ask_permission=True)
        assert r.should_block()
        r._move = Move()
        assert not r.should_block()
        s = r.state
        s.phase = "themes"
        s.coverage.covered = ["A", "B", "C", "D"]
        for k in framework.REQUIRED_FACTS:
            s.coverage.facts[k] = 30 if k == "age" else "x"
        assert r.should_block()  # debrief due
        await r.aclose()

    run(go())


def test_agent_final_commits_uncommitted_user_text():
    async def go():
        fp = FakePlanner()
        r = PlannerRunner(fp, debounce=10)
        r.on_user_final("I'm Tom.")
        r.on_agent_final("Nice to meet you, Tom!")
        r.on_user_message("I'm Tom.")  # arrives late: not duplicated
        await asyncio.sleep(0.02)
        assert r.transcript == [("user", "I'm Tom."), ("assistant", "Nice to meet you, Tom!")]
        await r.aclose()

    run(go())


def test_async_subscriber_and_unsubscribe():
    async def go():
        r = PlannerRunner(FakePlanner())
        got = []

        async def cb(u):
            got.append(u.generation)

        unsub = r.subscribe(cb)
        r.on_agent_final("Hello")
        await asyncio.sleep(0.02)
        unsub()
        r.on_agent_final("Again")
        await asyncio.sleep(0.02)
        await r.aclose()
        return got

    assert run(go()) == [1]


# --------------------------------------------------------------------------
# framework + rules
# --------------------------------------------------------------------------
def test_startup_prompt_has_all_snippets():
    p = startup_prompt()
    assert framework.TALKER_BASE in p
    for t in framework.QUESTION_TYPE_IDS:
        assert framework.TYPE_SNIPPETS[t] in p
    for ph in framework.PHASES:
        assert framework.PHASE_SNIPPETS[ph] in p


def test_render_move_full_and_compact():
    m = Move(
        phase="themes",
        theme="C",
        goal="hear one concrete example of what an adventurous weekend looked like for them recently "
        "and why it mattered to them so much",
        question_type="specifying",
        anchor_candidates=["climbing in the Alps with my brother last summer", "adventurous", "free"],
        acknowledge=Acknowledge("the feeling of freedom they described after the climb", "complex"),
        depth="medium",
        ask_permission=True,
        transition="bridge",
        rationale="SECRET RATIONALE",
    )
    full = render_move(m)
    assert framework.TYPE_SNIPPETS["specifying"] in full and "SECRET" not in full
    compact = render_move(m, compact=True)
    assert "SECRET" not in compact and "[specifying]" in compact and "[themes]" in compact
    assert len(compact) < 450, len(compact)
    close = render_move(Move(mode="close", goal="say goodbye"), compact=True)
    assert "[close]" in close
    assert "Ask no new questions" in render_move(Move(mode="close"))


def test_check_reply():
    assert check_reply("Oh, a nurse! That sounds intense. What do you love about it?", "I'm a nurse") == []
    assert "multiple_questions" in check_reply("Nice! Where do you live? And how old are you?")
    assert "leak:theme" in check_reply("Let's move to the next theme.")
    assert "leak:follow_up" in check_reply("Here is a follow_up for you.")
    assert check_reply("I'd love to move to Berlin someday.") == []  # "move" alone is fine
    assert "too_long" in check_reply("One. Two. Three. Four.")
    assert "form_language" in check_reply("Next question: on a scale of 1 to 10, how tidy are you?")
    assert "claims_human" in check_reply("Of course I'm a real person!")
    assert "no_acknowledgement" in check_reply("What city are you in?", "I love dogs")
    assert check_reply("What city are you in?") == []  # no user words to acknowledge


def test_planner_mode_for(monkeypatch):
    monkeypatch.delenv("PLANNER", raising=False)
    assert planner_mode_for({}) == "off"
    assert planner_mode_for({"planner": "shadow"}) == "shadow"
    assert planner_mode_for({"planner": "bogus"}) == "off"
    monkeypatch.setenv("PLANNER", "on")
    assert planner_mode_for(None) == "on"
    assert planner_mode_for({"planner": "off"}) == "off"
    monkeypatch.setenv("PLANNER", "weird")
    assert planner_mode_for({}) == "off"


def test_core_modules_do_not_import_livekit():
    import interview.framework
    import interview.planner
    import interview.rules
    import interview.runner
    import interview.state

    for mod in (interview.framework, interview.planner, interview.rules, interview.runner, interview.state):
        src = Path(mod.__file__).read_text()
        assert not re.search(r"^\s*(?:from|import)\s+livekit", src, re.M), mod.__name__


def test_observers_get_run_and_move_events():
    """The live planner panel (agent.py stream_planner) relies on these events."""

    async def go():
        r = PlannerRunner(FakePlanner(goals=[0.05, 0.01]), debounce=10)
        events = []
        r.observe(lambda kind, data: events.append((kind, data)))
        assert r.generation_of(r.latest_move()) == 0
        r.on_agent_final("Hi, I'm Mia. Ready?")  # run 1, slow
        await asyncio.sleep(0.01)
        r.on_user_message("Yes, ready.")  # run 2, fast: lands first, so run 1 is stale
        await asyncio.sleep(0.1)
        r.emit("talker_reply", {"gen": r.generation_of(r.latest_move())})
        await r.aclose()
        return r, events

    r, events = run(go())
    kinds = [k for k, _ in events]
    assert kinds.count("run_start") == 2 and kinds.count("run_end") == 2
    ends = {d["gen"]: d["status"] for k, d in events if k == "run_end"}
    assert ends == {1: "stale", 2: "applied"}
    moves = [d for k, d in events if k == "move"]
    assert [m["gen"] for m in moves] == [2]
    assert moves[0]["move"]["goal"] == "goal 1" and "missing" in moves[0] and "state" in moves[0]
    assert events[-1] == ("talker_reply", {"gen": 2})
    json.dumps([d for _, d in events])


def test_coverage_of_user_words():
    async def go():
        r = PlannerRunner(FakePlanner(), debounce=0.03, spec_words=50)
        assert r.coverage_of("anything") == 0.0  # opening move: planned before any words
        r.on_user_partial("I work as a nurse")
        await asyncio.sleep(0.1)  # pause -> speculative run on these 5 words
        assert r.coverage_of("I work as a nurse.") == 1.0
        assert r.coverage_of("I work as a nurse in Berlin mostly at night") == 0.5
        assert r.coverage_of("Something else entirely") == 0.0
        await r.aclose()

    run(go())


def test_coverage_tolerates_revised_words():
    """Flux often changes the last word or two when it finalises the turn."""

    async def go():
        r = PlannerRunner(FakePlanner(), debounce=0.03, spec_words=50)
        r.on_user_partial("my first name is Bob but I'm very sad you know there are not many good thing")
        await asyncio.sleep(0.1)
        final = ("My first name is Bob, but I'm very sad. You know, there are not many good things "
                 "happening right now in my life.")
        cov = r.coverage_of(final)
        assert 0.6 < cov < 0.8, cov
        assert r.planned_text().startswith("my first name is Bob")
        assert r.coverage_of("Totally different words from another turn here") == 0.0
        await r.aclose()

    run(go())
