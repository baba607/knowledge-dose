#!/usr/bin/env python3
"""Daily report + alerts — the ONLY routine output of the autonomous
system. Successful days produce a report file and NOTHING ELSE: the
system must never message the user on a successful day.

- content/reports/YYYY-MM-DD.md — one file per day (IST date). Sections
  are appended by each job (research, selection, scripting, build,
  publish, analytics). Human-readable, committed to the repo by the
  workflows so the history is permanent.
- content/ALERTS.md — ONLY the six notify conditions ever land here:
  account verification required, API token issue, publishing permanently
  blocked, serious error, security issue, legally/technically required
  approval. Anything else is a report section, never an alert.

Every function is best-effort and never raises: a report failure must
never fail a video run. Import this module with a guarded import when
in doubt (research.py / select_topics.py do).
"""
import datetime as dt
import os

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# Reports live in the REPO's content/ dir (next to content/README.md),
# not under video/: content/reports/YYYY-MM-DD.md, content/ALERTS.md.
REPO_ROOT = os.path.dirname(ROOT)
REPORTS_DIR = os.path.join(REPO_ROOT, "content", "reports")
ALERTS_PATH = os.path.join(REPO_ROOT, "content", "ALERTS.md")

# The ONLY six conditions that may ever notify the user. Everything else
# is a line in the daily report.
ALERT_CONDITIONS = (
    "account_verification_required",
    "api_token_issue",
    "publishing_permanently_blocked",
    "serious_error",
    "security_issue",
    "legal_technical_approval_required",
)


def ist_today():
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    return dt.datetime.now(ist).date().isoformat()


def report_path(date_str):
    return os.path.join(REPORTS_DIR, f"{date_str}.md")


def append_section(date_str, heading, lines):
    """Append one '## heading' section to the day's report. `lines` is a
    list of strings (already formatted, no trailing blank line needed).
    Never raises."""
    try:
        os.makedirs(REPORTS_DIR, exist_ok=True)
        path = report_path(date_str)
        is_new = not os.path.exists(path)
        with open(path, "a", encoding="utf-8") as f:
            if is_new:
                f.write(f"# Knowledge Dose — Daily Report {date_str}\n\n")
                f.write("_Autonomous content cycle. This file is the only "
                        "routine output — no user message is sent on "
                        "successful days._\n\n")
            f.write(f"## {heading}\n\n")
            for line in lines:
                f.write(f"{line}\n")
            f.write("\n")
        return path
    except Exception as e:
        print(f"daily_report: could not write section '{heading}': {e}")
        return None


def append_alert(condition, detail):
    """Record one of the six notify conditions in content/ALERTS.md.
    Unknown conditions are refused (they are report lines, not alerts).
    Never raises. Returns the path or None."""
    if condition not in ALERT_CONDITIONS:
        print(f"daily_report: '{condition}' is not a notify condition — "
              "not recorded as an alert (use a report section).")
        return None
    try:
        os.makedirs(os.path.dirname(ALERTS_PATH), exist_ok=True)
        ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
        now = dt.datetime.now(ist).isoformat(timespec="seconds")
        is_new = not os.path.exists(ALERTS_PATH)
        with open(ALERTS_PATH, "a", encoding="utf-8") as f:
            if is_new:
                f.write("# Knowledge Dose — Alerts\n\n")
                f.write("Only the six notify conditions land here: account "
                        "verification required, API token issue, publishing "
                        "permanently blocked, serious error, security issue, "
                        "legally/technically required approval.\n\n")
            f.write(f"## {now} IST — {condition}\n\n{detail}\n\n")
        print(f"ALERT recorded ({condition}): {detail[:120]}")
        return ALERTS_PATH
    except Exception as e:
        print(f"daily_report: could not record alert '{condition}': {e}")
        return None


def read_report(date_str):
    try:
        with open(report_path(date_str), encoding="utf-8") as f:
            return f.read()
    except Exception:
        return ""


def main():
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--date", default=None,
                    help="report date YYYY-MM-DD (default: today IST)")
    ap.add_argument("--section", default=None,
                    help="append a section with this heading")
    ap.add_argument("--text", default=None,
                    help="section body (lines separated by \\n)")
    ap.add_argument("--lines-file", default=None,
                    help="read section body lines from this file")
    ap.add_argument("--alert", default=None, choices=list(ALERT_CONDITIONS),
                    help="record one of the six notify conditions")
    ap.add_argument("--detail", default="",
                    help="alert detail text")
    args = ap.parse_args()
    date_str = args.date or ist_today()
    if args.alert:
        if not args.detail:
            print("ERROR: --alert needs --detail")
            return 2
        return 0 if append_alert(args.alert, args.detail) else 1
    if args.section:
        if args.lines_file:
            with open(args.lines_file, encoding="utf-8") as f:
                lines = [ln.rstrip("\n") for ln in f]
        elif args.text:
            lines = args.text.split("\\n")
        else:
            lines = []
        return 0 if append_section(date_str, args.section, lines) else 1
    print("nothing to do — pass --section or --alert")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
