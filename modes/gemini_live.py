"""Google Gemini Live: speech-to-speech through Google's own API (GEMINI_API_KEY).

Turn-taking (GEMINI_TURNS env):
- "gemini" (default): Gemini's automatic activity detection decides when the user is done
  and handles barge-in. Tested earlier via LiveKit Inference: ~1.35 s to first audio on a
  synthetic voice; shorter silence settings cut users off mid-sentence.
- "livekit": Gemini's activity detection is disabled and LiveKit's VAD + semantic turn
  detector decide (same as the cascade). Only possible with Google's plugin, not Inference.

Without GEMINI_API_KEY it falls back to LiveKit Inference (Gemini's turns only).

Latency: a local VAD gives the user's real end of speech (Gemini's own detection doesn't
report it), and latency_report measures from there to Mia's first audio frame leaving the
agent: the same span as the cascade's e2e. Network to and from the browser is not included.
"""

import os

from google.genai import types
from livekit.agents import AgentSession, inference
from livekit.plugins import google

from .common import livekit_turn_handling

LABEL = "Realtime — Google Gemini 3.8 Live"
NOISE_CANCELLATION = True

MODEL = "gemini-3.8-live"
# Gemini voices: Leda is "youthful"; Sulafat ("warm") and Aoede ("breezy") are alternatives.
VOICE = "Leda"
TURNS = os.getenv("GEMINI_TURNS", "gemini")
# The SDK's default Live endpoint version returned 404 for every model with this key;
# v1beta connects.
API_VERSION = "v1beta"

# Timestamps for the reply in progress. One job per process, so module state is per call.
_t: dict[str, float] = {}


def build_session(avatar: bool) -> AgentSession:
    _t.clear()
    key = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
    if not key:
        model = inference.RealtimeModel(model="google/gemini-3.8-live", voice=VOICE)
        session = AgentSession(llm=model, vad=inference.VAD())
    elif TURNS == "livekit":
        model = google.realtime.RealtimeModel(
            model=MODEL,
            voice=VOICE,
            api_key=key,
            api_version=API_VERSION,
            realtime_input_config=types.RealtimeInputConfig(
                automatic_activity_detection=types.AutomaticActivityDetection(disabled=True)
            ),
        )
        session = AgentSession(
            llm=model, vad=inference.VAD(), turn_handling=livekit_turn_handling(avatar)
        )
    else:
        model = google.realtime.RealtimeModel(
            model=MODEL, voice=VOICE, api_key=key, api_version=API_VERSION
        )
        session = AgentSession(llm=model, vad=inference.VAD())

    @session.on("user_state_changed")
    def _on_user_state(ev) -> None:
        if ev.old_state == "speaking" and ev.new_state != "speaking":
            # VAD end of speech, already backdated by the silence the VAD waited for.
            _t["user_end"] = ev.speech_timestamp or ev.created_at

    return session


def _r(v):
    return round(v, 3) if isinstance(v, (int, float)) else None


def latency_report(user_m: dict, mia_m: dict, state_gap: float | None) -> dict | None:
    """User's VAD end of speech -> Mia's first audio frame leaving the agent."""
    end = _t.pop("user_end", None)
    mia = mia_m.get("started_speaking_at")
    if end is None or mia is None or mia < end:
        return None  # no user turn, or Mia started before the user finished (cut-in)
    parts = []
    ttft = mia_m.get("llm_node_ttft") or mia_m.get("ttft")
    if isinstance(ttft, (int, float)) and ttft > 0:
        parts.append(["model first audio", _r(ttft)])
    return {
        "first_audio": _r(mia - end),
        "source": f"VAD end → agent audio, {TURNS} turns",
        "parts": parts,
    }
