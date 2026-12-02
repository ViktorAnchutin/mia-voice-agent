"""Cascade talker: puts the planner's move in front of the cascade LLM (Gemini Flash-Lite).

docs/interview-planner-spec.md section 4, "Cascade". Only used when the planner is "on":

- The agent's instructions are framework.startup_prompt() (TALKER_BASE + every phase and
  question-type snippet): agent.py builds the agent with them (modes.pipeline
  .planner_instructions). They never change during the call, so the provider can cache them.
- The agent is an interview.livekit_glue.TalkerAgent; install() sets agent.talker = self, so
  its llm_node / on_user_turn_completed overrides call this talker. llm_node: each request gets a COPY of chat_ctx with ONE system message holding render_move(snapshot),
  placed right after the last user message. LiveKit 1.9's Google formatter
  (llm/_provider_format/utils.convert_mid_conversation_instructions) turns a system message
  that isn't the first item into a user-role "<instructions>...</instructions>" note in
  place, so the note sits at the end and the cached prefix (system prompt + history) stays
  the same. The move is never written to the session's persistent chat history.
  (Accepted LiveKit dependency: checked by test_google_format_keeps_system_prompt_and_puts_note_last
  and tests/test_livekit_contract.py.)
- Snapshot: the move is read once per user turn and transcript, so every attempt at the same
  request (the preemptive draft started on Flux's eager end-of-turn, its retries for the same
  words, and the final reply when it has to be regenerated) runs the same move. A request for
  new words of the same turn (the user kept talking) reads the newest move; a draft for the
  old words is discarded by LiveKit anyway.
- Blocking: in on_user_turn_completed, when runner.should_block(), wait up to
  PLANNER_BLOCK_TIMEOUT for a fresh move; if it isn't there within BRIDGE_AFTER s, play a
  short bridge line (session.say(..., add_to_chat_ctx=False)) meanwhile. If the fresh move
  differs from the one the reusable preemptive draft (the one for the final words) used, the
  draft is invalidated (a marker in the turn's chat_ctx makes LiveKit regenerate) so the reply
  follows the fresh move.
  (Accepted LiveKit dependency: agent_activity's draft reuse check; see
  tests/test_livekit_contract.py.)
- Close: once Mia's reply under a mode="close" move has finished playing (not interrupted),
  the session is shut down (drain) and the room deleted, so the call ends after the goodbye.
- Rule check: every finished reply of Mia goes through rules.check_reply; violations are
  logged (logger "onboarding.planner"), nothing is regenerated.
"""

from __future__ import annotations

import asyncio
import json
import logging
import random
import re
import time
from typing import Any

from livekit.agents import Agent, llm

from .framework import render_move, startup_prompt
from .rules import check_reply
from .runner import PLANNER_BLOCK_TIMEOUT, PlannerRunner
from .state import Move

logger = logging.getLogger("onboarding.planner")

MOVE_MSG_ID = "planner.move"  # id prefix of the injected move note (never persisted)
BRIDGE_AFTER = 0.3  # s: if the fresh move takes longer than this, play a bridge line
BRIDGE_LINES = ("Mm, okay.", "Mm-hm.", "Right.", "Okay.", "Mm, I see.")


def _norm(text: str) -> str:
    return " ".join(re.sub(r"[^\w\s']", " ", (text or "").lower()).split())


def _is_move_msg(item: Any) -> bool:
    return getattr(item, "type", None) == "message" and str(getattr(item, "id", "")).startswith(
        MOVE_MSG_ID
    )


def _user_turn(items: list) -> tuple[int, str]:
    """(number of user messages, normalised text of the last one)."""
    n, last = 0, ""
    for it in items:
        if getattr(it, "type", None) == "message" and it.role == "user":
            n += 1
            last = it.text_content or ""
    return n, _norm(last)


# Added to the note when the move was planned before the user's newest words (no planner
# run on them had landed yet). Without it the talker echoed the previous answer's
# acknowledge focus (live check 2026-12-02). Spec section 1: the talker anchors on and
# acknowledges the latest words; the override may only make a move gentler.
STALE_LINE = (
    "- This note was planned before their newest words. Acknowledge and anchor on what they "
    "just said first; if the aim no longer fits, stay with their words instead (never go "
    "deeper or change topic on your own)."
)


