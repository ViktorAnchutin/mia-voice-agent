"""The planner: one Gemini call that decides the next interview move.

Planner.plan(transcript, state, partial_user_text=None) -> (Move, PlannerState)

Raises PlannerError on any failure (timeout, API error, unparseable output); the runner
catches it and keeps the previous move and state. No LiveKit imports here.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import time
from collections.abc import Sequence

from .framework import (
    ACK_TYPES,
    ALL_FACTS,
    DEPTHS,
    MIN_AGE,
    MODES,
    PHASE_SNIPPETS,
    PHASES,
    QUESTION_TYPE_IDS,
    QUESTION_TYPES,
    RAPPORT,
    REQUIRED_FACTS,
    SENSITIVE_TOPICS,
    THEME_CHOICES,
    THEME_IDS,
    THEMES,
    TRANSITIONS,
)
from .state import Move, PlannerState

logger = logging.getLogger("onboarding.planner")

DEFAULT_MODEL = "gemini-3.5-flash-lite"
PLANNER_MODEL = os.getenv("PLANNER_MODEL", DEFAULT_MODEL)
PLANNER_TIMEOUT = float(os.getenv("PLANNER_TIMEOUT", "4"))
# Gemini 3.x thinking depth: minimal | low | medium | high ("" = model default).
PLANNER_THINKING = os.getenv("PLANNER_THINKING", "minimal")


class PlannerError(Exception):
    """The planner could not produce a move; keep the previous one."""


Transcript = Sequence[tuple[str, str]]


# --------------------------------------------------------------------------
# Prompt (stable part first, so Gemini's implicit prefix cache hits)
# --------------------------------------------------------------------------
def _bullets(d: dict[str, str]) -> str:
    return "\n".join(f"- {k}: {v}" for k, v in d.items())


PLANNER_SYSTEM = f"""
You are the hidden planner of a spoken onboarding interview for a dating app. The talker,
Mia, speaks with the user by voice. You never speak to the user. After each exchange (and
sometimes while the user is still talking) you decide what Mia's NEXT turn should do, as one
"move", and you update the interview state. The method is Steinar Kvale's semi-structured
qualitative interview: short questions, long answers, the user's own words.

SESSION ARC (phase): briefing -> warmup -> themes -> debrief. Phases only move forward.
{chr(10).join(f"- {p}: {s}" for p, s in PHASE_SNIPPETS.items())}
Briefing ends once the user says they're ready. Warm-up is short (name, a bit about their
day). Then themes. Then debrief.

THEMES (a hidden guide; work through them in whatever order the conversation allows):
{chr(10).join(f"- {k}: {v['name']} ({v['covers']})" for k, v in THEMES.items())}
Theme E items are optional. Sensitive topics ({", ".join(SENSITIVE_TOPICS)}) always need
ask_permission=true the first time, and a skip is accepted at once.

REQUIRED BEFORE DEBRIEF: {", ".join(REQUIRED_FACTS)}.
AGE RULE: the app is {MIN_AGE}+ only. If the user says they are under {MIN_AGE}, set
mode="close" with a goal to kindly explain and end the call. Otherwise mode="interview",
until the debrief is done and Mia should say goodbye, then mode="close".

THE NINE QUESTION TYPES (question_type):
{_bullets(QUESTION_TYPES)}
Laddering (finding what matters underneath) is a sequence of follow_up and interpreting
moves, not a separate type.

PLANNER RULES:
1. Stay by default. Change theme only when the current theme has a concrete story and its
   meaning is clear, or the user is done with it. Otherwise theme="stay".
2. Emotion before coverage. If the user's latest words carry feeling, choose silence or a
   follow_up on the feeling, with acknowledge.type="complex".
3. Specific before moving on. Each theme gets at least one specifying move and closes with
   interpreting before a structuring move leaves it.
