#!/usr/bin/env python3
"""Stock media for the video builder — images AND atmosphere B-roll clips.

Honesty rule (channel ki shart): the REAL photos of the actual place
(Wikimedia Commons) remain the backbone of every video. Everything else
is only mood/atmosphere mixed between the real photos — a clip or a
generated image is never presented as the place itself.

Provider order (all optional, all free, any failure just means fewer
assets — a post never blocks):
- Images: Wikimedia Commons (make_video.fetch_images) -> Openverse
  (CC, no key) -> Cloudflare Workers AI FLUX (keyed, free tier) ->
  Pollinations (free, no key, fetch_ai_images below).
- Clips: Pexels (keyed) -> Pixabay (keyed) -> Wikimedia Commons video
  (no key) -> Internet Archive (no key). Without any key the two free
  clip providers still work.
OLD vs NEW (2026-12-03): OLD = Commons photos + keyed clips only (keys
mostly absent, so clips almost never); NEW = same Commons backbone +
Openverse/Cloudflare images + free no-key clips, each optional, clips
validated by ffprobe and capped at 2 per video — behtar kyunki bina key
ke zyada asli photos/clips milte hain, aur kharab clip kabhi build
nahi bigaadta; purani chain ka order aur Pollinations last fallback
waisa hi raha.
"""
import json
import os
import subprocess
import urllib.parse

API = "https://api.pexels.com/videos/search"
POLLINATIONS = "https://image.pollinations.ai/prompt/"
OPENVERSE_API = "https://api.openverse.org/v1"
UA = {"User-Agent": "KnowledgeDoseBot/1.0 (educational channel automation)"}
MAX_BYTES = 45 * 1024 * 1024


def pick_file(video):
    """Best downloadable mp4 for a portrait 1080x1920 render: tall
    enough to crop, but not a 4K monster. None when nothing fits."""
    files = [f for f in video.get("video_files", [])
             if f.get("file_type") == "video/mp4" and f.get("link")
             and (f.get("height") or 0) >= 720]
    if not files:
        return None
    files.sort(key=lambda f: abs((f.get("height") or 0) - 1600))
    return files[0]["link"]


MAX_CLIPS = 2  # photos default: clips are spice, max 2 per video —
# isse zyada stock footage photo wali pehchan ko dabaa deta hai.


def plan_media(images, clips):
    """Interleave real photos and stock clips, photo first (the hook
    frame must be the real place). At most MAX_CLIPS clips, however
    many were fetched — photos stay dominant. Returns
    [(kind, path), ...]."""
    clips = list(clips or [])[:MAX_CLIPS]
    if not images:
        return [("clip", c) for c in clips]
    plan = []
    ci = 0
    for i, img in enumerate(images):
        plan.append(("image", img))
        if ci < len(clips) and i < len(images) - 1:
            plan.append(("clip", clips[ci]))
            ci += 1
    while ci < len(clips) and len(plan) < 6:
        plan.append(("clip", clips[ci]))
        ci += 1
    return plan[:6]


def fetch_ai_images(query, outdir, want=2):
    """Pollinations (free, no key) — generated atmosphere images, used
    ONLY when Commons returned too few real photos. Same honesty rule
    as the clips: atmosphere, never the place itself. Any failure
    returns what it has (possibly []) and never blocks the build."""
    if not query:
        return []
    import requests
    prompt = (f"cinematic vertical scene, {query}, dramatic moody light, "
              "photorealistic, no text, no people closeup")
    got = []
    for i in range(want):
        fp = os.path.join(outdir, f"ai{len(got)}.jpg")
        url = (POLLINATIONS + urllib.parse.quote(prompt)
               + f"?width=1080&height=1920&nologo=true&seed={17 + i * 7}")
        try:
            r = requests.get(url, headers=UA, timeout=120)
            r.raise_for_status()
            if not r.headers.get("Content-Type", "").startswith("image"):
                raise RuntimeError("not an image")
            if len(r.content) < 25000:
                raise RuntimeError("image too small")
            with open(fp, "wb") as f:
                f.write(r.content)
            got.append(fp)
            print("ai image:", fp)
        except Exception as e:
            print("ai image failed:", e)
    return got


