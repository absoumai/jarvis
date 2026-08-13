# Jarvis backend (voice layer)

Bridges the console's mic button to Whisper (speech-to-text), Claude (the
reply), and ElevenLabs (text-to-speech).

## Setup

```bash
cd backend
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp .env.example .env
# then edit .env and fill in OPENAI_API_KEY, ANTHROPIC_API_KEY, ELEVENLABS_API_KEY
```

## Run

```bash
.venv/bin/uvicorn server:app --reload --port 8731
```

Open http://127.0.0.1:8731 — this serves the console UI directly and wires
up the mic button. Without `.env` filled in, voice will connect fine but
each stage will report a clear error (e.g. "OPENAI_API_KEY is not set")
instead of hanging.

## How a turn works

1. Click **LISTEN**, speak, click **STOP** — the browser records one
   utterance and sends it over `/ws/voice` as a single audio blob.
2. Server transcribes it with Whisper, sends the transcript back
   immediately (`{"type": "transcript", ...}`).
3. Server sends the conversation so far to Claude, along with
   `context/about_me.md` and `context/faq.md` as system context.
4. Server sends Claude's reply back as text (`{"type": "reply", ...}`),
   then synthesizes it with ElevenLabs and streams the MP3 back as a
   binary websocket message. The browser plays it automatically.

Conversation history is in-memory per connection only — nothing is
persisted across reconnects yet.
