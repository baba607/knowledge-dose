# Knowledge Dose — Architecture (one page)

Autonomous content engine. One-time setup, runs forever until the user
explicitly pauses/stops it. Free-only: no billing, no paid API, no new
secrets. All secrets come from env vars (GitHub Secrets in Actions).

## The loop (forever)

```
23:00 IST  research.yml: research → verify → select → draft scripts
08:00 IST  daily-video.yml (morning): build + publish video 1 (queue)
19:00 IST  daily-video.yml (evening): build + publish video 2 (queue)
Sunday     weekly-learning.yml: analytics → strategy.md + score updates
```

## Module map (video/scripts/)

| Module | Job | In / Out |
|---|---|---|
| `topic_db.py` | Topic database engine | `topics_db.json` (JSON, human-readable) |
| `research.py` | Nightly discovery, 20–50 topics (+ viral-outlier bonus: views vs own-channel median, YT API only) | free sources → DISCOVERED topics |
| `healthchecks.py` | Healthchecks.io ping helper (optional, never blocks) | env ping URL → /start, ok, /fail |
| `verify.py` | Safety + source gate | allowlist/blocklist/disclaimer |
| `select_topics.py` | Daily pick: exactly 2, different categories | `queue.json` |
| `gen_scripts.py` | Script drafts for queued topics (+QC); hook scored, 1 redraft if weak | Gemini → Groq → fallback |
| `gen_meta.py` | Per-video title/caption/tags (+ package lint: title vs thumbnail text, warning-only) | Gemini → Groq → rotation fallback |
| `hook_score.py` | Hook scoring (5-property panel, 21 Hindi formulas, advisory only) | script opening → score + formula |
| `package_lint.py` | Title + thumbnail joint lint (warning-only) | (yt_title, thumbnail_text) → issues/notes |
| `run.py` | Orchestrator: `--from-queue` (fallback: `topics.json`) | build → vault → publish → state + DB |
| `make_video.py` | TTS → photos → karaoke → music → MP4 | 1080×1920, 60–90s |
| `analytics.py` | Weekly learning (+ comment triage → audience topics) | stats → `strategy.md` + DB scores |
| `daily_report.py` | The ONLY routine output | `content/reports/YYYY-MM-DD.md`, `content/ALERTS.md` |
| `publish_fb/ig/yt.py` | Platform publishing | Graph v27.0 / YT Data API v3 |
| `vault.py`, `preflight.py`, `summary.py`, `word_captions.py`, `stock_media.py`, `keyword_research.py`, `gh_release.py`, `post_comment.py`, `yt_auth_local.py` | Supporting (unchanged from V2) | — |

## Topic DB schema (topics_db.json)

```json
{"meta": {"created": "2026-12-01", "version": 1,
          "syllabus": {"health": 0.40, "tech": 0.25, "daily": 0.20, "facts": 0.15}},
 "topics": [{"id", "topic", "title", "category", "slot", "hook",
             "desc_extra", "script", "image_query", "stock_query",
             "research_source", "research_date",
             "trend_score", "viral_potential", "search_potential",
             "audience_interest", "share_potential", "practical_value",
             "accuracy_confidence", "status", "script_status",
             "video_status", "published_platforms", "publishing_date",
             "performance", "reuse_eligible",
             "verified_sources", "verification_date", "verification_notes"}],
 "rejected_topics": [{"id", "topic", "category", "reason", "rejected_at"}],
 "published_history": [{"topic_id", "publishing_date", "platforms", "performance"}]}
```

Lifecycle: `DISCOVERED → RESEARCHED → APPROVED_BY_AI_QC → SCRIPTED →
PRODUCED → PUBLISHED → ANALYZED → ARCHIVED`. Categories: `health`,
`tech`, `daily`, `facts`.

## Scoring (select_topics.py — user's priority order)

```
score = 0.25*(accuracy_confidence*10)   # 1. accuracy — never compromised
      + 0.15*practical_value             # 2. audience value
      + 0.12*audience_interest           # 3. interest
      + 0.10*viral_potential             # 4. hook potential
      + 0.10*((audience_interest+practical_value)/2)  # 5. retention proxy
      + 0.08*share_potential             # 6. shareability
      + 0.07*trend_score                 # 7. trend relevance
      + 0.05*balance_bonus               # 8. category balance
      + 0.05*prev_perf                   # 9. previous performance (default 5)
      + 0.03*feasibility                 # 10. feasibility (10 script-ready, else 7)
```

