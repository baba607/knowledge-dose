#!/usr/bin/env python3
"""Knowledge Dose — Healthchecks.io ping helper (optional, never blocks).

Healthchecks.io is a dead-man's switch: a workflow pings /start when it
begins, the plain URL on success, and /fail on failure. If a run never
pings (cron fired late / silently missed), Healthchecks alerts.

Usage (workflows only; the URL comes from a GitHub Secret, never from
a file or an argument):
    python3 scripts/healthchecks.py HEALTHCHECKS_RESEARCH_URL [start|fail]
    python3 scripts/healthchecks.py HEALTHCHECKS_DAILY_URL [start|fail]

Rules:
  * The env var holds the full ping URL. It is read at runtime and is
    NEVER printed, logged, or included in any error message.
  * Missing/empty env var -> skip silently, exit 0.
  * Ping failure (network, non-2xx) -> one retry, then exit 0 anyway.
    A dead monitoring service must never fail a video/research run.
  * Only stdlib (urllib) — no extra dependency.
"""
import os
import sys
import time
import urllib.request
import urllib.error

TIMEOUT = 10
RETRY_DELAY = 1


def ping(url, suffix=""):
    """GET url+suffix. suffix: "" (success) | "/start" | "/fail".
    Returns True on a 2xx response, False otherwise. Never raises and
    never logs the URL."""
    if not url:
        return False
    target = url.rstrip("/") + suffix
    for attempt in range(2):
        try:
            req = urllib.request.Request(
                target,
                headers={"User-Agent": "KnowledgeDoseHealthchecks/1.0"})
            with urllib.request.urlopen(req, timeout=TIMEOUT) as resp:
                if 200 <= resp.status < 300:
                    return True
        except Exception:  # noqa: BLE001 — any ping failure is swallowed
            if attempt == 0:
                time.sleep(RETRY_DELAY)
    return False


def ping_env(var_name, suffix=""):
    """Ping the URL stored in env var `var_name`. Returns True if the
    ping succeeded, False if the var is absent or the ping failed.
    Prints only the var name + ok/failed — never the URL."""
    url = os.environ.get(var_name, "")
    if not url:
        return False
    ok = ping(url, suffix)
    print(f"healthchecks: {var_name} ping {'ok' if ok else 'failed'}")
    return ok


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args:
        print("usage: healthchecks.py ENV_VAR_NAME [start|fail]")
        return 2
    suffix = ""
    if len(args) > 1:
        if args[1] == "start":
            suffix = "/start"
        elif args[1] == "fail":
            suffix = "/fail"
        else:
            print(f"healthchecks: unknown status {args[1]!r} "
                  "(want start|fail)")
            return 2
    ping_env(args[0], suffix)
    return 0


if __name__ == "__main__":
    sys.exit(main())
