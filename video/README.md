# Knowledge Dose — Video Pipeline

Daily 2 Hindi vertical videos (Shorts / Reels) — morning **08:00 IST "Subah ka Gyaan"**
(facts / GK / science) and evening **19:00 IST "Rahasya Gyaan"** (science mysteries /
unknown places / amazing facts). Published to **YouTube Shorts, Facebook Page and
Instagram Reels**. Adapted from the sister channel's proven system (same method,
Knowledge Dose's own content, brand and accounts).

## How it works

```
topics.json (20 starter topics, 10 morning + 10 evening)
      → run.py            preflight → topic pick → build → vault → publish → state
      → make_video.py     TTS → real photos (Ken Burns) → karaoke captions → music → 1080×1920 MP4
      → vault.py          permanent GitHub Release "vault" (manifest vault.json) + retry queue
      → publish_fb.py     Facebook Page video upload (Graph v27.0)
      → publish_ig.py     Instagram Reels via container + temp public URL (deleted after publish)
      → publish_yt.py     YouTube Data API v3 upload (category 27 Education)
      → post_comment.py   pinned question comment on each platform
      → summary.py        run summary (posted / pending / quarantined / topic bank)
```

- **TTS chain:** Kokoro offline (primary, voice `hm_omega`) → Google Cloud TTS
  (optional backup — key not created, see SECRETS.md) → Azure (optional) →
  edge-tts (free). Devanagari digits are converted to words before speaking.
- **Images:** Wikimedia Commons real photos first (Ken Burns slow zoom),
  Pexels / Pixabay as fallback. No AI-generated images, no copied posts.
- **Captions:** word-by-word karaoke (faster-whisper timing, script words only),
  with sentence-timing and legacy fallbacks.
- **Music:** CC0 tracks in `assets/music/` (see `assets/music.json`), rotated.
- **Safety nets (never silently fail):** preflight liveness check (permission
  errors read as ALIVE, only OAuth 190 / invalid_grant = dead), same-day slot
  guard (pipeline day = 04:00 IST boundary; slot comes from the cron string,
  not the clock), duplicate guard (topic id + script fingerprint), test gate
  (unit tests run before any build), vault retry + quarantine after 3 failures,
  exit 1 on any platform failure.

## Files

| File | What it is |
|---|---|
| `topics.json` | 20 starter topics (10 morning + 10 evening), scripts 820–1000 chars |
| `state.json` | rotation state — which topics are posted (empty to start) |
| `drafts.json` | Gemini/Groq script drafts awaiting human review (empty to start) |
| `assets/music.json` + `assets/music/` | 4 CC0 music tracks |
| `scripts/` | 18 pipeline scripts (see below) |
| `tests/` | 9 offline test files (105 tests, no secrets needed) |
| `requirements.txt` | full dep list for this pipeline |

Scripts: `run.py`, `make_video.py`, `gen_scripts.py`, `gen_meta.py`,
`word_captions.py`, `stock_media.py`, `preflight.py`, `vault.py`,
`gh_release.py`, `publish_fb.py`, `publish_ig.py`, `publish_yt.py`,
`post_comment.py`, `summary.py`, `keyword_research.py`, `yt_auth_local.py`,
`publish_threads.py`, `publish_tg.py`.

## Schedule (GitHub Actions — `.github/workflows/daily-video.yml`)

| Cron (UTC) | Slot | Purpose |
|---|---|---|
| `30 19` | morning | MAIN — fires ~01:00 IST, target post 08:00 |
| `30 1` | morning | BACKUP — fires ~07:00 IST |
| `30 6` | evening | MAIN — fires ~12:00 IST, target post 19:00 |
| `30 12` | evening | BACKUP — fires ~18:00 IST |

GitHub schedules often fire hours late, hence MAIN + BACKUP per slot; the
same-day guard stops the backup from double-posting. Nightly
`30 23` UTC (`script-drafts.yml`) generates new script drafts with Gemini
(Groq backup + QC) into `drafts.json` for human review.

## Dry run (local)

```bash
cd video
pip install -r requirements.txt
pip install auto-editor        # optional, for silence trim
python -m unittest discover -s tests -v
python tests/test_preflight.py  # plain-function tests, run directly
python scripts/run.py --slot morning --dry-run   # builds video, publishes nothing
```

A dry run needs no secrets for the build itself, but real photos/TTS need
network. First real test: Actions → "Knowledge Dose — Daily Video" →
Run workflow → slot `morning`, `dry_run` ✅ — then check the built video in
the run's artifacts/logs before a live post.

## Secrets

See `SECRETS.md` for the full list (names only, no values). Already in the
repo: `META_SYSTEM_USER_TOKEN`, `META_APP_ID`, `META_BUSINESS_PORTFOLIO_ID`,
`YOUTUBE_CLIENT_ID`, `YOUTUBE_CLIENT_SECRET`, `YOUTUBE_REFRESH_TOKEN`,
`YOUTUBE_CHANNEL_ID`. Still needed: **GEMINI_API_KEY, GROQ_API_KEY**
(script/meta generation — being created) and **PIXABAY_API_KEY**
(recommended image fallback — being created). **GOOGLE_TTS_API_KEY: do NOT
create** — Google asked for a billing account; Kokoro + edge-tts cover TTS
for free. **PEXELS_API_KEY: cannot create right now** — Pexels paused new
API key issuance; Wikimedia + Pixabay cover images.

## Threads / Telegram — optional, disabled by default

Knowledge Dose has no Threads account and no Telegram channel/bot yet, so
`publish_threads.py` / `publish_tg.py` are **in this repo but disabled by
default** — the pipeline skips them whenever their secrets are absent.
Preflight checks only the 3 active platforms (FB, IG, YouTube). If those
accounts are ever created, add the secrets (`THREADS_USER_ID`,
`THREADS_ACCESS_TOKEN`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`) and the
workflow env lines — see `SECRETS.md`.

## What is still needed from the user

1. The 2–3 API keys above (Gemini + Groq needed; Pixabay recommended) —
   added to GitHub Secrets, values never in chat/files.
2. ~~Upload these new files to GitHub **via the website**~~ — **DONE**
   (video pipeline + workflows live in the repo, 19 commits).
3. First dry-run in Actions, then first real post — verify live on all
   3 platforms.
4. Decide the posting schedule (pipeline targets 08:00 + 19:00 IST, same as
   the sister channel — not yet confirmed for Knowledge Dose).
5. Later: retry the FB Page username `knowledgedose.in` once the Page is
   older / has activity.
