#!/usr/bin/env python3
"""Offline safety tests for the Knowledge Dose video pipeline.

Runs in CI BEFORE any video is built (workflow "Test gate" step) and
locally with:  python -m unittest discover -s tests -v
No network, no secrets: publishers, video builder and the vault are
replaced with in-memory/file stubs before run.py is imported.
"""
import hashlib
import json
import os
import shutil
import sys
import tempfile
import types
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

CALLS = []
RELEASE_CALLS = []  # ("create", path) / ("delete", release_id, tag)
FB_SOURCE_URL = None  # tests set this; the publish_fb stub returns it
FAIL = set()
FAIL_COMMENTS = set()


def _mkmod(name, **attrs):
    m = types.ModuleType(name)
    for k, v in attrs.items():
        setattr(m, k, v)
    sys.modules[name] = m
    return m


def _build(topic, workdir):
    os.makedirs(workdir, exist_ok=True)
    p = os.path.join(workdir, "video.mp4")
    with open(p, "wb") as f:
        f.write(b"FAKE-" + topic["id"].encode())
    CALLS.append(("build", topic["id"]))
    return {"video": p}


def _pub(platform, pid):
    def f(*a, **k):
        CALLS.append((platform,))
        if platform in FAIL:
            raise RuntimeError(f"{platform} boom")
        return pid
    return f


def _rel_create(p):
    RELEASE_CALLS.append(("create", p))
    return (1, "tag", "http://x/v.mp4")


def _rel_delete(rid, tag):
    RELEASE_CALLS.append(("delete", rid, tag))


NORMALIZE_CALLS = []  # vault paths passed to _normalize_for_instagram
UPLOAD_CALLS = []  # normalized paths passed to public_host.upload
UPLOAD_FAIL = False  # tests set this to make the public upload raise
FB_UNPUBLISHED_CALLS = []  # (path, title) passed to upload_unpublished_video
FB_UNPUBLISHED_URL = None  # source URL for the unpublished video
FB_UNPUBLISHED_FAIL = False  # tests set this to make the upload raise
FB_UNPUBLISHED_SCRIPT = []  # per-call source URL (or None), popped first
FB_UNPUBLISHED_SOURCE_CALLS = []  # video ids passed to video_source_url


def _fake_normalize(path):
    NORMALIZE_CALLS.append(path)
    return "/tmp/fake-normalized.mp4"


def _fake_upload(path):
    UPLOAD_CALLS.append(path)
    if UPLOAD_FAIL:
        raise RuntimeError("catbox boom")
    return "https://files.catbox.moe/abc123.mp4"


def _fake_upload_unpublished(page_id, video_path, page_token, title,
                             description=None):
    FB_UNPUBLISHED_CALLS.append((video_path, title))
    if FB_UNPUBLISHED_FAIL:
        raise RuntimeError("fb unpublished boom")
    return "fb-unpub-1"


def _fake_video_source_url(vid):
    if vid == "fb-unpub-1":
        FB_UNPUBLISHED_SOURCE_CALLS.append(vid)
        if FB_UNPUBLISHED_SCRIPT:
            return FB_UNPUBLISHED_SCRIPT.pop(0)
        return FB_UNPUBLISHED_URL
    return FB_SOURCE_URL


_mkmod("make_video", build=_build)
_mkmod("gh_release",
       create_public_copy=_rel_create,
       delete_public_copy=_rel_delete)
_mkmod("public_host", upload=_fake_upload)
_mkmod("publish_fb", publish=_pub("facebook", "fb-1"),
       video_source_url=_fake_video_source_url,
       upload_unpublished_video=_fake_upload_unpublished,
       PAGE_ID="1403609802846808")
_mkmod("publish_ig", publish=_pub("instagram", "ig-1"))
_mkmod("publish_yt", publish=_pub("youtube", "yt-1"))
_mkmod("preflight", check_all=lambda: [(p, True, "ok") for p in
                                        ("facebook", "instagram", "youtube", "threads")])
_mkmod("gen_meta", generate=lambda *a, **k: None)


def _cmt(platform):
    def f(oid, text):
        CALLS.append(("comment", platform))
        if platform in FAIL_COMMENTS:
            raise RuntimeError("no comment permission")
        return f"c-{platform}"
    return f


_mkmod("post_comment", comment_facebook=_cmt("facebook"),
       comment_instagram=_cmt("instagram"), comment_youtube=_cmt("youtube"))

# File-backed stub vault (same API as scripts/vault.py).
_vault_dir = tempfile.mkdtemp(prefix="vault-stub-")
_vault_file = os.path.join(_vault_dir, "manifest.json")


