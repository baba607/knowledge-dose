#!/usr/bin/env python3
"""Dynamic metadata — title, caption, description, tags, hashtags —
generated per video by Gemini, from the video's own script.

Why: fixed pools rotate blindly; metadata written FOR this story (its
places, names, questions) is what search and suggestions actually match.
A best-effort look at YouTube's most-popular Education titles in India
is passed as flavour — never copied, and ignored when unavailable.

Safety rails (channel rules): the prompt forbids claims that are not in
the script and forbids clickbait lies; the output is validated in code
(lengths, counts, shapes). ANY failure — no GEMINI_API_KEY, API error,
bad JSON, failed validation — returns None and the caller falls back to
the deterministic rotation in run.py. Metadata can never block a post.
"""
import json
import os
import re

API = "https://generativelanguage.googleapis.com/v1beta/models"
GROQ_API = "https://api.groq.com/openai/v1/chat/completions"

# Model names ROT: providers retire models without asking (2026-11-03:
# gemini-2.0-flash AND llama-3.3-70b-versatile both started returning
# 404 the same week, silently disabling every AI feature). Never depend
# on one name — env override first, then current models. Retired names
# were REMOVED 2026-11-04: keeping gemini-2.0-flash last in the chain
# made its 404 the only error the log showed, hiding why the live
# models had failed. Every model's failure is now printed by name.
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


def _groq_json(prompt):
    """Groq (free tier) — the backup brain when Gemini is unavailable."""
    import requests
    last = None
    for model in GROQ_MODELS:
        try:
            r = requests.post(GROQ_API,
                              headers={"Authorization":
                                       f"Bearer {os.environ['GROQ_API_KEY']}"},
                              json={"model": model,
                                    "messages": [{"role": "user",
                                                  "content": prompt}],
                                    "temperature": 0.7},
                              timeout=60)
            r.raise_for_status()
            text = r.json()["choices"][0]["message"]["content"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                          flags=re.M).strip()
            return json.loads(text)
        except Exception as e:
            resp = getattr(e, "response", None)
            print(f"gen_meta: groq model {model} failed: {e}",
                  (resp.text[:200] if resp is not None else ""))
            last = e
    raise last


def _gemini_json(prompt):
    import requests
    key = os.environ["GEMINI_API_KEY"]
    last = None
    for model in GEMINI_MODELS:
        try:
            r = requests.post(f"{API}/{model}:generateContent",
                              params={"key": key},
                              json={"contents": [{"parts": [{"text": prompt}]}],
                                    "generationConfig": {
                                        "temperature": 0.7,
                                        "responseMimeType": "application/json"}},
                              timeout=60)
            r.raise_for_status()
            text = r.json()["candidates"][0]["content"]["parts"][0]["text"]
            text = re.sub(r"^```(?:json)?|```$", "", text.strip(),
                          flags=re.M).strip()
            return json.loads(text)
        except Exception as e:
            resp = getattr(e, "response", None)
            print(f"gen_meta: gemini model {model} failed: {e}",
                  (resp.text[:200] if resp is not None else ""))
            last = e
    raise last


def _trending_hint():
    """Best-effort: titles of today's most-popular IN Education videos.
    Returns '' on any problem — flavour only, never a dependency."""
    try:
        import requests
        r = requests.post("https://oauth2.googleapis.com/token", data={
            "client_id": os.environ["YOUTUBE_CLIENT_ID"],
            "client_secret": os.environ["YOUTUBE_CLIENT_SECRET"],
            "refresh_token": os.environ["YOUTUBE_REFRESH_TOKEN"],
            "grant_type": "refresh_token",
        }, timeout=30)
        r.raise_for_status()
        access = r.json()["access_token"]
        r = requests.get("https://www.googleapis.com/youtube/v3/videos",
                         params={"part": "snippet", "chart": "mostPopular",
                                 "regionCode": "IN", "videoCategoryId": "27",
                                 "maxResults": "10"},
                         headers={"Authorization": f"Bearer {access}"},
                         timeout=30)
        r.raise_for_status()
        titles = [it["snippet"]["title"] for it in r.json().get("items", [])]
        return " / ".join(titles)
    except Exception:
        return ""


