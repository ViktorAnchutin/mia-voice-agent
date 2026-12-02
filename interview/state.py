"""Move and PlannerState: dataclasses with JSON (de)serialisation, validation and defaults.

Validation is lenient: bad or missing values from the planner LLM are replaced by safe
defaults and noted in `issues`, so one odd field never loses a whole move. Only input that
isn't a JSON object at all raises ValueError.
"""

from __future__ import annotations

import json
from dataclasses import asdict, dataclass, field
from typing import Any

from .framework import (
    ACK_TYPES,
    ALL_FACTS,
    DEPTHS,
    MIN_AGE,
    MODES,
    PHASES,
    QUESTION_TYPE_IDS,
    RAPPORT,
    REQUIRED_FACTS,
    THEME_CHOICES,
    THEME_IDS,
    TRANSITIONS,
)

RECENT_MOVES_KEPT = 8


def _choice(value: Any, allowed: tuple, default: str, name: str, issues: list[str]) -> str:
    if isinstance(value, str):
        v = value.strip()
        if v in allowed:
            return v
        low = v.lower().replace("-", "_").replace(" ", "_")
        for a in allowed:
            if a.lower() == low:
                return a
    if value is not None:
        issues.append(f"{name}: invalid {value!r}, using {default!r}")
    return default


def _text(value: Any, default: str = "", limit: int = 300) -> str:
    if value is None:
        return default
    s = " ".join(str(value).split())
    return s[:limit]


def _str_list(value: Any, limit: int = 20, item_limit: int = 120) -> list[str]:
    if isinstance(value, str):
        value = [value]
    if not isinstance(value, list):
        return []
    out = []
    for v in value:
        if isinstance(v, (str, int, float)) and str(v).strip():
            out.append(_text(v, limit=item_limit))
    return out[:limit]


def _obj(data: Any) -> dict:
    if isinstance(data, str):
        try:
            data = json.loads(data)
        except ValueError as e:
            raise ValueError(f"not JSON: {e}") from None
    if not isinstance(data, dict):
        raise ValueError(f"expected a JSON object, got {type(data).__name__}")
    return data


# --------------------------------------------------------------------------
# Move
# --------------------------------------------------------------------------
@dataclass
class Acknowledge:
    focus: str = ""
    type: str = "simple"  # simple | complex


@dataclass
class Move:
    mode: str = "interview"
    phase: str = "warmup"
    theme: str = "stay"
    goal: str = ""
    question_type: str = "follow_up"
    anchor_candidates: list[str] = field(default_factory=list)
    acknowledge: Acknowledge = field(default_factory=Acknowledge)
    depth: str = "light"
    ask_permission: bool = False
    transition: str = "none"
    rationale: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def same_as(self, other: Move | None) -> bool:
        """Equal ignoring the rationale (which the talker never sees)."""
        if other is None:
            return False
        a, b = self.to_dict(), other.to_dict()
        a.pop("rationale"), b.pop("rationale")
        return a == b

    @classmethod
    def from_dict(cls, data: Any, issues: list[str] | None = None) -> Move:
        issues = issues if issues is not None else []
        d = _obj(data)
        ack = d.get("acknowledge")
        if isinstance(ack, str):
            ack = {"focus": ack}
        if not isinstance(ack, dict):
            ack = {}
        anchors = _str_list(d.get("anchor_candidates"), limit=10, item_limit=80)
        if len(anchors) > 3:
            issues.append("anchor_candidates: more than 3, kept the first 3")
        ap = d.get("ask_permission", False)
        if not isinstance(ap, bool):
            ap = str(ap).strip().lower() in ("true", "yes", "1")
        return cls(
            mode=_choice(d.get("mode"), MODES, "interview", "mode", issues),
            phase=_choice(d.get("phase"), PHASES, "themes", "phase", issues),
            theme=_choice(d.get("theme"), THEME_CHOICES, "stay", "theme", issues),
            goal=_text(d.get("goal"), limit=240),
            question_type=_choice(
                d.get("question_type"), QUESTION_TYPE_IDS, "follow_up", "question_type", issues
            ),
            anchor_candidates=anchors[:3],
            acknowledge=Acknowledge(
                focus=_text(ack.get("focus"), limit=160),
                type=_choice(ack.get("type"), ACK_TYPES, "simple", "acknowledge.type", issues),
            ),
            depth=_choice(d.get("depth"), DEPTHS, "light", "depth", issues),
            ask_permission=ap,
            transition=_choice(d.get("transition"), TRANSITIONS, "none", "transition", issues),
            rationale=_text(d.get("rationale"), limit=300),
        )

    @classmethod
    def from_json(cls, text: str, issues: list[str] | None = None) -> Move:
        return cls.from_dict(text, issues)


