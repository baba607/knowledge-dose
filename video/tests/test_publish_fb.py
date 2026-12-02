#!/usr/bin/env python3
"""Offline tests for publish_fb.video_source_url — no network, no
secrets. Graph API calls are mocked; the helper must resolve the
Facebook video's direct source URL (for Instagram) or return None so
the caller falls back to the temp-release URL path.
"""
import contextlib
import io
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

# NOTE: test_pipeline.py stubs "publish_fb" in sys.modules (its run.py
# tests need the stub). Pop it so the import below loads the real file;
# test order is alphabetical, so the stub is already installed by the
# time this module loads.
sys.modules.pop("publish_fb", None)
import publish_fb  # noqa: E402


class FakeResponse:
    def __init__(self, status_code, payload):
        self.status_code = status_code
        self._payload = payload

    def json(self):
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"HTTP {self.status_code}")


class TestVideoSourceUrl(unittest.TestCase):
    FB_MP4 = ("https://video.xx.fbcdn.net/v/t42.1790-2/123456.mp4"
              "?oh=abc&oe=def")

    def setUp(self):
        self.env = mock.patch.dict(os.environ,
                                   {"META_SYSTEM_USER_TOKEN": "SYS-TOKEN"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.calls = []
        # Per-fields canned responses; tests override as needed.
        self.source_resp = {"source": self.FB_MP4}
        self.attach_resp = {"attachments": {"data": []}}
        self.source_error = None  # exception to raise, or None
        self.attach_error = None

    def _fake_get(self, url, params=None, timeout=None):
        self.calls.append((url, (params or {}).get("fields")))
        fields = (params or {}).get("fields")
        if fields == "access_token":
            return FakeResponse(200, {"access_token": "PAGE-TOKEN"})
        if fields == "source":
            if self.source_error is not None:
                raise self.source_error
            return FakeResponse(200, self.source_resp)
        if fields and fields.startswith("attachments"):
            if self.attach_error is not None:
                raise self.attach_error
            return FakeResponse(200, self.attach_resp)
        return FakeResponse(404, {})

    def _run(self, video_id="987654321"):
        with mock.patch.object(publish_fb.requests, "get",
                               side_effect=self._fake_get):
            return publish_fb.video_source_url(video_id)

    def test_source_field_used_no_attachments_call(self):
        self.assertEqual(self._run(), self.FB_MP4)
        fields = [f for _, f in self.calls]
        self.assertIn("source", fields)
        self.assertFalse(any((f or "").startswith("attachments")
                             for f in fields))

    def test_source_missing_falls_back_to_attachments(self):
        self.source_resp = {}
        self.attach_resp = {"attachments": {"data": [
            {"type": "photo",
             "media": {"source": "https://x.fbcdn.net/thumb.jpg"}},
            {"type": "video",
             "media": {"source": self.FB_MP4}}]}}
        self.assertEqual(self._run(), self.FB_MP4)

    def test_non_mp4_source_rejected_attachments_used(self):
        # A thumbnail .jpg is not a video URL: keep looking.
        self.source_resp = {"source": "https://x.fbcdn.net/thumb.jpg"}
        self.attach_resp = {"attachments": {"data": [
            {"type": "video", "media": {"source": self.FB_MP4}}]}}
        self.assertEqual(self._run(), self.FB_MP4)

    def test_nothing_resolvable_returns_none(self):
        self.source_resp = {}
        self.attach_resp = {"attachments": {"data": []}}
        self.assertIsNone(self._run())

    def test_api_errors_return_none_not_raise(self):
        self.source_error = RuntimeError("network down")
        self.attach_error = RuntimeError("network down")
        self.assertIsNone(self._run())

    def test_empty_video_id_makes_no_request(self):
        self.assertIsNone(self._run(video_id=""))
        self.assertIsNone(self._run(video_id=None))
        self.assertEqual(self.calls, [])


class TestUploadUnpublishedVideo(unittest.TestCase):
    """upload_unpublished_video: the normalized file goes to the Page
    as an UNPUBLISHED video (published=false) so Instagram can fetch
    its Meta-hosted source URL. The token must never be logged."""

    PAGE_ID = "1403609802846808"

    def setUp(self):
        self.env = mock.patch.dict(os.environ,
                                   {"META_SYSTEM_USER_TOKEN": "SYS-TOKEN"})
        self.env.start()
        self.addCleanup(self.env.stop)
        fd, self.path = tempfile.mkstemp(suffix=".mp4")
        with os.fdopen(fd, "wb") as f:
            f.write(b"FAKEVIDEO")
        self.addCleanup(os.remove, self.path)
        self.post_calls = []
        self.get_calls = []
        self.post_resp = {"id": "555"}

    def _fake_get(self, url, params=None, timeout=None):
        self.get_calls.append((url, (params or {}).get("fields")))
        if (params or {}).get("fields") == "access_token":
            return FakeResponse(200, {"access_token": "PAGE-TOKEN"})
        return FakeResponse(404, {})

    def _fake_post(self, url, files=None, data=None, params=None,
                   timeout=None):
        self.post_calls.append({
            "url": url,
            "file_keys": sorted((files or {}).keys()),
            "data": dict(data or {}),
            "params": dict(params or {}),
        })
        return FakeResponse(200 if "id" in self.post_resp else 400,
                            self.post_resp)

    def _run(self, page_token="PAGE-TOKEN", title="T",
             description="d"):
        with mock.patch.object(publish_fb.requests, "get",
                               side_effect=self._fake_get), \
             mock.patch.object(publish_fb.requests, "post",
                               side_effect=self._fake_post):
            return publish_fb.upload_unpublished_video(
                self.PAGE_ID, self.path, page_token, title, description)

    def test_success_returns_id_and_posts_unpublished(self):
        self.assertEqual(self._run(), "555")
        self.assertEqual(len(self.post_calls), 1)
        call = self.post_calls[0]
        self.assertEqual(call["url"],
                         f"https://graph.facebook.com/v27.0/{self.PAGE_ID}/videos")
        self.assertEqual(call["file_keys"], ["source"])
        self.assertEqual(call["data"]["published"], "false")
        self.assertEqual(call["data"]["title"], "T")
        self.assertEqual(call["data"]["description"], "d")
        self.assertEqual(call["params"], {"access_token": "PAGE-TOKEN"})
        self.assertEqual(self.get_calls, [])  # token passed in: no fetch

    def test_description_omitted_when_none(self):
        self._run(description=None)
        self.assertNotIn("description", self.post_calls[0]["data"])
        self.assertEqual(self.post_calls[0]["data"]["published"], "false")

    def test_missing_id_raises(self):
        self.post_resp = {}
        with self.assertRaises(RuntimeError):
            self._run()

    def test_http_error_raises(self):
        self.post_resp = {"error": {"message": "bad upload"}}
        with self.assertRaises(RuntimeError):
            self._run()

    def test_none_page_token_fetches_one(self):
        # run.py passes None: the token is fetched from the system-user
        # token, exactly like publish() does.
        self.assertEqual(self._run(page_token=None), "555")
        self.assertEqual(self.post_calls[0]["params"],
                         {"access_token": "PAGE-TOKEN"})
        self.assertTrue(any(f == "access_token"
                            for _, f in self.get_calls))

    def test_token_never_logged(self):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            self._run()
        self.assertNotIn("PAGE-TOKEN", buf.getvalue())
        self.assertNotIn("SYS-TOKEN", buf.getvalue())
        self.assertIn("555", buf.getvalue())  # only the video id is logged


if __name__ == "__main__":
    unittest.main()
