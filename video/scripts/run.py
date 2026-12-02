#!/usr/bin/env python3
"""Knowledge Dose — daily orchestrator (V2).

Flow per run:
  1. VAULT FIRST: any video built earlier but not fully published is
     retried — only on the platforms still missing it (duplicate-safe).
     A stuck queue blocks new builds for that slot, so videos never pile up.
  2. Otherwise pick the next script-ready topic, build the video, put it
     in the vault BEFORE publishing, then publish platform by platform,
     saving progress after every single platform.
  3. A topic is recorded as posted only when all active platforms have
     it. Threads counts as a platform only while its secrets are set
     (see threads_enabled) — without them the original three rule.

Design rules: nothing fails silently (any failure -> exit 1 -> red run);
a built video is never lost; the same script is never posted twice
(topic id + script fingerprint are both checked).

V2 additions: dynamic titles and rotating hashtag pools (per slot,
rotated daily); topic-bank-low warning so the monthly refresh is visible.
"""
import argparse
import datetime as dt
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import gen_meta
import gh_release
import make_video
import post_comment
import preflight
import publish_fb
import publish_ig
import publish_tg
import publish_threads
import publish_yt
import public_host
import vault

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PLATFORMS = ("facebook", "instagram", "youtube")
MAX_ATTEMPTS = 3  # failed runs before a pending video is quarantined
FB_UNPUBLISHED_SOURCE_TRIES = 6  # video_source_url polls after an
# unpublished upload — the video needs a few seconds of processing
# before its `source` field exists
FB_UNPUBLISHED_SOURCE_DELAY = 10  # seconds between those polls
THREADS_RUNTIME_OFF = False  # preflight fail ho to is run ke liye Threads band
YOUTUBE_RUNTIME_OFF = False  # preflight fail ho to is run ke liye YouTube band
YT_BACKLOG_CAP = 10  # ek run me zyada se zyada itni parked videos YouTube par chadhengi


def youtube_enabled():
    """YouTube tabhi sakriya platform hai jab is run ke preflight ne uska
    token zinda paya ho. Token mara ho to YouTube us run ke liye band —
    video baaki platforms par jati hai aur YouTube ke liye vault ke
    yt_backlog me park ho jati hai. Token wapas zinda hote hi backlog
    apne aap drain hota hai (drain_yt_backlog dekho)."""
    return not YOUTUBE_RUNTIME_OFF


def threads_enabled():
    """Threads tabhi platform banta hai jab uske dono secrets maujood
    hon. Secrets na hon to pipeline purani teen platforms par hi chalti
    hai — nayi cheez ki wajah se post kabhi nahi rukti."""
    if THREADS_RUNTIME_OFF:
        return False
    return bool(os.environ.get("THREADS_USER_ID")
                and os.environ.get("THREADS_ACCESS_TOKEN"))


def entry_platforms(entry):
    """Is entry ke sakriya platforms ki list. Threads on ho to purani
    pending entries me bhi uska khana ban jata hai (setdefault), taaki
    vault retry use bhi gin le; off ho to woh gin-ti me aata hi nahi."""
    plats = ["facebook", "instagram"]
    if youtube_enabled():
        plats.append("youtube")
    if threads_enabled():
        entry["platforms"].setdefault(
            "threads", {"status": "pending", "id": None, "error": None})
        plats.append("threads")
    return plats
YT_TAGS = ["Knowledge Dose", "Hindi Facts", "Gyaan", "Rahasya"]


def load(name):
    with open(os.path.join(ROOT, name), encoding="utf-8") as f:
        return json.load(f)


