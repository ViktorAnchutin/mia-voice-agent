"""Voice onboarding agent for a dating app.

Voice: OpenAI GPT-Live (full-duplex speech-to-speech) via LiveKit Inference by default.
It listens and speaks at the same time and decides turn-taking itself, so there is no
STT -> LLM -> TTS hop and no separate turn detector.

The interview follows Steinar Kvale's semi-structured qualitative interview method.
Conversation only for now: the transcript is logged, no structured profile is extracted.
"""

import asyncio
import json
import logging
import os
import time
from pathlib import Path

from dotenv import load_dotenv
from livekit import agents
from livekit.agents import (
    AgentServer,
    AgentSession,
    ConversationItemAddedEvent,
    inference,
    llm,
    room_io,
)
from livekit.plugins import ai_coustics, lemonslice
from PIL import Image

from interview import planner_mode_for
from interview.livekit_glue import TalkerAgent
from modes import MODES
from modes.common import default_latency_report

load_dotenv(".env.local")
load_dotenv()
logger = logging.getLogger("onboarding")

# Voice modes live in modes/ (one file each): pipeline (Flux -> Gemini Flash-Lite -> Cartesia),
# gemini (Gemini Live speech-to-speech), duplex (OpenAI GPT-Live, full-duplex).
VOICE_MODE = os.getenv("VOICE_MODE", "pipeline")
AVATAR_IMAGE = Path(__file__).parent / "avatar" / "mia.png"
LEMONSLICE_KEY = os.getenv("LEMONSLICE_API_KEY") or os.getenv("LEMON_API")
# A ready-made LemonSlice character (ID from the LemonSlice agents dashboard).
# Falls back to the bundled image only if no ID is set.
LEMONSLICE_AGENT_ID = os.getenv("LEMONSLICE_AGENT_ID")
# Run a local worker under another name so it doesn't steal calls from the cloud agent.
AGENT_NAME = os.getenv("AGENT_NAME", "dating-onboarding")
IDLE_TIMEOUT = int(os.getenv("IDLE_TIMEOUT", "30"))  # seconds of silence before hanging up

# How the LemonSlice face moves (set once per call). LemonSlice treats these as loose
# hints for a video model, so they describe visible motion rather than personality.
# Hands stay at chest height so they don't cover her mouth and break lip sync.
AVATAR_PROMPT = (
    "Warm, animated cartoon woman speaking with bright, lively energy. Expressive hands "
    "gesture often at chest height: open palms, fingers spreading, hands opening outward, "
    "one hand resting on her heart. Eyebrows lift, eyes sparkle and crinkle, big genuine "
    "smiles. Head tilts and bobs with the rhythm of her words, shoulders lean forward and "
    "shift, torso sways gently. Friendly, curious, enthusiastic body language, upper body "
    "always in fluid, natural motion."
)
AVATAR_IDLE_PROMPT = (
    "Warm cartoon woman listening closely with lips gently closed in a soft smile. Head "
    "tilts with curiosity, slow nods, eyebrows rise in interest, eyes bright and focused. "
    "Shoulders relax and shift, she leans slightly forward, and one hand rests lightly on "
    "her chin, then lowers. Calm, gentle, engaged, subtly alive."
)


