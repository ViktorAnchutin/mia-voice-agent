"""Turn handling shared by modes where LiveKit (not the model) decides when the user is done."""

from livekit.agents import TurnHandlingOptions, inference


def livekit_turn_handling(avatar: bool) -> TurnHandlingOptions:
    # VAD + the semantic turn detector decide when the user is done, and adaptive
    # interruption handling tells a real barge-in from a backchannel ("mm", "yeah").
    # Adaptive mode needs a VAD on the session.
    return TurnHandlingOptions(
        turn_detection=inference.TurnDetector(),
        # When the turn detector thinks you're done it waits min_delay; when it doubts (it
        # scored "Yep." and "How are you?" as unfinished) it waits max_delay. The default 2.5 s
        # made short answers feel slow, so cap it. Too low and long pauses mid-thought get cut.
        endpointing={"min_delay": 0.3, "max_delay": 1.2},
        interruption=(
            # With an avatar, audio plays out of LemonSlice's cloud renderer, which can't be
            # paused, only cleared. So adaptive mode can't do its instant "pause, then decide":
            # Mia keeps talking until the backchannel classifier confirms. Stop on plain VAD
            # instead (short min_duration so "mm" still doesn't cut her off).
            {"mode": "vad", "min_duration": 0.45, "resume_false_interruption": False}
            if avatar
            else {
                "mode": "adaptive",
                "min_duration": 0.3,
                "resume_false_interruption": True,
                "false_interruption_timeout": 1.0,
            }
        ),
    )


def _r(v):
    return round(v, 3) if isinstance(v, (int, float)) else None


def default_latency_report(user_m: dict, mia_m: dict, state_gap: float | None) -> dict | None:
    """What the page shows for one reply.

    user_m / mia_m: LiveKit's MetricsReport of the user's turn and of Mia's reply.
    state_gap: seconds from the user's state going speaking -> listening to Mia's state going
    -> speaking (session events; works in every mode, but its start depends on whoever
    detects the end of speech, so check it per mode).

    Returns {"first_audio": seconds, "source": str, "parts": [[label, seconds], ...]}, or
    None to show nothing. A mode can define its own latency_report() with this signature.
    """
    e2e = _r(mia_m.get("e2e_latency"))
    first = e2e if e2e is not None else _r(state_gap)
    if first is None:
        return None
    parts = [
        ["end-of-turn", _r(user_m.get("end_of_turn_delay"))],
        ["STT", _r(user_m.get("transcription_delay"))],
        ["LLM", _r(mia_m.get("llm_node_ttft"))],
        ["TTS", _r(mia_m.get("tts_node_ttfb"))],
    ]
    pb = _r(mia_m.get("playback_latency"))
    if pb is not None and pb > 0.01:
        parts.append(["avatar", pb])
    return {
        "first_audio": first,
        "source": "agent e2e" if e2e is not None else "state events",
        "parts": [p for p in parts if p[1] is not None],
    }
