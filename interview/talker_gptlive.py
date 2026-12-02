"""GPT-Live talker: feeds planner moves into a running GPT-Live session (spec section 4).

GPT-Live's instructions are fixed once session.start has gone out (the model reports
mutable_instructions=False and GPTLiveSession._update_instructions raises after start), so:

- "on": the agent's instructions are framework.startup_prompt() (base + every phase and type
  snippet) from the start: agent.py builds the agent with them (modes.duplex
  .planner_instructions), and LiveKit sends agent.instructions with session.start.
- Each new move, speculative ones included -> append_thinking(render_move(move, compact=True)),
  skipped when the text is the same as the last one sent. Thinking never makes the model speak
  and the next thinking replaces it, so it is sent right away.
- Everything else is one-way (a standing rule stays, commentary gets said) and is decided only
  from *committed* moves: runs on the user's final transcript, the committed user message, a
  post-reply run, or a fresh run (COMMITTED_TRIGGERS). A speculative move (interim transcript,
  the user may still be mid-answer) is acted on only once the user's final words turn out to
  be the text it was planned on (runner.is_fresh() right after the final transcript).
  In GPT-Live the final transcript arrives once, at the end of the user's turn, so "user_final"
  is committed text here (unlike a cascade's per-segment STT finals).
- The committed phase differs from the phase of the last rule sent ->
  append_instructions("From now on: <phase snippet>") (going back to an earlier phase re-sends
  that phase's rule). append_instructions can cut into Mia's speech, so it waits until
  agent_state != "speaking" (or PHASE_WAIT_TIMEOUT s, whichever comes first).
- append_commentary (something Mia says once, in her own words) for the permission ask before a
  sensitive topic (once per topic per call), the debrief opening (once) and the kind goodbye on
  mode == "close" (once). These go through the same not-while-speaking queue, keyed by purpose:
  a newer committed move that no longer calls for a queued item removes it before it is sent.
  The goodbye is sent with a speak-now ask (like GPT-Live's generate_reply(instructions=...))
  unless the user is talking, since otherwise the model would wait for a turn that may never
  come.
- A reconnect (max_session_duration recycle or a dropped socket) opens a new server session:
  the startup instructions and the transcript are carried over by the plugin, the earlier
  appends are not. On "session_reconnected" the rule for the current committed phase and the
  latest move are sent again (they queue in the plugin's channel and go out after the new
  session.started).
- Mia's finished replies are checked with rules.check_reply and violations logged (shadow and
  on alike).

"shadow" injects nothing: the same decisions are made and logged at debug level only, and
the instructions are left alone.

Nothing here blocks or waits on the planner: every handler is a quick synchronous call.
The runner itself is fed by interview.livekit_glue (user_input_transcribed interim/final,
conversation_item_added), which GPT-Live's adapter drives: interim user transcripts come from
session.input_transcript.delta (cumulative text, is_final=False), the final one when the
user's turn ends, and Mia's message when her reply has played out.
"""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from typing import Any

from .framework import CLOSE_SNIPPET, PHASE_SNIPPETS, render_move, startup_prompt
from .rules import check_reply
from .runner import MoveUpdate, PlannerRunner
from .state import Move

logger = logging.getLogger("onboarding.planner.gptlive")

PHASE_WAIT_TIMEOUT = 3.0  # max s an interrupting append waits for Mia to stop speaking

# Commentary texts: what Mia should say at her next turn. Plain words, no planner vocabulary.
PERMISSION_COMMENTARY = (
    "At your next turn, after acknowledging what they said: the next topic is a personal, "
    "optional one ({goal}). Ask kindly if it's okay to talk about it and make clear they can "
    "skip it. If they'd rather not, accept that warmly and move on."
)
DEBRIEF_COMMENTARY = (
    "At your next turn, start wrapping up: thank them, recap what you've learned about them in "
    "two or three natural sentences, and ask if anything should change."
)
CLOSE_COMMENTARY = f"At your next turn: {CLOSE_SNIPPET} Ask nothing new."
# Same speak-now ask GPTLiveSession._generate_reply puts in front of generate_reply(instructions)
# (its _ASK_INSTRUCTED, private, so mirrored here): commentary alone waits for the caller's turn.
# tests/test_livekit_contract.py checks the wording still matches after an upgrade.
CLOSE_NOW_COMMENTARY = (
    "Immediately follow the instruction below. Do not wait for the caller to speak first.\n\n"
    f"{CLOSE_SNIPPET} Ask nothing new."
)

