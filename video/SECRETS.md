# Knowledge Dose — Secrets Guide

**Names only. No values anywhere — not in this file, not in code, not in
logs, not in chat.** All secrets live in GitHub → repo Settings → Secrets
and variables → Actions. Scripts read them only from environment variables.

## Already in the repo (8) — reuse, do NOT create duplicates

| Secret | What it is | Where it came from |
|---|---|---|
| `META_SYSTEM_USER_TOKEN` | System-user token (expiry "Never"), Meta app "Knowledge Dose" | Meta Business Settings → System Users → KDPublisher → Generate token |
| `META_APP_ID` | `2155747168647363` | Meta Developer app "Knowledge Dose" |
| `META_BUSINESS_PORTFOLIO_ID` | `1788831438873850` | Business Portfolio "Knowledge Dose" |
| `YOUTUBE_CLIENT_ID` | OAuth client "Knowledge Dose Automation" (Desktop app) | Google Cloud project "Knowledge Dose" → APIs & Services → Credentials |
| `YOUTUBE_CLIENT_SECRET` | Same OAuth client | Same as above |
| `YOUTUBE_REFRESH_TOKEN` | Refresh token for the Knowledge Dose brand account (channel UCop-jiJlsJ4hf4qY-mHhy8Q) | OAuth flow via `video/scripts/yt_auth_local.py` (local only) |
| `YOUTUBE_CHANNEL_ID` | `UCop-jiJlsJ4hf4qY-mHhy8Q` | YouTube channel @KnowledgeDoseOfficial |
| `GEMINI_API_KEY` | Script drafts (`gen_scripts.py`) + per-video metadata (`gen_meta.py`) | Google AI Studio (aistudio.google.com) → Create API key, project "Knowledge Dose" (knowledge-dose-516410) — created 1 Dec 2026 |

How the Meta token is used: the pipeline never stores a Page token — at
runtime it fetches one via `GET /v27.0/1403609802846808?fields=access_token`
with the system token, and resolves the Instagram user id from the Page's
`instagram_business_account` field. Same pattern as `scripts/ig_publish.py`.

## Autonomous cycle — NO new secrets needed

The lifetime autonomous system (research, selection, verification,
analytics, daily report) uses **only free sources + the 8 secrets
above**. Research sources (Google News RSS, Wikipedia trending) need no
key; YouTube search reuses the existing `YOUTUBE_*` secrets; FB/IG
insights reuse `META_SYSTEM_USER_TOKEN`. Do NOT create a secret for the
autonomous cycle.

## Blocked / skipped — do NOT create (final, 1 Dec 2026)

| Secret | Status |
|---|---|
| `GROQ_API_KEY` | **BLOCKED.** Google sign-in failed ("email does not belong to any organizations"), then the email-link sign-in failed `signup_blocked` — no Groq account exists for this email. Groq is only backup + QC; Gemini primary covers it. Do not retry unless Groq changes its signup. |
| `PIXABAY_API_KEY` | **BLOCKED.** Pixabay login serves a Cloudflare bot wall to this browser/network (Google step completed after the user's phone tap 74, Pixabay still stayed logged out). Retry later from another network or the user's own device. Wikimedia (primary) covers images meanwhile. |
| `GOOGLE_TTS_API_KEY` | **SKIPPED.** Cloud Text-to-Speech asked for a billing account; the whole system must stay free (no card, no billing). Kokoro (offline, primary) + edge-tts (free) cover TTS. If a key ever exists, the code picks it up automatically — nothing to change. |
| `PEXELS_API_KEY` | **BLOCKED by Pexels.** "New API key issuance is currently paused" (Get Started disabled). Wikimedia (primary) + Pixabay cover images meanwhile. Retry later; if a key ever exists, the code picks it up automatically. |

## Optional later — Threads / Telegram (not configured)

Knowledge Dose has **no Threads account and no Telegram channel/bot yet**.
Do not create these secrets until those accounts exist; the pipeline skips
both platforms when they are absent, and preflight doesn't check them.

| Secret | For |
|---|---|
| `THREADS_USER_ID`, `THREADS_ACCESS_TOKEN` | Threads text posts (graph.threads.net v1.0; token ~60 days, refresh manually) |
| `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | Telegram video posts (Bot API `sendVideo`) |

## Notes

- **Free-only rule:** no billing, no payment method, no paid tier anywhere.
  Every key above is on a free tier. If any service ever asks for a card,
  stop and skip it — the pipeline is built to work without it.
- **Rotation:** if a key leaks or stops working, regenerate it at the source
  and update the one GitHub Secret — no code change needed.
- **YouTube refresh token:** if it ever goes `invalid_grant`, re-run
  `video/scripts/yt_auth_local.py` locally (never paste the token anywhere)
  and update `YOUTUBE_REFRESH_TOKEN`.
- **Meta system-user token:** "Never" expiry, but it still invalidates on
  password change, loss of Page role, app removal or permission revocation.
  The weekly token-health check (`.github/workflows/token-health.yml`,
  Mondays 09:00 IST) watches it.
