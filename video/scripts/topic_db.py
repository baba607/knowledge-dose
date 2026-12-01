#!/usr/bin/env python3
"""Knowledge Dose — topic database engine (LIFETIME AUTONOMOUS CONTENT CYCLE).

The permanent content store: every discovered / researched / published
topic lives here with its scores, verification state and lifecycle
status. JSON, human-readable, no external service — the pipeline reads
and writes this file only.

Lifecycle: DISCOVERED -> RESEARCHED -> APPROVED_BY_AI_QC -> SCRIPTED
-> PRODUCED -> PUBLISHED -> ANALYZED -> ARCHIVED.
"""
import hashlib
import json
import os
import re
import unicodedata
from datetime import date, datetime, timedelta, timezone

CATEGORY_TARGETS = {"health": 0.40, "tech": 0.25, "daily": 0.20,
                    "facts": 0.15}
CATEGORIES = ("health", "tech", "daily", "facts")
STATUSES = ("DISCOVERED", "RESEARCHED", "APPROVED_BY_AI_QC", "SCRIPTED",
            "PRODUCED", "PUBLISHED", "ANALYZED", "ARCHIVED")
SCRIPT_STATUSES = ("none", "draft", "ready")
VIDEO_STATUSES = ("not_built", "built", "published")

# Every topic dict MUST carry all of these fields.
TOPIC_FIELDS = (
    "id", "topic", "title", "category", "slot", "hook", "desc_extra",
    "script", "image_query", "stock_query", "research_source",
    "research_date", "trend_score", "viral_potential", "search_potential",
    "audience_interest", "share_potential", "practical_value",
    "accuracy_confidence", "status", "script_status", "video_status",
    "published_platforms", "publishing_date", "performance",
    "reuse_eligible", "verified_sources", "verification_date",
    "verification_notes",
)

IST = timezone(timedelta(hours=5, minutes=30))


def today_ist():
    """Today's date (YYYY-MM-DD) in IST."""
    return datetime.now(IST).date().isoformat()


def normalize_title(title):
    """Lowercase, strip punctuation/extra spaces, strip the trailing
    '| Knowledge Dose' suffix — so the same story in different
    capitalisation still matches as a duplicate."""
    text = (title or "").lower().strip()
    text = re.sub(r"\s*\|\s*knowledge dose\s*$", "", text)
    text = re.sub(r"[^\w\s]", " ", text, flags=re.UNICODE)
    return re.sub(r"\s+", " ", text).strip()


def similarity(a, b):
    """Token Jaccard on normalized titles, 0-1. 1.0 = same words."""
    ta = set(normalize_title(a).split())
    tb = set(normalize_title(b).split())
    if not ta and not tb:
        return 1.0
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def slugify(text):
    """ASCII-safe slug for new ids, e.g. 'diabetes-early-signs'.
    Pure-Devanagari titles have no ASCII letters left, so they fall
    back to a short hash — still unique and stable."""
    ascii_text = unicodedata.normalize("NFKD", text or "").encode(
        "ascii", "ignore").decode("ascii").lower()
    slug = re.sub(r"[^a-z0-9]+", "-", ascii_text).strip("-")
    slug = re.sub(r"-+", "-", slug)
    if slug:
        return slug[:80]
    digest = hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:8]
    return "topic-" + digest


def default_topic():
    """A topic dict with every required field at its safe default."""
    return {
        "id": "",
        "topic": "",
        "title": "",
        "category": "facts",
        "slot": None,
        "hook": "",
        "desc_extra": "",
        "script": "",
        "image_query": "",
        "stock_query": "",
        "research_source": "",
        "research_date": today_ist(),
        "trend_score": 5,
        "viral_potential": 5,
        "search_potential": 5,
        "audience_interest": 5,
        "share_potential": 5,
        "practical_value": 5,
        "accuracy_confidence": 0.75,
        "status": "DISCOVERED",
        "script_status": "none",
        "video_status": "not_built",
        "published_platforms": [],
        "publishing_date": None,
        "performance": {},
        "reuse_eligible": False,
        "verified_sources": [],
        "verification_date": None,
        "verification_notes": "",
    }


def _entry_title(entry):
    return entry.get("title") or entry.get("topic") or ""


def _entry_id(entry):
    return entry.get("topic_id") or entry.get("id") or ""


