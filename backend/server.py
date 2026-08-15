"""
Jarvis voice backend.

Bridges the browser mic to three services per turn:
  1. OpenAI Whisper   -> speech-to-text
  2. Anthropic Claude -> the actual reply, grounded in context/*.md
  3. ElevenLabs        -> text-to-speech

Protocol over the /ws/voice websocket:
  client -> server: one binary message per utterance (a complete audio blob)
  server -> client: JSON messages {"type": "transcript"|"reply"|"error", ...}
                     followed by a binary MP3 message for the spoken reply
"""

import os
import io
import json
import pathlib

from dotenv import load_dotenv
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse, JSONResponse
from starlette.websockets import WebSocketState
import httpx
import openai
import anthropic

BASE_DIR = pathlib.Path(__file__).resolve().parent.parent
load_dotenv(BASE_DIR / "backend" / ".env")

OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "")
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "")
ELEVENLABS_API_KEY = os.getenv("ELEVENLABS_API_KEY", "")
ELEVENLABS_VOICE_ID = os.getenv("ELEVENLABS_VOICE_ID", "21m00Tcm4TlvDq8ikWAM")

openai_client = openai.OpenAI(api_key=OPENAI_API_KEY) if OPENAI_API_KEY else None
anthropic_client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY) if ANTHROPIC_API_KEY else None

app = FastAPI()


def load_context() -> str:
    """Read context/about_me.md and context/faq.md if present; fall back to
    the .example templates so the assistant still has something to work
    with before the user has filled in real files."""
    parts = []
    for name in ("about_me.md", "faq.md"):
        real = BASE_DIR / "context" / name
        example = BASE_DIR / "context" / f"{name.rsplit('.', 1)[0]}.example.md"
        path = real if real.exists() else example
        if path.exists():
            parts.append(f"## {name}\n\n{path.read_text()}")
    return "\n\n".join(parts)


SYSTEM_PROMPT_TEMPLATE = """You are Jarvis, the user's personal voice assistant. \
Keep replies short and conversational -- this is spoken aloud, not read as text. \
Ground your answers in the context below when relevant; don't invent facts about \
the user that aren't in it.

CRITICAL: before replying, identify the language of ONLY the most recent user \
message below (ignore what language earlier turns were in -- people switch \
languages mid-conversation and each turn is judged independently). Reply in \
that exact language. If the latest message is in English, reply in English. \
Do not let earlier turns' language influence this choice.

{context}
"""

GREETING_SYSTEM_PROMPT = """You are Jarvis, the user's personal voice assistant. \
A session just started -- greet them warmly in one short sentence, using their \
first name from the context below if you know it (e.g. "Welcome back, Abdul."). \
Optionally mention one relevant thing from context (like what's next on their \
schedule) only if it's natural and brief. Do not ask a question. Reply in \
English unless the context strongly implies another language.

{context}
"""


@app.get("/")
def index():
    return FileResponse(BASE_DIR / "frontend" / "index.html")


@app.get("/api/status")
def status():
    return JSONResponse({
        "whisper_configured": bool(OPENAI_API_KEY),
        "claude_configured": bool(ANTHROPIC_API_KEY),
        "elevenlabs_configured": bool(ELEVENLABS_API_KEY),
    })


async def transcribe(audio_bytes: bytes) -> str:
    if not openai_client:
        raise RuntimeError("OPENAI_API_KEY is not set — add it to backend/.env")
    buf = io.BytesIO(audio_bytes)
    buf.name = "utterance.webm"
    result = openai_client.audio.transcriptions.create(model="gpt-4o-transcribe", file=buf)
    return result.text.strip()


async def ask_claude(history: list[dict], context: str) -> str:
    if not anthropic_client:
        raise RuntimeError("ANTHROPIC_API_KEY is not set — add it to backend/.env")
    resp = anthropic_client.messages.create(
        model="claude-sonnet-5",
        max_tokens=400,
        system=SYSTEM_PROMPT_TEMPLATE.format(context=context or "(no context files yet)"),
        messages=history,
    )
    return "".join(block.text for block in resp.content if block.type == "text").strip()


async def generate_greeting(context: str) -> str:
    """A one-off Claude call for the session-open greeting. Deliberately not
    appended to the real conversation history -- the Anthropic API requires
    the first message in `messages` to be from the user, so a standalone
    assistant-only greeting can't be spliced into that list without breaking
    the next real turn."""
    if not anthropic_client:
        raise RuntimeError("ANTHROPIC_API_KEY is not set — add it to backend/.env")
    resp = anthropic_client.messages.create(
        model="claude-sonnet-5",
        max_tokens=80,
        system=GREETING_SYSTEM_PROMPT.format(context=context or "(no context files yet)"),
        messages=[{"role": "user", "content": "(session started -- greet me)"}],
    )
    return "".join(block.text for block in resp.content if block.type == "text").strip()


async def synthesize(text: str) -> bytes:
    if not ELEVENLABS_API_KEY:
        raise RuntimeError("ELEVENLABS_API_KEY is not set — add it to backend/.env")
    url = f"https://api.elevenlabs.io/v1/text-to-speech/{ELEVENLABS_VOICE_ID}"
    headers = {"xi-api-key": ELEVENLABS_API_KEY, "Content-Type": "application/json"}
    payload = {"text": text, "model_id": "eleven_multilingual_v2"}
    async with httpx.AsyncClient(timeout=30.0) as client:
        resp = await client.post(url, headers=headers, json=payload)
        resp.raise_for_status()
        return resp.content


async def speak_reply(ws: WebSocket, reply: str) -> None:
    """Send a text reply plus its synthesized audio, both guarded against a
    client that's already gone (avoids the 'send after close' RuntimeError
    when the browser tab closes/refreshes mid-turn)."""
    if ws.client_state != WebSocketState.CONNECTED:
        return
    await ws.send_json({"type": "reply", "text": reply})
    try:
        audio = await synthesize(reply)
    except Exception as exc:
        if ws.client_state == WebSocketState.CONNECTED:
            await ws.send_json({"type": "error", "stage": "tts", "message": str(exc)})
        return
    if ws.client_state == WebSocketState.CONNECTED:
        await ws.send_bytes(audio)


@app.websocket("/ws/voice")
async def voice_ws(ws: WebSocket):
    await ws.accept()
    history: list[dict] = []
    context = load_context()

    try:
        while True:
            msg = await ws.receive()
            if msg.get("type") == "websocket.disconnect":
                break

            if msg.get("text") is not None:
                try:
                    control = json.loads(msg["text"])
                except ValueError:
                    continue
                if control.get("type") == "greet":
                    try:
                        greeting = await generate_greeting(context)
                    except Exception as exc:
                        await ws.send_json({"type": "error", "stage": "llm", "message": str(exc)})
                        continue
                    await speak_reply(ws, greeting)
                continue

            audio_bytes = msg.get("bytes")
            if audio_bytes is None:
                continue

            try:
                transcript = await transcribe(audio_bytes)
            except Exception as exc:
                await ws.send_json({"type": "error", "stage": "stt", "message": str(exc)})
                continue

            if not transcript:
                await ws.send_json({"type": "error", "stage": "stt", "message": "Heard nothing usable."})
                continue

            await ws.send_json({"type": "transcript", "text": transcript})
            history.append({"role": "user", "content": transcript})

            try:
                reply = await ask_claude(history, context)
            except Exception as exc:
                await ws.send_json({"type": "error", "stage": "llm", "message": str(exc)})
                continue

            history.append({"role": "assistant", "content": reply})
            await speak_reply(ws, reply)

    except WebSocketDisconnect:
        pass