def _prompt(topics, topic, trending, keywords=None, category=None,
            safety_notes=None):
    slot_hi = "सुबह का ज्ञान" if topic["slot"] == "morning" else "रहस्य ज्ञान"
    trend_line = (f"\nAaj India me Education category ke popular titles (sirf andaz ke liye, copy bilkul mat karna): {trending}"
                  if trending else "")
    kw_line = (f"\nLog YouTube/Google/Bing par asal me ye khojte hain (asal search data, keyword_research se): {' | '.join(keywords)} — inme se jo is kahani par sach me fit baithe unhe tags/hashtags me swabhavik roop se istemal karo; jo fit na baithe use zabardasti mat ghusedo, aur in shabdon se script se bahar ka koi dawa mat banao."
               if keywords else "")
    safety_block = ""
    if category == "health":
        try:
            from verify import MEDICAL_DISCLAIMER
        except Exception:
            MEDICAL_DISCLAIMER = ("Ye jankari sirf awareness ke liye hai, "
                                  "ilaaj ke liye doctor se salah lein.")
        safety_block = (f"\nMEDICAL SAFETY (lazmi): title/caption/description "
                        f"me koi dose, khud-ilaaj, diagnosis ya treatment "
                        f"claim nahi — sirf awareness. Description ke ant "
                        f"me ye disclaimer lazmi jodo: \"{MEDICAL_DISCLAIMER}\"")
    elif category == "facts":
        safety_block = ("\nFACTS (lazmi): koi fake, badha-chadha kar ya bina "
                        "verify wala claim nahi — jo script me nahi hai woh "
                        "metadata me nahi.")
    if safety_notes:
        safety_block += f"\nVerification notes: {safety_notes}"
    return f"""Tum ek Hindi YouTube channel "Knowledge Dose" ke SEO expert ho. Neeche ek Shorts video ki script di hai ({slot_hi} series). Isi video ke liye metadata banao.

Hook: {topic['hook']}
Draft title: {topic['title']}
Description extra: {topic['desc_extra']}
Script: {topic['script']}{trend_line}{kw_line}{safety_block}

SIRF ek JSON object do (koi extra text nahi):
{{"yt_title": "...", "caption": "...", "description": "...", "tags": ["...", ...], "hashtags": ["#...", ...], "question": "..."}}

NIYAM (lazmi):
- yt_title: Devanagari Hindi me, 90 characters se kam, script ke sach par based — jo baat script me nahi hai woh title me daalna MANA hai, jhootha clickbait MANA hai. Ant me "| Knowledge Dose" jodo.
- tags: 15-20 search phrases — is kahani ke sthan, naam, prashn par. Upar diye asal search shabdon ko pehle prathmikta do. Devanagari Hindi + Hinglish + English ka mix.
- hashtags: 5-8, pehla #KnowledgeDose ho.
- caption: pehli line hook wali ho, phir 2-3 chhoti lines, ant me ye line bilkul aisi: "{topics['outro_line']}" aur phir hashtags.
- description: 3-5 lines — kahani ka saar aur ek sawal jo comment ke liye uksaye, ant me hashtags.
- question: ek chhota sawal (1 line) jo is video par pehle comment ke roop me lagega aur logon ko jawab dene par uksayega — is kahani se juda ho, "?" par khatm ho."""


def _clean_tags(raw):
    tags, seen = [], set()
    for t in raw or []:
        t = str(t).strip().lstrip("#")
        if t and t.lower() not in seen:
            seen.add(t.lower())
            tags.append(t)
    while tags and len(", ".join(tags)) > 480:
        tags.pop()
    return tags


def _clean_hashtags(raw):
    tags, seen = [], set()
    for t in raw or []:
        t = "#" + str(t).strip().lstrip("#").replace(" ", "")
        if re.fullmatch(r"#[\w\u0900-\u097F]+", t, flags=re.UNICODE) and t.lower() not in seen:
            seen.add(t.lower())
            tags.append(t)
    if "#KnowledgeDose" not in tags:
        tags.insert(0, "#KnowledgeDose")
    return tags[:8]