Hard gates: `accuracy_confidence < 0.7` → auto-reject. Health topics must
pass `verify.py`. Duplicates (normalized-title match or token-Jaccard
≥ 0.7 vs published + rejected) and 90-day cooldown → skip, unless a
reuse reason is recorded (new info / current update / failed video with
a much better angle / audience follow-up questions).

Video 1 (morning) = highest score with `trend_score ≥ 5` or
`viral_potential ≥ 6` (trending/curiosity). Video 2 (evening) = highest
score in a DIFFERENT category, preferring `practical_value ≥ 6`
(useful/evergreen). Same-category Video 2 is swapped for the best
different-category candidate — unless its `trend_score ≥ 9.5`
(exceptionally high), which is recorded in `queue.json`.

## Balance math (topic_db.py)

For a window (last 30 published, last 60, or overall):
`share[cat] = count[cat] / total`; `deficit[cat] = target[cat] - share[cat]`.
Positive deficit = under-represented → priority. `most_deficit_category`
uses the last-30 window (falls back to overall when fewer than 5
published). Near-tied top scores (within 0.5) prefer the most-deficit
category. `balance_bonus = 10 * max(0, deficit)`, clipped to 0–10.

## Medical safety (verify.py — two stages)

Trusted: `who.int`, `mohfw.gov.in`, `icmr.gov.in`, `aiims.edu`, `cdc.gov`,
`nih.gov`, `nhs.uk`, `mayoclinic.org`, `medlineplus.gov`, plus `*.gov`,
`*.gov.in`, `*.edu`. healthline.com is NOT trusted. Blocked: dose amounts
(`500 mg` etc.), self-medication, diagnosis, "100% ilaaj", fake cures,
fear wording. Emergency topics need 108/112 guidance. Every health script
carries: "Ye jankari sirf awareness ke liye hai, ilaaj ke liye doctor se
salah lein."

Generated scripts cannot carry a browsed source URL, so verification is
two-stage (see `verify.py` docstring): at RESEARCH/SELECT time only
checks decidable pre-script are hard (accuracy floor, blocklist, and
rejecting an ATTACHED untrusted source); a health topic with no source
attached yet is deferred to script time, not rejected — otherwise the
40% health category could never ship, since RSS discovery almost never
attaches a WHO URL. At SCRIPT time (`verify_topic(..., script_time=True)`,
called by `gen_scripts.py --from-queue`, which also appends the
disclaimer if Gemini omitted it) the disclaimer and 108/112 are HARD
requirements. A script-time pass with no source URL is recorded honestly
in `verification_notes` as "generated under trusted-sources-only prompt"
— never as a checked URL.

## Failover matrix

| Failure | Fallback |
|---|---|
| All research sources down | Evergreen DB topics (practical_value ≥ 7) |
| Gemini/Groq down | Controlled retries → deterministic rotation |
| Voice engine down | Kokoro ↔ edge-tts (free chain) |
| Render fails | Retry / regenerate assets |
| Publish fails | Vault retry, no duplicates (same-day guard) |
| Topic unsafe/unverified | Reject → next best topic |
| Queue missing/stale/script-less | `topics.json` rotation (logged) |
| YouTube token dead | Video parks in vault yt_backlog, drains on recovery |

## Alerts (the ONLY user notifications)

`account_verification_required`, `api_token_issue`,
`publishing_permanently_blocked`, `serious_error`, `security_issue`,
`legal_technical_approval_required` → `content/ALERTS.md`. Everything
else is a line in the daily report. Successful days send no message.

## Workflows

- `research.yml` — nightly 23:00 IST (17:30 UTC): research → select →
  draft → commit DB + queue + drafts + report. Never publishes.
- `daily-video.yml` — 4 crons (morning MAIN 01:00 IST, BACKUP 07:00 IST;
  evening MAIN 12:00 IST, BACKUP 18:00 IST): `--from-queue` build +
  publish, artifact upload, save state + DB + report.
- Healthchecks.io (optional, free): `research.yml` and `daily-video.yml`
  ping `/start` at job start, plain on success, `/fail` on failure
  (`scripts/healthchecks.py`, env `HEALTHCHECKS_RESEARCH_URL` /
  `HEALTHCHECKS_DAILY_URL`; absent = skipped silently, ping failure
  never fails a job). A cron that fires late or never fires alerts
  instead of silently dropping a day's videos.
- `weekly-learning.yml` — Sundays 23:30 IST (18:00 UTC): analytics →
  strategy.md + DB. `script-drafts.yml` is DELETED (replaced by
  research.yml). `token-health.yml` (Mondays) and `publish.yml`
  (manual) unchanged.
