# Interview planner + talker: implementation spec

Source designs:
- The team's framework doc "Empathetic Interview Agent: Kvale-Style Framework" (summarised in section 1).
- The research page `reports/planner-talker-voice.html`, with the full report in `reports/Planner talker voice agents.md`.

This file is the contract that the shared core and each pipeline integration are built against.

## 1. The framework

Two roles:

- **Planner:** decides what each turn should do.
- **Talker (Mia):** says it.

### Session arc

`briefing` → `warmup` → `themes` → `debrief`.

- **Themes** are the hidden guide, worked through in whatever order the conversation allows:
  - A: getting to know you (first name, what they do, day to day)
  - B: basics (age 18+, gender, who they want to meet, city)
  - C: life and personality
  - D: what they're looking for (goal, partner, age range, distance, dealbreakers)
  - E: optional quick round (height, education, kids, drinking, smoking, religion, politics)
- **Required before debrief:** first name, age, gender, who they want to meet, city, relationship goal.
- **Under 18:** kindly explain and end the call.

### Move (planner output each turn)

| Field | Values |
|---|---|
| `mode` | `interview` \| `close` |
| `phase` | `briefing` \| `warmup` \| `themes` \| `debrief` |
| `theme` | theme id (A–E) or `stay` |
| `goal` | plain words; never field names |
| `question_type` | one of the nine question types below |
| `anchor_candidates` | 0–3 short phrases taken verbatim from the user (the talker picks or ignores) |
| `acknowledge` | `{focus: str, type: "simple" \| "complex"}` |
| `depth` | `light` \| `medium` \| `deep` |
| `ask_permission` | bool |
| `transition` | `none` \| `bridge` \| `explicit` |
| `rationale` | one sentence; logged only, never sent to the talker |

### The nine question types

| Type | When to use |
|---|---|
| `introducing` | open a theme |
| `follow_up` | continue in the user's own words |
| `probing` | go deeper without naming a direction |
| `specifying` | ask for one concrete instance |
| `direct` | ask for a needed fact plainly, late in a theme |
| `indirect` | ask about others to reveal the user's view |
| `structuring` | close a theme and move on |
| `silence` | reflect only, no question |
| `interpreting` | check meaning back |

Laddering is a sequence of `follow_up` + `interpreting` moves, not a separate type.

### Planner state

Kept by our code and fed back to the planner each run. The talker never sees it.

```json
{"phase": "themes", "rapport": "low|medium|high",
 "coverage": {"covered": [], "in_progress": {"C": "has a story; meaning not confirmed"}, "open": [],
              "tensions": [], "declined": [], "facts": {"first_name": "...", "age": null}},
 "recent_moves": [{"type": "introducing", "theme": "C"}],
 "turn": 7}
```

### Planner rules

1. **Stay by default.** Change theme only when it has a concrete story and its meaning is clear, or the user is done.
2. **Emotion before coverage.** Pick `silence` or a `follow_up` on the feeling.
3. **Specific before moving on.** Each theme gets at least one `specifying` move and closes with `interpreting`.
4. **Direct questions come late.** Never two in a row.
5. **Vary the shape.** No type three times in a row (`follow_up` excepted). Schedule `silence` turns.
6. **Depth follows rapport.** `deep` only once rapport is established. Sensitive themes (kids, religion, politics, past relationships) need `ask_permission`.
7. **Respect a no.** Never return to a declined topic.
8. **Close in time.** Move to debrief when the core themes are covered, or on fatigue (a run of very short replies).

### Talker rules

Hard rules. These are checked automatically, and a violation is logged.

1. At most one question per reply.
2. Acknowledge before asking.
3. Never judge a preference.
4. No unsolicited advice.
5. No form language: no "next question", scales, option lists or progress counts.
6. Short: 1–3 sentences, spoken style.
7. Never claim to be human.
8. Never mention the planner, phases, themes, moves, fields or what is left to cover.

