# Knowledge Dose — Automation

Automation for the **Knowledge Dose** brand: publish content to its Facebook
Page, Instagram account and YouTube channel using the official Meta Graph API
and the YouTube Data API v3. Everything runs free — no billing, no paid
tier, no paid GitHub Action anywhere.

## Brand accounts

| Platform | Account | Link |
|---|---|---|
| Facebook Page | Knowledge Dose (Education) | https://www.facebook.com/profile.php?id=61596919598658 |
| Instagram | @knowledge.dose.hindi (Business) | https://www.instagram.com/knowledge.dose.hindi/ |
| YouTube | Knowledge Dose — @KnowledgeDoseOfficial | https://www.youtube.com/@KnowledgeDoseOfficial |
| Meta Developer app | Knowledge Dose | App ID `2155747168647363` |
| GitHub repo | baba607/knowledge-dose (private) | https://github.com/baba607/knowledge-dose |

Notes:

- The Facebook Page has two IDs for one Page: the web profile canonical ID
  is `61596919598658`, and the **Graph API ID is `1403609802846808`** — API
  calls must use the latter.
- The Instagram account is linked to the Facebook Page in the same Business
  Portfolio ("Knowledge Dose").
- Privacy policy: https://studygyaan.in/privacy-policy (a backup copy also
  lives in this repo at `privacy-policy.html`).

## Secrets (GitHub → Settings → Secrets and variables → Actions)

All seven secrets already exist in this repo. The code reads them **only**
from environment variables — no token, secret or password value appears in
any file in this repo. If you rotate a credential, update the matching
secret; no code change is needed.

| Secret | What it holds |
|---|---|
| `META_SYSTEM_USER_TOKEN` | Meta system-user token (KDPublisher), expiry **Never**. Used for all Facebook Page and Instagram Graph API calls. |
| `META_APP_ID` | Meta Developer app ID (`2155747168647363`). |
| `META_BUSINESS_PORTFOLIO_ID` | Business Portfolio ID (`1788831438873850`). |
| `YOUTUBE_CLIENT_ID` | Google OAuth client ID ("Knowledge Dose Automation", Desktop app). |
| `YOUTUBE_CLIENT_SECRET` | Google OAuth client secret. |
| `YOUTUBE_REFRESH_TOKEN` | YouTube OAuth refresh token (does not expire while in use; revoke to invalidate). |
| `YOUTUBE_CHANNEL_ID` | YouTube channel ID (`UCop-jiJlsJ4hf4qY-mHhy8Q`). |

## Scripts

All scripts live in `scripts/` and need Python 3.12+ plus
`pip install -r requirements.txt`. Every script exits non-zero and prints
the API error on failure, and errors out with the missing env var name if a
credential is not set.

### `scripts/fb_publish.py` — Facebook Page post

```bash
export META_SYSTEM_USER_TOKEN=...   # from the secret, never in a file
export META_APP_ID=2155747168647363
python scripts/fb_publish.py --image content/photo.jpg --caption "Har din, thoda gyaan! #facts"
python scripts/fb_publish.py --caption "Text-only post"
python scripts/fb_publish.py --image content/photo.jpg --caption "..." --dry-run  # no publish
```

Prints the post ID and URL on success.

### `scripts/ig_publish.py` — Instagram photo post

Instagram only accepts a **public HTTPS URL** for the image — local files do
not work. Upload the image somewhere public first, then pass its URL.

```bash
export META_SYSTEM_USER_TOKEN=...
python scripts/ig_publish.py \
  --image-url https://example.com/photo.jpg \
  --caption "Har din, thoda gyaan! #facts"
```

Uses the container model (create → poll until FINISHED → publish) and prints
the media ID and permalink.

### `scripts/yt_upload.py` — YouTube video upload

```bash
export YOUTUBE_CLIENT_ID=...
export YOUTUBE_CLIENT_SECRET=...
export YOUTUBE_REFRESH_TOKEN=...
export YOUTUBE_CHANNEL_ID=UCop-jiJlsJ4hf4qY-mHhy8Q
python scripts/yt_upload.py --video content/video.mp4 \
  --title "Video title" --description "Description" \
  --tags facts,gk,hindi --privacy unlisted
```

`--privacy` defaults to `unlisted` (safe for tests); pass `public` only when
ready. The upload is resumable and verified afterwards against the expected
channel ID.

### `scripts/token_health.py` — token health checker

```bash
export META_SYSTEM_USER_TOKEN=...
export META_APP_ID=...
export YOUTUBE_CLIENT_ID=...
export YOUTUBE_CLIENT_SECRET=...
export YOUTUBE_REFRESH_TOKEN=...
export YOUTUBE_CHANNEL_ID=...
python scripts/token_health.py
```

Prints PASS/FAIL per service (Meta token + Page reachability, YouTube
refresh-token exchange + channel lookup) and exits non-zero if any check
fails. It never prints a token value. The Meta token's expiry is reported
as "Never (system-user token)" — a documented constant, because a full
`/debug_token` check would need the app secret, which is deliberately not
stored anywhere.

## GitHub Actions

- **Publish** (`.github/workflows/publish.yml`) — manual dispatch only
  (`workflow_dispatch`). Inputs: `platform` (facebook / instagram /
  youtube / all), `caption`, `image_url`, `image_path`, `video_path`,
  `description`, `tags`, `privacy`. Run it from the repo's Actions tab.
  Instagram needs a public `image_url`; YouTube needs a `video_path` in
  the repo (or uploaded in the run).
- **Token health check** (`.github/workflows/token-health.yml`) — runs every
  Monday 09:00 IST (03:30 UTC) and on demand; fails the run if any token
  check fails.

## Content queue

See `content/README.md`. Drop an image plus a caption JSON in `content/` to
prepare a post; no publishing schedule is defined yet.

## Free-tier notes

- **Meta:** the Developer app runs in Development mode with Standard Access;
  publishing to your own Page and Instagram account needs no App Review and
  no Business Verification. Free.
- **GitHub:** private repo on the Free plan; Actions free tier is 2,000
  minutes/month — a handful of short publish runs uses a tiny fraction.
- **YouTube:** Data API v3 free quota is 10,000 units/day (one video upload
  costs about 1,600 units). No Cloud billing is enabled anywhere.
- Nothing in this setup costs money. If any step ever asks for billing or a
  payment method, stop and do not proceed.
