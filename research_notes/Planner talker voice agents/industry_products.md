# Industry products: how production voice agents separate "deciding what to do next" from "saying it"

Scope: customer-service voice platforms (Sierra, Decagon, PolyAI, Parloa, Bland, Retell, Vapi, ElevenLabs), AI interviewers (research and recruiting), and dating/matchmaking voice onboarding. Current as of 2026-12-02. Vendor blogs are primary sources for *their own design*. Any performance claim in them is a vendor claim unless a source says otherwise. Many of the search-summary snippets came from secondary or competitor sites, and they are flagged where used.

## Q1. Single prompted model vs. state machine/graph vs. separate planner/supervisor: who uses what, and why?

### Takeaway
The industry has converged on hybrids, not a single pattern. A natural-language "procedure" layer (Sierra Journeys, Decagon AOPs, Parloa Subtask Agents, ElevenLabs/Vapi subagents) sits on top of deterministic state and gates, with LLMs doing language interpretation inside each step. The newest designs make an explicit planner/talker split. Decagon Voice 3 has a fast conversational model plus a separate reasoning/guardrail model. Sierra has a "constellation" of 10-15 models per turn plus parallel supervisors. Builder-facing platforms (Retell) explicitly advise starting with a single prompt and moving to a graph only when the prompt fails.

