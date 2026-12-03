#!/usr/bin/env python3
"""Offline tests for publish_yt thumbnail setting — the YouTube client
is fully mocked; no network, no credentials.

NOTE: the real publish_yt.py is loaded via importlib under a unique
name — test_pipeline.py installs a FAKE publish_yt stub into
sys.modules at import time, so a plain `import publish_yt` here would
get the stub (no set_thumbnail). Same pattern as test_encode_ig.py.
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)


def _load_real():
    spec = importlib.util.spec_from_file_location(
        "publish_yt_real", os.path.join(SCRIPTS, "publish_yt.py"))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


publish_yt = _load_real()


class _FakeReq:
    def __init__(self, resp):
        self._resp = resp

    def next_chunk(self):
        return (None, self._resp)

    def execute(self):
        return {"id": "thumb-ok"}


class _FakeVideos:
    def insert(self, **kwargs):
        return _FakeReq({"id": "VID123"})


class _FakeThumbs:
    def __init__(self):
        self.set_calls = []
        self.fail = False

    def set(self, **kwargs):
        self.set_calls.append(kwargs)
        if self.fail:
            raise RuntimeError("thumbnails.set boom")
        return _FakeReq({})


class _FakeYt:
    def __init__(self):
        self._thumbs = _FakeThumbs()

    def videos(self):
        return _FakeVideos()

    def thumbnails(self):
        return self._thumbs


class TestSetThumbnail(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.video = os.path.join(self.tmp.name, "video.mp4")
        with open(self.video, "wb") as f:
            f.write(b"fake-video")
        self.yt = _FakeYt()

    def _thumb(self):
        p = os.path.join(self.tmp.name, "thumbnail.jpg")
        with open(p, "wb") as f:
            f.write(b"fake-jpg")
        return p

    def test_no_thumbnail_file_skips_silently(self):
        publish_yt.set_thumbnail(self.yt, "VID123", self.video)
        self.assertEqual(self.yt._thumbs.set_calls, [])

    def test_thumbnail_set_when_file_exists(self):
        self._thumb()
        publish_yt.set_thumbnail(self.yt, "VID123", self.video)
        self.assertEqual(len(self.yt._thumbs.set_calls), 1)
        self.assertEqual(self.yt._thumbs.set_calls[0]["videoId"], "VID123")

    def test_thumbnail_failure_never_raises(self):
        self._thumb()
        self.yt._thumbs.fail = True
        # Must not raise — the upload already succeeded.
        publish_yt.set_thumbnail(self.yt, "VID123", self.video)
        self.assertEqual(len(self.yt._thumbs.set_calls), 1)


class TestPublishSetsThumbnail(unittest.TestCase):
    def _run_publish(self, with_thumb):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        video = os.path.join(tmp.name, "video.mp4")
        with open(video, "wb") as f:
            f.write(b"fake-video")
        if with_thumb:
            with open(os.path.join(tmp.name, "thumbnail.jpg"), "wb") as f:
                f.write(b"fake-jpg")
        yt = _FakeYt()
        env = {"YOUTUBE_REFRESH_TOKEN": "r",
               "YOUTUBE_CLIENT_ID": "c", "YOUTUBE_CLIENT_SECRET": "s"}
        with mock.patch.dict(os.environ, env):
            with mock.patch.object(publish_yt, "build",
                                  return_value=yt):
                vid = publish_yt.publish(video, "Title", "Desc", ["t"])
        return vid, yt

    def test_publish_returns_video_id_and_sets_thumbnail(self):
        vid, yt = self._run_publish(with_thumb=True)
        self.assertEqual(vid, "VID123")
        self.assertEqual(len(yt._thumbs.set_calls), 1)

    def test_publish_without_thumbnail_still_returns_id(self):
        vid, yt = self._run_publish(with_thumb=False)
        self.assertEqual(vid, "VID123")
        self.assertEqual(yt._thumbs.set_calls, [])


if __name__ == "__main__":
    unittest.main()