# Runs on committed input (see the module docstring); "speculative" is the only other trigger.
COMMITTED_TRIGGERS = frozenset({"user_final", "user_message", "post_reply", "fresh"})
# Order queued items go out in.
_PURPOSES = ("rule", "debrief", "permission", "close")


def phase_instruction(phase: str) -> str:
    return f"From now on: {PHASE_SNIPPETS[phase]}"


class GPTLiveTalker:
    """Pushes planner moves into GPT-Live. One per call; see the module docstring."""

    def __init__(
        self,
        session: Any,
        agent: Any,
        runner: PlannerRunner,
        planner_mode: str,
        *,
        phase_wait_timeout: float = PHASE_WAIT_TIMEOUT,
        get_duplex: Callable[[], Any] | None = None,
    ) -> None:
        self.session = session
        self.agent = agent
        self.runner = runner
        self.inject = planner_mode == "on"
        self.phase_wait_timeout = phase_wait_timeout
        self._get_duplex_fn = get_duplex
        self._duplex: Any = None
        self._last_thinking: str | None = None
        self._thinking_gen: int | None = None
        self._turns = 0
        self._opening_phase = runner.phase  # covered by startup_prompt, no rule needed
        self._rule_phase = runner.phase  # phase of the newest rule queued/sent
        self._asked: set[tuple] = set()  # (theme, goal) permission asks already sent
        self._debrief_sent = False
        self._closing_sent = False
        self._acted_gen = 0  # newest move generation acted on (rules/commentary)
        self._last_update: MoveUpdate | None = None
        # purpose -> (kind, text, key), waiting for Mia to stop talking
        self._queue: dict[str, tuple[str, str, Any]] = {}
        self._timer: asyncio.TimerHandle | None = None
        self._unsubscribe: Callable[[], None] | None = None
        self.sent: list[tuple[str, str]] = []  # everything injected (or, in shadow, decided)
        self.violations: list[dict] = []

    # ------------------------------------------------------------------
    # Wiring
    # ------------------------------------------------------------------
    def attach(self) -> GPTLiveTalker:
        if self.inject and getattr(self.agent, "instructions", None) != startup_prompt():
            logger.warning(
                "gpt-live talker: agent instructions aren't framework.startup_prompt(); build "
                "the agent with modes.duplex.planner_instructions('on')"
            )
        self._unsubscribe = self.runner.subscribe(self.on_move)
        self.session.on("agent_state_changed", self._on_agent_state)
        self.session.on("conversation_item_added", self._on_item)
        self.session.on("user_input_transcribed", self._on_transcribed)
        self.session.on("close", self._on_close)
        return self

    def detach(self) -> None:
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None
        for event, cb in (
            ("agent_state_changed", self._on_agent_state),
            ("conversation_item_added", self._on_item),
            ("user_input_transcribed", self._on_transcribed),
            ("close", self._on_close),
        ):
            try:
                self.session.off(event, cb)
            except Exception:
                pass
        self._cancel_timer()
        if self._duplex is not None:
            try:
                self._duplex.off("session_reconnected", self._on_reconnected)
            except Exception:
                pass

    def _on_close(self, _ev: Any = None) -> None:
        self.detach()

    def duplex(self) -> Any:
        """The live GPTLiveSession (or Inference DuplexSession), or None before start.

        Agent.duplex_session raises RuntimeError until the activity has a realtime session.
        A new object (a new activity) is treated like a reconnect."""
        try:
            d = self._get_duplex_fn() if self._get_duplex_fn else self.agent.duplex_session
        except Exception:
            return None
        if d is None:
            return None
        if d is not self._duplex:
            first = self._duplex is None
            if self._duplex is not None:
                try:
                    self._duplex.off("session_reconnected", self._on_reconnected)
                except Exception:
                    pass
            self._duplex = d
            try:
                d.on("session_reconnected", self._on_reconnected)
            except Exception:
                logger.exception("gpt-live talker: can't watch session_reconnected")
            if not first:
                self._resend_after_reset("new duplex session")
        return d

    # ------------------------------------------------------------------
    # Moves
    # ------------------------------------------------------------------
    def on_move(self, update: MoveUpdate) -> None:
        try:
            self._on_move(update)
        except Exception:
            logger.exception("gpt-live talker: move handler failed")

    def _on_move(self, update: MoveUpdate) -> None:
        self._last_update = update
        if update.changed or self._last_thinking is None:
            self._send_thinking(update.move)
        if update.trigger in COMMITTED_TRIGGERS:
            self._act(update)
        else:
            logger.debug("gpt-live talker: speculative move %d, thinking only", update.generation)

    def _promote(self) -> None:
        """After the user's final words: a speculative move planned on exactly that text is
        as good as committed (the runner won't plan the same input again)."""
        u = self._last_update
        if (
            u is not None
            and u.generation > self._acted_gen
            and u.trigger not in COMMITTED_TRIGGERS
            and self.runner.generation == u.generation
            and self.runner.is_fresh()
        ):
            logger.debug("gpt-live talker: speculative move %d confirmed by the final transcript", u.generation)
            self._act(u)

    def _schedule_promote(self) -> None:
        try:
            asyncio.get_running_loop().call_soon(self._safe_promote)
        except RuntimeError:
            self._safe_promote()

    def _safe_promote(self) -> None:
        try:
            self._promote()
        except Exception:
            logger.exception("gpt-live talker: promote failed")

    def _act(self, update: MoveUpdate) -> None:
        """Rules and commentary from a committed move. The queue ends up holding exactly what
        this move calls for (plus a pending rule)."""
        self._acted_gen = max(self._acted_gen, update.generation)
        move = update.move
        closing = move.mode == "close"

        if move.phase in PHASE_SNIPPETS and move.phase != self._rule_phase:
            self._rule_phase = move.phase
            self._put("rule", "instructions", phase_instruction(move.phase))

        if move.phase == "debrief" and not closing and not self._debrief_sent:
            self._put("debrief", "commentary", DEBRIEF_COMMENTARY)
        else:
            self._queue.pop("debrief", None)

        if closing and not self._closing_sent:
            self._put("close", "commentary", CLOSE_COMMENTARY)
        elif not closing:
            self._queue.pop("close", None)

        key = (move.theme, " ".join(move.goal.lower().split()))
        if move.ask_permission and not closing and key not in self._asked:
            goal = move.goal.strip().rstrip(".") or "something more personal"
            self._put("permission", "commentary", PERMISSION_COMMENTARY.format(goal=goal), key)
        else:
            self._queue.pop("permission", None)

        self._flush()

    def _send_thinking(self, move: Move) -> None:
        text = render_move(move, compact=True)
        if text == self._last_thinking:
            return
        if self._send("thinking", text):
            self._last_thinking = text
            self._thinking_gen = self.runner.generation_of(move)

    # ------------------------------------------------------------------
    # Interrupting appends wait until Mia isn't speaking
    # ------------------------------------------------------------------
    def _put(self, purpose: str, kind: str, text: str, key: Any = None) -> None:
        self._queue[purpose] = (kind, text, key)

    def _mia_speaking(self) -> bool:
        return getattr(self.session, "agent_state", None) == "speaking"

    def _flush(self, force: bool = False) -> None:
        if not self._queue:
            self._cancel_timer()
            return
        if self._mia_speaking() and not force:
            self._arm_timer()
            return
        if self.inject and self.duplex() is None:
            self._arm_timer()  # not started yet; try again later
            return
        self._cancel_timer()
        for purpose in _PURPOSES:
            if purpose not in self._queue:
                continue
            kind, text, key = self._queue[purpose]
            if purpose == "close" and not self._user_speaking():
                text = CLOSE_NOW_COMMENTARY  # nothing else would make her say it
            if not self._send(kind, text):
                self._arm_timer()
                break
            del self._queue[purpose]
            if purpose == "permission":
                self._asked.add(key)
            elif purpose == "debrief":
                self._debrief_sent = True
            elif purpose == "close":
                self._closing_sent = True

    def _user_speaking(self) -> bool:
        return getattr(self.session, "user_state", None) == "speaking"

    def _arm_timer(self) -> None:
        if self._timer is not None:
            return
        try:
            loop = asyncio.get_running_loop()
        except RuntimeError:
            return
        self._timer = loop.call_later(self.phase_wait_timeout, self._on_timer)

    def _cancel_timer(self) -> None:
        if self._timer is not None:
            self._timer.cancel()
            self._timer = None

    def _on_timer(self) -> None:
        self._timer = None
        if self._queue:
            logger.debug("gpt-live talker: Mia still speaking after %.1fs, sending anyway", self.phase_wait_timeout)
        self._flush(force=True)

    def _on_agent_state(self, ev: Any) -> None:
        try:
            self.duplex()  # binds the reconnect handler as soon as the session is up
            if getattr(ev, "new_state", None) == "speaking" and getattr(ev, "old_state", None) != "speaking":
                self._report_start()
            if getattr(ev, "new_state", None) != "speaking":
                if self._last_thinking is None:
                    self._send_thinking(self.runner.latest_move())
                self._flush()
        except Exception:
            logger.exception("gpt-live talker: agent state handler failed")

    # ------------------------------------------------------------------
    # Sending
    # ------------------------------------------------------------------
    def _send(self, kind: str, text: str) -> bool:
        """True once handled (sent, or logged in shadow); False if there's no session yet."""
        if not self.inject:
            self.sent.append((kind, text))
            logger.debug("gpt-live talker (shadow, not sent) %s: %s", kind, text)
            self._emit("talker_append", {"kind": kind, "text": text, "sent": False,
                                         "gen": self.runner.generation})
            return True
        d = self.duplex()
        if d is None:
            return False
        try:
            getattr(d, f"append_{kind}")(text)
        except Exception:
            logger.exception("gpt-live talker: append_%s failed", kind)
            return True  # don't retry a broken send forever
        self.sent.append((kind, text))
        logger.info("gpt-live talker append_%s: %s", kind, text)
        self._emit("talker_append", {"kind": kind, "text": text, "sent": True,
                                     "gen": self.runner.generation})
        return True

    def _report_start(self) -> None:
        """Mia started speaking: was the move for the user's newest words already in her
        context (sent as thinking)? GPT-Live replies on its own, so this is only reported."""
        user_turns = sum(1 for r, _ in self.runner.transcript if r == "user")
        if not user_turns and not self.runner.pending_user_text():
            return  # the greeting
        latest = self.runner.latest_move()
        in_time = (
            self.runner.is_fresh()
            and self._thinking_gen is not None
            and self._thinking_gen == self.runner.generation_of(latest)
        )
        self._emit(
            "talker_start",
            {
                "talker": "gptlive",
                "turn": user_turns,
                "gen": self._thinking_gen,
                "latest_gen": self.runner.generation,
                "in_time": in_time,
                "coverage": 1.0 if in_time else self.runner.coverage_of(self.runner.last_user_text()),
                "heard": self.runner.planned_text(),
                "said": self.runner.last_user_text(),
                "move": latest.to_dict(),
            },
        )

    def _emit(self, kind: str, data: dict) -> None:
        emit = getattr(self.runner, "emit", None)
        if callable(emit):
            try:
                emit(kind, data)
            except Exception:
                logger.exception("gpt-live talker: emit failed")

    # ------------------------------------------------------------------
    # Reconnect: the new server session lost every earlier append
    # ------------------------------------------------------------------
    def _on_reconnected(self, _ev: Any = None) -> None:
        try:
            self._resend_after_reset("session reconnected")
        except Exception:
            logger.exception("gpt-live talker: reconnect handler failed")

    def _resend_after_reset(self, why: str) -> None:
        logger.info("gpt-live talker: %s; re-sending the phase rule and the latest move", why)
        # the rule for the current committed phase (not merely the newest one ever sent)
        if self._rule_phase != self._opening_phase or "rule" in self._queue:
            self._put("rule", "instructions", phase_instruction(self._rule_phase))
        self._last_thinking = None
        self._send_thinking(self.runner.latest_move())
        self._flush()

    # ------------------------------------------------------------------
    # Rule check on Mia's output
    # ------------------------------------------------------------------
    def _on_transcribed(self, ev: Any) -> None:
        if getattr(ev, "is_final", False):
            self._schedule_promote()

    def _on_item(self, ev: Any) -> None:
        try:
            item = getattr(ev, "item", None)
            if getattr(item, "role", None) == "user":
                self._schedule_promote()
                return
            if getattr(item, "role", None) != "assistant":
                return
            text = (getattr(item, "text_content", None) or "").strip()
            if not text:
                return
            found = check_reply(text, self.runner.last_user_text())
            m = self.runner.latest_move()
            self._emit(
                "talker_reply",
                {
                    "talker": "gptlive",
                    "text": text,
                    "interrupted": bool(getattr(item, "interrupted", False)),
                    "gen": self.runner.generation_of(m),
                    "latest_gen": self.runner.generation,
                    "stale": False,
                    "move": m.to_dict(),
                    "note": self._last_thinking or "",
                    "violations": found,
                },
            )
            if found:
                entry = {"violations": found, "text": text, "move": self.runner.latest_move().question_type}
                self.violations.append(entry)
                logger.warning("talker rule violations %s in: %s", found, text)
        except Exception:
            logger.exception("gpt-live talker: rule check failed")


def attach(session: Any, agent: Any, runner: PlannerRunner, planner_mode: str, **kw) -> GPTLiveTalker:
    return GPTLiveTalker(session, agent, runner, planner_mode, **kw).attach()
