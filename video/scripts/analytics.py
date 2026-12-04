#!/usr/bin/env python3
"""Weekly performance learning — reads what the last videos actually did
and teaches the topic database from it. FREE APIs only, best-effort:
any API failure is logged and the run still exits 0 (learning is never
a gate for publishing).

- YouTube: videos.list statistics (views/likes/comments) + commentThreads
  (top-level comments, READ-ONLY — never replies). Uses the existing
  YOUTUBE_* secrets with the youtube.readonly scope (already on the
  consent screen). Retention/watch-time need the youtubeAnalytics scope,
  which the token does NOT have — strategy.md says so plainly instead
  of pretending; that scope is a future optional upgrade with re-consent.
- Facebook/Instagram: Graph API read_insights with META_SYSTEM_USER_TOKEN
  (Page token fetched at runtime, same pattern as publish_ig.py).

What it writes:
- topics_db.json: performance back onto each PUBLISHED topic
  ({views, likes, comments, shares, saves, reach, collected_at}),
  status -> ANALYZED, and score bumps for SIMILAR not-yet-published
  topics (same category + title-token overlap >= 0.3 with a strong
  performer: +1 trend/viral, cap 10; similar to a weak performer: -1,
  floor 0). The adjustment is recorded in the topic's learning_notes.
- video/strategy.md: weekly strategy update — best/worst categories,
  best hooks, best lengths (unavailable until youtubeAnalytics),
  best publish times, patterns to repeat/avoid, comment-derived topic
  ideas (also added to the DB as DISCOVERED with research_source
  "audience comment" when they look like real questions).

CLI: python scripts/analytics.py --since-days 7
Exit 0 on any API failure; exit 1 only if the DB itself cannot be
read or written.
"""
import argparse
import datetime as dt
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

try:
    import topic_db as _tdb
except Exception:
    _tdb = None

YT_SCOPES = ["https://www.googleapis.com/auth/youtube.readonly"]
GRAPH = "https://graph.facebook.com/v27.0"
PAGE_ID = "1403609802846808"  # Knowledge Dose Page (Graph API ID)


def ist_today():
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return dt.datetime.now(ist).date()


