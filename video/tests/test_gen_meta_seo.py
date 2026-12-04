#!/usr/bin/env python3
"""SEO tests for gen_meta — the title leads with the main searched
phrase, the description's first line carries it, hashtags are tiered
per video (brand + topic-specific + search-phrase + slot). Gemini is
stubbed; no network, no key."""
import os
import sys
import unittest
from unittest import mock

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "scripts")
sys.path.insert(0, SCRIPTS)

import gen_meta  # noqa: E402

TOPICS = {"outro_line": "OUTRO LINE", "common_hashtags": ["#C"]}
# Production-shaped topics: brand + pool tags are all "generic" — a
# hashtags list made only of these must FAIL the topic-specific rule.
TOPICS_FULL = {"outro_line": "OUTRO LINE",
               "common_hashtags": ["#KnowledgeDose", "#HindiFacts", "#Shorts"],
               "hashtag_pools": {"gyaan": ["#Gyaan", "#ScienceFacts"],
                                 "rahasya": ["#Rahasya", "#Mystery"]}}
TOPIC = {"id": "x", "slot": "morning", "hook": "शहद कभी खराब नहीं होता!",
         "title": "शहद कभी खराब नहीं होता", "desc_extra": "extra",
         "script": "शहद की कहानी और उसका विज्ञान।"}
KW = ["शहद कभी खराब नहीं", "शहद के फायदे"]

GOOD = {
    "yt_title": "शहद कभी खराब नहीं होता — 3000 साल पुराना रहस्य",
    "caption": "शहद कभी खराब नहीं होता! पहली line hook wali hai aur ye caption kaafi lamba hai.\nOUTRO LINE\n#KnowledgeDose #Shahad",
    "description": "शहद कभी खराब नहीं होता — यही इस वीडियो की कहानी है, शहद के विज्ञान के साथ।\n#KnowledgeDose #Shahad",
    "tags": ["शहद कभी खराब नहीं", "शहद", "honey never spoils",
             "शहद के फायदे", "honey facts hindi", "hindi facts"],
    "hashtags": ["#KnowledgeDose", "#Shahad", "#HindiFacts", "#Shorts"],
    "question": "क्या आप जानते थे शहद कभी खराब नहीं होता?",
}


class TestSeoPrompt(unittest.TestCase):
    def setUp(self):
        gen_meta._trending_hint = lambda: ""
        gen_meta._keyword_hint = lambda topic: []

    def test_prompt_names_main_keyword_and_60_char_target(self):
        p = gen_meta._prompt(TOPICS, TOPIC, "", KW)
        self.assertIn("MAIN KEYWORD", p)
        self.assertIn(KW[0], p)
        self.assertIn("60", p)  # target: 60 characters or less
        self.assertIn("se shuru ho", p)  # title starts with the keyword

    def test_prompt_description_first_line_rule(self):
        p = gen_meta._prompt(TOPICS, TOPIC, "", KW)
        self.assertIn("PEHLI LINE", p)
        self.assertIn("pehli 2 lines", p)

    def test_prompt_hashtag_tiers(self):
        p = gen_meta._prompt(TOPICS, TOPIC, "", KW)
        self.assertIn("topic-specific", p)
        self.assertIn("#SubahKaGyaan", p)  # morning slot tag, literal
        self.assertIn("Ek hi hashtag set har video par chipkana MANA", p)

    def test_prompt_evening_slot_tag(self):
        evening = dict(TOPIC, slot="evening")
        p = gen_meta._prompt(TOPICS, evening, "", KW)
        self.assertIn("#RahasyaGyaan", p)
        self.assertNotIn("#SubahKaGyaan", p)

    def test_prompt_without_keywords_has_no_main_keyword_line(self):
        p = gen_meta._prompt(TOPICS, TOPIC, "", [])
        self.assertNotIn("MAIN KEYWORD (is video ka sabse important", p)


