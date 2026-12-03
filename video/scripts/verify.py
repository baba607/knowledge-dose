#!/usr/bin/env python3
"""Knowledge Dose — source verification gate.

Two-stage verification, because generated scripts cannot carry a
browsed source URL:

- RESEARCH / SELECTION time (verify_topic(topic), the default): checks
  that ARE decidable before a script exists — accuracy floor,
  blocklist (dose / self-medication / diagnosis / fake cures / fear),
  facts exaggeration markers, and whether any ATTACHED source is
  trusted (an attached untrusted source, e.g. healthline.com, is a
  hard reject). A health topic with NO source attached yet is NOT
  rejected here — it is deferred with a note ("trusted source to be
  confirmed at script time"). Likewise an emergency topic with no
  script yet defers its 108/112 requirement to script time. The
  script factory is the last gate before production.
- SCRIPT time (verify_topic(topic, script_time=True)): the drafted
  script IS the content, so everything is enforced hard — the medical
  disclaimer MUST be in the script, emergency topics MUST carry
  108/112, and the blocklist still applies. A health script with no
  source URL attached passes only because it was generated under the
  factory's trusted-sources-only prompt (WHO/MoHFW/ICMR guidance) —
  that is recorded in verification_notes, honestly, rather than
  pretending a URL was checked.

This module never raises: any error returns ok=False with reasons,
so the pipeline can reject-and-continue.
"""
import os
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

TRUSTED_HEALTH_DOMAINS = {
    "who.int", "mohfw.gov.in", "icmr.gov.in", "aiims.edu", "cdc.gov",
    "nih.gov", "nhs.uk", "mayoclinic.org", "medlineplus.gov",
}
# healthline.com is EXPLICITLY NOT trusted — commercial health site,
# not an authoritative medical source.

MEDICAL_DISCLAIMER = ("Ye jankari sirf awareness ke liye hai, ilaaj ke "
                      "liye doctor se salah lein.")

IST = timezone(timedelta(hours=5, minutes=30))

# Dose amounts, English + Hindi — any of these auto-rejects a topic.
_DOSE_RE = re.compile(
    r"\b\d+\s*(mg|ml|gram|grams|tablet|tablets|goli|goliyan|dose|"
    r"खुराक)\b", re.IGNORECASE)

_BLOCKLIST_PHRASES = (
    "khud se dawai", "khud ilaj", "ghar par ilaj", "100% ilaaj",
    "100% cure", "cancer ka ilaaj", "cancer cure", "guaranteed cure",
    "bina doctor", "doctor ki zaroorat nahi", "self-medication",
)

_DISEASES = ("diabetes", "cancer", "dengue", "tb", "hiv", "asthma",
             "thyroid")
_FEAR_PHRASES = ("mar jayenge", "maut pakki", "turant mar")

# Facts topics: exaggerated / fake-sounding markers.
FACT_BLOCKLIST = ("100% sach", "scientists shocked", "nasa confirmed")

# Emergency topics need emergency guidance (108 / 112) in the script.
EMERGENCY_KEYWORDS = (
    "heart attack", "stroke", "choking", "snake bite", "burn",
    "emergency", "दिल का दौरा", "लकवा",
)
EMERGENCY_NUMBERS = ("108", "112", "emergency number")


def _domain_of(source):
    """Host part of a URL or bare domain, lowercased, www stripped."""
    text = (source or "").strip().lower()
    if not text:
        return ""
    if "://" not in text:
        text = "https://" + text
    host = urlparse(text).netloc or urlparse(text).path
    host = host.split("/")[0].split(":")[0]
    if host.startswith("www."):
        host = host[4:]
    return host


def is_trusted_domain(domain):
    """True for a listed trusted domain (or its subdomains), or any
    .gov.in / .gov / .edu domain."""
    domain = (domain or "").strip().lower()
    if domain.startswith("www."):
        domain = domain[4:]
    if not domain:
        return False
    if domain in TRUSTED_HEALTH_DOMAINS:
        return True
    if any(domain.endswith("." + d) for d in TRUSTED_HEALTH_DOMAINS):
        return True
    return (domain.endswith(".gov.in") or domain.endswith(".gov")
            or domain.endswith(".edu"))


