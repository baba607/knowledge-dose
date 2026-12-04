#!/usr/bin/env python3
"""Offline tests for analytics — no network, no secrets. API calls are
mocked out; only the pure learning / strategy logic is exercised."""
import os
import sys
import tempfile
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

from topic_db import TopicDB, default_topic  # noqa: E402
import analytics  # noqa: E402


def mk_topic(topic_id, title, category="facts", status="DISCOVERED", **over):
    topic = default_topic()
    topic.update({"id": topic_id, "topic": title, "title": title,
                  "category": category, "status": status})
    topic.update(over)
    return topic


class TestEngagement(unittest.TestCase):
    def test_zero_views_is_zero(self):
        self.assertEqual(analytics.engagement({"views": 0, "likes": 5}), 0.0)
        self.assertEqual(analytics.engagement({}), 0.0)
        self.assertEqual(analytics.engagement(None), 0.0)

    def test_engagement_ratio(self):
        perf = {"views": 1000, "likes": 50, "comments": 10,
                "shares": 20, "saves": 20}
        self.assertAlmostEqual(analytics.engagement(perf), 0.10)


class TestLearn(unittest.TestCase):
    def _db(self, topics):
        tmp = tempfile.TemporaryDirectory()
        path = os.path.join(tmp.name, "topics_db.json")
        db = TopicDB(path)
        db.load()
        for t in topics:
            db.add(t)
        self.addCleanup(tmp.cleanup)
        return db

    def test_no_published_topics_nothing_learned(self):
        db = self._db([mk_topic("a", "Shahad kabhi kharab nahi hota")])
        notes = []
        self.assertEqual(analytics.learn(db, notes), (0, 0))
        self.assertTrue(any("nothing to learn" in n for n in notes))

    def test_strong_performer_bumps_similar_topic(self):
        strong = mk_topic("p1", "Shahad kabhi kharab nahi hota",
                          status="ANALYZED",
                          performance={"views": 1000, "likes": 100,
                                       "comments": 20, "shares": 30,
                                       "saves": 10})
        weak = mk_topic("p2", "Namak ka itihas", status="ANALYZED",
                        performance={"views": 1000, "likes": 1,
                                     "comments": 0, "shares": 0, "saves": 0})
        cand = mk_topic("c1", "Shahad kabhi kharab hota hai kya",
                        trend_score=5, viral_potential=5)
        db = self._db([strong, weak, cand])
        bumped, lowered = analytics.learn(db, notes=[])
        self.assertEqual(bumped, 1)
        got = db.get("c1")
        self.assertEqual(got["trend_score"], 6)
        self.assertEqual(got["viral_potential"], 6)
        self.assertIn("learning_notes", got)

    def test_weak_performer_lowers_similar_topic(self):
        strong = mk_topic("p1", "Shahad kabhi kharab nahi hota",
                          status="ANALYZED",
                          performance={"views": 1000, "likes": 100,
                                       "comments": 20, "shares": 30,
                                       "saves": 10})
        weak = mk_topic("p2", "Namak ka itihas", status="ANALYZED",
                        performance={"views": 1000, "likes": 1,
                                     "comments": 0, "shares": 0, "saves": 0})
        cand = mk_topic("c1", "Namak ka itihas aur prakar",
                        trend_score=5, viral_potential=5)
        db = self._db([strong, weak, cand])
        bumped, lowered = analytics.learn(db, notes=[])
        self.assertEqual(lowered, 1)
        got = db.get("c1")
        self.assertEqual(got["trend_score"], 4)
        self.assertEqual(got["viral_potential"], 4)

    def test_scores_clamped_at_bounds(self):
        strong = mk_topic("p1", "Shahad kabhi kharab nahi hota",
                          status="ANALYZED",
                          performance={"views": 100, "likes": 50,
                                       "comments": 5, "shares": 5,
                                       "saves": 5})
        cand = mk_topic("c1", "Shahad kabhi kharab hota hai",
                        trend_score=10, viral_potential=10)
        db = self._db([strong, cand])
        analytics.learn(db, notes=[])
        got = db.get("c1")
        self.assertEqual(got["trend_score"], 10)  # capped, not 11
        self.assertEqual(got["viral_potential"], 10)

    def test_different_category_not_bumped(self):
        strong = mk_topic("p1", "Shahad kabhi kharab nahi hota",
                          category="facts", status="ANALYZED",
                          performance={"views": 1000, "likes": 100,
                                       "comments": 20, "shares": 30,
                                       "saves": 10})
        cand = mk_topic("c1", "Shahad aur sehat", category="health",
                        trend_score=5, viral_potential=5)
        db = self._db([strong, cand])
        self.assertEqual(analytics.learn(db, notes=[]), (0, 0))


