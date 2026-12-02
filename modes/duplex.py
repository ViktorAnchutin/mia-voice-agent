"""OpenAI GPT-Live: full-duplex speech-to-speech. The model handles turn-taking itself.

Uses OPENAI_API_KEY (straight to OpenAI) when set, otherwise LiveKit Inference credit.

Time to first audio, measured on the agent's own audio
------------------------------------------------------
LiveKit has no e2e_latency for duplex, and the session's user_state is useless as a start
mark here: GPT-Live closes the user's turn only once its own transcript has run 0.8 s past
the pause (or after 2 s of quiet), i.e. after Mia has already started talking. The generic
"state events" gap then measured from the *previous* turn (about 6 s against a true 1.7 s).

So this mode clocks the audio itself, on one wall clock in the agent process:
  start = end of the user's speech in the mic audio the agent receives (energy detector with
          an adaptive noise floor, so a quiet room's hiss doesn't count as speech)
  end   = LiveKit's started_speaking_at for Mia's reply (first audio frame handed to the room,
          or to the avatar).
Like LiveKit's e2e_latency in the other modes, it leaves out the network legs (browser ->
agent and agent -> ear, jitter buffers included). With the agent running on a laptop, a
browser-side check (fake mic, analyser on Mia's track) heard Mia 0.45-0.75 s later than this
number says (~0.25 s each way); an agent hosted next to the LiveKit server should add less.
A reply that starts while the user is still talking (cut-in, backchannel) gets no row.
"""

from __future__ import annotations

import base64
import logging
import os
import time
from collections import deque

import numpy as np
from livekit import rtc
from livekit.agents import AgentSession, inference, utils
# Private LiveKit modules and overrides (accepted risk, latency timing only): the
# _realtime.gpt_live import, and _Timing below overriding _handle_output_audio_delta /
# _emit_delegation and replacing _bstream. tests/test_livekit_contract.py checks they still
# exist, so a LiveKit upgrade fails there first.
from livekit.agents.inference.realtime.gpt_live import DuplexSession
from livekit.agents.llm._realtime.gpt_live import GPTLiveModel, GPTLiveSession

LABEL = "Duplex — OpenAI GPT-Live"
NOISE_CANCELLATION = False

logger = logging.getLogger("onboarding.duplex")

# Input audio goes to GPT-Live in chunks of this many ms. The plugin uses 100 ms; a chunk only
# leaves once full, so the model hears the silence after the user's last word up to 100 ms
# later. 20 ms: about -0.06 s median time to first audio (10 ms was no better). Costs 50
# websocket messages/s instead of 10, same bytes.
CHUNK_MS = int(os.getenv("DUPLEX_CHUNK_MS", "20"))

# GPT-Live has no turn-taking/eagerness/VAD setting (the session.start protocol carries only
# instructions, voice, history and delegation). A "reply right away" line in the voice
# instructions was tried and didn't help (median +0.1 s, within noise), so it's not used.


# --------------------------------------------------------------------------
# Audio clock: when the user stopped, when Mia's sound started
# --------------------------------------------------------------------------
_MIN_SPEECH_RMS = 0.004  # absolute floor for "speech" (about -48 dBFS)
_FLOOR_RATIO = 4.0  # speech must be this far above the room's noise floor
_HANGOVER = 0.3  # gaps between words shorter than this stay one segment
_MIN_SPEECH = 0.08  # loud audio shorter than this (a click, a bump) is not speech
_OUT_RMS = 0.0018  # GPT-Live's own output gate opens here (FixedGate: 0.0006 * 3)


def _rms(data: bytes | memoryview) -> float:
    samples = np.frombuffer(data, dtype=np.int16).astype(np.float32)
    return float(np.sqrt(np.mean(np.square(samples)))) / 32768.0 if samples.size else 0.0