def _v_load():
    if os.path.exists(_vault_file):
        m = json.load(open(_vault_file))
    else:
        m = {}
    m.setdefault("pending", {})
    m.setdefault("done", {})
    m.setdefault("quarantined", {})
    return m


def _v_save(m):
    json.dump(m, open(_vault_file, "w"))


def _v_put(topic_id, path):
    dest = os.path.join(_vault_dir, topic_id + ".mp4")
    shutil.copy(path, dest)
    return topic_id


def _v_get(asset_id, dest):
    shutil.copy(os.path.join(_vault_dir, asset_id + ".mp4"), dest)
    return dest


def _v_del(asset_id):
    p = os.path.join(_vault_dir, asset_id + ".mp4")
    if os.path.exists(p):
        os.remove(p)


_mkmod("vault", load_manifest=_v_load, save_manifest=_v_save,
       put_video=_v_put, get_video=_v_get, delete_video=_v_del)

import run  # noqa: E402  (imports resolve to the stubs above)

# The real normalize shells out to ffmpeg — stub it file-wide so every
# publish_entry test uses the fake (the real function is proven
# separately by the local ffprobe check, not by the offline suite).
run._normalize_for_instagram = _fake_normalize


def topic(tid, slot="morning", script="SCRIPT"):
    return {"id": tid, "slot": slot, "script": script, "title": f"T-{tid}",
            "hook": f"H-{tid}", "desc_extra": "d", "image_query": "q"}


def topics_of(*ts):
    return {"channel": "Knowledge Dose", "common_hashtags": ["#C"],
            "hashtag_pools": {"gyaan": ["#i1", "#i2", "#i3", "#i4"],
                              "rahasya": ["#r1", "#r2", "#r3", "#r4"]},
            "outro_line": "out", "handle": "@h", "topics": list(ts)}


def entry(tid, slot="morning", attempts=0):
    return {"slot": slot, "title": f"T-{tid}", "yt_title": f"T-{tid}",
            "caption": "c", "description": "d",
            "fingerprint": hashlib.sha256(b"SCRIPT").hexdigest()[:16],
            "attempts": attempts, "built_at": "x", "video_asset": tid,
            "platforms": {p: {"status": "pending", "id": None, "error": None}
                          for p in run.PLATFORMS}}


class Base(unittest.TestCase):
    def setUp(self):
        CALLS.clear()
        RELEASE_CALLS.clear()
        NORMALIZE_CALLS.clear()
        UPLOAD_CALLS.clear()
        FB_UNPUBLISHED_CALLS.clear()
        FB_UNPUBLISHED_SOURCE_CALLS.clear()
        FB_UNPUBLISHED_SCRIPT.clear()
        globals()["UPLOAD_FAIL"] = False
        globals()["FB_UNPUBLISHED_URL"] = None
        globals()["FB_UNPUBLISHED_FAIL"] = False
        FAIL.clear()
        FAIL_COMMENTS.clear()
        # The unpublished-source poll sleeps 10 s between tries in
        # production; tests run it instantly (the retry COUNT is what
        # the tests assert, not the wall-clock wait).
        self._orig_fb_delay = run.FB_UNPUBLISHED_SOURCE_DELAY
        run.FB_UNPUBLISHED_SOURCE_DELAY = 0
        self.addCleanup(setattr, run, "FB_UNPUBLISHED_SOURCE_DELAY",
                        self._orig_fb_delay)
        self.root = tempfile.mkdtemp(prefix="rb-root-")
        run.ROOT = self.root
        if os.path.exists(_vault_file):
            os.remove(_vault_file)
        for f in os.listdir(_vault_dir):
            if f.endswith(".mp4"):
                os.remove(os.path.join(_vault_dir, f))


class TestPickTopic(Base):
    def test_skips_posted_scriptless_and_wrong_slot(self):
        ts = topics_of(topic("a", script="S1"), topic("b", script=None),
                       topic("c", slot="evening", script="S3"),
                       topic("d", script="S4"))
        picked = run.pick_topic(ts, {"a"}, set(), "morning")
        self.assertEqual(picked["id"], "d")


