# Frameworks and realtime APIs for a planner/director + talker split (state as of 2026-12-02)

Method note: about 20 searches and fetches of official docs. All claims below come from pages fetched or search-summarised on 2026-12-02. Where only a search summary (not a full page fetch) backed a claim, it is marked "(search summary)". Model names such as "gpt-6-luna" and "gpt-5.6-luna" are given exactly as the docs printed them.

## OpenAI: chat-supervisor, sequential handoff, Realtime API mid-session steering, GPT-Live delegation

### Takeaway
OpenAI has two separate steering stories:
- **Realtime API (gpt-realtime family):** fully mutable. `session.update` can replace instructions at any time, and out-of-band responses handle side tasks. The openai-realtime-agents repo shows the "chat-supervisor" pattern, in which a fast realtime model calls a slower text model through a tool, with about 2 s of added latency covered by a filler phrase.
- **GPT-Live (full-duplex, 2026):** instructions are immutable after startup. Steering happens only through additive append channels (`session.instructions.append`, `session.thinking.append`, `session.commentary.append`, at most 500 tokens each) and through a delegation mode (`responses` or `client`) chosen when the session is created.

### Cited Findings
**openai-realtime-agents repo (chat-supervisor and sequential handoff)**
- **Chat-supervisor split.** The chat agent is a realtime model (schematic: `gpt-4o-realtime-mini`). It handles greetings, casual talk and information collection. The supervisor is a text model (`gpt-4.1`) that handles tool calls and harder responses. The chat agent "forwards message/context" to the supervisor, which returns the response. Tasks are "opted in" to the chat agent. — [openai/openai-realtime-agents](https://github.com/openai/openai-realtime-agents)
- **Filler and latency.** Responses that need the supervisor often start with a filler such as "Let me think" or "give me a moment to check on that". The example shows about 2 s between the end of the filler and the start of the supervisor's answer. The README calls this "a small increase in latency" compared with a fully realtime agent, and says stitched STT-LLM-TTS pipelines often take 1.5 s or more. — [openai-realtime-agents](https://github.com/openai/openai-realtime-agents)
- **Tuning.** For lower cost, the README suggests `gpt-4o-mini-realtime` with `gpt-4.1-mini`. For harder tasks it suggests chain-of-thought in the supervisor prompt (at a latency cost) or an `o4-mini` reasoning supervisor. — [openai-realtime-agents](https://github.com/openai/openai-realtime-agents)
- **Sequential handoff.** "Handoffs are decided by the model and coordinated via tool calls," with allowed handoffs defined in an agent graph. "A handoff triggers a session.update event with new instructions and tools." The pattern is Swarm-inspired. In the retail example, the returns agent escalates eligibility decisions to `o4-mini`. — [openai-realtime-agents](https://github.com/openai/openai-realtime-agents)
- **"Responder-thinker".** The README does not use this term. I found no official OpenAI source for it. — [openai-realtime-agents](https://github.com/openai/openai-realtime-agents)

**Realtime API**
- **Mutable instructions.** You send `session.update` "with the new instructions in `session.instructions`". "Most session properties can be updated at any time." The exception is `voice`, once the model has produced audio. — [OpenAI Realtime conversations guide](https://developers.openai.com/api/docs/guides/realtime-conversations)
- **Per-response instructions.** `response.create` accepts an `instructions` field. Every `conversation.item.create` example in the guide uses `role: "user"`, and the guide does not document system or developer roles there. — [Realtime conversations guide](https://developers.openai.com/api/docs/guides/realtime-conversations)
- **Out-of-band responses.** Setting `response.conversation` to `"none"` creates a response that is not added to the default conversation. It can be tagged with `metadata` and given a custom `input` array. Use it for side tasks such as classification inside the same session. — [Realtime conversations guide](https://developers.openai.com/api/docs/guides/realtime-conversations)

**GPT-Live**
- **What it is.** GPT-Live is OpenAI's full-duplex voice model. It listens and speaks at once and decides when turns start and stop. Under the default "responses" delegation, reasoning and tool work go to a backend Responses model. (search summary) — [Getting started with GPT-Live](https://developers.openai.com/api/docs/guides/live); [LiveKit GPT-Live plugin](https://docs.livekit.io/agents/models/realtime/plugins/gpt-live/)
- **Responses delegation.** GPT-Live calls the configured Responses model (example: `"gpt-6-luna"`) and supplies conversation context. Hosted tools run automatically. Custom functions return results through `response.item.create` and then `response.create`. — [Delegation and tools in GPT-Live](https://developers.openai.com/api/docs/guides/live-delegation)
- **Client delegation** (`delegation: {type: "client"}`). Your app runs any model, agent or service and sends the results back.
  - `session.delegation.created` carries only metadata (`delegation.id`, `delegation.target`), not the task text, so the app must track the conversation from transcript events.
  - `acknowledgement_delay_ms` controls when the automatic acknowledgement happens.
  - The mode is fixed at session creation. Switching modes needs a new session.
  - [Live delegation guide](https://developers.openai.com/api/docs/guides/live-delegation)
- **Append channels.** All three events take plain-string `content` of up to 500 tokens, plus `delegation_id` (`null` for session-wide). Each is acknowledged with `session.*.appended`, matched through `client_event_id`.
  - `session.instructions.append` adds instructions for the live conversation. It "can interrupt the model's current speech or behavior". It does not cancel backend work or change the backend prompt.
  - `session.thinking.append` adds silent context for later replies. An empty `content` cancels pending automatic acknowledgements.
  - `session.commentary.append` adds content the model should say aloud. It "is trained to paraphrase the text". Send it only after the result is verified.
  - [Live delegation guide](https://developers.openai.com/api/docs/guides/live-delegation)
- **Immutability and limits.** `instructions` is set at startup and cannot be replaced. Disallowed changes fail with `immutable_field_update`. `session.update` only changes fields under `session.delegation.responses` (model, instructions, tools, tool_choice).
  - Limits: startup instructions up to 16,384 tokens; startup history up to 128 messages and 8,192 tokens; context window 128k tokens, with summarisation above 90% usage.
  - Standby: `session.wake_policy.type: "speech"` and `session.idle_timeout_s` (5 to 60 s).
  - [Managing GPT-Live sessions](https://developers.openai.com/api/docs/guides/live-conversations)
- **Latency guidance.** Reuse backend connections, keep reusable input stable for caching, and stream verified chunks with `commentary.append`. Speculative work can start from transcript fragments before the delegation event arrives, but discard outdated results. For Responses delegation, tune `reasoning.effort` and `service_tier` (`auto`, `default`, `flex`, `priority`). — [Live delegation guide](https://developers.openai.com/api/docs/guides/live-delegation)
- **LiveKit wrapper.** The methods are `append_instructions` (a standing rule added to the persona, not a replacement), `append_thinking` and `append_commentary`. Appended content does not appear in `session.history`.
  - Setting new instructions mid-session raises `RealtimeError`. Tools and tool choice can change mid-session.
  - An agent handoff that changes instructions or chat context starts a new GPT-Live session. A handoff that changes only tools keeps the connection.
  - The default backend is `gpt-5.6-luna`. In `client` mode the plugin ignores `@function_tool`.
  - [LiveKit GPT-Live plugin](https://docs.livekit.io/agents/models/realtime/plugins/gpt-live/)
- **"Decisions" delegation and triggers.** The LiveKit plugin says it "does not expose OpenAI Decisions delegation or session triggers", which implies such a mode exists in the raw API. Both OpenAI guides I fetched list only `client` and `responses`. — [LiveKit plugin](https://docs.livekit.io/agents/models/realtime/plugins/gpt-live/), contradicted (by omission) by [Managing GPT-Live sessions](https://developers.openai.com/api/docs/guides/live-conversations)

### Inferences
- **On the Realtime API,** a slow planner can rewrite the talker's instructions every turn with `session.update`. That makes it the most flexible "director" target.
- **On GPT-Live,** the director is limited to additive, 500-token nudges, and accumulated appends cannot be removed. Planner output should be short deltas ("now ask about X"), not whole re-written prompts.
- **GPT-Live client delegation** is effectively a built-in "talker calls thinker" hook. Pairing `thinking.append` (silent context) with `commentary.append` (say this now) maps directly onto a director/talker split.

### Gaps
- Official documentation of the GPT-Live "decisions" mode and its triggers was not found. Check the OpenAI API reference directly.
- I did not verify whether the Realtime API accepts `role: "system"` items in `conversation.item.create`. Older community usage suggests it does, but this guide doesn't show it.
- No official OpenAI blog post on "responder-thinker" was found.

## LiveKit Agents (1.x)

### Takeaway
LiveKit has the richest set of hooks for a background director:
- `on_user_turn_completed` injects context per turn (or raises `StopResponse`).
- An `llm_node` override handles custom inference.
- `update_instructions` and `update_chat_ctx` handle persistent changes.
- `AgentTask`, the supervisor pattern and async tools cover multi-agent and background work.

The official "supervisor" pattern blocks on typed task results. It is not a concurrent background reasoner.

### Cited Findings
- **`on_user_turn_completed`.** Runs after the user's turn ends and before the reply. It receives `turn_ctx` and `new_message`.
  - Content added to `turn_ctx` (for example RAG results) lasts only for the current turn. Call `update_chat_ctx` to keep it.
  - Raising `StopResponse` skips the reply.
  - With realtime models, turn detection must move into the agent for this hook to work.
  - [LiveKit pipeline nodes and hooks](https://docs.livekit.io/agents/build/nodes/)
- **`llm_node` override.** Can modify the chat context before inference or plug in a custom LLM. `Agent.default.llm_node` keeps the default behaviour. Yielding `FlushSentinel` sends text produced so far to TTS early, which fills silence during slow work. — [LiveKit nodes](https://docs.livekit.io/agents/build/nodes/)
- **Documented fast pre-response pattern.** In `on_user_turn_completed`, a smaller model generates a short filler. It is played with a non-awaited `say(..., add_to_chat_ctx=False)` while the main LLM runs, and the context is trimmed with `copy`/`truncate` to keep the fast model quick. — [LiveKit nodes](https://docs.livekit.io/agents/build/nodes/)
- **`update_instructions`.** The Python `Agent` has an async `update_instructions(instructions)` for runtime changes. A community feature request notes that the Node.js SDK lacked it. (search summary) — [livekit.agents.voice reference](https://docs.livekit.io/reference/python/livekit/agents/voice/index.html); [community request](https://community.livekit.io/t/feature-request-updateinstructions-support-in-node-js-agents-sdk/1410)
- **Supervisor pattern.** A long-lived supervisor `Agent` routes discrete work to `AgentTask[ResultType]` specialists. Each has its own instructions, tools and LLM loop, and finishes with `self.complete(...)`. Delegation usually goes through a function tool that awaits the task, passing `chat_ctx.copy(exclude_instructions=True)`. Node.js uses `voice.AgentTask.create<T>()` with `.run()`. — [LiveKit supervisor pattern](https://docs.livekit.io/agents/logic/supervisor-pattern/)
- **Latency trade-off.** With the supervisor pattern "the conversation waits for a typed result". Subagent delegation lets the conversation continue while slow reasoning runs, and the result arrives in a later turn. Pass history only when needed. — [LiveKit supervisor pattern](https://docs.livekit.io/agents/logic/supervisor-pattern/)
- **Async tools.** `AsyncRunContext` opts a tool into background execution. There is an official travel-assistant example that searches in the background and gives progress updates. The Tasks API is described as experimental (search summary). — [LiveKit async tools](https://docs.livekit.io/agents/logic/tools/async/); [livekit/agents PR #6660](https://github.com/livekit/agents/pull/6660)
- **Related pages** (handoffs, tasks, workflows): [handoffs](https://docs.livekit.io/agents/handoffs/), [tasks](https://docs.livekit.io/agents/logic/tasks/), [beta workflows module](https://docs.livekit.io/reference/python/livekit/agents/beta/workflows/index.html), [LiveKit blog: supervisor pattern for voice agents](https://livekit.com/blog/supervisor-pattern-voice-agents)

### Inferences
- **Director built from these hooks.** Run a background asyncio task that watches the transcript (`conversation_item_added` or similar events) with a slower LLM. It calls `update_instructions` or `update_chat_ctx` on the active agent, and the next turn picks up the new state. Keep the talker's `on_user_turn_completed` hook fast.
- **GPT-Live inside LiveKit.** If the talker is GPT-Live, `update_instructions` raises an error. Use `append_instructions` / `append_thinking` instead (see the OpenAI section).

### Gaps
- No official LiveKit example of a concurrent "background reasoner/thinking" director was found.
- How `preemptive_generation` interacts with `on_user_turn_completed` context injection was not documented on the pages fetched. A preemptive draft may be generated before the injected context lands. Verify in the turn-detection docs.

## Pipecat

### Takeaway
- **Pipecat Flows** is now built into core pipecat (≥1.5.0, `pipecat.flows`). It is a node/state-machine layer in which functions return the next node, and it rewrites the LLM's context and tools at each transition.
- **No speech-to-speech models.** Flows explicitly does not support Gemini Live, OpenAI Realtime, Ultravox or Nova Sonic.

### Cited Findings
- **Packaging.** The standalone `pipecat-ai-flows` is deprecated and frozen. Flows ships in `pipecat-ai` from 1.5.0 under `pipecat.flows`, and imports change from `pipecat_flows` to `pipecat.flows`. Examples live under `examples/flows`. — [pipecat-ai/pipecat-flows README](https://github.com/pipecat-ai/pipecat-flows)
- **Nodes.** A flow is a graph of nodes, each focused on one task with only the tools it needs.
  - It can be declarative (a YAML/JSON config with Python handlers) or programmatic (`NodeConfig` objects).
  - The config holds per-node prompts, tools, transitions and pre/post actions.
  - In a programmatic flow, functions "do their work and return the next node".
  - [Pipecat Flows guide](https://docs.pipecat.ai/guides/features/pipecat-flows)
- **Supported LLMs.** Cascaded pipelines with function-calling text LLMs only (OpenAI, Anthropic, Gemini, Bedrock, OpenAI-compatible). Speech-to-speech models are not supported, because "Flows changes nodes by rewriting the LLM's context and tools mid-session" and those APIs don't expose that. — [Pipecat Flows guide](https://docs.pipecat.ai/guides/features/pipecat-flows)

### Inferences
- Flows' per-node context rewriting is a deterministic "director" (a state machine), not an LLM director. An LLM planner could decide the transitions by calling the node functions.

### Gaps
- The context-strategy details (APPEND / RESET / RESET_WITH_SUMMARY), `role_messages` and `task_messages` were not on the fetched guide page. See the [flow configs docs](https://docs.pipecat.ai/pipecat/flows/flow-configs.md).
- I ran out of budget before verifying ParallelPipeline, the "sidekick" / LLM-as-judge / Smart Turn examples, and Gemini Live context-update support in Pipecat. No claims are made about them.

## Google Gemini Live API

### Takeaway
- **Gemini Developer API.** Context can be added mid-session with `send_client_content` and `turn_complete=False`, which appends turns without triggering a reply. `turn_complete=True` unconditionally interrupts generation.
- **Vertex AI only.** Mid-session system-instruction updates use a `system`-role content part with `turnComplete: false`. This is documented via Firebase AI Logic. Vertex AI is now branded "Agent Platform Gemini API" on some pages.

### Cited Findings
- **Appending context.** You can "use `send_client_content` mid-session to append structured text turns". `turn_complete=False` adds context without triggering a response, and "`turn_complete=true` unconditionally interrupts generation". — [Gemini Live API capabilities](https://aistudio.google.com/docs/live-api/capabilities) (redirected from ai.google.dev/gemini-api/docs/live-guide)
- **Seeding history.** `history_config.initial_history_in_client_content = true` seeds history before streaming starts, for the Gemini 3.x Live models listed. For long contexts the page recommends a single summary message. — [Gemini Live capabilities](https://aistudio.google.com/docs/live-api/capabilities)
- **Limits.** Audio-only sessions are limited to 15 min, and audio plus video sessions to 2 min, extendable through session management techniques. The context window is 128k tokens for native-audio models and 32k for others. — [Gemini Live capabilities](https://aistudio.google.com/docs/live-api/capabilities)
- **System-instruction updates (Vertex AI only).** Mid-session system-instruction updates are "only available when using the Vertex AI Gemini API". You send `system`-role content with `turnComplete: false`, and the update applies for the rest of the session. System instructions stay at the beginning of the context window. (search summary) — [Firebase AI Logic: Manage Live API sessions](https://firebase.google.com/docs/ai-logic/live-api/sessions?api=dev)

### Inferences
- **On the Gemini Developer API,** a director can inject context with `turn_complete=False`, but cannot replace the system instruction. On Vertex it can.

### Gaps
- Details of session resumption (handle lifetime) and context-window compression were not fetched.
- I found no Google example of a second model steering a Live session.

## Hume EVI

### Takeaway
EVI could forward a transcript plus text-encoded prosody/expression scores to a supplemental LLM or a custom language model (CLM). With a CLM, your server returns the exact text EVI speaks. However, current docs say Hume is sunsetting the EVI and TTS APIs, with access ending 13 Nov 2026, so treat EVI as unavailable as of this date.

### Cited Findings
- **Supplemental LLM flow.** EVI's prosody model extracts expression measures. The transcript plus the measures (converted to text) go to the supplemental LLM, and EVI voices the reply. (search summary) — [Hume EVI language model config](https://dev.hume.ai/docs/speech-to-speech-evi/configuration/language-model)
- **Custom language model.** EVI sends "textual conversation history and emotional context" to your server, which returns the text to speak. Prosody scores sit in each message's model fields. Scores are confidence values over emotion labels, not intensities. (search summary) — [Hume custom language model](https://dev.hume.ai/docs/speech-to-speech-evi/guides/custom-language-model); [EVI FAQ](https://dev.hume.ai/docs/speech-to-speech-evi/faq)
- **Sunsetting.** Hume is sunsetting the TTS and EVI APIs, with access ending November 13, 2026. (search summary; verify) — [Hume EVI docs](https://dev.hume.ai/docs/speech-to-speech-evi/overview)

### Gaps
- The sunset notice was seen only via a search summary. Confirm on Hume's site.

## Ultravox, Deepgram Voice Agent, ElevenLabs, Vapi, Retell

### Takeaway
- **Deepgram** has the cleanest explicit mid-call controls:
  - `UpdatePrompt` appends to the prompt.
  - `UpdateThink` swaps the whole think provider, model and prompt (Feb 2026).
  - `InjectAgentMessage` forces speech, with a `behavior`/`interrupt` field (Jul 2026).
- **Ultravox** supports deferred messages, which add context without triggering a reply.
- **ElevenLabs** steers through graph workflows (subagent nodes, update-state nodes).
- **Vapi and Retell** were not verified.

### Cited Findings
- **Deepgram `UpdatePrompt`** "will add to – not replace – the current prompt". (search summary) — [Deepgram Update Prompt](https://developers.deepgram.com/docs/voice-agent-update-prompt)
- **Deepgram `UpdateThink`** replaces the entire think provider config (model, prompt, endpoint, functions) and is acknowledged with `ThinkUpdated`. (search summary) — [Deepgram Update Think](https://developers.deepgram.com/docs/voice-agent-update-think); [changelog 2026-02-25](https://developers.deepgram.com/changelog/2026/2/25)
- **Deepgram `InjectAgentMessage`** makes the agent speak given text immediately. A `behavior` field controls how it interacts with an in-progress user or agent turn, and there is an `interrupt` mode. (search summary) — [Deepgram Inject Agent Message](https://developers.deepgram.com/docs/voice-agent-inject-agent-message); [changelog 2026-07-09](https://developers.deepgram.com/changelog/2026/7/9.md)
- **Deepgram think vs speak.** The Voice Agent separates "think" (LLM) and "speak" (TTS) providers. The current LLM list includes Deepgram-hosted and Bedrock models. (search summary) — [Deepgram voice agent LLM models](https://developers.deepgram.com/docs/voice-agent-llm-models); [API reference](https://developers.deepgram.com/reference/voice-agent/voice-agent)
- **Ultravox deferred messages** inject a message without the agent replying immediately. Updates can also come via `updateCallState` in client tool results, or the `X-Ultravox-Update-Call-State` header from server tools. (search summary) — [Ultravox: Guiding agents](https://docs.ultravox.ai/agents/guiding-agents); [Ultravox data messages](https://docs.ultravox.ai/apps/datamessages)
- **Ultravox message role conflict.** The LiveKit Ultravox plugin says it injects system messages as tags without triggering responses. Ultravox's docs describe deferred messages as user messages. — [LiveKit Ultravox plugin](https://docs.livekit.io/reference/python/livekit/plugins/ultravox/realtime/index.html) vs [Ultravox guiding agents](https://docs.ultravox.ai/agents/guiding-agents)
- **ElevenLabs Agents workflows.** Graph-based workflows are stored in `conversation_config.workflow`.
  - Subagent nodes modify agent behaviour (prompt, knowledge, tools) at specific points.
  - Update-state nodes assign dynamic variables.
  - Agent-transfer and end-call nodes are also available.
  - Python/JS workflow builders exist.
  - (search summary) [ElevenLabs agent workflows](https://elevenlabs.io/docs/eleven-agents/customization/agent-workflows); [Introducing Agent Workflows](https://elevenlabs.io/blog/introducing-agent-workflows)
- **Comparable injection APIs.** Telnyx has an Add Messages API that injects messages into an active conversation, and SignalWire's `ai_message` sends a system-role message to a running AI session. (search summary) — [Telnyx async tools](https://developers.telnyx.com/docs/inference/ai-assistants/async-tools); [SignalWire ai_message](https://signalwire.com/docs/server-sdks/reference/python/relay/call/ai-message)

### Inferences
- Deepgram's split maps cleanly onto director/talker: `UpdatePrompt` for steering deltas, `InjectAgentMessage` for forced lines, and `UpdateThink` for escalating to a stronger model.

### Gaps
- Vapi live call control (add-message, squads) could not be verified: the docs URL tried returned 404.
- Retell conversation flow was not researched.
- ElevenLabs contextual-update client events (sending context mid-conversation from the client SDK) were not verified.
