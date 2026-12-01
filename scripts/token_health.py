#!/usr/bin/env python3
"""Token health checker for the Knowledge Dose automation.

Checks, without ever printing a token value:
  1. Meta system-user token — calls GET /v27.0/me?fields=id,name with the
     token and GETs the Knowledge Dose Page. The token is a system-user token
     created with "Never" expiry, so expiry is reported as
     "Never (system-user token)" — a documented constant, not a live value.
     (A full /debug_token call needs an app access token, which requires the
     app secret; the app secret is deliberately NOT stored anywhere, so the
     live checks below are used instead.)
  2. YouTube refresh token — exchanges it for a fresh access token and calls
     channels?part=snippet&mine=true; confirms the Knowledge Dose channel.

Prints a clear PASS/FAIL per service and exits non-zero if any check fails.

Required env vars:
    META_SYSTEM_USER_TOKEN, META_APP_ID, YOUTUBE_CLIENT_ID,
    YOUTUBE_CLIENT_SECRET, YOUTUBE_REFRESH_TOKEN, YOUTUBE_CHANNEL_ID.
"""

import os
import sys

import requests
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials

GRAPH_API_VERSION = "v27.0"
GRAPH_BASE = f"https://graph.facebook.com/{GRAPH_API_VERSION}"
# Graph API ID of the Knowledge Dose Page (web profile canonical ID is
# 61596919598658; API calls must use this one).
PAGE_ID = "1403609802846808"
EXPECTED_PAGE_NAME = "Knowledge Dose"
META_TOKEN_EXPIRY = "Never (system-user token)"

YOUTUBE_UPLOAD_SCOPE = "https://www.googleapis.com/auth/youtube.upload"
YOUTUBE_READONLY_SCOPE = "https://www.googleapis.com/auth/youtube.readonly"
TOKEN_URI = "https://oauth2.googleapis.com/token"


def check_meta(system_token, app_id):
    """Verify the Meta system-user token. Returns (ok, detail)."""
    try:
        resp = requests.get(
            f"{GRAPH_BASE}/me",
            params={"fields": "id,name", "access_token": system_token},
            timeout=30,
        )
    except requests.RequestException as exc:
        return False, f"network error calling /me: {exc}"
    if resp.status_code != 200:
        return False, f"/me returned HTTP {resp.status_code}: {resp.text}"
    me = resp.json()
    if str(me.get("id")) != app_id and me.get("name") is None:
        return False, f"/me returned unexpected data: {me}"

    try:
        resp = requests.get(
            f"{GRAPH_BASE}/{PAGE_ID}",
            params={"fields": "name", "access_token": system_token},
            timeout=30,
        )
    except requests.RequestException as exc:
        return False, f"network error fetching Page: {exc}"
    if resp.status_code != 200:
        return False, (f"Page lookup returned HTTP {resp.status_code}: "
                       f"{resp.text}")
    page = resp.json()
    if page.get("name") != EXPECTED_PAGE_NAME:
        return False, (f"Page name mismatch: got {page.get('name')!r}, "
                       f"expected {EXPECTED_PAGE_NAME!r}")
    return True, (f"token works (app id {app_id}); Page "
                  f"'{page['name']}' reachable; "
                  f"expiry: {META_TOKEN_EXPIRY}")


def check_youtube(client_id, client_secret, refresh_token,
                  expected_channel_id):
    """Verify the YouTube refresh token. Returns (ok, detail)."""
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
        return False, f"refresh token exchange failed: {exc}"
    if not creds.token:
        return False, "refresh token exchange returned no access token"

    try:
        resp = requests.get(
            "https://www.googleapis.com/youtube/v3/channels",
            params={"part": "snippet", "mine": "true"},
            headers={"Authorization": f"Bearer {creds.token}"},
            timeout=30,
        )
    except requests.RequestException as exc:
        return False, f"network error calling channels.list: {exc}"
    if resp.status_code != 200:
        return False, (f"channels.list returned HTTP {resp.status_code}: "
                       f"{resp.text}")
    items = resp.json().get("items", [])
    if not items:
        return False, "channels.list returned no channel for this account"
    channel = items[0]
    if channel.get("id") != expected_channel_id:
        return False, (f"channel id mismatch: got {channel.get('id')}, "
                       f"expected {expected_channel_id}")
    title = channel.get("snippet", {}).get("title")
    return True, (f"refresh token works; channel '{title}' "
                  f"({expected_channel_id}) reachable; refresh token does "
                  f"not expire while in use (revoke to invalidate)")


def main():
    missing = []
    env = {}
    for name in ("META_SYSTEM_USER_TOKEN", "META_APP_ID",
                 "YOUTUBE_CLIENT_ID", "YOUTUBE_CLIENT_SECRET",
                 "YOUTUBE_REFRESH_TOKEN", "YOUTUBE_CHANNEL_ID"):
        value = os.environ.get(name)
        if not value:
            missing.append(name)
        env[name] = value
    if missing:
        print(f"FAIL: missing environment variable(s): "
              f"{', '.join(missing)}")
        return 1

    results = []

    print("[Meta] Checking system-user token...")
    ok, detail = check_meta(env["META_SYSTEM_USER_TOKEN"],
                            env["META_APP_ID"])
    print(f"[Meta] {'PASS' if ok else 'FAIL'}: {detail}")
    results.append(ok)

    print("[YouTube] Checking refresh token...")
    ok, detail = check_youtube(env["YOUTUBE_CLIENT_ID"],
                               env["YOUTUBE_CLIENT_SECRET"],
                               env["YOUTUBE_REFRESH_TOKEN"],
                               env["YOUTUBE_CHANNEL_ID"])
    print(f"[YouTube] {'PASS' if ok else 'FAIL'}: {detail}")
    results.append(ok)

    if all(results):
        print("All token checks PASSED.")
        return 0
    print("One or more token checks FAILED.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
