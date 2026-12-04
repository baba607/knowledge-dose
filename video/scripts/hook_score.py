#!/usr/bin/env python3
"""Hook scoring for drafted Hindi scripts — KD's own scorer.

Concept (from a human YouTube skill pack's IDEA, not its code): the
first ~15 seconds decide whether a viewer stays. A hook is scored on
a 5-property panel and classified into one of 21 hook formulas. Every
pattern here is written from scratch for Devanagari Hindi; no code
was copied from the reference pack (its code was never run here).

Score 0-10, 2 points per property:
  (a) confirms the title/promise — word overlap hook vs title
  (b) opens a question the viewer cannot close — Hindi question
      words or "?", else curiosity words for 1 point
  (c) proves a payoff exists — promise verbs (batayenge / dikhayenge
      / seekhenge ...) or "tareeka"/"raaz"
  (d) one idea only — short opening (<=25 words, 1-2 sentences)
  (e) a specific number/fact — Devanagari or Latin digits present

Advisory ONLY: the score never blocks a build or a publish. A low
score triggers ONE regeneration attempt in gen_scripts.py; the best
of the two drafts is kept.
"""
import re

# Below this score a draft gets ONE regeneration with a hook hint.
HOOK_REGEN_THRESHOLD = 6

_DEVA_DIGITS = "\u0966-\u096F"
_DIGIT_RE = re.compile(r"[0-9" + _DEVA_DIGITS + r"]")

# Content words only — stopwords would fake a title match.
_STOPWORDS = {
    "है", "हैं", "था", "थी", "थे", "का", "की", "के", "से", "में",
    "यह", "वह", "ये", "वो", "और", "पर", "तो", "भी", "ने", "को",
    "जो", "कि", "एक", "ही", "नहीं", "कर", "करें", "आप", "आपको",
    "अपना", "इस", "उस", "इन", "उन", "जब", "तब", "अब", "फिर",
    "क्या", "कैसे", "क्यों", "हो", "होगा", "होगी", "रहा", "रही",
}

_QUESTION_WORDS = (
    "क्या", "कैसे", "क्यों", "कब", "कहाँ", "कौन", "कितना", "कितने",
    "किस", "किसका", "किसे", "कौन-सा", "कौनसा",
)
_CURIOSITY_WORDS = ("जानिए", "देखिए", "रहस्य", "हैरान", "चौंक", "सच")
_PAYOFF_STRONG = (
    "बताएँगे", "बताऊंगा", "बताऊँगा", "बताता हूँ", "दिखाएँगे",
    "दिखाऊंगा", "दिखाता हूँ", "सीखेंगे", "जानेंगे", "समझेंगे",
    "सिखाऊंगा", "सिखाऊँगा", "तरीका", "राज़", "राज",
)
_PAYOFF_MILD = ("जानिए", "दिखाता", "देखिए", "चलिये देखते हैं",
                "चलिए देखते हैं")

# \b fails after Devanagari vowel signs (matras are category Mn, not
# "word" chars in Python re), so Hindi word boundaries use a custom
# boundary built from the Devanagari block + \w. Every "\b" in the
# patterns below is replaced with _BND before matching.
_WORD_CH = r"[\w\u0900-\u097F]"
_BND = rf"(?:(?<!{_WORD_CH})(?={_WORD_CH})|(?<={_WORD_CH})(?!{_WORD_CH}))"
FORMULAS = [
    ("direct-address",
     [r"^\s*(अगर आप|आपके लिए|आप भी|तुम भी)\b"]),
    ("question",
     [r"^\s*(क्या|कैसे|क्यों|कब|कहाँ|कौन|कितना|कितने|किस)\b",
      r"\?\s*$"]),
    ("warning",
     [r"\b(मत|रुकिए|रुकिये|भूलकर भी|सावधान|गलती से भी)\b"]),
    ("statistic",
     [r"[0-9" + _DEVA_DIGITS + r"]+[%％]",
      r"[0-9" + _DEVA_DIGITS + r"]+\s*(प्रतिशत|साल|लोगों|लोग|बार|"
      r"करोड़|लाख|हज़ार)\b"]),
    ("list",
     [r"^\s*[0-9" + _DEVA_DIGITS + r"]+\s+(चीज़ें|चीजें|बातें|तरीके|"
      r"कारण|फायदे|गलतियाँ|राज़|तथ्य|सवाल|नियम)\b",
      r"^\s*(तीन|चार|पाँच|पांच|छह|सात|आठ|नौ|दस)\s"]),
    ("mistake",
     [r"\b(गलती|भूल|गलत कर रहे)\b"]),
    ("contrarian-flip",
     [r"\b(सब कहते हैं|सबको लगता है|लेकिन असल में|दरअसल)\b"]),
    ("reveal",
     [r"\b(दिखाएँगे|दिखाता हूँ|दिखाऊंगा|देखिए|ये रहा|ये रही|"
      r"अभी दिखाता)\b"]),
    ("superlative",
     [r"\b(सबसे अच्छा|सबसे बड़ा|सबसे तेज़|सबसे आसान|सबसे पहला|"
      r"सबसे खतरनाक|नंबर वन|नंबर 1)\b"]),
    ("clock",
     [r"\b(अगले\s+[0-9" + _DEVA_DIGITS + r"]+\s*(सेकंड|मिनट|घंटे)|"
      r"इस वीडियो के अंत तक|सिर्फ\s+[0-9" + _DEVA_DIGITS +
      r"]+\s*मिनट)\b"]),
    ("before-after",
     [r"पहले.*अब"]),
    ("teardown",
     [r"\b(खोलकर|तोड़कर|अंदर से|परत दर परत|चीरकर)\b"]),
    ("stack",
     [r"\bप्लस\b", r"\+"]),
    ("receipt",
     [r"\b(सबूत|स्क्रीनशॉट|प्रमाण|ये देखिए)\b"]),
    ("insider",
     [r"\b(कोई नहीं जानता|छिपा हुआ|छिपा राज़|अंदर की बात|गुप्त)\b"]),
    ("impossible-claim",
     [r"\b(बिना\s+\w+\s+(ही|के)|शून्य)\b"]),
    ("comparison",
     [r"\b(बनाम|कौन बेहतर|कौन सा बेहतर|कौनसा बेहतर)\b"]),
    ("origin",
     [r"\b(शुरुआत|कहाँ से शुरू|असल वजह|असली कारण)\b"]),
    ("deadline",
     [r"\b(इस महीने|इस साल|इस हफ्ते|बदल रहा है|अब नहीं चलेगा)\b"]),
    ("someone-elses-result",
     [r"\b(इस\s+\S+\s+ने|एक\s+(आदमी|लड़के|चैनल|गाँव)\s+ने)\b"]),
    ("i-tried-it",
     [r"\b(मैंने|मैंने आज़माया|मैंने\s+[0-9" + _DEVA_DIGITS +
      r"]+\s*दिन)\b"]),
]