def _load_json(name, default):
    try:
        with open(os.path.join(ROOT, name), encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def _tokens(text):
    return set(re.findall(r"[\u0900-\u097Fa-z0-9]{3,}", (text or "").lower()))


def _overlap(a, b):
    ta, tb = _tokens(a), _tokens(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / max(1, len(ta | tb))


# ---------------------------------------------------------------- YouTube
def _yt_service():
    """Read-only YouTube client from the existing OAuth secrets. Raises
    when secrets are missing — the caller treats that as 'no data'."""
    from google.oauth2.credentials import Credentials
    from googleapiclient.discovery import build
    creds = Credentials(
        token=None,
        refresh_token=os.environ["YOUTUBE_REFRESH_TOKEN"],
        client_id=os.environ["YOUTUBE_CLIENT_ID"],
        client_secret=os.environ["YOUTUBE_CLIENT_SECRET"],
        token_uri="https://oauth2.googleapis.com/token",
        scopes=YT_SCOPES,
    )
    return build("youtube", "v3", credentials=creds)


def yt_stats(video_ids):
    """{video_id: {views, likes, comments}} — [] on any problem."""
    if not video_ids:
        return {}
    try:
        yt = _yt_service()
        out = {}
        for i in range(0, len(video_ids), 50):
            batch = video_ids[i:i + 50]
            resp = yt.videos().list(
                part="statistics,snippet", id=",".join(batch)).execute()
            for it in resp.get("items", []):
                st = it.get("statistics", {})
                out[it["id"]] = {
                    "views": int(st.get("viewCount", 0)),
                    "likes": int(st.get("likeCount", 0)),
                    "comments": int(st.get("commentCount", 0)),
                    "title": (it.get("snippet", {}) or {}).get("title", ""),
                }
        return out
    except Exception as e:
        print(f"analytics: YouTube stats failed ({e}) — skipping")
        return {}


def yt_comments(video_ids, per_video=20):
    """Top-level comment texts per video (read-only). Questions (lines
    ending with '?') become topic ideas downstream."""
    if not video_ids:
        return {}
    try:
        yt = _yt_service()
        out = {}
        for vid in video_ids:
            try:
                resp = yt.commentThreads().list(
                    part="snippet", videoId=vid, maxResults=per_video,
                    order="relevance").execute()
                texts = []
                for it in resp.get("items", []):
                    c = (it.get("snippet", {}).get("topLevelComment", {})
                         .get("snippet", {}).get("textDisplay", ""))
                    if c:
                        texts.append(c)
                out[vid] = texts
            except Exception as e:
                print(f"analytics: comments for {vid} failed ({e})")
        return out
    except Exception as e:
        print(f"analytics: YouTube comments failed ({e}) — skipping")
        return {}


# ------------------------------------------------------------- Meta (FB/IG)
def _page_token():
    import requests
    token = os.environ["META_SYSTEM_USER_TOKEN"]
    r = requests.get(f"{GRAPH}/{PAGE_ID}",
                     params={"fields": "access_token",
                             "access_token": token}, timeout=60)
    r.raise_for_status()
    pt = r.json().get("access_token")
    if not pt:
        raise RuntimeError("Graph API returned no Page access token")
    return pt


def ig_insights(media_id, page_token):
    """{likes, comments, shares, saves, reach, plays} for one IG media
    id. Returns {} on any problem."""
    import requests
    try:
        r = requests.get(f"{GRAPH}/{media_id}/insights",
                         params={"metric": "likes,comments,shares,saved,"
                                          "reach,plays",
                                 "access_token": page_token}, timeout=60)
        r.raise_for_status()
        out = {}
        for row in r.json().get("data", []):
            vals = row.get("values") or []
            if vals:
                out[row.get("name")] = vals[0].get("value", 0)
        return {"likes": out.get("likes", 0), "comments": out.get("comments", 0),
                "shares": out.get("shares", 0), "saves": out.get("saved", 0),
                "reach": out.get("reach", 0), "plays": out.get("plays", 0)}
    except Exception as e:
        print(f"analytics: IG insights for {media_id} failed ({e})")
        return {}


def fb_insights(post_id, page_token):
    """Best-effort post/video insights for one FB post id."""
    import requests
    try:
        r = requests.get(f"{GRAPH}/{post_id}/insights",
                         params={"metric": "post_impressions,"
                                          "post_engaged_users",
                                 "access_token": page_token}, timeout=60)
        r.raise_for_status()
        out = {}
        for row in r.json().get("data", []):
            vals = row.get("values") or []
            if vals:
                out[row.get("name")] = vals[0].get("value", 0)
        return {"impressions": out.get("post_impressions", 0),
                "engaged": out.get("post_engaged_users", 0)}
    except Exception as e:
        print(f"analytics: FB insights for {post_id} failed ({e})")
        return {}


# ---------------------------------------------------------------- learning
def engagement(perf):
    """(likes + comments + shares + saves) / views — 0 when no views."""
    views = (perf or {}).get("views") or 0
    if views <= 0:
        return 0.0
    num = sum((perf or {}).get(k) or 0
              for k in ("likes", "comments", "shares", "saves"))
    return num / views


def learn(db, notes):
    """Adjust scores of not-yet-published topics that resemble strong or
    weak performers. Returns (bumped, lowered) counts."""
    published = [t for t in db.all()
                 if t.get("status") in ("PUBLISHED", "ANALYZED")
                 and t.get("performance")]
    if not published:
        notes.append("learning: no published topics with performance yet — "
                     "nothing to learn from.")
        return 0, 0
    scored = sorted(((engagement(t.get("performance")), t)
                     for t in published), key=lambda x: x[0])
    median = scored[len(scored) // 2][0] if scored else 0.0
    strong = [t for e, t in scored if e >= median and e > 0]
    weak = [t for e, t in scored if e < median]
    bumped = lowered = 0
    for cand in db.all():
        if cand.get("status") not in ("DISCOVERED", "RESEARCHED",
                                      "APPROVED_BY_AI_QC"):
            continue
        for perf_topic in strong:
            if (cand.get("category") == perf_topic.get("category")
                    and _overlap(cand.get("topic", ""),
                                 perf_topic.get("topic", "")) >= 0.3):
                for f in ("trend_score", "viral_potential"):
                    cand[f] = min(10, int(cand.get(f) or 0) + 1)
                cand["learning_notes"] = (
                    f"Resembles strong performer "
                    f"'{perf_topic.get('topic', '')[:40]}' — scores +1.")
                bumped += 1
                break
        else:
            for perf_topic in weak:
                if (cand.get("category") == perf_topic.get("category")
                        and _overlap(cand.get("topic", ""),
                                     perf_topic.get("topic", "")) >= 0.3):
                    for f in ("trend_score", "viral_potential"):
                        cand[f] = max(0, int(cand.get(f) or 0) - 1)
                    cand["learning_notes"] = (
                        f"Resembles weak performer "
                        f"'{perf_topic.get('topic', '')[:40]}' — scores -1.")
                    lowered += 1
                    break
    notes.append(f"learning: median engagement {median:.4f}; "
                 f"{len(strong)} strong / {len(weak)} weak performers; "
                 f"scores bumped for {bumped} topics, lowered for {lowered}.")
    return bumped, lowered


# ------------------------------------------------------- comment triage
# Concept (from a human YouTube skill pack's IDEA, not its code):
# the comment section is a retention surface — triage it into piles
# and let the QUESTIONS become next video topics. Written from
# scratch here, Hindi-aware, read-only (KD never auto-replies).
QUESTION_WORDS = (
    "क्या", "कैसे", "क्यों", "कब", "कहाँ", "कौन", "कितना", "कितने",
    "किस", "किसका", "किसे", "कौन-सा", "कौनसा",
)
CORRECTION_WORDS = ("गलत", "सही नहीं", "गलत जानकारी", "झूठ",
                    "असल में", "दरअसल")
PRAISE_WORDS = ("बहुत बढ़िया", "बहुत अच्छा", "शानदार", "धन्यवाद",
                "लाजवाब", "मज़ेदार", "सुंदर", "अच्छा लगा",
                "बहुत सुंदर", "बहुत उपयोगी", "बहुत जानकारी")
PRAISE_EMOJI = ("❤", "👍", "🙏", "😍", "👏", "🔥", "💯")
BAIT_WORDS = ("सब्सक्राइब करो", "subscribe karo", "मेरा चैनल",
              "फॉलो करो", "follow karo", "लाइक करो", "like karo",
              "paise kamao", "earn money", "पैसे कमाओ")

_QUESTION_CAT_WORDS = {
    "health": ("बीमारी", "सेहत", "दवा", "डॉक्टर", "लक्षण", "इलाज",
               "ब्लड", "शुगर", "बीपी", "दर्द", "बुखार", "विटामिन",
               "डायबिटीज", "दिल", "नींद", "वज़न", "मोटापा", "दांत"),
    "tech": ("मोबाइल", "फोन", "एआई", "ai", "यूट्यूब", "ऐप",
             "इंटरनेट", "कंप्यूटर", "लैपटॉप", "पासवर्ड", "व्हाट्सऐप",
             "इंस्टाग्राम", "चार्ज", "बैटरी", "5g", "सॉफ्टवेयर",
             "ऑनलाइन"),
    "daily": ("बिजली", "ट्रेन", "टिकट", "खाना", "पैसा", "घर",
              "पानी", "बिल", "राशन", "किराया", "बैंक", "बचत",
              "सैलरी", "नौकरी", "पढ़ाई", "परीक्षा"),
}


def triage_comment(text):
    """One comment -> (pile, reason). Piles: question, correction,
    praise, bait, other. Order matters — a question containing a
    correction word is still a question; a link is bait first.
    NOTE: \b fails after Devanagari vowel signs (matras are category
    Mn, not "word" chars), so Hindi word boundaries use a custom
    boundary over the Devanagari block + \\w."""
    t = (text or "").strip()
    if not t:
        return "other", "empty"
    low = t.lower()
    if "http" in low or "www." in low:
        return "bait", "link"
    _word_ch = r"[\w\u0900-\u097F]"
    _bnd = (rf"(?:(?<!{_word_ch})(?={_word_ch})|"
            rf"(?<={_word_ch})(?!{_word_ch}))")
    if "?" in t or any(
            re.search(_bnd + re.escape(w) + _bnd, low)
            for w in QUESTION_WORDS):
        return "question", "question word / ?"
    if any(w in low for w in CORRECTION_WORDS):
        return "correction", "correction word"
    if (any(w in low for w in PRAISE_WORDS)
            or any(e in t for e in PRAISE_EMOJI)
            or "subscribe kar diya" in low
            or "सब्सक्राइब कर दिया" in low):
        return "praise", "praise word / emoji"
    if any(w in low for w in BAIT_WORDS):
        return "bait", "promo / bait"
    return "other", "no pile matched"


def _question_category(question):
    """Category for an audience question, by keyword; 'facts' default."""
    low = (question or "").lower()
    for cat, words in _QUESTION_CAT_WORDS.items():
        if any(w in low for w in words):
            return cat
    return "facts"


def _triage_slug(question):
    """Stable id slug for a question (Devanagari-safe: topic_db's
    slugify falls back to a hash for pure-Devanagari text)."""
    if _tdb is not None:
        return _tdb.slugify(question)
    import hashlib
    return "topic-" + hashlib.sha1(
        (question or "").encode("utf-8")).hexdigest()[:8]


def triage_comments(comments_by_video, db, notes):
    """Triage all fetched comments. Repeated questions (>=2
    occurrences) become DISCOVERED topics (source 'audience_comments',
    category by keyword, the question recorded in audience_question).
    Corrections are logged in the weekly report for verification.
    Praise/bait are counted only. NO auto-replies — KD never replies
    to comments. Returns (counts_dict, topics_added)."""
    counts = {"question": 0, "correction": 0, "praise": 0, "bait": 0,
              "other": 0}
    questions = {}
    corrections = []
    for vid, texts in (comments_by_video or {}).items():
        for text in texts or []:
            pile, _reason = triage_comment(text)
            counts[pile] = counts.get(pile, 0) + 1
            if pile == "question":
                clean = " ".join((text or "").split()).strip()
                norm = clean.rstrip("?").strip().lower()
                if len(norm) >= 10:
                    slot = questions.setdefault(
                        norm, {"text": clean, "n": 0})
                    slot["n"] += 1
            elif pile == "correction" and len(corrections) < 5:
                corrections.append(
                    " ".join((text or "").split()).strip()[:120])
    added = 0
    for norm, q in sorted(questions.items(), key=lambda kv: -kv[1]["n"]):
        if q["n"] < 2:
            continue
        question = q["text"].rstrip("?").strip()
        if len(question) < 10 or len(question) > 140:
            continue
        tid = f"comment-{_triage_slug(question)}"
        if db.get(tid) is not None:
            continue
        probe = {"topic": question, "title": question}
        if _tdb is not None and db.find_duplicates(probe):
            continue
        ok, _reason = db.add({
            "id": tid,
            "topic": question, "title": question,
            "category": _question_category(question), "slot": None,
            "hook": q["text"], "desc_extra": "", "script": "",
            "image_query": question[:60], "stock_query": "",
            "research_source": "audience_comments",
            "research_date": ist_today().isoformat(),
            "trend_score": 5, "viral_potential": 5,
            "search_potential": 6, "audience_interest": 8,
            "share_potential": 5, "practical_value": 7,
            "accuracy_confidence": 0.7,
            "status": "DISCOVERED", "script_status": "none",
            "video_status": "not_built", "published_platforms": [],
            "publishing_date": None, "performance": {},
            "reuse_eligible": False, "verified_sources": [],
            "verification_date": None, "verification_notes": "",
            "audience_question": q["text"],
        })
        if ok:
            added += 1
    notes.append(f"comment triage: {counts['question']} questions, "
                 f"{counts['correction']} corrections, "
                 f"{counts['praise']} praise, {counts['bait']} bait, "
                 f"{counts['other']} other.")
    if added:
        notes.append(f"repeated audience questions → {added} new "
                     "DISCOVERED topic(s) (source audience_comments).")
    for c in corrections[:3]:
        notes.append(f"correction to verify: {c}")
    return counts, added


def comment_ideas(comments_by_video, db, notes):
    """Questions from comments -> DISCOVERED topics (research_source
    'audience comment'). Returns how many were added."""
    added = 0
    seen = set()
    for vid, texts in comments_by_video.items():
        for text in texts:
            for line in text.splitlines():
                q = line.strip()
                if not q.endswith("?") or len(q) < 15 or len(q) > 140:
                    continue
                if q.lower() in seen:
                    continue
                seen.add(q.lower())
                topic_text = q.rstrip("?")
                if _tdb is not None:
                    probe = {"topic": topic_text, "title": topic_text}
                    if db.find_duplicates(probe):
                        continue
                tid = re.sub(r"[^a-z0-9]+", "-",
                             topic_text.lower().strip())[:60].strip("-")
                if not tid or db.get(f"comment-{tid}"):
                    continue
                ok, _reason = db.add({
                    "id": f"comment-{tid}",
                    "topic": topic_text, "title": topic_text,
                    "category": "daily", "slot": None,
                    "hook": q, "desc_extra": "", "script": "",
                    "image_query": topic_text[:60], "stock_query": "",
                    "research_source": "audience comment",
                    "research_date": ist_today().isoformat(),
                    "trend_score": 4, "viral_potential": 5,
                    "search_potential": 6, "audience_interest": 7,
                    "share_potential": 5, "practical_value": 7,
                    "accuracy_confidence": 0.7,
                    "status": "DISCOVERED", "script_status": "none",
                    "video_status": "not_built", "published_platforms": [],
                    "publishing_date": None, "performance": {},
                    "reuse_eligible": False, "verified_sources": [],
                    "verification_date": None, "verification_notes": "",
                })
                if ok:
                    added += 1
    notes.append(f"comment ideas: {added} new DISCOVERED topics from "
                 "audience questions.")
    return added


def write_strategy(db, notes, since_days):
    """video/strategy.md — the weekly learning record."""
    published = [t for t in db.all()
                 if t.get("status") in ("PUBLISHED", "ANALYZED")
                 and t.get("performance")]
    lines = [f"# Knowledge Dose — Strategy Update "
             f"({ist_today().isoformat()}, last {since_days} days)\n"]
    if not published:
        lines += ["No published videos with performance data yet — "
                  "learning starts after the first videos go live.\n",
                  "Retention / watch-time / best-length analysis needs the "
                  "youtubeAnalytics scope, which the current token does NOT "
                  "have (readonly only). That is a future optional upgrade "
                  "with re-consent — the pipeline does not pretend to know "
                  "retention until then.\n"]
    else:
        by_cat = {}
        for t in published:
            by_cat.setdefault(t.get("category"), []).append(t)
        cat_rows = []
        for cat, ts in by_cat.items():
            avg = sum(engagement(t.get("performance")) for t in ts) / len(ts)
            views = sum((t.get("performance") or {}).get("views", 0)
                        for t in ts)
            cat_rows.append((avg, cat, len(ts), views))
        cat_rows.sort(reverse=True)
        lines.append("## Category performance (avg engagement rate)\n")
        for avg, cat, n, views in cat_rows:
            lines.append(f"- **{cat}**: {avg:.4f} engagement, {n} videos, "
                         f"{views} views")
        lines.append("")
        ranked = sorted(published, key=lambda t: engagement(t.get("performance")),
                        reverse=True)
        lines.append("## Best hooks (top 3 by engagement)\n")
        for t in ranked[:3]:
            lines.append(f"- \"{t.get('hook', '')[:100]}\" "
                         f"({t.get('category')}, engagement "
                         f"{engagement(t.get('performance')):.4f})")
        lines.append("")
        lines.append("## Worst performers (avoid these patterns)\n")
        for t in ranked[-3:]:
            lines.append(f"- \"{t.get('topic', '')[:80]}\" "
                         f"({t.get('category')}, engagement "
                         f"{engagement(t.get('performance')):.4f})")
        lines.append("")
        lines.append("## Best publish times\n")
        lines.append("Too little data to rank publish times yet — "
                     "revisit after 20+ videos. Current slots stay "
                     "08:00 / 19:00 IST.\n")
        lines.append("## Best video lengths\n")
        lines.append("Not measurable yet — needs the youtubeAnalytics scope "
                     "(watch time / retention). Current target stays 60-90s.\n")
    lines.append("## Patterns to repeat / avoid\n")
    for n in notes:
        lines.append(f"- {n}")
    lines.append("")
    path = os.path.join(ROOT, "strategy.md")
    try:
        with open(path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
        print(f"strategy.md written: {path}")
    except Exception as e:
        print(f"analytics: could not write strategy.md ({e})")
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--since-days", type=int, default=7)
    ap.add_argument("--db", default="topics_db.json")
    args = ap.parse_args()
    notes = []
    db_path = os.path.join(ROOT, args.db)
    if _tdb is not None:
        try:
            db = _tdb.TopicDB(db_path)
        except Exception as e:
            print(f"ERROR: cannot load topic DB {db_path}: {e}")
            return 1
    else:
        print("ERROR: topic_db module missing — cannot update the DB")
        return 1

    state = _load_json("state.json", {"posted": {}})
    posted = state.get("posted", {}) or {}
    since = ist_today() - dt.timedelta(days=args.since_days)

    # Only videos published in the window (or with no date recorded).
    todo = []
    for tid, info in posted.items():
        at = str(info.get("at", "") or "")
        try:
            day = dt.datetime.fromisoformat(at).date()
        except Exception:
            day = None
        if day is None or day >= since:
            todo.append((tid, info))
    print(f"analytics: {len(todo)} posted video(s) in the last "
          f"{args.since_days} days (of {len(posted)} total)")

    yt_ids = [info.get("results", {}).get("youtube") for _, info in todo]
    yt_ids = [v for v in yt_ids if v]
    yt = yt_stats(yt_ids)
    comments = yt_comments(yt_ids) if yt_ids else {}

    page_token = None
    if os.environ.get("META_SYSTEM_USER_TOKEN"):
        try:
            page_token = _page_token()
        except Exception as e:
            print(f"analytics: Meta token failed ({e}) — FB/IG skipped")

    updated = 0
    for tid, info in todo:
        topic = db.get(tid)
        if topic is None:
            continue
        res = info.get("results", {}) or {}
        perf = dict(topic.get("performance") or {})
        if res.get("youtube") and res["youtube"] in yt:
            s = yt[res["youtube"]]
            perf.update({"views": s.get("views", 0), "likes": s.get("likes", 0),
                         "comments": s.get("comments", 0)})
        if page_token:
            if res.get("instagram"):
                ig = ig_insights(res["instagram"], page_token)
                if ig:
                    perf.update({"ig_likes": ig.get("likes", 0),
                                 "ig_comments": ig.get("comments", 0),
                                 "shares": ig.get("shares", 0),
                                 "saves": ig.get("saves", 0),
                                 "reach": ig.get("reach", 0),
                                 "plays": ig.get("plays", 0)})
                    perf["likes"] = perf.get("likes", 0) + ig.get("likes", 0)
                    perf["comments"] = perf.get("comments", 0) + ig.get("comments", 0)
            if res.get("facebook"):
                fb = fb_insights(res["facebook"], page_token)
                if fb:
                    perf["fb_impressions"] = fb.get("impressions", 0)
                    perf["fb_engaged"] = fb.get("engaged", 0)
        perf["collected_at"] = ist_today().isoformat()
        topic["performance"] = perf
        if topic.get("status") == "PUBLISHED":
            topic["status"] = "ANALYZED"
        topic.setdefault("published_platforms", [])
        for p in ("facebook", "instagram", "youtube"):
            if res.get(p) and p not in topic["published_platforms"]:
                topic["published_platforms"].append(p)
        if not topic.get("publishing_date") and info.get("at"):
            try:
                topic["publishing_date"] = dt.datetime.fromisoformat(
                    info["at"]).date().isoformat()
            except Exception:
                pass
        updated += 1
    notes.append(f"performance updated for {updated} video(s).")

    learn(db, notes)
    if comments:
        # Triage FIRST: repeated questions get the audience_comments
        # treatment (category by keyword); comment_ideas then adds
        # the remaining single questions (deduped, so nothing doubles).
        triage_comments(comments, db, notes)
        comment_ideas(comments, db, notes)
    else:
        notes.append("comment ideas: no YouTube comments fetched "
                     "(secrets/API unavailable or no comments yet).")

    try:
        db.save()
    except Exception as e:
        print(f"ERROR: cannot save topic DB: {e}")
        return 1
    write_strategy(db, notes, args.since_days)
    for n in notes:
        print(f"- {n}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