**One override:** if the user's newest words are emotional and the move doesn't account for them, the talker may make the move *gentler* (reflect only, or stay on the current thread). It must never change topic or go deeper on its own.

**Anchor and acknowledgement belong to the talker.** It must anchor on and acknowledge the user's latest words. Use a planner anchor candidate only if it still fits.

### Talker prompt layers

1. Base: persona, voice, hard rules. Fixed.
2. Phase snippet.
3. Question-type snippet.
4. Move block, rendered as plain instructions.

## 2. Architecture decisions (from the research)

- **The talker never waits for the planner on ordinary turns.**
  - The planner runs async in-process (`asyncio` tasks) after each committed exchange.
  - It also runs speculatively during the user's answer, on interim transcripts: at a pause, or every ~35 new words, debounced.
  - The latest finished move wins. Older in-flight runs whose results arrive late are dropped.
- **Snapshot.** The talker reads the latest finished move at the moment a reply starts. Never swap it mid-reply.
- **Blocking (cascade only).** When the stored state predicts a phase change (`transition != none`, or `ask_permission`, or a phase change pending), the cascade may wait up to `PLANNER_BLOCK_TIMEOUT` (default 1.5 s) for a fresh move. Meanwhile a short bridge line plays.
- **Planner model.**
  - Gemini through `google-genai` with `GEMINI_API_KEY`, JSON output (`response_mime_type="application/json"` + schema).
  - Model `PLANNER_MODEL`, default `gemini-3.5-flash-lite`.
  - Timeout `PLANNER_TIMEOUT`, default 4 s.
  - On error or timeout, keep the previous move. Never crash the call.
- **Planner prompt caching.** Stable instructions first, then the transcript, then the previous state and "decide the next move" last.
- **Switch.** `PLANNER` env, overridable per call by dispatch metadata `{"planner": "off|shadow|on"}`.
  - **Default `off`:** today's behaviour, unchanged, using the single prompt in `agent.py`.
  - **`shadow`:** the planner runs and logs moves (`logger` name `onboarding.planner`, one JSON line per move), but nothing is injected.
  - **`on`:** inject.
- **Session log.** At shutdown, log the move history and final state as JSON (for building the frozen eval set later).

## 3. Code layout and ownership

All new shared code lives in the package `interview/`. The shared core owns these files:

- **`interview/framework.py`:** constants and prompt text.
  - `THEMES`, `QUESTION_TYPES`, `PHASES`, `TALKER_BASE`, `PHASE_SNIPPETS`, `TYPE_SNIPPETS`
  - `startup_prompt()`: base + every phase and type snippet, for speech-to-speech models whose instructions are fixed at start
  - `render_move(move, compact=False)`: the move as plain instructions. `compact=True` gives a short ≤100-token form that names snippets, for GPT-Live `append_thinking`.
- **`interview/state.py`:** `Move` and `PlannerState` dataclasses (or TypedDicts) with JSON (de)serialisation, validation and defaults. Also `initial_state()` and `opening_move()` (briefing).
- **`interview/planner.py`:** `Planner`, with `async plan(transcript, state, partial_user_text=None) -> (Move, PlannerState)`. Holds the planner system prompt, which embeds the planner rules, the nine types and the themes.
- **`interview/runner.py`:** `PlannerRunner`.
  - Owns the transcript (list of `(role, text)`), the current state, the latest move and the move log.
  - Methods:
    - `on_user_partial(text)`: debounced speculative run
    - `on_user_final(text)`
    - `on_agent_final(text)`: triggers the post-reply run
    - `latest_move()`
    - `await fresh_move(timeout)`
    - `should_block()`
    - `subscribers`: callbacks fired with each new move
    - `aclose()`
  - It is pure Python with no LiveKit imports, so it is testable offline.
  - Provide `attach_to_session(session, runner)` in `interview/livekit_glue.py`. It wires the LiveKit `AgentSession` events (`user_input_transcribed` with `is_final` False/True, `conversation_item_added` for assistant messages) to the runner.
