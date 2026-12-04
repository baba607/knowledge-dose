# Knowledge Dose — Video Pipeline (Lifetime Autonomous Content Cycle)

Daily 2 Hindi vertical videos (Shorts / Reels) — morning **08:00 IST** and
evening **19:00 IST**. Published to **YouTube Shorts, Facebook Page and
Instagram Reels**. Adapted from the sister channel's proven system (same
method, Knowledge Dose's own content, brand and accounts).

**This is an autonomous system, not a fixed calendar.** There is no
7-day calendar and no fixed topic list: every night the system researches
20–50 fresh topics, verifies them, picks tomorrow's 2 by score + rolling
category balance, drafts their scripts, builds the videos and publishes
them — then learns from the results and repeats forever. The 7-day
calendar (`content-calendar-dec-02-08-2026.md`) was only the first
preview; it is SUPERSEDED. The permanent source of truth is the topic
database (`topics_db.json`) + the rolling cycle below.

## Final syllabus (PERMANENTLY LOCKED — user, 1 Dec 2026)

| Category | Long-term share |
|---|---|
| Health & Medicine Awareness | 40% |
| Technology & AI | 25% |
| Daily Life & Practical Useful Information | 20% |
| Interesting Facts, Science, Myths & History | 15% |

These are LONG-TERM rolling targets (last 30 / last 60 / overall), not
per-week quotas. Under-represented categories get priority in selection;
trending may temporarily shift the balance, but the long-term balance
must be maintained. Never force topics to fit a fixed calendar, and
never change the syllabus without the user's word.

## The lifetime loop

```
DAILY SCHEDULER (GitHub Actions)
      ↓
research.py       TREND + EVERGREEN RESEARCH → 20-50 DISCOVERED topics
      ↓ (free sources only: Google News RSS, YouTube search, Wikipedia
      ↓  trending, Hacker News, Last30Days/Reddit via Arctic Shift,
      ↓  pytrends if present, evergreen fallback)
verify.py         SOURCE VERIFICATION + SAFETY GATE (see below)
      ↓
select_topics.py  DUPLICATE CHECK → CATEGORY BALANCE CHECK → SCORING
      ↓           → BEST 2 TOPICS → queue.json (tomorrow, 08:00 + 19:00)
gen_scripts.py    SCRIPT GENERATION (Gemini, Groq backup) + verify.py QC
      ↓           → hook scored (hook_score.py; weak hook = 1 redraft)
      ↓           → scripts into topics_db.json (SCRIPTED)
run.py            VOICE (Kokoro) → VISUALS (Wikimedia) → FFMPEG RENDER
      ↓           → SUBTITLES + BRANDING → FINAL QUALITY CHECK
publish_*         AUTOMATIC PUBLISHING (FB Page + IG Reels + YT Shorts)
      ↓
state.json + topics_db.json   PUBLISHED (+ platforms + date)
      ↓
analytics.py      ANALYTICS COLLECTION (weekly) → PERFORMANCE LEARNING
      ↓           → comment triage: repeated questions → new topics
      ↓           → scores + strategy.md updated
      └─────→ NEXT DAY RESEARCH → REPEAT FOREVER
```

## How it works (modules)

```
topics_db.json    permanent topic database (see ARCHITECTURE.md)
      → topic_db.py     lifecycle DISCOVERED → … → ARCHIVED, dedupe,
                        90-day cooldown, balance math (30/60/overall)
      → research.py     nightly discovery (see loop above)
      → verify.py       trusted-source allowlist + blocklist + disclaimer
      → select_topics.py scoring (accuracy first — see ARCHITECTURE.md)
      → gen_scripts.py  script drafts for the queued topics + QC
      → openrouter.py   OpenRouter free-model LLM fallback (after Gemini
                        / Groq fail; hard cap 20 calls/day)
      → run.py          preflight → queue topic (or evergreen fallback)
                        → build → vault → publish → state + topics_db
      → make_video.py   TTS → real photos (Ken Burns) + free B-roll clips
                        → karaoke captions → music → 1080×1920 MP4
      → thumbnail.py    1280×720 thumbnail (rembg cut-out, Devanagari
                        title) — set on YouTube after upload
      → vault.py        permanent GitHub Release "vault" (manifest
                        vault.json) + retry queue
      → publish_fb.py   Facebook Page video upload (Graph v27.0)
      → publish_ig.py   Instagram Reels via container + temp public URL
                        (deleted after publish)
      → publish_yt.py   YouTube Data API v3 upload (category 27 Education)
      → post_comment.py pinned question comment on each platform
      → analytics.py    weekly learning (see loop above)
      → daily_report.py the ONLY routine output (see below)
      → summary.py      run summary (posted / pending / quarantined)
```

