#!/usr/bin/env python3
"""Publish a photo post to @knowledge.dose.hindi via the Instagram Graph API.

Uses the container model:
    1. POST /{ig-user-id}/media with image_url + caption  -> container id
    2. Poll the container status until FINISHED
    3. POST /{ig-user-id}/media_publish with creation_id -> media id

Reads all credentials from environment variables (set from GitHub Secrets in
Actions, or exported locally). Nothing secret is hardcoded in this file.

Required env vars:
    META_SYSTEM_USER_TOKEN  Never-expiry system-user token (KDPublisher).

IMPORTANT: Instagram only accepts a PUBLIC HTTPS URL for the image. A local
file will not work — upload the image somewhere public first (for example a
public GitHub release asset, an S3-style public link, or any public HTTPS
host) and pass that URL with --image-url.

Usage:
    python scripts/ig_publish.py \
        --image-url https://example.com/photo.jpg \
        --caption "Har din, thoda gyaan! #facts"
"""

import argparse
import os
import sys
import time

import requests

GRAPH_API_VERSION = "v27.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
# Graph API ID of the Knowledge Dose Page (the web profile canonical ID is
# 61596919598658; API calls must use this one).
PAGE_ID = "1403609802846808"

# How long to wait for the media container to finish processing.
POLL_INTERVAL_SECONDS = 5
POLL_TIMEOUT_SECONDS = 120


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
    token = resp.json().get("access_token")
    if not token:
        fail(f"Graph API returned no Page access token: {resp.text}")
    return token


def get_ig_user_id(page_token):
    """Resolve the linked Instagram Business account id for the Page."""
    url = f"{GRAPH_BASE}/{PAGE_ID}"
    resp = requests.get(
        url,
        params={"fields": "instagram_business_account",
                "access_token": page_token},
        timeout=30,
    )
    if resp.status_code != 200:
        fail(f"Could not resolve Instagram account: "
             f"HTTP {resp.status_code}: {resp.text}")
    ig_account = resp.json().get("instagram_business_account", {})
    ig_user_id = ig_account.get("id")
    if not ig_user_id:
        fail(f"No Instagram Business account linked to the Page: {resp.text}")
    return ig_user_id


def create_container(ig_user_id, page_token, image_url, caption):
    """Create a media container. Returns the container id."""
    url = f"{GRAPH_BASE}/{ig_user_id}/media"
    resp = requests.post(
        url,
        data={"image_url": image_url, "caption": caption,
              "access_token": page_token},
        timeout=30,
    )
    if resp.status_code != 200:
        fail(f"Container creation failed: HTTP {resp.status_code}: "
             f"{resp.text}")
    container_id = resp.json().get("id")
    if not container_id:
        fail(f"Graph API returned no container id: {resp.text}")
    return container_id


def wait_for_container(container_id, page_token):
    """Poll the container until its status is FINISHED (or it errors)."""
    url = f"{GRAPH_BASE}/{container_id}"
    deadline = time.time() + POLL_TIMEOUT_SECONDS
    while time.time() < deadline:
        resp = requests.get(
            url,
            params={"fields": "status_code", "access_token": page_token},
            timeout=30,
        )
        if resp.status_code != 200:
            fail(f"Container status check failed: "
                 f"HTTP {resp.status_code}: {resp.text}")
        status = resp.json().get("status_code")
        print(f"Container status: {status}")
        if status == "FINISHED":
            return
        if status == "ERROR":
            fail(f"Media container failed processing: {resp.text}")
        time.sleep(POLL_INTERVAL_SECONDS)
    fail("Timed out waiting for the media container to finish.")


def publish_container(ig_user_id, page_token, container_id):
    """Publish a finished container. Returns (media_id, permalink)."""
    url = f"{GRAPH_BASE}/{ig_user_id}/media_publish"
    resp = requests.post(
        url,
        data={"creation_id": container_id, "access_token": page_token},
        timeout=60,
    )
    if resp.status_code != 200:
        fail(f"Media publish failed: HTTP {resp.status_code}: {resp.text}")
    media_id = resp.json().get("id")
    if not media_id:
        fail(f"Graph API returned no media id: {resp.text}")

    # Fetch the permalink for the published post.
    resp = requests.get(
        f"{GRAPH_BASE}/{media_id}",
        params={"fields": "permalink", "access_token": page_token},
        timeout=30,
    )
    permalink = resp.json().get("permalink", "") if resp.ok else ""
    return media_id, permalink


def main():
    parser = argparse.ArgumentParser(
        description="Publish a photo to @knowledge.dose.hindi on Instagram.")
    parser.add_argument("--image-url", required=True,
                        help="Public HTTPS URL of the image to post.")
    parser.add_argument("--caption", required=True,
                        help="Caption text for the post.")
    args = parser.parse_args()

    if not args.image_url.startswith("https://"):
        fail("--image-url must be a public HTTPS URL "
             "(Instagram does not accept local files or http URLs).")

    system_token = os.environ.get("META_SYSTEM_USER_TOKEN")
    if not system_token:
        fail("Missing environment variable META_SYSTEM_USER_TOKEN")

    page_token = get_page_token(system_token)
    ig_user_id = get_ig_user_id(page_token)
    print(f"Instagram Business account id resolved.")

    container_id = create_container(ig_user_id, page_token,
                                    args.image_url, args.caption)
    print(f"Media container created: {container_id}")
    wait_for_container(container_id, page_token)
    media_id, permalink = publish_container(ig_user_id, page_token,
                                            container_id)

    print(f"Published! Media ID: {media_id}")
    if permalink:
        print(f"Permalink: {permalink}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