4. Direct questions come late in a theme. Never two direct moves in a row.
5. Vary the shape. No question type three times in a row (follow_up excepted). Schedule a
   silence turn now and then, when the user is in flow.
6. Depth follows rapport. depth="deep" only when rapport is high (medium at most while
   rapport is medium, light while low). Sensitive themes need ask_permission=true.
7. Respect a no. Never return to a declined topic; record it in declined.
8. Close in time. Move to debrief when the core themes are covered and the required facts
   are known, or on fatigue (a run of very short replies).

MOVE FIELDS:
- mode: interview | close.
- phase: the phase Mia's next turn belongs to.
- theme: A-E when opening or switching to a theme, otherwise "stay".
- goal: what the turn should achieve, in plain words (e.g. "learn what a good weekend looks
  like for them"). Never use field names like first_name or wants_to_meet.
- question_type: one of the nine types.
- anchor_candidates: 0-3 short phrases copied VERBATIM from the user's words that Mia could
  build on. Empty if nothing fits.
- acknowledge: focus = what in the user's latest words to acknowledge; type = simple (a short
  echo) or complex (reflect feeling or meaning).
- depth: light | medium | deep.
- ask_permission: true when the turn enters a sensitive or optional topic.
- transition: none (same thread), bridge (link from their words to a new theme) or explicit
  (say plainly we're moving on, e.g. into the debrief).
- rationale: one short sentence on why; logged only, Mia never sees it.

STATE FIELDS (return the whole updated state):
- phase, rapport (low | medium | high: how open and relaxed the user is).
- covered: themes that are done; in_progress: [{{theme, note}}] with a short note on what is
  still missing (e.g. "has a story; meaning not confirmed"); open: themes not started.
- tensions: short notes of contradictions or ambivalence worth checking back on.
- declined: topics the user declined (never return to them).
- facts: what the user has actually said, short values, null when unknown. Age as a number.
  Keep known facts unless the user corrects them.

If the user is still speaking (a partial answer is shown), plan for the moment they finish,
based on what they have said so far.
Return only the JSON object.
""".strip()

_NULL_STR = {"type": ["string", "null"]}
RESPONSE_SCHEMA: dict = {
    "type": "object",
    "properties": {
        "state": {
            "type": "object",
            "properties": {
                "phase": {"type": "string", "enum": list(PHASES)},
                "rapport": {"type": "string", "enum": list(RAPPORT)},
                "covered": {"type": "array", "items": {"type": "string", "enum": list(THEME_IDS)}},
                "in_progress": {
                    "type": "array",
                    "items": {
                        "type": "object",
                        "properties": {
                            "theme": {"type": "string", "enum": list(THEME_IDS)},
                            "note": {"type": "string"},
                        },
                        "required": ["theme", "note"],
                    },
                },
                "open": {"type": "array", "items": {"type": "string", "enum": list(THEME_IDS)}},
                "tensions": {"type": "array", "items": {"type": "string"}},
                "declined": {"type": "array", "items": {"type": "string"}},
                "facts": {
                    "type": "object",
                    "properties": {
                        k: ({"type": ["integer", "null"]} if k == "age" else _NULL_STR)
                        for k in ALL_FACTS
                    },
                    "required": list(REQUIRED_FACTS),
                },
            },
            "required": ["phase", "rapport", "covered", "in_progress", "open", "declined", "facts"],
        },
        "move": {
            "type": "object",
            "properties": {
                "rationale": {"type": "string"},
                "mode": {"type": "string", "enum": list(MODES)},
                "phase": {"type": "string", "enum": list(PHASES)},
                "theme": {"type": "string", "enum": list(THEME_CHOICES)},
                "goal": {"type": "string"},
                "question_type": {"type": "string", "enum": list(QUESTION_TYPE_IDS)},
                "anchor_candidates": {"type": "array", "items": {"type": "string"}, "maxItems": 3},
                "acknowledge": {
                    "type": "object",
                    "properties": {
                        "focus": {"type": "string"},
                        "type": {"type": "string", "enum": list(ACK_TYPES)},
                    },
                    "required": ["focus", "type"],
                },
                "depth": {"type": "string", "enum": list(DEPTHS)},
                "ask_permission": {"type": "boolean"},
                "transition": {"type": "string", "enum": list(TRANSITIONS)},
            },
            "required": [
                "rationale",
                "mode",
                "phase",
                "theme",
                "goal",
                "question_type",
                "anchor_candidates",
                "acknowledge",
                "depth",
                "ask_permission",
                "transition",
            ],
        },
    },
    "required": ["state", "move"],
}


def format_transcript(transcript: Transcript, partial_user_text: str | None = None) -> str:
    lines = []
    for role, text in transcript:
        who = "Mia" if role in ("assistant", "agent", "mia") else "User"
        lines.append(f"{who}: {text}")
    if partial_user_text and partial_user_text.strip():
        lines.append(f"User (still speaking, partial): {partial_user_text.strip()}")
    return "TRANSCRIPT SO FAR:\n" + ("\n".join(lines) if lines else "(nothing yet)")


def format_state_and_ask(state: PlannerState) -> str:
    return (
        "CURRENT STATE (from your previous run):\n"
        f"{state.to_json()}\n\n"
        "Decide the next move for Mia's next turn and return the updated state."
    )


# --------------------------------------------------------------------------
# Parsing and guards
# --------------------------------------------------------------------------
_PHASE_ORDER = {p: i for i, p in enumerate(PHASES)}


def parse_planner_output(
    data: str | dict, prev: PlannerState, issues: list[str] | None = None
) -> tuple[Move, PlannerState]:
    """Validate the planner's JSON and merge it with the previous state.

    Raises ValueError if it's not a JSON object with a "move" object.
    """
    issues = issues if issues is not None else []
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError as e:
            raise ValueError(f"planner output is not JSON: {e}") from None
    if not isinstance(data, dict) or not isinstance(data.get("move"), dict):
        raise ValueError("planner output has no move object")
    move = Move.from_dict(data["move"], issues)

    raw_state = data.get("state") if isinstance(data.get("state"), dict) else {}
    flat = dict(raw_state)
    cov_keys = ("covered", "in_progress", "open", "tensions", "declined", "facts")
    if "coverage" not in flat:
        flat["coverage"] = {k: flat.pop(k) for k in cov_keys if k in flat}
    new = PlannerState.from_dict(flat, issues)

    # Our code owns the turn count and the move history; facts and declines only accumulate.
    new.turn = prev.turn
    new.recent_moves = list(prev.recent_moves)
    facts = dict(prev.coverage.facts)
    for k, v in new.coverage.facts.items():
        if v is not None:
            facts[k] = v
    new.coverage.facts = facts
    new.coverage.declined = list(dict.fromkeys(prev.coverage.declined + new.coverage.declined))
    new.coverage.covered = list(dict.fromkeys(prev.coverage.covered + new.coverage.covered))
    new.coverage.open = [t for t in new.coverage.open if t not in new.coverage.covered]
    if "rapport" not in raw_state:
        new.rapport = prev.rapport

    apply_guards(move, new, prev, issues)
    new.phase = move.phase
    return move, new


def apply_guards(move: Move, new: PlannerState, prev: PlannerState, issues: list[str]) -> None:
    """Hard rules enforced in code, whatever the model said."""
    # Phases only move forward.
    if _PHASE_ORDER[move.phase] < _PHASE_ORDER[prev.phase]:
        issues.append(f"guard: phase {move.phase} < {prev.phase}, kept {prev.phase}")
        move.phase = prev.phase
    # 18+ only.
    if new.under_age() and move.mode != "close":
        issues.append("guard: under 18 -> close")
        move.mode = "close"
        move.goal = (
            "Kindly explain the app is only for adults 18 and over, thank them, and say goodbye."
        )
        move.question_type = "structuring"
        move.ask_permission = False
    # Depth follows rapport.
    if move.depth == "deep" and new.rapport != "high":
        issues.append(f"guard: deep with rapport {new.rapport} -> medium")
        move.depth = "medium"
    # Never two direct questions in a row.
    last = prev.recent_moves[-1]["type"] if prev.recent_moves else None
    if move.question_type == "direct" and last == "direct":
        issues.append("guard: two direct in a row -> follow_up")
        move.question_type = "follow_up"


# --------------------------------------------------------------------------
# Planner
# --------------------------------------------------------------------------
class Planner:
    def __init__(
        self,
        model: str | None = None,
        timeout: float | None = None,
        api_key: str | None = None,
        client=None,
        thinking: str | None = None,
    ) -> None:
        self.model = model or PLANNER_MODEL
        self.timeout = timeout if timeout is not None else PLANNER_TIMEOUT
        self.thinking = PLANNER_THINKING if thinking is None else thinking
        self._api_key = api_key
        self._client = client
        self.last_usage: dict | None = None

    def _get_client(self):
        if self._client is None:
            from google import genai

            key = self._api_key or os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
            if not key:
                raise PlannerError("no GEMINI_API_KEY")
            self._client = genai.Client(api_key=key)
        return self._client

    def _config(self):
        from google.genai import types

        kw: dict = {
            "system_instruction": PLANNER_SYSTEM,
            "response_mime_type": "application/json",
            "response_json_schema": RESPONSE_SCHEMA,
            "temperature": 0.3,
            "automatic_function_calling": types.AutomaticFunctionCallingConfig(disable=True),
        }
        if self.thinking:
            kw["thinking_config"] = types.ThinkingConfig(thinking_level=self.thinking)
        return types.GenerateContentConfig(**kw)

    def contents(self, transcript: Transcript, state: PlannerState, partial_user_text=None):
        # Transcript first (grows append-only, so its prefix caches), state + ask last.
        return [
            {
                "role": "user",
                "parts": [
                    {"text": format_transcript(transcript, partial_user_text)},
                    {"text": format_state_and_ask(state)},
                ],
            }
        ]

    async def _generate(self, transcript, state, partial_user_text) -> str:
        client = self._get_client()
        resp = await client.aio.models.generate_content(
            model=self.model,
            contents=self.contents(transcript, state, partial_user_text),
            config=self._config(),
        )
        um = getattr(resp, "usage_metadata", None)
        if um is not None:
            self.last_usage = {
                "prompt": getattr(um, "prompt_token_count", None),
                "cached": getattr(um, "cached_content_token_count", None),
                "output": getattr(um, "candidates_token_count", None),
            }
        text = resp.text
        if not text:
            raise PlannerError("empty planner response")
        return text

    async def plan(
        self,
        transcript: Transcript,
        state: PlannerState,
        partial_user_text: str | None = None,
    ) -> tuple[Move, PlannerState]:
        t0 = time.monotonic()
        try:
            text = await asyncio.wait_for(
                self._generate(list(transcript), state, partial_user_text), self.timeout
            )
            issues: list[str] = []
            move, new_state = parse_planner_output(text, state, issues)
        except asyncio.CancelledError:
            raise
        except PlannerError as e:
            logger.warning("planner failed: %s", e)
            raise
        except TimeoutError:
            logger.warning("planner timed out after %.1fs", self.timeout)
            raise PlannerError("timeout") from None
        except Exception as e:  # API errors, bad JSON, ...
            logger.warning("planner failed: %s: %s", type(e).__name__, e)
            raise PlannerError(str(e)) from e
        if issues:
            logger.info("planner output fixed up: %s", "; ".join(issues))
        logger.debug("planner run took %.0f ms", (time.monotonic() - t0) * 1000)
        return move, new_state