def opening_move() -> Move:
    """The briefing move Mia starts with, before the planner has run."""
    return Move(
        mode="interview",
        phase="briefing",
        theme="stay",
        goal=(
            "Greet them as Mia and give the short briefing: a relaxed chat of about ten "
            "minutes to build their profile, they can skip anything, and you'll recap at the "
            "end. Then check they're ready."
        ),
        question_type="introducing",
        anchor_candidates=[],
        acknowledge=Acknowledge(focus="", type="simple"),
        depth="light",
        ask_permission=False,
        transition="none",
        rationale="Session start: briefing.",
    )


# --------------------------------------------------------------------------
# PlannerState
# --------------------------------------------------------------------------
def empty_facts() -> dict[str, Any]:
    return {k: None for k in ALL_FACTS}


@dataclass
class Coverage:
    covered: list[str] = field(default_factory=list)
    in_progress: dict[str, str] = field(default_factory=dict)
    open: list[str] = field(default_factory=lambda: list(THEME_IDS))
    tensions: list[str] = field(default_factory=list)
    declined: list[str] = field(default_factory=list)
    facts: dict[str, Any] = field(default_factory=empty_facts)


@dataclass
class PlannerState:
    phase: str = "briefing"
    rapport: str = "low"
    coverage: Coverage = field(default_factory=Coverage)
    recent_moves: list[dict] = field(default_factory=list)
    turn: int = 0

    def to_dict(self) -> dict:
        return asdict(self)

    def to_json(self) -> str:
        return json.dumps(self.to_dict(), ensure_ascii=False)

    def missing_required(self) -> list[str]:
        f = self.coverage.facts
        return [k for k in REQUIRED_FACTS if f.get(k) in (None, "")]

    def under_age(self) -> bool:
        age = self.coverage.facts.get("age")
        return isinstance(age, int) and age < MIN_AGE

    @classmethod
    def from_dict(cls, data: Any, issues: list[str] | None = None) -> PlannerState:
        issues = issues if issues is not None else []
        d = _obj(data)
        cov = d.get("coverage") if isinstance(d.get("coverage"), dict) else {}

        def themes(v: Any) -> list[str]:
            return [t for t in _str_list(v) if t in THEME_IDS]

        in_prog = cov.get("in_progress")
        if isinstance(in_prog, list):  # the LLM schema sends [{"theme", "note"}]
            in_prog = {
                x.get("theme"): x.get("note", "")
                for x in in_prog
                if isinstance(x, dict) and x.get("theme")
            }
        if not isinstance(in_prog, dict):
            in_prog = {}
        in_prog = {k: _text(v, limit=160) for k, v in in_prog.items() if k in THEME_IDS}
        facts = empty_facts()
        raw_facts = cov.get("facts")
        if isinstance(raw_facts, list):  # [{"name", "value"}]
            raw_facts = {
                x.get("name"): x.get("value") for x in raw_facts if isinstance(x, dict)
            }
        if isinstance(raw_facts, dict):
            for k, v in raw_facts.items():
                if k not in facts:
                    continue
                if k == "age":
                    facts[k] = _age(v, issues)
                elif v not in (None, "", "null", "unknown"):
                    facts[k] = _text(v, limit=120)
        covered = themes(cov.get("covered"))
        open_ = cov.get("open")
        open_list = (
            themes(open_)
            if open_ is not None
            else [t for t in THEME_IDS if t not in covered and t not in in_prog]
        )
        recent = d.get("recent_moves")
        recent = [
            {
                "type": _choice(m.get("type"), QUESTION_TYPE_IDS, "follow_up", "recent.type", issues),
                "theme": _choice(m.get("theme"), THEME_CHOICES, "stay", "recent.theme", issues),
            }
            for m in (recent if isinstance(recent, list) else [])
            if isinstance(m, dict)
        ][-RECENT_MOVES_KEPT:]
        turn = d.get("turn", 0)
        try:
            turn = max(0, int(turn))
        except (TypeError, ValueError):
            issues.append(f"turn: invalid {turn!r}")
            turn = 0
        return cls(
            phase=_choice(d.get("phase"), PHASES, "briefing", "phase", issues),
            rapport=_choice(d.get("rapport"), RAPPORT, "low", "rapport", issues),
            coverage=Coverage(
                covered=covered,
                in_progress=in_prog,
                open=open_list,
                tensions=_str_list(cov.get("tensions"), limit=10),
                declined=_str_list(cov.get("declined"), limit=20, item_limit=60),
                facts=facts,
            ),
            recent_moves=recent,
            turn=turn,
        )

    @classmethod
    def from_json(cls, text: str, issues: list[str] | None = None) -> PlannerState:
        return cls.from_dict(text, issues)


def _age(v: Any, issues: list[str]) -> int | None:
    if v in (None, "", "null", "unknown"):
        return None
    try:
        age = int(float(str(v).strip()))
    except ValueError:
        issues.append(f"facts.age: invalid {v!r}")
        return None
    if not 0 < age < 120:
        issues.append(f"facts.age: out of range {age}")
        return None
    return age


def initial_state() -> PlannerState:
    return PlannerState()
