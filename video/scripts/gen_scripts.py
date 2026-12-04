#!/usr/bin/env python3
"""Daily script DRAFTS by Gemini — raw material for Muse's review.

Picks the next script-less topics (2 morning + 2 evening, in bank order)
and asks Gemini for a narration draft each, saved to drafts.json.
Drafts are NEVER published directly: Muse reviews, fact-checks and
improves every draft before it enters topics.json (channel quality
gate). This script only guarantees the raw material keeps flowing so
the bank never runs dry.
"""
import datetime as dt
import json
import os
import re
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
API = "https://generativelanguage.googleapis.com/v1beta/models"
PER_SLOT = 2

# Controlled retries for transient AI failures (429/500/502/503/504).
# 2026-12-01: the research run lost BOTH drafts to a Gemini 503
# ("model is overloaded") because each model was tried exactly once.
# Retry the SAME model with exponential backoff, honoring Retry-After
# when the API gives one; then move to the next model. Permanent
# errors (400/401/403/404, bad JSON, missing fields) fail fast —
# waiting never helps them.
RETRYABLE_STATUS = (429, 500, 502, 503, 504)
MAX_ATTEMPTS_PER_MODEL = 3
RETRY_BASE_WAIT = 10.0    # seconds; doubled after each failed attempt
RETRY_MAX_WAIT = 120.0    # cap on any single wait
REQUEST_TIMEOUT = 60      # seconds per attempt (was 90)
# Per-topic wall-clock budget for ALL retries (both providers): one
# overloaded provider must not eat the whole draft step. 2 topics at
# ~3 min each keeps the draft step under ~8 minutes worst case
# (a single in-flight request may run up to one timeout past it).
TOPIC_RETRY_BUDGET = 180.0


def _retry_after_seconds(exc):
    """Seconds the API asks us to wait, or None. Checks the Retry-After
    header first, then a retry_after / retryDelay field in the JSON
    error body (Gemini 503s carry retryDelay in error.details)."""
    resp = getattr(exc, "response", None)
    if resp is None:
        return None
    try:
        ra = resp.headers.get("Retry-After")
        if ra:
            return float(ra)
    except Exception:
        pass
    try:
        body = resp.json()
    except Exception:
        return None
    try:
        err = (body or {}).get("error") or {}
        for key in ("retry_after", "retryAfter"):
            if key in err:
                return float(err[key])
        for d in err.get("details") or []:
            if isinstance(d, dict) and "retryDelay" in d:
                return float(str(d["retryDelay"]).rstrip("s"))
    except Exception:
        pass
    return None


def _call_with_retries(provider, model, do_call, deadline=None):
    """Run do_call() until it returns, retrying transient HTTP
    429/500/502/503/504 with exponential backoff. Raises the last
    exception after MAX_ATTEMPTS_PER_MODEL tries, or when the
    per-topic deadline passes. Every retry + wait is printed; the
    final failure is printed by the caller (one line per model)."""
    last = None
    wait = RETRY_BASE_WAIT
    for attempt in range(1, MAX_ATTEMPTS_PER_MODEL + 1):
        try:
            return do_call()
        except Exception as e:
            last = e
            resp = getattr(e, "response", None)
            status = getattr(resp, "status_code", None)
            if status not in RETRYABLE_STATUS:
                raise
            if attempt >= MAX_ATTEMPTS_PER_MODEL:
                raise
            if deadline is not None and time.monotonic() >= deadline:
                print(f"gen_scripts: {provider} model {model}: per-topic "
                      f"retry budget used up — giving up on this model")
                raise
            ra = _retry_after_seconds(e)
            sleep = (min(ra, RETRY_MAX_WAIT) if ra is not None
                     else min(wait, RETRY_MAX_WAIT))
            wait = min(wait * 2, RETRY_MAX_WAIT)
            if deadline is not None:
                sleep = min(sleep, max(0.0, deadline - time.monotonic()))
                if sleep <= 0:
                    print(f"gen_scripts: {provider} model {model}: "
                          f"per-topic retry budget used up — giving up")
                    raise
            print(f"gen_scripts: {provider} model {model} attempt "
                  f"{attempt}/{MAX_ATTEMPTS_PER_MODEL} failed "
                  f"(HTTP {status}) — retrying in {sleep:.0f}s")
            time.sleep(sleep)
    raise last

