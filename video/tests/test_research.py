#!/usr/bin/env python3
"""Offline tests for research — network is mocked everywhere; no
secrets are read (YouTube env vars are removed in tests)."""
import io
import os
import sys
import tempfile
import types
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

from topic_db import TopicDB, default_topic  # noqa: E402
import research  # noqa: E402

RSS_XML = """<?xml version="1.0" encoding="UTF-8"?>
<rss version="2.0"><channel><title>Google News</title>
<item><title>Diabetes ke early signs - Health News</title>
<link>https://example.com/1</link></item>
<item><title>UPI fraud se kaise bachein - Tech Daily</title>
<link>https://example.com/2</link></item>
</channel></rss>"""


class FakeResp:
    """Minimal urlopen stand-in: context manager + read()."""

    def __init__(self, data):
        self._data = data

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def read(self):
        return self._data


def mk_topic(topic_id, title, category="facts", **over):
    topic = default_topic()
    topic.update({"id": topic_id, "topic": title, "title": title,
                  "category": category})
    topic.update(over)
    return topic


class TestResearch(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "topics_db.json")
        self.db = TopicDB(self.path)
        research._LAST_RUN.update({"date": None, "discovered": 0,
                                   "per_source": {}, "evergreen_used": False,
                                   "evergreen_count": 0, "db_total": 0})

    def tearDown(self):
        self.tmp.cleanup()

    def test_rss_parsing_from_mocked_feed(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResp(RSS_XML.encode("utf-8"))):
            titles = research._fetch_rss("diabetes", "hi-IN")
        # " - Source" suffix is stripped.
        self.assertEqual(titles, ["Diabetes ke early signs",
                                  "UPI fraud se kaise bachein"])

    def test_rss_source_adds_topics(self):
        with mock.patch("urllib.request.urlopen",
                        return_value=FakeResp(RSS_XML.encode("utf-8"))):
            found = research._research_rss()
        self.assertTrue(len(found) > 0)
        self.assertTrue(all(t["status"] == "DISCOVERED" for t in found))
        self.assertTrue(all(t["research_date"] for t in found))
        health = [t for t in found if t["category"] == "health"]
        self.assertTrue(health)
        self.assertEqual(health[0]["accuracy_confidence"], 0.6)

    def test_youtube_skipped_cleanly_with_no_secrets(self):
        env = {k: v for k, v in os.environ.items()
               if not k.startswith("YOUTUBE_")}
        with mock.patch.dict(os.environ, env, clear=True):
            found = research._research_youtube()
        self.assertEqual(found, [])
        self.assertEqual(research._LAST_RUN["per_source"]
                         ["youtube_search"]["status"], "skipped")

    def test_youtube_skipped_on_quota_error(self):
        env = dict(os.environ)
        env.update({"YOUTUBE_CLIENT_ID": "x",
                    "YOUTUBE_CLIENT_SECRET": "y",
                    "YOUTUBE_REFRESH_TOKEN": "z"})
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("requests.post",
                           side_effect=Exception("quotaExceeded")):
            found = research._research_youtube()
        self.assertEqual(found, [])
        self.assertEqual(research._LAST_RUN["per_source"]
                         ["youtube_search"]["status"], "failed")

    def test_wikimedia_skipped_on_failure(self):
        with mock.patch("requests.get",
                        side_effect=Exception("boom")):
            found = research._research_wikimedia()
        self.assertEqual(found, [])

    def test_pytrends_skipped_when_absent(self):
        # None in sys.modules makes `from pytrends.request import ...`
        # raise ImportError, which the guarded import must swallow.
        with mock.patch.dict(sys.modules, {"pytrends": None,
                                           "pytrends.request": None}):
            found = research._research_pytrends()
        self.assertEqual(found, [])

    def test_evergreen_fallback_returns_db_topics(self):
        self.db.add(mk_topic("d1", "Bijli ka bill kam karne ke tareeke",
                             category="daily", practical_value=8,
                             trend_score=6))
        self.db.add(mk_topic("d2", "Shahad kabhi kharab nahi",
                             practical_value=4, trend_score=5))
        picked = research.evergreen_candidates(self.db)
        self.assertEqual([t["id"] for t in picked], ["d1"])
        self.assertEqual(self.db.get("d1")["trend_score"], 7)  # +1 bump

    def test_all_network_down_exits_0_with_warning(self):
        self.db.add(mk_topic("d1", "Bijli ka bill kam karne ke tareeke",
                             category="daily", practical_value=8))
        with mock.patch.object(research, "_research_rss",
                               return_value=[]), \
            mock.patch.object(research, "_research_youtube",
                              return_value=[]), \
            mock.patch.object(research, "_research_wikimedia",
                              return_value=[]), \
            mock.patch.object(research, "_research_pytrends",
                              return_value=[]), \
            mock.patch.object(research, "_research_hackernews",
                              return_value=[]), \
            mock.patch.object(research, "_research_last30days",
                              return_value=[]):
            with mock.patch.object(research, "_report"):
                rc = research.main(["--out", self.path, "--max", "5"])
        self.assertEqual(rc, 0)
        self.assertTrue(research._LAST_RUN["evergreen_used"])

    def test_dedupe_against_db(self):
        self.db.add(mk_topic("d1", "Diabetes ke early warning signs",
                             category="health"))
        dup = research.make_topic("Diabetes ke early warning signs",
                                  "health", "google news rss: diabetes",
                                  "rss")
        with mock.patch.object(research, "_research_rss",
                               return_value=[dup]), \
            mock.patch.object(research, "_research_youtube",
                              return_value=[]), \
            mock.patch.object(research, "_research_wikimedia",
                              return_value=[]), \
            mock.patch.object(research, "_research_pytrends",
                              return_value=[]), \
            mock.patch.object(research, "_research_hackernews",
                              return_value=[]), \
            mock.patch.object(research, "_research_last30days",
                              return_value=[]):
            added, _stats = research.run_research(self.db, max_topics=10)
        self.assertEqual(added, 0)
        self.assertEqual(len(self.db.all()), 1)

    def test_new_topics_added_up_to_max(self):
        topics = [research.make_topic(f"Topic number {i} xyz",
                                      "facts", "google news rss: test", "rss")
                  for i in range(5)]
        with mock.patch.object(research, "_research_rss",
                               return_value=topics), \
            mock.patch.object(research, "_research_youtube",
                              return_value=[]), \
            mock.patch.object(research, "_research_wikimedia",
                              return_value=[]), \
            mock.patch.object(research, "_research_pytrends",
                              return_value=[]), \
            mock.patch.object(research, "_research_hackernews",
                              return_value=[]), \
            mock.patch.object(research, "_research_last30days",
                              return_value=[]):
            added, _stats = research.run_research(self.db, max_topics=3)
        self.assertEqual(added, 3)
        self.assertEqual(len(self.db.all()), 3)

    def test_summarize_shape_and_report_guard(self):
        heading, lines = research.summarize()
        self.assertTrue(heading.startswith("Research — "))
        self.assertTrue(lines)

    def test_report_guard_absent_module(self):
        # daily_report missing entirely: the guarded call warns, never raises.
        with mock.patch.dict(sys.modules, {"daily_report": None}):
            research._report("2026-12-01")

    def test_report_called_with_fake_daily_report(self):
        calls = []
        fake = types.ModuleType("daily_report")
        fake.append_section = lambda d, h, l: calls.append((d, h, l))
        research._LAST_RUN.update({
            "date": "2026-12-01", "discovered": 3,
            "per_source": {"google_news_rss": {"status": "ok", "count": 3,
                                               "detail": ""}},
            "evergreen_used": False, "evergreen_count": 0, "db_total": 35})
        with mock.patch.dict(sys.modules, {"daily_report": fake}):
            research._report("2026-12-01")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "2026-12-01")
        self.assertTrue(calls[0][1].startswith("Research — "))
        self.assertTrue(any("3" in line for line in calls[0][2]))

    def test_make_topic_defaults(self):
        topic = research.make_topic("UPI fraud se kaise bachein", "tech",
                                    "youtube search: UPI", "youtube")
        self.assertEqual(topic["id"], "upi-fraud-se-kaise-bachein")
        self.assertEqual(topic["status"], "DISCOVERED")
        self.assertEqual(topic["script_status"], "none")
        self.assertEqual(topic["video_status"], "not_built")
        self.assertEqual(topic["accuracy_confidence"], 0.75)