class TestQueueTopic(Base):
    """_queue_topic: a queue topic with no script yet must return None
    so the caller falls back to the topics.json rotation (evergreen
    failover). 2026-12-01: the research run's drafts failed (Gemini
    503), leaving script-less queue topics — the morning run must
    still build a video from the bank instead of failing."""

    def _write_queue_and_db(self, script, queue_date=None):
        if queue_date is None:
            queue_date = run.ist_now().date().isoformat()
        queue = {"date": queue_date,
                 "video1": {"topic_id": "q1", "category": "health",
                            "slot": "morning", "score": 6.5},
                 "video2": {"topic_id": "q2", "category": "tech",
                            "slot": "evening", "score": 7.0}}
        db = {"topics": [
            {"id": "q1", "topic": "Q One", "title": "Q One",
             "category": "health", "slot": "morning", "script": script,
             "hook": "h", "desc_extra": "d", "image_query": "q",
             "stock_query": "q", "status": "APPROVED_BY_AI_QC"},
            {"id": "q2", "topic": "Q Two", "title": "Q Two",
             "category": "tech", "slot": "evening", "script": script,
             "hook": "h", "desc_extra": "d", "image_query": "q",
             "stock_query": "q", "status": "APPROVED_BY_AI_QC"}],
            "rejected_topics": [], "published_history": []}
        with open(os.path.join(self.root, "queue.json"), "w",
                  encoding="utf-8") as f:
            json.dump(queue, f)
        with open(os.path.join(self.root, "topics_db.json"), "w",
                  encoding="utf-8") as f:
            json.dump(db, f)

    def test_scriptless_queue_topic_falls_back(self):
        self._write_queue_and_db(script="")
        topic, category, notes = run._queue_topic("morning")
        self.assertIsNone(topic)
        self.assertIsNone(category)

    def test_whitespace_only_script_falls_back(self):
        self._write_queue_and_db(script="   \n")
        self.assertIsNone(run._queue_topic("evening")[0])

    def test_script_ready_queue_topic_is_used(self):
        self._write_queue_and_db(script="x" * 900)
        topic, category, notes = run._queue_topic("morning")
        self.assertIsNotNone(topic)
        self.assertEqual(topic["id"], "q1")
        self.assertEqual(topic["script"], "x" * 900)
        self.assertEqual(category, "health")

    def test_stale_queue_falls_back(self):
        self._write_queue_and_db(script="x" * 900,
                                 queue_date="2000-01-01")
        self.assertIsNone(run._queue_topic("morning")[0])

    def test_duplicate_fingerprint_skipped(self):
        ts = topics_of(topic("copy", script="SAME"), topic("fresh", script="NEW"))
        fp = hashlib.sha256(b"SAME").hexdigest()[:16]
        picked = run.pick_topic(ts, set(), {fp}, "morning")
        self.assertEqual(picked["id"], "fresh")

    def test_none_left_returns_none(self):
        ts = topics_of(topic("a", script="S1"))
        self.assertIsNone(run.pick_topic(ts, {"a"}, set(), "morning"))


