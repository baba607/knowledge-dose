#!/usr/bin/env python3
"""Publish a Reel to the Knowledge Dose Instagram account
(@knowledge.dose.hindi) via the Content Publishing API (Graph v27.0).

Needs a PUBLIC video URL (Meta's servers fetch it) — see gh_release.py.
Uses the same Meta system-user token as Facebook: the Page token is
fetched at runtime and the Instagram Business account id is resolved
from the Page's instagram_business_account field (no IG id is stored
anywhere) — the same pattern as the repo's scripts/ig_publish.py.
"""
import os
import sys
import time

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


def _ig_user_id(page_token):
    r = requests.get(f"{GRAPH}/{PAGE_ID}",
                     params={"fields": "instagram_business_account",
                             "access_token": page_token},
                     timeout=60)
    r.raise_for_status()
    ig_id = (r.json().get("instagram_business_account") or {}).get("id")
    if not ig_id:
        raise RuntimeError("No Instagram Business account linked to the Page")
    return ig_id


def publish(video_url, caption):
    page_token = _page_token()
    ig_id = _ig_user_id(page_token)
    token = page_token

    r = requests.post(f"{GRAPH}/{ig_id}/media", data={
        "media_type": "REELS", "video_url": video_url,
        "caption": caption, "share_to_feed": "true",
        "access_token": token,
    }, timeout=120)
    data = r.json()
    if "id" not in data:
        raise RuntimeError(f"IG container failed: {data}")
    container = data["id"]

    for _ in range(60):  # up to ~10 minutes
        s = requests.get(f"{GRAPH}/{container}", params={
            "fields": "status_code,status", "access_token": token,
        }, timeout=60).json()
        code = s.get("status_code")
        print("IG container:", s)
        if code == "FINISHED":
            break
        if code == "ERROR":
            raise RuntimeError(f"IG processing error: {s}")
        time.sleep(10)
    else:
        raise RuntimeError("IG container timeout")

    r = requests.post(f"{GRAPH}/{ig_id}/media_publish", data={
        "creation_id": container, "access_token": token,
    }, timeout=120)
    data = r.json()
    if "id" not in data:
        raise RuntimeError(f"IG publish failed: {data}")
    media_id = data["id"]
    p = requests.get(f"{GRAPH}/{media_id}", params={
        "fields": "permalink", "access_token": token,
    }, timeout=60).json()
    print("Instagram OK:", p.get("permalink", media_id))
    return media_id


if __name__ == "__main__":
    publish(sys.argv[1], sys.argv[2])