- **TTS chain:** Kokoro offline (primary, voice `hm_omega`) → Google Cloud TTS
  (optional backup — key not created, see SECRETS.md) → Azure (optional) →
  edge-tts (free). Devanagari digits are converted to words before speaking.
- **Images:** Wikimedia Commons real photos first (Ken Burns slow zoom),
  then Openverse (no key, ~200 req/day) and Cloudflare Workers AI images
  (only when its two secrets are set), then Pollinations, then Pexels /
  Pixabay when their keys exist. No copied posts. Free B-roll clips
  (Wikimedia Commons video + Internet Archive, no key) are mixed in for
  facts/history topics — each clip max 6 s, audio muted.
- **Captions:** word-by-word karaoke (faster-whisper timing, script words only),
  with sentence-timing and legacy fallbacks.
- **Music:** CC0 tracks in `assets/music/` (see `assets/music.json`), rotated;
  Openverse CC0 audio is the last-resort fallback if every local track
  fails. **Thumbnails:** 1280×720 from a video frame — rembg subject
  cut-out on a dark card when it works, plain photo fallback otherwise,
  Devanagari title overlaid; set on YouTube after upload (non-blocking).
- **Fact Check:** Google Fact Check Tools API (optional key) — if a
  reputable checker rates the topic's core claim false/misleading, a
  0.15 `factcheck_penalty` is recorded separately (in
  `verification_notes` + the DB field) and the adjusted accuracy is
  shown for reporting. `accuracy_confidence` itself NEVER changes and
  the signal NEVER hard-rejects — the 0.7 floor always runs on the
  original accuracy; medical safety rules are unchanged.
- **Safety nets (never silently fail):** preflight liveness check (permission
  errors read as ALIVE, only OAuth 190 / invalid_grant = dead), same-day slot
  guard (pipeline day = 04:00 IST boundary; slot comes from the cron string,
  not the clock), duplicate guard (topic id + script fingerprint), test gate
  (unit tests run before any build), vault retry + quarantine after 3 failures,
  exit 1 on any platform failure.

### Instagram video host (temp release in a separate PUBLIC repo)

Instagram only fetches a video from a PUBLIC URL. The fallback order
in `run.py` (`_ig_fallback`, after the Facebook source URL fails) is:
fb-unpublished (Meta host) → **temp GitHub Release in the separate
PUBLIC repo `baba607/knowledge-dose-videos`** (via the
`VIDEO_HOST_TOKEN` secret, a fine-grained PAT with contents:write on
that repo only) → tmpfiles.org / catbox → temp release in this repo
(last resort — 404s while this repo is private). The temp release is
deleted right after Instagram fetches the video, so nothing stays
stored. The main repo stays **private** — code, topics and secrets
never leave it; only the already-published video file ever sits in
the public host repo, briefly. (2026-12-02: the same normalized file
failed 8/8 from tmpfiles.org with 2207085, then posted in 55 s from
a fast host — the host, not the file, was the problem.)

## Medical safety (health videos — non-negotiable)

- Trusted sources mandatory (WHO / MoHFW / ICMR / AIIMS / CDC / NIH / NHS /
  Mayo Clinic / MedlinePlus + `.gov` / `.gov.in` / `.edu` domains).
  healthline.com is NOT allowlisted.
- NO dose, NO self-medication advice, NO diagnosis, NO unsafe
  combinations, NO fake treatment claims, NO fear-based misinformation.
- Emergency topics must include verified emergency guidance (108/112 in
  India) or the topic is rejected.
- Every health script carries the disclaimer: "Ye jankari sirf awareness
  ke liye hai, ilaaj ke liye doctor se salah lein."
