#!/usr/bin/env python3
"""Offline tests for hook_score — the Hindi hook scorer. No network,
no keys: pure functions on Devanagari strings."""
import os
import sys
import unittest

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import hook_score  # noqa: E402

TITLE = "शहद कभी खराब नहीं होता"


class TestScoreHook(unittest.TestCase):
    def test_strong_question_hook_scores_high(self):
        hook = ("क्या आप जानते हैं — 97% लोग शहद को गलत तरीके से "
                "खाते हैं, और आज बताऊँगा सही तरीका?")
        res = hook_score.score_hook(hook, title=TITLE)
        self.assertGreaterEqual(res["score"], 8)
        self.assertEqual(res["formula"], "question")
        self.assertEqual(res["checks"]["opens_question"], 2)
        self.assertEqual(res["checks"]["specific"], 2)

    def test_weak_hook_scores_low(self):
        res = hook_score.score_hook("आज हम एक कहानी सुनेंगे।",
                                    title=TITLE)
        self.assertLess(res["score"], 6)
        self.assertEqual(res["formula"], "none")

    def test_statistic_hook_classified(self):
        hook = ("3000 साल पुराना शहद — 97% लोग नहीं जानते ये कभी "
                "खराब नहीं होता।")
        res = hook_score.score_hook(hook, title=TITLE)
        self.assertEqual(res["formula"], "statistic")
        self.assertEqual(res["checks"]["specific"], 2)

    def test_warning_hook_classified(self):
        res = hook_score.score_hook(
            "मत खाइए शहद गलत तरीके से — रुकिए, पहले ये जानिए।",
            title=TITLE)
        self.assertEqual(res["formula"], "warning")

    def test_list_hook_classified(self):
        res = hook_score.score_hook(
            "5 तरीके — शहद को सही तरीके से खाने के।", title=TITLE)
        self.assertEqual(res["formula"], "list")
        self.assertEqual(res["checks"]["specific"], 2)

    def test_direct_address_classified(self):
        res = hook_score.score_hook(
            "अगर आप शहद खाते हैं, तो ये जानिए।", title=TITLE)
        self.assertEqual(res["formula"], "direct-address")

    def test_long_hook_loses_one_idea_point(self):
        hook = (" ".join(["बहुत लंबी बात"] * 12) + "। "
                "और फिर एक और लंबी बात जो कभी खत्म नहीं होती।")
        res = hook_score.score_hook(hook, title=TITLE)
        self.assertEqual(res["checks"]["one_idea"], 0)

    def test_title_confirmation_counts(self):
        # Hook shares the title's words -> confirm 2.
        res = hook_score.score_hook(
            "शहद कभी खराब नहीं होता — सच जानिए।", title=TITLE)
        self.assertEqual(res["checks"]["confirms_title"], 2)
        # Unrelated hook -> confirm 0.
        res = hook_score.score_hook(
            "आज मौसम बहुत अच्छा है, चलिए घूमने चलते हैं।",
            title=TITLE)
        self.assertEqual(res["checks"]["confirms_title"], 0)

    def test_devanagari_digits_count_as_specific(self):
        res = hook_score.score_hook(
            "३००० साल पुराना शहद — जानिए इसका राज़।", title=TITLE)
        self.assertEqual(res["checks"]["specific"], 2)

    def test_empty_hook_scores_zero(self):
        res = hook_score.score_hook("", script="", title=TITLE)
        self.assertEqual(res["score"], 0)
        self.assertEqual(res["formula"], "none")

    def test_script_opening_used_when_hook_missing(self):
        script = ("क्या आप जानते हैं शहद कभी खराब नहीं होता? "
                  "आज इसका विज्ञान समझेंगे। बाकी कहानी लंबी है।")
        res = hook_score.score_hook("", script=script, title=TITLE)
        self.assertIn("क्या आप जानते हैं", res["opening"])
        self.assertGreaterEqual(res["score"], 6)

    def test_score_always_in_range(self):
        for hook in ("", "शहद।", "क्या? " * 20,
                     "97% लोग 3000 साल पुराना शहद खाते हैं।"):
            res = hook_score.score_hook(hook, title=TITLE)
            self.assertGreaterEqual(res["score"], 0)
            self.assertLessEqual(res["score"], 10)

    def test_threshold_constant(self):
        self.assertEqual(hook_score.HOOK_REGEN_THRESHOLD, 6)


if __name__ == "__main__":
    unittest.main()
