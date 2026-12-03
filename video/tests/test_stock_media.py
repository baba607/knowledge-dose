"""Offline tests for stock_media helpers (no network)."""
import os
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "scripts"))

import stock_media


def _video(*files):
    return {"video_files": list(files)}


def _f(height, link="https://x/clip.mp4", ftype="video/mp4"):
    return {"height": height, "link": link, "file_type": ftype}


class TestPickFile(unittest.TestCase):
    def test_prefers_near_1600_mp4(self):
        v = _video(_f(720, "a"), _f(1920, "b"), _f(4096, "c"))
        # 1920 is closest to 1600 among >=720
        self.assertEqual(stock_media.pick_file(v), "b")

    def test_skips_small_and_non_mp4(self):
        v = _video(_f(480, "a"), _f(1080, "b", "video/webm"))
        self.assertIsNone(stock_media.pick_file(v))

    def test_empty(self):
        self.assertIsNone(stock_media.pick_file({"video_files": []}))
        self.assertIsNone(stock_media.pick_file({}))


class TestPlanMedia(unittest.TestCase):
    def test_photo_first_then_interleave(self):
        plan = stock_media.plan_media(["i0", "i1", "i2"], ["c0"])
        self.assertEqual(plan, [("image", "i0"), ("clip", "c0"),
                                ("image", "i1"), ("image", "i2")])

    def test_no_clips_photos_only(self):
        self.assertEqual(stock_media.plan_media(["i0"], []),
                         [("image", "i0")])

    def test_no_images_clips_only(self):
        self.assertEqual(stock_media.plan_media([], ["c0", "c1"]),
                         [("clip", "c0"), ("clip", "c1")])

    def test_empty(self):
        self.assertEqual(stock_media.plan_media([], []), [])

    def test_cap_six(self):
        plan = stock_media.plan_media([f"i{i}" for i in range(6)],
                                      [f"c{i}" for i in range(6)])
        self.assertLessEqual(len(plan), 6)
        self.assertEqual(plan[0], ("image", "i0"))

    def test_max_two_clips_photos_stay_dominant(self):
        # Photos default: however many clips were fetched, at most 2
        # make the plan — clips are spice, never the main course.
        plan = stock_media.plan_media([f"i{i}" for i in range(6)],
                                      [f"c{i}" for i in range(6)])
        kinds = [k for k, _ in plan]
        self.assertEqual(kinds.count("clip"), 2)
        self.assertEqual(kinds.count("image"), 4)

    def test_two_clips_with_two_photos(self):
        plan = stock_media.plan_media(["i0", "i1"],
                                      ["c0", "c1", "c2", "c3"])
        self.assertEqual(plan, [("image", "i0"), ("clip", "c0"),
                                ("image", "i1"), ("clip", "c1")])


class TestClipOk(unittest.TestCase):
    def _real_clip(self, path):
        import subprocess
        subprocess.run(
            ["ffmpeg", "-y", "-v", "error", "-f", "lavfi",
             "-i", "testsrc=duration=5:size=1280x720:rate=30",
             "-c:v", "libx264", "-pix_fmt", "yuv420p", path],
            check=True)

    def test_real_video_is_ok(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "good.mp4")
            self._real_clip(p)
            self.assertTrue(stock_media._clip_ok(p))

    def test_junk_file_is_not_ok(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "junk.mp4")
            with open(p, "wb") as f:
                f.write(b"not a video at all" * 10000)
            self.assertFalse(stock_media._clip_ok(p))

    def test_missing_file_is_not_ok(self):
        self.assertFalse(stock_media._clip_ok("/tmp/no-such-clip.mp4"))


class TestCollectDropsBadClip(unittest.TestCase):
    def test_unplayable_download_is_dropped_and_deleted(self):
        def fake_download(url, fp):
            with open(fp, "wb") as f:
                f.write(b"junk" * 20000)
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.object(stock_media, "_download",
                                   fake_download):
                got = stock_media._collect(
                    ["https://x/bad.mp4"], d, 1, 0, "test")
            self.assertEqual(got, [])
            self.assertEqual(os.listdir(d), [])


class TestPickPixabay(unittest.TestCase):
    def _v(self, name, height, size=1000):
        return {"url": f"https://x/{name}.mp4", "height": height,
                "width": 1280, "size": size}

    def test_prefers_near_1200(self):
        video = {"videos": {"tiny": self._v("tiny", 240),
                            "small": self._v("small", 720),
                            "medium": self._v("medium", 1080),
                            "large": self._v("large", 2160)}}
        self.assertEqual(stock_media.pick_pixabay(video),
                         "https://x/medium.mp4")

    def test_too_small_only(self):
        video = {"videos": {"tiny": self._v("tiny", 240)}}
        self.assertIsNone(stock_media.pick_pixabay(video))

    def test_empty(self):
        self.assertIsNone(stock_media.pick_pixabay({}))


class _Resp:
    def __init__(self, content=b"x" * 30000, ctype="image/jpeg", fail=False):
        self.content = content
        self.headers = {"Content-Type": ctype}
        self._fail = fail

    def raise_for_status(self):
        if self._fail:
            raise RuntimeError("http 500")