- Accuracy confidence < 0.7 → automatic rejection, whatever the category.
- Two-stage check (`verify.py`): at research/select time only pre-script
  checks are hard — a health topic with no source attached yet is
  deferred to script time, NOT rejected (otherwise the 40% health
  category could never ship, since RSS discovery almost never attaches
  a WHO URL); an attached untrusted source is still a hard reject. At
  script time the disclaimer and 108/112 are hard requirements, and a
  pass with no source URL is recorded honestly as "generated under
  trusted-sources-only prompt", never as a checked URL.

## Failover (automatic — see ARCHITECTURE.md for the full matrix)

| If this fails | The system does this instead |
|---|---|
| Topic research (all sources down) | Evergreen topics from the DB (high practical value) |
| AI API (Gemini/Groq/OpenRouter) fails | Controlled retries, then deterministic fallback metadata/scripts |
| Voice generation fails | Alternate free engine (Kokoro ↔ edge-tts) |
| Video render fails | Retry / regenerate affected assets |
| Publishing fails | Retry safely, no duplicate publishing (vault + same-day guard) |
| Topic unsafe / unverified | Reject + select the next best topic |
| Queue missing / stale / script-less | `topics.json` evergreen rotation (logged fallback) |

No silent failures: every failover is logged and written to the daily
report (`content/reports/YYYY-MM-DD.md`).

## Daily report + alerts (the ONLY routine output)

- **Daily report:** `content/reports/YYYY-MM-DD.md` — research summary,
  selected topics + scores + balance snapshot, script/build/publish
  results, failures + failover actions. The system does NOT message the
  user on successful days. Ever.
- **Alerts:** `content/ALERTS.md` — ONLY these six conditions ever notify
  the user: account verification required, API token issue, publishing
  permanently blocked, serious error, security issue, legally/technically
  required approval. Everything else is a report line.

## Files

| File | What it is |
|---|---|
| `topics_db.json` | **Permanent topic database** — 32 seed topics (facts 20, health 6, tech 3, daily 3) + rejected/published history |
| `queue.json` | Tomorrow's 2 selected videos (video1 morning, video2 evening) |
| `topics.json` | Evergreen fallback bank (20 facts topics) — used ONLY when the queue fails |
| `state.json` | Rotation state — which topics are posted |
| `drafts.json` | Script drafts (record of what the factory wrote) |
| `strategy.md` | Weekly strategy update (written by analytics.py) |
| `assets/music.json` + `assets/music/` | 4 CC0 music tracks |
| `scripts/` | 28 pipeline scripts (see below) |
| `tests/` | 24 test files (362 tests, all offline, no secrets needed) |
| `requirements.txt` | full dep list for this pipeline |
| `ARCHITECTURE.md` | One-page loop / module map / scoring / failover reference |

Scripts: `run.py`, `make_video.py`, `gen_scripts.py`, `gen_meta.py`,
`word_captions.py`, `stock_media.py`, `openrouter.py`, `thumbnail.py`,
`hook_score.py`, `package_lint.py`,
`preflight.py`, `vault.py`, `gh_release.py`, `publish_fb.py`,
`publish_ig.py`, `publish_yt.py`, `post_comment.py`, `summary.py`,
`keyword_research.py`, `yt_auth_local.py`, `topic_db.py`, `research.py`,
`select_topics.py`, `verify.py`, `analytics.py`, `daily_report.py`,
`publish_threads.py`, `publish_tg.py`, `public_host.py`,
`reconcile_manual_post.py`.

## Schedule (GitHub Actions)

| Workflow | Cron (UTC) | Purpose |
|---|---|---|
| `daily-video.yml` | `30 19`, `30 1` (morning MAIN+BACKUP), `30 6`, `30 12` (evening MAIN+BACKUP) | Build + publish from `queue.json` (`--from-queue`), artifact upload, save state + topics_db + report |
| `research.yml` | `30 17` (23:00 IST) | Nightly research → verify → select → draft scripts → commit queue + DB + report |
| `weekly-learning.yml` | `0 18` Sundays (23:30 IST) | Analytics (last 7 days) → strategy.md + DB score updates |
| `token-health.yml` | `30 3` Mondays | Token health check |
| `publish.yml` | manual dispatch | One-off FB/IG/YT publish (test posts) |

GitHub schedules often fire hours late, hence MAIN + BACKUP per slot; the
same-day guard stops the backup from double-posting. `script-drafts.yml`
is DELETED — `research.yml` is the one nightly job now (same factory,
new name).