class _AudioClock:
    def __init__(self) -> None:
        self.segments: deque[list[float]] = deque(maxlen=50)  # [start, end] of user speech
        self._levels: deque[float] = deque(maxlen=300)  # ~3 s of 10 ms frames
        self._floor = 0.0
        self._n = 0
        self._loud_since: float | None = None
        self._last_loud = 0.0
        self._open = False
        self.out_starts: deque[float] = deque(maxlen=50)  # Mia's sound arriving from the model
        self._out_last_loud = 0.0

    def on_input(self, frame: rtc.AudioFrame) -> None:
        now = time.time()
        rms = _rms(frame.data)
        self._levels.append(rms)
        self._n += 1
        if self._n % 25 == 0:  # noise floor: a low percentile of recent levels
            self._floor = sorted(self._levels)[len(self._levels) // 10]
        if rms > max(_MIN_SPEECH_RMS, self._floor * _FLOOR_RATIO):
            if self._loud_since is None:
                self._loud_since = now - frame.duration
            self._last_loud = now
            if not self._open and now - self._loud_since >= _MIN_SPEECH:
                self._open = True
                self.segments.append([self._loud_since, now])
            if self._open:
                self.segments[-1][1] = now
        elif self._loud_since is not None and now - self._last_loud > _HANGOVER:
            self._loud_since = None
            self._open = False

    def on_output(self, data: bytes) -> None:
        now = time.time()
        if _rms(data) > _OUT_RMS:
            if now - self._out_last_loud > 0.5:
                self.out_starts.append(now)
            self._out_last_loud = now

    def user_stop_before(self, t: float) -> tuple[float | None, bool]:
        """End of the user's last speech that began before t, and whether it overlapped t."""
        for start, end in reversed(self.segments):
            if start < t:
                return end, end > t
        return None, False

    def model_audio_at(self, after: float, before: float) -> float | None:
        return next((s for s in self.out_starts if after <= s <= before + 0.05), None)


# One job per process (LiveKit's default), so the newest session is this call's.
_clock = _AudioClock()


class _Timing:
    """Mixin for a GPT-Live session: feeds the audio clock and sends smaller input chunks.
    Relies on GPTLiveSession internals (see the note at the imports)."""

    def __init__(self, model) -> None:
        super().__init__(model)
        if CHUNK_MS != 100:
            self._bstream = utils.audio.AudioByteStream(24000, 1, samples_per_channel=24 * CHUNK_MS)

    def push_audio(self, frame: rtc.AudioFrame) -> None:
        _clock.on_input(frame)
        super().push_audio(frame)

    def _handle_output_audio_delta(self, event) -> None:
        if event.delta:
            _clock.on_output(base64.b64decode(event.delta))
        super()._handle_output_audio_delta(event)

    def _emit_delegation(self, delegation_id: str, *args, **kwargs) -> None:
        logger.info("gpt-live delegated a turn to the backend model (%s)", delegation_id)
        super()._emit_delegation(delegation_id, *args, **kwargs)


class _TimedInferenceSession(_Timing, DuplexSession):
    pass


class _TimedOpenAISession(_Timing, GPTLiveSession):
    pass


def _new_clock() -> None:
    global _clock
    _clock = _AudioClock()


class _TimedDuplexModel(inference.DuplexModel):
    """GPT-Live through LiveKit Inference (LiveKit credit)."""

    def session(self) -> _TimedInferenceSession:
        _new_clock()
        return _TimedInferenceSession(self)


class _TimedOpenAIModel(GPTLiveModel):
    """GPT-Live straight to OpenAI with OPENAI_API_KEY (billed by OpenAI)."""

    def session(self) -> _TimedOpenAISession:
        _new_clock()
        return _TimedOpenAISession(self)


def latency_report(user_m: dict, mia_m: dict, state_gap: float | None) -> dict | None:
    start = mia_m.get("started_speaking_at")
    if start is None:
        return None
    stop, overlapped = _clock.user_stop_before(start)
    if stop is None or overlapped or start - stop > 6:
        # Mia came in while the user was still talking (a backchannel or a cut-in), or this
        # isn't a reply to speech: there's no "time to first audio" to show.
        logger.info("no latency row: user stop=%s overlapped=%s mia start=%s", stop, overlapped, start)
        return None
    logger.debug("duplex latency stamps: user_stop=%.3f mia_start=%.3f", stop, start)
    parts = []
    # "model": until GPT-Live's first audible output reached the agent (its turn-taking
    # decision plus generation); the rest is playout, ~1 ms without the avatar.
    model_t = _clock.model_audio_at(stop, start)
    if model_t is not None:
        parts.append(["model", round(model_t - stop, 3)])
    pb = mia_m.get("playback_latency")
    if isinstance(pb, (int, float)) and pb > 0.01:
        parts.append(["avatar", round(pb, 3)])
    return {"first_audio": round(start - stop, 3), "source": "agent audio", "parts": parts}


# Only used if GPT-Live delegates a turn to the backend model, which it never did in testing
# (no tools); it costs nothing on ordinary turns.
RESPONSES_OPTIONS = {"model": "gpt-5.6-luna", "instructions": "There are no tools. Answer briefly."}


def build_session(avatar: bool) -> AgentSession:
    voice = os.getenv("VOICE", "marin")
    if key := os.getenv("OPENAI_API_KEY"):
        model = _TimedOpenAIModel(
            model="gpt-live-1", voice=voice, api_key=key, responses_options=RESPONSES_OPTIONS
        )
    else:
        model = _TimedDuplexModel(
            model="openai/gpt-live-1",
            voice=voice,
            extra_kwargs={"responses_options": RESPONSES_OPTIONS},
        )
    return AgentSession(llm=model)


def planner_instructions(planner_mode: str) -> str | None:
    """The agent's instructions for this planner mode, or None for agent.py's default
    INSTRUCTIONS. "on": the talker's stable startup prompt (framework.startup_prompt())."""
    if planner_mode != "on":
        return None
    from interview.framework import startup_prompt

    return startup_prompt()


def attach_planner(session: AgentSession, agent, runner, planner_mode: str) -> None:
    """Interview planner hook (docs/interview-planner-spec.md section 4, GPT-Live).

    Called by agent.py before session.start, only when the planner is "shadow" or "on".
    "on": the agent was built with planner_instructions("on") (GPT-Live fixes instructions at
    session.start) and moves are injected with append_thinking / append_instructions /
    append_commentary. "shadow": nothing is changed or injected; decisions are only logged.
    """
    from interview.talker_gptlive import attach

    attach(session, agent, runner, planner_mode)
    logger.info("gpt-live talker attached (planner=%s)", planner_mode)