class TestSeoGenerate(unittest.TestCase):
    def setUp(self):
        gen_meta._trending_hint = lambda: ""
        gen_meta._keyword_hint = lambda topic: []

    def test_main_keyword_returned(self):
        gen_meta._keyword_hint = lambda topic: KW
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            gen_meta._gemini_json = lambda prompt: dict(GOOD)
            meta = gen_meta.generate(TOPICS_FULL, TOPIC)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["main_keyword"], KW[0])
        self.assertTrue(meta["yt_title"].startswith(KW[0]))

    def test_main_keyword_empty_without_hints(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            gen_meta._gemini_json = lambda prompt: dict(GOOD)
            meta = gen_meta.generate(TOPICS_FULL, TOPIC)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["main_keyword"], "")

    def test_generic_only_hashtags_rejected(self):
        generic_only = dict(GOOD)
        generic_only["hashtags"] = ["#KnowledgeDose", "#HindiFacts",
                                    "#Shorts", "#Gyaan"]
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            gen_meta._gemini_json = lambda prompt: generic_only
            self.assertIsNone(gen_meta.generate(TOPICS_FULL, TOPIC))

    def test_topic_specific_hashtag_accepted(self):
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            gen_meta._gemini_json = lambda prompt: dict(GOOD)
            meta = gen_meta.generate(TOPICS_FULL, TOPIC)
        self.assertIsNotNone(meta)
        self.assertIn("#Shahad", meta["caption"])


GOOD2 = {
    "yt_title": "शहद कभी खराब नहीं होता — 3000 साल पुराना रहस्य",
    "yt_description": "शहद कभी खराब नहीं होता — यही इस वीडियो की कहानी है।\nशहद के विज्ञान के साथ।\n#KnowledgeDose #Shahad",
    "caption": "शहद कभी खराब नहीं होता! पहली line hook wali hai और ye caption kaafi lamba hai.\nOUTRO LINE\n#KnowledgeDose #Shahad",
    "description": "शहद कभी खराब नहीं होता — यही इस वीडियो की कहानी है, शहद के विज्ञान के साथ।\n#KnowledgeDose #Shahad",
    "tags": ["शहद कभी खराब नहीं", "शहद", "honey never spoils",
             "शहद के फायदे", "honey facts hindi", "hindi facts"],
    "hashtags": ["#KnowledgeDose", "#Shahad", "#HindiFacts", "#Shorts"],
    "ig_hashtags": ["#KnowledgeDose", "#Shahad", "#Honey", "#Sweet",
                    "#Ancient", "#Egypt", "#SubahKaGyaan"],
    "fb_hashtags": ["#KnowledgeDose", "#Shahad", "#SubahKaGyaan"],
    "ig_caption": "शहद कभी खराब नहीं होता — यही इस वीडियो की कहानी है, पहली line keyword + hook wali।\nOUTRO LINE\n#KnowledgeDose #Shahad #Honey #Sweet #Ancient #Egypt #SubahKaGyaan",
    "fb_caption": "शहद कभी खराब नहीं होता — दोस्तों, यही इस वीडियो की कहानी है, पहली line keyword + hook wali।\nOUTRO LINE\n#KnowledgeDose #Shahad #SubahKaGyaan",
    "keywords": ["शहद कभी खराब नहीं", "शहद के फायदे", "honey facts hindi"],
    "question": "क्या आप जानते थे शहद कभी खराब नहीं होता?",
}


class TestPlatformMeta(unittest.TestCase):
    def setUp(self):
        gen_meta._trending_hint = lambda: ""
        gen_meta._keyword_hint = lambda topic: []

    def test_ai_meta_has_distinct_platform_captions(self):
        gen_meta._keyword_hint = lambda topic: KW
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            gen_meta._gemini_json = lambda prompt: dict(GOOD2)
            meta = gen_meta.generate(TOPICS_FULL, TOPIC)
        self.assertIsNotNone(meta)
        self.assertNotEqual(meta["ig_caption"], meta["fb_caption"])
        self.assertLessEqual(len(meta["fb_hashtags"]), 5)
        self.assertGreaterEqual(len(meta["ig_hashtags"]), 5)
        self.assertLessEqual(len(meta["ig_hashtags"]), 12)
        self.assertNotEqual(set(meta["ig_hashtags"]),
                            set(meta["fb_hashtags"]))
        self.assertEqual(meta["keywords"][0], meta["main_keyword"])
        self.assertTrue(meta["yt_description"].split("\n")[0]
                        .startswith(meta["main_keyword"]))
        self.assertTrue(meta["ig_caption"].split("\n")[0]
                        .startswith(meta["main_keyword"]))
        self.assertTrue(meta["fb_caption"].split("\n")[0]
                        .startswith(meta["main_keyword"]))

    def test_missing_platform_fields_degrade_to_generic(self):
        # Purana/aadha AI output: platform fields na hon to generic
        # caption/description ki body hi platform fields banti hai
        # (hashtag line platform ki apni list se — isliye caption se
        # poori tarah barabar nahi, sirf body barabar).
        with mock.patch.dict(os.environ, {"GEMINI_API_KEY": "k"}):
            gen_meta._gemini_json = lambda prompt: dict(GOOD)
            meta = gen_meta.generate(TOPICS_FULL, TOPIC)
        self.assertIsNotNone(meta)
        self.assertEqual(meta["ig_caption"].split("\n")[0],
                         meta["caption"].split("\n")[0])
        self.assertEqual(meta["fb_caption"].split("\n")[0],
                         meta["caption"].split("\n")[0])
        self.assertEqual(meta["yt_description"], meta["description"])
        self.assertIn("#KnowledgeDose", meta["ig_hashtags"])
        self.assertLessEqual(len(meta["fb_hashtags"]), 5)

    def test_prompt_asks_for_per_platform_fields(self):
        p = gen_meta._prompt(TOPICS, TOPIC, "", KW)
        self.assertIn("ig_caption", p)
        self.assertIn("fb_caption", p)
        self.assertIn("yt_description", p)
        self.assertIn("Instagram", p)
        self.assertIn("Facebook", p)
        self.assertIn("keywords", p)