def move_message(move: Move, turn: int, stale: bool = False) -> llm.ChatMessage:
    text = render_move(move)
    if stale and move.mode != "close":
        text = f"{text}\n{STALE_LINE}"
    return llm.ChatMessage(id=f"{MOVE_MSG_ID}.{turn}", role="system", content=[text])


def inject_move(
    chat_ctx: llm.ChatContext, move: Move, turn: int, stale: bool = False
) -> llm.ChatContext:
    """A copy of chat_ctx with exactly one move note, right after the last user message (at
    the end if there is none, e.g. the greeting). Any earlier move note is removed."""
    ctx = chat_ctx.copy()
    items = [it for it in ctx.items if not _is_move_msg(it)]
    idx = len(items)
    for i in range(len(items) - 1, -1, -1):
        it = items[i]
        if getattr(it, "type", None) == "message" and it.role == "user":
            idx = i + 1
            break
    items.insert(idx, move_message(move, turn, stale))
    ctx.items = items
    return ctx


class CascadeTalker:
    """Planner-driven talker for the cascade pipeline. install() hooks it into the agent."""

    def __init__(
        self,
        session: Any,
        agent: Any,
        runner: PlannerRunner,
        *,
        block_timeout: float = PLANNER_BLOCK_TIMEOUT,
        bridge_after: float = BRIDGE_AFTER,
        bridge_lines: tuple[str, ...] = BRIDGE_LINES,
    ) -> None:
        self.session = session
        self.agent = agent
        self.runner = runner
        self.block_timeout = max(0.0, block_timeout)
        self.bridge_after = bridge_after
        self.bridge_lines = bridge_lines
        # turn -> {normalised user text -> move}; only the newest turn is kept
        self._snaps: dict[int, dict[str, Move]] = {}
        self._forced: dict[int, Move] = {}  # turn -> move from a blocking wait
        # (turn, normalised user text) whose snapshot was planned before those words
        self._stale: set[tuple[int, str]] = set()
        self._last_used: Move | None = None
        self._last_note = ""  # the note text the latest request carried
        self._last_stale = False
        self._last_turn = 0
        self._start_key: tuple | None = None  # last talker_start sent: (turn, gen, stale)
        self._coverage: dict[tuple, float] = {}  # (turn, text | "*") -> share of words planned on
        self._last_coverage = 0.0
        self._heard: dict[tuple, str] = {}  # same keys: the words that move was planned on
        self._last_heard = ""
        self._last_user_raw = ""
        self._draft_info: dict | None = None  # the newest reply draft's move and timing
        self._spoken_turn = 0  # newest user turn whose spoken reply was reported
        self._bridge_handle: Any = None
        self._closing = False
        self._last_user_text = ""
        self.stats = {"requests": 0, "blocks": 0, "bridges": 0, "invalidated": 0, "violations": 0}
        self.block_log: list[dict] = []

    # ------------------------------------------------------------------
    # Install
    # ------------------------------------------------------------------
    def install(self) -> CascadeTalker:
        agent = self.agent
        if not hasattr(agent, "talker"):
            raise TypeError("the cascade talker needs a TalkerAgent (interview.livekit_glue)")
        if agent.talker is not None and agent.talker is not self:
            raise RuntimeError("the agent already has a talker")
        if agent.instructions != startup_prompt():
            logger.warning(
                "cascade talker: agent instructions aren't framework.startup_prompt(); build "
                "the agent with modes.pipeline.planner_instructions('on')"
            )
        agent.talker = self
        self.session.on("conversation_item_added", self._on_item)
        self.session.on("agent_state_changed", self._on_agent_state)
        return self

    # ------------------------------------------------------------------
    # Snapshot
    # ------------------------------------------------------------------
    def snapshot(self, turn: int, user_text: str) -> Move:
        """The move for this request: the same one for every attempt at the same turn and
        words, the one from a blocking wait if this turn had one, else the newest move."""
        if turn in self._forced:
            return self._forced[turn]
        per_turn = self._snaps.get(turn)
        if per_turn is None:
            self._snaps = {turn: {}}  # a new turn: forget older ones
            self._forced = {t: m for t, m in self._forced.items() if t >= turn}
            self._stale = {k for k in self._stale if k[0] >= turn}
            per_turn = self._snaps[turn]
        move = per_turn.get(user_text)
        if move is None:
            move = per_turn[user_text] = self.runner.latest_move()
            # LiveKit may call llm_node before the user message reaches the runner (text
            # input: generate_reply(user_input) adds the item later), when runner.is_fresh()
            # still says True for the previous input, so ask about these exact words.
            if turn > 0 and not self.runner.planned_on(user_text):
                self._stale.add((turn, user_text))
            if turn > 0:
                self._coverage = {k: v for k, v in self._coverage.items() if k[0] >= turn}
                self._coverage[(turn, user_text)] = self._words_covered(user_text)
                self._heard = {k: v for k, v in self._heard.items() if k[0] >= turn}
                self._heard[(turn, user_text)] = self._planned_text()
        return move

    def _words_covered(self, user_text: str) -> float:
        fn = getattr(self.runner, "coverage_of", None)
        try:
            return float(fn(user_text)) if callable(fn) else 0.0
        except Exception:
            return 0.0

    def _planned_text(self) -> str:
        fn = getattr(self.runner, "planned_text", None)
        try:
            return str(fn()) if callable(fn) else ""
        except Exception:
            return ""

    def is_stale(self, turn: int, user_text: str) -> bool:
        key = (turn, "*") if turn in self._forced else (turn, user_text)
        return key in self._stale

    def _runner_fresh(self) -> bool:
        try:
            return bool(self.runner.is_fresh())
        except Exception:
            return True

    def prepare(self, chat_ctx: llm.ChatContext) -> tuple[llm.ChatContext, Move]:
        items = [it for it in chat_ctx.items if not _is_move_msg(it)]
        turn, text = _user_turn(items)
        move = self.snapshot(turn, text)
        stale = self.is_stale(turn, text)
        ctx = inject_move(chat_ctx, move, turn, stale)
        for it in ctx.items:
            if _is_move_msg(it):
                self._last_note = it.text_content or ""
        self._last_stale = stale
        self._last_turn = turn
        key = (turn, "*") if turn in self._forced else (turn, text)
        self._last_coverage = 1.0 if not stale else self._coverage.get(key, 0.0)
        self._last_heard = self._heard.get(key, "")
        self._last_user_raw = next(
            (it.text_content or "" for it in reversed(items)
             if getattr(it, "type", None) == "message" and it.role == "user"),
            "",
        )
        return ctx, move

    # ------------------------------------------------------------------
    # Agent hooks (called by TalkerAgent.llm_node / on_user_turn_completed)
    # ------------------------------------------------------------------
    def llm_node(self, agent: Agent, chat_ctx: llm.ChatContext, tools: list, model_settings: Any):
        self.stats["requests"] += 1
        try:
            ctx, move = self.prepare(chat_ctx)
            self._last_used = move
            self._report_start(move)
        except Exception:  # never break a reply over the planner
            logger.exception("cascade talker: move injection failed; replying without it")
            ctx = chat_ctx
        return Agent.default.llm_node(agent, ctx, tools, model_settings)

    async def on_user_turn_completed(
        self, agent: Agent, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        try:
            await self._maybe_block(turn_ctx, new_message)
        except asyncio.CancelledError:
            raise
        except Exception:
            logger.exception("cascade talker: blocking wait failed")
        await Agent.on_user_turn_completed(agent, turn_ctx, new_message)  # the base (no-op)

    async def _maybe_block(self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage) -> None:
        if not self.runner.should_block():
            return
        self.stats["blocks"] += 1
        t0 = time.monotonic()
        loop = asyncio.get_running_loop()
        deadline = loop.time() + self.block_timeout
        fresh = asyncio.ensure_future(self.runner.fresh_move(self.block_timeout))
        bridged = None
        try:
            done, _ = await asyncio.wait({fresh}, timeout=min(self.bridge_after, self.block_timeout))
            if not done:
                bridged = self._bridge()
                remaining = max(0.0, deadline - loop.time())
                await asyncio.wait({fresh}, timeout=remaining)
        finally:
            if not fresh.done():
                fresh.cancel()  # cancels only the wait; the planner run keeps going
        move = self.runner.latest_move()
        items = [it for it in turn_ctx.items if not _is_move_msg(it)]
        turn = _user_turn(items)[0] + 1  # new_message isn't in turn_ctx yet
        # LiveKit can only reuse the newest preemptive draft, and only if it was made for
        # these final words (agent_activity: _transcripts_equivalent + chat_ctx.is_equivalent);
        # drafts for earlier words of this turn were cancelled already. So compare with the
        # move snapshotted for the final words only.
        drafted = self._snaps.get(turn, {}).get(_norm(new_message.text_content or ""))
        self._forced[turn] = move
        self._coverage[(turn, "*")] = self._words_covered(new_message.text_content or "")
        self._heard[(turn, "*")] = self._planned_text()
        if self._runner_fresh():
            self._stale.discard((turn, "*"))
        else:  # the wait timed out: the reply still runs a move planned before these words
            self._stale.add((turn, "*"))
        invalidated = drafted is not None and not drafted.same_as(move)
        if invalidated:
            # That draft ran an older move. Any change to turn_ctx makes LiveKit drop it and
            # generate again from turn_ctx; llm_node replaces this note with one placed after
            # the user message.
            turn_ctx.items.append(move_message(move, turn))
            self.stats["invalidated"] += 1
        entry = {
            "turn": turn,
            "waited_ms": round((time.monotonic() - t0) * 1000),
            "fresh": self.runner.is_fresh(),
            "bridge": bridged,
            # the bridge is real speech: session state-event gaps for this turn end at the
            # bridge; the reply's own e2e_latency metric still measures the real reply
            "latency_note": "state gap measured to bridge line" if bridged else None,
            "invalidated_draft": invalidated,
            "move": {"phase": move.phase, "type": move.question_type, "mode": move.mode},
        }
        self.block_log.append(entry)
        logger.info("cascade block: %s", json.dumps(entry, ensure_ascii=False))
        self._emit("talker_block", {**entry, "gen": self.runner.generation_of(move)})

    def _bridge(self) -> str | None:
        line = random.choice(self.bridge_lines) if self.bridge_lines else None
        if not line:
            return None
        try:
            handle = self.session.say(line, add_to_chat_ctx=False)
            self.stats["bridges"] += 1
            self._bridge_handle = handle
            return line
        except Exception as e:
            logger.warning("cascade talker: bridge line failed: %s", e)
            return None

    @property
    def bridging(self) -> bool:
        """True while a bridge line is playing (for latency accounting: agent_state goes to
        "speaking" for the bridge, before the real reply)."""
        h = self._bridge_handle
        if h is None:
            return False
        done = getattr(h, "done", None)
        return not done() if callable(done) else False

    def _start_info(self, move: Move) -> dict:
        return {
            "talker": "cascade",
            "turn": self._last_turn,
            "gen": self.runner.generation_of(move),
            "latest_gen": self.runner.generation,
            "in_time": not self._last_stale,
            # share of the user's words the move was planned on (1 = all, in time)
            "coverage": self._last_coverage,
            "heard": self._last_heard,  # the user's words the move was planned on
            "said": self._last_user_raw,  # the user's words Mia is replying to
            "move": move.to_dict(),
        }

    def _report_start(self, move: Move) -> None:
        """A reply draft was started with this move ("talker_draft"). With preemptive
        generation LiveKit starts a draft whenever Flux thinks the user may be done and
        throws it away if they keep talking, so most drafts are never spoken; the one that
        is spoken is reported as "talker_start" when Mia starts speaking (_on_agent_state)."""
        turn = self._last_turn
        if turn == 0:
            return  # the greeting: no user words to plan on
        info = self._start_info(move)
        self._draft_info = info
        key = (turn, info["gen"], self._last_stale, info["said"])
        if key == self._start_key:
            return
        self._start_key = key
        self._emit("talker_draft", info)

    def _on_agent_state(self, ev: Any) -> None:
        """Mia started speaking a reply: report the move of the draft she is saying."""
        try:
            if getattr(ev, "new_state", None) != "speaking" or self.bridging:
                return
            info = self._draft_info
            if info is None or info["turn"] == self._spoken_turn:
                return
            self._spoken_turn = info["turn"]
            self._emit("talker_start", info)
        except Exception:
            logger.exception("cascade talker: agent state handler failed")

    def _emit(self, kind: str, data: dict) -> None:
        emit = getattr(self.runner, "emit", None)
        if callable(emit):
            emit(kind, data)

    # ------------------------------------------------------------------
    # Close: end the call after the goodbye
    # ------------------------------------------------------------------
    def _maybe_end_call(self, item: llm.ChatMessage) -> None:
        """Spec section 1: on a close move (under 18, or the debrief is done) Mia says goodbye
        and the call ends. Called once her reply under that move has finished playing (the
        item is added after playout); an interrupted goodbye doesn't end the call, the next
        reply under the close move will."""
        m = self._last_used
        if self._closing or m is None or m.mode != "close" or item.interrupted:
            return
        if not (item.text_content or "").strip():
            return
        self._closing = True
        logger.info("cascade talker: close move delivered, ending the call")
        try:
            self.session.on("close", self._on_session_close)
            self.session.shutdown(drain=True)
        except Exception:
            logger.exception("cascade talker: session shutdown failed")

    def _on_session_close(self, _ev: Any = None) -> None:
        # AgentSession.shutdown doesn't end the job or delete the room (RoomOptions
        # delete_room_on_close defaults to False), so do what agent.py's idle watchdog does:
        # delete the room. That disconnects everyone and runs agent.py's on_shutdown.
        try:
            from livekit.agents import get_job_context

            job_ctx = get_job_context(required=False)
            if job_ctx is not None:
                job_ctx.delete_room()
        except Exception:
            logger.exception("cascade talker: room deletion after close failed")

    # ------------------------------------------------------------------
    # Rule check
    # ------------------------------------------------------------------
    def _on_item(self, ev: Any) -> None:
        item = getattr(ev, "item", None)
        if not isinstance(item, llm.ChatMessage) or item.role not in ("user", "assistant"):
            return
        text = (item.text_content or "").strip()
        if item.role == "user":
            self._last_user_text = text
            return
        self._maybe_end_call(item)
        # fallback: the reply finished without a separate "speaking" state for it (e.g. it
        # followed a bridge line straight away), so report its start now
        info = self._draft_info
        if info is not None and info["turn"] != self._spoken_turn and info["turn"] > 0:
            self._spoken_turn = info["turn"]
            self._emit("talker_start", info)
        try:
            violations = check_reply(text, self._last_user_text)
        except Exception:
            logger.exception("cascade talker: rule check failed")
            return
        m = self._last_used
        self._emit(
            "talker_reply",
            {
                "talker": "cascade",
                "text": text,
                "interrupted": bool(getattr(item, "interrupted", False)),
                "gen": self.runner.generation_of(m),
                "latest_gen": self.runner.generation,
                "stale": self._last_stale,
                "move": None if m is None else m.to_dict(),
                "note": self._last_note,
                "violations": violations,
            },
        )
        if violations:
            self.stats["violations"] += 1
            m = self._last_used
            logger.warning(
                "talker rule violations: %s",
                json.dumps(
                    {
                        "violations": violations,
                        "reply": text,
                        "move": None
                        if m is None
                        else {"phase": m.phase, "type": m.question_type, "mode": m.mode},
                    },
                    ensure_ascii=False,
                ),
            )


def attach(session: Any, agent: Any, runner: PlannerRunner, **kwargs: Any) -> CascadeTalker:
    return CascadeTalker(session, agent, runner, **kwargs).install()
