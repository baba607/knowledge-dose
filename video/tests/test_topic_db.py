#!/usr/bin/env python3
"""Offline tests for topic_db — no network, no secrets."""
import os
import sys
import tempfile
import unittest
from datetime import date, timedelta

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

from topic_db import (TopicDB, default_topic, normalize_title,  # noqa: E402
                      similarity, slugify, CATEGORY_TARGETS)


def mk_topic(topic_id, title, category="facts", **over):
    topic = default_topic()
    topic.update({"id": topic_id, "topic": title, "title": title,
                  "category": category})
    topic.update(over)
    return topic


class TestHelpers(unittest.TestCase):
    def test_normalize_title(self):
        self.assertEqual(normalize_title("Shahad!  | Knowledge Dose"),
                         "shahad")
        self.assertEqual(normalize_title("  Diabetes   Ke   Signs "),
                         "diabetes ke signs")

    def test_similarity(self):
        self.assertEqual(similarity("a b c", "a b c"), 1.0)
        self.assertEqual(similarity("a b c", "x y z"), 0.0)
        self.assertAlmostEqual(similarity("diabetes early signs",
                                          "diabetes early warning signs"),
                               3 / 4)

    def test_slugify(self):
        self.assertEqual(slugify("Diabetes Early Signs"),
                         "diabetes-early-signs")
        self.assertTrue(slugify("मधुमेह के लक्षण").startswith("topic-"))


