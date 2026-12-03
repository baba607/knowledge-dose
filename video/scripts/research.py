#!/usr/bin/env python3
"""Knowledge Dose — daily research (FREE sources only, never crashes).

Sources, each independent and best-effort (a failure logs a warning
and skips that source only):
  (a) Google News RSS via urllib + xml.etree (no feedparser dep),
      Hindi + English, per-category queries.
  (b) YouTube Data API search (refresh-token exchange like
      gen_meta._trending_hint); skipped cleanly without YOUTUBE_*
      secrets or on quota errors.
  (c) Wikipedia/Wikimedia trending REST (free, no key).
  (d) pytrends — import-guarded, never a dependency.
  (e) Hacker News Firebase API (free, no key): top stories, filtered
      to Tech/AI/Science keywords, trend from score + comments.
  (f) Last30Days method (keyless part only): Reddit discussion
      scanned via the public Arctic Shift archive (Reddit's own
      .json endpoints are 403 keyless since 2026-05-28 — the skill's
      own docs say so; its OpenAI search, ScrapeCreators backfill,
      session cookies and X/YouTube keyed parts are SKIPPED).
      Ranked by engagement (score + comments), per subreddit.
  (g) Evergreen fallback: high-practical-value DB topics re-surfaced
      with a small trend bump.

Target 20-50 DISCOVERED topics per run. If ALL network sources fail,
the run falls back to evergreen only, prints a clear warning, and
still exits 0. Exit 1 only when the DB file itself cannot be
read/written.
"""
import argparse
import os
import sys
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from topic_db import TopicDB, default_topic, slugify, today_ist  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
TIMEOUT = 15

RSS_QUERIES = {
    "health": ["health tips hindi", "swasthya", "dengue", "diabetes"],
    "tech": ["AI news", "artificial intelligence hindi", "UPI",
             "technology news"],
    "daily": ["bijli bill", "train ticket", "daily life tips hindi"],
    "facts": ["amazing facts", "science news", "space discovery"],
}
YOUTUBE_QUERIES = [
    ("knowledge hindi", "facts"),
    ("health awareness hindi", "health"),
    ("AI tools hindi", "tech"),
]

# Last research run, for summarize() / the daily report.
_LAST_RUN = {"date": None, "discovered": 0, "per_source": {},
             "evergreen_used": False, "evergreen_count": 0,
             "db_total": 0}


def _note(source, status, count=0, detail=""):
    _LAST_RUN["per_source"][source] = {"status": status, "count": count,
                                       "detail": detail}


def _scores(source_kind, category):
    """Heuristic 0-10 scores. Health starts at 0.6 accuracy until a
    trusted source verifies it; everything else starts at 0.75."""
    base = {
        "rss": {"trend_score": 6, "viral_potential": 6,
                "search_potential": 6, "audience_interest": 6,
                "share_potential": 5, "practical_value": 6},
        "youtube": {"trend_score": 7, "viral_potential": 7,
                    "search_potential": 7, "audience_interest": 7,
                    "share_potential": 6, "practical_value": 6},
        "wikimedia": {"trend_score": 6, "viral_potential": 6,
                      "search_potential": 5, "audience_interest": 6,
                      "share_potential": 5, "practical_value": 5},
        "pytrends": {"trend_score": 8, "viral_potential": 7,
                     "search_potential": 8, "audience_interest": 7,
                     "share_potential": 6, "practical_value": 5},
        # OLD vs NEW (2026-12-03): OLD = RSS/YT/Wikimedia/pytrends only;
        # NEW = + Hacker News + Last30Days/Reddit (below) — behtar kyunki
        # tech (25%) aur facts (15%) ke liye real discussion se topic
        # aate hain, RSS ke junk headlines ("2", "396") ki jagah;
        # purane sources bilkul waise hi chalte hain.
        "hackernews": {"trend_score": 6, "viral_potential": 6,
                       "search_potential": 6, "audience_interest": 6,
                       "share_potential": 5, "practical_value": 5},
        "last30days": {"trend_score": 7, "viral_potential": 7,
                       "search_potential": 6, "audience_interest": 7,
                       "share_potential": 6, "practical_value": 6},
    }[source_kind]
    base["accuracy_confidence"] = 0.6 if category == "health" else 0.75
    return base