class TestTexts(Base):
    def test_morning_tags_and_title_parity(self):
        t = topic("x")
        when = run.dt.datetime(2026, 1, 4, tzinfo=run.dt.timezone.utc)  # yday 4 (even)
        caption, desc, yt_title = run.texts(topics_of(t), t, when)
        self.assertIn("#SubahKaGyaan", caption)
        self.assertIn("#C", caption)
        pool_hits = sum(tag in caption for tag in ("#i1", "#i2", "#i3", "#i4"))
        self.assertEqual(pool_hits, 2)  # pool rotation fills only the tail now
        self.assertEqual(yt_title, "T-x")
        when2 = run.dt.datetime(2026, 1, 5, tzinfo=run.dt.timezone.utc)  # yday 5 (odd)
        _, _, yt_title2 = run.texts(topics_of(t), t, when2)
        self.assertEqual(yt_title2, "H-x | Knowledge Dose")

    def test_topic_hashtags_differ_per_topic(self):
        # No fixed paste: two stories get different hashtags, each from
        # its own title/hook words.
        t1 = {"id": "a", "slot": "morning", "script": "S",
              "title": "शहद कभी खराब नहीं होता", "hook": "शहद की कहानी",
              "desc_extra": "d", "image_query": "q"}
        t2 = {"id": "b", "slot": "morning", "script": "S",
              "title": "ऑक्टोपस के तीन दिल", "hook": "ऑक्टोपस का नीला खून",
              "desc_extra": "d", "image_query": "q"}
        when = run.dt.datetime(2026, 1, 4, tzinfo=run.dt.timezone.utc)
        c1, _, _ = run.texts(topics_of(t1), t1, when)
        c2, _, _ = run.texts(topics_of(t2), t2, when)
        self.assertIn("#शहद", c1)
        self.assertIn("#ऑक्टोपस", c2)
        self.assertNotIn("#ऑक्टोपस", c1)
        self.assertNotIn("#शहद", c2)

    def test_fallback_tags_per_topic(self):
        t1 = {"id": "a", "slot": "morning", "script": "S",
              "title": "शहद कभी खराब नहीं होता", "hook": "शहद की कहानी",
              "desc_extra": "d", "image_query": "q"}
        t2 = {"id": "b", "slot": "evening", "script": "S",
              "title": "ऑक्टोपस के तीन दिल", "hook": "ऑक्टोपस का नीला खून",
              "desc_extra": "d", "image_query": "q"}
        tags1 = run.fallback_tags(t1)
        tags2 = run.fallback_tags(t2)
        self.assertIn("शहद कभी खराब नहीं होता", tags1)
        self.assertIn("ऑक्टोपस के तीन दिल", tags2)
        self.assertNotEqual(set(tags1), set(tags2))
        self.assertLessEqual(len(", ".join(tags1)), 480)
        self.assertLessEqual(len(", ".join(tags2)), 480)

    def test_fallback_tags_pad_with_static_only_when_thin(self):
        # A topic with no derivable words still gets >= 5 tags, padded
        # from the static list — the static list is the last resort.
        t = topic("x")
        tags = run.fallback_tags(t)
        self.assertGreaterEqual(len(tags), 5)
        self.assertIn("T-x", tags)

    def test_generic_opener_title_prefers_hook(self):
        # Stored title opens generic ("क्या आप...") while the hook leads
        # with the key phrase — the hook-led title wins even on an even day.
        t = {"id": "g", "slot": "morning", "script": "S",
             "title": "क्या आप जानते हैं शहद के बारे में",
             "hook": "शहद कभी खराब नहीं होता", "desc_extra": "d",
             "image_query": "q"}
        when = run.dt.datetime(2026, 1, 4, tzinfo=run.dt.timezone.utc)  # even
        _, _, yt_title = run.texts(topics_of(t), t, when)
        self.assertTrue(yt_title.startswith("शहद कभी खराब नहीं होता"))
        self.assertIn("Knowledge Dose", yt_title)

    def test_evening_uses_rahasya_pool(self):  # pools: gyaan (morning) / rahasya (evening)
        t = topic("y", slot="evening")
        when = run.dt.datetime(2026, 1, 4, tzinfo=run.dt.timezone.utc)
        caption, _, _ = run.texts(topics_of(t), t, when)
        self.assertIn("#Rahasya", caption)
        self.assertTrue(any(tag in caption for tag in ("#r1", "#r2", "#r3", "#r4")))


class TestPublishEntry(Base):
    def test_partial_failure_marks_only_failed(self):
        FAIL.add("instagram")
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = entry("t1")
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertFalse(ok)
        self.assertEqual(e["platforms"]["facebook"]["status"], "done")
        self.assertEqual(e["platforms"]["instagram"]["status"], "pending")
        self.assertEqual(e["platforms"]["youtube"]["status"], "done")

    def test_retry_calls_only_missing_platform(self):
        FAIL.add("instagram")
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = entry("t1")
        run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        CALLS.clear()
        FAIL.clear()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(CALLS, [("instagram",)])