class TestCommentIdeas(unittest.TestCase):
    def _db(self, topics):
        tmp = tempfile.TemporaryDirectory()
        path = os.path.join(tmp.name, "topics_db.json")
        db = TopicDB(path)
        db.load()
        for t in topics:
            db.add(t)
        self.addCleanup(tmp.cleanup)
        return db

    def test_question_comment_becomes_discovered_topic(self):
        db = self._db([])
        notes = []
        comments = {"vid1": ["vitamin D ke baare me video banao please?",
                             "nice video"]}
        n = analytics.comment_ideas(comments, db, notes)
        self.assertEqual(n, 1)
        discovered = db.by_status("DISCOVERED")
        self.assertEqual(len(discovered), 1)
        self.assertEqual(discovered[0]["research_source"],
                         "audience comment")

    def test_short_or_duplicate_comment_ignored(self):
        db = self._db([mk_topic("x", "Vitamin D ke baare me video")])
        notes = []
        comments = {"vid1": ["vitamin D ke baare me video banao please?",
                             "ok"]}
        n = analytics.comment_ideas(comments, db, notes)
        self.assertEqual(n, 0)


class TestApiFailureIsExitZero(unittest.TestCase):
    def test_yt_stats_without_secrets_returns_empty(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            self.assertEqual(analytics.yt_stats(["abc"]), {})

    def test_fb_ig_insights_on_http_failure_return_empty(self):
        # Never hit the real Graph API in tests.
        with mock.patch("requests.get",
                        side_effect=Exception("no network")):
            self.assertEqual(analytics.fb_insights("123", "tok"), {})
            self.assertEqual(analytics.ig_insights("123", "tok"), {})


class TestCommentTriage(unittest.TestCase):
    def _db(self, topics):
        tmp = tempfile.TemporaryDirectory()
        path = os.path.join(tmp.name, "topics_db.json")
        db = TopicDB(path)
        db.load()
        for t in topics:
            db.add(t)
        self.addCleanup(tmp.cleanup)
        return db

    def test_piles_classified_hindi_aware(self):
        self.assertEqual(
            analytics.triage_comment("विटामिन डी की कमी के लक्षण क्या हैं?")[0],
            "question")
        self.assertEqual(
            analytics.triage_comment("ये जानकारी गलत है, सही नहीं है")[0],
            "correction")
        self.assertEqual(
            analytics.triage_comment("बहुत बढ़िया वीडियो, धन्यवाद!")[0],
            "praise")
        self.assertEqual(
            analytics.triage_comment("मेरा चैनल देखो http://example.com")[0],
            "bait")
        self.assertEqual(
            analytics.triage_comment("subscribe karo please")[0], "bait")
        self.assertEqual(analytics.triage_comment("ok")[0], "other")
        self.assertEqual(analytics.triage_comment("")[0], "other")
        # A question containing a correction word is still a question.
        self.assertEqual(
            analytics.triage_comment("क्या ये जानकारी गलत है?")[0],
            "question")

    def test_repeated_question_becomes_topic(self):
        db = self._db([])
        notes = []
        q = "विटामिन डी की कमी के लक्षण क्या हैं?"
        comments = {"vid1": [q, "बहुत बढ़िया!"],
                    "vid2": [q, "subscribe karo please"]}
        counts, added = analytics.triage_comments(comments, db, notes)
        self.assertEqual(added, 1)
        self.assertEqual(counts["question"], 2)
        self.assertEqual(counts["praise"], 1)
        self.assertEqual(counts["bait"], 1)
        discovered = db.by_status("DISCOVERED")
        self.assertEqual(len(discovered), 1)
        self.assertEqual(discovered[0]["research_source"],
                         "audience_comments")
        self.assertEqual(discovered[0]["category"], "health")
        self.assertEqual(discovered[0]["audience_question"], q)

    def test_single_question_not_added_by_triage(self):
        db = self._db([])
        notes = []
        comments = {"vid1": ["विटामिन डी की कमी के लक्षण क्या हैं?"]}
        counts, added = analytics.triage_comments(comments, db, notes)
        self.assertEqual(added, 0)
        self.assertEqual(counts["question"], 1)
        self.assertEqual(db.by_status("DISCOVERED"), [])

    def test_corrections_logged_in_notes(self):
        db = self._db([])
        notes = []
        comments = {"vid1": ["ये जानकारी गलत है, सही नहीं है",
                             "बहुत बढ़िया वीडियो!"]}
        analytics.triage_comments(comments, db, notes)
        self.assertTrue(any("correction to verify" in n for n in notes))
        self.assertTrue(any("comment triage:" in n for n in notes))


if __name__ == "__main__":
    unittest.main()
