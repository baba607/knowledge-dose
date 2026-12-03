#!/usr/bin/env python3
"""Offline tests: the final video encode must be Instagram-safe.

Instagram's Reels processor rejects files with (error 2207076,
2026-12-02): yuvj420p full-range pixels, 24 kHz mono audio, and a
moov atom at the END of the file. The final encode in make_video.py
must therefore always use: -pix_fmt yuv420p -r 30
-movflags +faststart -ar 48000 -ac 2 — in BOTH branches (with and
without background music).

Everything here is offline: make_video.sh is patched to record calls
and just create the output file; TTS, captions, image fetching and
music are stubbed so build() reaches the final encode in seconds.
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)


def _load(name, filename):
    spec = importlib.util.spec_from_file_location(
        name, os.path.join(SCRIPTS, filename))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


make_video = _load("make_video_encode_ig_test", "make_video.py")

REQUIRED_FLAGS = ("-pix_fmt", "yuv420p", "-color_range", "tv",
                  "-ar", "48000", "-ac", "2",
                  "-movflags", "+faststart")
# The range conversion also lives INSIDE the filter chain: -pix_fmt
# alone is ignored when a filtergraph feeds the encoder, and
# format=yuv420p alone leaves color_range=pc — both proven by repro
# 2026-12-02. So the chain must contain this substring too.
REQUIRED_FILTER = "format=yuv420p"


class EncodeIgBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="encode-ig-test-")
        self.calls = []
        self.music = None
        # Two fake "photos" so plan_media builds image segments.
        self.images = []
        for i in range(2):
            p = os.path.join(self.tmp, f"img{i}.jpg")
            with open(p, "wb") as f:
                f.write(b"fake-jpg")
            self.images.append(p)
        # Fake subtitle file for choose_captions.
        self.sub = os.path.join(self.tmp, "caps.srt")
        with open(self.sub, "w", encoding="utf-8") as f:
            f.write("1\n00:00:00,000 --> 00:00:02,000\ntest\n")
        # Fake music file for the with-music branch.
        self.music_path = os.path.join(self.tmp, "music.mp3")
        with open(self.music_path, "wb") as f:
            f.write(b"fake-mp3")

    def _fake_sh(self, cmd):
        self.calls.append(list(cmd))
        if cmd and cmd[0] == "ffmpeg":
            # The last argument is always the output file.
            with open(cmd[-1], "wb") as f:
                f.write(b"fake-out")
        return ""

    def _run_build(self, duration=10.0, clips=None):
        topic = {"id": "t1", "title": "Test topic",
                 "hook": "Test hook", "script": "Ek chhota test script.",
                 "image_query": "test", "stock_query": "test"}
        patches = [
            mock.patch.object(make_video, "sh", self._fake_sh),
            mock.patch.object(make_video, "synthesize_sentences",
                              lambda *a: (duration, [])),
            mock.patch.object(make_video, "choose_captions",
                              lambda *a: (self.sub, False)),
            mock.patch.object(make_video, "fetch_images",
                              lambda *a, **k: list(self.images)),
            mock.patch.object(make_video, "fetch_music",
                              lambda *a, **k: self.music),
            mock.patch.object(make_video, "hook_filter",
                              lambda *a: ""),
            # build() now fetches clips whenever stock_query is set
            # (free no-key providers) — keep this test offline.
            mock.patch.object(make_video.stock_media, "fetch_clips",
                              lambda *a, **k: list(clips or [])),
        ]
        for p in patches:
            p.start()
        self.addCleanup(lambda: [p.stop() for p in patches])
        out = make_video.build(topic, os.path.join(self.tmp, "work"))
        return out

    def _seg_durations(self):
        """{-t value per segN.mp4} from the recorded ffmpeg calls."""
        durs = {}
        for c in self.calls:
            if not c or c[0] != "ffmpeg":
                continue
            out = c[-1]
            base = os.path.basename(out)
            if base.startswith("seg") and base.endswith(".mp4"):
                durs[base] = c[c.index("-t") + 1]
        return durs

    def _final_encode_call(self):
        ffmpeg_calls = [c for c in self.calls if c and c[0] == "ffmpeg"]
        self.assertTrue(ffmpeg_calls, "no ffmpeg call was recorded")
        final = ffmpeg_calls[-1]
        self.assertTrue(final[-1].endswith("video.mp4"),
                        f"last ffmpeg call does not write video.mp4: {final}")
        for flag in REQUIRED_FLAGS:
            self.assertIn(flag, final,
                          f"missing {flag} in final encode: {final}")
        self.assertTrue(any(REQUIRED_FILTER in arg for arg in final),
                        f"missing {REQUIRED_FILTER} in filter chain: {final}")
        return final


class TestFinalEncodeIgSafe(EncodeIgBase):
    def test_no_music_branch_is_instagram_safe(self):
        self.music = None
        self._run_build()
        final = self._final_encode_call()
        self.assertIn("-vf", final)

    def test_music_branch_is_instagram_safe(self):
        self.music = {"path": self.music_path, "credit": "Test Music"}
        self._run_build()
        final = self._final_encode_call()
        self.assertIn("-filter_complex", final)


class TestClipSegmentCap(EncodeIgBase):
    def test_clip_segment_capped_at_6s(self):
        # 20s narration, 2 photos + 1 clip -> 3 segments of 6.67s.
        # The clip is capped at 6.00s and the 0.67s leftover goes to
        # the two photo segments (7.00s each) — total stays 20s.
        clip = os.path.join(self.tmp, "clip0.mp4")
        with open(clip, "wb") as f:
            f.write(b"fake-clip")
        self._run_build(duration=20.0, clips=[clip])
        durs = self._seg_durations()
        self.assertEqual(durs.get("seg0.mp4"), "7.00")
        self.assertEqual(durs.get("seg1.mp4"), "6.00")
        self.assertEqual(durs.get("seg2.mp4"), "7.00")

    def test_clip_audio_muted(self):
        clip = os.path.join(self.tmp, "clip0.mp4")
        with open(clip, "wb") as f:
            f.write(b"fake-clip")
        self._run_build(duration=20.0, clips=[clip])
        clip_calls = [c for c in self.calls
                      if c and c[0] == "ffmpeg"
                      and c[-1].endswith("seg1.mp4")]
        self.assertEqual(len(clip_calls), 1)
        self.assertIn("-an", clip_calls[0])

    def test_short_clip_segment_not_capped(self):
        # 10s narration -> 3.33s segments, under the cap: no change.
        clip = os.path.join(self.tmp, "clip0.mp4")
        with open(clip, "wb") as f:
            f.write(b"fake-clip")
        self._run_build(duration=10.0, clips=[clip])
        durs = self._seg_durations()
        self.assertEqual(durs.get("seg1.mp4"), "3.33")

    def test_bad_clip_falls_back_to_photo_not_build_failure(self):
        # A clip that fails to encode must NOT kill the build: its
        # segment is rebuilt from a photo (Ken Burns, old path) and
        # the video still completes with the same durations.
        clip = os.path.join(self.tmp, "clip0.mp4")
        with open(clip, "wb") as f:
            f.write(b"fake-clip")
        with mock.patch.object(
                make_video, "seg_from_clip",
                side_effect=RuntimeError("ffmpeg boom")):
            out = self._run_build(duration=10.0, clips=[clip])
        self.assertTrue(os.path.exists(out["video"]))
        seg1 = os.path.join(self.tmp, "work", "seg1.mp4")
        self.assertTrue(os.path.exists(seg1))
        # seg1 was built by seg_from_image (zoompan), not seg_from_clip.
        seg1_calls = [c for c in self.calls
                      if c and c[0] == "ffmpeg"
                      and c[-1].endswith("seg1.mp4")]
        self.assertEqual(len(seg1_calls), 1)
        self.assertIn("-loop", seg1_calls[0])
        self.assertTrue(any("zoompan" in a for a in seg1_calls[0]))
        durs = self._seg_durations()
        self.assertEqual(durs.get("seg1.mp4"), "3.33")


class TestImageFallbackChain(EncodeIgBase):
    """Commons < 2 photos -> Openverse, then Cloudflare, then
    Pollinations — in that order, stopping as soon as 2 are reached."""

    def _fake_img(self, name):
        p = os.path.join(self.tmp, name)
        with open(p, "wb") as f:
            f.write(b"fake-jpg")
        return p

    def test_openverse_first_stops_chain(self):
        self.images = self.images[:1]  # Commons gives only 1 photo
        ov = self._fake_img("ov.jpg")
        with mock.patch.object(make_video.stock_media,
                               "fetch_openverse_images",
                               return_value=[ov]) as ov_fn, \
             mock.patch.object(make_video.stock_media,
                               "fetch_cloudflare_images") as cf_fn, \
             mock.patch.object(make_video.stock_media,
                               "fetch_ai_images") as ai_fn:
            self._run_build()
        ov_fn.assert_called_once()
        cf_fn.assert_not_called()
        ai_fn.assert_not_called()

    def test_cloudflare_used_when_openverse_empty(self):
        self.images = self.images[:1]
        cf = self._fake_img("cf.jpg")
        with mock.patch.object(make_video.stock_media,
                               "fetch_openverse_images",
                               return_value=[]) as ov_fn, \
             mock.patch.object(make_video.stock_media,
                               "fetch_cloudflare_images",
                               return_value=[cf]) as cf_fn, \
             mock.patch.object(make_video.stock_media,
                               "fetch_ai_images") as ai_fn:
            self._run_build()
        ov_fn.assert_called_once()
        cf_fn.assert_called_once()
        ai_fn.assert_not_called()

    def test_pollinations_is_last_resort(self):
        self.images = self.images[:1]
        ai = self._fake_img("ai.jpg")
        with mock.patch.object(make_video.stock_media,
                               "fetch_openverse_images",
                               return_value=[]), \
             mock.patch.object(make_video.stock_media,
                               "fetch_cloudflare_images",
                               return_value=[]), \
             mock.patch.object(make_video.stock_media,
                               "fetch_ai_images",
                               return_value=[ai]) as ai_fn:
            self._run_build()
        ai_fn.assert_called_once()


if __name__ == "__main__":
    unittest.main()