class TestTopicDB(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "topics_db.json")
        self.db = TopicDB(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_add_and_get(self):
        ok, reason = self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        self.assertTrue(ok, reason)
        self.assertEqual(self.db.get("t1")["title"],
                         "Shahad kabhi kharab nahi")
        # Every required field is present.
        for field in ("id", "topic", "title", "category", "slot", "hook",
                      "desc_extra", "script", "image_query", "stock_query",
                      "research_source", "research_date", "trend_score",
                      "viral_potential", "search_potential",
                      "audience_interest", "share_potential",
                      "practical_value", "accuracy_confidence", "status",
                      "script_status", "video_status", "published_platforms",
                      "publishing_date", "performance", "reuse_eligible",
                      "verified_sources", "verification_date",
                      "verification_notes"):
            self.assertIn(field, self.db.get("t1"))

    def test_add_duplicate_id_rejected(self):
        self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        ok, reason = self.db.add(mk_topic("t1", "Bilkul alag topic"))
        self.assertFalse(ok)
        self.assertIn("duplicate id", reason)

    def test_add_duplicate_title_rejected(self):
        self.db.add(mk_topic("t1", "Diabetes ke early warning signs"))
        ok, reason = self.db.add(
            mk_topic("t2", "Diabetes ke early warning signs!"))
        self.assertFalse(ok)
        self.assertIn("t1", reason)

    def test_add_similar_title_rejected(self):
        self.db.add(mk_topic("t1", "Diabetes ke early warning signs"))
        ok, _ = self.db.add(
            mk_topic("t2", "Diabetes early warning signs"))
        self.assertFalse(ok)  # Jaccard 3/4 = 0.75 >= 0.7

    def test_add_dissimilar_title_ok(self):
        self.db.add(mk_topic("t1", "Diabetes ke early warning signs"))
        ok, reason = self.db.add(mk_topic("t2", "Octopus ke teen dil"))
        self.assertTrue(ok, reason)

    def test_find_duplicates_threshold(self):
        self.db.add(mk_topic("t1", "Bijli ka bill kam karne ke tareeke"))
        dups = self.db.find_duplicates(
            mk_topic("x", "Bijli bill kam karne ke tareeke"))
        self.assertIn("t1", dups)
        dups = self.db.find_duplicates(
            mk_topic("x", "Bijli bill kam karne ke tareeke"),
            threshold=0.95)
        self.assertEqual(dups, [])

    def test_cooldown_blocks_recent_publish(self):
        self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        self.db.record_published("t1", ["youtube"], date.today().isoformat())
        self.assertTrue(self.db.is_cooling_down("t1"))

    def test_cooldown_allows_reuse_reason(self):
        self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        self.db.record_published("t1", ["youtube"], date.today().isoformat())
        self.db.mark("t1", "PUBLISHED",
                     reuse_reason="new study update, fresh angle")
        self.assertFalse(self.db.is_cooling_down("t1"))

    def test_cooldown_expires_after_90_days(self):
        self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        old = (date.today() - timedelta(days=100)).isoformat()
        self.db.record_published("t1", ["youtube"], old)
        self.assertFalse(self.db.is_cooling_down("t1"))

    def test_category_balance_math(self):
        # Hand-built published history: 10 videos.
        history = ([("health", 2), ("tech", 3), ("daily", 2),
                    ("facts", 3)])
        n = 0
        for cat, count in history:
            for _ in range(count):
                n += 1
                self.db.data["published_history"].append({
                    "topic_id": f"h{n}", "category": cat,
                    "platforms": ["youtube"],
                    "date": f"2026-11-{n:02d}"})
        balance = self.db.category_balance(window=None)
        self.assertEqual(balance["health"]["count"], 2)
        self.assertAlmostEqual(balance["health"]["share"], 0.2)
        self.assertAlmostEqual(balance["health"]["deficit"],
                               CATEGORY_TARGETS["health"] - 0.2)
        self.assertAlmostEqual(balance["tech"]["deficit"], 0.25 - 0.3)
        self.assertAlmostEqual(balance["facts"]["deficit"], 0.15 - 0.3)
        # Most-deficit category is health (+0.20).
        self.assertEqual(self.db.most_deficit_category(window=30), "health")
        # Window of the 5 most recent (all facts/tech by date order).
        recent = self.db.category_balance(window=5)
        self.assertEqual(sum(v["count"] for v in recent.values()), 5)

    def test_category_balance_empty_history(self):
        balance = self.db.category_balance(window=None)
        for cat, target in CATEGORY_TARGETS.items():
            self.assertEqual(balance[cat]["count"], 0)
            self.assertEqual(balance[cat]["share"], 0.0)
            self.assertAlmostEqual(balance[cat]["deficit"], target)

    def test_most_deficit_uses_overall_when_few_published(self):
        self.db.data["published_history"].append({
            "topic_id": "h1", "category": "facts",
            "platforms": ["youtube"], "date": "2026-11-30"})
        # <5 published -> overall balance; health deficit 0.40 is max.
        self.assertEqual(self.db.most_deficit_category(window=30), "health")

    def test_lifecycle_mark(self):
        self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        self.assertTrue(self.db.mark("t1", "SCRIPTED",
                                     script_status="ready"))
        self.assertEqual(self.db.get("t1")["status"], "SCRIPTED")
        self.assertEqual(self.db.get("t1")["script_status"], "ready")
        self.assertFalse(self.db.mark("missing", "SCRIPTED"))

    def test_record_rejection(self):
        topic = mk_topic("t1", "Shahad kabhi kharab nahi")
        self.db.add(topic)
        self.db.record_rejection(topic, "accuracy_confidence 0.5 below 0.7")
        rejected = self.db.rejected()
        self.assertEqual(len(rejected), 1)
        self.assertEqual(rejected[0]["topic_id"], "t1")
        self.assertIn("0.5", rejected[0]["reason"])

    def test_record_published(self):
        self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        self.assertTrue(self.db.record_published(
            "t1", ["youtube", "facebook"], "2026-12-02"))
        topic = self.db.get("t1")
        self.assertEqual(topic["status"], "PUBLISHED")
        self.assertEqual(topic["video_status"], "published")
        self.assertEqual(topic["publishing_date"], "2026-12-02")
        self.assertEqual(len(self.db.published()), 1)
        self.assertFalse(self.db.record_published("nope", [], "2026-12-02"))

    def test_persistence_roundtrip(self):
        self.db.add(mk_topic("t1", "Shahad kabhi kharab nahi"))
        db2 = TopicDB(self.path)
        self.assertEqual(db2.get("t1")["title"],
                         "Shahad kabhi kharab nahi")


if __name__ == "__main__":
    unittest.main()