# Model names ROT: providers retire models without asking (2026-11-03:
# gemini-2.0-flash AND llama-3.3-70b-versatile both started returning
# 404 the same week, and every draft silently failed). So never depend
# on one name — try the current model first, then the fallbacks; an env
# override, when set, is tried before all of them. Retired names were
# REMOVED 2026-11-04 (a dead last model hides the live models' real
# errors in the log), and every model's failure is printed by name.
# 2026-11-10 rot: Google retired the whole gemini-2.5 family for newer
# keys (404 "no longer available to new users" — Google's own error names
# gemini-3.8-flash, and gemini-3.6-flash is verified on this same
# generateContent call). Groq retired llama-3.1-8b-instant (404);
# openai/gpt-oss-20b is its named replacement. Groq calls no longer send
# response_format either: gpt-oss models reject it (400) — the prompts
# demand JSON and replies are fence-stripped before parsing.
GEMINI_MODELS = [m for m in dict.fromkeys([
    os.environ.get("GEMINI_MODEL"),
    "gemini-3.6-flash", "gemini-3.8-flash",
    "gemini-flash-latest", "gemini-3.5-flash-lite",
]) if m]
GROQ_MODELS = [m for m in dict.fromkeys([
    os.environ.get("GROQ_MODEL"),
    "openai/gpt-oss-120b", "openai/gpt-oss-20b",
]) if m]


def _gemini_json(prompt, deadline=None):
    import requests
    last = None
    for model in GEMINI_MODELS:
        def do_call(m=model):
            r = requests.post(f"{API}/{m}:generateContent",
                              params={"key": os.environ["GEMINI_API_KEY"]},
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {
                                        "temperature": 0.8,
                                        "responseMimeType": "application/json"}},
                              timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                          flags=re.M).strip()
            return json.loads(text)
        try:
            return _call_with_retries("gemini", model, do_call, deadline)
        except Exception as e:
            resp = getattr(e, "response", None)
            print(f"gen_scripts: gemini model {model} failed: {e}",
                  (resp.text[:200] if resp is not None else ""))
            last = e
    raise last


def _groq_json(prompt, deadline=None):
    import requests
    last = None
    for model in GROQ_MODELS:
        def do_call(m=model):
            r = requests.post("https://api.groq.com/openai/v1/chat/completions",
                              headers={"Authorization":
                                       f"Bearer {os.environ['GROQ_API_KEY']}"},
                              json={"model": m,
                                    "messages": [{"role": "user",
                                                  "content": prompt}],
                                    "temperature": 0.8},
                              timeout=REQUEST_TIMEOUT)
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                          flags=re.M).strip()
            return json.loads(text)
        try:
            return _call_with_retries("groq", model, do_call, deadline)
        except Exception as e:
            resp = getattr(e, "response", None)
            print(f"gen_scripts: groq model {model} failed: {e}",
                  (resp.text[:200] if resp is not None else ""))
            last = e
    raise last


def _openrouter_json(prompt, deadline=None):
    """OpenRouter free models — third brain, after Gemini and Groq.
    The model is OPENROUTER_MODEL (default "openrouter/free", the
    router over the free models). Retries use the same controlled loop
    as Groq; the daily cap (20 calls) lives in openrouter.py."""
    import openrouter
    try:
        return _call_with_retries(
            "openrouter", os.environ.get("OPENROUTER_MODEL")
            or "openrouter/free",
            lambda: openrouter.chat_json(prompt), deadline)
    except Exception as e:
        resp = getattr(e, "response", None)
        print(f"gen_scripts: openrouter failed: {e}",
              (resp.text[:200] if resp is not None else ""))
        raise


def _draft_json(prompt):
    """Gemini first, Groq as backup, OpenRouter (free) as third —
    whichever answers, wins. One per-topic retry budget covers all
    providers: a 503 storm on Gemini must not leave the others
    untried, and vice versa. Never called when Gemini succeeds.
    OLD vs NEW (2026-12-03): OLD = Gemini -> Groq, then deterministic
    fallback; NEW = same order + OpenRouter free models as third
    fallback (Gemini primary untouched) — behtar kyunki Gemini down
    hone par bhi free model se draft banta hai, fallback script nahi."""
    deadline = time.monotonic() + TOPIC_RETRY_BUDGET
    errors = []
    if os.environ.get("GEMINI_API_KEY"):
        try:
            return _gemini_json(prompt, deadline)
        except Exception as e:
            errors.append(f"gemini: {e}")
    if os.environ.get("GROQ_API_KEY"):
        try:
            return _groq_json(prompt, deadline)
        except Exception as e:
            errors.append(f"groq: {e}")
    if os.environ.get("OPENROUTER_API_KEY"):
        try:
            return _openrouter_json(prompt, deadline)
        except Exception as e:
            errors.append(f"openrouter: {e}")
    raise RuntimeError("; ".join(errors) or "no AI key set")