class TestAiImages(unittest.TestCase):
    def test_success_writes_file(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get", return_value=_Resp()):
                got = stock_media.fetch_ai_images("mountain fog", d, want=1)
            self.assertEqual(len(got), 1)
            self.assertTrue(os.path.exists(got[0]))

    def test_failure_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get", return_value=_Resp(fail=True)):
                self.assertEqual(stock_media.fetch_ai_images("x", d, want=1),
                                 [])

    def test_non_image_rejected(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get",
                            return_value=_Resp(ctype="text/html")):
                self.assertEqual(stock_media.fetch_ai_images("x", d, want=1),
                                 [])

    def test_empty_query(self):
        self.assertEqual(stock_media.fetch_ai_images("", "/tmp"), [])


class _JsonResp:
    def __init__(self, payload, status=200):
        self._payload = payload
        self.status_code = status
        self.headers = {"Content-Type": "application/json"}
        self.text = "{}"

    def raise_for_status(self):
        if self.status_code >= 400:
            raise RuntimeError(f"http {self.status_code}")

    def json(self):
        return self._payload


class TestOpenverseImages(unittest.TestCase):
    def test_success_writes_file_with_license(self):
        payload = {"results": [
            {"url": "https://x/img1.jpg", "license": "by",
             "creator": "Someone", "title": "Honey jar"}]}
        calls = {"n": 0}

        def fake_get(url, **k):
            calls["n"] += 1
            if "openverse" in url:
                return _JsonResp(payload)
            return _Resp()
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get", fake_get):
                got = stock_media.fetch_openverse_images("honey", d, want=1)
            self.assertEqual(len(got), 1)
            self.assertTrue(os.path.exists(got[0]))
            self.assertEqual(calls["n"], 2)

    def test_api_failure_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get",
                            side_effect=RuntimeError("down")):
                self.assertEqual(
                    stock_media.fetch_openverse_images("x", d), [])

    def test_non_image_rejected(self):
        payload = {"results": [
            {"url": "https://x/page.html", "license": "by"}]}
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get",
                            side_effect=[_JsonResp(payload),
                                         _Resp(ctype="text/html")]):
                self.assertEqual(
                    stock_media.fetch_openverse_images("x", d), [])

    def test_empty_query(self):
        self.assertEqual(stock_media.fetch_openverse_images("", "/tmp"), [])


class TestOpenverseAudio(unittest.TestCase):
    def test_cc0_audio_downloaded(self):
        payload = {"results": [
            {"url": "https://x/track.mp3", "license": "cc0",
             "creator": "FreePD", "title": "Calm Drone"}]}

        def fake_get(url, **k):
            if "openverse" in url:
                return _JsonResp(payload)
            resp = _Resp(content=b"a" * 60000)
            resp.headers = {"Content-Type": "audio/mpeg"}
            return resp
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get", fake_get):
                got = stock_media.fetch_openverse_audio("ambient", d, want=1)
            self.assertEqual(len(got), 1)
            self.assertTrue(os.path.exists(got[0]["path"]))
            self.assertIn("CC0", got[0]["credit"])
            self.assertIn("Calm Drone", got[0]["credit"])

    def test_no_key_needed_but_failure_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get",
                            side_effect=RuntimeError("down")):
                self.assertEqual(
                    stock_media.fetch_openverse_audio("x", d), [])