def _download(url, fp):
    import requests
    with requests.get(url, headers=UA, timeout=90, stream=True) as resp:
        resp.raise_for_status()
        size = 0
        with open(fp, "wb") as f:
            for chunk in resp.iter_content(1 << 16):
                size += len(chunk)
                if size > MAX_BYTES:
                    raise RuntimeError("clip too large")
                f.write(chunk)


def _clip_ok(path):
    """A downloaded clip is only usable if ffprobe sees a real video
    stream with a positive duration (and the file isn't a truncated
    stub). Anything else is dropped — a bad clip must never reach the
    builder. Never raises."""
    try:
        if os.path.getsize(path) < 50_000:
            return False
        r = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0",
             "-show_entries", "stream=codec_type",
             "-show_entries", "format=duration",
             "-of", "json", path],
            capture_output=True, text=True, timeout=30)
        if r.returncode != 0:
            return False
        data = json.loads(r.stdout or "{}")
        if not any(s.get("codec_type") == "video"
                   for s in (data.get("streams") or [])):
            return False
        return float((data.get("format") or {}).get("duration") or 0) > 0
    except Exception:
        return False


def _collect(links, outdir, want, offset, tag):
    """Download clip links (plain URLs, or (url, suffix) pairs) into
    clip<offset+n>.<suffix> files. Any failure just skips that link.
    A download that isn't a playable video is dropped too."""
    got = []
    for link in links:
        if isinstance(link, (tuple, list)):
            link, suffix = link[0], link[1]
        else:
            suffix = ".mp4"
        fp = os.path.join(outdir, f"clip{offset + len(got)}{suffix}")
        try:
            _download(link, fp)
            if not _clip_ok(fp):
                print(f"clip not playable, dropped ({tag}):",
                      link[:90])
                if os.path.exists(fp):
                    os.remove(fp)
                continue
            got.append(fp)
            print(f"clip[{tag}]:", link[:90])
        except Exception as e:
            print(f"clip download failed ({tag}):", e)
            if os.path.exists(fp):
                os.remove(fp)
        if len(got) >= want:
            break
    return got


def fetch_openverse_images(query, outdir, want=3):
    """Openverse (WordPress, free, NO key) — 800M+ CC images, anonymous
    ~200 requests/day (KD needs ~20/day). Called AFTER Wikimedia and
    BEFORE Pollinations: real CC photos of the subject, not generated
    ones. Any failure returns what it has (possibly []) and never
    blocks the build."""
    if not query:
        return []
    import requests
    got = []
    try:
        r = requests.get(f"{OPENVERSE_API}/images/",
                         params={"q": query, "license_type": "commercial",
                                 "page_size": 5},
                         headers=UA, timeout=30)
        r.raise_for_status()
        results = r.json().get("results", [])
    except Exception as e:
        print("openverse images failed:", e)
        return []
    for item in results:
        if len(got) >= want:
            break
        url = item.get("url") or ""
        if not url:
            continue
        fp = os.path.join(outdir, f"ov{len(got)}.jpg")
        try:
            r = requests.get(url, headers=UA, timeout=60)
            r.raise_for_status()
            if not r.headers.get("Content-Type", "").startswith("image"):
                raise RuntimeError("not an image")
            if len(r.content) < 25000:
                raise RuntimeError("image too small")
            with open(fp, "wb") as f:
                f.write(r.content)
            got.append(fp)
            print(f"openverse image: {item.get('title') or '?'} "
                  f"({item.get('license') or '?'}) by "
                  f"{item.get('creator') or '?'}")
        except Exception as e:
            print("openverse image download failed:", e)
            if os.path.exists(fp):
                os.remove(fp)
    return got