def _words(text):
    """Devanagari + Latin words, lowercased."""
    return re.findall(r"[\u0900-\u097F]+|[a-zA-Z]+",
                       (text or "").lower())


def _content_words(text):
    return [w for w in _words(text)
            if len(w) >= 2 and w not in _STOPWORDS]


def _sentences(text):
    parts = [p.strip() for p in re.split(r"[।?!\n]+", text or "")
             if p.strip()]
    return parts


def opening_text(hook, script=""):
    """The opening to score: the hook field when present, else the
    first two sentences of the script (capped at 40 words)."""
    h = (hook or "").strip()
    if h:
        return h
    sents = _sentences(script)
    opening = " ".join(sents[:2])
    words = opening.split()
    return " ".join(words[:40])


def classify_formula(opening):
    """First matching formula id, or 'none'."""
    text = (opening or "").strip()
    if not text:
        return "none"
    for fid, patterns in FORMULAS:
        for pat in patterns:
            pat = pat.replace(r"\b", _BND)
            flags = re.DOTALL if ".*" in pat else 0
            if re.search(pat, text, flags=flags):
                return fid
    return "none"


def score_hook(hook, script="", title=""):
    """Score the opening on the 5-property panel (0-10) and classify
    its formula. Never raises — worst case returns score 0."""
    try:
        opening = opening_text(hook, script)
        if not opening:
            return {"score": 0, "formula": "none",
                    "checks": {"confirms_title": 0, "opens_question": 0,
                               "proves_payoff": 0, "one_idea": 0,
                               "specific": 0},
                    "opening": ""}
        low = opening.lower()
        # (a) confirms the title/promise.
        title_words = set(_content_words(title))
        if not title_words:
            confirm = 1
        else:
            overlap = len(set(_content_words(opening)) & title_words) \
                / len(title_words)
            confirm = 2 if overlap >= 0.5 else (1 if overlap >= 0.2 else 0)
        # (b) opens a question the viewer cannot close.
        if "?" in opening or any(
                re.search(_BND + re.escape(w) + _BND, low)
                for w in _QUESTION_WORDS):
            question = 2
        elif any(w in low for w in _CURIOSITY_WORDS):
            question = 1
        else:
            question = 0
        # (c) proves a payoff exists.
        if any(w in low for w in _PAYOFF_STRONG):
            payoff = 2
        elif any(w in low for w in _PAYOFF_MILD):
            payoff = 1
        else:
            payoff = 0
        # (d) one idea only — short opening.
        n_words = len(_words(opening))
        n_sents = len(_sentences(opening))
        if n_words <= 25 and n_sents <= 2:
            one_idea = 2
        elif n_words <= 40 and n_sents <= 2:
            one_idea = 1
        else:
            one_idea = 0
        # (e) a specific number/fact.
        specific = 2 if _DIGIT_RE.search(opening) else 0
        total = confirm + question + payoff + one_idea + specific
        return {"score": total,
                "formula": classify_formula(opening),
                "checks": {"confirms_title": confirm,
                           "opens_question": question,
                           "proves_payoff": payoff,
                           "one_idea": one_idea,
                           "specific": specific},
                "opening": opening}
    except Exception:
        return {"score": 0, "formula": "none",
                "checks": {"confirms_title": 0, "opens_question": 0,
                           "proves_payoff": 0, "one_idea": 0,
                           "specific": 0},
                "opening": ""}