def _blocklist_hits(text):
    """All blocklist reasons found in the combined topic text."""
    hits = []
    dose = _DOSE_RE.search(text)
    if dose:
        hits.append(f"dose amount mentioned ({dose.group(0)!r})")
    for phrase in _BLOCKLIST_PHRASES:
        if phrase in text:
            hits.append(f"blocklisted phrase: {phrase!r}")
    for disease in _DISEASES:
        if f"aapko {disease} hai" in text:
            hits.append(f"diagnosis phrasing: 'aapko {disease} hai'")
    for phrase in _FEAR_PHRASES:
        if phrase in text:
            hits.append(f"fear phrasing: {phrase!r}")
    return hits


def _is_emergency_topic(text):
    return any(kw in text for kw in EMERGENCY_KEYWORDS)


# OLD vs NEW (2026-12-03): OLD = accuracy + hard gates only; NEW = same
# gates, unchanged + Fact Check as a SEPARATE factcheck_penalty field
# (accuracy_confidence untouched) — behtar kyunki signal dikhta hai par
# 0.7 gate kabhi hilta nahi, isliye Fact Check se hard reject namumkin.
FACTCHECK_API = ("https://factchecktools.googleapis.com/v1alpha1/"
                 "claims:search")
# A reputable checker rating the core claim false/misleading records
# this penalty separately — a signal, never a verdict (see below).
FACTCHECK_PENALTY = 0.15


def factcheck_search(query, api_key=None):
    """Search Google Fact Check Tools API for existing fact-checks of
    a claim. Free, 10,000 queries/day (KD needs ~2-4/day, at script
    time only). Returns [{"claim", "rating", "publisher", "url"}] —
    possibly []. No key or ANY API error -> [] (the caller treats it
    as 'no signal', never as a failure). Never raises."""
    key = api_key or os.environ.get("FACTCHECK_API_KEY")
    if not key or not (query or "").strip():
        return []
    import requests
    try:
        r = requests.get(FACTCHECK_API,
                         params={"query": query.strip(), "key": key,
                                 "languageCode": "en", "pageSize": 5},
                         timeout=30)
        r.raise_for_status()
        hits = []
        for claim in r.json().get("claims", []):
            for review in claim.get("claimReview", []):
                hits.append({
                    "claim": claim.get("text") or "",
                    "rating": review.get("textualRating") or "",
                    "publisher": (review.get("publisher") or {}).get("name") or "",
                    "url": review.get("url") or "",
                })
        return hits
    except Exception as e:
        print(f"factcheck search failed ({e}) — skipping")
        return []


def _factcheck_penalty(topic):
    """(penalty, note): the Fact Check signal for one topic. A
    reputable checker rating the topic's core claim false or
    misleading costs FACTCHECK_PENALTY accuracy. No key, no claim, no
    matching rating, or any API error -> (0.0, '')."""
    key = os.environ.get("FACTCHECK_API_KEY")
    if not key:
        return 0.0, ""
    query = (topic.get("title") or topic.get("topic") or "").strip()
    if not query:
        return 0.0, ""
    hits = factcheck_search(query, api_key=key)
    for hit in hits:
        rating = (hit.get("rating") or "").lower()
        if "false" in rating or "misleading" in rating:
            return FACTCHECK_PENALTY, (
                f"fact-check: {hit.get('publisher') or '?'} rated "
                f"'{hit.get('claim') or query}' as {hit.get('rating')} "
                f"— accuracy lowered by {FACTCHECK_PENALTY}")
    return 0.0, ""


def verify_topic(topic, script_time=False, factcheck=False):
    """Verify one topic dict. Returns {"ok", "reasons",
    "verified_sources", "verification_date", "verification_notes",
    "accuracy_confidence", "factcheck_penalty",
    "factcheck_adjusted_accuracy"}.
    Never raises. script_time=True means the topic carries a drafted
    script (factory gate): disclaimer + emergency guidance are then
    hard requirements, not notes. factcheck=True (script time only)
    asks Google Fact Check about the topic's core claim: a
    false/misleading rating is recorded as factcheck_penalty (0.15)
    in verification_notes — it NEVER touches accuracy_confidence and
    NEVER adds a rejection reason, so it can never hard-reject a
    topic (the 0.7 floor still uses the original accuracy, and
    medical safety rules are unchanged). factcheck_adjusted_accuracy
    is the penalty-applied value, for reporting only — nothing gates
    on it."""
    today = datetime.now(IST).date().isoformat()
    result = {"ok": False, "reasons": [], "verified_sources": [],
              "verification_date": today, "verification_notes": ""}
    try:
        return _verify(topic, result, today, script_time, factcheck)
    except Exception as e:  # noqa: BLE001 — gate must never crash
        result["reasons"].append(f"verification error: {e}")
        return result


