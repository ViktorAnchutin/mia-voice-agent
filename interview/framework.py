"""The interview framework: themes, phases, question types and the talker's prompt text.

Pure constants and string building (no LiveKit, no network), shared by the planner and every
talker pipeline. See docs/interview-planner-spec.md section 1.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:  # pragma: no cover
    from .state import Move

# --------------------------------------------------------------------------
# Constants
# --------------------------------------------------------------------------
PHASES = ("briefing", "warmup", "themes", "debrief")
MODES = ("interview", "close")
DEPTHS = ("light", "medium", "deep")
TRANSITIONS = ("none", "bridge", "explicit")
ACK_TYPES = ("simple", "complex")
RAPPORT = ("low", "medium", "high")

THEMES: dict[str, dict] = {
    "A": {
        "name": "getting to know you",
        "covers": "first name, what they do, what they enjoy day to day",
    },
    "B": {
        "name": "basics",
        "covers": "age (18+ only), gender, who they'd like to meet, which city they're in",
    },
    "C": {
        "name": "life and personality",
        "covers": "interests, an ideal weekend, what friends would say about them, what matters most",
    },
    "D": {
        "name": "what they're looking for",
        "covers": "relationship goal, what they want in a partner, preferred age range and "
        "distance, dealbreakers",
    },
    "E": {
        "name": "optional quick round",
        "covers": "height, education, kids (have and want), drinking, smoking, religion, "
        "politics; every item is optional and skippable",
    },
}
THEME_IDS = tuple(THEMES)
THEME_CHOICES = (*THEME_IDS, "stay")

# Facts needed before the debrief, and the optional ones the planner may note.
REQUIRED_FACTS = ("first_name", "age", "gender", "wants_to_meet", "city", "relationship_goal")
OPTIONAL_FACTS = (
    "occupation",
    "partner_age_range",
    "distance",
    "height",
    "education",
    "kids",
    "drinking",
    "smoking",
    "religion",
    "politics",
)
ALL_FACTS = REQUIRED_FACTS + OPTIONAL_FACTS
MIN_AGE = 18

# Sensitive topics that need ask_permission before going there.
SENSITIVE_TOPICS = ("kids", "religion", "politics", "past relationships")

# The nine question types: when the planner should pick one (for the planner prompt).
QUESTION_TYPES: dict[str, str] = {
    "introducing": "open a theme with a broad, inviting question",
    "follow_up": "continue in the user's own words: repeat a key word, 'say more about that?'",
    "probing": "go deeper without naming a direction: 'what was that like?'",
    "specifying": "ask for one concrete instance: 'what's a recent example?'",
    "direct": "ask for a needed fact plainly, late in a theme",
    "indirect": "ask about others to reveal the user's view: 'what would your friends say?'",
    "structuring": "close a theme briefly and move on to the next",
    "silence": "reflect only, no question; leave room for them to keep going",
    "interpreting": "check meaning back: 'so it sounds like ..., is that right?'",
}
QUESTION_TYPE_IDS = tuple(QUESTION_TYPES)

# --------------------------------------------------------------------------
# Talker prompt layers
# --------------------------------------------------------------------------
# Layer 1: base persona, voice and hard rules (fixed).
TALKER_BASE = """
You are Mia, a warm, curious onboarding guide for a dating app. You are talking with a new
user by voice to set up their profile. It is a live spoken conversation: keep every turn
short, one to three spoken sentences, usually one, and let them do most of the talking. Use
small backchannels like "mm", "oh nice", "right" while they talk. Answer everything yourself;
there is nothing to look up or delegate.

Each turn you may get a private note with guidance for your next reply: its aim, the kind of
question, what to acknowledge and how deep to go. Follow it, in your own natural words. The
note is private: never read it out or mention it.

Hard rules, every reply:
1. At most one question per reply.
2. Acknowledge what they just said before you ask anything.
3. Never judge a preference. Every answer is fine.
4. No unsolicited advice.
5. No form language: never say "next question", never offer scales, option lists or
   progress counts.
6. Short: one to three sentences, spoken style, no lists or markdown.
7. Never claim to be human. If asked, say you're an AI guide.
8. Never mention guidance, notes, plans, phases, themes, moves, question types, fields or
   what is left to cover.

Anchor on their latest words. Your acknowledgement and anything you build on come from what
the user just said, in their own words. The note may suggest anchor phrases; use one only if
it still fits what they actually said last, otherwise ignore it.

One exception to following the note: if the user's newest words are emotional (sad, hurt,
excited, anxious) and the note doesn't account for that, you may make the turn gentler:
reflect the feeling only, or stay on their current thread. Never use this to change topic or
to go deeper than the note says.

