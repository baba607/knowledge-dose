#!/usr/bin/env python3
"""Upload a video to YouTube via Data API v3 (OAuth refresh-token flow).

NOTE (Google policy): videos uploaded through an UNVERIFIED OAuth app are
locked to private by YouTube until the Cloud project passes verification
for the youtube.upload scope. If uploads come out private-locked, see
video/SECRETS.md — the fix is the one-time app verification, not new code.
NOTE: the Knowledge Dose OAuth app is already "In production" (not
submitted for verification); uploads made with it may come out private-
locked until verification is done — check the first upload in Studio.
"""
import os
import sys

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.http import MediaFileUpload

SCOPES = ["https://www.googleapis.com/auth/youtube.upload"]


def set_thumbnail(yt, video_id, video_path):
    """Set thumbnail.jpg (built by make_video, next to the video) via
    thumbnails.set. Best-effort: the upload already succeeded, so any
    failure is logged and never raised. No thumbnail file -> silent
    skip (e.g. vault retries, where only the mp4 is stored).
    OLD vs NEW (2026-12-03): OLD = upload only, no thumbnail; NEW =
    upload + best-effort thumbnail set after success — behtar kyunki
    video ko thumbnail milta hai bina upload ko khatre me daale;
    thumbnail na bane to purana behaviour (bina thumbnail upload)."""
    thumb = os.path.join(os.path.dirname(os.path.abspath(video_path)),
                         "thumbnail.jpg")
    if not os.path.exists(thumb):
        return
    try:
        media = MediaFileUpload(thumb, mimetype="image/jpeg")
        yt.thumbnails().set(videoId=video_id, media_body=media).execute()
        print(f"YouTube thumbnail set: {thumb}")
    except Exception as e:
        print(f"[WARN] youtube thumbnail failed (video is live): {e}")


def publish(video_path, title, description, tags):
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=SCOPES,
    )
    yt = build("youtube", "v3", credentials=creds)
    body = {
        "snippet": {
            "title": title,
            "description": description,
            "tags": tags,
            "categoryId": "27",  # Education
        },
        "status": {
            "privacyStatus": "public",
            "selfDeclaredMadeForKids": False,
        },
    }
    media = MediaFileUpload(video_path, mimetype="video/mp4", resumable=True)
    req = yt.videos().insert(part="snippet,status", body=body, media_body=media)
    resp = None
    while resp is None:
        status, resp = req.next_chunk()
        if status:
            print(f"upload {int(status.progress() * 100)}%")
    vid = resp["id"]
    print(f"YouTube OK: https://www.youtube.com/watch?v={vid} (shorts: https://www.youtube.com/shorts/{vid})")
    set_thumbnail(yt, vid, video_path)
    return vid


if __name__ == "__main__":
    publish(sys.argv[1], sys.argv[2], sys.argv[3], ["Knowledge Dose", "Hindi Facts"])