class FakeRequestsResp:
    """Minimal requests.get stand-in: raise_for_status() + json()."""

    def __init__(self, payload):
        self._payload = payload

    def raise_for_status(self):
        return None

    def json(self):
        return self._payload


HN_ITEMS = {
    11: {"type": "story",
         "title": "OpenAI releases new GPT model for coding",
         "score": 620, "descendants": 180},
    12: {"type": "story", "title": "NASA finds water on the Moon",
         "score": 45, "descendants": 10},
    13: {"type": "story", "title": "Ask HN: how do I learn piano?",
         "score": 300, "descendants": 90},
    14: {"type": "comment", "title": "a comment body",
         "score": 5, "descendants": 0},
    15: {"type": "story", "title": "My cat learned to open doors",
         "score": 900, "descendants": 300},
}


def hn_get(url, **kwargs):
    if url.endswith("/topstories.json"):
        return FakeRequestsResp([11, 12, 13, 14, 15])
    item_id = int(url.rsplit("/", 1)[-1].split(".")[0])
    return FakeRequestsResp(HN_ITEMS[item_id])


class TestHackerNews(unittest.TestCase):
    def setUp(self):
        research._LAST_RUN.update({"date": None, "discovered": 0,
                                   "per_source": {}, "evergreen_used": False,
                                   "evergreen_count": 0, "db_total": 0})

    def test_filters_and_scores(self):
        with mock.patch("requests.get", side_effect=hn_get):
            found = research._research_hackernews()
        # Ask HN, comments and keyword-less stories are skipped.
        self.assertEqual(len(found), 2)
        by_cat = {t["category"]: t for t in found}
        self.assertEqual(by_cat["tech"]["topic"],
                         "OpenAI releases new GPT model for coding")
        self.assertEqual(by_cat["tech"]["trend_score"], 10)  # 6+3+1
        self.assertEqual(by_cat["facts"]["topic"],
                         "NASA finds water on the Moon")
        self.assertEqual(by_cat["facts"]["trend_score"], 7)  # 6+1
        self.assertTrue(all(t["status"] == "DISCOVERED" for t in found))
        self.assertTrue(all(t["research_source"] == "hacker news"
                            for t in found))
        self.assertEqual(research._LAST_RUN["per_source"]
                         ["hacker_news"]["status"], "ok")

    def test_word_boundary_ai_does_not_match_email(self):
        # "ai" must not match inside "Available"/"email".
        self.assertIsNone(research._hn_category(
            "Available again: my email setup"))
        self.assertEqual(research._hn_category("AI beats humans at Go"),
                         "tech")

    def test_list_failure_returns_empty(self):
        with mock.patch("requests.get",
                        side_effect=Exception("dns down")):
            found = research._research_hackernews()
        self.assertEqual(found, [])
        self.assertEqual(research._LAST_RUN["per_source"]
                         ["hacker_news"]["status"], "failed")

    def test_one_bad_item_skips_only_it(self):
        def flaky(url, **kwargs):
            if "/item/11." in url:
                raise Exception("timeout")
            return hn_get(url, **kwargs)

        with mock.patch("requests.get", side_effect=flaky):
            found = research._research_hackernews()
        self.assertEqual([t["topic"] for t in found],
                         ["NASA finds water on the Moon"])


