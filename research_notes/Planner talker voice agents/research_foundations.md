# Research foundations: slow planner/reasoner + fast talker for real-time voice agents (2023–2026)

Notes compiled 2026-12-02. All arXiv dates are from the IDs or abstract pages. Some summaries of speech models (Moshi, SyncLLM, Sesame) come from search-result extracts of the primary pages, not full-text reads; they are marked "(abstract/snippet-level)".

## 1. DeepMind Talker-Reasoner (Christakopoulou et al., Oct 2024)

### Takeaway
The Talker (System 1) always answers immediately, using whatever belief state is currently in shared memory, even if it is stale. The Reasoner (System 2) updates that belief asynchronously. The Talker waits only when a snap answer would be unreliable, which in the sleep coach means the planning phase. Evaluation is qualitative only, with no latency or quality metrics.

### Cited Findings
- arXiv 2410.08328 (v1, Oct 2024). The Talker and Reasoner communicate mainly through shared memory, not direct calls. — [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **Talker (System 1):** Always on and tuned to minimize latency. Its context is the latest user message, the latest belief in memory, and the interaction history. — [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **Reasoner (System 2):** Does multi-step reasoning, planning and tool calls through reason, act and extract steps. It writes structured belief states (JSON/XML) to memory, modelling the user's goals, needs, sentiments, motivations and barriers. — [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **Stale belief:** The Talker uses the latest belief available in memory, not necessarily the newest one the Reasoner is computing. Coherence is maintained because the Talker also conditions on the latest user message and the history. The two systems can be temporarily decoupled. — [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **When the Talker waits:** Only when a snap judgement would be unreliable, such as explicit multi-step planning or resource lookup (§4.2, §4.4). In the sleep coach it waits only in the planning phase. — [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **Sleep coach setup:**
  - The Talker is Gemini 1.5 Flash, instructed for empathy, accuracy and three phases: understanding, goal-setting and coaching-plan.
  - The Reasoner is hierarchical. Each turn it infers the current phase and routes to one of three mini-Reasoners.
  - Each mini-Reasoner uses chain-of-thought Gemini 1.5 Flash with a clinician-informed belief schema: sleep concern, goals, habits, barriers, environment.
  - In the example, a user asking about noise and light moves the belief to the planning phase, and the Reasoner emits a step-by-step plan with video resources. A later request for natural-sounds content adds a new plan segment.
  - [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **Stated limitations:**
  - The Talker may act on outdated information, carry biases, answer an easier question than the one asked, and plan poorly.
  - Named failure mode: the "snap judgement Talker", which responds before the Reasoner has updated the belief, for example before the correct phase is identified.
  - The Reasoner has no beliefs about beliefs and no world model.
  - The evaluation consists only of qualitative example conversations.
  - [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **Future work:** Learn when to invoke the Reasoner so it is used sparingly. Let the Talker decide whether a query needs System 2. Use multiple Reasoners that write to different parts of memory. — [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)

### Inferences
- The interview mapping is direct:
  - The belief state becomes the interview state: topics covered, open threads, the respondent's affect, and candidate anchors (quotes worth probing).
  - The "phase" becomes the interview stage (rapport, then main themes, then deepening, then closing).
  - The Talker voices the last planned move while the planner computes the next one.
- The "snap judgement" failure maps to the interviewer asking the next scripted question before the planner registers that the respondent just said something emotionally significant. Two mitigations follow. The talker should always be allowed to react empathically to the latest utterance, which needs no plan. Waiting for the planner should be reserved for stage transitions or deep probes.

### Gaps
- The paper reports no latency figures, no measure of how often the Talker used a stale belief, and no quality comparison against a waiting Talker.

## 2. Other dual-process / planner-executor dialogue designs (2023–2026)

### Takeaway
Dialogue-policy research splits strategy selection, the "move", from surface realization:
- PPDPP is a small tuned planner plugged into a frozen LLM.
- DPDP switches between a fast policy and slow MCTS based on uncertainty.
- Newer voice systems add learned delegation: SALMONN-duo, VoiceAgentRAG and AsyncVoice.

### Cited Findings
- **PPDPP (Deng et al., ICLR 2024; arXiv 2311.00262, Nov 2023):**
  - A tunable small LM plug-in acts as the dialogue policy planner for an LLM agent. It is trained with SFT on annotated dialogues, then RL from self-play with an LLM user simulator and reward model.
  - Swapping the plug-in adapts the agent to new tasks.
  - Evaluated on negotiation, emotional support and tutoring, where it consistently outperforms baselines.
  - [ICLR 2024 poster](https://www.iclr.cc/virtual/2024/poster/18838); [arXiv 2311.00262](https://arxiv.org/pdf/2311.00262)
- **DPDP "Planning Like Human" (He et al., ACL 2024; arXiv 2406.05374):**
  - Pairs a fast intuitive policy LM (System 1) with an MCTS planner (System 2) for complex or novel situations.
  - Switches between them on the policy LM's uncertainty.
  - Training has two stages: offline RL, then MCTS-guided improvement.
  - Outperforms baselines and is more efficient than pure MCTS. ESConv (emotional support) is a motivating dataset.
  - [arXiv 2406.05374](https://arxiv.org/html/2406.05374v1); [ACL Anthology](https://aclanthology.org/2024.acl-long.262)
- **SALMONN-duo (Yu et al., arXiv 2609.34247, 28 Sep 2026):**
  - An always-on, fast full-duplex speech LLM (System 1) is paired with an asynchronous, slower LLM agent (System 2) for tools and deliberation.
  - System 1 learns when to answer directly and when to delegate, and stays responsive while the backend runs. Results are folded into the dialogue without exposing tool traces.
  - Knowledge-boundary-aware training avoids unnecessary delegation, and cost-aware RL trades accuracy against backend use.
  - The abstract claims substantially better accuracy on knowledge and multi-hop questions, and better task success and safety on a customized τ-Voice benchmark. It gives no numbers.
  - [arXiv 2609.34247](https://arxiv.org/abs/2609.34247)
- **VoiceAgentRAG (arXiv 2603.02206, Mar 2026):** A foreground "Fast Talker" answers from a cache while a background "Slow Thinker" prefetches retrieval, taking retrieval latency off the response path (snippet-level). — [arXiv 2603.02206](https://arxiv.org/pdf/2603.02206)
- **AsyncVoice Agent (Lin et al., Duke/Adobe; arXiv 2510.16156, 17 Oct 2025; ASRU 2025):** Separates a streaming LLM reasoning backend from a voice frontend that narrates progress with a GPT-4o "explainer". Users can interrupt and steer mid-reasoning, with interrupt detection under 100 ms. — [arXiv 2510.16156](https://arxiv.org/html/2510.16156v1)
- **System-1.x (arXiv 2407.14414):** Learns to balance fast and slow planning with LLMs. Its domain is planning tasks, not dialogue. — [arXiv 2407.14414](https://arxiv.org/pdf/2407.14414)

### Inferences
- PPDPP and DPDP give the vocabulary for the interview planner. The planner outputs a discrete strategy or move label (for example "open question", "reflect feeling", "ladder up", "summarize-and-check"), and the LLM realizes it.
- DPDP's uncertainty-gated switch is a principled way to decide when the talker may proceed on a fast default move and when it should wait for the slow planner.
- Both were tested on emotional support (ESConv), the closest benchmark to empathetic interviewing.

### Gaps
- I could not verify Ask-before-Plan (EMNLP 2024), SwiftSage or DualMind in this pass, so no claims are made about them here.
- No paper found applies PPDPP/DPDP-style planners to qualitative interviews specifically.

## 3. Speech-native models with internal planning; thinking while listening

### Takeaway
End-to-end speech models now "think" inside the stream:
- Moshi predicts a text "inner monologue" before its audio.
- Chronological-thinking, SHANKS and FLAIR reason during the user's speech, using the listening window as free compute that is cut off at end of turn.
- Measured gains are modest, and one paper's own table shows a turn-taking latency increase.

### Cited Findings
- **Moshi (Kyutai; arXiv 2410.00037, Sep 2024):**
  - "Inner Monologue" predicts time-aligned text tokens as a prefix to audio tokens, which improves linguistic quality.
  - Full-duplex design: it always listens and always generates speech or silence.
  - Latency is 160 ms theoretical, about 200 ms in practice (abstract/snippet-level).
  - [arXiv 2410.00037](https://arxiv.org/abs/2410.00037)
- **Sesame CSM (blog, 27 Feb 2025):**
  - An end-to-end multimodal transformer over RVQ tokens, conditioned on conversation history.
  - A large Llama-style backbone pairs with a much smaller decoder for low latency.
  - Secondary coverage cites an 8.3B backbone with roughly 300M decoder and an open 1B release (Apache 2.0).
  - [Sesame research](https://sesame.com/research); [R&D World](https://www.rdworldonline.com/the-rd-story-behind-sesame-ai-the-startup-that-just-open-sourced-its-groundbreaking-voice-generation-model/)
- **MinMo (Alibaba; arXiv 2501.06282, Jan 2025):**
  - A full-duplex prediction module uses the LLM's semantics to decide whether to continue or yield.
  - Speech-to-text latency is about 100 ms; full-duplex latency is about 600 ms theoretical and 800 ms practical.
  - [arXiv 2501.06282](https://arxiv.org/pdf/2501.06282)
- **Freeze-Omni (arXiv 2411.00774, Nov 2024):** Keeps the LLM frozen to preserve intelligence, with chunk-wise state prediction for duplex interrupt or reject. MinMo's authors criticize its three speech decoders as complex. — [arXiv 2411.00774](https://arxiv.org/html/2411.00774); [MinMo](https://arxiv.org/pdf/2501.06282)
- **SyncLLM:** End-to-end, interleaves chunks with synchronization tokens, and predicts upcoming user speech to cut latency (per a survey). — [arXiv 2509.14515 survey](https://arxiv.org/html/2509.14515v1)
- **LLaMA-Omni 2 (ACL 2025; arXiv 2505.02625):** Qwen2.5-based, 0.5B–14B, with a speech encoder plus an autoregressive streaming speech decoder. — [arXiv 2505.02625](https://arxiv.org/html/2505.02625v1); [ACL Anthology](https://aclanthology.org/2025.acl-long.912)
- **Step-Audio 2 (StepFun; arXiv 2507.16632, Jul 2025):** End-to-end; takes raw audio and outputs text and audio tokens; streaming VAD plus tokenizer; mini model released under Apache 2.0. — [arXiv 2507.16632](https://arxiv.org/html/2507.16632v3)
- **Chronological Thinking in full-duplex SDLMs (Wu et al., NTU/StepFun/Mila; arXiv 2510.05150, rev. Jun 2026):**
  - During user speech, silence tokens are replaced with a strictly causal chain of typed nodes (Entity, Intent, Action, Knowledge, Logic), built per semantic segment.
  - At end of turn the chain is truncated at node boundaries to fit the silence slots. It fit in 94.7–98.9% of training turns.
  - Response quality: SpokenWOZ GPT score 2.40 → 2.61; MtBench 2.39 → 2.44.
  - Factual QA: roughly flat (Llama Q 30.4 → 31.4%).
  - Barge-in success: 88.6 → 94.1%.
  - Turn-taking latency rose 0.45 s → 0.68 s, which conflicts with the authors' "no added latency" framing.
  - [arXiv 2510.05150](https://arxiv.org/html/2510.05150)
- **SHANKS (arXiv 2510.06917):** Chunks incoming speech and generates unspoken chain-of-thought on earlier chunks while the user is still talking. No added latency after the user stops, but significantly more compute. — [arXiv 2510.06917](https://arxiv.org/html/2510.06917)
- **FLAIR / "The Silent Thought" (arXiv 2603.17837, Mar 2026):** Latent (embedding) reasoning during user speech, trained with an ELBO objective and no reasoning annotations. — [arXiv 2603.17837](https://arxiv.org/abs/2603.17837)
- **Audio-reasoning survey (arXiv 2605.21008):** Categorizes "thinking while listening" and "thinking while speaking". The listening window is reusable compute, with reasoning cut off when the user stops. — [arXiv 2605.21008](https://arxiv.org/pdf/2605.21008)

### Inferences
- For a cascaded interview agent, "think while listening" translates to running the planner on streaming partial transcripts while the respondent talks. The move is then mostly ready at end of turn.
- In this setting a "one turn behind" planner becomes "a few seconds behind", because user turns in interviews are long.
- End-to-end duplex models do not expose a controllable "move" interface. A separate text planner remains the practical way to enforce interview methodology.

### Gaps
- I could not verify Seltzer, "Can Speech LLMs Think while Listening?" (arXiv 2510.07497); it was only seen cited.
- No head-to-head comparison of duplex models' latency on a common benchmark was retrieved.

## 4. Asynchronous ("one turn behind") vs synchronous planner: measurements

### Takeaway
Direct published measurements are scarce. AsyncVoice gives the clearest numbers: decoupling reduced time-to-first-audio about 600–1800×, at a cost of a few points of task accuracy. Chronological Thinking shows small quality gains from in-turn reasoning, with a 0.23 s turn-taking increase. No paper found measures a planner lagging by exactly one turn in dialogue.

### Cited Findings
- **AsyncVoice, time to first audio (monolithic / explainer-only / async):**
  - Math: 9.48 s / 4.62 s / 0.015 s
  - Travel: 26.91 / 12.09 / 0.015 s
  - Deep Research: 27.18 / 13.98 / 0.014 s
  - [arXiv 2510.16156](https://arxiv.org/html/2510.16156v1)
- **AsyncVoice, task scores:**
  - Math: 96.36 / 90.60 / 92.20
  - Travel: 96.40 / 96.70 / 91.80
  - Deep Research: 81.80 / 72.60 / 79.50
  - Process fidelity is 4.73/5. The authors attribute the gap to single-pass reasoning and token limits, and the evaluation is self-built.
  - [arXiv 2510.16156](https://arxiv.org/html/2510.16156v1)
- **Talker-Reasoner:** Explicitly accepts stale beliefs in exchange for latency, but reports no metrics. — [arXiv 2410.08328](https://arxiv.org/html/2410.08328v1)
- **Chronological thinking:** Quality gains of +8.75% on SpokenWOZ and +2.09% on MtBench, with turn-taking latency up 0.45 → 0.68 s. — [arXiv 2510.05150](https://arxiv.org/html/2510.05150)
- **SALMONN-duo:** Claims accuracy gains from adaptive delegation with "acceptable" delegation rate. The abstract has no numbers. — [arXiv 2609.34247](https://arxiv.org/abs/2609.34247)

### Inferences
- Across these systems, decoupling buys large latency gains for a small quality loss, mainly on tasks that need deep reasoning.
- For interviewing, the planner's output is a short move spec, not a long answer. Running it synchronously but on streaming partial transcripts may cost little.
- The real risk of a lagged planner is not answer accuracy. It is missing an anchor, such as a fresh emotional disclosure. This argues for a hybrid:
  - The talker always reacts to the latest utterance.
  - It carries out the planner's move only if the move is not invalidated by the new utterance.

### Gaps
- No controlled study was found that compares sync vs one-turn-lagged planners on dialogue quality (empathy, follow-up relevance) versus latency. This is a genuine literature gap.

## 5. AI-conducted qualitative / semi-structured interviews

### Takeaway
LLM interviewers can follow up and cover guide dimensions (for example 74% coverage in CLUE). The evidence that they add depth is mixed. The most architecture-relevant work, LadderTeam (2026), already uses a dual-agent design: an Interviewer plus a background Judge that picks the next probing tactic. No reviewed work cites Kvale explicitly.

### Cited Findings
- **CLUE-Interviewer (arXiv 2502.15226, Feb 2025):** A GPT-4o semi-structured UX interviewer. It covers 74% of predefined dimensions and actively asks follow-ups. — [arXiv 2502.15226](https://arxiv.org/html/2502.15226v1)
- **Zhang et al. (arXiv 2509.12709, Sep 2025):**
  - A Wizard-of-Oz setup in which GPT-4o follow-up questions are inserted into live semi-structured interviews (17 participants).
  - Studies role division between interviewer and AI, engagement, and perceptions of AI follow-ups.
  - [arXiv 2509.12709](https://arxiv.org/abs/2509.12709)
- **AI-assisted interviewing ethics study (arXiv 2606.30980):** An LLM-in-the-loop follow-up study. Participants rated follow-ups blind, then reflected after disclosure that an AI wrote them. — [arXiv 2606.30980](https://arxiv.org/html/2606.30980)
- **"Mic Drop or Data Flop?" (arXiv 2509.01814):** Reviews AI voice interviewers. The quality of LLM follow-ups is unclear, and evidence on added depth is mixed (snippet-level). — [arXiv 2509.01814](https://arxiv.org/pdf/2509.01814)
- **AI Conversational Interviewing (arXiv 2410.01824):** Turns Adams (2015) interviewer guidelines into LLM prompts, for example probing when an answer is surprising, unexpected or unclear. — [arXiv 2410.01824](https://arxiv.org/pdf/2410.01824). A 2026 follow-up scales this to semi-structured and in-depth interviews. — [arXiv 2606.20064](https://arxiv.org/pdf/2606.20064)
- **LadderChat (Hanschmann, Mokelke & Maedche, 2025, Springer):** An LLM agent for laddering (means-end) interviews. Only a formative evaluation with 6 researchers. — [Springer](https://link.springer.com/chapter/10.1007/978-3-031-88045-2_4)
- **LadderTeam (Aithal, Kotz & Mitchell; arXiv 2608.17029, 17 Aug 2026):**
  - An Interviewer LLM runs probing while a background Judge silently scores each probe-response pair.
  - In the per-turn loop the Judge runs before question generation (step 3 of 5). Its suggested tactic is a mandatory override in "active" mode and only logged in "shadow" mode.
  - A Drift Guard injects re-anchoring when the conversation leaves the confirmed concern. An escalation flag fires after three identical tactics in a row.
  - Results over 216 scripted interviews: chain convergence 99.1%, ground-truth match 81.0% (Reluctant 86.1%, Terse 75.9%), drift 0.
  - Main failure mode is premature acceptance of intermediate ladder nodes. GPT-5.5 reached perfect match through aggressive, repetitive questioning.
  - Limitations: Judge rubrics not validated by humans, only 2 personas, sensitive to vague seeds.
  - [arXiv 2608.17029](https://arxiv.org/html/2608.17029v1)
- **Chatbot laddering vs survey laddering (Rietz & Maedche 2022, pre-LLM):** A secondary summary reports about 2× more answers from the chatbot in a 256-participant study. The original was not verified. — [Qualitati blog](https://qualitati.com/blog/what-is-laddering-interview-technique-2026)

### Inferences
- LadderTeam is the closest published analogue to the planner/talker interview design. Its Judge is effectively a synchronous planner choosing the next tactic.
- Its failure modes are concrete risks for a Kvale-style planner:
  - premature acceptance, meaning the planner moves on too early;
  - repetitive aggressive probing, which is anti-empathetic;
  - drift.
- Planner metrics should therefore include a repetition/deflection penalty and a depth-reached check, not just coverage.
- The move schema (question type, anchor, depth) aligns with Kvale's question typology (introducing, follow-up, probing, specifying, direct, indirect, structuring, silence, interpreting). However, no reviewed paper operationalizes Kvale directly.

### Gaps
- No found paper explicitly implements Kvale's typology.
- No voice-based (vs text) LLM qualitative interviewer has published planner/talker latency data.
- Evidence on human-respondent depth outcomes is thin: mostly Wizard-of-Oz, formative or simulated-persona studies.