class TestVerifySeo(unittest.TestCase):
    def setUp(self):
        self.topic = dict(TOPIC)
        self.meta = dict(GOOD2)

    def test_title_repaired_when_keyword_missing(self):
        m = dict(self.meta)
        m["yt_title"] = "रहस्य भरी कहानी | Knowledge Dose"
        out = gen_meta.verify_seo(m, self.topic)
        self.assertTrue(out["yt_title"].startswith("शहद कभी खराब नहीं"))

    def test_title_left_when_too_long_to_prepend(self):
        m = dict(self.meta)
        m["yt_title"] = "x" * 85 + " | Knowledge Dose"
        out = gen_meta.verify_seo(m, self.topic)
        self.assertEqual(out["yt_title"], m["yt_title"])  # no mangling

    def test_unrelated_hashtag_dropped(self):
        m = dict(self.meta)
        m["ig_hashtags"] = ["#KnowledgeDose", "#Shahad", "#Cricket"]
        m["fb_hashtags"] = ["#KnowledgeDose", "#Cricket"]
        out = gen_meta.verify_seo(m, self.topic)
        self.assertNotIn("#Cricket", out["ig_hashtags"])
        self.assertNotIn("#Cricket", out["fb_hashtags"])
        self.assertNotIn("#Cricket", out["ig_caption"])
        self.assertIn("#Shahad", out["ig_hashtags"])  # transliteration survives

    def test_unrelated_tag_dropped_and_keyword_kept_first(self):
        m = dict(self.meta)
        m["yt_tags"] = ["cricket match", "शहद", "movie download"]
        out = gen_meta.verify_seo(m, self.topic)
        self.assertNotIn("cricket match", out["yt_tags"])
        self.assertNotIn("movie download", out["yt_tags"])
        self.assertEqual(out["yt_tags"][0], "शहद कभी खराब नहीं")

    def test_duplicates_removed(self):
        m = dict(self.meta)
        m["ig_hashtags"] = ["#KnowledgeDose", "#Shahad", "#shahad",
                            "#KnowledgeDose"]
        out = gen_meta.verify_seo(m, self.topic)
        self.assertEqual(len(out["ig_hashtags"]),
                         len({t.lower() for t in out["ig_hashtags"]}))

    def test_identical_ig_fb_sets_trim_fb(self):
        m = dict(self.meta)
        m["ig_hashtags"] = ["#KnowledgeDose", "#Shahad", "#Honey",
                            "#SubahKaGyaan"]
        m["fb_hashtags"] = ["#KnowledgeDose", "#Shahad", "#Honey",
                            "#SubahKaGyaan"]
        out = gen_meta.verify_seo(m, self.topic)
        self.assertNotEqual(set(out["ig_hashtags"]),
                            set(out["fb_hashtags"]))
        self.assertLessEqual(len(out["fb_hashtags"]), 3)
        self.assertIn("#KnowledgeDose", out["fb_hashtags"])

    def test_squashed_camelcase_hashtag_survives(self):
        # #HighBP / #SilentKiller / #BPSymptoms — camelCase ke hisse
        # topic ke shabdon se traceable hain, verify_seo inhe na kaate.
        # (Regression: pehle lowercase karne se camel boundary khatm ho
        # jaati thi aur ye saare hashtags kat jaate the.)
        topic = {"title": "High BP — silent killer ke signs",
                 "hook": "High BP ka koi symptom nahi hota",
                 "desc_extra": "",
                 "script": "High BP ka koi symptom nahi hota. Silent "
                           "killer ke signs: sir dard. BP control karna "
                           "zaroori hai."}
        meta = {"yt_title": "High BP — silent killer ke signs",
                "main_keyword": "High BP ke lakshan",
                "keywords": ["High BP ke lakshan"],
                "ig_hashtags": ["#KnowledgeDose", "#HighBP",
                                "#SilentKiller", "#BPSymptoms"],
                "fb_hashtags": ["#KnowledgeDose", "#HighBP"],
                "ig_caption": "High BP ke lakshan — silent killer ke signs!",
                "fb_caption": "High BP ke lakshan — silent killer ke signs!",
                "yt_tags": ["high bp ke lakshan"]}
        out = gen_meta.verify_seo(meta, topic, category="health")
        self.assertIn("#HighBP", out["ig_hashtags"])
        self.assertIn("#SilentKiller", out["ig_hashtags"])
        self.assertIn("#BPSymptoms", out["ig_hashtags"])
        self.assertIn("#HighBP", out["fb_hashtags"])

    def test_garbage_input_never_raises(self):
        self.assertEqual(gen_meta.verify_seo({}, self.topic), {})
        self.assertIsNone(gen_meta.verify_seo(None, self.topic))
        self.assertEqual(gen_meta.verify_seo({"yt_title": 123}, self.topic),
                         {"yt_title": 123})
    def test_top_hint_inserted_first(self):
        meta = {"yt_title": "शहद का रहस्य | Knowledge Dose",
                "description": "शहद की कहानी और उसका विज्ञान।",
                "yt_tags": ["shahad", "honey facts"]}
        meta = gen_meta._ensure_keywords(meta, KW, TOPIC)
        self.assertEqual(meta["yt_tags"][0], KW[0])

    def test_top_hint_uses_topic_words_when_meta_lacks_them(self):
        # Title/description me hint ke shabd nahi — topic ke title/hook
        # me hain, to bhi #1 hint tags me aana chahiye (topic-aware fit).
        meta = {"yt_title": "रहस्य | Knowledge Dose",
                "description": "एक कहानी।",
                "yt_tags": ["rahasya"]}
        meta = gen_meta._ensure_keywords(meta, KW, TOPIC)
        self.assertIn(KW[0], meta["yt_tags"])

    def test_top_hint_survives_480_char_trim(self):
        meta = {"yt_title": "शहद का रहस्य | Knowledge Dose",
                "description": "शहद की कहानी और उसका विज्ञान।",
                "yt_tags": [f"tag number {i} lamba wala phrase" for i in range(16)]}
        meta = gen_meta._ensure_keywords(meta, KW, TOPIC)
        self.assertIn(KW[0], meta["yt_tags"])
        self.assertLessEqual(len(", ".join(meta["yt_tags"])), 480)