ARCTIC_ROWS = {
    "technology": [
        {"title": "New AI chip beats every benchmark",
         "score": 1200, "num_comments": 300},
        {"title": "Why my phone battery dies fast",
         "score": 50, "num_comments": 5},
        {"title": "[deleted]", "score": 9999, "num_comments": 999},
        {"title": "Short", "score": 8000, "num_comments": 100},
    ],
}


def arctic_get(url, **kwargs):
    sub = (kwargs.get("params") or {}).get("subreddit")
    return FakeRequestsResp({"data": ARCTIC_ROWS.get(sub, [])})


class TestLast30Days(unittest.TestCase):
    def setUp(self):
        research._LAST_RUN.update({"date": None, "discovered": 0,
                                   "per_source": {}, "evergreen_used": False,
                                   "evergreen_count": 0, "db_total": 0})

    def test_ranks_by_engagement_and_maps_categories(self):
        with mock.patch("requests.get", side_effect=arctic_get):
            found = research._research_last30days()
        # 2 halves x top 2 per half for r/technology only; junk rows
        # ([deleted], <10 chars) are skipped despite top engagement.
        tech = [t for t in found
                if t["research_source"] == "last30days r/technology"]
        self.assertEqual(len(tech), 4)  # 2 per half, same rows twice
        self.assertEqual(tech[0]["topic"],
                         "New AI chip beats every benchmark")
        self.assertEqual(tech[0]["category"], "tech")
        self.assertEqual(tech[0]["trend_score"], 9)  # 6+2+1
        self.assertEqual(tech[1]["topic"],
                         "Why my phone battery dies fast")
        self.assertTrue(all(t["status"] == "DISCOVERED" for t in found))
        self.assertEqual(research._LAST_RUN["per_source"]
                         ["last30days"]["status"], "ok")

    def test_one_sub_422_continues_with_others(self):
        def flaky(url, **kwargs):
            if (kwargs.get("params") or {}).get("subreddit") == "health":
                raise Exception("422 slow down")
            return arctic_get(url, **kwargs)

        with mock.patch("requests.get", side_effect=flaky):
            found = research._research_last30days()
        self.assertTrue(any("technology" in t["research_source"]
                            for t in found))
        self.assertEqual(research._LAST_RUN["per_source"]
                         ["last30days"]["status"], "ok")

    def test_all_subs_fail_returns_empty(self):
        with mock.patch("requests.get",
                        side_effect=Exception("host down")):
            found = research._research_last30days()
        self.assertEqual(found, [])
        self.assertEqual(research._LAST_RUN["per_source"]
                         ["last30days"]["status"], "failed")

    def test_new_sources_wired_into_run_research(self):
        tmp = tempfile.TemporaryDirectory()
        db = TopicDB(os.path.join(tmp.name, "topics_db.json"))
        hn = [research.make_topic("New AI chip beats benchmarks", "tech",
                                  "hacker news", "hackernews")]
        l30 = [research.make_topic("Why phones overheat in summer",
                                   "daily", "last30days r/technology",
                                   "last30days")]
        with mock.patch.object(research, "_research_rss",
                               return_value=[]), \
            mock.patch.object(research, "_research_youtube",
                              return_value=[]), \
            mock.patch.object(research, "_research_wikimedia",
                              return_value=[]), \
            mock.patch.object(research, "_research_pytrends",
                              return_value=[]), \
            mock.patch.object(research, "_research_hackernews",
                              return_value=hn), \
            mock.patch.object(research, "_research_last30days",
                              return_value=l30):
            added, _stats = research.run_research(db, max_topics=10)
        self.assertEqual(added, 2)
        self.assertEqual(len(db.all()), 2)
        tmp.cleanup()