HOOK_HINT = (
    "\nHOOK SUDHAAR (lazmi): pehli line ko aur mazboot banao — ek "
    "sawal (क्या/कैसे/क्यों) ya ek pakka number se shuru karo, ek hi "
    "idea rakho, aur title ka wada pehli line me saaf dikhao.")


def _score_hook_and_maybe_redraft(topic, next_title, category, safety,
                                  raw):
    """Score the draft's hook (hook_score.py); if below threshold, try
    ONE redraft with a hook-focused hint and keep the better hook.
    Returns (raw, hook_info, redrafted). Never raises — any failure
    keeps the first draft. Advisory only: a low score never blocks
    the draft from being verified/published."""
    import hook_score
    def _info(r):
        return hook_score.score_hook(
            str(r.get("hook") or ""),
            script=str(r.get("script") or ""),
            title=topic.get("title") or "")
    try:
        info = _info(raw)
    except Exception as e:
        print(f"hook score skipped ({e})")
        return raw, {"score": 0, "formula": "none"}, False
    print(f"hook score: {topic['id']} {info['score']}/10 "
          f"({info['formula']})")
    if info["score"] >= hook_score.HOOK_REGEN_THRESHOLD:
        return raw, info, False
    try:
        raw2 = _draft_json(_prompt(topic, next_title, category=category,
                                   safety=safety) + HOOK_HINT)
        script2 = str(raw2.get("script") or "").strip()
        hook2 = str(raw2.get("hook") or "").strip()
        if not (600 <= len(script2) <= 1250) or len(hook2) < 10:
            print(f"hook redraft rejected (bad shape): {topic['id']}")
            return raw, info, False
        info2 = _info(raw2)
        print(f"hook redraft: {topic['id']} {info2['score']}/10 "
              f"({info2['formula']})")
        if info2["score"] > info["score"]:
            return raw2, info2, True
        return raw, info, False
    except Exception as e:
        print(f"hook redraft failed ({e}) — keeping first draft")
        return raw, info, False


def _qc(script, hook):
    """Groq's independent quality pre-check of a draft: is the story
    complete, clean, interesting? Best-effort — returns None when Groq
    is unavailable. Muse's morning review stays the final gate; this
    score just tells the reviewer where to look first."""
    if not os.environ.get("GROQ_API_KEY"):
        return None
    prompt = f"""Tum ek sakht Hindi video-script reviewer ho. Neeche ek 60-90 second ki Shorts narration script ka draft hai. Use jaancho: (1) kahani PURI hai ya adhuri kat gayi hai? (2) koi spasht gadbadi, dohraav ya ajeeb jumla? (3) shuruaat rokne wali hai aur ant me agli video ki jhalak hai? (4) sunne me interesting hai?

Hook: {hook}
Script: {script}

SIRF ek JSON object do: {{"score": 1-10 ka number, "complete": true/false, "issues": ["chhoti chhoti samasyayein, agar hon"]}}"""
    raw = _groq_json(prompt)
    score = int(raw.get("score") or 0)
    issues = [str(i)[:120] for i in (raw.get("issues") or [])][:5]
    return {"by": "groq", "score": max(1, min(10, score)),
            "complete": bool(raw.get("complete")), "issues": issues}


