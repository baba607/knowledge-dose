#!/usr/bin/env python3
"""Upload a file to a public host so Instagram's servers can fetch it.

Instagram's Content Publishing API only accepts a PUBLIC video URL.
The temp GitHub Release path cannot provide one for this repo: the
repo is PRIVATE, so its release-asset URLs return 404 to anonymous
fetches (verified 2026-12-02) — Meta's servers fetch anonymously.
catbox.moe is free, anonymous, needs no account, and returns a direct
https://files.catbox.moe/<id>.mp4 URL. It is used ONLY as the fallback
for Instagram (after the Facebook video's own source URL fails with a
2207076 processing error, or when no Facebook source exists at all);
the video is public content once published anyway. No secrets, no new
dependencies (requests is already a pipeline dependency).
"""
import os
import time

import requests

API_URL = "https://catbox.moe/user/api.php"
TIMEOUT = 300  # seconds; a 10-20 MB video upload takes well under this


def upload(file_path, retries=1):
    """Upload file_path to catbox.moe; return its direct public URL.

    Retries once on transient failure (network error, 5xx/429).
    Raises RuntimeError with the reason on failure. The URL itself is
    never logged here — the caller logs only that a rehost happened.
    """
    size_mb = os.path.getsize(file_path) / 1e6
    last_exc = None
    for attempt in range(retries + 1):
        try:
            with open(file_path, "rb") as f:
                r = requests.post(
                    API_URL,
                    data={"reqtype": "fileupload"},
                    files={"fileToUpload": (os.path.basename(file_path),
                                            f, "video/mp4")},
                    timeout=TIMEOUT,
                )
            if r.status_code == 200:
                url = (r.text or "").strip()
                if (url.startswith("https://files.catbox.moe/")
                        and url.endswith(".mp4")):
                    print(f"public host: uploaded {size_mb:.1f} MB")
                    return url
                raise RuntimeError(
                    f"catbox returned an unusable reply "
                    f"(HTTP 200): {(r.text or '')[:200]!r}")
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                last_exc = RuntimeError(f"catbox HTTP {r.status_code}")
                time.sleep(5)
                continue
            raise RuntimeError(
                f"catbox upload failed (HTTP {r.status_code}): "
                f"{(r.text or '')[:200]!r}")
        except requests.RequestException as e:
            last_exc = e
            if attempt < retries:
                time.sleep(5)
                continue
            raise RuntimeError(f"catbox upload failed: {e}") from e
    raise RuntimeError(f"catbox upload failed: {last_exc}")