class TestIgFlow(Base):
    """ig_flow: prefer the Facebook video's own direct source URL. On a
    2207076 PROCESSING failure — or when no Facebook source exists —
    normalize the video to Instagram-safe params and retry once per
    host, in order: (1) fb-unpublished — the normalized file uploaded
    to the Page as an UNPUBLISHED video, Instagram fetches its
    Meta-hosted source URL; (2) public host (tmpfiles.org, then
    catbox); (3) the temp GitHub release, only as a last resort when
    the public upload fails: its asset URLs 404 for this PRIVATE repo
    (verified 2026-12-02), so it is never tried first. 2026-12-01/02:
    both runs failed IG with 2207076 on the old files (yuvj420p,
    24 kHz mono, no faststart) while FB and YT succeeded; runs #5/#6
    proved the fb-source URL alone does not fix an old-encoding file,
    hence the normalize+rehost fallback. Runs #9/#10/#11 (2026-12-02)
    then failed three straight times with 2207085 on the tmpfiles.org
    host — Meta's "Generic Internal Error" — so the fb-unpublished
    host (normalized file + Meta host) goes first now."""

    FB_URL = ("https://video.xx.fbcdn.net/v/t42.1790-2/123456.mp4"
              "?oh=abc&oe=def")
    FB_UNPUB_URL = ("https://video.xx.fbcdn.net/v/t42.1790-2/999999.mp4"
                    "?oh=xyz&oe=uvw")
    CATBOX_URL = "https://files.catbox.moe/abc123.mp4"
    ERR_2207076 = RuntimeError(
        "IG processing error: {'id': '1', 'status': 'Error: Media upload "
        "has failed with error code 2207076', 'status_code': 'ERROR'}")
    ERR_2207085 = RuntimeError(
        "IG processing error: {'id': '2', 'status': 'Error: Media upload "
        "has failed with error code 2207085', 'status_code': 'ERROR'}")

    def setUp(self):
        super().setUp()
        self.ig_urls = []
        self.ig_script = []  # outcomes popped per publish_ig call
        self._orig_ig_publish = run.publish_ig.publish

        def fake_ig(url, caption):
            self.ig_urls.append(url)
            CALLS.append(("instagram",))
            if self.ig_script:
                outcome = self.ig_script.pop(0)
                if isinstance(outcome, Exception):
                    raise outcome
                return outcome
            return "ig-1"

        run.publish_ig.publish = fake_ig
        self.addCleanup(setattr, run.publish_ig, "publish",
                        self._orig_ig_publish)
        self.addCleanup(self._reset_fb_source)

    @staticmethod
    def _reset_fb_source():
        global FB_SOURCE_URL
        FB_SOURCE_URL = None

    def _fb_done_entry(self):
        e = entry("t1")
        e["platforms"]["facebook"] = {"status": "done", "id": "fb-1",
                                      "error": None}
        return e

    def _set_fb_url(self, url):
        global FB_SOURCE_URL
        FB_SOURCE_URL = url

    def _set_fb_unpublished_url(self, url):
        global FB_UNPUBLISHED_URL
        FB_UNPUBLISHED_URL = url

    def test_fb_source_url_used_no_release_created(self):
        self._set_fb_url(self.FB_URL)
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL])
        self.assertEqual(RELEASE_CALLS, [])  # no temp release at all
        self.assertEqual(NORMALIZE_CALLS, [])
        self.assertEqual(UPLOAD_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_2207076_falls_back_to_normalize_and_catbox(self):
        # fb-source publish raises the processing error; the fallback
        # normalizes, rehosts, and retries once with the catbox URL.
        self._set_fb_url(self.FB_URL)
        self.ig_script = [self.ERR_2207076, "ig-1"]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL, self.CATBOX_URL])
        self.assertEqual(NORMALIZE_CALLS, ["/nonexistent.mp4"])
        self.assertEqual(UPLOAD_CALLS, ["/tmp/fake-normalized.mp4"])
        self.assertEqual(RELEASE_CALLS, [])  # release never used
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_unresolvable_source_goes_straight_to_catbox(self):
        # FB_SOURCE_URL stays None: no fb-source attempt, no release —
        # straight to normalize + public host.
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.CATBOX_URL])
        self.assertEqual(NORMALIZE_CALLS, ["/nonexistent.mp4"])
        self.assertEqual(UPLOAD_CALLS, ["/tmp/fake-normalized.mp4"])
        self.assertEqual(RELEASE_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_facebook_not_done_goes_straight_to_catbox(self):
        # Facebook itself failed this run: no FB video ID to resolve,
        # so the fallback runs directly (helper never consulted).
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = entry("t1")  # facebook pending
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.CATBOX_URL])
        self.assertEqual(NORMALIZE_CALLS, ["/nonexistent.mp4"])
        self.assertEqual(RELEASE_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_non_2207076_error_has_no_fallback(self):
        # Auth / container-creation failures must propagate untouched:
        # normalizing the file cannot fix them, so no fallback runs.
        self._set_fb_url(self.FB_URL)
        self.ig_script = [RuntimeError(
            "IG container failed: {'error': {'message': 'OAuthException'}}")]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertFalse(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL])
        self.assertEqual(NORMALIZE_CALLS, [])
        self.assertEqual(UPLOAD_CALLS, [])
        self.assertEqual(RELEASE_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "pending")

    def test_catbox_failure_falls_back_to_release_once(self):
        # Public upload down: the old temp-release path is tried once
        # (and its asset deleted afterwards), then the error surfaces.
        self._set_fb_url(self.FB_URL)
        self.ig_script = [self.ERR_2207076, "ig-1"]
        globals()["UPLOAD_FAIL"] = True
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL, "http://x/v.mp4"])
        self.assertEqual(NORMALIZE_CALLS, ["/nonexistent.mp4"])
        self.assertEqual(UPLOAD_CALLS, ["/tmp/fake-normalized.mp4"])
        self.assertEqual(RELEASE_CALLS,
                         [("create", "/nonexistent.mp4"),
                          ("delete", 1, "tag")])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_2207076_falls_back_to_fb_unpublished_first(self):
        # fb-source publish raises the processing error; the fallback
        # uploads the normalized file as an UNPUBLISHED Facebook video
        # and retries Instagram with its Meta-hosted source URL —
        # the public host is never touched when that works.
        self._set_fb_url(self.FB_URL)
        self._set_fb_unpublished_url(self.FB_UNPUB_URL)
        self.ig_script = [self.ERR_2207076, "ig-1"]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL, self.FB_UNPUB_URL])
        self.assertEqual(NORMALIZE_CALLS, ["/nonexistent.mp4"])
        self.assertEqual(FB_UNPUBLISHED_CALLS,
                         [("/tmp/fake-normalized.mp4", "T-t1")])
        self.assertEqual(UPLOAD_CALLS, [])  # public host never tried
        self.assertEqual(RELEASE_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_fb_unpublished_source_polls_until_resolved(self):
        # The unpublished video needs processing before `source`
        # exists: the helper polls until the URL resolves, then
        # Instagram is retried with it (no public host involved).
        self._set_fb_url(self.FB_URL)
        FB_UNPUBLISHED_SCRIPT.extend([None, None, self.FB_UNPUB_URL])
        self.ig_script = [self.ERR_2207076, "ig-1"]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL, self.FB_UNPUB_URL])
        self.assertEqual(FB_UNPUBLISHED_SOURCE_CALLS,
                         ["fb-unpub-1"] * 3)
        self.assertEqual(UPLOAD_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_fb_unpublished_upload_failure_falls_back_to_public_host(self):
        # The unpublished upload itself fails: the chain continues to
        # the public host (tmpfiles.org, then catbox) as before.
        self._set_fb_url(self.FB_URL)
        globals()["FB_UNPUBLISHED_FAIL"] = True
        self.ig_script = [self.ERR_2207076, "ig-1"]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL, self.CATBOX_URL])
        self.assertEqual(len(FB_UNPUBLISHED_CALLS), 1)
        self.assertEqual(UPLOAD_CALLS, ["/tmp/fake-normalized.mp4"])
        self.assertEqual(RELEASE_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_fb_unpublished_2207085_falls_back_to_public_host(self):
        # The fb-unpublished attempt fails with a PROCESSING error
        # (2207085, the tmpfiles.org failure mode): the chain
        # continues to the public host instead of giving up.
        self._set_fb_url(self.FB_URL)
        self._set_fb_unpublished_url(self.FB_UNPUB_URL)
        self.ig_script = [self.ERR_2207076, self.ERR_2207085, "ig-1"]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls,
                         [self.FB_URL, self.FB_UNPUB_URL, self.CATBOX_URL])
        self.assertEqual(UPLOAD_CALLS, ["/tmp/fake-normalized.mp4"])
        self.assertEqual(RELEASE_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_fb_unpublished_source_never_resolves_falls_back(self):
        # The unpublished video's `source` never appears (6 polls,
        # all None): the chain continues to the public host.
        self._set_fb_url(self.FB_URL)
        self.ig_script = [self.ERR_2207076, "ig-1"]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertTrue(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL, self.CATBOX_URL])
        self.assertEqual(len(FB_UNPUBLISHED_SOURCE_CALLS), 6)
        self.assertEqual(UPLOAD_CALLS, ["/tmp/fake-normalized.mp4"])
        self.assertEqual(e["platforms"]["instagram"]["status"], "done")

    def test_fb_unpublished_non_processing_error_has_no_further_fallback(self):
        # Auth / container-creation failure on the fb-unpublished
        # attempt must propagate untouched: no public host, no
        # release — normalizing the file cannot fix it.
        self._set_fb_url(self.FB_URL)
        self._set_fb_unpublished_url(self.FB_UNPUB_URL)
        self.ig_script = [self.ERR_2207076, RuntimeError(
            "IG container failed: {'error': {'message': 'OAuthException'}}")]
        m = {"pending": {}, "done": {}, "quarantined": {}}
        e = self._fb_done_entry()
        ok = run.publish_entry(m, "t1", e, "/nonexistent.mp4")
        self.assertFalse(ok)
        self.assertEqual(self.ig_urls, [self.FB_URL, self.FB_UNPUB_URL])
        self.assertEqual(UPLOAD_CALLS, [])
        self.assertEqual(RELEASE_CALLS, [])
        self.assertEqual(e["platforms"]["instagram"]["status"], "pending")