def make_topic(title, category, research_source, source_kind,
               hook=None):
    """A full DB-ready topic dict from a researched headline."""
    topic = default_topic()
    clean = " ".join((title or "").split()).strip()
    topic.update({
        "id": slugify(clean),
        "topic": clean,
        "title": clean,
        "category": category,
        "slot": None,
        "hook": hook or clean,
        "desc_extra": "",
        "script": "",
        "image_query": slugify(clean).replace("-", " "),
        "stock_query": slugify(clean).replace("-", " "),
        "research_source": research_source,
        "research_date": today_ist(),
        "status": "DISCOVERED",
        "script_status": "none",
        "video_status": "not_built",
    })
    topic.update(_scores(source_kind, category))
    return topic


# -- (a) Google News RSS ---------------------------------------------
def _fetch_rss(query, lang):
    """Titles from one Google News RSS search. Raises on failure —
    the caller treats every failure as 'no data'."""
    params = {"q": query, "hl": lang, "gl": "IN",
              "ceid": "IN:hi" if lang.startswith("hi") else "IN:en"}
    url = ("https://news.google.com/rss/search?"
           + urllib.parse.urlencode(params))
    req = urllib.request.Request(url, headers={
        "User-Agent": "Mozilla/5.0 KnowledgeDoseResearch/1.0"})
    with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
        data = resp.read()
    root = ET.fromstring(data)
    titles = []
    for item in root.iter("item"):
        el = item.find("title")
        if el is not None and el.text:
            title = " ".join(el.text.split()).strip()
            # Google News appends " - Source Name"; drop it.
            if " - " in title:
                title = title.rsplit(" - ", 1)[0].strip()
            if title:
                titles.append(title)
    return titles


def _research_rss():
    found = []
    for category, queries in RSS_QUERIES.items():
        for query in queries:
            for lang in ("hi-IN", "en-IN"):
                try:
                    titles = _fetch_rss(query, lang)
                except Exception as e:  # noqa: BLE001 — best-effort
                    print(f"research: RSS {query!r} ({lang}) failed: {e}")
                    continue
                for title in titles[:3]:
                    found.append(make_topic(
                        title, category,
                        f"google news rss ({lang}): {query}", "rss"))
    _note("google_news_rss", "ok" if found else "failed",
          len(found))
    return found


# -- (b) YouTube Data API search --------------------------------------
def _research_youtube():
    import requests
    if not (os.environ.get("YOUTUBE_CLIENT_ID")
            and os.environ.get("YOUTUBE_CLIENT_SECRET")
            and os.environ.get("YOUTUBE_REFRESH_TOKEN")):
        _note("youtube_search", "skipped", 0, "YOUTUBE_* secrets absent")
        print("research: YouTube skipped (YOUTUBE_* secrets absent)")
        return []
    try:
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["YOUTUBE_CLIENT_ID"],
            "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
            "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        }, timeout=TIMEOUT)
        r.raise_for_status()
        access = r.json()["access_token"]
        found = []
        for query, category in YOUTUBE_QUERIES:
            r = requests.get(
                "https://www.googleapis.com/youtube/v3/search",
                params={"part": "snippet", "q": query, "type": "video",
                        "maxResults": "5", "regionCode": "IN",
                        "relevanceLanguage": "hi"},
                headers={"Authorization": f"Bearer {access}"},
                timeout=TIMEOUT)
            r.raise_for_status()
            for item in r.json().get("items", []):
                title = (item.get("snippet") or {}).get("title") or ""
                if title:
                    found.append(make_topic(
                        title, category,
                        f"youtube search: {query}", "youtube"))
        _note("youtube_search", "ok", len(found))
        return found
    except Exception as e:  # noqa: BLE001 — best-effort
        print(f"research: YouTube search failed: {e}")
        _note("youtube_search", "failed", 0, str(e)[:120])
        return []