class TestCloudflareImages(unittest.TestCase):
    def test_missing_env_returns_empty_immediately(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("requests.post") as post:
                self.assertEqual(
                    stock_media.fetch_cloudflare_images("x", "/tmp"), [])
                post.assert_not_called()

    def test_success_decodes_base64(self):
        import base64
        raw = b"fake-jpg-data" * 3000
        payload = {"success": True,
                   "result": {"image": base64.b64encode(raw).decode()}}
        with tempfile.TemporaryDirectory() as d:
            env = {"CLOUDFLARE_ACCOUNT_ID": "acc",
                   "CLOUDFLARE_API_TOKEN": "tok"}
            with mock.patch.dict(os.environ, env):
                with mock.patch("requests.post",
                                return_value=_JsonResp(payload)):
                    got = stock_media.fetch_cloudflare_images("fog", d,
                                                              want=1)
            self.assertEqual(len(got), 1)
            with open(got[0], "rb") as f:
                self.assertEqual(f.read(), raw)

    def test_empty_result_returns_empty(self):
        with tempfile.TemporaryDirectory() as d:
            env = {"CLOUDFLARE_ACCOUNT_ID": "acc",
                   "CLOUDFLARE_API_TOKEN": "tok"}
            with mock.patch.dict(os.environ, env):
                with mock.patch("requests.post",
                                return_value=_JsonResp({"result": {}})):
                    self.assertEqual(
                        stock_media.fetch_cloudflare_images("x", d), [])


class TestCommonsVideoLink(unittest.TestCase):
    def test_mp4_ok(self):
        info = {"mime": "video/mp4", "width": 1280,
                "url": "https://x/v.mp4"}
        self.assertEqual(stock_media._commons_video_link(info),
                         ("https://x/v.mp4", ".mp4"))

    def test_webm_ok(self):
        info = {"mime": "video/webm", "width": 1920,
                "url": "https://x/v.webm"}
        self.assertEqual(stock_media._commons_video_link(info),
                         ("https://x/v.webm", ".webm"))

    def test_rejects_ogg_and_small(self):
        self.assertIsNone(stock_media._commons_video_link(
            {"mime": "video/ogg", "width": 1920, "url": "https://x/v.ogv"}))
        self.assertIsNone(stock_media._commons_video_link(
            {"mime": "video/mp4", "width": 480, "url": "https://x/v.mp4"}))
        self.assertIsNone(stock_media._commons_video_link(
            {"mime": "video/mp4", "width": 1080}))


class TestArchivePickFile(unittest.TestCase):
    def test_prefers_512kb_derivative(self):
        files = [{"name": "film.mp4", "size": 90000000},
                 {"name": "film_512kb.mp4", "size": 12000000},
                 {"name": "film_torrent.txt", "size": 100}]
        self.assertEqual(stock_media._archive_pick_file(files),
                         "film_512kb.mp4")

    def test_smallest_mp4_otherwise(self):
        files = [{"name": "big.mp4", "size": 90000000},
                 {"name": "small.mp4", "size": 5000000}]
        self.assertEqual(stock_media._archive_pick_file(files), "small.mp4")

    def test_no_mp4_returns_none(self):
        files = [{"name": "film.ogv", "size": 5000000},
                 {"name": "notes.txt", "size": 100}]
        self.assertIsNone(stock_media._archive_pick_file(files))
        self.assertIsNone(stock_media._archive_pick_file([]))


class TestFetchClipsFree(unittest.TestCase):
    def test_no_keys_still_tries_free_providers(self):
        with tempfile.TemporaryDirectory() as d:
            env = {k: v for k, v in os.environ.items()
                   if k not in ("PEXELS_API_KEY", "PIXABAY_API_KEY")}
            with mock.patch.dict(os.environ, env, clear=True):
                with mock.patch.object(
                        stock_media, "_fetch_commons_video",
                        return_value=["c0"]) as cv, \
                     mock.patch.object(
                        stock_media, "_fetch_archive",
                        return_value=["c1"]) as ia:
                    got = stock_media.fetch_clips("fog", d, want=3)
            self.assertEqual(got, ["c0", "c1"])
            cv.assert_called_once()
            ia.assert_called_once()

    def test_prefer_clips_asks_for_more(self):
        with tempfile.TemporaryDirectory() as d:
            with mock.patch.dict(os.environ, {}, clear=True):
                with mock.patch.object(
                        stock_media, "_fetch_commons_video",
                        side_effect=lambda q, o, w, off: [f"c{i}" for i in range(w)]) as cv, \
                     mock.patch.object(stock_media, "_fetch_archive",
                                       return_value=[]):
                    got = stock_media.fetch_clips("fog", d, want=3,
                                                  prefer_clips=True)
            # want raised 3 -> 4 for facts/history topics.
            self.assertEqual(len(got), 4)
            self.assertEqual(cv.call_args[0][2], 4)

    def test_commons_video_search_parses_pages(self):
        payload = {"query": {"pages": {
            "1": {"index": 1, "imageinfo": [
                {"mime": "video/mp4", "width": 1280,
                 "url": "https://x/v.mp4"}]},
            "2": {"index": 2, "imageinfo": [
                {"mime": "video/ogg", "width": 1280,
                 "url": "https://x/v.ogv"}]}}}}
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get",
                            return_value=_JsonResp(payload)):
                with mock.patch.object(
                        stock_media, "_download",
                        return_value=None) as dl, \
                     mock.patch.object(stock_media, "_clip_ok",
                                       return_value=True):
                    got = stock_media._fetch_commons_video("fog", d, 2, 0)
            self.assertEqual(len(got), 1)
            self.assertTrue(got[0].endswith(".mp4"))
            dl.assert_called_once()

    def test_archive_search_parses_items(self):
        search = {"response": {"docs": [{"identifier": "film1"},
                                        {"identifier": "film2"}]}}
        meta1 = {"files": [{"name": "film1_512kb.mp4", "size": 9000000}]}
        meta2 = {"files": [{"name": "notes.txt", "size": 100}]}

        def fake_get(url, **k):
            if "advancedsearch" in url:
                return _JsonResp(search)
            if "film1" in url:
                return _JsonResp(meta1)
            return _JsonResp(meta2)
        with tempfile.TemporaryDirectory() as d:
            with mock.patch("requests.get", fake_get):
                with mock.patch.object(stock_media, "_download",
                                       return_value=None), \
                     mock.patch.object(stock_media, "_clip_ok",
                                       return_value=True):
                    got = stock_media._fetch_archive("history", d, 2, 0)
            self.assertEqual(len(got), 1)
            self.assertTrue(got[0].endswith(".mp4"))


if __name__ == "__main__":
    unittest.main()
