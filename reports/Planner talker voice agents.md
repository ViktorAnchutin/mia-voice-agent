# Keep the planner off the critical path

The industry has settled on one rule for splitting a real-time voice agent into a slow "director" and a fast "talker": **the talker never waits for the planner on an ordinary turn.** The planner writes state that the talker reads the next time it speaks. It blocks only for rare, high-stakes decisions, and a spoken bridge covers the wait. DeepMind's Talker-Reasoner, LiveKit's subagent-delegation pattern, Decagon Voice 3, Sierra's parallel supervisors and ElevenLabs' out-of-prompt transition evaluator all follow this rule. Parloa goes further and removes the routing LLM entirely because it costs "hundreds of milliseconds per handoff." For a Kvale-style interviewer this creates a problem the literature has not solved. The most valuable part of the move, the **anchor** (the user's own phrase to probe), comes from the utterance the user has just finished, so a planner running one turn behind will anchor on stale words. The recommended design therefore splits the move into two parts. The **strategy** (phase, theme, goal, question type, depth, permission, transition) can lag a turn. The **realization** (which phrase to anchor on, what to acknowledge) stays with the talker or is refreshed speculatively from interim transcripts. Each of the three pipelines exposes a different injection channel, so the same planner gets wired in three ways:

- **Cascade:** full prompt control through `llm_node`.
- **Gemini Live on the Gemini API:** only additive context, sent as a `role="model"` turn.
- **GPT-Live:** immutable instructions plus 500-token append channels. Its 16k-token startup prompt is large enough to preload every phase and question-type snippet.

The expected added latency on the critical path is about 0 ms in all three, with roughly +0.5–1.5 s (estimated, not measured) on a handful of turns per session if phase transitions are allowed to block. There are two important caveats. No published study compares a lagged planner with a synchronous one on conversational quality. Most of the latency figures below are vendor or practitioner claims.

## Three industry patterns, one shared rule: the talker speaks from current state

Production systems separate "deciding what to do next" from "saying it" in three recognisable ways.

The first is a **graph of scoped subagents with an external transition evaluator**. This is used by ElevenLabs Workflows, Parloa Subtask Agents, Retell conversation flows, Bland Pathways and Vapi Squads. In ElevenLabs' version, LLM transition conditions such as "has the user provided X" **run outside the active agent's prompt, in parallel against conversation state**. The company reports orchestrator overhead **under 100 ms** and fires several speculative generations per turn ([ElevenLabs](https://elevenlabs.io/blog/unpacking-elevenagents-orchestration-engine)). Parloa rejects a supervisor-LLM router outright. It gates eligibility in deterministic code at sub-millisecond cost and merges agent selection into the next agent's normal turn ([Parloa Labs](https://www.parloa.com/labs/insights/multi-agent-architecture-for-voice/)).

The second is a **constellation with parallel supervisors**. Sierra reportedly orchestrates **10–15 models per turn**, about a third of them speculative execution "especially for voice." Its supervisors "run in parallel, reviewing each response as it's generated," and switch from observing to intercepting only for high-risk topics ([ZenML talk summary](https://www.zenml.io/llmops-database/building-production-grade-customer-experience-agents-at-enterprise-scale); [Sierra](https://sierra.ai/blog/confidence-in-every-conversation)). Neither the model count nor the interception mechanics come from a primary Sierra engineering source.

The third is a **dual-model duplex**. Decagon Voice 3 (Oct 2026) pairs "a low-latency conversational model" with "a more powerful model" for reasoning and guardrails, and the two run in parallel. Decagon publishes neither the state-sharing mechanism nor any latency number ([Decagon](https://decagon.ai/blog/voice-3)).

The research lineage is the same shape. In DeepMind's Talker-Reasoner, the Talker (Gemini 1.5 Flash) always answers from the **latest belief in shared memory, even if stale**, and the Reasoner writes structured JSON beliefs asynchronously. The Talker waits only when a "snap judgement" would be unreliable, which in the sleep coach meant the planning phase ([arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)). The paper's evaluation is purely qualitative, and it names the "snap judgement Talker" (acting before the phase is updated) as its main failure mode. Dialogue-policy work formalises the "move" idea. PPDPP plugs a small tuned policy planner into a frozen LLM, and DPDP switches between a fast policy and slow MCTS according to uncertainty. Both were tested on emotional-support dialogue, which is the closest benchmark to empathetic interviewing ([arXiv 2311.00262](https://arxiv.org/pdf/2311.00262); [arXiv 2406.05374](https://arxiv.org/html/2406.05374v1)).

The closest published analogue to the user's design is **LadderTeam** (Aug 2026). An Interviewer LLM is paired with a background Judge that scores each probe–response pair and picks the next tactic before question generation. A Drift Guard re-anchors the conversation, and an escalation flag fires after three identical tactics in a row. Across 216 scripted interviews it reached 99.1% chain convergence and 81% ground-truth match. Its main failure was **premature acceptance**, and GPT-5.5 hit a perfect match only through "aggressive, repetitive questioning" ([arXiv 2608.17029](https://arxiv.org/html/2608.17029v1)). Its Judge rubrics were not human-validated and it used only two personas. No reviewed paper or product operationalises Kvale's typology directly.

Builder advice cuts the other way. Retell tells teams to **start with a single prompt** and move to a flow only when instruction-following breaks, warning that a flow "is not automatically more reliable" ([Retell](https://docs.retellai.com/build/choose-agent-type)). The current single-prompt agent is therefore a legitimate baseline the split has to beat, not a straw man.

Interviewing products suggest where the planner earns its keep. Listen Labs and similar tools expose a fixed guide with **per-question probe budgets of 0–3** and let the model decide when to probe within them ([Contrary Research](https://research.contrary.com/company/listen-labs)). The Verasight RCT on Outset (n=3,160) found AI interviews produced **4.8× the words** of written open-ends, with follow-up probes accounting for **about 80% of that gap**. Completion fell to **40.5%** against 99.4%, mostly at the hand-off into the voice platform ([Verasight](https://www.verasight.io/reports/ai-moderated-interviews-vs-survey-open-ends)). The probe/stay/move-on decision is the value driver, and that decision is exactly what the planner owns.

## A 1.0–1.4 s budget leaves no room for a blocking planner

People leave gaps of about 200 ms between turns, while language production takes about 600 ms. Humans therefore plan their reply while still listening ([PubMed](https://pubmed.ncbi.nlm.nih.gov/19553212/); [PMC review](https://pmc.ncbi.nlm.nih.gov/articles/PMC4464110)). Machine stacks are slower. Pipecat's primer budgets about **1,293 ms** voice-to-voice, of which 650 ms is LLM time-to-first-byte and 300 ms is transcription plus endpointing. It treats **p95 above 1,500 ms** as a critical risk ([voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)). Twilio targets a 1,115 ms mouth-to-ear gap with a 1,400 ms ceiling and a 375 ms LLM TTFT target ([Twilio](https://www.twilio.com/en-us/blog/developers/best-practices/guide-core-latency-ai-voice-agents)). A measured playbook found **p50 1,392 ms but p95 3,384 ms** on simple turns, and LLM TTFT was the most variable stage ([Hugging Face](https://huggingface.co/blog/dvalle08/voice-agent-latency-playbook)).

For the components in this stack:

| Component | Figure | Basis |
|---|---|---|
| Deepgram Flux end-of-turn | ~260 ms p50 | Deepgram docs ([Flux quickstart](https://developers.deepgram.com/docs/flux/quickstart)) |
| Flux eager EOT | saves ~100–200 ms; costs **50–70% more LLM calls** | Vendor guidance ([Deepgram](https://developers.deepgram.com/docs/flux/voice-agent-eager-eot)) |
| Cartesia Sonic 3.x TTFA | 40–190 ms | Sources conflict, so treat as a range ([invideo](https://invideo.io/blog/cartesia-sonic-ai-voice/)) |

A capable planner call taking a second or more would therefore nearly double the turn gap. That is the quantitative case for keeping it asynchronous.

Measurements of the decoupling trade-off are scarce. AsyncVoice cut time-to-first-audio from **9.5–27 s to about 15 ms** by separating the reasoning backend from a narrating front end, and lost a few points of task score (for example, Math 96.4 → 92.2) ([arXiv 2510.16156](https://arxiv.org/html/2510.16156v1)). Chronological Thinking reasons during the user's speech. It gained +8.75% on SpokenWOZ but raised turn-taking latency from **0.45 s to 0.68 s**, which contradicts its own "no added latency" framing ([arXiv 2510.05150](https://arxiv.org/html/2510.05150)). LiveKit's docs make the two options explicit. In **subagent delegation**, the conversation continues and the result lands in a later turn. In the **supervisor pattern**, the conversation waits for a typed result, and LiveKit recommends it only for data collection and verification. Its warning is blunt: "several seconds of silence" in voice "can seem like a dropped connection" ([LiveKit](https://docs.livekit.io/agents/logic/patterns/subagent-delegation/)). OpenAI's chat-supervisor demo shows what blocking costs in practice: about **2 s** between a neutral filler ("Let me check") and the supervisor-backed answer ([openai-realtime-agents](https://github.com/openai/openai-realtime-agents)).

**The interview-specific twist is staleness, not accuracy.** A lagged planner in a customer-service agent risks a slightly worse answer. A lagged planner in an empathetic interview risks pushing the next scripted theme straight after the user has disclosed something painful. This is the interview form of Talker-Reasoner's "snap judgement" failure. Three mitigations follow from the evidence.

- **Let the talker own reaction to the latest utterance.** Acknowledgement and anchor selection need no plan.
- **Make the one allowed override ("gentler") the safety valve for a stale move.** If the move says "probe theme D" and the user just became upset, the talker downgrades to "stay" or "silence".
- **Exploit long interview turns.** The planner can run on interim transcripts while the user is still talking, so "one turn behind" shrinks to "a few seconds behind". This is the cascade analogue of the think-while-listening work in SHANKS and LTS-VoiceAgent ([arXiv 2510.06917](https://arxiv.org/html/2510.06917); [arXiv 2601.19952](https://arxiv.org/abs/2601.19952)).

## Split the move into strategy that can lag and realization that cannot

The user's move schema contains two kinds of field.

| Field type | Fields | Depends on | Can lag a turn? |
|---|---|---|---|
| Strategy | `mode`, `phase`, `theme`/`stay`, `goal`, `question_type`, `depth`, `ask_permission`, `transition` | Accumulated state: coverage, rapport, tensions, declined themes, the last 3–5 moves | Yes, with low risk |
| Realization | `anchor`, `acknowledge.focus`, `acknowledge.simple/complex` | Mostly the turn the user just finished | No |

The design should make that dependence explicit. The planner emits the strategy plus **candidate anchors** drawn from the most recent transcript it saw. The talker prompt says: "acknowledge and anchor on the user's latest words. Use the planner's anchor only if it still fits." The talker's anchor is then checked deterministically against the user transcript (see evals).

This also defines when blocking is justified. Talker-Reasoner waits only in its planning phase. The interview analogue is a **phase transition**: briefing→warmup, warmup→themes, themes→debrief. Asking permission before a sensitive theme also qualifies. These happen perhaps four to eight times per session, carry the biggest cost if wrong, and are exactly the moments where a short bridge ("Thanks for sharing all that — give me a second to think about where we go next") sounds natural rather than robotic.

The prompt assembly should respect caching. OpenAI's GPT-Live guidance says to keep reusable input stable for caching ([OpenAI live delegation](https://developers.openai.com/api/docs/guides/live-delegation)). The same principle argues for ordering the cascade talker prompt as: stable base, then phase snippet, then question-type snippet, then the per-turn move block last. Separately, the planner's **output must be compact**. GPT-Live caps each append at 500 tokens, and on Gemini every injected move stays in context for the rest of the session.

## Each pipeline gets a different injection channel

### Cascade (Flux → Gemini 3.5 Flash-Lite → Sonic 3.6 on LiveKit 1.9): full control, one timing trap

LiveKit gives the richest hooks:

- `on_user_turn_completed` injects per-turn context into `turn_ctx`, which is ephemeral unless persisted with `update_chat_ctx`.
- `llm_node` overrides can rewrite the context at inference time.
- `update_instructions` changes the persistent prompt ([LiveKit nodes](https://docs.livekit.io/agents/build/nodes/)).

The trap is preemptive generation. Per the project's installed LiveKit 1.9 code (verified by the coordinator), the reply starts on Flux's **eager end-of-turn, about 0.5 s before the final EOT**. Any move not ready by then is ignored, and the preemptive reply uses the previous move. A known LiveKit bug report describes **two LLM requests per turn when context or tools change**, which doubles token use ([GitHub #4219](https://github.com/livekit/agents/issues/4219)). Swapping the move between eager EOT and final EOT therefore risks discarding the preemptive draft and losing its ~100–200 ms gain. This is inferred from that issue, not separately measured.

The recommended wiring has four parts.

1. **Assemble the prompt in `llm_node`.** Override it to compose base, phase snippet, question-type snippet and the latest move from a shared in-process store whenever inference starts. Snapshot the move at that moment and never swap it mid-turn.
2. **Run the planner asynchronously after each committed exchange.** It starts when the agent's reply is committed. It sees the full transcript and its own previous state, and it has the whole of the user's next answer to finish.
3. **Add a speculative refresh on interim transcripts.** When Flux reports a pause, or after roughly 40 new words, rerun the planner with the partial answer. The last move that completes before eager EOT wins.
4. **Block only on predicted transitions.** When the previous planner state flags `transition` or `ask_permission`, `on_user_turn_completed` waits for the fresh planner result. A pre-generated bridge line plays with `say(..., add_to_chat_ctx=False)` meanwhile, which is LiveKit's documented filler pattern ([LiveKit nodes](https://docs.livekit.io/agents/build/nodes/)).

Phase-level changes can additionally go through `update_instructions`, so the persistent prompt matches the phase.

Expected cost:

- **About 0 ms** on ordinary turns.
- About **+0.5–1.5 s** on blocking turns. This is an estimate: it assumes a fast-model TTFT near Twilio's 375–750 ms band plus a short JSON output, and no Gemini Flash-Lite planner latency was measured.
- One to three extra planner calls per turn, on top of Flux's 50–70% preemptive overhead.

The planner can use a stronger model than Flash-Lite on the asynchronous path. The speculative path needs a fast one.

### Gemini 3.8 Live on the Gemini API: additive context only, and it arrives as the model's voice

On the Gemini Developer API, the only mid-session channel is `send_client_content` with `turn_complete=False`, which appends turns without triggering a reply. `turn_complete=True` "unconditionally interrupts generation" ([Gemini Live capabilities](https://aistudio.google.com/docs/live-api/capabilities)). True system-instruction updates (`system`-role content) are **Vertex-only** ([Firebase AI Logic](https://firebase.google.com/docs/ai-logic/live-api/sessions?api=dev)). In the installed LiveKit code, `update_instructions` on the Gemini API sends the text as a **`role="model"` client-content turn** with `turn_complete=false`. The `system`/context-update replacement applies only on Vertex with 3.8. `generate_reply(instructions=...)` is supported because `mutable_chat_context=True`. Both points were verified by the coordinator.

That has three consequences.

- **Leakage risk.** The move sits in context as something the model itself "said". The model may echo it, refer to it, or treat its contents as already spoken. No documentation characterises this, so leakage has to be measured.
- **Accumulation.** Every move stays in context. Over a long interview, dozens of stale moves pile up. Each block should carry a turn number and the line "supersedes all earlier planner notes".
- **Timing.** Gemini's server-side turn detection starts replies on its own. Per-turn blocking requires moving turn detection into the agent and driving replies with `generate_reply(instructions=move)`, as `on_user_turn_completed` also requires for realtime models ([LiveKit nodes](https://docs.livekit.io/agents/build/nodes/)). That puts an STT/turn-detector stage back into a speech-to-speech loop and erodes the reason for choosing it.

The recommended design has four parts.

- **Run the planner one turn behind** on Gemini's input and output transcriptions.
- **Inject the strategy via `update_instructions`,** formatted as a bracketed internal note: "[planner note, turn 14 — not to be spoken: …]". Keep it under about 150 tokens.
- **Preload stable content.** Put the base prompt plus all phase and question-type snippets in the session's initial system instruction, so moves can refer to them by name.
- **Handle transitions with a short `generate_reply(instructions=...)`.** Issue it immediately after the user's turn on predicted transitions, accepting the added latency there only.

One more lever exists and is unverified. Gemini API audio sessions are capped at **15 minutes**, and native-audio context at 128k tokens ([Gemini Live capabilities](https://aistudio.google.com/docs/live-api/capabilities)). A 26-minute interview, which is Known's reported average onboarding ([TechCrunch](https://techcrunch.com/2025/12/19/known-uses-voice-ai-to-help-you-go-on-more-in-person-dates)), therefore needs session renewal anyway. A planned reconnect at a phase boundary, seeded through `initial_history_in_client_content` with a summary, would be a legitimate moment to rewrite the system instruction for the new phase. Whether LiveKit's resumption logic allows this cleanly was not checked.

Added latency is about 0 ms on ordinary turns. Transitions add one turn-detector stage plus `generate_reply` overhead, which is unmeasured. If leakage tests fail, the cheapest fix is switching that mode to Vertex to get real system-role updates.

### GPT-Live via LiveKit: preload everything, steer with thinking, commit phases sparingly

GPT-Live is the most constrained of the three. Instructions are immutable after startup (`immutable_field_update`). In LiveKit, both `mutable_instructions` and `mutable_chat_context` are False. Setting instructions mid-session raises `RealtimeError`, and a handoff that changes instructions starts a **new GPT-Live session** ([LiveKit GPT-Live plugin](https://docs.livekit.io/agents/models/realtime/plugins/gpt-live/); [OpenAI sessions guide](https://developers.openai.com/api/docs/guides/live-conversations)).

The steering surface consists of three append channels, each capped at **500 tokens** ([OpenAI live delegation](https://developers.openai.com/api/docs/guides/live-delegation)):

| Channel | Behaviour |
|---|---|
| `append_instructions` | A standing rule. It accumulates, cannot be removed, and "can interrupt the model's current speech" |
| `append_thinking` | Silent context for later replies |
| `append_commentary` | Content the model paraphrases aloud once |

Appended content does not appear in `session.history`, so the planner must keep its own transcript and move log. GPT-Live also controls turn-taking itself, so there is no reliable hook to make the talker wait.

The design maps cleanly onto these constraints.

- **Preload the whole snippet library at startup.** The 16,384-token startup budget is large enough for the base prompt, all four phase snippets, all nine question-type snippets and the acknowledgement rules.
- **Send each move as a compact `append_thinking`** that names snippets rather than restating them, for example: "Move 14: phase=themes, theme=C, goal=…, type=specifying, depth=2, ack=complex on 'felt invisible', supersedes move 13". This is well under 500 tokens, silent, and non-interrupting.
- **Use `append_instructions` only at phase transitions** (three or four per session), worded so the latest one supersedes the rest ("From now on you are in the debrief phase…"). Send it while the user is speaking, not while the model is.
- **Use `append_commentary` for must-say moments.** Examples are the consent and permission ask before a sensitive theme and the debrief framing, which the model will paraphrase.

The installed LiveKit 1.9 code also has a **decisions** delegation mode with optional triggers on transcript events (coordinator-verified). It is a natural hook for firing the planner on each completed user transcript. However, LiveKit's public docs page says the plugin does not expose it, and OpenAI's fetched guides list only `client` and `responses`. Treat it as experimental and undocumented. The delegation mode is fixed at session creation.

Added latency is 0 ms by construction. The real cost is staleness. A full-duplex model can begin replying before the transcript is final, so moves are always at least one turn behind. That makes the gentler-override rule and the talker-owned anchor even more important here than in the cascade.

## Recommended architecture, rollout and evals

| | Cascade | Gemini 3.8 Live (Gemini API) | GPT-Live (LiveKit) |
|---|---|---|---|
| Planner runs | In-process async task. Stronger model on the async path, fast model on the speculative path | Same, fed by Gemini input/output transcriptions | Same, fed by LiveKit transcript events (optionally decisions triggers) |
| When the move applies | Async one turn behind, plus speculative refresh on interim transcripts. Snapshot at eager EOT. Block only on predicted transitions or permission asks | Async one turn behind. Transitions use agent-side turn detection plus `generate_reply` | Always async, at least one turn behind. No blocking |
| How it is injected | `llm_node` composes base + phase + question-type + move. `update_instructions` on phase change | Base and snippets in the initial system instruction. Per-turn `update_instructions` (model-role note, tagged and superseding). `generate_reply(instructions)` at transitions | Snippet library in startup instructions. `append_thinking` per move. `append_instructions` per phase. `append_commentary` for permission and debrief scripts |
| Added critical-path latency | ~0 ms. Est. +0.5–1.5 s on ~4–8 turns, covered by a bridge | ~0 ms. Transitions unmeasured | ~0 ms |
| Main risk | Move swap invalidating the preemptive draft | Leakage and accumulation of model-role notes | Irreversible standing rules; staleness |

The rollout should go in six phases.

1. **Phase 0: baseline.** Instrument all three modes with the current single prompt. Log transcripts, per-turn voice-to-voice latency from recordings (server-side TTFA misses endpointing and network, per [Pipecat](https://voiceaiandvoiceagents.com/)) and the extracted profile.
2. **Phase 1: shadow planner.** Run the planner on all three modes without injecting anything, as in LadderTeam's "shadow" mode. Label its moves against what the single-prompt agent actually did, and freeze those transcripts as the planner test set.
3. **Phase 2: cascade active.** Decompose the talker prompt and inject through `llm_node`, starting with strict one-turn-behind. Add the interim-transcript refresh and transition blocking only once the evals show staleness hurts.
4. **Phase 3: GPT-Live.** Use the preloaded library, `append_thinking` and phase appends. This mode comes before Gemini because its channels are explicitly designed for this.
5. **Phase 4: Gemini Live.** Gate it on a leakage test of model-role notes. If it fails, fall back to Vertex.
6. **Phase 5: tune and compare.** Tune blocking thresholds and run a human-rated comparison of split against single-prompt per mode.

The eval plan should mirror the field's layered practice: text-first unit and simulation tests, audio only for turn-taking, and judges calibrated against humans ([LiveKit testing](https://docs.livekit.io/agents/build/testing/)). It has four layers.

**Planner-only on frozen transcripts.** Score against human-labelled expected moves:

- question-type agreement (Cohen's kappa)
- phase-transition timing error in turns
- coverage-state accuracy against the post-session extraction
- a declined-theme re-ask rate that should be zero
- a premature move-on rate, LadderTeam's main failure
- a repetition rate that flags three identical question types in a row

**Talker rule checks**, deterministic where possible:

- one question per turn (count `?`)
- acknowledgement before the question
- the anchor is a fuzzy substring of the user's last turn
- an override is never harsher than the move, compared on an ordinal ranking of depth and question type
- zero leakage of planner vocabulary ("phase", "theme C", "Kvale", "move"), which is critical for Gemini's model-role notes

An LLM judge with narrow binary intents should handle move adherence.

**Simulated users.** Use personas beyond LadderTeam's two: reluctant, terse, over-sharer, tangential, distressed mid-session, and declines a theme. Run them mostly in text, plus an audio subset per pipeline. Measure:

- turns-to-coverage and depth reached per theme
- judge-rated empathy
- **move staleness rate** (moves invalidated by the latest utterance) and gentler-override rate
- p50/p95 voice-to-voice latency

Simulator error should be separated from agent error with τ-Voice-style "source of first critical error" labelling ([arXiv 2603.13686](https://arxiv.org/abs/2603.13686)).

**Human calibration.** Have humans label 50–100 conversations. Report judge **F1, not accuracy**, because labels are imbalanced, and swap positions to counter judge bias. Independent testing found commercial judges agreed with humans only **62.7–86.7%** of the time ([arXiv 2511.04133](https://arxiv.org/html/2511.04133v1)).

Several gaps remain. There are no published A/B results comparing a lagged planner with a synchronous one, no voice-specific empathy rubric, and no vendor data on how interviewers track out-of-order coverage. The FQ-Eval follow-up-quality criteria could not be extracted. These evals are therefore the evidence base, not a formality.

## Conclusion

The split's main benefit for this agent is not latency, since the single prompt already runs fast. It is **controllability**. Moving the probe/stay/move-on decision, which carries most of the measured depth gain, into an inspectable, testable JSON move lets each step be evaluated, replayed on frozen transcripts and tuned without touching the voice. The catch, specific to empathetic interviewing, is that the most human part of the move (anchoring on the words just spoken) is exactly the part a background planner cannot see in time. That decides the architecture: the planner owns strategy, the talker owns the moment, and the gentler-override rule is the formal contract between them.

Across the three pipelines, steerability runs in the opposite order to naturalness. The cascade is fully steerable. GPT-Live is steerable only through additive, irreversible nudges. Gemini on the Gemini API is steerable only by putting words in the model's own mouth. Planner quality should be proven on the cascade first, and the same planner outputs carried into the speech-to-speech modes. If GPT-Live's startup prompt is not filled with the whole snippet library, its 500-token appends cannot carry a full move.