def _validate(raw, topics):
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("yt_title") or "").strip()
    if not (10 <= len(title) <= 100):
        return None
    if "Knowledge Dose" not in title and len(title) <= 84:
        title += " | Knowledge Dose"
    tags = _clean_tags(raw.get("tags"))
    if len(tags) < 5:
        return None
    hashtags = _clean_hashtags(raw.get("hashtags"))
    if len(hashtags) < 3:
        return None
    caption = str(raw.get("caption") or "").strip()
    description = str(raw.get("description") or "").strip()
    if len(caption) < 40 or len(description) < 40:
        return None
    if "#KnowledgeDose" not in caption:
        caption += "\n" + " ".join(hashtags)
    if "#KnowledgeDose" not in description:
        description += "\n" + " ".join(hashtags)
    meta = {"yt_title": title, "caption": caption,
            "description": description, "yt_tags": tags}
    q = str(raw.get("question") or "").strip()
    if 10 <= len(q) <= 160:
        meta["question"] = q
    return meta


def _keyword_hint(topic):
    """Real searched phrases for this topic (keyword_research) —
    data for the prompt, [] on any problem. Never raises."""
    try:
        import keyword_research
        found = keyword_research.research(topic)
        if found:
            print(f"gen_meta: keyword hints {len(found)} mile")
        return found
    except Exception:
        return []


def _ensure_keywords(meta, keywords):
    """Safety net: agar AI ne asal search phrases me se koi istemal hi
    nahi kiya, to video ke title/description se milte-julte 1-2 phrase
    tags me jod do (480-char budget ke andar, _clean_tags se). Tags
    search phrases hote hain — ye koi naya dawa nahi banata. Kuch fit
    na ho to meta jaisa hai waisa rehta hai."""
    if not keywords:
        return meta
    text = (meta.get("yt_title", "") + " "
            + meta.get("description", "")).lower()
    tags = list(meta.get("yt_tags") or [])
    have = " | ".join(tags).lower()
    # Galat-iraade wale shabd: log in shabdon se film/gaana dhundte
    # hain — itihaas ki kahani ke tags me inka kaam nahi (AI khud
    # chaahe to prompt me manaahi pehle se hai; ye sirf safety-net ki
    # kasauti hai).
    wrong_intent = {"मूवी", "फिल्म", "एपिसोड", "गाना", "movie", "film",
                    "episode", "song", "download", "डाउनलोड"}
    added = 0
    for kw in keywords:
        if added >= 2:
            break
        k = str(kw).strip()
        if not k or k.lower() in have:
            continue
        if wrong_intent & set(k.lower().split()):
            continue
        toks = [t for t in re.split(r"\s+", k.lower()) if len(t) >= 3]
        if toks and sum(1 for t in toks if t in text) \
                >= max(1, len(toks) // 2):
            tags.append(k)
            have += " | " + k.lower()
            added += 1
    if added:
        meta["yt_tags"] = _clean_tags(tags)
        print(f"gen_meta: {added} asal search phrase tags me jude")
    return meta


def generate(topics, topic, category=None, safety_notes=None):
    """Returns {yt_title, caption, description, yt_tags} or None.
    Provider chain: Gemini, then Groq (both free), then None —
    the caller falls back to deterministic rotation. Never raises.
    `category` / `safety_notes` (from the topic DB) inject the
    medical-safety rules and disclaimer requirement for health topics
    and the accuracy floor for facts topics into the prompt."""
    keywords = _keyword_hint(topic)
    prompt = _prompt(topics, topic, _trending_hint(), keywords,
                     category=category, safety_notes=safety_notes)
    providers = []
    if os.environ.get("GEMINI_API_KEY"):
        providers.append(("Gemini", _gemini_json))
    if os.environ.get("GROQ_API_KEY"):
        providers.append(("Groq", _groq_json))
    if not providers:
        print("gen_meta: no AI key set — fallback metadata")
        return None
    for name, fn in providers:
        try:
            meta = _validate(fn(prompt), topics)
            if meta is not None:
                print(f"gen_meta: {name} metadata ready")
                return _ensure_keywords(meta, keywords)
            print(f"gen_meta: {name} output failed validation")
        except Exception as e:
            print(f"gen_meta: {name} failed ({e})")
    print("gen_meta: all providers failed — fallback metadata")
    return None
