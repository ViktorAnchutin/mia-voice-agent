"""One file per voice mode, so each can be tuned on its own.

Each module exposes:
    LABEL: str                      shown on the test page
    NOISE_CANCELLATION: bool        run ai-coustics on the user's mic before the model
    build_session(avatar: bool) -> AgentSession
"""

from . import duplex, gemini_live, pipeline

MODES = {"pipeline": pipeline, "gemini": gemini_live, "duplex": duplex}