class TestVaultFlow(Base):
    def _seed_pending(self, attempts=0):
        src_dir = os.path.join(self.root, "seed")
        os.makedirs(src_dir, exist_ok=True)
        src = os.path.join(src_dir, "t1.mp4")
        with open(src, "wb") as f:
            f.write(b"V")
        _v_put("t1", src)
        return {"pending": {"t1": entry("t1", attempts=attempts)},
                "done": {}, "quarantined": {}}

    def test_finish_records_state_and_done(self):
        m = self._seed_pending()
        state = {"posted": {}}
        stuck = run.process_vault(m, state, "morning")
        self.assertEqual(stuck, 0)
        self.assertIn("t1", state["posted"])
        self.assertIn("t1", m["done"])
        self.assertEqual(m["pending"], {})

    def test_comments_recorded_on_finish(self):
        m = self._seed_pending()
        state = {"posted": {}}
        stuck = run.process_vault(m, state, "morning")
        self.assertEqual(stuck, 0)
        comments = [c for c in CALLS if c[0] == "comment"]
        self.assertEqual(len(comments), 3)
        self.assertEqual(state["posted"]["t1"]["comments"],
                         {"facebook": "done", "instagram": "done",
                          "youtube": "done"})

    def test_comment_failure_never_blocks(self):
        FAIL_COMMENTS.update(run.PLATFORMS)
        m = self._seed_pending()
        state = {"posted": {}}
        stuck = run.process_vault(m, state, "morning")
        self.assertEqual(stuck, 0)
        self.assertIn("t1", state["posted"])
        self.assertTrue(all(v == "failed"
                            for v in state["posted"]["t1"]["comments"].values()))

    def test_stuck_before_cap(self):
        FAIL.update(run.PLATFORMS)
        m = self._seed_pending(attempts=0)
        stuck = run.process_vault(m, {"posted": {}}, "morning")
        self.assertEqual(stuck, 1)
        self.assertIn("t1", m["pending"])
        self.assertEqual(m["pending"]["t1"]["attempts"], 1)

    def test_quarantine_after_max_attempts(self):
        FAIL.update(run.PLATFORMS)
        m = self._seed_pending(attempts=run.MAX_ATTEMPTS - 1)
        stuck = run.process_vault(m, {"posted": {}}, "morning")
        self.assertEqual(stuck, 0)  # quarantined entries no longer block
        self.assertEqual(m["pending"], {})
        self.assertIn("t1", m["quarantined"])
        self.assertTrue(os.path.exists(os.path.join(_vault_dir, "t1.mp4")))


