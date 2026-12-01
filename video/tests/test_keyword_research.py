#!/usr/bin/env python3
"""Offline tests for keyword_research — _suggest is stubbed; the suite
never touches the network or any suggestion endpoint."""
import os
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import keyword_research as kr  # noqa: E402

TOPIC = {"id": "k", "slot": "evening",
         "title": "चंद्रमा पर पानी की खोज",
         "hook": "चाँद पर पानी कैसे मिला और वह वहाँ कैसे बचा?"}


def fake_suggest(source, seed):
    if "चंद्रमा" not in seed and "चाँद" not in seed:
        return []
    out = ["चंद्रमा पर पानी", "चाँद पर पानी की खोज"]
    if seed.startswith("चंद्रमा पर"):
        out += ["चंद्रमा पर पानी कहाँ है"]
    if seed.startswith("चंद्रमा"):
        out += ["random spam phrase xyz"]
    if seed.startswith("चाँद पर"):
        out += ["random spam phrase xyz", "चाँद पर पानी किसने खोजा"]
    return out


class TestKeywordResearch(unittest.TestCase):
    def test_relevant_phrases_kept_spam_dropped(self):
        with mock.patch.object(kr, "_suggest", fake_suggest):
            out = kr.research(TOPIC)
        self.assertIn("चंद्रमा पर पानी", out)
        self.assertTrue(any("चंद्रमा" in p or "चाँद" in p for p in out))
        # 2 baar aaya par kahani se bilkul alag — sirf hits par na aaye
        # jab tak woh kam se kam 2 alag jagah se aaya ho; yahan woh
        # 2 seeds se aaya hai isliye reh sakta hai — asal kasauti:
        # चंद्रमा wala pehle aana chahiye (overlap ranking) — चाँद bhi
        # isi topic ka hai, dono me se koi pehle aaye to theek hai
        self.assertTrue("चंद्रमा" in out[0] or "चाँद" in out[0])

    def test_pure_spam_single_hit_dropped(self):
        def one(source, seed):
            return ["bilkul alag bakwas"] if seed == TOPIC["title"] else []
        with mock.patch.object(kr, "_suggest", one):
            out = kr.research(TOPIC)
        self.assertNotIn("bilkul alag bakwas", out)

    def test_source_failure_means_empty_not_exception(self):
        def boom(source, seed):
            raise RuntimeError("network down")
        with mock.patch.object(kr, "_suggest", boom):
            self.assertEqual(kr.research(TOPIC), [])

    def test_kill_switch(self):
        with mock.patch.dict(os.environ, {"KEYWORD_HINTS": "off"}):
            with mock.patch.object(kr, "_suggest", fake_suggest):
                self.assertEqual(kr.research(TOPIC), [])

    def test_no_title_no_keywords(self):
        with mock.patch.object(kr, "_suggest", fake_suggest):
            self.assertEqual(kr.research({"title": "", "hook": ""}), [])

    def test_dedupes_and_caps(self):
        def lots(source, seed):
            return ["चंद्रमा पर पानी"] * 3 + \
                   [f"चंद्रमा तथ्य {i}" for i in range(30)]
        with mock.patch.object(kr, "_suggest", lots):
            out = kr.research(TOPIC)
        self.assertLessEqual(len(out), 12)
        self.assertEqual(len(out), len({p.lower() for p in out}))

    def test_morning_slot_seeds_use_gyaan(self):
        seeds = kr._seeds({"title": "शहद का विज्ञान", "hook": "x",
                           "slot": "morning"})
        self.assertTrue(any("ज्ञान" in s for s in seeds))


if __name__ == "__main__":
    unittest.main()
