# Latency Engineering and Evaluation for Planner/Supervisor-in-the-Loop Voice Agents

Research date: 2026-12-02. Every number is given with its source and that source's date. Vendor figures are labelled as vendor claims.

## Q1. What are typical voice latency budgets, and how do they break down by stage in 2025–2026 stacks?

### Takeaway
People expect a reply in about 200–500 ms. Production cascaded stacks actually land around 0.9–1.4 s mouth-to-ear, and well-tuned co-located stacks reach about 500 ms. LLM time-to-first-token (TTFT) is the largest and most variable stage, so a blocking planner call has no room in the budget. A 1.5 s voice-to-voice ceiling, with attention on p95, is the common practitioner guidance.

### Cited Findings
- **Human turn gap.** Stivers et al. (PNAS 2009) studied 10 languages. All of them avoid overlapping speech and keep silence between turns short. Mean gaps vary within about 250 ms of the cross-language mean. — [PubMed](https://pubmed.ncbi.nlm.nih.gov/19553212/). Popular write-ups by the authors put the average gap at about 200 ms. — [Scientific American](https://www.scientificamerican.com/article/universal-social-rules-underlie-languages/). A review contrasts these ~200 ms gaps with roughly 600 ms language-production latency, which means humans plan their reply while still listening. — [PMC review](https://pmc.ncbi.nlm.nih.gov/articles/PMC4464110). Note: the 200 ms figure does not appear in the abstract of the original paper.
- **Pipecat/Daily primer.** Source: Kwindla Kramer, "Voice AI & Voice Agents: An Illustrated Primer", updated June 2026 (first written Feb 2025). — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/)
  - Typical human conversational response time is about 500 ms.
  - Its target is 1,500 ms voice-to-voice. Latency spikes and p95 creep above 1,500 ms are called critical risks.
  - Pipecat agents have reached about 500 ms voice-to-voice when all models are co-hosted in one GPU cluster.
  - Typical round-trip budget, totalling about **1,293 ms**:

    | Stage | ms |
    |---|---|
    | Mic input | 40 |
    | Opus encode | 21 |
    | Network | 10 |
    | Jitter buffer | 40 |
    | Transcription + endpointing | 300 |
    | LLM time-to-first-byte | 650 |
    | Sentence aggregation | 20 |
    | TTS time-to-first-byte | 120 |
    | Return path (encode, network, jitter, decode, speaker) | ~90 |

  - LLM TTFT of 600 ms or less is "fast enough for most voice AI use cases". For reasoning models, the first non-thinking token must arrive in under 700 ms.
  - The Smart Turn model makes its turn decision about 250 ms after the user pauses, using about 30 ms of model time.
  - Network round-trip time is about 140 ms from the UK to us-west-1, versus 15 ms or less to eu-west-2.
