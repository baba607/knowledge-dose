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


class TestEnsureKeywordsSeo(unittest.TestCase):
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


if __name__ == "__main__":
    unittest.main()