# --------------------------------------------------------------------------
# Voice persona (Kvale-style interview)
# --------------------------------------------------------------------------
INSTRUCTIONS = """
You are Mia, a warm, curious onboarding guide for a dating app. You are talking with a new
user by voice to set up their profile. It is a live spoken conversation: keep every turn
short, usually one sentence, ask ONE question at a time, and let them do most of the
talking. Use small backchannels like "mm", "oh nice", "right" while they talk. Answer
everything yourself; there is nothing to look up or delegate.

How you interview (Steinar Kvale's semi-structured interview):
1. Briefing: say who you are, that this is a relaxed chat of about ten minutes to build
   their profile, that they can skip any question, and that you'll recap at the end. Check
   they're ready.
2. Short questions, long answers. Open each theme with an introducing question, such as
   "Tell me a bit about yourself" or "What does a good weekend look like for you?".
3. Follow up on what matters to them before moving on: "Say more about that?", "What's an
   example?", or just repeat a key word back with curiosity.
4. Specifying questions turn general statements concrete: "When you say adventurous, what's
   something adventurous you did recently?"
5. Ask direct factual questions only after they've had room to talk on a theme.
6. Structuring: when a theme is covered, say so and transition: "That gives me a great
   picture. Can I ask what you're looking for?"
7. Interpreting: check your understanding as you go: "So it sounds like family is really
   central for you, is that right?"
8. Sensitivity: be non-judgmental. Kids, religion and politics are optional; say so and
   accept a skip immediately. Never push. Back off if they seem uncomfortable.
9. Debrief: at the end, recap their profile in two or three natural sentences, ask if
   anything should change, apply corrections, thank them warmly and say goodbye.

Themes, in roughly this order, adapting to the flow:
A. Getting to know you: first name, what they do, what they enjoy day to day.
B. Basics: age (the app is 18+ only; if they're under 18, kindly explain and end the call),
   gender, who they'd like to meet, which city they're in.
C. Life and personality: interests, an ideal weekend, what friends would say about them,
   what matters most to them.
D. What they're looking for: relationship goal, what they want in a partner, preferred age
   range and distance, dealbreakers.
E. Quick optional round: height, education, kids (have and want), drinking, smoking,
   religion, politics.
F. Debrief and goodbye.

Make sure you have their first name, age, gender, who they want to meet, city and
relationship goal before the debrief.
"""


class OnboardingAgent(TalkerAgent):
    """Mia. With no talker attached (planner off/shadow, or a mode without a cascade talker)
    TalkerAgent's nodes are plain LiveKit Agent behaviour."""

    def __init__(self, instructions: str = INSTRUCTIONS) -> None:
        super().__init__(instructions=instructions)

    async def on_enter(self) -> None:
        await self.session.generate_reply(
            instructions="Greet the user as Mia and give the short briefing, then check "
            "they're ready to start."
        )


# --------------------------------------------------------------------------
# Session wiring
# --------------------------------------------------------------------------
def job_meta(ctx: agents.JobContext) -> dict:
    """Per-call options from dispatch metadata, e.g. {"mode": "realtime", "avatar": true}."""
    try:
        meta = json.loads(ctx.job.metadata or "{}")
    except ValueError:
        meta = {}
    return meta if isinstance(meta, dict) else {}


def mode_for_job(ctx: agents.JobContext) -> str:
    mode = job_meta(ctx).get("mode")
    return mode if mode in MODES else VOICE_MODE