def fetch_openverse_audio(query, outdir, want=1):
    """Openverse CC0 audio (free, NO key) — background-music variety
    beyond the 4 bundled tracks. license=cc0 ONLY (no attribution
    strings to track). Returns [{"path", "credit"}]. This is only the
    LAST resort in make_video.fetch_music — the local 4-track pool
    stays primary; this runs only when every bundled/download track
    failed. Any failure returns [] and never blocks the build."""
    if not query:
        return []
    import requests
    got = []
    try:
        r = requests.get(f"{OPENVERSE_API}/audio/",
                         params={"q": query, "license": "cc0",
                                 "page_size": 5},
                         headers=UA, timeout=30)
        r.raise_for_status()
        results = r.json().get("results", [])
    except Exception as e:
        print("openverse audio failed:", e)
        return []
    for item in results:
        if len(got) >= want:
            break
        url = item.get("url") or ""
        if not url:
            continue
        ext = os.path.splitext(url.split("?")[0])[1] or ".mp3"
        if ext.lower() not in (".mp3", ".ogg", ".wav", ".flac"):
            ext = ".mp3"
        fp = os.path.join(outdir, f"ov-audio{len(got)}{ext}")
        try:
            r = requests.get(url, headers=UA, timeout=120)
            r.raise_for_status()
            if not r.headers.get("Content-Type", "").startswith("audio"):
                raise RuntimeError("not audio")
            if len(r.content) < 50000:
                raise RuntimeError("audio too small")
            with open(fp, "wb") as f:
                f.write(r.content)
            title = item.get("title") or "untitled"
            creator = item.get("creator") or "unknown"
            got.append({"path": fp,
                        "credit": f'"{title}" by {creator} (CC0, Openverse)'})
            print("openverse audio:", fp)
        except Exception as e:
            print("openverse audio download failed:", e)
            if os.path.exists(fp):
                os.remove(fp)
    return got


def fetch_cloudflare_images(query, outdir, want=3):
    """Cloudflare Workers AI — FLUX-1-schnell image generation (free
    tier ~50-200 images/day; KD needs 10/day). ONLY when BOTH
    CLOUDFLARE_ACCOUNT_ID and CLOUDFLARE_API_TOKEN are set; otherwise
    returns [] immediately. Called AFTER Openverse, BEFORE Pollinations.
    Any failure returns what it has (possibly []) and never blocks."""
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID")
    token = os.environ.get("CLOUDFLARE_API_TOKEN")
    if not account or not token or not query:
        return []
    import base64
    import requests
    prompt = (f"cinematic vertical scene, {query}, dramatic moody light, "
              "photorealistic, no text, no people closeup")
    got = []
    for i in range(want):
        fp = os.path.join(outdir, f"cf{len(got)}.jpg")
        try:
            r = requests.post(
                f"https://api.cloudflare.com/client/v4/accounts/{account}"
                "/ai/run/@cf/black-forest-labs/flux-1-schnell",
                headers={"Authorization": f"Bearer {token}"},
                json={"prompt": prompt}, timeout=180)
            r.raise_for_status()
            b64 = (r.json().get("result") or {}).get("image")
            if not b64:
                raise RuntimeError("no image in Cloudflare result")
            raw = base64.b64decode(b64)
            if len(raw) < 25000:
                raise RuntimeError("image too small")
            with open(fp, "wb") as f:
                f.write(raw)
            got.append(fp)
            print("cloudflare image:", fp)
        except Exception as e:
            print("cloudflare image failed:", e)
            if os.path.exists(fp):
                os.remove(fp)
    return got


def _fetch_pexels(query, outdir, want, offset):
    import requests
    r = requests.get(API, headers={"Authorization": os.environ["PEXELS_API_KEY"],
                                   **UA},
                     params={"query": query, "orientation": "portrait",
                             "per_page": 12},
                     timeout=30)
    r.raise_for_status()
    links = [link for v in r.json().get("videos", [])
             if (link := pick_file(v))]
    return _collect(links, outdir, want, offset, "pexels")


def pick_pixabay(video):
    """Pixabay returns size variants (large/medium/small/tiny).
    Prefer a variant tall enough to crop (>=720) without a huge file."""
    variants = []
    for v in (video.get("videos") or {}).values():
        if v.get("url") and (v.get("height") or 0) >= 720:
            variants.append(v)
    if not variants:
        return None
    variants.sort(key=lambda v: (abs((v.get("height") or 0) - 1200),
                                 v.get("size") or 0))
    return variants[0]["url"]


def _fetch_pixabay(query, outdir, want, offset):
    import requests
    r = requests.get("https://pixabay.com/api/videos/",
                     params={"key": os.environ["PIXABAY_API_KEY"],
                             "q": query, "per_page": 12,
                             "video_type": "film"},
                     headers=UA, timeout=30)
    r.raise_for_status()
    links = [link for v in r.json().get("hits", [])
             if (link := pick_pixabay(v))]
    return _collect(links, outdir, want, offset, "pixabay")