class TopicDB:
    """JSON-backed topic database. Never raises on a missing file —
    load() starts an empty DB; save() is the only writer."""

    def __init__(self, path):
        self.path = str(path)
        self.data = {"meta": {"created": "2026-12-01", "version": 1,
                              "syllabus": dict(CATEGORY_TARGETS)},
                     "topics": [], "rejected_topics": [],
                     "published_history": []}
        self.load()

    # -- persistence -------------------------------------------------
    def load(self):
        """Read the DB file; a missing file means an empty DB."""
        if not os.path.exists(self.path):
            return self.data
        with open(self.path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        self.data = {
            "meta": raw.get("meta") or self.data["meta"],
            "topics": raw.get("topics") or [],
            "rejected_topics": raw.get("rejected_topics") or [],
            "published_history": raw.get("published_history") or [],
        }
        return self.data

    def save(self):
        """Write the DB back as indented, human-readable JSON."""
        parent = os.path.dirname(os.path.abspath(self.path))
        if parent:
            os.makedirs(parent, exist_ok=True)
        with open(self.path, "w", encoding="utf-8") as f:
            json.dump(self.data, f, ensure_ascii=False, indent=2)
            f.write("\n")

    # -- lookups -----------------------------------------------------
    def get(self, topic_id):
        for topic in self.data["topics"]:
            if topic.get("id") == topic_id:
                return topic
        return None

    def all(self):
        return list(self.data["topics"])

    def by_category(self, cat):
        return [t for t in self.data["topics"]
                if t.get("category") == cat]

    def by_status(self, status):
        return [t for t in self.data["topics"]
                if t.get("status") == status]

    def published(self):
        return list(self.data["published_history"])

    def rejected(self):
        return list(self.data["rejected_topics"])

    # -- duplicates & cooldown ---------------------------------------
    def find_duplicates(self, topic, threshold=0.7):
        """Ids of topics matching `topic` by normalized-title exact
        match or token-Jaccard >= threshold, checked against the live
        topics plus the published and rejected history."""
        title = _entry_title(topic)
        if not title:
            return []
        norm = normalize_title(title)
        matches = []
        candidates = list(self.data["topics"])
        candidates.extend(self.data["published_history"])
        candidates.extend(self.data["rejected_topics"])
        for cand in candidates:
            cand_title = _entry_title(cand)
            if not cand_title:
                continue
            cand_id = _entry_id(cand)
            if not cand_id:
                continue
            if cand_id == (topic.get("id") or topic.get("topic_id")):
                # Same record (e.g. re-checking a topic already in
                # the DB) is not a duplicate of itself — unless the
                # caller passed a *different* dict with the same id,
                # which add() catches separately via the id check.
                continue
            if normalize_title(cand_title) == norm:
                matches.append(cand_id)
            elif similarity(title, cand_title) >= threshold:
                matches.append(cand_id)
        return matches

    def is_cooling_down(self, topic_id, days=90):
        """True if published < `days` ago and no reuse_reason was
        recorded for it — the story needs a rest before reuse."""
        topic = self.get(topic_id)
        if topic and topic.get("reuse_reason"):
            return False
        today = date.today()
        for entry in self.data["published_history"]:
            if _entry_id(entry) != topic_id:
                continue
            if entry.get("reuse_reason"):
                return False
            raw = entry.get("date") or entry.get("publishing_date")
            if not raw:
                continue
            try:
                pub = date.fromisoformat(str(raw)[:10])
            except ValueError:
                continue
            if (today - pub).days < days:
                return True
        return False

    # -- balance ------------------------------------------------------
    def category_balance(self, window=None):
        """Share of each category among the most-recent `window`
        PUBLISHED videos (30, 60, or None = overall). deficit =
        target - share; positive means under-represented."""
        history = sorted(self.data["published_history"],
                         key=lambda e: str(e.get("date") or ""), reverse=True)
        if window is not None:
            history = history[:window]
        counts = {cat: 0 for cat in CATEGORIES}
        for entry in history:
            cat = entry.get("category")
            if not cat:
                topic = self.get(_entry_id(entry))
                cat = topic.get("category") if topic else None
            if cat in counts:
                counts[cat] += 1
        total = sum(counts.values())
        out = {}
        for cat in CATEGORIES:
            share = (counts[cat] / total) if total else 0.0
            target = CATEGORY_TARGETS[cat]
            out[cat] = {"count": counts[cat], "share": round(share, 4),
                        "target": target,
                        "deficit": round(target - share, 4)}
        return out

    def most_deficit_category(self, window=30):
        """Category with the largest deficit. Uses the overall
        balance when fewer than 5 videos are published yet."""
        if len(self.data["published_history"]) < 5:
            balance = self.category_balance(window=None)
        else:
            balance = self.category_balance(window=window)
        return max(CATEGORIES, key=lambda c: balance[c]["deficit"])

    # -- writes -------------------------------------------------------
    def add(self, topic):
        """Add a topic after the duplicate check.
        Returns (ok, reason). Never overwrites an existing id."""
        topic = dict(topic or {})
        if not topic.get("id"):
            topic["id"] = slugify(topic.get("title")
                                  or topic.get("topic") or "")
        if not topic["id"]:
            return False, "topic has no id and no title to slugify"
        if self.get(topic["id"]) is not None:
            return False, f"duplicate id: {topic['id']}"
        dups = self.find_duplicates(topic)
        if dups:
            return False, f"duplicate of: {', '.join(dups)}"
        merged = default_topic()
        # Required fields first, then any extra caller fields
        # (e.g. reuse_reason) are preserved as-is.
        merged.update(topic)
        if not merged.get("topic"):
            merged["topic"] = normalize_title(merged.get("title", ""))
        self.data["topics"].append(merged)
        self.save()
        return True, "added"

    def mark(self, topic_id, status, **fields):
        """Set a topic's lifecycle status plus any extra fields.
        Returns True if the topic exists."""
        topic = self.get(topic_id)
        if topic is None:
            return False
        topic["status"] = status
        for key, value in fields.items():
            topic[key] = value
        self.save()
        return True

    def record_rejection(self, topic, reason):
        """Append a topic to rejected_topics (dedupe guard)."""
        topic = dict(topic or {})
        topic_id = topic.get("id") or topic.get("topic_id") or ""
        self.data["rejected_topics"].append({
            "topic_id": topic_id,
            "id": topic_id,
            "topic": topic.get("topic") or "",
            "title": topic.get("title") or "",
            "category": topic.get("category") or "",
            "reason": reason,
            "date": today_ist(),
        })
        self.save()
        return True

    def record_published(self, topic_id, platforms, date):
        """Mark a topic PUBLISHED and append to published_history."""
        topic = self.get(topic_id)
        if topic is None:
            return False
        topic["status"] = "PUBLISHED"
        topic["video_status"] = "published"
        topic["published_platforms"] = list(platforms)
        topic["publishing_date"] = date
        self.data["published_history"].append({
            "topic_id": topic_id,
            "category": topic.get("category"),
            "platforms": list(platforms),
            "date": date,
        })
        self.save()
        return True