class TestVaultOnly(Base):
    """--vault-only: retry the vault for the slot and stop — never build
    a new video. 2026-12-02: shahad's Instagram retry needed a manual
    dispatch, but a normal morning run would publish a SECOND morning
    video (honey was already live on FB/YT)."""

    def _write_inputs(self):
        with open(os.path.join(self.root, "topics.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"topics": []}, f)
        with open(os.path.join(self.root, "state.json"), "w",
                  encoding="utf-8") as f:
            json.dump({"posted": {}}, f)

    def _seed_vault(self, entry_dict):
        src = os.path.join(self.root, "seed.mp4")
        with open(src, "wb") as f:
            f.write(b"V")
        _v_put("t1", src)
        _v_save({"pending": {"t1": entry_dict}, "done": {},
                 "quarantined": {}, "yt_backlog": {}})

    def _run_main_vault_only(self, slot="morning"):
        old_argv = sys.argv
        sys.argv = ["run.py", "--slot", slot, "--vault-only"]
        try:
            return run.main()
        finally:
            sys.argv = old_argv

    def _no_build(self):
        """make_video.build must never run in vault-only mode."""
        orig = run.make_video.build

        def _boom(*a, **k):
            raise AssertionError(
                "make_video.build called in vault-only mode")

        run.make_video.build = _boom
        return orig

    def test_retry_fails_then_succeeds_builds_nothing(self):
        globals()["FB_SOURCE_URL"] = None
        self._write_inputs()
        e = entry("t1", attempts=0)
        e["platforms"]["facebook"] = {"status": "done", "id": "fb-1",
                                      "error": None}
        e["platforms"]["youtube"] = {"status": "done", "id": "yt-1",
                                     "error": None}
        self._seed_vault(e)
        orig = self._no_build()
        try:
            FAIL.add("instagram")
            rc = self._run_main_vault_only()
            self.assertEqual(rc, 1)
            self.assertNotIn(("build", "t1"), CALLS)
            m = _v_load()
            self.assertIn("t1", m["pending"])
            self.assertEqual(m["pending"]["t1"]["attempts"], 1)
            FAIL.clear()
            rc = self._run_main_vault_only()
            self.assertEqual(rc, 0)
            self.assertNotIn(("build", "t1"), CALLS)
            m = _v_load()
            self.assertEqual(m["pending"], {})
            self.assertIn("t1", m["done"])
            state = json.load(open(os.path.join(self.root, "state.json")))
            self.assertIn("t1", state["posted"])
            self.assertEqual(state["posted"]["t1"]["results"]["instagram"],
                             "ig-1")
        finally:
            run.make_video.build = orig

    def test_stuck_returns_1_builds_nothing(self):
        globals()["FB_SOURCE_URL"] = None
        self._write_inputs()
        self._seed_vault(entry("t1", attempts=0))
        orig = self._no_build()
        try:
            FAIL.update(run.PLATFORMS)
            rc = self._run_main_vault_only()
            self.assertEqual(rc, 1)
            self.assertNotIn(("build", "t1"), CALLS)
            m = _v_load()
            self.assertIn("t1", m["pending"])
            self.assertEqual(m["pending"]["t1"]["attempts"], 1)
        finally:
            run.make_video.build = orig


class TestUnquarantine(Base):
    """--unquarantine: move this slot's quarantined entries back to
    pending (attempts 0, quarantine flags cleared) so they can be
    retried. 2026-12-02: bermuda + honey were quarantined at 3/3
    because the catbox rehost failed (HTTP 412) — the videos are safe
    in the vault and only Instagram is missing, so a retry with the
    fixed host (tmpfiles.org) must be possible without rebuilding."""

    def _quarantined_entry(self, tid, slot="morning"):
        e = entry(tid, slot=slot, attempts=run.MAX_ATTEMPTS)
        e["quarantined_at"] = "2026-12-02T05:40:00+05:30"
        e["quarantine_reason"] = "still incomplete after 3 failed runs"
        return e

    def _seed_quarantined(self, tid="t1", slot="morning"):
        src = os.path.join(self.root, "seed.mp4")
        with open(src, "wb") as f:
            f.write(b"V")
        _v_put(tid, src)
        return {"pending": {}, "done": {},
                "quarantined": {tid: self._quarantined_entry(tid, slot)},
                "yt_backlog": {}}

    def test_unquarantine_restores_slot_entry_only(self):
        m = self._seed_quarantined("t1", "morning")
        m["quarantined"]["t2"] = self._quarantined_entry("t2", "evening")
        n = run.unquarantine_slot(m, "morning")
        self.assertEqual(n, 1)
        self.assertIn("t1", m["pending"])
        self.assertEqual(m["pending"]["t1"]["attempts"], 0)
        self.assertNotIn("quarantined_at", m["pending"]["t1"])
        self.assertNotIn("quarantine_reason", m["pending"]["t1"])
        self.assertIn("t2", m["quarantined"])  # other slot untouched
        saved = _v_load()
        self.assertIn("t1", saved["pending"])
        self.assertIn("t2", saved["quarantined"])

    def test_unquarantine_nothing_to_restore(self):
        m = {"pending": {}, "done": {}, "quarantined": {}, "yt_backlog": {}}
        self.assertEqual(run.unquarantine_slot(m, "morning"), 0)
        self.assertEqual(m["quarantined"], {})

    def test_quarantined_entry_untouched_without_unquarantine(self):
        # Flag off: process_vault never touches quarantined entries —
        # they stay quarantined and block nothing.
        m = self._seed_quarantined("t1", "morning")
        state = {"posted": {}}
        stuck = run.process_vault(m, state, "morning")
        self.assertEqual(stuck, 0)
        self.assertIn("t1", m["quarantined"])
        self.assertEqual(m["pending"], {})
        self.assertEqual(state["posted"], {})

    def test_unquarantined_entry_retries_only_missing_platform(self):
        # Facebook + YouTube already done, only Instagram missing: the
        # restored entry retries Instagram only, then finishes.
        m = self._seed_quarantined("t1", "morning")
        e = m["quarantined"]["t1"]
        e["platforms"]["facebook"] = {"status": "done", "id": "fb-1",
                                      "error": None}
        e["platforms"]["youtube"] = {"status": "done", "id": "yt-1",
                                     "error": None}
        globals()["FB_SOURCE_URL"] = None  # no fb-source: straight to fallback
        run.unquarantine_slot(m, "morning")
        state = {"posted": {}}
        stuck = run.process_vault(m, state, "morning")
        self.assertEqual(stuck, 0)
        self.assertEqual(m["pending"], {})
        self.assertIn("t1", m["done"])
        self.assertIn("t1", state["posted"])
        self.assertEqual(state["posted"]["t1"]["results"]["instagram"],
                         "ig-1")


if __name__ == "__main__":
    unittest.main()
