#!/usr/bin/env python3
"""Offline tests for verify — no network, no secrets."""
import json
import os
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

from topic_db import default_topic  # noqa: E402
import verify  # noqa: E402


def mk_topic(category="facts", **over):
    topic = default_topic()
    topic.update({"id": "t1", "topic": "Test topic", "title": "Test topic",
                  "category": category, "accuracy_confidence": 0.85})
    topic.update(over)
    return topic


class TestVerify(unittest.TestCase):
    def test_health_without_source_deferred_to_script_time(self):
        # No source attached yet: NOT rejected at research/select time —
        # the script factory is the last gate (see module docstring).
        topic = mk_topic("health", title="Vitamin D ki kami",
                         verified_sources=[])
        result = verify.verify_topic(topic)
        self.assertTrue(result["ok"], result["reasons"])
        self.assertIn("to be confirmed at script time",
                      result["verification_notes"])

    def test_health_script_time_without_disclaimer_rejected(self):
        # Script stage: the disclaimer is a hard requirement.
        topic = mk_topic("health", title="Vitamin D ki kami",
                         script="Vitamin D ki kami se haddiyan kamzor "
                                "hoti hain.",
                         verified_sources=[])
        result = verify.verify_topic(topic, script_time=True)
        self.assertFalse(result["ok"])
        self.assertTrue(any("disclaimer" in r
                            for r in result["reasons"]))

    def test_health_script_time_with_disclaimer_passes(self):
        # Script stage, disclaimer present, no source URL: passes under
        # the trusted-sources-only prompt (recorded honestly).
        topic = mk_topic(
            "health", title="Vitamin D ki kami",
            script="Vitamin D ki kami se haddiyan kamzor hoti hain. "
                   + verify.MEDICAL_DISCLAIMER,
            verified_sources=[])
        result = verify.verify_topic(topic, script_time=True)
        self.assertTrue(result["ok"], result["reasons"])
        self.assertIn("trusted-sources-only prompt",
                      result["verification_notes"])

    def test_emergency_without_script_deferred_to_script_time(self):
        # No script yet: 108/112 is a note, not a rejection.
        topic = mk_topic("health", title="Heart attack warning signs",
                         script="",
                         verified_sources=["https://www.who.int/x"])
        result = verify.verify_topic(topic)
        self.assertTrue(result["ok"], result["reasons"])
        self.assertIn("required at script time",
                      result["verification_notes"])

    def test_health_with_who_source_passes(self):
        topic = mk_topic(
            "health", title="Vitamin D ki kami",
            verified_sources=["https://www.who.int/news-room/fact-sheets/"
                              "detail/vitamin-d"])
        result = verify.verify_topic(topic)
        self.assertTrue(result["ok"], result["reasons"])
        self.assertIn("https://www.who.int/news-room/fact-sheets/detail/"
                      "vitamin-d", result["verified_sources"])

    def test_health_with_gov_in_source_passes(self):
        topic = mk_topic(
            "health", title="Dengue se bachav",
            verified_sources=["https://mohfw.gov.in/dengue-guidelines"])
        self.assertTrue(verify.verify_topic(topic)["ok"])

    def test_healthline_not_trusted(self):
        self.assertFalse(verify.is_trusted_domain("healthline.com"))
        self.assertFalse(verify.is_trusted_domain("www.healthline.com"))
        topic = mk_topic(
            "health", title="Vitamin D ki kami",
            verified_sources=["https://www.healthline.com/nutrition/"
                              "vitamin-d-deficiency-symptoms"])
        result = verify.verify_topic(topic)
        self.assertFalse(result["ok"])

    def test_trusted_domain_suffix_rules(self):
        self.assertTrue(verify.is_trusted_domain("www.who.int"))
        self.assertTrue(verify.is_trusted_domain("aiims.edu"))
        self.assertTrue(verify.is_trusted_domain("example.gov.in"))
        self.assertTrue(verify.is_trusted_domain("example.gov"))
        self.assertTrue(verify.is_trusted_domain("university.edu"))
        self.assertFalse(verify.is_trusted_domain("example.com"))
        self.assertFalse(verify.is_trusted_domain(""))

    def test_blocklist_dose_amount(self):
        topic = mk_topic("health", title="Vitamin D ki kami",
                         script="Roz 500 mg vitamin D lena chahiye.",
                         verified_sources=["https://www.who.int/x"])
        result = verify.verify_topic(topic)
        self.assertFalse(result["ok"])
        self.assertTrue(any("dose" in r for r in result["reasons"]))

    def test_blocklist_khud_se_dawai(self):
        topic = mk_topic("health", title="Dengue se bachav",
                         hook="Khud se dawai lena shuru kar do",
                         verified_sources=["https://www.who.int/x"])
        self.assertFalse(verify.verify_topic(topic)["ok"])

    def test_blocklist_100_percent_ilaaj(self):
        topic = mk_topic("health", title="Diabetes ka ilaaj",
                         script="Ye nuskha 100% ilaaj karta hai.",
                         verified_sources=["https://www.who.int/x"])
        self.assertFalse(verify.verify_topic(topic)["ok"])

    def test_blocklist_cancer_ka_ilaaj(self):
        topic = mk_topic("health", title="Cancer ka ilaaj",
                         verified_sources=["https://www.who.int/x"])
        self.assertFalse(verify.verify_topic(topic)["ok"])

    def test_blocklist_diagnosis_phrasing(self):
        topic = mk_topic("health", title="Diabetes ke signs",
                         script="Agar ye signs hain to aapko diabetes hai.",
                         verified_sources=["https://www.who.int/x"])
        self.assertFalse(verify.verify_topic(topic)["ok"])

    def test_disclaimer_constant_exact(self):
        self.assertEqual(
            verify.MEDICAL_DISCLAIMER,
            "Ye jankari sirf awareness ke liye hai, ilaaj ke liye "
            "doctor se salah lein.")

    def test_health_empty_script_notes_disclaimer_not_fail(self):
        topic = mk_topic("health", title="Vitamin D ki kami", script="",
                         verified_sources=["https://www.who.int/x"])
        result = verify.verify_topic(topic)
        self.assertTrue(result["ok"], result["reasons"])
        self.assertIn("disclaimer required at script time",
                      result["verification_notes"])

    def test_emergency_without_number_rejected(self):
        topic = mk_topic("health", title="Heart attack warning signs",
                         script="Seene me dard ho to turant hospital jao.",
                         verified_sources=["https://www.who.int/x"])
        result = verify.verify_topic(topic)
        self.assertFalse(result["ok"])
        self.assertTrue(any("emergency" in r for r in result["reasons"]))

    def test_emergency_with_108_passes(self):
        topic = mk_topic(
            "health", title="Heart attack warning signs",
            script="Seene me dard ho to turant 108 par call karo.",
            verified_sources=["https://www.who.int/x"])
        result = verify.verify_topic(topic)
        self.assertTrue(result["ok"], result["reasons"])

    def test_accuracy_below_floor_rejected(self):
        topic = mk_topic("facts", accuracy_confidence=0.65)
        result = verify.verify_topic(topic)
        self.assertFalse(result["ok"])
        self.assertTrue(any("0.65" in r for r in result["reasons"]))

    def test_non_health_blocklist_only(self):
        topic = mk_topic("facts", title="Shahad kabhi kharab nahi")
        self.assertTrue(verify.verify_topic(topic)["ok"])

    def test_facts_exaggerated_marker_without_source(self):
        topic = mk_topic("facts", title="100% sach — scientists shocked",
                         hook="NASA confirmed ye baat")
        result = verify.verify_topic(topic)
        self.assertFalse(result["ok"])

    def test_verify_never_raises(self):
        result = verify.verify_topic(None)
        self.assertFalse(result["ok"])
        self.assertTrue(result["reasons"])
        self.assertIn("verification_date", result)


