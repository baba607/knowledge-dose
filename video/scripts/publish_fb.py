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
