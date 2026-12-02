"""PlannerRunner: runs the planner in the background and keeps the latest move.

Pure Python + asyncio (no LiveKit), so it can be tested offline with a fake planner.

Feeding it (interview/livekit_glue.py does this for an AgentSession):
    on_user_partial(text)   interim transcript of the current user answer (cumulative)
    on_user_final(text)     a final STT segment of the current user answer
    on_user_message(text)   the committed user turn (chat message)
    on_agent_final(text)    Mia's finished (or interrupted) reply -> post-reply run

Runs:
    speculative   while the user talks, continuously: as soon as SPEC_WORDS new words have
                  come in and no speculative run is in flight (one that is in flight is left
                  to finish, and the next starts right after it if words came in meanwhile),
                  or at a pause (the text hasn't changed for `debounce` s; Flux keeps sending
                  the same interim text during silence, so "no new event" never happens).
                  An STT final cancels an in-flight speculative run and plans on the final.
    user_message  when the user turn is committed and no run has seen that text yet.
    post_reply    after each of Mia's replies.
    fresh         started by fresh_move() if nothing covers the latest input.
Every run gets a generation number; a result is applied only if it is newer than the one
already applied, so a slow old run can never overwrite a newer move.
"""

from __future__ import annotations

import asyncio
import copy
import difflib
import inspect
import json
import logging
import os
import re
import time
from collections.abc import Callable
from dataclasses import dataclass

from .framework import THEME_IDS
from .state import RECENT_MOVES_KEPT, Move, PlannerState, initial_state, opening_move

logger = logging.getLogger("onboarding.planner")

PLANNER_BLOCK_TIMEOUT = float(os.getenv("PLANNER_BLOCK_TIMEOUT", "1.5"))
SPEC_WORDS = int(os.getenv("PLANNER_SPEC_WORDS", "5"))  # new words that justify a new run
DEBOUNCE = 0.6


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", text.lower()).split())


@dataclass
class MoveUpdate:
    """What subscribers get for each newly applied move."""

    move: Move
    state: PlannerState
    previous_move: Move | None
    previous_phase: str
    generation: int
    trigger: str
    latency_ms: float

    @property
    def phase(self) -> str:
        return self.move.phase

    @property
    def phase_changed(self) -> bool:
        return self.previous_phase != self.move.phase

    @property
    def changed(self) -> bool:
        """False if the talker-visible move is the same as the previous one."""
        return not self.move.same_as(self.previous_move)


Subscriber = Callable[[MoveUpdate], object]
# Observers get every runner and talker event as (kind, data): "run_start", "run_end",
# "move" (from the runner) and whatever talkers report through emit() ("talker_reply",
# "talker_block", "talker_append"). Used to stream the planner to the test page.
Observer = Callable[[str, dict], object]


