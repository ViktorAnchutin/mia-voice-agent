"""The only LiveKit-aware file of the shared core: feeds an AgentSession's events to a
PlannerRunner, and TalkerAgent, the Agent base class a talker can hook into."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Protocol

from livekit.agents import (
    Agent,
    AgentSession,
    ConversationItemAddedEvent,
    ModelSettings,
    UserInputTranscribedEvent,
    llm,
)

from .runner import PlannerRunner

logger = logging.getLogger("onboarding.planner")


def attach_to_session(session: AgentSession, runner: PlannerRunner) -> Callable[[], None]:
    """Wire the session to the runner:
    user_input_transcribed (is_final False) -> runner.on_user_partial
    user_input_transcribed (is_final True)  -> runner.on_user_final
    conversation_item_added, user message   -> runner.on_user_message
    conversation_item_added, assistant msg  -> runner.on_agent_final (post-reply run)
    Returns a function that detaches the handlers.
    """

    def _on_transcribed(ev: UserInputTranscribedEvent) -> None:
        try:
            if ev.is_final:
                runner.on_user_final(ev.transcript)
            else:
                runner.on_user_partial(ev.transcript)
        except Exception:
            logger.exception("planner glue: user transcript handler failed")

    def _on_item(ev: ConversationItemAddedEvent) -> None:
        item = ev.item
        if not isinstance(item, llm.ChatMessage) or item.role not in ("user", "assistant"):
            return
        text = (item.text_content or "").strip()
        try:
            if item.role == "user":
                runner.on_user_message(text)
            else:
                runner.on_agent_final(text)
        except Exception:
            logger.exception("planner glue: conversation item handler failed")

    session.on("user_input_transcribed", _on_transcribed)
    session.on("conversation_item_added", _on_item)

    def detach() -> None:
        session.off("user_input_transcribed", _on_transcribed)
        session.off("conversation_item_added", _on_item)

    return detach


class AgentTalker(Protocol):
    """What TalkerAgent hands its nodes to. Each method gets the agent and does the base
    behaviour itself (e.g. Agent.default.llm_node(agent, ...))."""

    def llm_node(
        self,
        agent: Agent,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool],
        model_settings: ModelSettings,
    ) -> Any: ...

    async def on_user_turn_completed(
        self, agent: Agent, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None: ...


class TalkerAgent(Agent):
    """An Agent whose llm_node and on_user_turn_completed go to `talker` when one is set
    (before session.start), else to the normal Agent behaviour. Overriding these two nodes in
    a subclass is LiveKit's documented way to customise them (livekit-agents 1.9,
    voice/agent.py); the signatures here match that version."""

    def __init__(self, *, instructions: str, **kwargs: Any) -> None:
        super().__init__(instructions=instructions, **kwargs)
        self.talker: AgentTalker | None = None

    def llm_node(
        self,
        chat_ctx: llm.ChatContext,
        tools: list[llm.Tool],
        model_settings: ModelSettings,
    ) -> Any:
        if self.talker is not None:
            return self.talker.llm_node(self, chat_ctx, tools, model_settings)
        return super().llm_node(chat_ctx, tools, model_settings)

    async def on_user_turn_completed(
        self, turn_ctx: llm.ChatContext, new_message: llm.ChatMessage
    ) -> None:
        if self.talker is not None:
            await self.talker.on_user_turn_completed(self, turn_ctx, new_message)
            return
        await super().on_user_turn_completed(turn_ctx, new_message)