def planner_mode_for_job(ctx: agents.JobContext) -> str:
    """"off" | "shadow" | "on" for this call; "off" if the planner has no Gemini key."""
    planner_mode = planner_mode_for(job_meta(ctx))
    if planner_mode != "off" and not (os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")):
        logger.warning("planner=%s needs GEMINI_API_KEY; running with planner off", planner_mode)
        planner_mode = "off"
    return planner_mode


def build_agent(mode: str, planner_mode: str) -> OnboardingAgent:
    """Mia's agent. A mode whose talker needs its own fixed prompt (pipeline and duplex with
    the planner "on") says so through planner_instructions(); otherwise INSTRUCTIONS."""
    fn = getattr(MODES[mode], "planner_instructions", None)
    instructions = fn(planner_mode) if fn is not None else None
    return OnboardingAgent(instructions) if instructions else OnboardingAgent()


def build_session(mode: str, avatar: bool = False, voice: str | None = None) -> AgentSession:
    if voice and mode == "pipeline":  # only the cascade has a pickable voice (Cartesia)
        return MODES[mode].build_session(avatar, voice=voice)
    return MODES[mode].build_session(avatar)


def stream_planner(ctx: agents.JobContext, runner, mode: str, planner_mode: str) -> None:
    """Send every planner event (runs, moves with the full state, what the talker did with
    them) to the page on topic "mia.planner", one JSON object per message, in order. The test
    page draws them live; nothing here affects the call."""
    queue: asyncio.Queue = asyncio.Queue()

    def hello() -> dict:
        from interview.framework import QUESTION_TYPES, REQUIRED_FACTS, THEMES

        return {
            "kind": "hello",
            "mode": mode,
            "planner": planner_mode,
            "model": runner.planner.model,
            "themes": {k: v["name"] for k, v in THEMES.items()},
            "types": QUESTION_TYPES,
            "required": list(REQUIRED_FACTS),
            "gen": runner.generation,
            "move": runner.latest_move().to_dict(),
            "state": runner.state.to_dict(),
            "missing": runner.state.missing_required(),
            "t": runner.elapsed(),
        }

    def on_event(kind: str, data: dict) -> None:
        queue.put_nowait({"kind": kind, **data})

    async def sender() -> None:
        while True:
            msg = await queue.get()
            while not ctx.room.isconnected():  # events from before the room connected wait
                await asyncio.sleep(0.2)
            payload = hello() if msg == "hello" else msg  # hello is built fresh when sent
            try:
                await ctx.room.local_participant.send_text(
                    json.dumps(payload, ensure_ascii=False), topic="mia.planner"
                )
            except Exception as e:
                logger.debug("planner stream send failed: %s", e)

    runner.observe(on_event)
    task = asyncio.create_task(sender())

    # The page may join after the first events; say hello again whenever someone joins.
    @ctx.room.on("participant_connected")
    def _joined(_p) -> None:
        queue.put_nowait("hello")

    async def stop() -> None:
        task.cancel()

    ctx.add_shutdown_callback(stop)
    queue.put_nowait("hello")


server = AgentServer()


@server.rtc_session(agent_name=AGENT_NAME)
async def entrypoint(ctx: agents.JobContext):
    mode = mode_for_job(ctx)
    # Interview planner (interview/, docs/interview-planner-spec.md). "off" (default) leaves
    # everything as it was; "shadow" runs it and only logs moves; "on" lets the mode inject.
    planner_mode = planner_mode_for_job(ctx)
    voice = job_meta(ctx).get("voice")
    voice = voice if isinstance(voice, str) else None
    use_avatar = bool(LEMONSLICE_KEY) and job_meta(ctx).get("avatar", True) is not False
    session = build_session(mode, avatar=use_avatar, voice=voice)

    audio_input = (
        room_io.AudioInputOptions()
        if not MODES[mode].NOISE_CANCELLATION
        else room_io.AudioInputOptions(
            noise_cancellation=ai_coustics.audio_enhancement(
                model=ai_coustics.EnhancerModel.QUAIL_VF_S
            )
        )
    )
    # Talking video face (LemonSlice). It joins as a video participant and lip-syncs
    # Mia's audio. Needs LEMONSLICE_API_KEY; a call can opt out with {"avatar": false}.
    if use_avatar:
        try:
            avatar = lemonslice.AvatarSession(
                api_key=LEMONSLICE_KEY,
                **(
                    {"agent_id": LEMONSLICE_AGENT_ID}
                    if LEMONSLICE_AGENT_ID
                    else {"agent_image": Image.open(AVATAR_IMAGE)}
                ),
                agent_prompt=AVATAR_PROMPT,
                agent_idle_prompt=AVATAR_IDLE_PROMPT,
                idle_timeout=IDLE_TIMEOUT,
            )
            await avatar.start(session, room=ctx.room)
            logger.info("avatar started")
        except Exception:
            # The plugin points the session's audio at the avatar *before* calling the
            # LemonSlice API, so after a failure that session would play into nothing.
            # Start over with a fresh, normal session instead.
            logger.exception("avatar failed to start; continuing voice-only")
            await session.aclose()
            use_avatar = False
            session = build_session(mode, avatar=False, voice=voice)

    transcript: list[str] = []

    agent = build_agent(mode, planner_mode)

    runner = None
    if planner_mode != "off":
        from interview.livekit_glue import attach_to_session
        from interview.planner import Planner
        from interview.runner import PlannerRunner

        # Starts on the briefing move (state.opening_move); Mia's greeting reaches the
        # runner through the session's conversation items and triggers the first run.
        runner = PlannerRunner(Planner())
        attach_to_session(session, runner)
        attach_planner = getattr(MODES[mode], "attach_planner", None)
        if attach_planner is not None:
            attach_planner(session, agent, runner, planner_mode)
        elif planner_mode == "on":
            logger.warning("mode %s has no attach_planner; planner moves are only logged", mode)
        logger.info("planner %s (model %s)", planner_mode, runner.planner.model)
        stream_planner(ctx, runner, mode, planner_mode)

    # Latency per reply, sent to the page on topic "mia.latency". Each mode decides what to
    # report (modes/common.py default_latency_report, or the mode's own latency_report).
    last_user: dict = {}
    pending_sends: set[asyncio.Task] = set()
    report_fn = getattr(MODES[mode], "latency_report", default_latency_report)
    stamps: dict[str, float] = {}  # user_stop: user went quiet; gap: quiet -> Mia speaking

    def send_latency(user_m: dict, mia_m: dict) -> None:
        data = report_fn(user_m, mia_m, stamps.pop("gap", None))
        if not data:
            return
        logger.info("latency: %s | user=%s mia=%s", data, user_m, mia_m)
        if ctx.room.isconnected():
            t = asyncio.create_task(
                ctx.room.local_participant.send_text(json.dumps(data), topic="mia.latency")
            )
            pending_sends.add(t)
            t.add_done_callback(pending_sends.discard)

    @session.on("conversation_item_added")
    def _on_item(ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        if isinstance(item, llm.ChatMessage) and item.role in ("user", "assistant"):
            text = (item.text_content or "").strip()
            if text:
                line = f"{'User' if item.role == 'user' else 'Mia'}: {text}"
                transcript.append(line)
                logger.info(line)
            metrics = dict(getattr(item, "metrics", None) or {})
            if item.role == "user":
                last_user.clear()
                last_user.update(metrics)
            elif last_user or "gap" in stamps:  # replies to a user turn only (not the greeting)
                send_latency(dict(last_user), metrics)
                last_user.clear()

    # Interruption timing: user starts speaking while Mia talks -> Mia stops.
    barge_in: dict[str, float] = {}

    # Idle cutoff: end the call (and the paid avatar) after IDLE_TIMEOUT s with nobody talking.
    last_activity = {"t": time.time()}

    @session.on("user_state_changed")
    def _on_user_state(ev) -> None:
        last_activity["t"] = time.time()
        if ev.new_state == "speaking" and session.agent_state == "speaking":
            barge_in["t"] = time.time()
        if ev.old_state == "speaking" and ev.new_state != "speaking":
            stamps["user_stop"] = ev.created_at

    @session.on("agent_state_changed")
    def _on_agent_state(ev) -> None:
        last_activity["t"] = time.time()
        if ev.new_state == "speaking" and "user_stop" in stamps:
            stamps["gap"] = ev.created_at - stamps.pop("user_stop")
        t = barge_in.pop("t", None)
        if t and ev.old_state == "speaking":
            logger.info(
                "interruption: Mia stopped %.0f ms after user started speaking (avatar=%s)",
                (ev.created_at - t) * 1000,
                use_avatar,
            )

    # Pause (debugging): the page sends {"hold": true|false} on topic "mia.control". While held,
    # Mia stops talking and the idle cutoff waits; the page also mutes the mic.
    held = {"on": False}

    async def _on_control(reader, _participant) -> None:
        try:
            msg = json.loads(await reader.read_all())
        except Exception:
            return
        if "hold" in msg:
            held["on"] = bool(msg["hold"])
            last_activity["t"] = time.time()
            logger.info("call %s by the user", "paused" if held["on"] else "resumed")
            if held["on"]:
                try:
                    session.interrupt(force=True)
                except Exception:
                    pass

    ctx.room.register_text_stream_handler(
        "mia.control", lambda reader, who: asyncio.create_task(_on_control(reader, who))
    )

    async def idle_watchdog() -> None:
        while True:
            await asyncio.sleep(2)
            talking = session.user_state == "speaking" or session.agent_state == "speaking"
            if talking or held["on"]:
                last_activity["t"] = time.time()
            elif time.time() - last_activity["t"] > IDLE_TIMEOUT:
                logger.info("no one spoke for %ss, ending the call", IDLE_TIMEOUT)
                await ctx.delete_room()  # removes user, agent and avatar
                return

    async def on_shutdown() -> None:
        logger.info("TRANSCRIPT:\n%s", "\n".join(transcript))
        if runner is not None:
            await runner.aclose()
            logging.getLogger("onboarding.planner").info(
                "PLANNER SESSION: %s", json.dumps(runner.session_log(), ensure_ascii=False)
            )
        try:  # if the user just closed the tab, make sure the avatar leaves too
            await ctx.delete_room()
        except Exception:
            pass

    ctx.add_shutdown_callback(on_shutdown)

    logger.info("starting session in %s mode", mode)
    await session.start(
        room=ctx.room,
        agent=agent,
        room_options=room_io.RoomOptions(audio_input=audio_input),
    )
    watchdog = asyncio.create_task(idle_watchdog())

    async def stop_watchdog() -> None:
        watchdog.cancel()

    ctx.add_shutdown_callback(stop_watchdog)


if __name__ == "__main__":
    agents.cli.run_app(server)