class TestVerifySeoPackage(unittest.TestCase):
    """Package lint inside verify_seo: warning-only, stored on the
    meta dict as package_lint, never blocks or rewrites a title."""

    def test_clean_pairing_has_no_package_issues(self):
        meta = gen_meta.verify_seo(dict(GOOD), TOPIC, keywords=KW,
                                   category="facts",
                                   thumbnail_text="शहद कभी खराब नहीं होता")
        lint = meta["package_lint"]
        self.assertEqual(lint["issues"], [])

    def test_long_title_and_repeating_thumb_flagged(self):
        meta = dict(GOOD)
        meta["yt_title"] = ("शहद कभी खराब नहीं होता — 3000 साल पुराना "
                            "रहस्य और विज्ञान की कहानी")
        meta = gen_meta.verify_seo(meta, TOPIC, keywords=KW,
                                   category="facts",
                                   thumbnail_text=meta["yt_title"])
        issues = meta["package_lint"]["issues"]
        self.assertTrue(any("over 60" in i for i in issues))
        self.assertTrue(any("repeats the long title" in i for i in issues))
        # Warning only: the title itself is left as-is.
        self.assertTrue(meta["yt_title"].startswith("शहद"))

    def test_no_thumbnail_text_runs_title_checks_only(self):
        meta = gen_meta.verify_seo(dict(GOOD), TOPIC, keywords=KW,
                                   category="facts")
        lint = meta["package_lint"]
        self.assertTrue(any("no separate thumbnail text" in n
                            for n in lint["notes"]))

    def test_verify_seo_never_raises_on_weird_thumb_text(self):
        meta = gen_meta.verify_seo(dict(GOOD), TOPIC, keywords=KW,
                                   category="facts",
                                   thumbnail_text=12345)
        self.assertIn("yt_title", meta)
        self.assertIn("package_lint", meta)


if __name__ == "__main__":
    unittest.main()
