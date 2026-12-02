"""Cascade: Flux STT -> Gemini 3.5 Flash-Lite -> Cartesia Sonic 3.6, with preemptive generation.

Each model uses the provider's own API key when it's in .env (DEEPGRAM_API_KEY,
GEMINI_API_KEY, CARTESIA_API_KEY), otherwise LiveKit Inference credit.
"""

import os
import re

from livekit.agents import AgentSession, TurnHandlingOptions, inference
from livekit.plugins import cartesia, deepgram, google

from .common import _r, default_latency_report, livekit_turn_handling

LABEL = "Pipeline — Flux STT → Gemini 3.5 Flash-Lite → Cartesia Sonic 3.6"
NOISE_CANCELLATION = True

# Flux sends an "eager" end-of-turn (LiveKit: preflight transcript) before its final
# EndOfTurn. LiveKit starts the preemptive reply (LLM + Cartesia) on it, but only plays it
# once the turn is confirmed (Flux final + LiveKit turn detector), so Mia doesn't speak
# earlier; she just has the reply ready. At the default eager threshold (0.5) the preflight
# came only ~0.18 s before the final; at 0.3 it comes ~0.5 s before, which hides most of
# the LLM + TTS time. Cost: more preemptive LLM/TTS requests that get thrown away (~1.45 per
# user turn vs ~1.06). eot_threshold stays at Flux's default (0.7) so cut-offs don't increase.
FLUX_OPTS = {"eager_eot_threshold": 0.3}


# Cartesia "Jacqueline": confident, young American female; low-latency TTS
VOICE = "9626c31c-bec5-4cca-baa8-f8ba9e84c8bc"


def _stt():
    if key := os.getenv("DEEPGRAM_API_KEY"):
        return deepgram.STTv2(model="flux-general-en", api_key=key, **FLUX_OPTS)
    return inference.STT(model="deepgram/flux-general", language="en", extra_kwargs=FLUX_OPTS)


# Flash-Lite: first token ~0.5-0.8 s on Google's API. Gemma 4 (gemma-4-31b-it) was the plan,
# but Google's free tier returned 503 "high demand" for it on every call (2026-12-01); set
# CASCADE_LLM=gemma-4-31b-it to try it again.
LLM_MODEL = os.getenv("CASCADE_LLM", "gemini-3.5-flash-lite")


def _llm():
    if key := os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY"):
        return google.LLM(model=LLM_MODEL, api_key=key)
    return inference.LLM(model=f"google/{LLM_MODEL}")


# The test page can pick another Cartesia voice per call (list: web/voices/index.json);
# anything that isn't a Cartesia voice id falls back to VOICE.
_VOICE_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")


def _tts(voice: str | None = None):
    voice = voice if voice and _VOICE_ID.match(voice) else VOICE
    if key := os.getenv("CARTESIA_API_KEY"):
        return cartesia.TTS(model="sonic-3.6", voice=voice, api_key=key)
    return inference.TTS(model="cartesia/sonic-3.6", voice=voice)


def build_session(avatar: bool, voice: str | None = None) -> AgentSession:
    return AgentSession(
        stt=_stt(),
        llm=_llm(),
        tts=_tts(voice),
        vad=inference.VAD(),
        turn_handling=TurnHandlingOptions(
            **livekit_turn_handling(avatar),
            # Each preflight that changes the transcript restarts the preemptive reply; the
            # default cap of 3 per turn ran out on halting answers ("Yes." ... "Yes, I'm
            # ready." ...), and then the final turn got no head start at all.
            preemptive_generation={"enabled": True, "preemptive_tts": True, "max_retries": 6},
        ),
    )


def latency_report(user_m: dict, mia_m: dict, state_gap: float | None) -> dict | None:
    """Default breakdown plus "after turn end": the wait from the turn being confirmed to
    Mia's first audio. With the preemptive reply LLM and TTS overlap end-of-turn, so they
    no longer add up to the total; this part shows what is left of them."""
    data = default_latency_report(user_m, mia_m, state_gap)
    eot = user_m.get("end_of_turn_delay")
    e2e = mia_m.get("e2e_latency")
    if data and isinstance(eot, (int, float)) and isinstance(e2e, (int, float)):
        data["parts"] = [p for p in data["parts"] if p[0] != "STT"]  # = end-of-turn with Flux
        data["parts"].insert(1, ["after turn end", _r(max(e2e - eot, 0.0))])
    return data


def planner_instructions(planner_mode: str) -> str | None:
    """The agent's instructions for this planner mode, or None for agent.py's default
    INSTRUCTIONS. "on": the talker's stable startup prompt (framework.startup_prompt())."""
    if planner_mode != "on":
        return None
    from interview.framework import startup_prompt

    return startup_prompt()


def attach_planner(session: AgentSession, agent, runner, planner_mode: str) -> None:
    """Interview planner hook, called by agent.py before session.start when the planner is
    "shadow" or "on" (docs/interview-planner-spec.md section 4, Cascade).

    shadow: nothing to do here; the runner (attached by agent.py) plans and logs moves.
    on:     the agent (a TalkerAgent built with planner_instructions("on")) gets the cascade
            talker, which puts the current move as a private note in every LLM request
            (interview/talker_cascade.py).
    """
    if planner_mode != "on":
        return
    from interview.talker_cascade import attach

    attach(session, agent, runner)
