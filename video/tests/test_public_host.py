#!/usr/bin/env python3
"""Offline tests for video/scripts/public_host.py (host chain).

The host chain is tmpfiles.org first, catbox.moe second (2026-12-02:
catbox failed HTTP 412 on the runner for 9-19 MB videos and timed out
locally on a 9.2 MB upload; 0x0.st has uploads disabled and
litterbox.catbox.moe resets connections — tmpfiles.org was verified
with REAL 9.2 MB and 9.5 MB video files: HTTP 200, direct URL, ~16-20 s).
All network calls are mocked here; the real uploads were proven by
hand, not by this suite.
"""
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import requests  # noqa: E402

# NOTE: test_pipeline.py stubs "public_host" in sys.modules (its run.py
# tests need the stub). Pop it so the import below loads the real file;
# test order is alphabetical, so the stub is already installed by the
# time this module loads.
sys.modules.pop("public_host", None)
import public_host  # noqa: E402

TMPFILES_URL = "https://tmpfiles.org/abc123/video.mp4"
CATBOX_URL = "https://files.catbox.moe/abc123.mp4"


class FakeResp:
    def __init__(self, status_code, text="", payload=None):
        self.status_code = status_code
        self.text = text
        self._payload = payload

    def json(self):
        if self._payload is None:
            raise ValueError("no JSON here")
        return self._payload


class Base(unittest.TestCase):
    def setUp(self):
        fd, self.path = tempfile.mkstemp(suffix=".mp4")
        with os.fdopen(fd, "wb") as f:
            f.write(b"V" * 1024)
        self.calls = []

    def tearDown(self):
        os.remove(self.path)

    def _fake_post(self, mapping):
        """mapping: host substring -> FakeResp or Exception (raised)."""
        def fake(url, **kwargs):
            self.calls.append(url)
            for key, resp in mapping.items():
                if key in url:
                    if isinstance(resp, Exception):
                        raise resp
                    return resp
            raise AssertionError(f"unexpected POST to {url}")
        return fake

    def _patch_post(self, mapping):
        p = mock.patch.object(public_host.requests, "post",
                              side_effect=self._fake_post(mapping))
        p.start()
        self.addCleanup(p.stop)
        s = mock.patch.object(public_host.time, "sleep")
        s.start()
        self.addCleanup(s.stop)


class TestUploadChain(Base):
    def test_tmpfiles_success_returns_url_catbox_not_called(self):
        self._patch_post({
            "tmpfiles.org": FakeResp(200, payload={
                "status": "success",
                "data": {"url": TMPFILES_URL}}),
        })
        url = public_host.upload(self.path)
        self.assertEqual(url, TMPFILES_URL)
        self.assertEqual(len(self.calls), 1)
        self.assertIn("tmpfiles.org", self.calls[0])

    def test_tmpfiles_failure_falls_back_to_catbox(self):
        self._patch_post({
            "tmpfiles.org": FakeResp(500, text="boom"),
            "catbox.moe": FakeResp(200, text=CATBOX_URL),
        })
        url = public_host.upload(self.path)
        self.assertEqual(url, CATBOX_URL)
        tmp_calls = [c for c in self.calls if "tmpfiles.org" in c]
        cat_calls = [c for c in self.calls if "catbox.moe" in c]
        self.assertEqual(len(tmp_calls), 2)  # 1 retry, then give up
        self.assertEqual(len(cat_calls), 1)

    def test_both_fail_raises_runtime_error(self):
        self._patch_post({
            "tmpfiles.org": FakeResp(500, text="boom"),
            "catbox.moe": FakeResp(412, text="Invalid uploader"),
        })
        with self.assertRaises(RuntimeError) as cm:
            public_host.upload(self.path)
        msg = str(cm.exception)
        self.assertIn("tmpfiles.org", msg)
        self.assertIn("catbox", msg)
        tmp_calls = [c for c in self.calls if "tmpfiles.org" in c]
        cat_calls = [c for c in self.calls if "catbox.moe" in c]
        self.assertEqual(len(tmp_calls), 2)
        self.assertEqual(len(cat_calls), 1)  # 412 is not retried

    def test_tmpfiles_bad_reply_falls_back_to_catbox(self):
        self._patch_post({
            "tmpfiles.org": FakeResp(200, payload={"status": "error"}),
            "catbox.moe": FakeResp(200, text=CATBOX_URL),
        })
        url = public_host.upload(self.path)
        self.assertEqual(url, CATBOX_URL)
        tmp_calls = [c for c in self.calls if "tmpfiles.org" in c]
        self.assertEqual(len(tmp_calls), 1)  # unusable reply: no retry

    def test_tmpfiles_network_error_retried_then_catbox(self):
        self._patch_post({
            "tmpfiles.org": requests.ConnectionError("reset by peer"),
            "catbox.moe": FakeResp(200, text=CATBOX_URL),
        })
        url = public_host.upload(self.path)
        self.assertEqual(url, CATBOX_URL)
        tmp_calls = [c for c in self.calls if "tmpfiles.org" in c]
        self.assertEqual(len(tmp_calls), 2)

    def test_tmpfiles_non_mp4_url_rejected(self):
        self._patch_post({
            "tmpfiles.org": FakeResp(200, payload={
                "status": "success",
                "data": {"url": "https://tmpfiles.org/abc123/video.txt"}}),
            "catbox.moe": FakeResp(200, text=CATBOX_URL),
        })
        url = public_host.upload(self.path)
        self.assertEqual(url, CATBOX_URL)


if __name__ == "__main__":
    unittest.main()
