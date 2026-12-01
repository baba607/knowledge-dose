#!/usr/bin/env python3
"""Knowledge Dose — daily topic selection (offline, DB only).

Picks tomorrow's 2 videos from the topic database:
  Video 1 (morning) = highest-scoring trending/curiosity topic.
  Video 2 (evening) = highest-scoring topic in a DIFFERENT category,
  preferring useful/evergreen (practical_value >= 6).

Scoring priority (user order): accuracy > audience value > interest
> hook > retention > shareability > trend > balance > previous
performance > feasibility. Accuracy/safety are NEVER traded for
virality — accuracy_confidence < 0.7 is a hard reject, and health
topics must pass verify.verify_topic first.

No network. Writes queue.json next to the DB and marks both topics
APPROVED_BY_AI_QC.
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))

from topic_db import TopicDB, similarity, today_ist  # noqa: E402
import verify  # noqa: E402

IST = timezone(timedelta(hours=5, minutes=30))
CANDIDATE_STATUSES = ("DISCOVERED", "RESEARCHED")

# Last selection run, for summarize() / the daily report.
_LAST_SELECTION = {"date": None, "video1": None, "video2": None,
                   "deficits": {}, "rejections": [],
                   "same_category_exception": None}


def target_date(now=None):
    """Queue date for a research run starting at `now` (IST).
    The job is scheduled 23:00 IST but GitHub often fires it after
    midnight — 2026-12-02 it fired 00:45 IST, computed TOMORROW as
    Dec 3, and overwrote queue.json with a Dec 3 queue, so the Dec 2
    morning run saw a stale queue and fell back to the topics.json
    bank instead of the drafted heart-attack video. Rule: before
    04:00 IST the queue is for TODAY (the videos are still due
    today); from 04:00 on it is for TOMORROW."""
    now = now or datetime.now(IST)
    if now.hour < 4:
        return now.date().isoformat()
    return (now.date() + timedelta(days=1)).isoformat()


def _clamp(value, low=0.0, high=10.0):
    return max(low, min(high, float(value)))


def prev_performance(topic):
    """Performance-derived 0-10 score; 5 (neutral) with no data."""
    perf = topic.get("performance") or {}
    for key in ("score", "avg_score", "performance_score"):
        if key in perf:
            try:
                return _clamp(perf[key])
            except (TypeError, ValueError):
                pass
    return 5.0


def score_topic(topic, db):
    """Composite 0-10 score. Weights in the user's exact priority
    order: accuracy 0.25, practical 0.15, audience 0.12, viral 0.10,
    retention 0.10, share 0.08, trend 0.07, balance 0.05,
    prev performance 0.05, feasibility 0.03."""
    balance = db.category_balance(window=30)
    deficit = balance.get(topic.get("category"), {}).get("deficit", 0.0)
    balance_bonus = _clamp(10 * max(0.0, deficit))
    accuracy = _clamp(float(topic.get("accuracy_confidence", 0)) * 10)
    practical = _clamp(topic.get("practical_value", 5))
    audience = _clamp(topic.get("audience_interest", 5))
    viral = _clamp(topic.get("viral_potential", 5))
    retention = _clamp((audience + practical) / 2)
    share = _clamp(topic.get("share_potential", 5))
    trend = _clamp(topic.get("trend_score", 5))
    prev_perf = prev_performance(topic)
    feasibility = 10.0 if topic.get("script_status") == "ready" else 7.0
    return round(
        0.25 * accuracy
        + 0.15 * practical
        + 0.12 * audience
        + 0.10 * viral
        + 0.10 * retention
        + 0.08 * share
        + 0.07 * trend
        + 0.05 * balance_bonus
        + 0.05 * prev_perf
        + 0.03 * feasibility,
        2,
    )


def _hard_gates(topic, db, rejections):
    """Returns (ok, reason). Rejections are recorded in the DB."""
    accuracy = topic.get("accuracy_confidence", 0)
    try:
        accuracy = float(accuracy)
    except (TypeError, ValueError):
        accuracy = 0.0
    if accuracy < 0.7:
        reason = f"accuracy_confidence {accuracy} below 0.7"
        db.record_rejection(topic, reason)
        rejections.append((topic.get("id"), reason))
        return False, reason
    if (topic.get("category") or "").lower() == "health":
        verdict = verify.verify_topic(topic)
        if not verdict["ok"]:
            reason = "verify failed: " + "; ".join(verdict["reasons"])
            db.record_rejection(topic, reason)
            rejections.append((topic.get("id"), reason))
            return False, reason
    if db.is_cooling_down(topic.get("id")) and not (
            topic.get("reuse_eligible") and topic.get("reuse_reason")):
        return False, "cooling down (published <90 days ago)"
    dups = db.find_duplicates(topic)
    if dups and not (topic.get("reuse_eligible")
                     and topic.get("reuse_reason")):
        return False, f"duplicate of: {', '.join(dups)}"
    return True, ""


def _pick_best(scored, most_deficit):
    """Highest score; among near-ties (within 0.5 of the top score),
    prefer the most-deficit category."""
    if not scored:
        return None
    top = max(s for _, s in scored)
    near = [(t, s) for t, s in scored if top - s <= 0.5]
    in_deficit = [(t, s) for t, s in near
                  if t.get("category") == most_deficit]
    pool = in_deficit if in_deficit else near
    return max(pool, key=lambda ts: ts[1])


def select(db, date_str):
    """Run the daily selection against `db`. Returns the queue dict
    (also written to queue.json by the caller via main())."""
    rejections = []
    candidates = []
    for topic in db.all():
        if topic.get("status") not in CANDIDATE_STATUSES:
            continue
        if topic.get("video_status") == "published":
            continue
        ok, _reason = _hard_gates(topic, db, rejections)
        if ok:
            candidates.append(topic)
    if not candidates:
        raise RuntimeError("no selectable topics after hard gates "
                           f"({len(rejections)} rejected)")

    most_deficit = db.most_deficit_category(window=30)
    deficits = {c: v["deficit"]
                for c, v in db.category_balance(window=30).items()}
    scored = [(t, score_topic(t, db)) for t in candidates]

    # Video 1: trending/curiosity — trend >= 5 or viral >= 6.
    trending = [(t, s) for t, s in scored
                if t.get("trend_score", 0) >= 5
                or t.get("viral_potential", 0) >= 6]
    pool1 = trending if trending else scored
    v1_topic, v1_score = _pick_best(pool1, most_deficit)

    # Video 2: different category, prefer practical >= 6.
    rest = [(t, s) for t, s in scored if t.get("id") != v1_topic.get("id")]
    # Never pick a near-duplicate of Video 1.
    rest = [(t, s) for t, s in rest
            if similarity(t.get("title", ""),
                          v1_topic.get("title", "")) < 0.7]
    different = [(t, s) for t, s in rest
                 if t.get("category") != v1_topic.get("category")]
    practical = [(t, s) for t, s in different
                 if t.get("practical_value", 0) >= 6]
    pool2 = practical or different
    exception = None
    if pool2:
        v2_topic, v2_score = _pick_best(pool2, most_deficit)
    else:
        # No different-category candidate: best remaining overall.
        v2_topic, v2_score = _pick_best(rest, most_deficit)
        if v2_topic is not None and v2_topic.get("category") \
                == v1_topic.get("category"):
            if (v2_topic.get("trend_score", 0) >= 9.5):
                exception = (
                    "same category as Video 1 kept: trend_score "
                    f"{v2_topic.get('trend_score')} >= 9.5 "
                    f"({v2_topic.get('id')})")
            else:
                raise RuntimeError(
                    "no different-category candidate for Video 2 and "
                    "best same-category topic trend_score < 9.5")

    queue = {
        "date": date_str,
        "video1": {"topic_id": v1_topic["id"],
                   "category": v1_topic.get("category"),
                   "slot": "morning", "score": v1_score},
        "video2": {"topic_id": v2_topic["id"],
                   "category": v2_topic.get("category"),
                   "slot": "evening", "score": v2_score},
        "same_category_exception": exception,
    }
    db.mark(v1_topic["id"], "APPROVED_BY_AI_QC")
    db.mark(v2_topic["id"], "APPROVED_BY_AI_QC")
    _LAST_SELECTION.update({
        "date": date_str, "video1": queue["video1"],
        "video2": queue["video2"], "deficits": deficits,
        "rejections": rejections,
        "same_category_exception": exception,
    })
    return queue


def summarize():
    """(heading, lines) for the daily report — the last selection
    run, or a 'no run yet' note."""
    date_str = _LAST_SELECTION.get("date") or today_ist()
    heading = f"Selection — {date_str}"
    if _LAST_SELECTION.get("video1") is None:
        return heading, ["No selection run yet in this process."]
    lines = []
    for key in ("video1", "video2"):
        v = _LAST_SELECTION[key]
        lines.append(f"{key}: {v['topic_id']} ({v['category']}, "
                     f"{v['slot']}, score {v['score']})")
    deficits = _LAST_SELECTION.get("deficits") or {}
    if deficits:
        lines.append("Balance deficits (30-video window): " + ", ".join(
            f"{c} {d:+.2f}" for c, d in sorted(deficits.items())))
    rejections = _LAST_SELECTION.get("rejections") or []
    if rejections:
        lines.append(f"Rejected ({len(rejections)}):")
        lines.extend(f"- {tid}: {reason}" for tid, reason in rejections)
    else:
        lines.append("Rejected: none")
    exc = _LAST_SELECTION.get("same_category_exception")
    lines.append(f"Same-category exception: {exc or 'None'}")
    return heading, lines


def _report(date_str):
    """Guarded daily-report append — never fails the run."""
    try:
        from daily_report import append_section  # noqa: E402
        heading, lines = summarize()
        append_section(date_str, heading, lines)
    except Exception as e:  # noqa: BLE001 — report is optional
        print(f"select_topics: daily report skipped ({e})")


def main(argv=None):
    parser = argparse.ArgumentParser(description="Select tomorrow's "
                                                 "2 Knowledge Dose topics.")
    parser.add_argument("--date", default=None,
                        help="Queue date YYYY-MM-DD, or 'auto' (before "
                        "04:00 IST: today, otherwise tomorrow IST; "
                        "default: tomorrow IST)")
    parser.add_argument("--db", default="topics_db.json",
                        help="Topic DB path (default: topics_db.json)")
    parser.add_argument("--queue", default="queue.json",
                        help="Queue output path (default: queue.json)")
    args = parser.parse_args(argv)

    date_str = args.date
    if date_str == "auto":
        date_str = target_date()
    elif not date_str:
        date_str = (datetime.now(IST) + timedelta(days=1)).date().isoformat()

    db_path = args.db if os.path.isabs(args.db) else os.path.join(ROOT,
                                                                  args.db)
    queue_path = (args.queue if os.path.isabs(args.queue)
                  else os.path.join(ROOT, args.queue))
    try:
        db = TopicDB(db_path)
    except Exception as e:
        print(f"select_topics: cannot read DB {db_path}: {e}")
        return 1
    try:
        queue = select(db, date_str)
    except RuntimeError as e:
        print(f"select_topics: {e}")
        return 1
    try:
        with open(queue_path, "w", encoding="utf-8") as f:
            json.dump(queue, f, ensure_ascii=False, indent=2)
            f.write("\n")
    except OSError as e:
        print(f"select_topics: cannot write queue {queue_path}: {e}")
        return 1
    print(f"select_topics: {date_str} video1={queue['video1']['topic_id']} "
          f"({queue['video1']['score']}) "
          f"video2={queue['video2']['topic_id']} "
          f"({queue['video2']['score']})")
    if queue["same_category_exception"]:
        print("select_topics: same-category exception: "
              + queue["same_category_exception"])
    _report(today_ist())  # report goes in TODAY's file, not the queue date's
    return 0


if __name__ == "__main__":
    sys.exit(main())