def save(name, obj):
    with open(os.path.join(ROOT, name), "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


def ist_now():
    return dt.datetime.now(dt.timezone(dt.timedelta(hours=5, minutes=30)))


def fingerprint(topic):
    return hashlib.sha256((topic.get("script") or "").encode("utf-8")).hexdigest()[:16]


def pick_topic(topics, posted_ids, done_fingerprints, slot):
    """Next script-ready topic for the slot, skipping anything already
    posted — by topic id OR by identical script under another id."""
    for t in topics["topics"]:
        if t["slot"] != slot or t["id"] in posted_ids:
            continue
        if not t.get("script"):
            continue
        if fingerprint(t) in done_fingerprints:
            print(f"skip (same script already posted): {t['id']}")
            continue
        return t
    return None


def script_ready_left(topics, posted_ids, slot):
    return sum(1 for t in topics["topics"]
               if t["slot"] == slot and t["id"] not in posted_ids and t.get("script"))


def _topic_words(topic):
    """Significant words of THIS story, in order of first appearance
    (title first, then hook): Devanagari words (3+ chars), Latin words
    (4+ chars) and ALL-CAPS acronyms (BP, AI, UPI). Function words and
    channel-generic words (hindi, facts, gyaan...) are dropped — they
    would make useless tags (#Ka, #Hindi). The fallback never invents
    hashtags/tags from a fixed list; two stories get different words."""
    text = f"{topic.get('title', '')} {topic.get('hook', '')}"
    words, seen = [], set()
    for w in re.findall(r"[\u0900-\u097F]{3,}|[A-Za-z]+", text):
        low = w.lower()
        if low in _TAG_STOP or low in seen:
            continue
        if re.fullmatch(r"[\u0900-\u097F]+", w):
            pass  # Devanagari, 3+ chars by the pattern
        elif w.isupper() and len(w) >= 2:
            pass  # acronym: BP, AI, UPI
        elif len(w) >= 4:
            pass
        else:
            continue
        seen.add(low)
        words.append(w)
    return words


# Hashtag/tag derivation stopwords — function words and generic filler
# that would make a useless hashtag (#Ka, #Hai, #Kya, #Hindi, #Facts).
_TAG_STOP = {
    "का", "की", "के", "से", "में", "पर", "को", "ने", "है", "हैं", "था", "थी",
    "और", "या", "क्या", "कैसे", "क्यों", "कब", "कहाँ", "कौन", "जो", "यह", "ये",
    "वह", "वो", "एक", "दो", "इस", "उस", "इसे", "उसे", "इसका", "इसकी",
    "नहीं", "नही", "भी", "तो", "ही", "अब", "जब", "तब", "फिर", "सब",
    "हिंदी", "हिन्दी", "हिन्द", "फैक्ट", "ज्ञान", "रहस्य", "वीडियो",
    "कोई", "होता", "होती", "होते", "होना", "कहते", "कहा", "जाता",
    "जाती", "रहा", "रही", "गया", "गई", "इसीलिए", "इसलिए", "बारे",
    "साथ", "बाद", "पहले", "अंदर", "बाहर", "ऊपर", "नीचे",
    # Roman Hinglish function words — hooks/titles are often Roman
    # ("nahi hota", "isiliye") while the stopwords above are Devanagari.
    "koi", "hota", "hoti", "hote", "hona", "kehte", "kaha", "jata",
    "jati", "raha", "rahi", "gaya", "gayi", "isiliye", "isliye",
    "baare", "saath", "baad", "pehle", "andar", "bahar", "upar",
    "neeche", "liye", "ka", "ki", "ke", "se", "mein", "me", "par",
    "ko", "ne", "hai", "hain", "tha", "thi", "aur", "ya", "kya",
    "kaise", "kyon", "kyun", "kab", "kahan", "kaun", "jo", "yeh",
    "ye", "woh", "wo", "ek", "do", "is", "us", "ise", "use", "iska",
    "iski", "nahi", "bhi", "toh", "to", "hi", "ab", "jab", "tab",
    "phir", "sab", "mai", "hum", "aap", "tum",
    "the", "and", "for", "with", "from", "this", "that", "your", "you",
    "are", "was", "were", "what", "when", "where", "which", "how",
    "hindi", "facts", "fact", "gyaan", "rahasya", "shorts", "short",
    "video", "knowledge", "dose",
}


def _topic_hashtags(topic, count=3):
    """2-3 hashtags from the story's own words (#Shahad, #HighBP...).
    Never a fixed paste: two different stories get different tags."""
    return ["#" + w for w in _topic_words(topic)[:count]]


def _starts_generic(text):
    """True when the text opens with a generic question/opener word
    instead of the story's key phrase ('क्या आप जानते हैं...' puts the
    keyword late — the other title shape is better then)."""
    words = re.findall(r"[\u0900-\u097F]{3,}|[A-Za-z]+", text or "")
    if not words:
        return False
    return words[0].lower() in {
        "क्या", "कैसे", "क्यों", "जानिए", "देखिए", "ये", "यह", "एक",
        "kya", "kaise", "kyon", "kyun", "janiye", "dekhiye", "yeh", "ye",
        "ek", "do", "did", "what", "why", "how",
    }


def _keyword_first_title(topic, day):
    """Title that leads with the story's key phrase. Day-alternation
    stays (stored title on even days, hook-led on odd days) — but if
    the day's shape opens generic while the other one leads with the
    key phrase, the keyword-first shape wins on ANY day."""
    stored = (topic.get("title") or "").strip()
    hook_led = (topic.get("hook") or "").strip().rstrip("।.!? ") \
        + " | Knowledge Dose"
    if day % 2 == 0:
        pick, other = stored, hook_led
    else:
        pick, other = hook_led, stored
    if _starts_generic(pick) and not _starts_generic(other):
        return other
    return pick


def fallback_tags(topic, limit=15):
    """Per-video YouTube tags for the no-AI fallback: the story's own
    title/hook words (title phrase, hook phrase, significant words,
    category phrase, brand, slot phrase) — not the static YT_TAGS
    list. YT_TAGS is only the last-resort pad when derivation yields
    fewer than 5 tags. Total stays inside YouTube's 480-char budget."""
    words = _topic_words(topic)
    tags, seen = [], set()

    def add(t):
        t = str(t).strip().lstrip("#")
        if t and t.lower() not in seen:
            seen.add(t.lower())
            tags.append(t)

    title = re.sub(r"\s*\|\s*Knowledge Dose\s*$", "",
                   (topic.get("title") or "").strip())
    if title:
        add(title)
    hook = (topic.get("hook") or "").strip().rstrip("।.!? ")
    if hook and hook.lower() != title.lower():
        add(hook)
    for w in words:
        add(w)
    cat_phrase = {"health": "health tips hindi",
                  "tech": "tech news hindi",
                  "daily": "daily life tips hindi",
                  "facts": "interesting facts hindi"}.get(
                      (topic.get("category") or "").strip().lower())
    if cat_phrase:
        add(cat_phrase)
    add("Knowledge Dose")
    add("subah ka gyaan" if topic.get("slot") == "morning"
        else "rahasya gyaan")
    for t in YT_TAGS:  # last resort: pad up to 5 tags only
        if len(tags) >= 5:
            break
        add(t)
    while tags and len(", ".join(tags)) > 480:
        tags.pop()
    return tags[:limit]


def texts(topics, topic, when=None):
    """Dynamic caption/description/title, derived from THIS story:
    hashtags = brand tags + 2-3 from the title/hook words + 1-2
    rotating pool tags + slot tag; title keyword-first (stored title
    or hook-led, day-alternated). No fixed paste — two stories get
    different hashtags, and the pool rotation only fills the tail."""
    when = when or ist_now()
    day = when.timetuple().tm_yday
    tags = list(topics["common_hashtags"])
    tags += _topic_hashtags(topic, count=3)
    pools = topics.get("hashtag_pools", {})
    pool = pools.get("gyaan" if topic["slot"] == "morning" else "rahasya", [])
    if pool:
        start = (day + (0 if topic["slot"] == "morning" else 3)) % len(pool)
        tags += [pool[(start + i) % len(pool)] for i in range(2)]
    slot_tag = "#SubahKaGyaan" if topic["slot"] == "morning" else "#RahasyaGyaan"
    tags.append(slot_tag)
    # Dedup, order kept (a topic word can repeat a brand/pool tag).
    seen, uniq = set(), []
    for t in tags:
        if t.lower() not in seen:
            seen.add(t.lower())
            uniq.append(t)
    tags = uniq
    caption = (
        f"{topic['hook']}\n\n{topic['desc_extra']}\n\n"
        f"{topics['outro_line']}\n{' '.join(tags)}"
    )
    description = (
        f"{topic['desc_extra']}\n\n{topic['script'][:240]}...\n\n"
        f"{topics['outro_line']}\nचैनल: {topics['handle']} (YouTube / Instagram / Facebook)\n"
        f"{' '.join(tags)}"
    )
    yt_title = _keyword_first_title(topic, day)
    return caption, description, yt_title


def attempt(entry, name, fn):
    try:
        pid = fn()
        entry["platforms"][name] = {"status": "done", "id": str(pid), "error": None}
        print(f"[OK] {name}: {pid}")
        return True
    except Exception as e:  # report and continue with other platforms
        entry["platforms"][name] = {"status": "pending", "id": None, "error": str(e)}
        print(f"[FAIL] {name}: {e}")
        return False


def save_manifest_safe(manifest):
    """A manifest save must never kill a publish in progress (2026-11-04:
    a transient GitHub 502 on the save after Facebook succeeded crashed
    the run before Instagram/YouTube were even attempted). vault.save_
    manifest already retries 5xx; if it still fails, warn loudly and let
    publishing continue — the end-of-publish save in publish_entry and
    finish_entry's save remain the loud, run-failing checkpoints."""
    try:
        vault.save_manifest(manifest)
        return True
    except Exception as e:
        print(f"[WARN] vault manifest save failed (publishing continues, "
              f"save will be retried): {e}")
        return False


def _is_ig_processing_error(exc):
    """True when an Instagram publish failure is the container
    PROCESSING error (2207076) — the video file itself was rejected
    while Meta transcoded it. Auth/container-creation failures
    ("IG container failed") are NOT processing errors and must never
    trigger the normalize+rehost fallback."""
    msg = str(exc)
    return "2207076" in msg or "IG processing error" in msg


def _normalize_for_instagram(src_path):
    """Re-encode src_path to Instagram-safe params and return the path
    of a NEW temp file (the vault file is never overwritten). Same
    output settings make_video.py now uses: yuv420p LIMITED range
    (format filter converts the pixel data pc->tv; -color_range tv
    sets the metadata), 48 kHz stereo audio, moov atom first
    (faststart), H.264 High, 1080x1920, CFR 30 fps. Raises
    RuntimeError when ffmpeg fails. The caller deletes the temp file."""
    fd, tmp = tempfile.mkstemp(suffix=".mp4", prefix="ig-normalized-")
    os.close(fd)
    cmd = ["ffmpeg", "-y", "-v", "error", "-i", src_path,
           "-vf", "format=yuv420p",
           "-c:v", "libx264", "-preset", "medium", "-crf", "20",
           "-pix_fmt", "yuv420p", "-color_range", "tv",
           "-r", "30", "-movflags", "+faststart",
           "-c:a", "aac", "-b:a", "160k", "-ar", "48000", "-ac", "2",
           tmp]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0 or not os.path.exists(tmp):
        try:
            os.remove(tmp)
        except OSError:
            pass
        raise RuntimeError(
            f"instagram normalize failed: {(r.stderr or '')[:300]}")
    print(f"instagram normalize: {os.path.getsize(tmp) / 1e6:.1f} MB ready")
    return tmp


def _fb_unpublished_source_url(tmp_path, entry):
    """Upload the normalized file as an UNPUBLISHED Facebook video and
    poll for its Meta-hosted source URL (the video needs a few seconds
    of processing before `source` exists). Returns the URL, or None
    when the upload fails or the source never resolves — the caller
    then falls through to the public host. The unpublished video is
    intentionally left on the Page (invisible to followers) — it is
    not deleted here, so it can be inspected or removed manually
    later."""
    try:
        vid = publish_fb.upload_unpublished_video(
            publish_fb.PAGE_ID, tmp_path, None,
            entry.get("yt_title") or entry.get("title", "Knowledge Dose"),
            entry["caption"])
    except Exception as e:
        print(f"ig fallback: fb-unpublished upload failed ({e})")
        return None
    for n in range(FB_UNPUBLISHED_SOURCE_TRIES):
        url = publish_fb.video_source_url(vid)
        if url:
            return url
        if n < FB_UNPUBLISHED_SOURCE_TRIES - 1:
            time.sleep(FB_UNPUBLISHED_SOURCE_DELAY)
    print("ig fallback: fb-unpublished source never resolved")
    return None


def publish_entry(manifest, topic_id, entry, video_path):
    """Publish one vault entry on every platform still missing it.
    Manifest is saved after EACH platform, so progress is never lost."""
    warnings = []
    manifest_saved = True

    def _ig_fallback():
        """Instagram fallback, used ONLY after a 2207076 processing
        failure or when no Facebook source URL exists: normalize the
        vault video to Instagram-safe params, then retry Instagram
        once per host, in order:
          1. fb-unpublished — the normalized file re-uploaded to the
             Facebook Page as an UNPUBLISHED video; Instagram fetches
             its Meta-hosted source URL. (2026-12-02: three straight
             2207085s on the tmpfiles.org host — the untested
             combination is normalized file + Meta host.)
          2. public-host — tmpfiles.org, then catbox (public_host).
          3. temp-release — the old GitHub Release path once; it 404s
             for this private repo, but is kept as a final attempt.
        A host is only tried after the previous one failed with a
        PROCESSING error (or its upload/source resolution failed);
        non-processing Instagram errors propagate immediately.
        The vault file itself is never touched (normalize writes a
        temp file, deleted afterwards). The unpublished video is left
        on the Page (invisible to followers) — it is not deleted here,
        so it can be inspected or removed manually later."""
        tmp = None
        try:
            tmp = _normalize_for_instagram(video_path)
            # 1) Meta-hosted URL for the NORMALIZED file.
            fb_url = _fb_unpublished_source_url(tmp, entry)
            if fb_url:
                print("ig url: fb-unpublished")
                try:
                    media_id = publish_ig.publish(fb_url, entry["caption"])
                    print("ig fallback: normalized + fb-unpublished")
                    return media_id
                except Exception as e:
                    if not _is_ig_processing_error(e):
                        raise
                    print(f"ig fallback: fb-unpublished failed ({e}) — "
                          "trying public host")
            # 2) Public host (tmpfiles.org, then catbox).
            try:
                url = public_host.upload(tmp)
            except Exception as e:
                print(f"ig fallback: public upload failed ({e}) — "
                      f"trying temp release once")
                print("ig url: release")
                rid, tag, rel_url = gh_release.create_public_copy(
                    video_path)
                try:
                    return publish_ig.publish(rel_url, entry["caption"])
                finally:
                    try:
                        gh_release.delete_public_copy(rid, tag)
                    except Exception as ce:
                        warnings.append(f"ig temp-release cleanup: {ce}")
            print("ig url: public-host")
            media_id = publish_ig.publish(url, entry["caption"])
            print("ig fallback: normalized + rehosted")
            return media_id
        finally:
            if tmp:
                try:
                    os.remove(tmp)
                except OSError:
                    pass

    def ig_flow():
        # Instagram needs a PUBLIC video URL (Meta's servers fetch it).
        # First try the Facebook video's own direct source URL: the run
        # publishes to Facebook first, so its video ID is already in the
        # entry (including on vault retries, where Facebook is done from
        # an earlier run). If that publish fails with a 2207076
        # PROCESSING error, the video FILE is the problem (old builds:
        # yuvj420p, 24 kHz mono, no faststart) — normalize it and retry,
        # first from an unpublished Facebook video (Meta host), then
        # from a public host. Any other failure (auth, container
        # creation) propagates with no fallback. When no Facebook
        # source URL exists at all, go straight to the fallback: the
        # temp-release URL 404s for this private repo, so it is never
        # tried first any more.
        fb = entry["platforms"].get("facebook") or {}
        fb_url = None
        if fb.get("status") == "done" and fb.get("id"):
            fb_url = publish_fb.video_source_url(fb["id"])
        if fb_url:
            print("ig url: fb-source")
            try:
                return publish_ig.publish(fb_url, entry["caption"])
            except Exception as e:
                if not _is_ig_processing_error(e):
                    raise
                print(f"ig fallback: fb-source failed 2207076 ({e})")
                return _ig_fallback()
        return _ig_fallback()

    def threads_flow():
        rid, tag, url = gh_release.create_public_copy(video_path)
        try:
            return publish_threads.publish(url, entry["caption"])
        finally:
            try:
                gh_release.delete_public_copy(rid, tag)
            except Exception as e:
                warnings.append(f"threads temp-release cleanup: {e}")

    plats = entry_platforms(entry)
    jobs = {
        "facebook": lambda: publish_fb.publish(video_path, entry["caption"]),
        "instagram": ig_flow,
        "youtube": lambda: publish_yt.publish(
            video_path, entry["yt_title"], entry["description"],
            entry.get("yt_tags") or YT_TAGS),
        "threads": threads_flow,
    }
    for name in plats:
        if entry["platforms"][name]["status"] == "done":
            print(f"[skip] {name} already posted for {topic_id}")
            continue
        attempt(entry, name, jobs[name])
        manifest_saved = save_manifest_safe(manifest)
    if not manifest_saved:
        # One last loud attempt before returning: if this raises, the
        # run fails visibly instead of silently losing track of what
        # was posted — but every platform has had its chance by now.
        vault.save_manifest(manifest)
    if warnings:
        print("warnings:", warnings)
    return all(entry["platforms"][p]["status"] == "done" for p in plats)


QUESTION_FALLBACK = {
    "morning": "आपको क्या लगता है — क्या आप ये तथ्य पहले से जानते थे? Comment में बताइए 👇",
    "evening": "आपको क्या लगता है — ये सच है या किंवदंती? Comment में अपनी राय बताइए 👇",
}


def _tg_caption(entry):
    p = entry["platforms"]
    lines = [entry["caption"], ""]
    if p["youtube"].get("id"):
        lines.append(f"▶️ YouTube: https://youtu.be/{p['youtube']['id']}")
    lines.append("📸 Instagram: https://www.instagram.com/knowledge.dose.hindi/")
    lines.append("📘 Facebook: https://www.facebook.com/profile.php?id=61596919598658")
    return "\n".join(lines)


def try_extras(manifest, topic_id, entry, video_path=None):
    """Pinned-question comments + Telegram post — garnish, never a gate.
    The video is already posted; each extra is attempted once per run,
    recorded in entry['extras'], and failures are printed loudly but
    change nothing about the video's posted status."""
    question = entry.get("question") or QUESTION_FALLBACK.get(entry["slot"], "")
    entry.setdefault("extras", {})
    jobs = {
        "facebook": lambda: post_comment.comment_facebook(
            entry["platforms"]["facebook"]["id"], question),
        "instagram": lambda: post_comment.comment_instagram(
            entry["platforms"]["instagram"]["id"], question),
        "youtube": lambda: post_comment.comment_youtube(
            entry["platforms"]["youtube"]["id"], question),
    }
    for name in PLATFORMS:
        if entry["platforms"][name]["status"] != "done":
            continue
        if entry["extras"].get(name, {}).get("status") == "done":
            continue
        try:
            cid = jobs[name]()
            entry["extras"][name] = {"status": "done", "id": str(cid), "error": None}
            print(f"[OK] {name} sawal comment: {cid}")
        except Exception as e:
            entry["extras"][name] = {"status": "failed", "id": None, "error": str(e)}
            print(f"[FAIL] {name} sawal comment (video posted hai, ye extra hai): {e}")
        save_manifest_safe(manifest)

    # Telegram — channel ki apni audience, teeno bade platforms ke
    # algorithm se azaad. Video file chahiye, isliye sirf tab jab
    # caller ne video_path diya ho aur dono secrets lage hon.
    if (video_path and os.environ.get("TELEGRAM_BOT_TOKEN")
            and os.environ.get("TELEGRAM_CHAT_ID")
            and entry["extras"].get("telegram", {}).get("status") != "done"):
        try:
            mid = publish_tg.publish(video_path, _tg_caption(entry))
            entry["extras"]["telegram"] = {
                "status": "done", "id": str(mid), "error": None}
            print(f"[OK] telegram post: {mid}")
        except Exception as e:
            entry["extras"]["telegram"] = {
                "status": "failed", "id": None, "error": str(e)}
            print(f"[FAIL] telegram post (extra hai, video posted hai): {e}")
        save_manifest_safe(manifest)


def _report_outcome(topic_id, ok, done_platforms, slot):
    """Append the publish result to today's daily report. Guarded —
    a report failure never changes the run's outcome."""
    try:
        import daily_report
        status = "POSTED" if ok else "PARTIAL (vault me park, agli run retry karegi)"
        daily_report.append_section(
            daily_report.ist_today(),
            f"Publish — {slot} ({ist_now():%H:%M IST})",
            [f"- Topic: `{topic_id}` — {status}",
             f"- Platforms done: {', '.join(done_platforms) or 'none'}"])
    except Exception as e:
        print(f"[WARN] daily report publish section failed: {e}")


def _db_mark_published(topic_id, results, youtube_deferred=False):
    """After a successful publish, mirror the result into topics_db.json
    (status PUBLISHED + platforms + publishing date) so the topic engine
    and state.json stay in sync. Best-effort: a DB failure is warned
    loudly but never fails a run whose video is already live — state.json
    stays the source of truth and the daily report notes the gap."""
    try:
        import topic_db as _tdb
        db = _tdb.TopicDB(os.path.join(ROOT, "topics_db.json"))
        topic = db.get(topic_id)
        if topic is None:
            print(f"[WARN] topics_db: {topic_id} not in the DB — "
                  "no PUBLISHED mirror (pre-DB topic).")
            return
        platforms = [p for p, v in (results or {}).items() if v]
        db.record_published(topic_id, platforms,
                            ist_now().date().isoformat())
        extra = {}
        if youtube_deferred:
            extra["verification_notes"] = (
                (topic.get("verification_notes") or "")
                + " [youtube deferred to backlog]")
        db.mark(topic_id, "PUBLISHED", video_status="published", **extra)
        db.save()
        print(f"topics_db: {topic_id} -> PUBLISHED on {platforms}")
    except Exception as e:
        print(f"[WARN] topics_db PUBLISHED update failed for {topic_id}: "
              f"{e} (video is live; state.json is the source of truth)")


def _queue_topic(slot):
    """Read queue.json for TODAY (IST) and return
    (topic_dict, category, safety_notes) for the slot, or (None, None,
    '') when there is no usable queue entry — the caller then falls
    back to the topics.json rotation (evergreen failover)."""
    try:
        queue = load("queue.json")
    except Exception as e:
        print(f"queue: no queue.json ({e}) — falling back to topics.json")
        return None, None, ""
    today = ist_now().date().isoformat()
    if queue.get("date") != today:
        print(f"queue: queue.json is for {queue.get('date')}, today is "
              f"{today} — stale, falling back to topics.json")
        return None, None, ""
    key = "video1" if slot == "morning" else "video2"
    entry = (queue.get(key) or {})
    topic_id = entry.get("topic_id")
    if not topic_id:
        print(f"queue: no {key} entry — falling back to topics.json")
        return None, None, ""
    try:
        import topic_db as _tdb
        db = _tdb.TopicDB(os.path.join(ROOT, "topics_db.json"))
        rec = db.get(topic_id)
    except Exception as e:
        print(f"queue: cannot read topics_db.json ({e}) — falling back")
        return None, None, ""
    if rec is None:
        print(f"queue: topic {topic_id} not in topics_db.json — "
              "falling back to topics.json")
        return None, None, ""
    if not (rec.get("script") or "").strip():
        print(f"queue: topic {topic_id} has no script yet — falling back "
              "to topics.json (research job did not script it)")
        return None, None, ""
    topic = {
        "id": rec["id"],
        "title": rec.get("title") or rec.get("topic", ""),
        "hook": rec.get("hook", ""),
        "desc_extra": rec.get("desc_extra", ""),
        "script": rec["script"],
        "slot": slot,
        "image_query": rec.get("image_query", ""),
        "stock_query": rec.get("stock_query", ""),
    }
    print(f"queue: {slot} <- {topic_id} "
          f"({entry.get('category')}, score {entry.get('score')})")
    return topic, entry.get("category"), rec.get("verification_notes", "")


def finish_entry(manifest, state, topic_id, entry):
    """All platforms have it: clear the vault slot, remember it forever."""
    try:
        vault.delete_video(entry["video_asset"])
    except Exception as e:
        print("vault video delete warning:", e)
    manifest["pending"].pop(topic_id, None)
    manifest["done"][topic_id] = {
        "fingerprint": entry["fingerprint"], "at": ist_now().isoformat(timespec="seconds"),
    }
    vault.save_manifest(manifest)
    state.setdefault("posted", {})[topic_id] = {
        "at": ist_now().isoformat(timespec="seconds"),
        "slot": entry["slot"],
        "results": {p: entry["platforms"][p]["id"] for p in entry["platforms"]},
        "failures": [],
        "fingerprint": entry["fingerprint"],
        "comments": {p: s.get("status") for p, s in entry.get("extras", {}).items()},
    }
    save("state.json", state)
    _db_mark_published(topic_id, {p: entry["platforms"][p]["id"]
                                  for p in entry["platforms"]})


def park_yt_backlog(manifest, state, topic_id, entry):
    """YouTube band hai lekin baaki sakriya platforms par video ja chuki
    hai: entry pending se hatakar yt_backlog me park karo. Video vault me
    SURAKSHIT rehti hai (delete NAHI hoti), topic state me posted gina
    jata hai taaki dobara build/post na ho, aur YouTube token zinda hote
    hi drain_yt_backlog use wahan chadha dega."""
    manifest.setdefault("yt_backlog", {})
    manifest["pending"].pop(topic_id, None)
    manifest["yt_backlog"][topic_id] = entry
    vault.save_manifest(manifest)
    state.setdefault("posted", {})[topic_id] = {
        "at": ist_now().isoformat(timespec="seconds"),
        "slot": entry["slot"],
        "results": {p: entry["platforms"][p]["id"] for p in entry["platforms"]},
        "failures": ["youtube deferred — channel account band hai, video backlog me park hai"],
        "fingerprint": entry["fingerprint"],
        "comments": {p: s.get("status") for p, s in entry.get("extras", {}).items()},
        "youtube_deferred": True,
    }
    save("state.json", state)
    _db_mark_published(topic_id, {p: entry["platforms"][p]["id"]
                                  for p in entry["platforms"]},
                       youtube_deferred=True)
    print(f"YT BACKLOG: {topic_id} — video vault me park hai; YouTube "
          "wapas aate hi apne aap chadh jayegi.")


def drain_yt_backlog(manifest, state):
    """YouTube token zinda hai aur backlog me videos park hain to unhe
    purani-se-nayi order me YouTube par chadhao (ek run me cap tak).
    Safal upload par state ka record pura hota hai aur vault ki video
    saaf hoti hai; fail ho to entry backlog me hi rehti hai — koi
    quarantine nahi, koi nuksan nahi."""
    backlog = manifest.setdefault("yt_backlog", {})
    if not backlog:
        return
    if not youtube_enabled():
        print(f"YT BACKLOG: {len(backlog)} video(s) YouTube ke intezaar me "
              "park hain (token abhi bhi band hai).")
        return
    ids = sorted(backlog, key=lambda k: backlog[k].get("built_at", ""))
    print(f"YT BACKLOG DRAIN: {len(ids)} video(s) park hain — purani se "
          f"nayi, is run me zyada se zyada {YT_BACKLOG_CAP}.")
    for topic_id in ids[:YT_BACKLOG_CAP]:
        entry = backlog[topic_id]
        print(f"yt backlog upload: {topic_id}")
        with tempfile.TemporaryDirectory() as td:
            video_path = vault.get_video(entry["video_asset"],
                                         os.path.join(td, f"{topic_id}.mp4"))
            ok = attempt(entry, "youtube", lambda: publish_yt.publish(
                video_path, entry["yt_title"], entry["description"],
                entry.get("yt_tags") or YT_TAGS))
            if not ok:
                vault.save_manifest(manifest)
                continue
            try_extras(manifest, topic_id, entry, video_path)
        try:
            vault.delete_video(entry["video_asset"])
        except Exception as e:
            print("vault video delete warning:", e)
        backlog.pop(topic_id, None)
        manifest["done"][topic_id] = {
            "fingerprint": entry["fingerprint"],
            "at": ist_now().isoformat(timespec="seconds"),
        }
        vault.save_manifest(manifest)
        posted = state.setdefault("posted", {}).get(topic_id)
        if posted is not None:
            posted.setdefault("results", {})["youtube"] = \
                entry["platforms"]["youtube"]["id"]
            posted["failures"] = []
            posted.pop("youtube_deferred", None)
            posted["comments"] = {
                p: s.get("status") for p, s in entry.get("extras", {}).items()}
            save("state.json", state)
        print(f"YT BACKLOG DONE: {topic_id} — YouTube par chadh gayi.")


def unquarantine_slot(manifest, slot):
    """Move this slot's quarantined entries back to pending so they can
    be retried (attempts reset to 0, quarantine flags cleared). The
    video file stays in the vault and the per-platform statuses are
    kept — a retry only re-attempts the platforms still missing it
    (e.g. Instagram only, when Facebook/YouTube are already done).
    Returns how many entries were restored. The manifest is saved
    only when something was actually restored."""
    restored = []
    for topic_id in list(manifest.get("quarantined", {})):
        entry = manifest["quarantined"][topic_id]
        if entry.get("slot") != slot:
            continue
        entry["attempts"] = 0
        entry.pop("quarantined_at", None)
        entry.pop("quarantine_reason", None)
        manifest.setdefault("pending", {})[topic_id] = entry
        del manifest["quarantined"][topic_id]
        restored.append(topic_id)
        print(f"unquarantined: {topic_id}")
    if restored:
        vault.save_manifest(manifest)
    else:
        print(f"unquarantine: nothing quarantined for slot={slot}")
    return len(restored)


def process_vault(manifest, state, slot):
    """Retry this slot's pending videos. Returns how many are STILL
    incomplete afterwards (those block new builds for the slot)."""
    stuck = 0
    for topic_id in list(manifest["pending"].keys()):
        entry = manifest["pending"][topic_id]
        if entry["slot"] != slot:
            continue
        print(f"vault retry: {topic_id}")
        with tempfile.TemporaryDirectory() as td:
            video_path = vault.get_video(entry["video_asset"],
                                         os.path.join(td, f"{topic_id}.mp4"))
            if publish_entry(manifest, topic_id, entry, video_path):
                try_extras(manifest, topic_id, entry, video_path)
                if entry["platforms"]["youtube"]["status"] == "done":
                    finish_entry(manifest, state, topic_id, entry)
                else:
                    park_yt_backlog(manifest, state, topic_id, entry)
            else:
                entry["attempts"] = entry.get("attempts", 0) + 1
                if entry["attempts"] >= MAX_ATTEMPTS:
                    entry["quarantined_at"] = ist_now().isoformat(timespec="seconds")
                    entry["quarantine_reason"] = (
                        f"still incomplete after {entry['attempts']} failed runs")
                    manifest["quarantined"][topic_id] = entry
                    manifest["pending"].pop(topic_id, None)
                    vault.save_manifest(manifest)
                    print(f"QUARANTINED: {topic_id} — video kept in the vault, "
                          "no longer blocking new builds. Manual review needed.")
                else:
                    vault.save_manifest(manifest)
                    stuck += 1
    return stuck


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", choices=["morning", "evening"], required=True)
    ap.add_argument("--dry-run", action="store_true",
                    help="build the video but do not publish or update state")
    ap.add_argument("--from-queue", action="store_true",
                    help="take today's topic from queue.json (autonomous "
                    "cycle); if the queue is missing/stale/script-less, "
                    "fall back to the topics.json rotation")
    ap.add_argument("--vault-only", action="store_true",
                    help="only retry this slot's vault entries; never build "
                    "a new video (manual Instagram retry without a "
                    "second video for the slot)")
    ap.add_argument("--unquarantine", action="store_true",
                    help="this slot's quarantined videos wapas pending me "
                    "lao (attempts 0) taaki retry ho sake — --vault-only "
                    "ke saath milakar sirf unhi ka retry hota hai, nayi "
                    "video nahi banti")
    args = ap.parse_args()

    topics = load("topics.json")
    state = load("state.json")

    # Autonomous cycle: queue first, evergreen rotation as failover.
    queue_topic = queue_category = queue_notes = None
    if args.from_queue:
        queue_topic, queue_category, queue_notes = _queue_topic(args.slot)

    if args.dry_run:
        topic = queue_topic
        if topic is None:
            topic = pick_topic(topics, set(state.get("posted", {})),
                               {v.get("fingerprint") for v in state.get("posted", {}).values()},
                               args.slot)
        if topic is None:
            print(f"ERROR: no script-ready topic left for slot={args.slot}.")
            return 2
        workdir = os.path.join(ROOT, "build", f"{ist_now():%Y%m%d}-{args.slot}-{topic['id']}")
        built = make_video.build(topic, workdir)
        print("dry-run: skipping publish. video at", built["video"])
        return 0

    # 0) Preflight — tokens pehle, mehnat baad me. Ek bhi platform ki
    #    credential mari ho to run yahin laal, wajah ke saath.
    failed = []
    for name, ok, detail in preflight.check_all():
        print(f"preflight {name}: {'OK' if ok else 'FAIL'} — {detail}")
        if ok:
            continue
        if name == "youtube":
            # YouTube bhi OPTIONAL hai: token mara ho to is run ke liye
            # YouTube band — video baaki platforms par jayegi aur YouTube
            # ke liye yt_backlog me park hogi; token zinda hote hi
            # backlog apne aap drain.
            globals()["YOUTUBE_RUNTIME_OFF"] = True
            print("WARNING: YouTube is run ke liye band — video baaki "
                  "platforms par jayegi; YouTube ke liye backlog me park hogi.")
            continue
        if name == "threads":
            # Threads OPTIONAL hai — uski credential gadbad ho to sirf
            # Threads is run me band rahega, baaki pipeline HAR haal me
            # chalegi (preflight fail par run rukne se video banti hi
            # nahi — isiliye optional platform kabhi gate nahi banta).
            globals()["THREADS_RUNTIME_OFF"] = True
            print("WARNING: Threads is run ke liye band — baaki platforms "
                  "par video jayegi; Threads credential baad me theek hogi.")
            continue
        failed.append(name)
    if failed:
        print(f"PREFLIGHT FAILED: {', '.join(failed)} — fix the credential "
              "first; nothing was built or posted.")
        return 3

    manifest = vault.load_manifest()
    manifest.setdefault("quarantined", {})
    manifest.setdefault("yt_backlog", {})
    if args.unquarantine:
        # Quarantined videos wapas pending me — iske baad process_vault
        # unhe aam pending entry ki tarah retry karta hai (sirf missing
        # platforms). Flag off ho to quarantined entries chhooi nahi jati.
        unquarantine_slot(manifest, args.slot)
    drain_yt_backlog(manifest, state)
    for qid in manifest["quarantined"]:
        print(f"WARNING: {qid} is QUARANTINED in the vault (video safe, "
              "not blocking). Manual review needed to retry or drop it.")
    posted_ids = (set(state.get("posted", {})) | set(manifest["done"])
                  | set(manifest["quarantined"]) | set(manifest["yt_backlog"]))
    done_fps = {v.get("fingerprint") for v in state.get("posted", {}).values()}
    done_fps |= {v.get("fingerprint") for v in manifest["done"].values()}
    done_fps |= {v.get("fingerprint") for v in manifest["quarantined"].values()}
    done_fps |= {v.get("fingerprint") for v in manifest["yt_backlog"].values()}

    # 1) Vault first — kal ki adhuri video aaj ki nayi video se pehle.
    stuck = process_vault(manifest, state, args.slot)
    if stuck:
        print(f"ERROR: {stuck} pending video(s) for slot={args.slot} still "
              "incomplete — not building a new one until the queue clears.")
        return 1
    if args.vault_only:
        # Manual retry mode (2026-12-02: shahad's Instagram retry): the
        # vault is clear — stop here, never build a new video for the
        # slot. A normal run would publish a SECOND video for the slot
        # today (the morning video is already live on FB/YT).
        print(f"vault-only: vault cleared for slot={args.slot} — no new "
              "video built.")
        return 0
    posted_ids = (set(state.get("posted", {})) | set(manifest["done"])
                  | set(manifest["quarantined"]) | set(manifest["yt_backlog"]))

    # 2) Next topic — queue first, rotation as failover.
    topic = queue_topic
    if topic is None:
        topic = pick_topic(topics, posted_ids, done_fps, args.slot)
        left = script_ready_left(topics, posted_ids, args.slot)
        if left <= 3:
            print(f"WARNING: TOPIC BANK LOW — only {left} script-ready topic(s) "
                  f"left for slot={args.slot}. Monthly topic refresh due.")
    if topic is None:
        print(f"ERROR: no script-ready topic left for slot={args.slot}. "
              "Add narration scripts in topics.json — refusing to post filler.")
        return 2
    print(f"topic: {topic['id']} — {topic['title']}"
          + (" (queue)" if queue_topic is not None else ""))

    workdir = os.path.join(ROOT, "build", f"{ist_now():%Y%m%d}-{args.slot}-{topic['id']}")
    built = make_video.build(topic, workdir)

    # Metadata: Gemini har video ke hisaab se banata hai (dynamic);
    # na mile to purani rotation wali fallback — post kabhi nahi rukti.
    # Queue topics apni category + verification notes saath laate hain
    # (health -> medical-safety rules + disclaimer; facts -> accuracy
    # floor); rotation bank facts hi hai.
    meta = gen_meta.generate(topics, topic,
                             category=queue_category or "facts",
                             safety_notes=queue_notes)
    if meta:
        caption, description = meta["caption"], meta["description"]
        yt_title, yt_tags = meta["yt_title"], meta["yt_tags"]
        question = meta.get("question")
        print("metadata: Gemini dynamic (title/tags is video ke hisaab se)")
    else:
        caption, description, yt_title = texts(topics, topic)
        yt_tags = fallback_tags(topic)
        question = None
        print("metadata: fallback rotation (per-video tags)")
    if built.get("music"):
        description += f"\n\n🎵 Background music: {built['music']}"

    # 3) Vault BEFORE publishing — the built video can no longer be lost.
    entry = {
        "slot": args.slot, "title": topic["title"], "yt_title": yt_title,
        "caption": caption, "description": description, "yt_tags": yt_tags,
        "question": question,
        "fingerprint": fingerprint(topic),
        "attempts": 0,
        "built_at": ist_now().isoformat(timespec="seconds"),
        "video_asset": vault.put_video(topic["id"], built["video"]),
        "platforms": {p: {"status": "pending", "id": None, "error": None}
                      for p in PLATFORMS},
    }
    if threads_enabled():
        entry["platforms"]["threads"] = {
            "status": "pending", "id": None, "error": None}
    manifest["pending"][topic["id"]] = entry
    vault.save_manifest(manifest)
    print(f"vault: {topic['id']} stored (asset {entry['video_asset']})")

    # 4) Publish; on any failure the entry stays in the vault for next run.
    if publish_entry(manifest, topic["id"], entry, built["video"]):
        try_extras(manifest, topic["id"], entry, built["video"])
        if entry["platforms"]["youtube"]["status"] == "done":
            finish_entry(manifest, state, topic["id"], entry)
        else:
            park_yt_backlog(manifest, state, topic["id"], entry)
        done = [p for p, s in entry["platforms"].items()
                if s["status"] == "done"]
        _report_outcome(topic["id"], True, done, args.slot)
        print(json.dumps({"posted": topic["id"], "ok": done},
            ensure_ascii=False))
        return 0
    entry["attempts"] = entry.get("attempts", 0) + 1
    vault.save_manifest(manifest)
    _report_outcome(topic["id"], False,
                    [p for p, s in entry["platforms"].items()
                     if s["status"] == "done"], args.slot)
    print(f"PARTIAL: {topic['id']} stays in the vault (attempt "
          f"{entry['attempts']}/{MAX_ATTEMPTS}) — the next run will retry "
          "only the missing platforms.")
    return 1


if __name__ == "__main__":
    sys.exit(main())
