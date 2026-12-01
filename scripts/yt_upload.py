#!/usr/bin/env python3
"""Upload a video to the Knowledge Dose YouTube channel (Data API v3).

Uses the OAuth refresh token to mint a fresh access token, then performs a
resumable upload via the google-api-python-client.

Reads all credentials from environment variables (set from GitHub Secrets in
Actions, or exported locally). Nothing secret is hardcoded in this file.

Required env vars:
    YOUTUBE_CLIENT_ID       OAuth client ID ("Knowledge Dose Automation").
    YOUTUBE_CLIENT_SECRET   OAuth client secret.
    YOUTUBE_REFRESH_TOKEN   OAuth refresh token (no expiry while in use).
    YOUTUBE_CHANNEL_ID      Target channel (UCop-jiJlsJ4hf4qY-mHhy8Q).

Usage:
    python scripts/yt_upload.py --video path/to/video.mp4 \
        --title "Video title" --description "Description" \
        --tags facts,gk,hindi --privacy unlisted
    # privacyStatus: unlisted (default, safe for tests) or public

The upload is verified afterwards: the returned video id must belong to the
expected channel (checked via channels.list?mine=true is not possible with
the upload scope alone, so the script confirms the video's channelId via
videos.list).
"""

import argparse
import os
import sys

from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaFileUpload

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YOUTUBE_READONLY_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
TOKEN_URI = "https://oauth2.googleapis.com/token"

# Resumable upload chunk size (must be a multiple of 256 KB).
CHUNK_SIZE = 1024 * 1024 * 4


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def get_youtube_service():
    """Build an authenticated YouTube API client from the refresh token."""
    client_id = os.environ.get("YOUTUBE_CLIENT_ID")
    client_secret = os.environ.get("YOUTUBE_CLIENT_SECRET")
    refresh_token = os.environ.get("YOUTUBE_REFRESH_TOKEN")
    for name, value in (("YOUTUBE_CLIENT_ID", client_id),
                        ("YOUTUBE_CLIENT_SECRET", client_secret),
                        ("YOUTUBE_REFRESH_TOKEN", refresh_token)):
        if not value:
            fail(f"Missing environment variable {name}")

    creds = Credentials(
        token=None,
        refresh_token=refresh_token,
        token_uri=TOKEN_URI,
        client_id=client_id,
        client_secret=client_secret,
        scopes=[YOUTUBE_UPLOAD_SCOPE, YOUTUBE_READONLY_SCOPE],
    )
    try:
        creds.refresh(Request())
    except Exception as exc:  # noqa: BLE001 - surface any refresh failure
        fail(f"Could not refresh YouTube access token: {exc}")
    return build("youtube", "v3", credentials=creds)


def main():
    parser = argparse.ArgumentParser(
        description="Upload a video to the Knowledge Dose YouTube channel.")
    parser.add_argument("--video", required=True,
                        help="Path to the video file to upload.")
    parser.add_argument("--title", required=True, help="Video title.")
    parser.add_argument("--description", default="",
                        help="Video description.")
    parser.add_argument("--tags", default="",
                        help="Comma-separated tags, e.g. facts,gk,hindi.")
    parser.add_argument("--privacy", default="unlisted",
                        choices=["unlisted", "public", "private"],
                        help="privacyStatus (default: unlisted — safe for "
                             "tests; pass public only when ready).")
    parser.add_argument("--category", default="27",
                        help="YouTube category id (default 27 = Education).")
    args = parser.parse_args()

    if not os.path.isfile(args.video):
        fail(f"Video file not found: {args.video}")

    expected_channel = os.environ.get("YOUTUBE_CHANNEL_ID")
    if not expected_channel:
        fail("Missing environment variable YOUTUBE_CHANNEL_ID")

    youtube = get_youtube_service()

    body = {
        "snippet": {
            "title": args.title,
            "description": args.description,
            "tags": [t.strip() for t in args.tags.split(",") if t.strip()],
            "categoryId": args.category,
        },
        "status": {"privacyStatus": args.privacy},
    }
    media = MediaFileUpload(args.video, chunksize=CHUNK_SIZE,
                            resumable=True)
    request = youtube.videos().insert(
        part="snippet,status", body=body, media_body=media)

    print("Uploading (resumable)...")
    response = None
    try:
        while response is None:
            status, response = request.next_chunk()
            if status is not None:
                print(f"Upload progress: {int(status.progress() * 100)}%")
    except HttpError as exc:
        fail(f"YouTube upload failed: {exc}")

    video_id = response.get("id")
    if not video_id:
        fail(f"YouTube returned no video id: {response}")

    # Verify the video landed on the expected channel.
    try:
        check = youtube.videos().list(part="snippet", id=video_id).execute()
    except HttpError as exc:
        fail(f"Uploaded, but verification lookup failed: {exc}")
    items = check.get("items", [])
    if not items:
        fail(f"Uploaded video {video_id} could not be found afterwards.")
    channel_id = items[0]["snippet"].get("channelId")
    if channel_id != expected_channel:
        fail(f"Uploaded video belongs to channel {channel_id}, expected "
             f"{expected_channel}. Check YOUTUBE_CHANNEL_ID.")

    print(f"Uploaded! Video ID: {video_id}")
    print(f"Video URL: https://www.youtube.com/watch?v={video_id}")
    print(f"Channel: {channel_id} (verified)")
    print(f"Privacy: {args.privacy}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
