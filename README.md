# jarvis

A personal AI orchestration console — phased build.

## Status: Phase 1 (frontend shell)

Current: static HUD-style dashboard (`frontend/index.html`), self-contained
(fonts embedded as data URIs, no external requests). Shows illustrative
data only — no live agent, email, calendar, revenue, or ad data is wired up.

## Phases

1. **Frontend shell** (current) — the console UI, presence orb, layout.
2. **Orchestrator + sub-agents** — text-based, using Claude + MCP (Gmail/Calendar
   already available; RevenueCat/Meta Ads pending real accounts) and a daily
   scheduled briefing.
3. **Voice layer** — Whisper Flow (speech-to-text) in, ElevenLabs/Cartesia
   (text-to-speech) out.
4. **Real integrations** — wire RevenueCat, Meta Ads, and browser control
   once accounts/credentials exist.

## Structure

```
frontend/
  index.html   # self-contained console UI (open directly in a browser)
```
