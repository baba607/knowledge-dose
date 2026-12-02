#!/usr/bin/env python3
"""Offline tests for gh_release.py's host-repo functions.

Mocks requests at the gh_release module boundary: no network, no
secrets. Verifies the release-create / asset-upload / delete calls go
to the repo and token the caller passes (NOT the pipeline repo's env),
and that a token value never appears in any printed output.
"""
import io
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

import requests

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import gh_release  # noqa: E402

REPO = "baba607/knowledge-dose-videos"
TOKEN = "tok-host-123"
URL = ("https://github.com/baba607/knowledge-dose-videos/"
       "releases/download/tmp-1/video.mp4")


def _resp(payload, status=201):
    r = mock.Mock()
    r.status_code = status
    r.json.return_value = payload
    r.raise_for_status.return_value = None
    return r


class Base(unittest.TestCase):
    def setUp(self):
        fd, self.video = tempfile.mkstemp(suffix=".mp4")
        with os.fdopen(fd, "wb") as f:
            f.write(b"FAKEVIDEO")

    def tearDown(self):
        os.remove(self.video)


class TestCreateInRepo(Base):
    def test_create_posts_release_then_uploads_asset(self):
        rel = _resp({"id": 123,
                     "upload_url": "https://uploads.github.com/r/releases/123/assets{?name,label}"})
        up = _resp({"browser_download_url": URL})
        with mock.patch.object(gh_release.requests, "post",
                               side_effect=[rel, up]) as post:
            rid, tag, url = gh_release.create_public_copy_in_repo(
                REPO, TOKEN, self.video)
        self.assertEqual(rid, 123)
        self.assertTrue(tag.startswith("tmp-"))
        self.assertEqual(url, URL)
        # 1) release create — passed repo + passed token, never env.
        self.assertEqual(post.call_args_list[0].args[0],
                         f"https://api.github.com/repos/{REPO}/releases")
        self.assertEqual(
            post.call_args_list[0].kwargs["headers"]["Authorization"],
            f"Bearer {TOKEN}")
        self.assertEqual(
            post.call_args_list[0].kwargs["json"]["tag_name"], tag)
        # 2) asset upload — upload_url base, octet-stream, video.mp4.
        self.assertEqual(post.call_args_list[1].args[0],
                         "https://uploads.github.com/r/releases/123/assets")
        self.assertEqual(
            post.call_args_list[1].kwargs["headers"]["Content-Type"],
            "application/octet-stream")
        self.assertEqual(
            post.call_args_list[1].kwargs["headers"]["Authorization"],
            f"Bearer {TOKEN}")
        self.assertEqual(post.call_args_list[1].kwargs["params"],
                         {"name": "video.mp4"})

    def test_create_ignores_pipeline_repo_env(self):
        # Even with the pipeline repo in the env, the passed repo/token win.
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/other",
                                          "GH_TOKEN": "gh-tok"}):
            rel = _resp({"id": 7,
                         "upload_url": "https://uploads.github.com/x{?name}"})
            up = _resp({"browser_download_url": URL})
            with mock.patch.object(gh_release.requests, "post",
                                   side_effect=[rel, up]) as post:
                gh_release.create_public_copy_in_repo(REPO, TOKEN, self.video)
        self.assertIn(REPO, post.call_args_list[0].args[0])
        self.assertNotIn("owner/other", post.call_args_list[0].args[0])
        self.assertEqual(
            post.call_args_list[0].kwargs["headers"]["Authorization"],
            f"Bearer {TOKEN}")

    def test_create_release_failure_raises(self):
        bad = mock.Mock()
        bad.raise_for_status.side_effect = requests.HTTPError("422")
        with mock.patch.object(gh_release.requests, "post",
                               return_value=bad):
            with self.assertRaises(requests.HTTPError):
                gh_release.create_public_copy_in_repo(REPO, TOKEN, self.video)

    def test_create_upload_failure_raises(self):
        rel = _resp({"id": 123,
                     "upload_url": "https://uploads.github.com/r{?name}"})
        bad = mock.Mock()
        bad.raise_for_status.side_effect = requests.HTTPError("500")
        with mock.patch.object(gh_release.requests, "post",
                               side_effect=[rel, bad]):
            with self.assertRaises(requests.HTTPError):
                gh_release.create_public_copy_in_repo(REPO, TOKEN, self.video)

    def test_token_never_printed(self):
        rel = _resp({"id": 123,
                     "upload_url": "https://uploads.github.com/r{?name}"})
        up = _resp({"browser_download_url": URL})
        buf = io.StringIO()
        with mock.patch.object(gh_release.requests, "post",
                               side_effect=[rel, up]):
            with redirect_stdout(buf):
                gh_release.create_public_copy_in_repo(REPO, TOKEN, self.video)
        self.assertNotIn(TOKEN, buf.getvalue())


class TestDeleteInRepo(Base):
    def test_delete_calls_release_and_tag_endpoints(self):
        with mock.patch.object(gh_release.requests, "delete") as dele:
            gh_release.delete_public_copy_in_repo(REPO, TOKEN, 123, "tmp-9")
        self.assertEqual(len(dele.call_args_list), 2)
        self.assertEqual(dele.call_args_list[0].args[0],
                         f"https://api.github.com/repos/{REPO}/releases/123")
        self.assertEqual(dele.call_args_list[1].args[0],
                         f"https://api.github.com/repos/{REPO}/git/refs/tags/tmp-9")
        for call in dele.call_args_list:
            self.assertEqual(call.kwargs["headers"]["Authorization"],
                             f"Bearer {TOKEN}")

    def test_delete_failure_propagates(self):
        # Cleanup failure propagates (callers catch it — see
        # run.py's finally blocks, which record it as a warning).
        with mock.patch.object(gh_release.requests, "delete",
                               side_effect=requests.ConnectionError("down")):
            with self.assertRaises(requests.ConnectionError):
                gh_release.delete_public_copy_in_repo(REPO, TOKEN, 123,
                                                      "tmp-9")


class TestEnvWrappers(Base):
    """create_public_copy / delete_public_copy read the pipeline env."""

    def test_create_wrapper_reads_env(self):
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/repo",
                                          "GH_TOKEN": "gh-tok"}):
            rel = _resp({"id": 5,
                         "upload_url": "https://uploads.github.com/y{?name}"})
            up = _resp({"browser_download_url": URL})
            with mock.patch.object(gh_release.requests, "post",
                                   side_effect=[rel, up]) as post:
                rid, tag, url = gh_release.create_public_copy(self.video)
        self.assertEqual(rid, 5)
        self.assertEqual(url, URL)
        self.assertEqual(post.call_args_list[0].args[0],
                         "https://api.github.com/repos/owner/repo/releases")
        self.assertEqual(
            post.call_args_list[0].kwargs["headers"]["Authorization"],
            "Bearer gh-tok")

    def test_delete_wrapper_reads_env(self):
        with mock.patch.dict(os.environ, {"GITHUB_REPOSITORY": "owner/repo",
                                          "GH_TOKEN": "gh-tok"}):
            with mock.patch.object(gh_release.requests, "delete") as dele:
                gh_release.delete_public_copy(5, "tmp-4")
        self.assertEqual(dele.call_args_list[0].args[0],
                         "https://api.github.com/repos/owner/repo/releases/5")
        self.assertEqual(
            dele.call_args_list[0].kwargs["headers"]["Authorization"],
            "Bearer gh-tok")

    def test_host_repo_constant(self):
        self.assertEqual(gh_release.HOST_REPO,
                         "baba607/knowledge-dose-videos")


if __name__ == "__main__":
    unittest.main()