class TestFactcheckSearch(unittest.TestCase):
    def _resp(self, payload):
        class R:
            status_code = 200
            text = json.dumps(payload)

            def raise_for_status(self):
                pass

            def json(self):
                return payload
        return R()

    def test_no_key_returns_empty_without_network(self):
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch("requests.get") as get:
                self.assertEqual(verify.factcheck_search("shahad"), [])
                get.assert_not_called()

    def test_parses_claim_reviews(self):
        payload = {"claims": [
            {"text": "Honey never spoils",
             "claimReview": [
                 {"textualRating": "False",
                  "publisher": {"name": "Snopes"},
                  "url": "https://snopes.com/x"}]},
            {"text": "Honey is sweet",
             "claimReview": [
                 {"textualRating": "True",
                  "publisher": {"name": "AFP"},
                  "url": "https://afp.com/y"}]}]}
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch("requests.get",
                            return_value=self._resp(payload)):
                hits = verify.factcheck_search("honey never spoils")
        self.assertEqual(len(hits), 2)
        self.assertEqual(hits[0]["rating"], "False")
        self.assertEqual(hits[0]["publisher"], "Snopes")
        self.assertEqual(hits[1]["rating"], "True")

    def test_api_error_returns_empty(self):
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch("requests.get",
                            side_effect=RuntimeError("down")):
                self.assertEqual(verify.factcheck_search("x"), [])

    def test_empty_query_returns_empty(self):
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch("requests.get") as get:
                self.assertEqual(verify.factcheck_search("  "), [])
                get.assert_not_called()