## Dry run (local)

```bash
cd video
pip install -r requirements.txt
pip install auto-editor        # optional, for silence trim
python -m unittest discover -s tests -v
python tests/test_preflight.py  # plain-function tests, run directly
python scripts/run.py --slot morning --dry-run   # builds video, publishes nothing
python scripts/run.py --slot morning --dry-run --from-queue  # queued topic instead
python scripts/research.py --out topics_db.json --max 50  # research (evergreen fallback if offline)
python scripts/select_topics.py --date 2026-12-02  # selection (offline)
python scripts/analytics.py --since-days 7  # learning (needs secrets for APIs, exits 0 without them)
```

A dry run needs no secrets for the build itself, but real photos/TTS need
network. First real test: Actions → "Knowledge Dose — Daily Video" →
Run workflow → slot `morning`, `dry_run` ✅ — then check the built video in
the run's artifacts/logs before a live post.

## Secrets

See `SECRETS.md` for the full list (names only, no values). Already in the
repo (10): `META_SYSTEM_USER_TOKEN`, `META_APP_ID`,
`META_BUSINESS_PORTFOLIO_ID`, `YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`,
`YOUTUBE_REFRESH_TOKEN`, `YOUTUBE_CHANNEL_ID`, `GEMINI_API_KEY`, plus
`VIDEO_HOST_TOKEN` (fine-grained PAT, contents:write on the public host
repo `baba607/knowledge-dose-videos` only — see the Instagram host section
above) and `FACTCHECK_API_KEY` (Google Fact Check Tools API — optional
signal, see below). **No new secrets are needed for the autonomous cycle**
— research uses free sources + the existing YT/Meta secrets.
**GROQ_API_KEY: blocked** (signup_blocked for this email — Gemini primary
covers it). **PIXABAY_API_KEY: blocked** (Cloudflare wall on this network).
**GOOGLE_TTS_API_KEY: do NOT create** (billing asked; Kokoro + edge-tts
cover TTS for free). **PEXELS_API_KEY: cannot create right now** (Pexels
paused new key issuance).

**Optional free add-ons (added 3 Dec 2026 — the pipeline works fine
without every one of them):** `OPENROUTER_API_KEY` (free models as the
LLM fallback after Gemini/Groq fail; free tier 50 req/day, hard-capped
at 20/day in code; `OPENROUTER_MODEL` env picks the model, default
`"openrouter/free"`; without it, the deterministic fallback is used),
`FACTCHECK_API_KEY` (Google Fact Check Tools API, free 10k queries/day;
KD needs ~2–4/day; without it the check is skipped silently),
`CLOUDFLARE_ACCOUNT_ID` + `CLOUDFLARE_API_TOKEN` (Workers AI images,
free ~50–200 images/day; KD needs 10/day; without both, that image
source is skipped). Openverse images/audio, Wikimedia Commons video and
Internet Archive B-roll need **no secret at all** — they run
automatically. Full details in `SECRETS.md`.

## Threads / Telegram — optional, disabled by default

Knowledge Dose has no Threads account and no Telegram channel/bot yet, so
`publish_threads.py` / `publish_tg.py` are **in this repo but disabled by
default** — the pipeline skips them whenever their secrets are absent.
Preflight checks only the 3 active platforms (FB, IG, YouTube). If those
accounts are ever created, add the secrets (`THREADS_USER_ID`,
`THREADS_ACCESS_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) and the
workflow env lines — see `SECRETS.md`.

## What is still needed from the user

1. ~~API keys~~ — **DONE as far as possible** (Gemini created; Groq/Pixabay
   blocked by their sites; Google TTS/Pexels skipped/blocked — none of
   them block the pipeline).
2. ~~Upload these new files to GitHub **via the website**~~ — **DONE**
   (video pipeline + workflows live in the repo).
3. First autonomous day: **2 Dec 2026** — queue.json is seeded
   (Diabetes signs morning, UPI fraud evening); the nightly research job
   takes over from 2 Dec 23:00 IST. Daily crons are already in
   `daily-video.yml` (08:00 + 19:00 IST targets).
4. Later: retry the FB Page username `knowledgedose.in` once the Page is
   older / has activity.
5. Nothing else — the system is built for minimum intervention. It only
   ever notifies on the six alert conditions (see above).