def _prompt(topic, next_title, category=None, safety=None):
    slot_hi = "सुबह का ज्ञान (सुबह)" if topic["slot"] == "morning" else "रहस्य ज्ञान (शाम)"
    when = "कल सुबह" if topic["slot"] == "morning" else "कल शाम"
    safety_block = ""
    if category == "health":
        try:
            from verify import MEDICAL_DISCLAIMER
        except Exception:
            MEDICAL_DISCLAIMER = ("Ye jankari sirf awareness ke liye hai, "
                                  "ilaaj ke liye doctor se salah lein.")
        safety_block = f"""
SWASTHYA SURAKSHA (lazmi — is video par sakht niyam):
- Sirf WHO / MoHFW / ICMR / AIIMS jaisi trusted sources ke pakke facts likho. Koi dawa ka dose, khud se ilaaj, diagnosis, khatarnak combination ya "100% ilaaj" wala dawa bilkul nahi.
- Dar se nahi, awareness se likho. Emergency wali baat ho to 108/112 number zaroor do.
- Script ke ant me, CTA se pehle, ye disclaimer lazmi jodo: "{MEDICAL_DISCLAIMER}\""""
    elif category == "facts":
        safety_block = """
TATHYA NIYAM (lazmi): koi fake, badha-chadha kar ya bina verify wala tathya nahi. Jo pakka na ho use "kaha jata hai" / "mana jata hai" kaho. Koi date, sankhya ya naam andaze se bilkul mat banao."""
    if safety:
        safety_block += f"\nVerification notes (inhe dhyan me rakho): {safety}"
    return f"""Tum Hindi channel "Knowledge Dose" ke liye ek Shorts video ki narration script ka DRAFT likh rahe ho. Series: {slot_hi}.
Video ka vishay (title): {topic['title']}
Jagah/vishay ki search query (andaz ke liye): {topic['image_query']}
{safety_block}

SIRF ek JSON object do: {{"hook": "...", "desc_extra": "...", "script": "...", "stock_query": "..."}}

SCRIPT KE NIYAM (lazmi):
- script: Devanagari Hindi me 820-1000 characters ki boli jaane wali narration. SAKHT NIYAM: script ke andar English shabd SIRF Devanagari me likho (यूट्यूब, सब्सक्राइब, इंस्टाग्राम, फ़ेसबुक, फ़ॉलो, कमेंट, चैनल) - Latin (a-z) akshar script me kahin nahi aane chahiye, warna Hindi awaaz unhe galat padhti hai. (stock_query alag field hai, woh English me hi rahega.) Pehli line hook wali ho — wahi "hook" field me bhi do (ek chhoti si line jo 3 second me sunne wale ko rok de, "..." se shuru ho sakti hai jaise "एक गाँव... जहाँ...").
- Lehja: katha-vachak jaisa, aasan shabdon me, har 2-3 line me nayi baat ya mod — bore hone ki jagah na ho.
- IMAANDARI SABSE UPAR: sirf pakke, mashhoor tathya hi likho. Jo baat pakki na ho use "kaha jata hai" / "mana jata hai" karke likho. Kinwadanti ko kinwadanti hi kaho, use sach mat banao. Koi date, sankhya ya naam andaze se bilkul mat banao — shak ho to woh detail chhod do.
- CTA (har script me lazmi): ant me, tease wali line se PEHLE, ek natural si appeal ho — pehle usi kahani ke rahasya par ek chhota sa sawal jiska jawab sunne wala comment me dena chahe (jaise "aapko kya lagta hai — ye sach hai ya kinwadanti? comment me bataiye"), phir ek pyari si line me YouTube par subscribe aur Instagram/Facebook par follow karne ki appeal. Lafz kahani ke hisaab se badalte raho — har video me ek-si ghisi-piti line bilkul nahi, aur kahani ke beech me CTA mat ghusedo.
- Ant ki aakhri line me agli video ka tease ho: "{when} — {next_title}" ki tarz par ek chhoti si jhalak.
- desc_extra: ek line me video ka saar (caption ke liye).
- stock_query: 2-4 angrezi shabdon me stock video ki khoj — sirf MAHAUL ke liye (jaise pahad, kohra, mandir ki ghanti, udte pakshi); asli jagah ka naam mat do, mahaul do."""


def _next_title(topics, topic):
    same = [t for t in topics if t["slot"] == topic["slot"]]
    i = same.index(topic)
    nxt = same[(i + 1) % len(same)]
    return nxt["title"].split("|")[0].strip()


