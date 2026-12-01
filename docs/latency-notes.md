# Latency notes — Mia voice agent

Last updated 2026-12-01. All runs were local: a page server on `localhost:8000` and an agent
worker `dating-onboarding-dev` connected to LiveKit Cloud. LLM, STT and TTS all go through
LiveKit Inference.

## How we measure

> **Update:** the browser "to audio" figure was removed from the page. It gave nonsense such as
> 0.08 s, because any sound before Mia spoke (a backchannel, room noise, Mia's voice through the
> speakers) reset its "you stopped talking" mark. The page now shows the agent's `e2e` as
> **time to first audio**, followed by its breakdown. The description below is kept for the
> earlier data.

Each of Mia's replies on the test page (`web/index.html`) shows one latency row:

- **to audio** is measured in the browser: from the moment the user's mic goes quiet to the
  moment Mia's audio starts playing. Both are detected from audio levels, polled every 10 ms.
  This is what the user actually experiences, so it includes the network and the avatar.
- **agent breakdown** comes from LiveKit's per-message `MetricsReport`, which `agent.py` sends
  on the `mia.latency` topic:
  - `end_of_turn`: time from the end of speech to the decision that the user's turn is over.
    This is the VAD plus the turn detector.
  - `stt`: time from the end of speech to the final transcript. It overlaps with `end_of_turn`.
  - `llm_ttft`: time until the LLM's first token.
  - `tts_ttfb`: time until the first audio chunk, measured after the first text reached TTS.
  - `playback`: time until the avatar starts playing. It is about 0 when there is no avatar.
  - `e2e`: time from when the user stopped speaking to when Mia's first audio frame leaves
    the agent.
- The agent's numbers arrive only when Mia **finishes** a reply. The page fills rows in order.
- Every reply is also logged on the agent: `latency: {...}`.

The components overlap, because preemptive generation starts the LLM before the turn is
confirmed. So they don't add up to `e2e`.

## Data

### Real voice: Viktor, old Pipeline mode (Flux STT → Gemini 3.8 Flash → Cartesia Sonic 3.6), no face

| Turn (user said) | e2e | end-of-turn | STT | LLM ttft | TTS ttfb |
|---|---|---|---|---|---|
| "Yeah. Let's go." | 3.51 s | 0.68 | 0.68 | **2.77** | 0.29 |
| "Victor." | 4.68 s | 1.07 | 1.07 | **3.66** | 0.23 |
| "Swimming, I'm a doctor." | 4.89 s | 0.55 | 0.53 | **4.14** | 0.22 |
| (4th turn) | 4.64 s | 0.62 | 0.38 | **3.20** | 0.64 |

The browser's "to audio" values for this call were shown on the page only, not logged. Based
on the synthetic runs below, expect them to be about 0.7 s above e2e.

### Real voice: first Gemma 4 reply (Pipeline is now Flux STT → Gemma 4 → Cartesia)

| e2e | end-of-turn | STT | LLM ttft | TTS ttfb |
|---|---|---|---|---|
| **1.64 s** | 0.53 | 0.27 | **0.78** | 0.21 |

That's one reply, but the LLM step went from 2.8–4.1 s on Gemini to 0.78 s.

### Synthetic voice: macOS `say` played into a fake mic, Pipeline mode, no face

| Run | to audio (browser) | e2e | end-of-turn | STT | LLM ttft | TTS ttfb |
|---|---|---|---|---|---|---|
| A1 | 5.32 s* | 4.47 | 2.50 | 0.97 | 2.79 | 0.75 |
| A2 | 2.03 s* | 7.09 | 2.55 | 2.55 | 4.20 | 0.32 |
| B1 | 3.88 s | 3.19 | 2.50 | 1.08 | 2.09 | 0.30 |
| B2 | 4.87 s | 4.08 | 2.57 | 2.57 | 1.18 | 0.30 |

\* In run A the second clip was played while Mia was still talking, so A's browser numbers are
unreliable. That run is how we found two bugs in the page's matching, now fixed.

Turn detector on this call: probability 0.63–0.85 that the turn was over, so it waited only
the minimum 0.3 s. With the synthetic voice it scored 0.06–0.08 ("not done yet") and waited
the maximum 2.5 s, which is where the synthetic 2.5 s end-of-turn comes from.

### Other timings seen this week

- **Gemma 4 31B as talker**, text-only test with no STT or TTS: 0.6–1.5 s per turn.
- **Gemini 3.8 Flash as background profile extractor:** 2.6–3.4 s per call, once 9.3 s. Runs
  were queued one at a time, so the 9.3 s one partly waited behind another. One
  "Request timed out" that succeeded on retry.
- **Hosted web search via Inference with GPT-5.4 mini:** 2.8 s and 4.5 s. Gemini models had no
  web search through Inference ("no responses-api deployments").
- **LemonSlice face:** about 6 s to start before the first video. Covered earlier, not re-measured.
- **Interruptions:** Mia stopped 357 ms after the user started speaking. One 1756 ms case
  happened during the agent's 3 s "AEC warmup" at the start of the call, when interruptions
  are switched off on purpose.

## What we learned

1. **The LLM is the bottleneck on real voice.** With a real voice, end-of-turn and STT are
   fine, at 0.5–1.1 s. Gemini 3.8 Flash's time to first token is 2.8–4.1 s, about 75–85% of
   e2e. Next things to try:
   - turn its thinking/reasoning down to the minimum;
   - compare with the "Pipeline — Gemma 4" mode on the same page;
   - check how big the prompt is.