# -- (c) Wikimedia trending -------------------------------------------
def _research_wikimedia():
    import requests
    now = datetime.now(IST)
    found = []
    for lang in ("en", "hi"):
        try:
            url = ("https://api.wikimedia.org/feed/v1/wikipedia/"
                   f"{lang}/featured/{now:%Y}/{now:%m}/{now:%d}")
            r = requests.get(url, headers={
                "User-Agent": "KnowledgeDoseResearch/1.0"}, timeout=TIMEOUT)
            r.raise_for_status()
            articles = (r.json().get("most_read") or {}).get("articles", [])
            for art in articles[:5]:
                title = ((art.get("titles") or {}).get("normalized")
                         or art.get("title") or "").replace("_", " ")
                if title:
                    found.append(make_topic(
                        title, "facts",
                        f"wikimedia most-read ({lang})", "wikimedia"))
        except Exception as e:  # noqa: BLE001 — best-effort
            print(f"research: Wikimedia ({lang}) failed: {e}")
            continue
    _note("wikimedia_trending", "ok" if found else "failed", len(found))
    return found


# -- (d) pytrends (guarded, never a dependency) -----------------------
def _research_pytrends():
    try:
        from pytrends.request import TrendReq
    except ImportError:
        _note("pytrends", "skipped", 0, "pytrends not installed")
        return []
    try:
        pt = TrendReq(hl="en-IN", tz=330)
        df = pt.trending_searches(pn="india")
        titles = []
        try:
            titles = [str(v) for v in df.iloc[:, 0].tolist()][:10]
        except Exception:
            titles = []
        found = [make_topic(t, "facts", "pytrends india", "pytrends")
                 for t in titles if t]
        _note("pytrends", "ok", len(found))
        return found
    except Exception as e:  # noqa: BLE001 — best-effort
        print(f"research: pytrends failed: {e}")
        _note("pytrends", "failed", 0, str(e)[:120])
        return []


# -- (e) Hacker News (Firebase API, free, no key) --------------------
HN_API = "https://hacker-news.firebaseio.com/v0"
HN_TOP_N = 20
# Word-boundary match (regex \b) so "ai" does not match "said"/"email".
HN_TECH_WORDS = (
    "ai", "artificial intelligence", "llm", "gpt", "chatgpt", "openai",
    "google", "apple", "microsoft", "software", "programming", "python",
    "javascript", "linux", "security", "hacker", "chip", "gpu", "robot",
    "drone", "electric vehicle", "battery", "5g", "6g", "satellite",
    "internet", "browser", "smartphone", "android", "iphone", "cloud",
    "database", "open source", "github", "developer", "computer",
    "quantum", "crypto", "bitcoin", "blockchain", "vr", "wearable",
    "startup", "tech",
)
HN_FACT_WORDS = (
    "science", "space", "nasa", "planet", "mars", "moon", "astronom",
    "physics", "biology", "dna", "gene", "brain", "neuroscience",
    "discover", "study finds", "research", "fossil", "dinosaur",
    "ocean", "climate", "earthquake", "volcano", "evolution",
    "black hole", "telescope", "solar", "archaeolog", "history",
    "ancient",
)
HN_SKIP_PREFIXES = ("Ask HN", "Show HN", "Tell HN", "Launch HN")


def _word_hit(text, word):
    import re
    return re.search(r"\b" + re.escape(word) + r"\b", text) is not None


def _hn_category(title):
    """tech / facts / None. HN meta posts (Ask/Show HN) never qualify."""
    if title.startswith(HN_SKIP_PREFIXES):
        return None
    low = title.lower()
    if any(_word_hit(low, w) for w in HN_TECH_WORDS):
        return "tech"
    if any(_word_hit(low, w) for w in HN_FACT_WORDS):
        return "facts"
    return None


def _hn_trend(score, comments):
    """Trend 6-10 from upvotes + discussion size."""
    trend = 6
    if score >= 500:
        trend += 3
    elif score >= 100:
        trend += 2
    elif score >= 30:
        trend += 1
    if comments >= 50:
        trend += 1
    return min(10, trend)


