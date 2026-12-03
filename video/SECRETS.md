# Knowledge Dose — Secrets Guide

**Names only. No values anywhere — not in this file, not in code, not in
logs, not in chat.** All secrets live in GitHub → repo Settings → Secrets
and variables → Actions. Scripts read them only from environment variables.

## Already in the repo (10) — reuse, do NOT create duplicates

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
| `FACTCHECK_API_KEY` | Google Fact Check Tools API — optional signal in `verify.py` (see below) | Google Cloud project "Knowledge Dose" → APIs & Services → Credentials, restricted to the Fact Check Tools API only — created 3 Dec 2026 |

## Optional free add-ons (added 3 Dec 2026) — pipeline works without them

Every one of these is **optional and degrades gracefully**: without the
key the feature is skipped and the pipeline falls back to what it already
had. All free tier, no billing, no card.

| Secret | What it does | Free limit (KD needs) | Without it |
|---|---|---|---|
| `OPENROUTER_API_KEY` | Free-model LLM fallback in `gen_scripts.py` + `gen_meta.py` (tried only after Gemini fails; Groq is blocked). Model via env `OPENROUTER_MODEL`, default `"openrouter/free"`. Hard cap 20 calls/day via counter file `video/openrouter_usage.json`. | 50 req/day (KD ~4–6/day) | Deterministic fallback scripts/metadata, as before |
| `FACTCHECK_API_KEY` | Google Fact Check Tools API (`factchecktools.googleapis.com/v1alpha1/claims:search`) — if a reputable checker rates the topic's core claim false/misleading, a 0.15 `factcheck_penalty` is recorded separately in `verification_notes` + the DB. `accuracy_confidence` is NEVER lowered and the signal **never hard-rejects** (the 0.7 floor runs on the original accuracy); medical safety rules unchanged. | 10,000 queries/day (KD ~2–4/day) | Check skipped silently (note in verification_notes) |
| `CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN` | Cloudflare Workers AI images (`@cf/black-forest-labs/flux-1-schnell`) as an image source in `stock_media.py` — after Openverse, before Pollinations. **Both must be set** or the source is skipped. | ~50–200 images/day (KD 10/day) | Source skipped; Wikimedia → Openverse → Pollinations still run |
| `HEALTHCHECKS_RESEARCH_URL` + `HEALTHCHECKS_DAILY_URL` | Healthchecks.io ping URLs (`scripts/healthchecks.py`) — dead-man's switch for the nightly research job and the daily-video job: `/start` at job start, plain ping on success, `/fail` on failure. The URL is read at runtime and is **never printed or logged**. Free account, no card; checks created 3 Dec 2026 ("KD nightly research" 1-day/2h grace, "KD daily video" 1-day/4h grace, email alerts to the brand Gmail). | Free Hobbyist: 20 checks (KD 2) | No pings — jobs run exactly as before, silently |
| *(no secret)* | **Openverse** images (`api.openverse.org/v1/images/`, `license_type=commercial`) + CC0 audio (`/v1/audio/`, `license=cc0`) — images run after Wikimedia, before Pollinations; audio is the last-resort music fallback. | ~200 req/day anonymous (KD ~20/day) | N/A — no key needed, always on |
| *(no secret)* | **Free B-roll** — Wikimedia Commons video + Internet Archive clips, mixed with photos for facts/history topics (clip max 6 s, audio muted). | No key, no quota | N/A — always on |

**Where to get them:** OpenRouter — openrouter.ai → Keys (no card for
free models). Fact Check — Google Cloud console → same project
"Knowledge Dose" → enable "Fact Check Tools API" → Credentials → API key
restricted to that API only. Cloudflare — dash.cloudflare.com → Account
ID (right sidebar) + My Profile → API Tokens → Create Token (Workers AI
template or "Edit Cloudflare Workers" + Account:Read). Add each as a
GitHub Secret; the `daily-video.yml` Build step already passes them
through — no workflow change needed.

**Thumbnails:** `rembg` (in `video/requirements.txt`) + the u2net model
(~170 MB, cached in Actions via `actions/cache@v4` on `~/.u2net`) power
the 1280×720 thumbnail in `video/scripts/thumbnail.py`. No secret needed.
If rembg is ever unavailable, the plain-photo fallback thumbnail is used
— the build never blocks on it.

How the Meta token is used: the pipeline never stores a Page token — at
runtime it fetches one via `GET /v27.0/1403609802846808?fields=access_token`
with the system token, and resolves the Instagram user id from the Page's
`instagram_business_account` field. Same pattern as `scripts/ig_publish.py`.

## Autonomous cycle — NO new secrets needed

The lifetime autonomous system (research, selection, verification,
analytics, daily report) uses **only free sources + the 10 secrets
above**. Research sources (Google News RSS, Wikipedia trending) need no
key; YouTube search reuses the existing `YOUTUBE_*` secrets; FB/IG
insights reuse `META_SYSTEM_USER_TOKEN`. The optional add-ons in the
section above are enhancements, not requirements — the cycle runs
without them.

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
