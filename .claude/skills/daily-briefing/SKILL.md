---
name: daily-briefing
description: Runs the Jarvis daily briefing — dispatches email-brief and calendar-brief sub-agents in parallel, composes a short summary, and saves it under briefings/. Use when the user asks for their daily briefing or asks "what's up today".
---

Run the daily briefing:

1. Dispatch two sub-agents in parallel, in the same message:
   - `email-brief` — real Gmail summary, read-only
   - `calendar-brief` — real Calendar summary, read-only
2. Wait for both to finish, then compose a single briefing combining their
   output under two headers: `## Email` and `## Calendar`. Keep it terse —
   this is meant to be read in under a minute, not a report.
3. Save the composed briefing to `briefings/YYYY-MM-DD.md` (use today's
   actual date). This directory is gitignored — briefings must never be
   committed, since they contain real personal data and this repo is
   public.
4. Show the composed briefing to the user directly in the response too,
   don't just write the file silently.

If either sub-agent fails or comes back empty, say so plainly in the
briefing rather than omitting that section.