def _draft_for_queue():
    """Autonomous-cycle path (research job): draft scripts for the 2
    topics in queue.json that do not have one yet. Scripts go through
    verify.py before they are accepted; a rejected script marks the
    topic rejected (the daily run then falls back to the evergreen
    bank for that slot — never a bad script). Returns (made, needed).
    Drafts are ALSO appended to drafts.json for the record."""
    import topic_db as _tdb
    queue = json.load(open(os.path.join(ROOT, "queue.json"),
                           encoding="utf-8"))
    db = _tdb.TopicDB(os.path.join(ROOT, "topics_db.json"))
    try:
        drafts = json.load(open(os.path.join(ROOT, "drafts.json"),
                                encoding="utf-8"))
    except Exception:
        drafts = {"drafts": []}
    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    made = needed = 0
    for key in ("video1", "video2"):
        entry = queue.get(key) or {}
        tid = entry.get("topic_id")
        if not tid:
            print(f"queue draft: no {key} entry — skipping")
            continue
        rec = db.get(tid)
        if rec is None:
            print(f"queue draft: {tid} not in topics_db.json — skipping")
            continue
        if (rec.get("script") or "").strip():
            print(f"queue draft: script already ready: {tid}")
            continue
        needed += 1
        slot = "morning" if key == "video1" else "evening"
        other_key = "video2" if key == "video1" else "video1"
        other = db.get((queue.get(other_key) or {}).get("topic_id") or "")
        next_title = ((other or {}).get("title") or "kal ki video")
        topic = {"id": tid,
                 "title": rec.get("title") or rec.get("topic", ""),
                 "slot": slot,
                 "image_query": rec.get("image_query", "")}
        try:
            raw = _draft_json(_prompt(
                topic, next_title, category=entry.get("category"),
                safety=rec.get("verification_notes", "")))
            script = str(raw.get("script") or "").strip()
            hook = str(raw.get("hook") or "").strip()
            desc = str(raw.get("desc_extra") or "").strip()
            if not (600 <= len(script) <= 1250) or len(hook) < 10:
                print(f"queue draft rejected (bad shape): {tid} "
                      f"script={len(script)} chars")
                continue
            # Hook scoring (advisory only): low score -> ONE redraft
            # with a hook hint, best of the two kept. Never blocks.
            raw, hook_info, _redrafted = _score_hook_and_maybe_redraft(
                topic, next_title, category=entry.get("category"),
                safety=rec.get("verification_notes", ""), raw=raw)
            script = str(raw.get("script") or "").strip()
            hook = str(raw.get("hook") or "").strip()
            desc = str(raw.get("desc_extra") or "").strip()
            stock = str(raw.get("stock_query") or "").strip()[:60]
            # Health scripts MUST carry the disclaimer. The prompt asks
            # for it; if Gemini omitted it, append the exact string
            # rather than rejecting a good script for a missing line.
            if (entry.get("category") or "").lower() == "health":
                try:
                    import verify as _v_disc
                    disclaimer = _v_disc.MEDICAL_DISCLAIMER
                except Exception:
                    disclaimer = ("Ye jankari sirf awareness ke liye hai, "
                                  "ilaaj ke liye doctor se salah lein.")
                if disclaimer not in script:
                    script = script.rstrip() + "\n" + disclaimer
            probe = dict(rec)
            probe.update({"script": script, "hook": hook,
                          "desc_extra": desc})
            try:
                import verify as _verify
                # Script-time gate: disclaimer + emergency guidance are
                # hard requirements here; a health script with no source
                # URL passes only under the trusted-sources-only prompt
                # (recorded honestly in verification_notes). factcheck
                # adds the Google Fact Check signal (free, ~2 calls per
                # research run): a false/misleading rating is recorded
                # as factcheck_penalty (0.15) in verification_notes —
                # accuracy_confidence stays the ORIGINAL value (the
                # 0.7 hard gate reads it), so the signal can never
                # hard-reject a topic, now or on any re-selection.
                res = _verify.verify_topic(probe, script_time=True,
                                           factcheck=True)
                if not res.get("ok"):
                    db.record_rejection(
                        dict(rec), "; ".join(res.get("reasons") or []))
                    print(f"queue draft REJECTED by verify: {tid}: "
                          f"{res.get('reasons')}")
                    continue
                verify_fields = {
                    "verified_sources": res.get("verified_sources", []),
                    "verification_date": res.get("verification_date"),
                    "verification_notes": res.get("verification_notes", ""),
                    # ORIGINAL accuracy (verify no longer lowers it);
                    # the Fact Check signal lives in its own field.
                    "accuracy_confidence": res.get(
                        "accuracy_confidence",
                        rec.get("accuracy_confidence")),
                    "factcheck_penalty": res.get("factcheck_penalty", 0.0),
                }
            except ImportError:
                print("verify module missing — script kept without QC")
                verify_fields = {}
            new_status = ("SCRIPTED" if rec.get("status")
                          == "APPROVED_BY_AI_QC" else rec.get("status"))
            db.mark(tid, new_status, script=script, hook=hook,
                    desc_extra=desc, stock_query=stock or rec.get("stock_query", ""),
                    script_status="ready",
                    hook_score=hook_info.get("score", 0),
                    hook_formula=hook_info.get("formula", "none"),
                    **verify_fields)
            drafts["drafts"].append({
                "id": tid, "hook": hook, "desc_extra": desc,
                "script": script, "stock_query": stock,
                "hook_score": hook_info.get("score", 0),
                "hook_formula": hook_info.get("formula", "none"),
                "drafted_at": dt.datetime.now(ist).isoformat(timespec="seconds"),
                "from_queue": queue.get("date"),
            })
            made += 1
            print(f"queue drafted: {tid} ({len(script)} chars)")
        except Exception as e:
            print(f"queue draft failed for {tid}: {e}")
    db.save()
    with open(os.path.join(ROOT, "drafts.json"), "w", encoding="utf-8") as f:
        json.dump(drafts, f, ensure_ascii=False, indent=1)
    print(f"queue drafts: {made} made, {needed} needed")
    return made, needed