class PlannerRunner:
    def __init__(
        self,
        planner,
        *,
        debounce: float = DEBOUNCE,
        spec_words: int = SPEC_WORDS,
        state: PlannerState | None = None,
        move: Move | None = None,
    ) -> None:
        self.planner = planner  # anything with `async plan(transcript, state, partial)`
        self.debounce = debounce
        self.spec_words = spec_words
        self.transcript: list[tuple[str, str]] = []
        self.state: PlannerState = state or initial_state()
        self._move: Move = move or opening_move()
        self.move_log: list[dict] = []
        self.subscribers: list[Subscriber] = []
        self.observers: list[Observer] = []
        self._gen_of: dict[int, tuple[Move, int]] = {id(self._move): (self._move, 0)}
        self.stats = {"runs": 0, "applied": 0, "stale": 0, "failed": 0, "cancelled": 0}

        self._t0 = time.monotonic()
        self._finals: list[str] = []  # final STT segments of the current user answer
        self._partial = ""  # latest interim text on top of _finals
        self._words_at_spec = 0
        self._pause_pending = False  # a pause came while a speculative run was busy
        self._debounce_handle: asyncio.TimerHandle | None = None
        self._gen = 0
        self._applied_gen = 0
        self._applied_key: tuple | None = None
        self._applied_text = ""  # the words the applied move was planned on (as heard)
        self._started: dict[tuple, int] = {}  # input key -> newest generation started on it
        self._tasks: dict[int, asyncio.Task] = {}
        self._spec_task: asyncio.Task | None = None
        self._pending_commit: str | None = None  # user text committed by on_agent_final
        self._closed = False
        self._bg: set[asyncio.Task] = set()

    # ------------------------------------------------------------------
    # Reading
    # ------------------------------------------------------------------
    def latest_move(self) -> Move:
        """The newest applied move. Treat it as immutable; snapshot it once per reply."""
        return self._move

    @property
    def phase(self) -> str:
        return self.state.phase

    @property
    def generation(self) -> int:
        return self._applied_gen

    def pending_user_text(self) -> str:
        return " ".join(s for s in [*self._finals, self._partial] if s).strip()

    def last_user_text(self) -> str:
        """The user's newest words: the answer in progress, else the last committed one."""
        pending = self.pending_user_text()
        if pending:
            return pending
        for role, text in reversed(self.transcript):
            if role == "user":
                return text
        return ""

    def subscribe(self, callback: Subscriber) -> Callable[[], None]:
        """callback(update: MoveUpdate) for every new move (sync or async). Returns an
        unsubscribe function."""
        self.subscribers.append(callback)

        def unsubscribe() -> None:
            if callback in self.subscribers:
                self.subscribers.remove(callback)

        return unsubscribe

    def observe(self, callback: Observer) -> Callable[[], None]:
        """callback(kind, data) for every event (see Observer). Returns an unsubscribe."""
        self.observers.append(callback)

        def unobserve() -> None:
            if callback in self.observers:
                self.observers.remove(callback)

        return unobserve

    def emit(self, kind: str, data: dict) -> None:
        """Report an event to the observers. Never raises."""
        for cb in list(self.observers):
            try:
                cb(kind, data)
            except Exception:
                logger.exception("planner observer failed")

    def generation_of(self, move: Move | None) -> int | None:
        """The run generation that produced this move object (0 = the opening move)."""
        if move is None:
            return None
        hit = self._gen_of.get(id(move))
        return hit[1] if hit is not None and hit[0] is move else None

    def elapsed(self) -> float:
        return round(time.monotonic() - self._t0, 3)

    # ------------------------------------------------------------------
    # Feeding
    # ------------------------------------------------------------------
    def on_user_partial(self, text: str) -> None:
        if self._closed:
            return
        text = (text or "").strip()
        changed = text != self._partial
        self._partial = text
        pending = self.pending_user_text()
        if not pending:
            return
        words = len(pending.split())
        if words - self._words_at_spec >= self.spec_words:
            self._maybe_speculate()
        if changed:  # a pause is "the text stopped changing", not "no more events"
            self._arm_debounce()

    def _spec_busy(self) -> bool:
        return self._spec_task is not None and not self._spec_task.done()

    def _maybe_speculate(self) -> None:
        """Start a speculative run on the words so far unless one is in flight (that one
        finishes first; _on_spec_done picks up words that came in meanwhile)."""
        if self._closed or self._spec_busy():
            return
        self._pause_pending = False
        pending = self.pending_user_text()
        if not pending or self._input_key() in self._started:
            return
        self._words_at_spec = len(pending.split())
        task = self._start_run("speculative", speculative=True)
        if task is not None:
            task.add_done_callback(self._on_spec_done)

    def _on_spec_done(self, _task: asyncio.Task) -> None:
        if self._closed:
            return
        pending = self.pending_user_text()
        if pending and (
            self._pause_pending or len(pending.split()) - self._words_at_spec >= self.spec_words
        ):
            self._maybe_speculate()

    def on_user_final(self, text: str) -> None:
        """A final STT segment of the current answer (may be one of several)."""
        if self._closed:
            return
        text = (text or "").strip()
        self._partial = ""
        if text:
            self._finals.append(text)
            self._cancel_debounce()
            self._words_at_spec = len(self.pending_user_text().split())
            self._start_run("user_final", speculative=True)

    def on_user_message(self, text: str) -> None:
        """The committed user turn. Its text replaces the pending STT segments."""
        if self._closed:
            return
        text = (text or "").strip()
        if not text:
            return
        if self._pending_commit is not None and _norm(text) == self._pending_commit:
            self._pending_commit = None  # already committed by on_agent_final
            return
        self._pending_commit = None
        self._commit_user(text)
        self._start_run("user_message", speculative=False)

    def on_agent_final(self, text: str) -> None:
        """Mia's reply is done (or was interrupted). Records the move she ran and plans the
        next one."""
        if self._closed:
            return
        text = (text or "").strip()
        pending = self.pending_user_text()
        if pending:  # the user message wasn't committed separately; do it now
            self._commit_user(pending)
            self._pending_commit = _norm(pending)
        if not text:
            return
        self.transcript.append(("assistant", text))
        m = self._move
        self.state.recent_moves.append({"type": m.question_type, "theme": m.theme})
        self.state.recent_moves = self.state.recent_moves[-RECENT_MOVES_KEPT:]
        self._start_run("post_reply", speculative=False)

    def _commit_user(self, text: str) -> None:
        self.transcript.append(("user", text))
        self.state.turn += 1
        self._finals.clear()
        self._partial = ""
        self._words_at_spec = 0
        self._pause_pending = False
        self._cancel_debounce()

    # ------------------------------------------------------------------
    # Debounce (pause detection)
    # ------------------------------------------------------------------
    def _arm_debounce(self) -> None:
        self._cancel_debounce()
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._debounce_handle = loop.call_later(self.debounce, self._on_pause)

    def _cancel_debounce(self) -> None:
        if self._debounce_handle is not None:
            self._debounce_handle.cancel()
            self._debounce_handle = None

    def _on_pause(self) -> None:
        self._debounce_handle = None
        if self.pending_user_text():
            if self._spec_busy():
                self._pause_pending = True  # plan these words as soon as the busy run ends
            self._maybe_speculate()  # no-op if this text is planned already or a run is busy

    # ------------------------------------------------------------------
    # Runs
    # ------------------------------------------------------------------
    def _input_key(self) -> tuple:
        """Identifies what a run would see: same content -> same key, before and after the
        pending user text is committed."""
        pending = self.pending_user_text()
        n = len(self.transcript) + (1 if pending else 0)
        if pending:
            return (n, "user", _norm(pending))
        if self.transcript:
            role, text = self.transcript[-1]
            return (n, role, _norm(text))
        return (0, "", "")

    def _start_run(self, trigger: str, speculative: bool) -> asyncio.Task | None:
        if self._closed:
            return None
        key = self._input_key()
        gen0 = self._started.get(key)
        if gen0 is not None and (gen0 <= self._applied_gen or gen0 in self._tasks):
            return self._tasks.get(gen0)  # this input is already planned or being planned
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            logger.warning("planner run (%s) skipped: no running event loop", trigger)
            return None
        self._gen += 1
        gen = self._gen
        pending = self.pending_user_text()
        transcript = list(self.transcript)
        state = copy.deepcopy(self.state)
        if speculative and self._spec_task is not None and not self._spec_task.done():
            self._spec_task.cancel()
        task = loop.create_task(self._run(gen, trigger, key, transcript, state, pending or None))
        self._tasks[gen] = task
        task.add_done_callback(lambda _t, g=gen: self._tasks.pop(g, None))
        if speculative:
            self._spec_task = task
        self._started[key] = gen
        self.stats["runs"] += 1
        self.emit(
            "run_start",
            {
                "gen": gen,
                "trigger": trigger,
                "t": self.elapsed(),
                "turn": self.state.turn,
                "partial": (pending or "")[-160:] if speculative else "",
                # the newest words this run plans on, for the panel's run details
                "last": (["user", pending] if pending else list(transcript[-1]) if transcript else None),
            },
        )
        return task

    async def _run(self, gen, trigger, key, transcript, state, partial) -> None:
        t0 = time.monotonic()
        try:
            move, new_state = await self.planner.plan(transcript, state, partial)
        except asyncio.CancelledError:
            self.stats["cancelled"] += 1
            self._emit_end(gen, "cancelled", t0)
            if self._started.get(key) == gen:
                del self._started[key]
            raise
        except Exception as e:  # keep the previous move and state
            self.stats["failed"] += 1
            self._emit_end(gen, "failed", t0)
            if self._started.get(key) == gen:
                del self._started[key]
            logger.warning("planner run %d (%s) failed, keeping previous move: %s", gen, trigger, e)
            return
        ms = (time.monotonic() - t0) * 1000
        if self._closed:
            return
        if gen <= self._applied_gen:
            self.stats["stale"] += 1
            self._emit_end(gen, "stale", t0, move)
            logger.debug("planner run %d (%s) dropped: %d already applied", gen, trigger, self._applied_gen)
            return
        self._emit_end(gen, "applied", t0)
        heard = partial if partial is not None else next(
            (t for r, t in reversed(transcript) if r == "user"), ""
        ) if key[1] == "user" else ""
        self._apply(gen, trigger, key, move, new_state, ms, partial is not None, heard)

    def _emit_end(self, gen: int, status: str, t0: float, move: Move | None = None) -> None:
        data = {"gen": gen, "status": status, "ms": round((time.monotonic() - t0) * 1000), "t": self.elapsed()}
        if move is not None:  # a dropped run's plan, so the panel can still show it
            data["move"] = move.to_dict()
        self.emit("run_end", data)

    def _apply(
        self, gen, trigger, key, move: Move, new_state: PlannerState, ms, partial, heard=""
    ) -> None:
        # The runner owns the turn count and the history of moves Mia actually ran.
        new_state.turn = self.state.turn
        new_state.recent_moves = list(self.state.recent_moves)
        prev_move, prev_phase = self._move, self.state.phase
        self._move, self.state = move, new_state
        self._applied_gen, self._applied_key = gen, key
        self._applied_text = heard or ""
        self.stats["applied"] += 1
        update = MoveUpdate(
            move=move,
            state=new_state,
            previous_move=prev_move,
            previous_phase=prev_phase,
            generation=gen,
            trigger=trigger,
            latency_ms=round(ms),
        )
        entry = {
            "gen": gen,
            "trigger": trigger,
            "t": round(time.monotonic() - self._t0, 3),
            "ms": round(ms),
            "on_partial": partial,
            "turn": new_state.turn,
            "phase_changed": update.phase_changed,
            "move": move.to_dict(),
            "state": new_state.to_dict(),
        }
        self.move_log.append(entry)
        self._gen_of[id(move)] = (move, gen)
        if len(self._gen_of) > 64:
            for k in list(self._gen_of)[: len(self._gen_of) - 64]:
                del self._gen_of[k]
        self.emit(
            "move",
            {
                **entry,
                "missing": new_state.missing_required(),
                "changed": update.changed,
                "stats": dict(self.stats),
            },
        )
        logger.info(
            "%s",
            json.dumps(
                {k: v for k, v in entry.items() if k != "state"}
                | {"rapport": new_state.rapport, "missing": new_state.missing_required()},
                ensure_ascii=False,
            ),
        )
        for cb in list(self.subscribers):
            try:
                res = cb(update)
                if inspect.isawaitable(res):
                    t = asyncio.ensure_future(res)
                    self._bg.add(t)
                    t.add_done_callback(self._bg.discard)
            except Exception:
                logger.exception("planner subscriber failed")

    # ------------------------------------------------------------------
    # For talkers
    # ------------------------------------------------------------------
    def is_fresh(self) -> bool:
        """True if the latest move was planned on the latest input."""
        return self._applied_key == self._input_key()

    def planned_on(self, user_text: str) -> bool:
        """True if the latest move was planned on a user turn with these words (compared
        normalised: case and punctuation ignored). Unlike is_fresh() this doesn't depend on
        the runner having seen the words yet, so a talker asked to reply before the user
        message reaches the runner (text input) can tell the move is from an older input."""
        key = self._applied_key
        return key is not None and key[1] == "user" and key[2] == _norm(user_text or "")

    def planned_text(self) -> str:
        """The user's words the latest move was planned on, as the STT gave them ("" if it
        was planned after Mia's reply, before any new words)."""
        return self._applied_text if self._applied_key and self._applied_key[1] == "user" else ""

    def coverage_of(self, user_text: str) -> float:
        """How much of these user words the latest move was planned on: 1.0 if planned on
        all of them, the share of words if planned while they were still talking, 0.0 if
        planned before them. Tolerant of the STT revising words when it finalises (Flux
        often changes the last word or two): the planned words only have to match these
        words mostly, in order."""
        key = self._applied_key
        target = _norm(user_text or "").split()
        if key is None or key[1] != "user" or not target:
            return 0.0
        planned = key[2].split()
        if planned == target:
            return 1.0
        if not planned:
            return 0.0
        # the planned words against the start of the final words, in order
        head = target[: len(planned) + 2]
        sm = difflib.SequenceMatcher(a=planned, b=head, autojunk=False)
        matched = sum(b.size for b in sm.get_matching_blocks())
        if matched < 0.7 * len(planned):
            return 0.0  # planned on different words (an earlier turn)
        return round(min(1.0, matched / len(target)), 2)

    async def fresh_move(self, timeout: float = PLANNER_BLOCK_TIMEOUT) -> Move:
        """Wait up to `timeout` s for a move planned on the latest input (starting a run if
        none is in flight), then return the latest move either way."""
        if self.is_fresh() or self._closed:
            return self._move
        key = self._input_key()
        target = self._started.get(key)
        if target is None or (target not in self._tasks and target > self._applied_gen):
            task = self._start_run("fresh", speculative=False)
            if task is None:
                return self._move
            target = self._started[key]
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while self._applied_gen < target:
            live = [t for g, t in self._tasks.items() if g >= target]
            remaining = deadline - loop.time()
            if not live or remaining <= 0:
                break
            await asyncio.wait(live, timeout=remaining, return_when=asyncio.FIRST_COMPLETED)
        return self._move

    def should_block(self) -> bool:
        """True when the next turn is likely a phase/topic change, so a cascade talker may
        wait briefly (fresh_move) instead of running a possibly stale move."""
        if self.is_fresh():
            return False
        m = self._move
        if m.transition != "none" or m.ask_permission:
            return True
        s = self.state
        debrief_due = (
            s.phase == "themes"
            and not s.missing_required()
            and all(t in s.coverage.covered for t in THEME_IDS[:4])
        )
        return debrief_due or s.under_age()

    def session_log(self) -> dict:
        return {
            "planner_model": getattr(self.planner, "model", None),
            "stats": dict(self.stats),
            "moves": self.move_log,
            "final_state": self.state.to_dict(),
            "final_move": self._move.to_dict(),
            "transcript": [{"role": r, "text": t} for r, t in self.transcript],
        }

    async def aclose(self) -> None:
        self._closed = True
        self._cancel_debounce()
        tasks = [*self._tasks.values(), *self._bg]
        for t in tasks:
            t.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