class TestViralOutliers(unittest.TestCase):
    """Viral-multiple bonus in _research_youtube: views vs the
    channel's own median. Network is mocked; no secrets leak."""

    ENV = {"YOUTUBE_CLIENT_ID": "x", "YOUTUBE_CLIENT_SECRET": "y",
           "YOUTUBE_REFRESH_TOKEN": "z"}
    VIEWS = {"v1": 100, "v2": 200, "v3": 300, "v4": 400, "v5": 500,
             "w1": 50, "w2": 60, "w3": 70, "w4": 80,
             "va": 10000, "vb": 100, "vc": 999}

    def _fake_post(self, url, data=None, timeout=None):
        resp = mock.Mock()
        resp.json.return_value = {"access_token": "tok"}
        resp.raise_for_status.return_value = None
        return resp

    def _fake_get(self, url, params=None, headers=None, timeout=None):
        resp = mock.Mock()
        resp.raise_for_status.return_value = None
        if "search" in url and params and params.get("channelId"):
            ch = params["channelId"]
            if ch == "ch1":
                ids = [f"v{i}" for i in range(1, 6)]
            elif ch == "ch2":
                ids = [f"w{i}" for i in range(1, 5)]
            else:  # ch3: only 2 recent videos -> median meaningless
                ids = ["vc", "vd"]
            resp.json.return_value = {
                "items": [{"id": {"videoId": i}} for i in ids]}
        elif "search" in url:
            resp.json.return_value = {"items": [
                {"id": {"videoId": "va"},
                 "snippet": {"title": "Shahad ke fayde",
                             "channelId": "ch1"}},
                {"id": {"videoId": "vb"},
                 "snippet": {"title": "UPI fraud se bachein",
                             "channelId": "ch2"}},
                {"id": {"videoId": "vc"},
                 "snippet": {"title": "Chhota channel video",
                             "channelId": "ch3"}},
            ]}
        elif "videos" in url:
            ids = (params.get("id") or "").split(",")
            resp.json.return_value = {"items": [
                {"id": i, "statistics": {"viewCount": str(
                    self.VIEWS.get(i, 0))}} for i in ids]}
        return resp

    def test_outlier_gets_bonus_and_multiple(self):
        env = dict(os.environ)
        env.update(self.ENV)
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("requests.post", self._fake_post), \
                mock.patch("requests.get", self._fake_get):
            found = research._research_youtube()
        by_title = {t["title"]: t for t in found}
        va = by_title["Shahad ke fayde"]
        self.assertEqual(va["viral_multiple"], 33.33)
        # Base youtube scores are 7/7; x33.33 -> +2 (capped at 10).
        self.assertEqual(va["trend_score"], 9)
        self.assertEqual(va["viral_potential"], 9)
        vb = by_title["UPI fraud se bachein"]
        self.assertEqual(vb["viral_multiple"], 1.54)
        self.assertEqual(vb["trend_score"], 7)  # no bump below x2

    def test_channel_with_few_videos_skipped(self):
        env = dict(os.environ)
        env.update(self.ENV)
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("requests.post", self._fake_post), \
                mock.patch("requests.get", self._fake_get):
            found = research._research_youtube()
        vc = [t for t in found if t["title"] == "Chhota channel video"][0]
        self.assertNotIn("viral_multiple", vc)

    def test_outlier_api_failure_still_returns_topics(self):
        def _boom_get(url, params=None, headers=None, timeout=None):
            if params and params.get("channelId"):
                raise Exception("channel search failed")
            return self._fake_get(url, params, headers, timeout)

        env = dict(os.environ)
        env.update(self.ENV)
        with mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("requests.post", self._fake_post), \
                mock.patch("requests.get", _boom_get):
            found = research._research_youtube()
        # The source still succeeds; the bonus is just skipped.
        self.assertEqual(len(found), 9)
        self.assertTrue(all("viral_multiple" not in t for t in found))


if __name__ == "__main__":
    unittest.main()
