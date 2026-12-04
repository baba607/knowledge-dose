#!/usr/bin/env python3
"""Offline tests for package_lint — title + thumbnail as one pairing.
No network, no keys: pure functions on strings."""
import os
import sys
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import package_lint  # noqa: E402

SHORT_TITLE = "शहद कभी खराब नहीं होता — 3000 साल पुराना रहस्य"


class TestLintPackage(unittest.TestCase):
    def test_short_title_no_thumb_text_is_clean(self):
        res = package_lint.lint_package(SHORT_TITLE)
        self.assertEqual(res["issues"], [])
        self.assertTrue(any("no separate thumbnail text" in n
                            for n in res["notes"]))
        self.assertEqual(res["score"], 10)

    def test_title_over_60_is_issue(self):
        title = "शहद " * 20 + "कभी खराब नहीं होता — बहुत लंबा शीर्षक"
        res = package_lint.lint_package(title)
        self.assertTrue(any("over 60" in i for i in res["issues"]))
        self.assertLess(res["score"], 10)

    def test_title_41_to_60_is_mobile_note(self):
        title = "शहद कभी खराब नहीं होता — 3000 साल पुराना रहस्य है"
        self.assertTrue(40 < len(title) <= 60)
        res = package_lint.lint_package(title)
        self.assertEqual(res["issues"], [])
        self.assertTrue(any("40-char mobile" in n for n in res["notes"]))

    def test_long_thumbnail_text_is_issue(self):
        res = package_lint.lint_package(
            SHORT_TITLE,
            "शहद कभी खराब नहीं होता और ये बहुत लंबी बात है जानिए")
        self.assertTrue(any("thumbnail text is" in i and "unreadable" in i
                            for i in res["issues"]))

    def test_four_word_thumbnail_text_is_note(self):
        res = package_lint.lint_package(SHORT_TITLE, "शहद का रहस्य जानिए")
        self.assertEqual(res["issues"], [])
        self.assertTrue(any("3 or fewer" in n for n in res["notes"]))

    def test_thumbnail_repeating_long_title_is_issue(self):
        title = ("शहद कभी खराब नहीं होता — 3000 साल पुराना रहस्य और "
                 "विज्ञान")
        self.assertGreater(len(title), 40)
        res = package_lint.lint_package(title, title)
        self.assertTrue(any("repeats the long title" in i
                            for i in res["issues"]))

    def test_thumbnail_repeating_short_title_is_note_only(self):
        title = "शहद कभी खराब नहीं होता"
        res = package_lint.lint_package(title, title)
        self.assertEqual(res["issues"], [])
        self.assertTrue(any("repeats the title" in n for n in res["notes"]))

    def test_three_all_caps_words_is_issue(self):
        res = package_lint.lint_package("AI NEWS TODAY — शहद का सच")
        self.assertTrue(any("all-caps" in i for i in res["issues"]))

    def test_number_present_no_number_note(self):
        res = package_lint.lint_package(SHORT_TITLE)
        self.assertFalse(any("no number" in n for n in res["notes"]))

    def test_no_number_is_note(self):
        res = package_lint.lint_package("शहद का रहस्य जानिए")
        self.assertTrue(any("no number" in n for n in res["notes"]))

    def test_empty_title_is_issue(self):
        res = package_lint.lint_package("")
        self.assertIn("no title", res["issues"])
        self.assertEqual(res["score"], 0)

    def test_never_raises_on_weird_input(self):
        for title, thumb in ((None, None), (123, 456), ("x", None),
                             ("शहद", "")):
            res = package_lint.lint_package(title, thumb)
            self.assertIn("issues", res)
            self.assertIn("notes", res)
            self.assertIn("score", res)


if __name__ == "__main__":
    unittest.main()
