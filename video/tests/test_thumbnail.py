#!/usr/bin/env python3
"""Offline tests for thumbnail.py — rembg is NOT installed in the test
env, so the plain-photo path is exercised directly; the rembg path is
tested with a fake rembg module injected into sys.modules. No network.
"""
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

import numpy as np

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import thumbnail  # noqa: E402
from PIL import Image  # noqa: E402


def _photo(path, w=1080, h=1920):
    img = Image.new("RGB", (w, h), (30, 90, 160))
    img.save(path, "JPEG")
    return path


def _fake_rembg_module():
    """remove() returns an RGBA image whose opaque part is a centred
    rectangle (~30% of the frame) — a plausible subject cut-out."""
    mod = types.ModuleType("rembg")

    def remove(image):
        w, h = image.size
        arr = np.zeros((h, w, 4), dtype="uint8")
        arr[h // 4:3 * h // 4, w // 3:2 * w // 3, 3] = 255
        arr[h // 4:3 * h // 4, w // 3:2 * w // 3, 0] = 200
        return Image.fromarray(arr, "RGBA")

    mod.remove = remove
    return mod


class TestSubjectUsable(unittest.TestCase):
    def test_full_frame_is_not_a_subject(self):
        img = Image.new("RGBA", (100, 100), (255, 0, 0, 255))
        self.assertFalse(thumbnail._subject_usable(img))

    def test_empty_cutout_is_not_a_subject(self):
        img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        self.assertFalse(thumbnail._subject_usable(img))

    def test_partial_cutout_is_usable(self):
        img = Image.new("RGBA", (100, 100), (0, 0, 0, 0))
        px = img.load()
        for x in range(30, 70):
            for y in range(30, 70):
                px[x, y] = (255, 0, 0, 255)
        self.assertTrue(thumbnail._subject_usable(img))


class TestComposeThumbnail(unittest.TestCase):
    def test_plain_photo_fallback_is_1280x720(self):
        with tempfile.TemporaryDirectory() as d:
            src = _photo(os.path.join(d, "frame.jpg"))
            out = os.path.join(d, "thumbnail.jpg")
            # rembg not installed here -> plain fallback path.
            self.assertEqual(thumbnail.compose_thumbnail(
                src, "शहद का रहस्य", out), out)
            self.assertTrue(os.path.exists(out))
            with Image.open(out) as im:
                self.assertEqual(im.size, (1280, 720))

    def test_rembg_cutout_path_is_1280x720(self):
        with tempfile.TemporaryDirectory() as d:
            src = _photo(os.path.join(d, "frame.jpg"))
            out = os.path.join(d, "thumbnail.jpg")
            with mock.patch.dict(sys.modules,
                                {"rembg": _fake_rembg_module()}):
                self.assertEqual(thumbnail.compose_thumbnail(
                    src, "ऑक्टोपस के तीन दिल", out), out)
            with Image.open(out) as im:
                self.assertEqual(im.size, (1280, 720))

    def test_rembg_failure_falls_back_to_plain(self):
        bad = types.ModuleType("rembg")
        bad.remove = mock.Mock(side_effect=RuntimeError("model missing"))
        with tempfile.TemporaryDirectory() as d:
            src = _photo(os.path.join(d, "frame.jpg"))
            out = os.path.join(d, "thumbnail.jpg")
            with mock.patch.dict(sys.modules, {"rembg": bad}):
                self.assertEqual(thumbnail.compose_thumbnail(
                    src, "Test title", out), out)
            with Image.open(out) as im:
                self.assertEqual(im.size, (1280, 720))

    def test_missing_frame_returns_none(self):
        self.assertIsNone(thumbnail.compose_thumbnail(
            "/nonexistent/frame.jpg", "T", "/tmp/thumb-x.jpg"))

    def test_empty_title_still_builds(self):
        with tempfile.TemporaryDirectory() as d:
            src = _photo(os.path.join(d, "frame.jpg"))
            out = os.path.join(d, "thumbnail.jpg")
            self.assertEqual(thumbnail.compose_thumbnail(src, "", out), out)


class TestBuildThumbnail(unittest.TestCase):
    def test_from_photo(self):
        with tempfile.TemporaryDirectory() as d:
            src = _photo(os.path.join(d, "img.jpg"))
            out = os.path.join(d, "thumbnail.jpg")
            got = thumbnail.build_thumbnail(photo_path=src, title="Test",
                                            out_path=out)
            self.assertEqual(got, out)
            self.assertTrue(os.path.exists(out))

    def test_no_source_returns_none(self):
        self.assertIsNone(thumbnail.build_thumbnail(
            title="T", out_path="/tmp/thumb-y.jpg"))

    def test_garbage_video_returns_none(self):
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, "bad.mp4")
            with open(bad, "wb") as f:
                f.write(b"not a video at all")
            out = os.path.join(d, "thumbnail.jpg")
            self.assertIsNone(thumbnail.build_thumbnail(
                video_path=bad, title="T", out_path=out))
            self.assertFalse(os.path.exists(out))

    def test_frame_extract_failure_returns_none(self):
        with mock.patch.object(thumbnail, "extract_frame",
                               return_value=None):
            self.assertIsNone(thumbnail.build_thumbnail(
                video_path="/tmp/x.mp4", title="T",
                out_path="/tmp/thumb-z.jpg"))


if __name__ == "__main__":
    unittest.main()