def main():
    if not (os.environ.get("GEMINI_API_KEY")
            or os.environ.get("GROQ_API_KEY")
            or os.environ.get("OPENROUTER_API_KEY")):
        print("ERROR: neither GEMINI_API_KEY nor GROQ_API_KEY nor "
              "OPENROUTER_API_KEY is set")
        return 1
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--from-queue", action="store_true",
                    help="draft scripts for the 2 topics in queue.json "
                    "(autonomous cycle) instead of the topics.json bank")
    args = ap.parse_args()
    if args.from_queue:
        made, needed = _draft_for_queue()
        if needed and not made:
            print("ERROR: queue topics needed scripts and 0 were made — "
                  "all AI providers failed or verify rejected them.")
            return 1
        return 0
    topics_path = os.path.join(ROOT, "topics.json")
    drafts_path = os.path.join(ROOT, "drafts.json")
    topics = json.load(open(topics_path, encoding="utf-8"))["topics"]
    try:
        drafts = json.load(open(drafts_path, encoding="utf-8"))
    except Exception:
        drafts = {"drafts": []}
    drafted_ids = {d["id"] for d in drafts["drafts"]}

    picks = []
    for slot in ("morning", "evening"):
        n = 0
        for t in topics:
            if n >= PER_SLOT:
                break
            if t["slot"] == slot and not t.get("script") and t["id"] not in drafted_ids:
                picks.append(t)
                n += 1
    if not picks:
        print("no script-less topics left to draft — bank is full")
        return 0

    ist = dt.timezone(dt.timedelta(hours=5, minutes=30))
    made = 0
    for t in picks:
        try:
            raw = _draft_json(_prompt(t, _next_title(topics, t)))
            script = str(raw.get("script") or "").strip()
            hook = str(raw.get("hook") or "").strip()
            desc = str(raw.get("desc_extra") or "").strip()
            if not (600 <= len(script) <= 1250) or len(hook) < 10:
                print(f"draft rejected (bad shape): {t['id']} script={len(script)} chars")
                continue
            stock = str(raw.get("stock_query") or "").strip()[:60]
            # Hook scoring only (legacy bank path — no redraft here,
            # to keep LLM cost down; the queue path redrafts once).
            hook_info = {"score": 0, "formula": "none"}
            try:
                import hook_score
                hook_info = hook_score.score_hook(
                    hook, script=script, title=t["title"])
                print(f"hook score: {t['id']} {hook_info['score']}/10 "
                      f"({hook_info['formula']})")
            except Exception as e:
                print(f"hook score skipped for {t['id']}: {e}")
            entry = {
                "id": t["id"], "hook": hook, "desc_extra": desc,
                "script": script, "stock_query": stock,
                "hook_score": hook_info.get("score", 0),
                "hook_formula": hook_info.get("formula", "none"),
                "drafted_at": dt.datetime.now(ist).isoformat(timespec="seconds"),
            }
            try:
                qc = _qc(script, hook)
                if qc:
                    entry["qc"] = qc
                    print(f"qc: {t['id']} score {qc['score']}/10, "
                          f"complete={qc['complete']}, issues={qc['issues']}")
            except Exception as e:
                print(f"qc skipped for {t['id']}: {e}")
            drafts["drafts"].append(entry)
            made += 1
            print(f"drafted: {t['id']} ({len(script)} chars)")
        except Exception as e:
            print(f"draft failed for {t['id']}: {e}")

    with open(drafts_path, "w", encoding="utf-8") as f:
        json.dump(drafts, f, ensure_ascii=False, indent=1)
    print(f"drafts.json now holds {len(drafts['drafts'])} draft(s)")
    if not made:
        # Topics needed drafts and EVERY provider failed: go red so the
        # failure is seen, instead of a green run that drafted nothing
        # (silent failure — never again).
        print("ERROR: 0 drafts made although topics were waiting — "
              "all AI providers failed. See the lines above.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