def _research_hackernews():
    import requests
    try:
        r = requests.get(f"{HN_API}/topstories.json", timeout=TIMEOUT)
        r.raise_for_status()
        ids = r.json() or []
    except Exception as e:  # noqa: BLE001 — best-effort
        print(f"research: Hacker News list failed: {e}")
        _note("hacker_news", "failed", 0, str(e)[:120])
        return []
    found = []
    for item_id in ids[:HN_TOP_N]:
        try:
            r = requests.get(f"{HN_API}/item/{item_id}.json",
                             timeout=TIMEOUT)
            r.raise_for_status()
            item = r.json() or {}
        except Exception as e:  # noqa: BLE001 — one bad item skips only
            print(f"research: Hacker News item {item_id} failed: {e}")
            continue
        if item.get("type") != "story":
            continue
        title = (item.get("title") or "").strip()
        if not title:
            continue
        category = _hn_category(title)
        if category is None:
            continue
        topic = make_topic(title, category, "hacker news", "hackernews")
        topic["trend_score"] = _hn_trend(item.get("score") or 0,
                                         item.get("descendants") or 0)
        topic["viral_potential"] = min(10, topic["trend_score"])
        found.append(topic)
    _note("hacker_news", "ok", len(found))
    return found


# -- (f) Last30Days method, keyless Reddit via Arctic Shift ----------
# Port of the method in mvanhorn/last30days-skill (MIT, read-only
# reference at ~/workspace/last30days-source/): scan Reddit discussion
# for what's rising, rank by engagement. Keyless parts ONLY:
#   * Arctic Shift archive search (public, no key): the skill's own
#     docs say reddit.com .json is 403 keyless since 2026-05-28, so
#     .json is NOT used here. Arctic Shift freezes score at ingest, so
#     the freshest ~2-3 days read as 1-point stubs — the window is
#     sliced in two halves and ranked client-side to compensate.
#   * SKIPPED: OpenAI web_search, ScrapeCreators backfill, logged-in
#     session cookies, and the X/YouTube keyed lanes.
ARCTIC_API = "https://arctic-shift.photon-reddit.com/api/posts/search"
REDDIT_SUBS = {
    "technology": "tech",
    "artificial": "tech",
    "health": "health",
    "lifehacks": "daily",
    "todayilearned": "facts",
    "science": "facts",
}
REDDIT_WINDOW_DAYS = 30
REDDIT_PER_SUB = 2  # top posts kept per window-half per subreddit


def _reddit_trend(score, comments):
    """Trend 6-10 from upvotes + discussion size."""
    trend = 6
    if score >= 5000:
        trend += 3
    elif score >= 1000:
        trend += 2
    elif score >= 200:
        trend += 1
    if comments >= 200:
        trend += 1
    return min(10, trend)


def _reddit_junk(title):
    low = title.lower()
    return (len(title) < 10 or low.startswith(("[deleted]", "[removed]"))
            or low.startswith("ama ") or low == "ama")


