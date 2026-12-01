# Knowledge Dose — Secrets Guide

**Names only. No values anywhere — not in this file, not in code, not in
logs, not in chat.** All secrets live in GitHub → repo Settings → Secrets
and variables → Actions. Scripts read them only from environment variables.

## Already in the repo (7) — reuse, do NOT create duplicates

| Secret | What it is | Where it came from |
|---|---|---|
| `META_SYSTEM_USER_TOKEN` | System-user token (expiry "Never"), Meta app "Knowledge Dose" | Meta Business Settings → System Users → KDPublisher → Generate token |
| `META_APP_ID` | `2155747168647363` | Meta Developer app "Knowledge Dose" |
| `META_BUSINESS_PORTFOLIO_ID` | `1788831438873850` | Business Portfolio "Knowledge Dose" |
| `YOUTUBE_CLIENT_ID` | OAuth client "Knowledge Dose Automation" (Desktop app) | Google Cloud project "Knowledge Dose" → APIs & Services → Credentials |
| `YOUTUBE_CLIENT_SECRET` | Same OAuth client | Same as above |
| `YOUTUBE_REFRESH_TOKEN` | Refresh token for the Knowledge Dose brand account (channel UCop-jiJlsJ4hf4qY-mHhy8Q) | OAuth flow via `video/scripts/yt_auth_local.py` (local only) |
| `YOUTUBE_CHANNEL_ID` | `UCop-jiJlsJ4hf4qY-mHhy8Q` | YouTube channel @KnowledgeDoseOfficial |

How the Meta token is used: the pipeline never stores a Page token — at
runtime it fetches one via `GET /v27.0/1403609802846808?fields=access_token`
with the system token, and resolves the Instagram user id from the Page's
`instagram_business_account` field. Same pattern as `scripts/ig_publish.py`.

## To create (3) — needed / recommended

| Secret | Needed for | How to get it | Status (1 Dec 2026) |
|---|---|---|---|
| `GEMINI_API_KEY` | Script drafts (`gen_scripts.py`) + per-video metadata (`gen_meta.py`); Groq is the backup | Google AI Studio (aistudio.google.com) → Get API key → Create (free tier) | **Being created** — AI Studio onboarding (18+ / professional use) confirmed |
| `GROQ_API_KEY` | Backup script generator + QC judge when Gemini fails | Groq Console (console.groq.com) → API Keys → Create (free tier) | **Being created** — Google sign-in failed ("email does not belong to any organizations"); trying "Continue with email" |
| `PIXABAY_API_KEY` | Image fallback (Wikimedia is primary; Pixabay is second fallback) | Pixabay (pixabay.com/api/docs) → sign in → API key (free) | **Being created** — sign-in in progress |

## Do NOT create (2) — optional, blocked

| Secret | Why not |
|---|---|
| `GOOGLE_TTS_API_KEY` | **Skip.** The Cloud Text-to-Speech API page asked for a billing account, and the whole system must stay free (no card, no billing). The pipeline does not need it: Kokoro (offline, primary) + edge-tts (free) cover TTS; Google TTS is only an optional backup in the chain. If a key ever exists, the code picks it up automatically — nothing to change. |
| `PEXELS_API_KEY` | **Cannot create right now.** Pexels itself paused new API key issuance ("New API key issuance is currently paused", Get Started disabled). Wikimedia (primary) + Pixabay cover images meanwhile. Retry later; if a key ever exists, the code picks it up automatically. |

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
