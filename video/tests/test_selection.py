#!/usr/bin/env python3
"""Offline tests for select_topics — no network, no secrets.
daily_report.py is absent in tests; the guarded report call must
never break selection."""
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

from topic_db import TopicDB, default_topic  # noqa: E402
import select_topics as st  # noqa: E402


def mk_topic(topic_id, title, category="facts", **over):
    topic = default_topic()
    topic.update({"id": topic_id, "topic": title, "title": title,
                  "category": category, "status": "DISCOVERED",
                  "script_status": "none", "video_status": "not_built",
                  "accuracy_confidence": 0.85, "trend_score": 5,
                  "viral_potential": 5, "search_potential": 5,
                  "audience_interest": 5, "share_potential": 5,
                  "practical_value": 5})
    topic.update(over)
    return topic


def make_db(path, topics):
    db = TopicDB(path)
    for topic in topics:
        ok, reason = db.add(topic)
        assert ok, reason
    return db


class TestScoring(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "topics_db.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_accuracy_dominates(self):
        """Largest single weight is accuracy (0.25): a high-accuracy
        topic with moderate trend/viral outscores a low-accuracy
        topic with high trend/viral."""
        db = make_db(self.path, [
            mk_topic("a", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.98, trend_score=6,
                     viral_potential=6),
            mk_topic("b", "Octopus ke teen dil aur neela khoon",
                     accuracy_confidence=0.71, trend_score=8,
                     viral_potential=8),
        ])
        score_a = st.score_topic(db.get("a"), db)
        score_b = st.score_topic(db.get("b"), db)
        self.assertGreater(score_a, score_b)

    def test_accuracy_below_floor_rejected(self):
        db = make_db(self.path, [
            mk_topic("low", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.6, trend_score=9,
                     viral_potential=9),
            mk_topic("ok", "Octopus ke teen dil aur neela khoon",
                     accuracy_confidence=0.85, trend_score=6,
                     viral_potential=6),
            mk_topic("ok2", "Bijli ka bill kam karne ke tareeke",
                     category="daily", accuracy_confidence=0.85,
                     trend_score=6, viral_potential=6, practical_value=8),
        ])
        queue = st.select(db, "2026-12-03")
        ids = {queue["video1"]["topic_id"], queue["video2"]["topic_id"]}
        self.assertNotIn("low", ids)
        reasons = [r for _, r in st._LAST_SELECTION["rejections"]]
        self.assertTrue(any("0.6" in r for r in reasons))
        self.assertTrue(any(e["topic_id"] == "low"
                            for e in db.rejected()))

    def test_score_formula_spot_check(self):
        """Weights add to 1.0 and the formula matches the spec."""
        db = make_db(self.path, [mk_topic("a", "Shahad kabhi kharab nahi")])
        topic = db.get("a")
        got = st.score_topic(topic, db)
        # No published history: deficits = targets; facts deficit 0.15.
        expected = round(
            0.25 * 8.5 + 0.15 * 5 + 0.12 * 5 + 0.10 * 5
            + 0.10 * 5 + 0.08 * 5 + 0.07 * 5
            + 0.05 * (10 * 0.15) + 0.05 * 5 + 0.03 * 7, 2)
        self.assertEqual(got, expected)


class TestTargetDate(unittest.TestCase):
    """target_date(): the research job is scheduled 23:00 IST but
    GitHub often fires it after midnight (2026-12-02: 00:45 IST).
    Before 04:00 IST the queue is for TODAY (videos still due
    today); from 04:00 on it is for TOMORROW."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "topics_db.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_late_evening_targets_tomorrow(self):
        now = datetime(2026, 12, 1, 23, 30, tzinfo=st.IST)
        self.assertEqual(st.target_date(now), "2026-12-02")

    def test_after_midnight_targets_today(self):
        now = datetime(2026, 12, 2, 0, 45, tzinfo=st.IST)
        self.assertEqual(st.target_date(now), "2026-12-02")

    def test_0359_targets_today(self):
        now = datetime(2026, 12, 2, 3, 59, tzinfo=st.IST)
        self.assertEqual(st.target_date(now), "2026-12-02")

    def test_0400_targets_tomorrow(self):
        now = datetime(2026, 12, 2, 4, 0, tzinfo=st.IST)
        self.assertEqual(st.target_date(now), "2026-12-03")

    def test_noon_targets_tomorrow(self):
        now = datetime(2026, 12, 2, 12, 0, tzinfo=st.IST)
        self.assertEqual(st.target_date(now), "2026-12-03")

    def test_cli_auto_wires_target_date(self):
        db = make_db(self.path, [
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.95, trend_score=8,
                     viral_potential=8),
            mk_topic("t1", "UPI fraud se kaise bachein", category="tech",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=7, practical_value=7),
        ])
        queue_path = os.path.join(self.tmp.name, "queue.json")
        with mock.patch.object(st, "_report"), \
                mock.patch.object(st, "target_date",
                                  return_value="2026-12-03"):
            rc = st.main(["--date", "auto", "--db", self.path,
                          "--queue", queue_path])
        self.assertEqual(rc, 0)
        with open(queue_path, encoding="utf-8") as f:
            queue = json.load(f)
        self.assertEqual(queue["date"], "2026-12-03")


class TestSelectionRules(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = os.path.join(self.tmp.name, "topics_db.json")

    def tearDown(self):
        self.tmp.cleanup()

    def test_video2_different_category(self):
        db = make_db(self.path, [
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.95, trend_score=8,
                     viral_potential=8),
            mk_topic("f2", "Octopus ke teen dil aur neela khoon",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=7),
            mk_topic("t1", "UPI fraud se kaise bachein", category="tech",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=8, practical_value=7),
            mk_topic("d1", "Bijli ka bill kam karne ke tareeke",
                     category="daily", accuracy_confidence=0.85,
                     trend_score=6, viral_potential=6, practical_value=8),
        ])
        queue = st.select(db, "2026-12-03")
        self.assertEqual(queue["video1"]["slot"], "morning")
        self.assertEqual(queue["video2"]["slot"], "evening")
        self.assertNotEqual(queue["video1"]["category"],
                            queue["video2"]["category"])
        self.assertIsNone(queue["same_category_exception"])
        self.assertEqual(db.get(queue["video1"]["topic_id"])["status"],
                         "APPROVED_BY_AI_QC")
        self.assertEqual(db.get(queue["video2"]["topic_id"])["status"],
                         "APPROVED_BY_AI_QC")

    def test_same_category_exception_at_trend_9_5(self):
        db = make_db(self.path, [
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.95, trend_score=8,
                     viral_potential=8, practical_value=8,
                     audience_interest=8),
            mk_topic("f2", "Octopus ke teen dil aur neela khoon",
                     accuracy_confidence=0.75, trend_score=9.5,
                     viral_potential=7, practical_value=5),
        ])
        queue = st.select(db, "2026-12-03")
        self.assertEqual(queue["video1"]["category"], "facts")
        self.assertEqual(queue["video2"]["category"], "facts")
        self.assertIsNotNone(queue["same_category_exception"])
        self.assertIn("9.5", queue["same_category_exception"])

    def test_same_category_swapped_without_exception(self):
        db = make_db(self.path, [
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.95, trend_score=8,
                     viral_potential=8, practical_value=8,
                     audience_interest=8),
            mk_topic("f2", "Octopus ke teen dil aur neela khoon",
                     accuracy_confidence=0.9, trend_score=8,
                     viral_potential=7, practical_value=7),
            mk_topic("t1", "UPI fraud se kaise bachein", category="tech",
                     accuracy_confidence=0.8, trend_score=6,
                     viral_potential=6, practical_value=7),
        ])
        queue = st.select(db, "2026-12-03")
        self.assertNotEqual(queue["video1"]["category"],
                            queue["video2"]["category"])
        self.assertIsNone(queue["same_category_exception"])

    def test_most_deficit_priority_on_near_ties(self):
        db = make_db(self.path, [
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.92, trend_score=7,
                     viral_potential=7),
            mk_topic("h1", "Vitamin D ki kami", category="health",
                     accuracy_confidence=0.85, trend_score=7,
                     viral_potential=7,
                     verified_sources=["https://www.who.int/news"]),
            mk_topic("t1", "UPI fraud se kaise bachein", category="tech",
                     accuracy_confidence=0.8, trend_score=6,
                     viral_potential=6, practical_value=7),
            mk_topic("d1", "Bijli ka bill kam karne ke tareeke",
                     category="daily", accuracy_confidence=0.8,
                     trend_score=6, viral_potential=6, practical_value=8),
        ])
        # No published history: health deficit 0.40 is the largest.
        self.assertEqual(db.most_deficit_category(window=30), "health")
        s_facts = st.score_topic(db.get("f1"), db)
        s_health = st.score_topic(db.get("h1"), db)
        self.assertGreater(s_facts, s_health)
        self.assertLessEqual(s_facts - s_health, 0.5)  # near-tie
        queue = st.select(db, "2026-12-03")
        # Near-tie -> most-deficit (health) wins Video 1.
        self.assertEqual(queue["video1"]["topic_id"], "h1")

    def test_health_without_source_selectable_pending_script_time(self):
        # No source attached yet: the topic is selectable — the script
        # factory (verify script_time=True) is the last gate.
        db = make_db(self.path, [
            mk_topic("h1", "Vitamin D ki kami", category="health",
                     accuracy_confidence=0.9, trend_score=9,
                     viral_potential=9),
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=7),
            mk_topic("t1", "UPI fraud se kaise bachein", category="tech",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=7, practical_value=7),
        ])
        queue = st.select(db, "2026-12-03")
        ids = {queue["video1"]["topic_id"], queue["video2"]["topic_id"]}
        self.assertIn("h1", ids)
        self.assertFalse(any(e["topic_id"] == "h1"
                             for e in db.rejected()))

    def test_health_with_untrusted_source_still_rejected(self):
        # An ATTACHED untrusted source (healthline) is a hard reject.
        db = make_db(self.path, [
            mk_topic("h1", "Vitamin D ki kami", category="health",
                     accuracy_confidence=0.9, trend_score=9,
                     viral_potential=9,
                     verified_sources=["https://www.healthline.com/x"]),
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=7),
            mk_topic("t1", "UPI fraud se kaise bachein", category="tech",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=7, practical_value=7),
        ])
        queue = st.select(db, "2026-12-03")
        ids = {queue["video1"]["topic_id"], queue["video2"]["topic_id"]}
        self.assertNotIn("h1", ids)
        self.assertTrue(any(e["topic_id"] == "h1"
                            for e in db.rejected()))

    def test_queue_json_shape_via_cli(self):
        db = make_db(self.path, [
            mk_topic("f1", "Shahad kabhi kharab nahi",
                     accuracy_confidence=0.95, trend_score=8,
                     viral_potential=8),
            mk_topic("t1", "UPI fraud se kaise bachein", category="tech",
                     accuracy_confidence=0.9, trend_score=7,
                     viral_potential=7, practical_value=7),
        ])
        queue_path = os.path.join(self.tmp.name, "queue.json")
        with mock.patch.object(st, "_report"):
            rc = st.main(["--date", "2026-12-03", "--db", self.path,
                          "--queue", queue_path])
        self.assertEqual(rc, 0)
        with open(queue_path, encoding="utf-8") as f:
            queue = json.load(f)
        self.assertEqual(queue["date"], "2026-12-03")
        for key in ("video1", "video2"):
            self.assertIn("topic_id", queue[key])
            self.assertIn("category", queue[key])
            self.assertIn("score", queue[key])
        self.assertEqual(queue["video1"]["slot"], "morning")
        self.assertEqual(queue["video2"]["slot"], "evening")
        self.assertIn("same_category_exception", queue)

    def test_summarize_without_daily_report(self):
        heading, lines = st.summarize()
        self.assertTrue(heading.startswith("Selection — "))
        self.assertTrue(lines)

    def test_report_guard_absent_module(self):
        # daily_report missing entirely: the guarded call warns, never raises.
        with mock.patch.dict(sys.modules, {"daily_report": None}):
            st._report("2026-12-01")

    def test_report_called_with_fake_daily_report(self):
        import types
        calls = []
        fake = types.ModuleType("daily_report")
        fake.append_section = lambda d, h, l: calls.append((d, h, l))
        st._LAST_SELECTION.update({
            "date": "2026-12-01",
            "video1": {"topic_id": "f1", "category": "facts",
                       "slot": "morning", "score": 6.5},
            "video2": {"topic_id": "t1", "category": "tech",
                       "slot": "evening", "score": 6.9},
            "deficits": {"health": 0.4}, "rejections": [],
            "same_category_exception": None})
        with mock.patch.dict(sys.modules, {"daily_report": fake}):
            st._report("2026-12-01")
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][0], "2026-12-01")
        self.assertTrue(calls[0][1].startswith("Selection — "))
        self.assertTrue(any("f1" in line for line in calls[0][2]))


if __name__ == "__main__":
    unittest.main()
