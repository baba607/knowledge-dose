#!/usr/bin/env python3
"""Title + thumbnail joint lint — KD's own pairing check.

Concept (from a human YouTube skill pack's IDEA, not its code): the
title and the thumbnail are ONE click surface. Written from scratch
for KD: KD's thumbnail overlays the topic title on a 1280x720 card
(thumbnail.py), while the YouTube title is the SEO title from
gen_meta — so the pairing checked here is (yt_title, overlay text).

Checks (warning-only, never blocks a post, never rewrites anything):
  - title <= 60 chars (desktop search truncation), note past 40
    (mobile feed cut)
  - thumbnail overlay words: <=3 ideal, 4-8 note, >8 issue
  - overlay must not repeat a LONG title verbatim (duplication)
  - max 2 all-caps Latin words in the pairing
  - a number/date in the pairing beats adjectives (note when absent)

Returns {"issues": [...], "notes": [...], "score": 0-10}.
Never raises.
"""
import re

_DEVA_DIGITS = "\u0966-\u096F"
_DIGIT_RE = re.compile(r"[0-9" + _DEVA_DIGITS + r"]")

_STOPWORDS = {
    "है", "हैं", "था", "थी", "थे", "का", "की", "के", "से", "में",
    "यह", "वह", "ये", "वो", "और", "पर", "तो", "भी", "ने", "को",
    "जो", "कि", "एक", "ही", "नहीं", "कर", "करें", "आप", "आपको",
    "अपना", "इस", "उस", "इन", "उन", "जब", "तब", "अब", "फिर",
    "क्या", "कैसे", "क्यों", "हो", "होगा", "होगी", "रहा", "रही",
}


def _content_words(text):
    """Devanagari + Latin content words (stopwords dropped)."""
    words = re.findall(r"[\u0900-\u097F]+|[a-zA-Z]+",
                       (text or "").lower())
    return [w for w in words if len(w) >= 2 and w not in _STOPWORDS]


def lint_package(yt_title, thumbnail_text=None):
    """Lint (yt_title, thumbnail overlay text). thumbnail_text None
    means KD has no separate overlay text — only title-side checks
    run, plus a recorded note. Never raises."""
    try:
        issues, notes = [], []
        title = (yt_title or "").strip()
        if not title:
            return {"issues": ["no title"], "notes": [], "score": 0}
        # Title length: 60 desktop, 40 mobile feed.
        if len(title) > 60:
            issues.append(
                f"title {len(title)} chars — over 60, desktop search "
                "truncates it")
        elif len(title) > 40:
            notes.append(
                f"title {len(title)} chars — past the 40-char mobile "
                "feed cut")
        # All-caps words across the pairing (Devanagari has no case;
        # only Latin words can be all-caps).
        caps = [w for w in re.findall(r"[A-Za-z]+", title)
                if w.isupper() and len(w) >= 2]
        thumb = (thumbnail_text or "").strip() or None
        if thumb:
            caps += [w for w in re.findall(r"[A-Za-z]+", thumb)
                     if w.isupper() and len(w) >= 2]
        if len(caps) > 2:
            issues.append(
                f"{len(caps)} all-caps words in the pairing — reads as "
                "spam past 2")
        # A number/date in the pairing beats adjectives.
        if not _DIGIT_RE.search(title) and not (
                thumb and _DIGIT_RE.search(thumb)):
            notes.append(
                "no number/date in the title+thumbnail pairing — a "
                "specific number beats adjectives")
        if thumb is None:
            notes.append(
                "no separate thumbnail text — the overlay uses the "
                "title (title card by design)")
        else:
            if not thumb:
                notes.append(
                    "thumbnail text empty — overlay falls back to the "
                    "title")
            else:
                n_words = len(thumb.split())
                if n_words > 8:
                    issues.append(
                        f"thumbnail text is {n_words} words — "
                        "unreadable at feed size")
                elif n_words > 3:
                    notes.append(
                        f"thumbnail text is {n_words} words — 3 or "
                        "fewer reads best at feed size")
                # Duplication: overlay repeats the title. Only a
                # LONG overlay repeating the title is an issue (the
                # overlay itself is unreadable); a short overlay
                # repeating a title is the title card by design.
                thumb_content = set(_content_words(thumb))
                title_content = set(_content_words(title))
                if thumb_content:
                    overlap = len(thumb_content & title_content) \
                        / len(thumb_content)
                    if overlap >= 0.8 and len(thumb) > 40:
                        issues.append(
                            "thumbnail repeats the long title "
                            "word-for-word — shorten the overlay text")
                    elif overlap >= 0.8:
                        notes.append(
                            "thumbnail repeats the title (title card "
                            "by design)")
        score = max(0, 10 - 2 * len(issues))
        return {"issues": issues, "notes": notes, "score": score}
    except Exception:
        return {"issues": [], "notes": ["package lint skipped"],
                "score": 10}
