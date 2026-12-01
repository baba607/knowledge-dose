#!/usr/bin/env python3
"""Offline tests for daily_report — no network, no secrets. Writes go
to a temp dir (REPORTS_DIR / ALERTS_PATH are patched), never the real
repo content/ dir."""
import datetime as dt
import os
import sys
import tempfile
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import daily_report  # noqa: E402


class TestDailyReport(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.reports = os.path.join(self.tmp.name, "reports")
        self.alerts = os.path.join(self.tmp.name, "ALERTS.md")
        self._old_reports = daily_report.REPORTS_DIR
        self._old_alerts = daily_report.ALERTS_PATH
        daily_report.REPORTS_DIR = self.reports
        daily_report.ALERTS_PATH = self.alerts

    def tearDown(self):
        daily_report.REPORTS_DIR = self._old_reports
        daily_report.ALERTS_PATH = self._old_alerts
        self.tmp.cleanup()

    def test_append_section_creates_file_with_header(self):
        path = daily_report.append_section("2026-12-02", "Research",
                                           ["discovered: 31 topics"])
        self.assertTrue(path and os.path.exists(path))
        text = open(path, encoding="utf-8").read()
        self.assertIn("# Knowledge Dose — Daily Report 2026-12-02", text)
        self.assertIn("## Research", text)
        self.assertIn("discovered: 31 topics", text)

    def test_append_section_appends_without_duplicating_title(self):
        daily_report.append_section("2026-12-02", "Research", ["a"])
        daily_report.append_section("2026-12-02", "Selection", ["b"])
        text = daily_report.read_report("2026-12-02")
        self.assertEqual(text.count("# Knowledge Dose — Daily Report"), 1)
        self.assertIn("## Research", text)
        self.assertIn("## Selection", text)

    def test_read_report_missing_day_is_empty(self):
        self.assertEqual(daily_report.read_report("2099-01-01"), "")

    def test_report_path_uses_date(self):
        self.assertTrue(
            daily_report.report_path("2026-12-02").endswith("2026-12-02.md"))

    def test_ist_today_is_today_in_ist(self):
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        self.assertEqual(daily_report.ist_today(),
                         dt.datetime.now(ist).date().isoformat())

    def test_append_alert_valid_condition_recorded(self):
        path = daily_report.append_alert("api_token_issue",
                                         "YouTube refresh token expired")
        self.assertTrue(path and os.path.exists(path))
        text = open(path, encoding="utf-8").read()
        self.assertIn("api_token_issue", text)
        self.assertIn("YouTube refresh token expired", text)

    def test_append_alert_all_six_conditions_accepted(self):
        for cond in daily_report.ALERT_CONDITIONS:
            self.assertIsNotNone(daily_report.append_alert(cond, "x"))
        self.assertEqual(len(daily_report.ALERT_CONDITIONS), 6)

    def test_append_alert_unknown_condition_refused(self):
        self.assertIsNone(daily_report.append_alert("video_published",
                                                    "all good"))
        self.assertFalse(os.path.exists(self.alerts))

    def test_append_section_never_raises(self):
        # REPORTS_DIR pointing at an existing file: makedirs fails, the
        # function must return None instead of raising.
        blocker = os.path.join(self.tmp.name, "blocker")
        open(blocker, "w").close()
        daily_report.REPORTS_DIR = blocker
        self.assertIsNone(
            daily_report.append_section("2026-12-02", "X", ["y"]))


if __name__ == "__main__":
    unittest.main()
