#!/usr/bin/env python3
"""Upload a file to a public host so Instagram's servers can fetch it.

Instagram's Content Publishing API only accepts a PUBLIC video URL.
The temp GitHub Release path cannot provide one for this repo: the
repo is PRIVATE, so its release-asset URLs return 404 to anonymous
fetches (verified 2026-12-02) — Meta's servers fetch anonymously.

Host chain (in order):
1. tmpfiles.org — free, anonymous, direct https://tmpfiles.org/<id>/video.mp4
   URL. Files live 60 minutes there, which is far more than Instagram
   needs (it fetches within minutes of the container being created).
   VERIFIED 2026-12-02 with REAL 9.2 MB and 9.5 MB video files:
   both uploaded in ~16 s and ~20 s (HTTP 200, direct URL back).
2. catbox.moe — the previous first choice. DEMOTED 2026-12-02: run #7
   (19.1 MB, GitHub runner) failed HTTP 412 "Invalid uploader", run #8
   (9.4 MB) the same, and a local 9.2 MB upload timed out after 10
   minutes (only a 1 MB test slice ever worked). Kept as the second
   attempt because it sometimes works for small files.
3. 0x0.st — NOT usable (2026-12-02: "uploads disabled because it's
   been almost nothing but AI botnet spam"); litterbox.catbox.moe —
   NOT usable either (connection reset by peer, twice, same day).

The URL itself is never logged — the caller logs only which host was
used. No secrets, no new dependencies (requests is already a
pipeline dependency).
"""
import os
import time

import requests

TMPFILES_URL = "https://tmpfiles.org/api/v1/upload"
CATBOX_URL = "https://catbox.moe/user/api.php"
TIMEOUT = 300  # seconds; a 10-20 MB video upload takes well under this


def _upload_tmpfiles(file_path, retries=1):
    """Upload file_path to tmpfiles.org; return its direct public URL.

    Retries once on transient failure (network error, 5xx/429).
    Raises RuntimeError with the reason on failure.
    """
    last_exc = None
    for attempt in range(retries + 1):
        try:
            with open(file_path, "rb") as f:
                r = requests.post(
                    TMPFILES_URL,
                    files={"file": ("video.mp4", f, "video/mp4")},
                    timeout=TIMEOUT,
                )
            if r.status_code == 200:
                try:
                    payload = r.json()
                except ValueError:
                    raise RuntimeError(
                        "tmpfiles returned non-JSON (HTTP 200)")
                url = (payload.get("data") or {}).get("url", "")
                if (isinstance(url, str)
                        and url.startswith("https://tmpfiles.org/")
                        and url.endswith(".mp4")):
                    return url
                raise RuntimeError(
                    f"tmpfiles returned an unusable reply "
                    f"(HTTP 200): {str(payload)[:200]!r}")
            if r.status_code in (429, 500, 502, 503, 504) and attempt < retries:
                last_exc = RuntimeError(f"tmpfiles HTTP {r.status_code}")
                time.sleep(5)
                continue
            raise RuntimeError(
                f"tmpfiles upload failed (HTTP {r.status_code}): "
                f"{(r.text or '')[:200]!r}")
        except requests.RequestException as e:
            last_exc = e
            if attempt < retries:
                time.sleep(5)
                continue
            raise RuntimeError(f"tmpfiles upload failed: {e}") from e
    raise RuntimeError(f"tmpfiles upload failed: {last_exc}")


def _upload_catbox(file_path, retries=1):
    """Upload file_path to catbox.moe; return its direct public URL.

    Retries once on transient failure (network error, 5xx/429).
    Raises RuntimeError with the reason on failure.
    """
    last_exc = None
    for attempt in range(retries + 1):
        try:
            with open(file_path, "rb") as f:
                r = requests.post(
                    CATBOX_URL,
                    data={"reqtype": "fileupload"},
                    files={"fileToUpload": (os.path.basename(file_path),
                                            f, "video/mp4")},
                    timeout=TIMEOUT,
                )
            if r.status_code == 200:
                url = (r.text or "").strip()
                if (url.startswith("https://files.catbox.moe/")
                        and url.endswith(".mp4")):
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


def upload(file_path, retries=1):
    """Upload file_path to a public host; return its direct URL.

    Tries tmpfiles.org first, then catbox.moe (1 retry per host).
    Raises RuntimeError only if both fail. The URL itself is never
    logged here — only which host served it.
    """
    size_mb = os.path.getsize(file_path) / 1e6
    errors = []
    for host, fn in (("tmpfiles.org", _upload_tmpfiles),
                     ("catbox", _upload_catbox)):
        try:
            url = fn(file_path, retries=retries)
            print(f"public host: {host} uploaded {size_mb:.1f} MB")
            return url
        except Exception as e:
            errors.append(f"{host}: {e}")
    raise RuntimeError("public upload failed (" + "; ".join(errors) + ")")