### Cited Findings
**Sierra**
- Sierra says "a constellation of models delivers significantly higher performance than agents which rely on a single one," with parallel execution used for "multi-step workflows and voice interactions with minimal latency." It offers an Agent SDK (code) and Agent Studio (no-code). The post gives no mechanism details. — [Sierra blog: The challenge with rolling your own agent](https://sierra.ai/blog/the-challenge-with-rolling-your-own-agent)
- Per a talk summarized by ZenML, Agent OS orchestrates **10-15 models per conversation turn**: frontier models for reasoning (usually 1-2 inferences per turn), in-house fine-tuned models, and classifiers. The split is roughly 1/3 frontier, 1/3 classifier and 1/3 speculative execution, "especially for voice." — [ZenML LLMOps DB summary](https://www.zenml.io/llmops-database/building-production-grade-customer-experience-agents-at-enterprise-scale) (source video: [YouTube](https://www.youtube.com/watch?v=uCKhOmth2ms)). A different ZenML entry says 10-20 models. — [ZenML](https://www.zenml.io/llmops-database/building-production-ai-agents-with-advanced-testing-voice-architecture-and-multi-model-orchestration)
- **Journeys** is a no-code natural-language/SOP DSL that "compiles deterministically" to Agent SDK code. "Ghostwriter" is an agent that writes Journeys. — [ZenML summary](https://www.zenml.io/llmops-database/building-production-grade-customer-experience-agents-at-enterprise-scale)
- Sierra describes **supervisors** that "run in parallel, reviewing each response as it's generated, verifying facts, enforcing policy, and redirecting conversations." — [Sierra: Confidence in every conversation](https://sierra.ai/blog/confidence-in-every-conversation)
- Defense-in-depth layering works like this: one supervisor screens input, another reviews the proposed response, and a deterministic guard scans output for sensitive data. Sierra concedes that supervisors, being models, share some weaknesses of what they check. — [Sierra: Defense in depth in the age of agents](https://sierra.ai/blog/defense-in-depth-in-the-age-of-agents)
- For high-risk topics, supervisors can move from observing to intercepting. Newer supervisors make subtler corrections, such as steering away from a competitor mention rather than ending the conversation. — [Sierra: Enterprise-grade agents](https://sierra.ai/uk/blog/enterprise-grade-agents)

**Decagon**
- **AOPs (Agent Operating Procedures)** are "natural language instructions backed by code." The pipeline extracts intent using the full conversation history, then selects the AOP to run. The same AOP runs across chat, email and voice. — [Decagon: conversational AI components](https://decagon.ai/blog/conversational-ai-components); [Decagon Platform](https://decagon.ai/modules/decagon-platform) (these points come from search snippets; I didn't fetch either page in full)
- **Voice 3 (Oct 2026)** is the clearest public planner/talker split. "A low-latency conversational model" handles listening and speaking, including answers and progress updates. "A more powerful model" handles reasoning, tool calling and guardrail enforcement. The two run in parallel. The stated rationale is that in cascaded STT→LLM→TTS pipelines "each stage adds delay," backchannels trigger false interruptions, and long lookups leave silence. The post does not explain how the two layers share state. — [Decagon: Voice 3](https://decagon.ai/blog/voice-3); press summary: [Zeniteq](https://www.zeniteq.com/decagon-pairs-voice-3-with-a-personal-agent-gateway-265a75)

**Parloa**
- Parloa **explicitly rejects a supervisor-LLM router**. Its reasons: a supervisor that picks the next agent "adds hundreds of milliseconds per handoff," misrouting on voice can end the call, and compliance must be enforced structurally (for example, an unverified caller must never reach billing). — [Parloa Labs: multi-agent architecture for voice (May 2026)](https://www.parloa.com/labs/insights/multi-agent-architecture-for-voice/)
- Its design has two layers:
  1. A deterministic eligibility gate. Activation Restrictions are boolean conditions over Storage Variables, evaluated by platform code, not an LLM.
  2. LLM selection among only the eligible "Subtask Agents," with one goal per agent.
  Deterministic Hooks at conversation start and end fill and persist state. The guiding rule is "treat the LLM as a bounded participant." A static reachability check proved no path exists from unauthenticated entry to account-data agents. — [same source](https://www.parloa.com/labs/insights/multi-agent-architecture-for-voice/); [Parloa: Subtask Agents](https://www.parloa.com/blog/subtask-agents-for-enterprise-ai-orchestration/)
- Parloa recommends keeping skill (tool-use) instructions separate from resolution (caller-facing conversation) instructions. It hides the platform system prompt from builders to prevent drift. — [Parloa Labs](https://www.parloa.com/labs/insights/multi-agent-architecture-for-voice/)

**ElevenLabs Agents**
- **Workflows** are a visual graph of **subagents**, each with a narrow objective and its own prompt, tools and knowledge base layered on a shared base prompt. Conversation history carries across transitions, but knowledge and tools are deliberately siloed. The orchestrator rebuilds the agent object on each transition so behavior stays deterministic. — [ElevenLabs: Unpacking ElevenAgent's orchestration engine (Feb 2026, updated Nov 2026)](https://elevenlabs.io/blog/unpacking-elevenagents-orchestration-engine)
- Transitions come in two kinds:
  - **Deterministic:** unconditional, expression-based or tool-result based.
  - **LLM-evaluated:** natural-language criteria such as "has the user provided X."
  LLM conditions **run outside the active agent's prompt, in parallel against conversation state**, so they don't affect response generation. This is a direct planner/talker separation. Safeguards detect non-productive routing cycles. — [same source](https://elevenlabs.io/blog/unpacking-elevenagents-orchestration-engine); [ElevenLabs on X](https://x.com/ElevenLabs/status/1975191207149269214)
- ElevenLabs recommends independent single agents when strict sequencing isn't needed, and workflows for determinism or specialization. — [same source](https://elevenlabs.io/blog/unpacking-elevenagents-orchestration-engine)

**Retell**
- Retell offers **single prompt** or **conversation flow** (nodes plus transition conditions). Multi-prompt is deprecated. Its advice: start with a single prompt and switch to a flow only when a single prompt "can no longer meet your requirements," for example for compliance or when prompt growth causes instruction-following failures. A flow "is not automatically more reliable," and "even in conversation flow, some decisions still depend on the model." — [Retell docs: choose agent type](https://docs.retellai.com/build/choose-agent-type)
- Community and secondary sources cite rough drift thresholds of about 1,000 words or more than 5 functions for single prompts. They also describe "Flex Mode," which compiles a flow into a single structured prompt at runtime. Neither is verified on the official page I fetched. — [Retell community lesson](https://community.retellai.com/t/lesson-6-agent-types-single-prompt-vs-multi-prompt-vs-conversation-flow/2924); [growwstacks blog](https://growwstacks.com/blog/retell-ai-conversational-flows-guide)

**Vapi and Bland**
- **Vapi Squads** split a complex job into multiple specialized assistants with focused prompts and tools, and keep full conversation context across handoffs. The first member starts the call. — [Vapi docs: Squads](https://docs.vapi.ai/docs/squads); [Vapi blog: Introducing Squads](https://vapi.ai/blog/introducing-squads)
- A competitor (Retell) claims Vapi "workflows" stopped running on 19 Aug 2026 and that Vapi now steers users to Assistants or Squads. This is unverified. — [Retell: Vapi vs Bland](https://www.retellai.com/blog/vapi-vs-bland)
- **Bland Conversational Pathways** is a node canvas with labeled transition conditions between nodes. The details come from third-party or competitor comparisons; Bland's own page is marketing-level. — [Bland: Conversational Pathways](https://www.bland.ai/product/conversational-pathways); [Retell: Vapi vs Bland](https://www.retellai.com/blog/vapi-vs-bland)

### Inferences
- There are three recurring patterns:
  - **(a) Graph of scoped subagents with an external transition evaluator:** ElevenLabs, Parloa, Retell flow, Bland, Vapi Squads.
  - **(b) Constellation with parallel supervisors:** Sierra.
  - **(c) Dual-model duplex, fast talker plus slow reasoner:** Decagon Voice 3, and partly Sierra's "thinking, listening, talking as concurrent processes."
- Pattern (a) puts "what to do next" in either code or a side-channel LLM classifier. The talker only ever sees the current node's narrow prompt. This is the closest commercial analogue to a hidden checklist driving a natural-sounding talker.
- Parloa's argument (deterministic state plus LLM-as-bounded-participant) and Retell's argument (start simple, add a graph only when needed) pull in different directions. The deciding factors are compliance needs and prompt size.

### Gaps
- **PolyAI:** I found no technical source on its architecture ("Flows," dialogue management). I couldn't verify how it separates planning from speech.
- **Sierra:** no primary Sierra source gives the per-turn model count or a mechanism for how supervisors interrupt a streaming voice reply. Those details come only from the ZenML talk summary.
- **Decagon:** it doesn't describe how the fast model and the reasoning model share state, or who decides what is said when they disagree.

## Q2. How do they keep latency low with a planner, guardrail or supervisor in the loop?

### Takeaway
The common techniques are:
- running checks and transition classifiers in parallel, off the talker's critical path;
- speculative generation that starts before end of turn;
- deterministic code instead of LLM calls for routing;
- folding routing into the next agent's normal turn;
- filler or progress speech that covers slow tools.

Published latency numbers are sparse and mostly vendor-stated.

### Cited Findings
- **ElevenLabs:**
  - Orchestrator overhead is **under 100 ms**.
  - LLM transition conditions are evaluated in parallel, outside the active agent's prompt.
  - It predicts end of user speech and may fire multiple speculative generation requests per turn.
  - It has three tool modes: Immediate (pre-tool filler speech, extended for slow tools), Post-Tool Speech (for consequential actions) and Async (background).
  — [ElevenLabs orchestration engine](https://elevenlabs.io/blog/unpacking-elevenagents-orchestration-engine)
- **Parloa:**
  - The eligibility gate is platform code with sub-millisecond latency.
  - Agent selection is "merged into the next agent's normal turn," so there is no dedicated routing LLM call.
  - Its stated rationale is that a supervisor-LLM router adds "hundreds of milliseconds per handoff."
  - One customer measured a 24% average reduction in time-to-resolution, with the fastest calls up to 47% faster. This is a vendor-reported number.
  — [Parloa Labs](https://www.parloa.com/labs/insights/multi-agent-architecture-for-voice/)
- **Sierra:**
  - Thinking, listening and talking run as parallel concurrent processes, and progress phrases ("hang on a second while I look up your account") cover longer operations.
  - About 1/3 of per-turn model calls are speculative execution, mainly for voice.
  - Users expect responses within **1-2 seconds**, "otherwise they wonder if the connection is lost."
  - Voice-to-voice models cost roughly 10x more than text and are used mainly for English and simple journeys. Sierra pipes context from the full orchestration pipeline into audio models for "last-mile synthesis."
  — [ZenML summary](https://www.zenml.io/llmops-database/building-production-grade-customer-experience-agents-at-enterprise-scale); [ZenML voice entry](https://www.zenml.io/llmops-database/building-production-scale-voice-and-multi-modal-customer-experience-agents)
- Sierra's supervisors "run in parallel, reviewing each response as it's generated." — [Sierra blog](https://sierra.ai/blog/confidence-in-every-conversation)
- Sierra latency figures conflict across secondary sources. One CDN blog says it targets under 400 ms, which is unverified. A competitor claims about 700 ms of extra delay from multi-model validation, which is a competitor marketing claim. — [BlazingCDN](https://blog.blazingcdn.com/en-us/sierra-conversational-ai-agents); [GetVocal (competitor)](https://www.getvocal.ai/blog/sierra-ai-limitations-alternatives)
- **Decagon Voice 3:** the fast model keeps talking (answers, progress updates, follow-ups) while the reasoning model runs tools and guardrails in parallel. The page gives no latency number. — [Decagon Voice 3](https://decagon.ai/blog/voice-3)
- A secondary guide claims Decagon voice reaches "p95 model latency under 400ms," but this is not traceable to Decagon. — [myaskai guide](https://myaskai.com/blog/decagon-ai-complete-guide-2026)

### Inferences
- The dominant latency pattern: the talker never waits on the planner or supervisor for an ordinary turn. Planning and guard outputs update state that the *next* turn uses, or interrupt only for high-risk cases (Sierra's observe-vs-intercept modes).
- For a hidden-checklist onboarding agent, an ElevenLabs-style "parallel LLM condition evaluator" (for example, "has the user covered topic X?") maps directly onto coverage tracking without adding to time-to-first-audio.

### Gaps
- None of these vendors publishes independently measured end-to-end voice latency with the planner or supervisor turned on versus off.

## Q3. How do AI interviewers decide when to probe vs. move on, and track guide coverage?

### Takeaway
Research-interview products expose a fixed guide with **researcher-set probe budgets per question** (for example, 0-3 follow-ups in Listen Labs, and reportedly up to 10 in Outset). Within that budget, the model decides in real time whether an answer is vague or rich enough to probe. Recruiting interviewers (micro1, Mercor) run a fixed set of questions with adaptive follow-ups. I found no vendor that publishes its internal coverage-tracking architecture. Practitioner guidance describes a "topic map" with a sufficiency condition: stop when coverage is met, the probe budget runs out, or the respondent declines.

### Cited Findings
- **Listen Labs:** the AI moderator asks the guide's structured questions and generates follow-ups in real time from the answer and the overall context. Researchers set follow-up depth per question (none to 2-3) and can add probing instructions. The moderator decides whether to probe within that limit. — [Contrary Research: Listen Labs](https://research.contrary.com/company/listen-labs); [Listen Labs blog: UI course](https://listenlabs.com/blog/ui-research-with-listenlabs-ai)
- A university course using Listen Labs reported that unleashing it to create dozens of follow-ups or long reports produced "predictably laughable results." — [Listen Labs blog: UI course](https://listenlabs.com/blog/ui-research-with-listenlabs-ai)
- A competitor (User Intuition) claims Listen's AI struggles to steer wandering participants back. Treat this as competitor claim. — [User Intuition comparison](https://www.userintuition.ai/compare/listen-labs-vs-user-intuition/)
- **Outset** reportedly allows up to 10 layered follow-ups per question. This comes from a secondary guide. — [Great Question guide](https://cms.greatquestion.co/blog/ai-moderated-interviews-guide)
- **General mechanics (practitioner and vendor guides):**
  - The AI interprets each answer for vagueness or emotional content and selects a probe.
  - It maintains a map of guide topics and their coverage.
  - Probing stops when coverage is met, the probe budget is exhausted, or the respondent refuses.
  - 2-4 follow-ups is a common convention, not a validated optimum.
  - A "fixed core guide with bounded adaptation" protects coverage, while fully open adaptation risks drift.
  — [Entropik](https://www.entropik.io/resources/blog-articles/how-ai-moderated-interviews-actually-work); [qualz.ai](https://qualz.ai/blog/ai-moderated-interview-best-practices-discussion-guide-probing/); [Glaut](https://www.glaut.com/post/ai-moderation-prompt-discussion-guide); [Perspective AI](https://getperspective.ai/blog/ai-moderated-interviews-how-they-work-when-to-use)
- **micro1 (Zara):** it asks real-time follow-ups based on answers and answers candidates' clarification questions mid-interview. The structured AI interview lasts up to 45 minutes. — [arXiv 2507.08029](https://arxiv.org/html/2507.08029v1); [micro1 research page](https://www.micro1.ai/research/quantifying-the-benefits-of-ai-assisted-recruitment)
- **Mercor** reportedly asks about 6-8 questions over about 20 minutes, each with a follow-up probing deeper based on the answer. This comes from a third-party candidate-prep guide. — [ASV blog](https://www.asvalley.com/blog/ai-interviews-micro1-mercor)
- **Known (dating):** the AI asks "dynamic follow-ups" based on the conversation, for example asking someone who just moved to the city what they like and dislike so far. — [TechCrunch, Dec 2025](https://techcrunch.com/2025/12/19/known-uses-voice-ai-to-help-you-go-on-more-in-person-dates)
- **Sitch (dating):** onboarding is an AI version of the cofounder asking almost 50 questions by text or voice. Applications are reviewed by AI and human matchmakers. — [TechCrunch, Jun 2025](https://techcrunch.com/2025/06/25/sitch-wants-to-fuse-human-personality-and-ai-for-matchmaking); [Sitch App Store](https://apps.apple.com/us/app/-/id6478976426)

### Inferences
- The industry-standard interviewer control surface is a guide of questions, a per-question probe budget and per-question probing instructions. That is effectively a hidden checklist with bounded freedom, which maps well onto a planner that owns the checklist, budgets and coverage state, and a talker that phrases the probe.
- The Verasight finding (next section) that probes produce about 80% of the depth gain suggests the probe/move-on decision is the main value driver, not the question delivery.

### Gaps
- I found no technical write-up from Listen Labs, Outset, Conveo, Strella, Tellet, Voxpopme, Apriora, Ribbon, Alex or Paradox on whether they use a separate planner model, a state machine or a single prompt.
- No vendor documents how it tracks coverage of guide items that a respondent answers out of order.
- Hinge, Bumble, Amata, Keeper and Ditto: I found no source describing a voice onboarding architecture. Amata is described only as an LLM matchmaker chatbot, and Keeper as human-plus-AI matchmaking.

## Q4. Published numbers: latency, interview length, completion, quality vs. humans

### Takeaway
The strongest independent evidence comes from:
- an Outset randomized controlled trial by Verasight (Aug 2026): 4.8x more words, but completion fell from 99.4% to 40.5%;
- the micro1 field experiment (36,862 applicants): 54% vs. 34% pass rate at the final human interview, with company-affiliated authors;
- a University of Chicago study (about 70,000 applicants): voice-AI interviews raised offer likelihood by 12%.

Dating numbers (Known: 26-minute average onboarding, 80% of intros leading to dates) are founder claims.

### Cited Findings
- **Verasight RCT (Outset platform)**, n=3,160, fielded May 2026, published 31 Aug 2026:
  - **Depth:** AI-moderated interviews produced 4.8x the words per assigned respondent (128 vs. 27). Follow-up probes account for about 80% of the gap, and follow-ups were 62.4% of respondent words in completed interviews. On a length-neutral quality score, the AI arm produced 1.8x the information per assigned respondent.
  - **Completion:** 99.4% for written open-ends vs. **40.5%** for the AI interview. Most of the loss happened at the handoff to the external platform; of those who started speaking, about 92% completed.
  - **Data quality:** 16% of AI completes were fraud-flagged, and completers skewed more AI-optimistic.
  — [Verasight report](https://www.verasight.io/reports/ai-moderated-interviews-vs-survey-open-ends)
- A 2024 Glaut comparison, cited secondhand, shows 61% completion for AI interviews vs. 39% for static surveys. It is unverified and conflicts with Verasight. — [Great Question guide](https://cms.greatquestion.co/blog/ai-moderated-interviews-guide)
- Practitioner guidance says to keep AI interviews to 20-30 minutes, with fatigue showing beyond about 35 minutes. This is a recommendation, not a measurement. Outset's own study says participants found AI interviews engaging but at times long. — [Great Question guide](https://cms.greatquestion.co/blog/ai-moderated-interviews-guide); [Outset: humanness of AI](https://landing.outset.ai/blog/humanness-of-ai)
- **micro1 RCT ("Better Together"):**
  - Design: N=36,862 applicants for a junior software engineer role, 70% assigned to an AI-interview pipeline (interview up to 45 minutes). Final interviewers were blind to the pipeline.
  - Results: **54% vs. 34%** passed the final human interview, and recruiters needed 44% fewer human interviews per hire.
  - Caveat: the authors include micro1 affiliates, and the study covers a single role.
  — [arXiv 2507.08029](https://arxiv.org/pdf/2507.08029)
- **University of Chicago study (Jabarian et al.):** about 70,000 customer-service applicants were randomly assigned to human or voice-AI interviewers. Those interviewed by the voice AI were **12% more likely to receive a job offer**. — [Chicago Booth Review](https://www.chicagobooth.edu/review/ai-job-interviews-lead-better-outcomes); [Chicago Booth Review (2026)](https://www.chicagobooth.edu/review/does-ai-beat-humans-recruiting)
- **Known:** voice onboarding averages **26 minutes** (one user spent 1 hour 38 minutes). In the San Francisco beta, 80% of introductions led to in-person dates. These are company claims. The stated reason for voice: people edited typed answers, while voice "draws out more nuance." — [TechCrunch](https://techcrunch.com/2025/12/19/known-uses-voice-ai-to-help-you-go-on-more-in-person-dates)
- Known raised $10M. One App Store review says the interview didn't pick up on everything the user said. — [Global Dating Insights](https://www.globaldatinginsights.com/featured/ai-voice-based-dating-app-known-raises-10-million/); [Known App Store](https://apps.apple.com/us/app/known-ai-matchmaking/id6748926392)
- **Latency:**
  - Sierra: 1-2 second user tolerance ([ZenML](https://www.zenml.io/llmops-database/building-production-scale-voice-and-multi-modal-customer-experience-agents)).
  - ElevenLabs: under 100 ms orchestrator overhead ([ElevenLabs](https://elevenlabs.io/blog/unpacking-elevenagents-orchestration-engine)).
  - Parloa: sub-millisecond deterministic gating, and an estimate of hundreds of ms per supervisor-LLM handoff ([Parloa](https://www.parloa.com/labs/insights/multi-agent-architecture-for-voice/)).

### Inferences
- A long voice interview (Known's 26-minute average is in the same range as research interviews of 20-30 minutes) is tolerated when users self-select. Completion collapses when respondents are pushed into it from another channel (Verasight). Onboarding flows should treat the start of the voice session as the biggest drop-off point.
- The evidence that probing drives most of the value supports investing in the planner's probe/move-on logic over scripted question delivery.

### Gaps
- No AI interviewer vendor publishes voice latency figures.
- I found no head-to-head quality comparison between AI and human *qualitative* moderators. The comparisons are AI vs. written surveys or AI vs. resume screening.
- I found no verified completion or length numbers for Listen Labs, Conveo, Strella, Tellet, Voxpopme, Sitch or Amata.