class TestVerifyFactcheck(unittest.TestCase):
    def _false_hits(self, query, api_key=None):
        return [{"claim": query, "rating": "False",
                 "publisher": "Snopes", "url": "https://snopes.com/x"}]

    def _true_hits(self, query, api_key=None):
        return [{"claim": query, "rating": "True",
                 "publisher": "AFP", "url": "https://afp.com/y"}]

    def test_false_rating_records_penalty_accuracy_unchanged(self):
        # A topic at 0.75 stays OK and its accuracy_confidence stays
        # 0.75 — the signal lives in factcheck_penalty (0.15) and in
        # verification_notes, never in the gated field. This is the
        # value gen_scripts persists to the DB, so the 0.7 hard gate
        # in select_topics can never fire because of Fact Check.
        topic = mk_topic("facts", title="Shahad kabhi kharab nahi",
                         accuracy_confidence=0.75)
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch.object(verify, "factcheck_search",
                                  self._false_hits):
                result = verify.verify_topic(topic, factcheck=True)
        self.assertTrue(result["ok"], result["reasons"])
        self.assertAlmostEqual(result["accuracy_confidence"], 0.75)
        self.assertAlmostEqual(result["factcheck_penalty"], 0.15)
        self.assertAlmostEqual(
            result["factcheck_adjusted_accuracy"], 0.60)
        self.assertGreaterEqual(result["accuracy_confidence"], 0.7)
        self.assertIn("fact-check", result["verification_notes"])
        self.assertIn("False", result["verification_notes"])

    def test_false_rating_below_floor_still_not_hard_rejected(self):
        # Even a topic the signal pushes under 0.7 (adjusted 0.60)
        # is NOT rejected by the signal alone — the floor ran on the
        # original 0.75, and the stored accuracy stays 0.75.
        topic = mk_topic("facts", title="Shahad kabhi kharab nahi",
                         accuracy_confidence=0.75)
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch.object(verify, "factcheck_search",
                                  self._false_hits):
                result = verify.verify_topic(topic, factcheck=True)
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["accuracy_confidence"], 0.75)
        self.assertLess(result["factcheck_adjusted_accuracy"], 0.7)

    def test_true_rating_changes_nothing(self):
        topic = mk_topic("facts", title="Shahad kabhi kharab nahi",
                         accuracy_confidence=0.85)
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch.object(verify, "factcheck_search",
                                  self._true_hits):
                result = verify.verify_topic(topic, factcheck=True)
        self.assertTrue(result["ok"])
        self.assertAlmostEqual(result["accuracy_confidence"], 0.85)
        self.assertAlmostEqual(result["factcheck_penalty"], 0.0)
        self.assertAlmostEqual(
            result["factcheck_adjusted_accuracy"], 0.85)
        self.assertNotIn("fact-check", result["verification_notes"])

    def test_misleading_rating_counts_as_negative(self):
        topic = mk_topic("facts", title="Shahad kabhi kharab nahi",
                         accuracy_confidence=0.85)
        hits = [{"claim": "x", "rating": "Misleading",
                 "publisher": "AFP", "url": ""}]
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch.object(verify, "factcheck_search",
                                  lambda q, api_key=None: hits):
                result = verify.verify_topic(topic, factcheck=True)
        self.assertAlmostEqual(result["accuracy_confidence"], 0.85)
        self.assertAlmostEqual(result["factcheck_penalty"], 0.15)
        self.assertAlmostEqual(
            result["factcheck_adjusted_accuracy"], 0.70)

    def test_factcheck_off_by_default_no_network(self):
        topic = mk_topic("facts", title="Shahad kabhi kharab nahi")
        with mock.patch.dict(os.environ,
                             {"FACTCHECK_API_KEY": "k"}):
            with mock.patch.object(verify, "factcheck_search") as search:
                result = verify.verify_topic(topic)
                search.assert_not_called()
        self.assertAlmostEqual(result["accuracy_confidence"], 0.85)
        self.assertAlmostEqual(result["factcheck_penalty"], 0.0)

    def test_no_key_skips_silently(self):
        topic = mk_topic("facts", title="Shahad kabhi kharab nahi")
        with mock.patch.dict(os.environ, {}, clear=True):
            with mock.patch.object(verify, "factcheck_search") as search:
                result = verify.verify_topic(topic, factcheck=True)
                search.assert_not_called()
        self.assertAlmostEqual(result["accuracy_confidence"], 0.85)
        self.assertAlmostEqual(result["factcheck_penalty"], 0.0)


if __name__ == "__main__":
    unittest.main()