def _commons_video_link(info):
    """Best direct file for a Commons video result: mp4/webm only,
    tall enough to crop (>=720). Returns (url, suffix) or None."""
    mime = info.get("mime") or ""
    if mime == "video/mp4":
        suffix = ".mp4"
    elif mime == "video/webm":
        suffix = ".webm"
    else:
        return None
    if (info.get("width") or 0) < 720 or not info.get("url"):
        return None
    return (info["url"], suffix)


def _fetch_commons_video(query, outdir, want, offset):
    """Wikimedia Commons video (free, NO key) — real CC clips of the
    subject (nature, science, history footage). Same search API as the
    photos, filetype:video."""
    import requests
    params = {
        "action": "query", "format": "json", "generator": "search",
        "gsrnamespace": 6, "gsrsearch": f"{query} filetype:video",
        "gsrlimit": 12, "prop": "imageinfo",
        "iiprop": "url|size|mime",
    }
    r = requests.get("https://commons.wikimedia.org/w/api.php",
                     params=params, headers=UA, timeout=30)
    r.raise_for_status()
    pages = r.json().get("query", {}).get("pages", {})
    links = []
    for p in sorted(pages.values(), key=lambda x: x.get("index", 99)):
        info = (p.get("imageinfo") or [{}])[0]
        link = _commons_video_link(info)
        if link:
            links.append(link)
    return _collect(links, outdir, want, offset, "commons-video")


def _archive_pick_file(files):
    """Smallest usable mp4 in an Internet Archive item's file list —
    prefer the _512kb.mp4 derivative (small, made for streaming),
    else the smallest .mp4 overall. Returns the file name or None."""
    mp4s = [f for f in (files or [])
            if (f.get("name") or "").lower().endswith(".mp4")
            and (f.get("size") or 0) > 100_000]
    if not mp4s:
        return None
    for f in mp4s:
        if f["name"].lower().endswith("_512kb.mp4"):
            return f["name"]
    mp4s.sort(key=lambda f: f.get("size") or 0)
    return mp4s[0]["name"]


def _fetch_archive(query, outdir, want, offset):
    """Internet Archive (free, NO key) — public-domain films and
    documentaries. advancedsearch finds items, then each item's
    metadata gives the downloadable mp4. Best for history/facts
    topics; modern subjects rarely have footage here."""
    import requests
    r = requests.get("https://archive.org/advancedsearch.php",
                     params={"q": f"{query} AND mediatype:(movies)",
                             "fl[]": "identifier", "rows": 10,
                             "output": "json"},
                     headers=UA, timeout=30)
    r.raise_for_status()
    ids = [d.get("identifier") for d in
           r.json().get("response", {}).get("docs", [])]
    links = []
    for ident in ids:
        if not ident:
            continue
        try:
            m = requests.get(f"https://archive.org/metadata/{ident}",
                             headers=UA, timeout=30)
            m.raise_for_status()
            name = _archive_pick_file(m.json().get("files"))
            if name:
                links.append(
                    (f"https://archive.org/download/{ident}/{name}", ".mp4"))
        except Exception as e:
            print(f"archive metadata failed ({ident}):", e)
        if len(links) >= want:
            break
    return _collect(links, outdir, want, offset, "archive")


def fetch_clips(query, outdir, want=3, prefer_clips=False):
    """Providers in order: Pexels (when its key exists), Pixabay (when
    its key exists), then the two FREE no-key providers — Wikimedia
    Commons video and Internet Archive. prefer_clips (facts/history
    topics) asks for one more clip. Any provider failing just means
    fewer clips — never an exception."""
    if not query:
        return []
    if prefer_clips:
        want = max(want, 4)
    got = []
    for env, fn in (("PEXELS_API_KEY", _fetch_pexels),
                    ("PIXABAY_API_KEY", _fetch_pixabay)):
        if len(got) >= want:
            break
        if not os.environ.get(env):
            continue
        try:
            got += fn(query, outdir, want - len(got), len(got))
        except Exception as e:
            print(f"{env} provider failed: {e}")
    for fn in (_fetch_commons_video, _fetch_archive):
        if len(got) >= want:
            break
        try:
            got += fn(query, outdir, want - len(got), len(got))
        except Exception as e:
            print(f"free clip provider {fn.__name__} failed: {e}")
    return got