def _research_last30days():
    import requests
    today = datetime.now(IST).date()
    after = (today - timedelta(days=REDDIT_WINDOW_DAYS)).isoformat()
    mid = (today - timedelta(days=REDDIT_WINDOW_DAYS // 2)).isoformat()
    before = today.isoformat()
    halves = [(after, mid), (mid, before)]
    found = []
    fetched_any = False
    for sub, category in REDDIT_SUBS.items():
        for start, end in halves:
            try:
                r = requests.get(
                    ARCTIC_API,
                    params={"subreddit": sub, "limit": 100, "sort": "desc",
                            "after": start, "before": end},
                    timeout=TIMEOUT)
                r.raise_for_status()
                rows = (r.json() or {}).get("data") or []
                fetched_any = True
            except Exception as e:  # noqa: BLE001 — one sub/half skips
                print(f"research: Last30Days r/{sub} "
                      f"({start}..{end}) failed: {e}")
                continue
            scored = []
            for row in rows:
                if not isinstance(row, dict):
                    continue
                title = (row.get("title") or "").strip()
                if not title or _reddit_junk(title):
                    continue
                score = row.get("score") or 0
                comments = row.get("num_comments") or 0
                scored.append((score + comments, score, comments, title))
            scored.sort(reverse=True)
            for _eng, score, comments, title in scored[:REDDIT_PER_SUB]:
                topic = make_topic(title, category,
                                   f"last30days r/{sub}", "last30days")
                topic["trend_score"] = _reddit_trend(score, comments)
                topic["viral_potential"] = min(10, topic["trend_score"])
                found.append(topic)
    _note("last30days", "ok" if fetched_any else "failed", len(found))
    return found


# -- (g) evergreen fallback -------------------------------------------
def evergreen_candidates(db):
    """High-practical-value DB topics, re-surfaced with a small
    trend bump (+1, capped at 10). No new rows are created."""
    picked = []
    for topic in db.all():
        if topic.get("practical_value", 0) >= 7 and topic.get("status") in (
                "DISCOVERED", "RESEARCHED"):
            topic["trend_score"] = min(
                10, int(topic.get("trend_score", 5)) + 1)
            picked.append(topic)
    if picked:
        db.save()
    return picked


def run_research(db, max_topics=50):
    """Run every source, dedupe against the DB, add new topics.
    Returns (added_count, stats_dict). Never raises for a source
    failure; raises only if the DB itself cannot be read/written."""
    _LAST_RUN.update({"date": today_ist(), "discovered": 0,
                      "per_source": {}, "evergreen_used": False,
                      "evergreen_count": 0,
                      "db_total": len(db.all())})
    discovered = []
    for fn in (_research_rss, _research_youtube,
               _research_wikimedia, _research_pytrends,
               _research_hackernews, _research_last30days):
        try:
            discovered.extend(fn())
        except Exception as e:  # noqa: BLE001 — belt and braces
            print(f"research: source {fn.__name__} crashed: {e}")

    added = 0
    for topic in discovered:
        if added >= max_topics:
            break
        if db.get(topic["id"]) is not None:
            continue
        if db.find_duplicates(topic):
            continue
        ok, _reason = db.add(topic)
        if ok:
            added += 1

    network_ok = any(
        s.get("status") == "ok"
        for s in _LAST_RUN["per_source"].values())
    evergreen = evergreen_candidates(db)
    _LAST_RUN["evergreen_count"] = len(evergreen)
    _LAST_RUN["evergreen_used"] = (not network_ok) or added == 0
    if not network_ok:
        print("research: WARNING — all network sources failed; "
              f"evergreen fallback only ({len(evergreen)} topics "
              "re-surfaced from the DB)")
    _LAST_RUN["discovered"] = added
    _LAST_RUN["db_total"] = len(db.all())
    return added, dict(_LAST_RUN)


def summarize():
    """(heading, lines) for the daily report — the last research run,
    or a 'no run yet' note."""
    date_str = _LAST_RUN.get("date") or today_ist()
    heading = f"Research — {date_str}"
    if _LAST_RUN.get("date") is None:
        return heading, ["No research run yet in this process."]
    lines = [f"Topics discovered: {_LAST_RUN['discovered']}"]
    for name, info in _LAST_RUN.get("per_source", {}).items():
        detail = f" ({info['detail']})" if info.get("detail") else ""
        lines.append(f"- {name}: {info['status']}, "
                     f"{info['count']} topics{detail}")
    if _LAST_RUN.get("evergreen_used"):
        lines.append(f"Evergreen fallback used: yes "
                     f"({_LAST_RUN['evergreen_count']} topics re-surfaced)")
    else:
        lines.append("Evergreen fallback used: no")
    lines.append(f"DB totals after run: {_LAST_RUN['db_total']} topics")
    return heading, lines


def _report(date_str):
    """Guarded daily-report append — never fails the run."""
    try:
        from daily_report import append_section  # noqa: E402
        heading, lines = summarize()
        append_section(date_str, heading, lines)
    except Exception as e:  # noqa: BLE001 — report is optional
        print(f"research: daily report skipped ({e})")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Daily Knowledge Dose "
                                                 "topic research.")
    parser.add_argument("--out", default="topics_db.json",
                        help="Topic DB path (default: topics_db.json)")
    parser.add_argument("--max", type=int, default=50,
                        help="Max new topics to add (default: 50)")
    args = parser.parse_args(argv)

    db_path = args.out if os.path.isabs(args.out) else os.path.join(
        ROOT, args.out)
    try:
        db = TopicDB(db_path)
    except Exception as e:
        print(f"research: cannot read DB {db_path}: {e}")
        return 1
    try:
        added, _stats = run_research(db, max_topics=args.max)
    except Exception as e:
        print(f"research: DB write failed: {e}")
        return 1
    print(f"research: added {added} new topics "
          f"(DB total: {len(db.all())})")
    _report(today_ist())
    return 0


if __name__ == "__main__":
    sys.exit(main())
