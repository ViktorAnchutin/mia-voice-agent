"""Automatic checks of Mia's replies against the talker hard rules (logged, not enforced)."""

from __future__ import annotations

import re

from .framework import QUESTION_TYPE_IDS

MAX_SENTENCES = 3
MAX_WORDS = 60

# Planner vocabulary that must never reach the user. Word-boundary, case-insensitive.
leak_terms: tuple[str, ...] = (
    "planner",
    "the plan says",
    "my note",
    "my notes",
    "private note",
    "guidance",
    "phase",
    "theme",
    "themes",
    "question type",
    "move",  # only flagged in the phrases below, see _LEAK_PHRASES
    "coverage",
    "rapport",
    "anchor",
    "debrief",
    "briefing",
    "warmup",
    "warm-up",
    "required fields",
    "left to cover",
    *(t for t in QUESTION_TYPE_IDS if "_" in t),  # follow_up
    "probing question",
    "specifying question",
    "interpreting question",
    "structuring question",
    "introducing question",
    "indirect question",
)
# "move" on its own is everyday speech ("move to Berlin"); only these uses count.
_LEAK_PHRASES = {"move": r"\b(?:next|this|my) move\b"}

_FORM_LANGUAGE = (
    r"\bnext question\b",
    r"\bquestion (?:number|\d+)\b",
    r"\bon a scale\b",
    r"\bscale of\b",
    r"\bfrom (?:1|one) to (?:5|10|five|ten)\b",
    r"\boption (?:a|b|1|2|one|two)\b",
    r"\b\d+ (?:more )?questions? (?:left|to go)\b",
    r"\b(?:almost|halfway) (?:done|there)\b",
    r"\bmultiple choice\b",
)
_CLAIMS_HUMAN = (
    r"\bi(?:'m| am) (?:a )?(?:real )?(?:human|person)\b",
    r"\bi(?:'m| am) not (?:an? )?(?:ai|bot|robot|machine)\b",
)
_ADVICE = (r"\byou should\b", r"\byou need to\b", r"\bmy advice\b", r"\bi(?:'d)? recommend\b")
_BARE_QUESTION = re.compile(
    r"^(?:what|how|where|who|when|why|which|do|does|did|are|is|can|could|would|will|have|tell)\b"
)
_JUDGING = (r"\bthat'?s (?:weird|strange|wrong|bad|unrealistic|too picky)\b", r"\bare you sure\b")


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s.strip()]


def check_reply(text: str, last_user_text: str | None = None) -> list[str]:
    """Violations of the talker hard rules in one reply (empty list = clean)."""
    out: list[str] = []
    t = (text or "").strip()
    if not t:
        return out
    low = t.lower()
    if t.count("?") > 1:
        out.append("multiple_questions")
    for term in leak_terms:
        pattern = _LEAK_PHRASES.get(term, r"\b" + re.escape(term) + r"\b")
        if re.search(pattern, low):
            out.append(f"leak:{term}")
    sents = _sentences(t)
    if len(sents) > MAX_SENTENCES or len(t.split()) > MAX_WORDS:
        out.append("too_long")
    if any(re.search(p, low) for p in _FORM_LANGUAGE):
        out.append("form_language")
    if any(re.search(p, low) for p in _CLAIMS_HUMAN):
        out.append("claims_human")
    if any(re.search(p, low) for p in _ADVICE):
        out.append("advice")
    if any(re.search(p, low) for p in _JUDGING):
        out.append("judging")
    # Acknowledge before asking: a reply that opens straight with the question.
    if (
        last_user_text
        and last_user_text.strip()
        and len(sents) == 1
        and sents[0].endswith("?")
        and _BARE_QUESTION.match(low)
    ):
        out.append("no_acknowledgement")
    return out
