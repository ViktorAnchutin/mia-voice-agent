# Dating onboarding voice agent (prototype)

A LiveKit voice agent ("Mia") that onboards a new dating-app user through a short
Kvale-style semi-structured interview (briefing → open themes with follow-up, specifying
and interpreting questions → debrief) (conversation only for now; the transcript is logged).

**Voice:** OpenAI **GPT-Live** (full-duplex speech-to-speech) through LiveKit Inference:
it listens while it talks, backchannels, and handles turn-taking itself. Set
`VOICE_MODE=realtime` (gpt-realtime-2.1, turn-based) or `VOICE_MODE=pipeline`
(Deepgram Flux -> gpt-5.4-mini -> Cartesia Sonic-3, with preemptive generation) to compare.

Everything goes through LiveKit Inference, so the only credentials needed are your
LiveKit Cloud project's.

## What it asks about
- Basics: first name, age (18+), gender, who they want to meet, city, relationship goal
- Optional: occupation, education, height, kids (have/want), drinking, smoking,
  religion, politics, preferred age range, max distance
- Qualitative: interests, values, ideal weekend, what they want in a partner,
  dealbreakers

The transcript is logged live and in full when the session ends (`lk agent logs`).

## Run
```bash
lk cloud auth                      # once: link your LiveKit Cloud project
lk app env -w -d .env.local        # write LIVEKIT_URL / API key / secret
uv run agent.py download-files     # once: turn-detector model files
uv run agent.py console            # talk to it in your terminal
uv run agent.py dev                # or connect it to your cloud project
lk agent create                    # deploy to LiveKit Cloud (later: lk agent deploy)
```

Test the deployed agent from the Agent Console in the LiveKit Cloud dashboard
(Agents → dating-onboarding). Logs: `lk agent logs`.


## Test page (voice mode switch)
`server.py` + `web/index.html`: pick duplex / realtime / pipeline, connect, talk; the
mode is sent to the agent as dispatch metadata. Live transcript shows on the page.

- Local: `uv run server.py` → http://localhost:8000
- Hosted: fly.io (`Dockerfile.web`). Copy `fly.toml.example` to `fly.toml`, set your app
  name, then `fly deploy --ha=false`. Anyone with the link can start calls billed to the
  LiveKit project, so keep the URL private.