2. **The synthetic voice gives a misleading end-of-turn.** With the `say` voice it was
   consistently about 2.5 s; with a real voice it was 0.5–1.1 s. Use synthetic clips only to
   test the plumbing, not to judge latency.
3. **TTS is not a problem.** Cartesia Sonic 3.6 gave its first audio in 0.2–0.3 s; one outlier
   was 0.75 s.
4. **What the user hears is about 0.7–0.8 s more than the agent's e2e.** That covers the
   network from LiveKit Cloud to the browser, playback start, and the browser's slightly later
   detection of the end of speech.
5. **Keep LLM work out of the reply path.** A second LLM call takes seconds: 2.6–9 s for Gemini
   extraction, about 3–4.5 s for search. Run it asynchronously or after the call, never before
   the talker's reply.
6. **Protect the prompt cache.** Rewriting the agent's instructions mid-call
   (`update_instructions`) changes the start of the prompt and throws away the cache on every
   turn. Per-turn context goes at the *end* of the prompt, for example by overriding
   `llm_node`, and is not saved into the history.
7. **Pitfalls in the test setup:**
   - The agent only listens to tracks marked as a **microphone**, so a fake `LocalAudioTrack`
     needs `source = Track.Source.Microphone`.
   - Disconnecting stops the published track, so each connect needs a fresh fake mic.
   - The browser pane blocks the real mic, so voice tests there need the fake-mic approach.

## Next measurements to take

- A real-voice comparison of Gemini 3.8 Flash and Gemma 4, about 10 turns each, recording the
  median "to audio".
- Gemini with minimal reasoning, compared with its default.
- The same call with the face on, to measure what LemonSlice's `playback` adds.

## 2026-12-01 — three modes tuned in parallel (synthetic voice, fake mic, face off, medians)

"On page" is what the latency row shows (agent side). "Heard" is browser ground truth: the clip
really ended → Mia's first sound, on the same laptop. It runs ~0.5–0.8 s higher in every mode
(network both ways plus input processing). The synthetic voice slows the cascade's end-of-turn
(~1.2 s vs 0.5–0.6 s on a real voice). All runs were cut short by LiveKit Inference credit
quotas (429 "MaxGatewayCredits" for LLM, then for realtime/sts).

| Mode | Config kept | On page | Heard | n |
|---|---|---|---|---|
| Pipeline (Flux → Gemma 4 → Cartesia) | before | 1.87 | 2.75 | 16 |
| Pipeline | Flux `eager_eot_threshold` 0.3 + preemptive `max_retries` 6 | **1.72** (after turn end 0.68 → 0.27) | **2.38** | 20 |
| Duplex (GPT-Live) | before (100 ms input chunks) | 1.50 | 2.16 | 16 |
| Duplex | 20 ms input chunks | **1.43** | **1.92** | 16 |
| Gemini 3.8 Live | Gemini's default turn detection (semantic VAD), voice Leda | **1.35** | **1.96** | 12–13 |

Notes:
- Pipeline: the early end-of-turn starts Gemma + Cartesia ~0.5 s sooner; Mia still speaks only
  once the turn is confirmed. Costs ~40% more LLM requests (discarded drafts).
- Duplex: the old number was wrong (state events fire late); now measured on audio inside the
  agent. ~1.2–1.5 s is GPT-Live deciding to reply; no tuning knobs exist.
- Gemini: LiveKit's own turn detector doesn't work with it via Inference (Mia never replies),
  so Gemini decides turns. Shorter silence settings were faster but cut people off. Measured
  with a local VAD for the end of speech.
- Not yet tested: face on for any mode, real human voice, noise cancellation off.

## 2026-12-01 — own API keys (Google, Deepgram, Cartesia), face off, synthetic voice

| Mode | Config | On page (median) | Heard (median) | n |
|---|---|---|---|---|
| Gemini 3.8 Live (Google API, v1beta) | Gemini's own turn detection | **1.19 s** | **1.95 s** | 6 |
| Gemini 3.8 Live | LiveKit turn detector (Gemini's disabled) | 2.06 s | 2.84 s | 5 |
| Cascade: Deepgram Flux → **Gemini 3.5 Flash-Lite** (stand-in) → Cartesia | eager EOT 0.3 | 1.57 s | 2.41 s | 5 |

- Gemma 4 (31B and 26B) on Google's API returned 503/504 "high demand" on every try, so the
  cascade was measured with `CASCADE_LLM=gemini-3.5-flash-lite` (first token 0.5–0.8 s).
- Cascade breakdown: end-of-turn 1.2–1.6 s (synthetic voice), after turn end 0.01–0.39 s,
  Cartesia direct 0.14 s (vs ~0.22 s via Inference).
- GPT-Live duplex only exists via LiveKit Inference (no OpenAI-plugin version), so it waits for
  the Inference credit.

### GPT-Live duplex on the user's own OpenAI key (2026-12-01)

`modes/duplex.py` now uses LiveKit's core `GPTLiveModel` straight to OpenAI when
OPENAI_API_KEY is set (LiveKit Inference otherwise). Face off, synthetic voice, 20 ms chunks:

| On page (median) | Heard (median) | n |
|---|---|---|
| **1.26 s** (1.07–1.43) | **1.97 s** (1.78–2.11) | 6 |

Conversation was coherent. All three modes now run without LiveKit Inference credit.
