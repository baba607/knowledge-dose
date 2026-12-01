#!/usr/bin/env python3
"""Offline tests for verify — no network, no secrets."""
import os
import sys
import unittest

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


if __name__ == "__main__":
    unittest.main()