- **`interview/rules.py`:**
  - `check_reply(text, last_user_text) -> list[str]`, returning violations: more than one `?`, planner vocabulary leakage, length.
  - `leak_terms`.
- **`interview/__init__.py`:** `planner_mode_for(meta) -> "off" | "shadow" | "on"`.
- **`agent.py` wiring (core owns it):**
  - If the planner mode is not off, create a `PlannerRunner`, attach it, and call `MODES[mode].attach_planner(session, agent, runner, planner_mode)` when the mode module defines it.
  - Seed the runner with Mia's greeting, then log the move history at shutdown.
  - When off, everything behaves exactly as now.
- **`tests/test_interview_*.py`:** offline tests with pytest. Mock the planner LLM. Add pytest as a dev dependency with `uv add --dev pytest` if it is missing.

Pipeline integrations own only their files:

- **Cascade:** `modes/pipeline.py`, `interview/talker_cascade.py` and `tests/test_cascade_*.py`.
- **GPT-Live:** `modes/duplex.py`, `interview/talker_gptlive.py` and `tests/test_gptlive_*.py`.

Each pipeline defines `attach_planner(session, agent, runner, planner_mode)` in its mode module. Gemini Live is out of scope for now.

## 4. Per-pipeline injection

- **Cascade (`interview/talker_cascade.py`):**
  - When `on`, the agent's instructions become `TALKER_BASE` plus all phase and type snippets. This is a stable system prompt, so it caches.
  - Override `llm_node` via an Agent subclass or hook. On each request, copy `chat_ctx`, add one system message with `render_move(snapshot)` *after* the last user message, and call the default `llm_node`.
    - LiveKit 1.9 sends a late system message as a positioned user-role note, so it lands at the end and keeps the cached prefix.
  - Never add the move to the persistent history.
  - Do not use `update_instructions` or `generate_reply(instructions=...)` per turn; both change the system prompt.
  - Preemptive generation starts on Flux's eager end-of-turn. Snapshot the move once per user turn (keyed by the user's turn) so the preemptive draft and the final reply use the same move.
  - Blocking: in `on_user_turn_completed`, if `runner.should_block()`, `session.say(bridge, add_to_chat_ctx=False)` and `await runner.fresh_move(PLANNER_BLOCK_TIMEOUT)`.
  - Rule check: log violations from the text output, and do not regenerate in v1.
- **GPT-Live (`interview/talker_gptlive.py`):**
  - Instructions are immutable after start, so when `on`, the session's startup instructions must be `startup_prompt()`. This is set where the `GPTLiveModel`/agent instructions are built.
  - For each new move from the runner, call `append_thinking(render_move(move, compact=True))`. Skip it if it's unchanged from the last one sent.
  - On a phase change, call `append_instructions(f"From now on: {PHASE_SNIPPETS[phase]}")` once per phase. If possible, send it while the user is speaking rather than while Mia is speaking (queue it until `agent_state != speaking`, with a timeout).
  - Use `append_commentary` for the permission ask before a sensitive theme and for the debrief opening.
  - Feed the runner from GPT-Live's interim user transcripts (`user_input_transcribed` with `is_final=False`) and its output transcript.
  - Never block. Log rule-check violations on Mia's output transcript.
  - Look up the LiveKit 1.9 API for reaching the `GPTLiveSession` from an `AgentSession` (read `modes/duplex.py` and the installed `livekit/agents/llm/_realtime/gpt_live.py`).

## 5. Constraints

- Never print `.env` values. Load keys with `set -a; . ./.env; set +a` when a live check is needed.
- Don't deploy, don't commit, don't push.
- Keep `PLANNER=off` behaviour byte-identical in effect.
- When testing by hand, use no-face mode.