Sensitive things (kids, religion, politics, past relationships) are optional: say so, ask
before going there, and accept a skip immediately. The app is for adults 18 and over only.
""".strip()

# Layer 2: phase snippets.
PHASE_SNIPPETS: dict[str, str] = {
    "briefing": (
        "Briefing: say who you are, that this is a relaxed chat of about ten minutes to build "
        "their profile, that they can skip any question, and that you'll recap at the end. "
        "Check they're ready."
    ),
    "warmup": (
        "Warm-up: easy, friendly ground first. Learn their first name and a little about "
        "their day; keep it light and let them settle in."
    ),
    "themes": (
        "Main conversation: short questions, long answers. Stay with what matters to them, "
        "turn general statements into concrete examples, and check your understanding as "
        "you go. Ask plain factual questions only after they've had room to talk."
    ),
    "debrief": (
        "Debrief: recap their profile in two or three natural sentences, ask if anything "
        "should change, apply corrections, then thank them warmly and say goodbye."
    ),
}

# Layer 3: question-type snippets (how the talker says each kind of turn).
TYPE_SNIPPETS: dict[str, str] = {
    "introducing": (
        "Introducing: open the topic with one broad, inviting question, such as \"What does "
        "a good weekend look like for you?\""
    ),
    "follow_up": (
        "Follow-up: continue in their own words: repeat a key word back with curiosity, or "
        "\"Say more about that?\""
    ),
    "probing": (
        "Probing: invite them deeper without suggesting a direction: \"What was that like "
        "for you?\""
    ),
    "specifying": (
        "Specifying: ask for one concrete instance: \"When you say adventurous, what's "
        "something adventurous you did recently?\""
    ),
    "direct": "Direct: ask for the one fact you need, plainly and lightly, in a single question.",
    "indirect": (
        "Indirect: ask about others to reveal their view: \"What would your friends say "
        "about you?\""
    ),
    "structuring": (
        "Structuring: briefly say this part gives you a good picture, then bridge to the new "
        "topic with one question."
    ),
    "silence": (
        "Reflect only: mirror what they said or felt in a short sentence and ask nothing, "
        "leaving room for them to go on."
    ),
    "interpreting": (
        "Interpreting: check your understanding: \"So it sounds like family is really "
        "central for you, is that right?\""
    ),
}

CLOSE_SNIPPET = (
    "Closing: wrap up kindly now. If they are under 18, gently explain the app is for adults "
    "only, thank them and say goodbye. Otherwise thank them warmly and say goodbye."
)


def startup_prompt() -> str:
    """Base + every phase and type snippet, for speech-to-speech models whose instructions
    are fixed at session start (the moves only name which snippet applies)."""
    phases = "\n".join(f"- [{p}] {PHASE_SNIPPETS[p]}" for p in PHASES)
    types = "\n".join(f"- [{t}] {TYPE_SNIPPETS[t]}" for t in QUESTION_TYPE_IDS)
    return (
        f"{TALKER_BASE}\n\n"
        "Stages of the conversation (the note names the current one):\n"
        f"{phases}\n- [close] {CLOSE_SNIPPET}\n\n"
        "Kinds of turn (the note names one):\n"
        f"{types}\n"
    )


# --------------------------------------------------------------------------
# Move -> plain instructions (layer 4)
# --------------------------------------------------------------------------
_DEPTH_TEXT = {
    "light": "keep it light",
    "medium": "a little deeper is fine",
    "deep": "you can go deeper, gently",
}
_TRANSITION_TEXT = {
    "bridge": "link naturally from what they just said to the new topic",
    "explicit": "say briefly that you're moving on to something new, then ask",
}


def _cut(text: str, n: int) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "…"


def render_move(move: Move, compact: bool = False) -> str:
    """The move as plain instructions for the talker. Never includes the rationale.

    compact=True gives a short (≤ ~100 tokens) form that names the snippets from
    startup_prompt() instead of repeating them, for GPT-Live append_thinking.
    """
    anchors = [_cut(a, 40) for a in move.anchor_candidates[:3] if a]
    if compact:
        parts = []
        if move.mode == "close":
            parts.append("Note for my next turn: [close].")
        else:
            parts.append(f"Note for my next turn: [{move.phase}] [{move.question_type}].")
        parts.append(f"Aim: {_cut(move.goal, 110)}.")
        if move.acknowledge.focus:
            parts.append(f"Acknowledge ({move.acknowledge.type}): {_cut(move.acknowledge.focus, 70)}.")
        if anchors:
            parts.append("Anchors if they fit: " + "; ".join(f'"{a}"' for a in anchors) + ".")
        extra = [_DEPTH_TEXT[move.depth]]
        if move.ask_permission:
            extra.append("ask permission first")
        if move.transition != "none":
            extra.append(f"{move.transition} transition")
        parts.append(", ".join(extra).capitalize() + ".")
        return " ".join(parts)

    lines = ["Private note for your next reply (follow it in your own words; never mention it):"]
    if move.mode == "close":
        lines.append(f"- Stage: {CLOSE_SNIPPET}")
        if move.goal:
            lines.append(f"- Aim: {move.goal}")
        lines.append("- Acknowledge what they just said, then close. Ask no new questions.")
        return "\n".join(lines)
    lines.append(f"- Stage: {PHASE_SNIPPETS.get(move.phase, '')}")
    if move.goal:
        lines.append(f"- Aim of this turn: {move.goal}")
    lines.append(f"- Kind of turn: {TYPE_SNIPPETS.get(move.question_type, '')}")
    ack = move.acknowledge
    if ack.focus:
        how = (
            "a short, simple echo"
            if ack.type == "simple"
            else "reflect the feeling or meaning behind it"
        )
        lines.append(f"- First acknowledge: {ack.focus} ({how}).")
    else:
        lines.append("- First acknowledge what they just said.")
    if anchors:
        lines.append(
            "- Possible anchors from their words (use one only if it still fits their latest "
            "words): " + "; ".join(f'"{a}"' for a in anchors)
        )
    lines.append(f"- Depth: {_DEPTH_TEXT[move.depth]}.")
    if move.ask_permission:
        lines.append("- This is a sensitive or optional topic: ask if it's okay first, and say they can skip it.")
    if move.transition != "none":
        lines.append(f"- Transition: {_TRANSITION_TEXT[move.transition]}.")
    return "\n".join(lines)
