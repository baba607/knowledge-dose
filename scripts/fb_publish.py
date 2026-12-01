#!/usr/bin/env python3
"""Publish a post to the Knowledge Dose Facebook Page via the Graph API.

Reads all credentials from environment variables (set from GitHub Secrets in
Actions, or exported locally). Nothing secret is hardcoded in this file.

Required env vars:
    META_SYSTEM_USER_TOKEN  Never-expiry system-user token (KDPublisher).
    META_APP_ID             Meta Developer app ID (default: 2155747168647363).

Usage:
    python scripts/fb_publish.py --image path/to/photo.jpg --caption "text"
    python scripts/fb_publish.py --caption "text only post"
    python scripts/fb_publish.py --image path/to/photo.jpg --caption "text" --dry-run

The Page access token is fetched from the system-user token at run time:
    GET /v27.0/{PAGE_ID}?fields=access_token
"""

import argparse
import os
import sys

import requests

GRAPH_API_VERSION = "v27.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
# Graph API ID of the Knowledge Dose Page (the web profile canonical ID is
# 61596919598658; API calls must use this one).
PAGE_ID = "1403609802846808"
DEFAULT_APP_ID = "2155747168647363"


def fail(message):
    print(f"ERROR: {message}", file=sys.stderr)
    sys.exit(1)


def get_page_token(system_token):
    """Exchange the system-user token for a Page access token."""
    url = f"{GRAPH_BASE}/{PAGE_ID}"
    resp = requests.get(url, params={"fields": "access_token",
                                     "access_token": system_token},
                        timeout=30)
    if resp.status_code != 200:
        fail(f"Could not fetch Page access token: "
             f"HTTP {resp.status_code}: {resp.text}")
    data = resp.json()
    token = data.get("access_token")
    if not token:
        fail(f"Graph API returned no Page access token: {data}")
    return token


def publish_photo(page_token, image_path, caption):
    """Publish a photo post to the Page. Returns (post_id, post_url)."""
    if not os.path.isfile(image_path):
        fail(f"Image file not found: {image_path}")
    url = f"{GRAPH_BASE}/{PAGE_ID}/photos"
    with open(image_path, "rb") as fh:
        resp = requests.post(
            url,
            data={"caption": caption, "access_token": page_token},
            files={"source": fh},
            timeout=120,
        )
    if resp.status_code != 200:
        fail(f"Photo publish failed: HTTP {resp.status_code}: {resp.text}")
    post_id = resp.json().get("id")
    if not post_id:
        fail(f"Graph API returned no post id: {resp.text}")
    return post_id, f"https://www.facebook.com/{post_id}"


def publish_text(page_token, message):
    """Publish a text-only post to the Page. Returns (post_id, post_url)."""
    url = f"{GRAPH_BASE}/{PAGE_ID}/feed"
    resp = requests.post(
        url,
        data={"message": message, "access_token": page_token},
        timeout=30,
    )
    if resp.status_code != 200:
        fail(f"Text publish failed: HTTP {resp.status_code}: {resp.text}")
    post_id = resp.json().get("id")
    if not post_id:
        fail(f"Graph API returned no post id: {resp.text}")
    return post_id, f"https://www.facebook.com/{post_id}"


def main():
    parser = argparse.ArgumentParser(
        description="Publish a post to the Knowledge Dose Facebook Page.")
    parser.add_argument("--image", help="Path to an image file to post.")
    parser.add_argument("--caption", required=True,
                        help="Caption / message text for the post.")
    parser.add_argument("--dry-run", action="store_true",
                        help="Fetch the Page token and validate inputs "
                             "without publishing.")
    args = parser.parse_args()

    system_token = os.environ.get("META_SYSTEM_USER_TOKEN")
    if not system_token:
        fail("Missing environment variable META_SYSTEM_USER_TOKEN")

    page_token = get_page_token(system_token)
    print("Page access token obtained.")

    if args.dry_run:
        print("Dry run: post NOT published.")
        return 0

    if args.image:
        post_id, post_url = publish_photo(page_token, args.image,
                                          args.caption)
    else:
        post_id, post_url = publish_text(page_token, args.caption)

    print(f"Published! Post ID: {post_id}")
    print(f"Post URL: {post_url}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
