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


if __name__ == "__main__":
    unittest.main()