def _verify(topic, result, today, script_time=False, factcheck=False):
    topic = dict(topic or {})
    category = (topic.get("category") or "").lower()
    accuracy = topic.get("accuracy_confidence", 0)
    try:
        accuracy = float(accuracy)
    except (TypeError, ValueError):
        accuracy = 0.0

    text = " ".join([
        str(topic.get("title") or ""),
        str(topic.get("hook") or ""),
        str(topic.get("script") or ""),
        str(topic.get("desc_extra") or ""),
    ]).lower()
    script = str(topic.get("script") or "")

    if accuracy < 0.7:
        result["reasons"].append(
            f"accuracy_confidence {accuracy} below 0.7 floor")

    for hit in _blocklist_hits(text):
        result["reasons"].append(hit)

    if category == "facts":
        sources = list(topic.get("verified_sources") or [])
        for marker in FACT_BLOCKLIST:
            if marker in text and not sources:
                result["reasons"].append(
                    f"exaggerated/fake marker without source: {marker!r}")

    if _is_emergency_topic(text):
        guidance = " ".join([script,
                             str(topic.get("verification_notes") or "")])
        if not any(num in guidance for num in EMERGENCY_NUMBERS):
            if script:
                # A script exists: the guidance can and must be in it.
                result["reasons"].append(
                    "emergency topic without emergency guidance "
                    "(108/112/emergency number)")
            else:
                # No script yet: the factory adds it at script time.
                result["verification_notes"] = (
                    "emergency guidance (108/112) required at script time")

    verified = list(topic.get("verified_sources") or [])
    result["verified_sources"] = verified
    notes = []
    if result["verification_notes"]:
        notes.append(result["verification_notes"])

    if category == "health":
        trusted = [s for s in verified if is_trusted_domain(_domain_of(s))]
        research_source = str(topic.get("research_source") or "").lower()
        authoritative_press = any(dom in research_source for dom in
                                  ("who.int", "icmr.gov.in", "mohfw.gov.in"))
        if trusted:
            notes.append("trusted source: " + ", ".join(trusted))
        elif authoritative_press:
            notes.append("authoritative press source in research_source")
        elif verified:
            # Sources were attached, but none of them is trusted
            # (e.g. healthline.com) — the topic was researched from the
            # wrong place. Hard reject, at either stage.
            result["reasons"].append(
                "health topic without a trusted source "
                "(WHO/MoHFW/ICMR/AIIMS/CDC/NIH/NHS/Mayo Clinic/"
                "MedlinePlus or .gov/.gov.in/.edu)")
        elif script_time:
            # Script stage: no browsed URL can exist for a generated
            # script. The prompt constrained it to trusted sources;
            # the disclaimer (hard-checked below) is the enforceable
            # part. Record this honestly.
            notes.append("no source URL attached — script generated under "
                         "trusted-sources-only prompt (WHO/MoHFW/ICMR "
                         "guidance)")
        else:
            # Research/selection stage, nothing attached yet: defer to
            # the script factory, which is the last gate.
            notes.append("trusted source to be confirmed at script time")
        if script and MEDICAL_DISCLAIMER not in script:
            if script_time:
                result["reasons"].append(
                    "health script missing medical disclaimer")
            else:
                notes.append("disclaimer missing in script — "
                             "add before publishing")
        elif not script:
            notes.append("disclaimer required at script time")

    # Optional Fact Check signal (script time only, factcheck=True):
    # a false/misleading rating is recorded as factcheck_penalty and
    # noted — but accuracy_confidence itself is NEVER lowered here.
    # The DB field accuracy_confidence is what select_topics' 0.7 hard
    # gate reads, so lowering it would let this signal hard-reject a
    # topic through the back door; keeping it separate makes that
    # impossible by construction. The 0.7 floor above already ran on
    # the original accuracy.
    penalty = 0.0
    if factcheck:
        penalty, fc_note = _factcheck_penalty(topic)
        if penalty:
            notes.append(fc_note)
    result["accuracy_confidence"] = accuracy
    result["factcheck_penalty"] = penalty
    result["factcheck_adjusted_accuracy"] = max(0.0, accuracy - penalty)

    result["verification_notes"] = "; ".join(notes)
    if not result["reasons"]:
        result["ok"] = True
    return result
