#!/usr/bin/env python3
"""Publish a video file directly to the Knowledge Dose Facebook Page
(Graph API v27.0).

Uses the Never-expiry system-user token (META_SYSTEM_USER_TOKEN): the
Page access token is fetched from it at runtime — the same pattern as
the repo's scripts/fb_publish.py. No token value is stored here.
"""
import os
import sys

import requests

GRAPH = "https://graph.facebook.com/v27.0"
PAGE_ID = "1403609802846808"  # Knowledge Dose Page (Graph API ID)


def _page_token():
    token = os.environ["META_SYSTEM_USER_TOKEN"]
    r = requests.get(f"{GRAPH}/{PAGE_ID}",
                     params={"fields": "access_token",
                             "access_token": token},
                     timeout=60)
    r.raise_for_status()
    page_token = r.json().get("access_token")
    if not page_token:
        raise RuntimeError("Graph API returned no Page access token")
    return page_token


def _is_usable_video_url(url):
    """A URL Instagram's servers can actually fetch: http(s) and
    pointing at an .mp4 file. (fbcdn video source URLs carry .mp4 in
    the path; a bare 'fbcdn' match would also accept .jpg thumbnails,
    so .mp4 is required, not just the host.)"""
    if not isinstance(url, str) or not url.startswith(("http://", "https://")):
        return False
    return ".mp4" in url.lower()


def video_source_url(video_id):
    """Direct public media URL of a Facebook video, for handing to
    Instagram (Meta's servers must fetch the video from a public
    URL). Returns the URL string, or None when it cannot be resolved
    — the caller then falls back to the temp-release URL path.
    Resolution order:
      1. GET /{video_id}?fields=source — the video node's own source
         (an fbcdn .mp4 URL). This is what publish() returns the ID
         for, so it is the normal path.
      2. If the ID is a POST rather than a video (no source field):
         GET /{id}?fields=attachments{media{source},type} and take
         the first video attachment's media.source.
    Any API error / missing field -> None. The URL itself is never
    logged (it carries IDs/tags) — only which resolution worked."""
    if not video_id:
        return None
    try:
        page_token = _page_token()
    except Exception as e:
        print(f"fb video source: page token failed ({e})")
        return None
    # 1) The video node's own source field.
    try:
        r = requests.get(f"{GRAPH}/{video_id}",
                         params={"fields": "source",
                                 "access_token": page_token},
                         timeout=60)
        if r.status_code == 200:
            src = (r.json() or {}).get("source")
            if _is_usable_video_url(src):
                print("fb video source: resolved via ?fields=source")
                return src
    except Exception as e:
        print(f"fb video source: ?fields=source failed ({e})")
    # 2) A post ID: walk its attachments for a video source.
    try:
        r = requests.get(f"{GRAPH}/{video_id}",
                         params={"fields": "attachments{media{source},type}",
                                 "access_token": page_token},
                         timeout=60)
        if r.status_code == 200:
            atts = ((r.json() or {}).get("attachments") or {}).get("data") or []
            for att in atts:
                src = (att.get("media") or {}).get("source")
                if _is_usable_video_url(src):
                    print("fb video source: resolved via post attachments")
                    return src
    except Exception as e:
        print(f"fb video source: attachments lookup failed ({e})")
    print("fb video source: not resolvable")
    return None


def upload_unpublished_video(page_id, video_path, page_token, title,
                             description=None):
    """Upload video_path to the Page as an UNPUBLISHED video and return
    its video ID. The video stays in the Page's video library but is
    invisible to followers (published=false) — it exists only so
    Instagram can fetch its Meta-hosted source URL, which is the one
    combination the 2207076/2207085 retries have not tried yet:
    normalized file + Meta host (fb-source serves the OLD file,
    tmpfiles.org is third-party). The caller resolves the source URL
    with video_source_url(video_id) — the video needs a few seconds
    of processing before `source` exists, so the caller polls.
    page_token may be None (then it is fetched from the system-user
    token, as publish() does); passing it explicitly keeps the
    function testable without env. Only the video ID is ever logged —
    never the token or the response body."""
    if not page_token:
        page_token = _page_token()
    data = {"title": title, "published": "false"}
    if description:
        data["description"] = description
    with open(video_path, "rb") as f:
        r = requests.post(
            f"{GRAPH}/{page_id}/videos",
            files={"source": f},
            data=data,
            params={"access_token": page_token},
            timeout=600,
        )
    resp = r.json()
    if r.status_code != 200 or "id" not in resp:
        raise RuntimeError(f"Facebook unpublished upload failed: {resp}")
    vid = resp["id"]
    print(f"Facebook unpublished video OK: {vid}")
    return vid


def publish(video_path, description):
    page_token = _page_token()
    with open(video_path, "rb") as f:
        r = requests.post(
            f"{GRAPH}/{PAGE_ID}/videos",
            files={"source": f},
            data={"description": description},
            params={"access_token": page_token},
            timeout=600,
        )
    data = r.json()
    if r.status_code != 200 or "id" not in data:
        raise RuntimeError(f"Facebook upload failed: {data}")
    vid = data["id"]
    print(f"Facebook OK: https://www.facebook.com/{vid}")
    return vid


if __name__ == "__main__":
    publish(sys.argv[1], sys.argv[2])