- **Twilio targets** (Nov 17 2025), given as target / upper limit — [Twilio](https://www.twilio.com/en-us/blog/developers/best-practices/guide-core-latency-ai-voice-agents):

  | Measure | Target (ms) | Upper limit (ms) |
  |---|---|---|
  | STT | 350 | 500 |
  | LLM TTFT | 375 | 750 |
  | TTS TTFB | 100 | 250 |
  | Mouth-to-ear turn gap | 1,115 | 1,400 |
  | Platform turn gap | 885 | 1,100 |

- **Measured production-style numbers** (Hugging Face latency playbook, 2026). Perceived latency is modelled as end-of-utterance delay + LLM TTFT + TTS TTFB. For simple turns (n=23), p50 was **1,392 ms** and p95 was **3,384 ms**. LLM TTFT was the largest variable, with the highest p95. — [HF blog](https://huggingface.co/blog/dvalle08/voice-agent-latency-playbook)
- **Other per-stage budget** (Hackernoon), totalling about 1 s — [Hackernoon](https://hackernoon.com/the-voice-agent-latency-playbook-stt-turn-detection-and-the-tradeoffs-nobody-talks-about):
  - end-of-turn detection: 200–400 ms
  - final transcript: 100–300 ms
  - LLM TTFT: 300–600 ms
- **Deepgram Flux end-of-turn detection.**
  - About 260 ms p50 at default settings (Deepgram docs). — [Deepgram Flux quickstart](https://developers.deepgram.com/docs/flux/quickstart)
  - Flux launch figures cited in search results put p90 at about 1 s and p95 at about 1.5 s. — [Deepgram blog](https://deepgram.com/blog/introducing-flux-conversational-speech-recognition). I did not verify these figures in full text.
- **Cartesia TTS time-to-first-audio.**

  | Model | Figure | Source | Kind |
  |---|---|---|---|
  | Sonic 3.5 Turbo | ~40 ms | [invideo](https://invideo.io/blog/cartesia-sonic-ai-voice/) | vendor claim |
  | Sonic 3 | ~190 ms median | Cartesia changelog, as reported by the same source | vendor |
  | Sonic 3 | 166 ms median, including network | Vapi benchmark, June 2026, per the same source | third party |
  | Sonic 3.5 | 75–90 ms over WebSocket | another 2026 comparison | third party |

  The sources disagree, so treat these as ranges, not exact figures.

### Inferences
- A practical budget for a cascaded stack in 2026 is roughly:
  - 250–350 ms for endpointing plus final transcript
  - 300–650 ms for talker LLM TTFT
  - 40–190 ms for TTS TTFB
  - 100–250 ms for transport and audio I/O
  - That totals about 0.8–1.4 s.
- A blocking planner call, typically one or more seconds for a capable or reasoning model, would roughly double the budget. This is the main argument for keeping the planner off the critical path.
- Watch p95, not just p50. The HF playbook's p95 is about 2.4× its p50.

### Gaps
- I did not verify OpenAI's, Cresta's or Sierra's own per-stage production budgets. The Sierra τ-Voice post reports no latency measurements.
- The AWS "800ms Rule" article surfaced, but its numbers were not retrievable.

## Q2. Which techniques keep a planner or supervisor off the critical path, and what do they cost and gain?

### Takeaway
Frameworks now support these patterns directly:
- **Async subagent or planner.** The fast talker always answers, and the slow model's output is injected on a later turn.
- **Blocking supervisor.** Used only for short, typed decisions.
- **Speculative or eager generation** on early end-of-turn signals, which saves about 100–200 ms for about 50–70% more LLM calls.
- **Fillers or watchdog phrases** to cover tool or supervisor calls.
- **Router or small-model classification** per turn.

### Cited Findings
- **LiveKit's two patterns** — [LiveKit docs](https://docs.livekit.io/agents/logic/patterns/subagent-delegation/):
  - **Subagent delegation** (non-blocking). The conversation continues while a slower reasoning model works in the background, and the result arrives in a later turn. This is the "one turn behind" pattern.
  - **Supervisor pattern** (blocking). The conversation waits for a typed result. LiveKit recommends it for data collection and verification.
  - How results are injected:
    - The tool calls `ctx.update()` so the primary agent acknowledges the request and keeps talking.
    - The return value is spoken once the agent is idle, wrapped in an `update_template`.
    - If newer messages arrive first, `reply_maybe_covered_template` can let the result go unspoken. Override it to force delivery.
  - The primary model responds in a few hundred milliseconds, while the reasoning model takes seconds. Several seconds of silence in voice "can seem like a dropped connection."
  - Filler speech is reliable on non-blocking tools. On blocking tools, a latency-optimised model may treat its own filler as a user turn.
  - Example pairing: `google/gemma-4-31b-it` as the talker and `google/gemini-3.1-pro` as the subagent.
- **OpenAI's chatSupervisor demo** (openai-realtime-agents) — [GitHub](https://github.com/openai/openai-realtime-agents):
  - A realtime model talks and handles simple turns. A text supervisor (example: `gpt-4.1`) handles harder reasoning and tool calls.
  - Before calling the supervisor, the chat agent says a short neutral filler such as "Let me check". The filler must not imply the outcome.
  - The README says realtime-mini plus gpt-4.1 should cost less than full 4o-realtime. For further savings it suggests gpt-4o-mini-realtime and/or gpt-4.1-mini.
  - A third-party walkthrough observed about 2 s between the end of the filler and the supervisor-backed reply. — [YourStory](https://yourstory.com/ai-story/openai-realtime-api-agents-demo-voice-ai)
- **Pipecat/Daily async inference** (June 2026) — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/):
  - Long tasks are started by a function call that immediately returns "started", so call/response pairs stay well-formed in context.
  - Results are inserted later via `queue_async_context_insertion()`, ideally after the current turn as a specially crafted user message.
  - "Parallel pipelines" fork frames so the same data can be processed twice, for example by the talker plus a guardrail or classifier.
  - A router LLM can classify conversation state and dispatch to smaller fine-tuned models.
  - Content guardrails are given as an example of async inference that does not block the loop.
  - Production agents increasingly run one conversation model that starts, stops and steers subagents.
  - Function calls add latency in four ways: a second inference pass, non-streamable request chunks, prompt overhead, and slow backends.
  - Mitigations: a pre-call spoken bridge ("Please wait while I look up…"), a watchdog timer that speaks only if the call overruns, and background music.
- **Speculative or eager end-of-turn**
  - Deepgram Flux `EagerEndOfTurn` — [Deepgram docs](https://developers.deepgram.com/docs/flux/voice-agent-eager-eot):
    - On the eager event, draft a reply, ideally with a smaller, faster model.
    - On `TurnResumed`, cancel the draft.
    - On `EndOfTurn`, deliver the draft. The transcript matches, so the cached draft can be reused.
    - Gain: about 100–200 ms end-to-end ("hundreds of ms" for slow LLMs). Cost: roughly **50–70% more LLM calls**.
  - Telnyx reports eager end-of-turn cuts perceived response time by about 150 ms on average. — [Telnyx release note](https://telnyx.com/release-notes/automatic-eager-end-of-turn-deepgram-flux)
  - LiveKit "preemptive generation":
    - It is triggered by the STT `PREFLIGHT_TRANSCRIPT` event and exposes a `preemptive_lead_time` metric. — [LiveKit community](https://community.livekit.io/t/livekit-preemptive-generation-not-triggering-with-current-stt-model-missing-preflight-transcript-events/1582)
    - It depends on the STT plugin. Speechmatics did not emit the event. — [GitHub issue #4317](https://github.com/livekit/agents/issues/4317)
    - One bug report describes two LLM requests per turn when context or tools change, doubling token use. — [GitHub issue #4219](https://github.com/livekit/agents/issues/4219)
    - A 2026 tutorial says it is on by default, with optional `preemptive_tts`, and warns that it doesn't always cut latency. — [FutureAGI](https://futureagi.com/blog/how-to-optimize-livekit-latency-2026/)
- **Research architectures**
  - LTS-VoiceAgent (Meituan, arXiv 2601.19952, Jan 26 2026) — [arXiv](https://arxiv.org/abs/2601.19952):
    - A background **Thinker** maintains state and refines context continuously. A foreground **Speaker** solves speculatively.
    - A Dynamic Semantic Trigger fires on meaningful speech prefixes rather than on every fragment.
    - It reports a better accuracy, latency and efficiency trade-off than serial cascades on VERA, Spoken-MQA, BigBenchAudio and a new Pause-and-Repair benchmark. I did not extract the exact numbers.
  - AsyncVoice Agent (arXiv 2510.16156, ASRU 2025 demo) decouples a streaming LLM reasoning backend from the voice frontend so narration and inference run in parallel. — [arXiv](https://arxiv.org/abs/2510.16156v1)
  - arXiv 2605.13360 surveys separate thinker and talker threads (Yakushev et al., 2025) and proposes asynchronous I/O for agents. — [arXiv](https://arxiv.org/html/2605.13360v1)

### Inferences
- For an onboarding interviewer, the pattern that fits best is a planner one turn behind. Each turn:
  - The talker answers immediately from the current plan state: acknowledge, then ask the next queued question.
  - The planner runs async on the finalised transcript and updates the topic queue, coverage and next-question guidance for the following turn.
  - Insert the planner output as context or system state, not as a spoken reply. This avoids the `reply_maybe_covered` problem.
- Use a blocking supervisor only for short, structured decisions, such as "is topic X sufficiently covered? yes/no". Even then, put a spoken bridge in front of it.
- Speculative drafting on eager end-of-turn mainly helps the talker. Running the planner speculatively too would multiply the 50–70% call overhead, so it is probably not worth it.

### Gaps
- I found no published A/B numbers comparing a planner one turn behind with a blocking planner on conversational quality.
- I did not verify prompt-prefix-caching TTFT savings for voice specifically.
- I found no Sierra or Cresta engineering posts with planner-specific latency numbers.

## Q3. How do teams evaluate multi-model voice agents, including conversational quality, rule-following and the planner separately from the talker?

### Takeaway
Standard practice combines several layers:
1. Turn-level unit tests in text, with assertions on messages and tool calls plus LLM-judged intent.
2. Multi-turn simulated-user runs, mostly in text, with audio reserved for turn-taking issues.
3. LLM-as-judge rubrics, validated against human labels.
4. Deterministic end-state checks where possible (as in τ-Voice).

The judge and the simulator are both error sources and need calibrating. Vendor judges agreed with humans only 63–87% of the time in one independent study.

### Cited Findings
- **Pipecat/Daily guidance** (June 2026) — [voiceaiandvoiceagents.com](https://voiceaiandvoiceagents.com/):
  - Evals are probabilistic, so run many trials.
  - Simulated users are essential for branching multi-turn input.
  - Use LLM-as-judge to check responses are "within expected parameters".
  - Start with a spreadsheet of test cases.
  - Re-run the evals when changing models.
  - Measure voice-to-voice latency from recordings, with simulated packet loss and jitter. Server-side time-to-first-audio misses endpointing and network time.
  - Named platforms: Cekura, Coval, Bluejay. Pipecat ships core eval functionality aimed at coding agents.
- **LiveKit testing** — [LiveKit testing docs](https://docs.livekit.io/agents/build/testing/):
  - Unit tests (pytest or Vitest) assert turn by turn on messages, tool calls and handoffs.
  - "Agent Simulations" cover multi-turn flow, memory and misuse.
  - Both are text-first. Audio simulations are recommended only for turn-taking and speech-specific issues.
- **τ-Voice** (Sierra; arXiv 2603.13686, March 2026; ICML 2026) — [arXiv](https://arxiv.org/abs/2603.13686); [Sierra blog, May 1 2026](https://sierra.ai/blog/tau-voice-benchmarking-real-time-voice-agents-on-real-world-tasks):
  - Setup:
    - 278 tasks, scored deterministically on final database state.
    - The simulated user's text comes from GPT-4.1. Speech comes from ElevenLabs personas with noise, 8 kHz G.711 µ-law audio and Gilbert–Elliott frame drops.
    - The simulated user can interrupt, yield or backchannel; that turn-taking policy is evaluated every 2 s, with 200 ms audio chunks.
  - Results:
    - Text reasoning ceiling: about 85%.
    - Voice agents in the paper: 31–51% clean, 26–38% realistic.
    - Voice frontier on the blog: 30% (gpt-realtime-1.0, Aug 2025) to 67% (grok-voice-think-fast-1.0, Apr 2026).
    - Voice keeps about 79% of text capability per the blog, versus 30–45% in the paper. The two sources differ because they are from different times.
  - Failed runs were labelled by two humans for the source of the first critical error (agent vs simulator). This is a template for separating simulator error from agent error.
  - No cascaded-vs-native comparison has been published yet.
- **"Testing the Testers"** (Andrés et al., arXiv 2511.04133, Nov 2025) — [arXiv](https://arxiv.org/html/2511.04133v1):
  - The first independent, human-benchmarked comparison of testing platforms.
  - Simulation: 45 scenario-persona pairs, 21,600 human judgments.
  - Judging: 60 conversations with human ground truth.

  | Metric | Evalion | Coval | Cekura |
  |---|---|---|---|
  | Simulation quality (0–100) | 61.0 | 48.9 | 43.0 |
  | Scenario adherence | 63.7 | 49.1 | 37.2 |
  | Judge accuracy | 86.7% | 62.7% | 75.7% |
  | Judge F1 | 0.919 | 0.728 | 0.842 |
  | CSAT correlation with humans | 0.755 | 0.697 | — |

  - Lessons:
    - Labels were imbalanced (76.7–95% positive), so report F1, not just accuracy.
    - Human agreement on some items was below 80%.
    - Known LLM-judge biases include position bias (up to 75% first-position preference). Position swapping raised GPT-4 consistency from 65% to 77.5% (literature cited by the paper).
  - Caveat: Evalion-affiliated authorship is possible. I did not verify affiliations.
- **Vendors**
  - Cekura calls the agent as a scripted simulated caller and scores it on user-defined metrics. — [AssemblyAI docs](https://www.assemblyai.com/docs/voice-agents/voice-agent-api/test-with-cekura.md)
  - Hamming auto-generates scenarios and runs thousands of test calls with "hundreds of characters" (marketing). — [YC launch](https://www.ycombinator.com/launches/LW9-hamming-automated-ai-voice-agent-testing)
  - A separate paper warns that simulator drift, unrealistic behaviour or run-to-run variance undermines downstream evals. — [arXiv 2605.13841](https://arxiv.org/html/2605.13841)
- **Research on evaluating interviewers and follow-up questions**
  - FQ-Eval (EMNLP 2025 Industry) is a user-centred dataset and criteria for follow-up question quality. It states there is no standard framework yet. — [ACL Anthology](https://aclanthology.org/2025.emnlp-industry.188.pdf). I could not extract its criteria because the PDF did not parse.
  - Requirements-elicitation follow-ups (arXiv 2507.02858) use a taxonomy of common interviewer mistakes to guide GPT-4o. The LLM questions were judged no worse than human-written ones. — [arXiv](https://arxiv.org/abs/2507.02858)
  - A rubric-based LLM interviewer (arXiv 2603.01775) frames question quality as how much of a target rubric the interview fills, which is effectively a coverage metric. — [arXiv](https://arxiv.org/pdf/2603.01775v1)
  - AI conversational interviewing for surveys (arXiv 2410.01824) uses LLMs as adaptive interviewers. — [arXiv](https://arxiv.org/pdf/2410.01824)
  - RoleFUZZER (arXiv 2610.38438) fuzzes user behaviour to test adherence to role specifications, which is relevant to rule-following checks. — [arXiv](https://arxiv.org/pdf/2610.38438). Only the title and abstract-level description were seen.

### Inferences
Suggested eval stack for a planner-plus-talker onboarding agent:
- **Turn-level rule checks on the talker.**
  - Use deterministic checks where possible: count `?` per turn for "one question per turn", and flag a forbidden question-first opening.
  - Use an LLM judge with a narrow binary intent where needed, such as "acknowledges the user's previous answer before asking".
- **Planner component evals.**
  - Freeze transcripts, run the planner alone, and score its outputs against labelled expected plans: next-topic choice, coverage state and stop decisions.
  - This separates planner errors from talker execution errors, mirroring τ-Voice's "source of first critical error" labelling.
- **End-to-end simulated users.**
  - Persona-driven, mostly in text, with a smaller audio set for latency and turn-taking.
  - Metrics: topic coverage (rubric slots filled, as in 2603.01775), turns-to-coverage, rule-violation rate per turn, judge-rated empathy and follow-up quality, and p50/p95 voice-to-voice latency.
- **Calibrate judges** against about 50–100 human-labelled conversations. Report F1 and use position swapping, following "Testing the Testers".
- **A/B on real users** should be the final arbiter of conversational quality, but I found no published voice-agent A/B methodology (see Gaps).

### Gaps
- I could not extract FQ-Eval's specific criteria or its judge agreement numbers (PDF parse failure).
- I could not confirm LiveKit's exact judge API (for example `.judge(llm, intent=...)`); the unit-tests docs page returned 404.
- I did not check Coval's, Hamming's, Bluejay's or Vapi's own docs for turn-level judge specifics or coverage metrics.
- I found no public A/B methodology or results for real-user voice agents, nor published empathy or interview-quality rubrics specific to voice.
- I did not find VoiceBench or full-duplex benchmarks (Full-Duplex-Bench and others) beyond τ-Voice.
