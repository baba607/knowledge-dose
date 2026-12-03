#!/usr/bin/env python3
"""OpenRouter — free-tier LLM fallback for script drafts + metadata.

Why: Gemini 503s ("model is overloaded") already lost a whole draft
step once (2026-12-01 research run). Groq has no account for this
email (signup_blocked), so the chain is Gemini-only in practice.
OpenRouter's free models (:free suffix, or the openrouter/free router)
cost $0 per token with NO card — signup + API key only. Free limits:
20 requests/minute, 50 requests/day without any credit purchase.
KD needs ~4-6 LLM calls/day (2 script drafts + 2 metadata), so a
hard cap of 20 calls/day here leaves huge headroom.

Daily cap: a counter file (openrouter_usage.json, next to this module's
parent dir — video/) records today's call count. NOTE: GitHub Actions
checks out a fresh repo every run, so the counter resets per run — a
single run makes at most ~6 calls, so the 50/day free tier is never
approached either way. The cap is a safety net, not a quota manager.

Never called when Gemini succeeds: callers try Gemini first, then
Groq, then this. No key -> available() is False -> callers skip it
silently, exactly like a missing GROQ_API_KEY.
OLD vs NEW (2026-12-03): OLD = Gemini -> Groq, Groq blocked hone se
asal me Gemini-only; NEW = same order + OpenRouter free models third
— behtar kyunki Gemini 503 par bhi free model se draft/metadata banta
hai; Gemini primary kabhi replace nahi hota.
"""
import json
import os
import re
from datetime import datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
COUNTER_FILE = os.path.join(ROOT, "openrouter_usage.json")
API = "https://openrouter.ai/api/v1/chat/completions"
MAX_CALLS_PER_DAY = 20  # free tier allows 50/day; KD needs ~4-6
IST = timezone(timedelta(hours=5, minutes=30))


def _today():
    return datetime.now(IST).date().isoformat()


def _load_counter():
    """{"date": ..., "count": N} for today; 0 when the file is missing,
    corrupt, or from another day. Never raises."""
    try:
        with open(COUNTER_FILE, encoding="utf-8") as f:
            data = json.load(f)
        if data.get("date") == _today():
            return int(data.get("count") or 0)
    except Exception:
        pass
    return 0


def _save_counter(count):
    """Best-effort: a counter write failure must never block a call."""
    try:
        with open(COUNTER_FILE, "w", encoding="utf-8") as f:
            json.dump({"date": _today(), "count": count}, f)
    except Exception as e:
        print(f"openrouter: counter save failed (ignored): {e}")


def calls_today():
    """OpenRouter calls already made today (IST)."""
    return _load_counter()


def available():
    """True when the key exists AND the daily cap is not reached."""
    return bool(os.environ.get("OPENROUTER_API_KEY")) and \
        calls_today() < MAX_CALLS_PER_DAY


def chat_json(prompt, temperature=0.8, timeout=60):
    """One OpenRouter chat completion, parsed as JSON. Each HTTP
    attempt counts toward the daily cap (retries included). Raises on
    any failure — the caller decides whether to retry or fall through.
    The model comes from OPENROUTER_MODEL (default "openrouter/free",
    the router over the free models, so a retired model name never
    breaks the call)."""
    if not os.environ.get("OPENROUTER_API_KEY"):
        raise RuntimeError("OPENROUTER_API_KEY is not set")
    if calls_today() >= MAX_CALLS_PER_DAY:
        raise RuntimeError(
            f"openrouter daily cap reached ({MAX_CALLS_PER_DAY} calls)")
    import requests
    model = os.environ.get("OPENROUTER_MODEL") or "openrouter/free"
    _save_counter(calls_today() + 1)
    r = requests.post(API,
                      headers={"Authorization":
                               f"Bearer {os.environ['OPENROUTER_API_KEY']}"},
                      json={"model": model,
                            "messages": [{"role": "user", "content": prompt}],
                            "temperature": temperature},
                      timeout=timeout)
    r.raise_for_status()
    text = r.json()["choices"][0]["message"]["content"]
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                  flags=re.M).strip()
    return json.loads(text)
