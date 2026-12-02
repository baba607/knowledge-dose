#!/usr/bin/env python3
"""Temporary public URL for the video, via a GitHub Release asset.

Instagram's API can only fetch the video from a public URL. We create a
release, hand its asset URL to Instagram, then delete the release (and tag)
so no video stays stored on GitHub — exactly the lifecycle the channel
owner asked for.

Two repos can host the temp release:
- the pipeline's own repo (create_public_copy / delete_public_copy) —
  its asset URLs 404 to anonymous fetches while the repo is PRIVATE
  (verified 2026-12-02), so this path is only a last resort;
- the separate PUBLIC host repo (create_public_copy_in_repo /
  delete_public_copy_in_repo with HOST_REPO + VIDEO_HOST_TOKEN) —
  GitHub's CDN serves the asset fast and supports Range requests,
  which is what Meta's fetcher needs. tmpfiles.org failed 8 straight
  times with 2207085 on 2026-12-02, which is why the public repo is
  the FIRST fallback host in run.py now. The main repo stays private;
  only the already-published video file ever sits in the public repo,
  and only until Instagram has fetched it.

Tokens are read at call time and never logged or printed.
"""
import os
import time

import requests

API = "https://api.github.com"

# Separate PUBLIC repo used ONLY as a temporary video host for
# Instagram. It holds no code, no topics, no secrets — just the
# video file, deleted right after Instagram fetches it.
HOST_REPO = "baba607/knowledge-dose-videos"


def _h(token):
    return {
        "Authorization": f"Bearer {token}",
        "Accept": "application/vnd.github+json",
    }


def _create_release(repo, token, video_path):
    """Create a temp release in `repo` and upload video_path to it.

    Returns (release_id, tag, browser_download_url). The tag is
    unique per call (unix timestamp). Raises on any HTTP failure.
    """
    tag = f"tmp-{int(time.time())}"
    r = requests.post(f"{API}/repos/{repo}/releases", headers=_h(token),
                      json={"tag_name": tag, "name": tag, "draft": False,
                            "prerelease": True}, timeout=60)
    r.raise_for_status()
    rel = r.json()
    with open(video_path, "rb") as f:
        up = requests.post(
            rel["upload_url"].split("{")[0],
            headers={**_h(token),
                     "Content-Type": "application/octet-stream"},
            params={"name": "video.mp4"}, data=f, timeout=900,
        )
    up.raise_for_status()
    url = up.json()["browser_download_url"]
    print("temp public URL:", url)
    return rel["id"], tag, url


def _delete_release(repo, token, release_id, tag):
    """Delete a temp release and its tag. Network failures propagate —
    every caller treats a failed cleanup as a non-fatal warning."""
    requests.delete(f"{API}/repos/{repo}/releases/{release_id}",
                    headers=_h(token), timeout=60)
    requests.delete(f"{API}/repos/{repo}/git/refs/tags/{tag}",
                    headers=_h(token), timeout=60)
    print("temp release deleted:", tag)


def create_public_copy_in_repo(repo, token, video_path):
    """Temp public URL for video_path via a release in ANY repo.

    `repo` is "owner/name", `token` must have contents:write on it.
    """
    return _create_release(repo, token, video_path)


def delete_public_copy_in_repo(repo, token, release_id, tag):
    """Delete a temp release (and tag) from ANY repo. Failures
    propagate; callers catch them (cleanup is never a gate)."""
    _delete_release(repo, token, release_id, tag)


def create_public_copy(video_path):
    """Temp public URL via a release in this repo (GH_TOKEN).

    Only a last resort for Instagram: the repo is private, so the
    asset URL 404s for anonymous fetches (Meta fetches anonymously).
    """
    repo = os.environ["GITHUB_REPOSITORY"]  # owner/name, auto-set in Actions
    return _create_release(repo, os.environ["GH_TOKEN"], video_path)


def delete_public_copy(release_id, tag):
    """Delete a temp release (and tag) from this repo. Failures
    propagate; callers catch them (cleanup is never a gate)."""
    repo = os.environ["GITHUB_REPOSITORY"]
    _delete_release(repo, os.environ["GH_TOKEN"], release_id, tag)
