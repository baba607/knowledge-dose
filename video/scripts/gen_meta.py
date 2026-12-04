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


def _openrouter_json(prompt):
    """OpenRouter free models — third brain when Gemini and Groq both
    fail. Single attempt (like Groq here); the daily cap (20 calls)
    and model choice live in openrouter.py."""
    import openrouter
    try:
        return openrouter.chat_json(prompt, temperature=0.7)
    except Exception as e:
        resp = getattr(e, "response", None)
        print(f"gen_meta: openrouter failed: {e}",
              (resp.text[:200] if resp is not None else ""))
        raise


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
    slot_tag = "#SubahKaGyaan" if topic["slot"] == "morning" else "#RahasyaGyaan"
    trend_line = (f"\nAaj India me Education category ke popular titles (sirf andaz ke liye, copy bilkul mat karna): {trending}"
                  if trending else "")
    kw_line = (f"\nMAIN KEYWORD (is video ka sabse important search phrase, asal search data se): {keywords[0]}"
               f"\nLog YouTube/Google/Bing par asal me ye khojte hain (asal search data, keyword_research se): {' | '.join(keywords)} — inme se jo is kahani par sach me fit baithe unhe title/tags/hashtags me swabhavik roop se istemal karo; jo fit na baithe use zabardasti mat ghusedo, aur in shabdon se script se bahar ka koi dawa mat banao."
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
{{"yt_title": "...", "yt_description": "...", "yt_tags": ["...", ...],
  "ig_caption": "...", "fb_caption": "...",
  "caption": "...", "description": "...",
  "hashtags": ["#...", ...], "ig_hashtags": ["#...", ...], "fb_hashtags": ["#...", ...],
  "keywords": ["...", ...], "question": "..."}}

NIYAM (lazmi):
- yt_title: Devanagari Hindi me, MAIN KEYWORD (upar diya ho to, warna kahani ka sabse important phrase) se shuru ho — YouTube search me title ke pehle shabd sabse zyada matter karte hain. Target 60 characters ya kam (search me ~60 characters poore dikhte hain), hard limit 90. "| Knowledge Dose" sirf tabhi jodo jab 60 ke andar fit ho. Curiosity gap aur numbers sirf tabhi jab script me sach me hon — jo baat script me nahi hai woh title me daalna MANA hai, jhootha clickbait MANA hai.
- keywords: is video ke main keyword + 4-7 related/audience search phrases — sab is kahani par fit baithne wale hon. Pehla keyword MAIN KEYWORD hi ho (upar diya ho to wahi, warna kahani ka sabse important phrase).
- tags (yt_tags): 15-20 search phrases — is kahani ke sthan, naam, prashn par. Pehle 2-3 asal search phrases tags me shabd-shabd (verbatim) aane chahiye jab kahani par fit baithein. Devanagari Hindi + Hinglish + English ka mix.
- hashtags: 5-8, is order me: (1) #KnowledgeDose pehla; (2) 2-3 is kahani ke apne shabdon/naamon se (topic-specific — har video me alag); (3) 1-2 upar diye asal search phrases se bane; (4) slot tag {slot_tag}. Ek hi hashtag set har video par chipkana MANA hai.
- ig_hashtags: Instagram ke liye 8-12 hashtags, is order me: (1) #KnowledgeDose pehla; (2) 4-5 is kahani ke apne shabdon/naamon se; (3) 1-2 asal search phrases se bane; (4) slot tag {slot_tag}. Ye set fb_hashtags se ALAG hona chahiye — ek hi list dono jagah chipkana MANA hai.
- fb_hashtags: Facebook ke liye SIRF 2-5 hashtags — Facebook par zyada hashtags reach ghataate hain. Sirf: #KnowledgeDose, 1-2 is kahani ke apne shabd, slot tag {slot_tag} (zyada se zyada).
- caption: pehli line hook wali ho, phir 2-3 chhoti lines, ant me ye line bilkul aisi: "{topics['outro_line']}" aur phir hashtags. (Ye generic caption hai — Threads aur purani entries ke liye.)
- ig_caption: PEHLI LINE me main keyword + hook lazmi, phir 2-3 chhoti lines, ant me outro line, phir ig_hashtags. Instagram par pehli line hi feed me dikhti hai — keyword wahi hona chahiye.
- fb_caption: PEHLI LINE me main keyword + hook lazmi, phir 2-3 conversational lines (jaise dost se baat kar rahe ho), ant me outro line, phir fb_hashtags (2-5 hi).
- yt_description: PEHLI LINE me main keyword + hook lazmi (YouTube/Google search me sirf pehli 2 lines dikhti hain). Phir 2-3 lines kahani ka saar, phir ek sawal jo comment ke liye uksaye, ant me 3-5 hashtags.
- description: yt_description jaisi hi, 3-5 lines — kahani ka saar aur ek sawal jo comment ke liye uksaye, ant me hashtags.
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


def _strip_trailing_tag_lines(text):
    """Caption/description ke ant se hashtag-only lines hatao (taaki
    platform ki apni hashtag list wahan chipkayi ja sake). Body bilkul
    waisi ki waisi rehti hai — sirf aakhiri hashtag wali lines jaati
    hain."""
    lines = (text or "").rstrip().split("\n")
    while lines:
        toks = lines[-1].split()
        if toks and all(t.startswith("#") for t in toks):
            lines.pop()
        else:
            break
    return "\n".join(lines).rstrip()


def _with_tag_line(caption, tags):
    """Body + ek aakhiri line me platform ke hashtags. Tags khaali hon
    to body waisi ki waisi."""
    body = _strip_trailing_tag_lines(caption)
    if not tags:
        return body
    return body + "\n" + " ".join(tags)


def _platform_hashtags(raw_list, fallback_list, cap):
    """Platform ki hashtag list: AI ki list ho to wahi (saaf ki hui,
    cap tak), na ho to generic hashtags list se. #KnowledgeDose hamesha
    pehla — _clean_hashtags ye guarantee karta hai."""
    tags = _clean_hashtags(raw_list)
    if not tags:
        tags = _clean_hashtags(fallback_list)
    return tags[:cap]


def _validate(raw, topics, keywords=None):
    if not isinstance(raw, dict):
        return None
    title = str(raw.get("yt_title") or "").strip()
    if not (10 <= len(title) <= 100):
        return None
    if "Knowledge Dose" not in title and len(title) <= 84:
        title += " | Knowledge Dose"
    tags = _clean_tags(raw.get("yt_tags") or raw.get("tags"))
    if len(tags) < 5:
        return None
    hashtags = _clean_hashtags(raw.get("hashtags"))
    if len(hashtags) < 3:
        return None
    # Topic-specific hashtag lazmi: brand/slot/pool wale tags har video
    # par ek jaise hote — kam se kam ek hashtag is kahani ka apna hona
    # chahiye, warna metadata reject (caller fallback use karega).
    generic = {t.lower() for t in topics.get("common_hashtags", [])}
    for pool in (topics.get("hashtag_pools") or {}).values():
        generic |= {t.lower() for t in pool}
    generic |= {"#knowledgedose", "#subahkagyaan", "#rahasyagyaan"}
    if not any(h.lower() not in generic for h in hashtags):
        return None
    caption = str(raw.get("caption") or "").strip()
    description = str(raw.get("description") or "").strip()
    if len(caption) < 40 or len(description) < 40:
        return None
    if "#KnowledgeDose" not in caption:
        caption += "\n" + " ".join(hashtags)
    if "#KnowledgeDose" not in description:
        description += "\n" + " ".join(hashtags)
    # Per-platform fields: AI ne diye hon to wahi, na diye hon to
    # generic caption/description se degrade (purana AI output ya
    # aadha output — kabhi reject nahi, sirf degrade). Hashtag lines
    # platform ki apni list se dobara banti hain, taaki caption ka text
    # aur list kabhi alag na hon; FB par 5 se zyada hashtags nahi.
    ig_tags = _platform_hashtags(raw.get("ig_hashtags"), hashtags, 12)
    fb_tags = _platform_hashtags(raw.get("fb_hashtags"), hashtags, 5)
    ig_caption = str(raw.get("ig_caption") or "").strip()
    if len(ig_caption) < 40:
        ig_caption = caption
    ig_caption = _with_tag_line(ig_caption, ig_tags)
    fb_caption = str(raw.get("fb_caption") or "").strip()
    if len(fb_caption) < 40:
        fb_caption = caption
    fb_caption = _with_tag_line(fb_caption, fb_tags)
    yt_description = str(raw.get("yt_description") or "").strip()
    if len(yt_description) < 40:
        yt_description = description
    ai_keywords = []
    for k in raw.get("keywords") or []:
        k = str(k).strip()
        if k and k.lower() not in {x.lower() for x in ai_keywords}:
            ai_keywords.append(k)
    ai_keywords = ai_keywords[:8]
    main_keyword = (str(keywords[0]).strip() if keywords else "") or \
        (ai_keywords[0] if ai_keywords else "")
    meta = {"yt_title": title, "caption": caption,
            "description": description, "yt_tags": tags,
            "main_keyword": main_keyword,
            "keywords": ai_keywords or [str(k) for k in (keywords or [])][:8],
            "ig_caption": ig_caption, "fb_caption": fb_caption,
            "yt_description": yt_description,
            "ig_hashtags": ig_tags, "fb_hashtags": fb_tags}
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


def _fits(k, text):
    """Kya ye search phrase is kahani par fit baithta hai — uske
    aadhe se zyada significant shabd title/description (ya topic ke
    title/hook) me aate hon. Tags search phrases hote hain — ye koi
    naya dawa nahi banata."""
    toks = [t for t in re.split(r"\s+", k.lower()) if len(t) >= 3]
    return bool(toks) and sum(1 for t in toks if t in text) \
        >= max(1, len(toks) // 2)


def _ensure_keywords(meta, keywords, topic=None):
    """Safety net: agar AI ne asal search phrases me se koi istemal hi
    nahi kiya, to video ke title/description se milte-julte phrase
    tags me jod do (480-char budget ke andar, _clean_tags se). #1 hint
    (main keyword) fit baithe to lazmi aata hai — tags ke AAGE joda
    jata hai, kyunki 480-char trim peeche se kaat-ta hai. Uske baad 2
    aur fitting phrases. Kuch fit na ho to meta jaisa hai waisa rehta
    hai."""
    if not keywords:
        return meta
    text = (meta.get("yt_title", "") + " "
            + meta.get("description", ""))
    if topic is not None:
        text += " " + str(topic.get("title") or "") \
                + " " + str(topic.get("hook") or "")
    text = text.lower()
    tags = list(meta.get("yt_tags") or [])
    have = " | ".join(tags).lower()
    # Galat-iraade wale shabd: log in shabdon se film/gaana dhundte
    # hain — itihaas ki kahani ke tags me inka kaam nahi (AI khud
    # chaahe to prompt me manaahi pehle se hai; ye sirf safety-net ki
    # kasauti hai).
    wrong_intent = {"मूवी", "फिल्म", "एपिसोड", "गाना", "movie", "film",
                    "episode", "song", "download", "डाउनलोड"}

    def _ok(k):
        if not k or k.lower() in have:
            return False
        if wrong_intent & set(k.lower().split()):
            return False
        return _fits(k, text)

    added = 0
    first = str(keywords[0]).strip()
    if _ok(first):
        tags.insert(0, first)
        have += " | " + first.lower()
        added += 1
    for kw in keywords[1:]:
        if added >= 3:
            break
        k = str(kw).strip()
        if _ok(k):
            tags.append(k)
            have += " | " + k.lower()
            added += 1
    if added:
        meta["yt_tags"] = _clean_tags(tags)
        print(f"gen_meta: {added} asal search phrase tags me jude")
    return meta


_BRAND_SLOT_TAGS = {"#knowledgedose", "#subahkagyaan", "#rahasyagyaan"}
_CATEGORY_PHRASE = {"health": "health tips hindi",
                    "tech": "tech news hindi",
                    "daily": "daily life tips hindi",
                    "facts": "interesting facts hindi"}


_DEVA_TO_LATIN = {
    # Devanagari consonants -> Roman skeleton sounds. AI aksar Devanagari
    # shabdon ke Roman hashtag likhta hai (#Shahad) — skeleton match se
    # woh traceable rehta hai, bina transliteration library ke.
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "ch", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v",
    "श": "sh", "ष": "sh", "स": "s", "ह": "h",
    "क्ष": "ksh", "त्र": "tr", "ज्ञ": "gy",
}


def _deva_skeleton(word):
    """Devanagari shabd ka consonant skeleton: शहद -> 'shhd'
    (matra/virama/anusvara chhodkar, sirf vyanjan)."""
    out = []
    for ch in word:
        if ch == "\u093c":  # nukta — pichle vyanjan ke saath, skip
            continue
        if ch in _DEVA_TO_LATIN:
            out.append(_DEVA_TO_LATIN[ch])
    return "".join(out)


def _latin_skeleton(word):
    """Roman shabd ka consonant skeleton: shahad -> 'shhd' (vowels
    hatakar; Roman 'c' aam taur par क hota hai, isliye 'k')."""
    w = word.lower().replace("c", "k")
    return "".join(ch for ch in w if ch not in "aeiou")


def _trace_words(topic, keywords, category=None):
    """Is video ke apne shabd: title + hook + desc_extra + FULL script +
    keywords + category phrase. Hashtag/tag ka har shabd isi set se
    milna chahiye — bahar ka shabd matlab unrelated metadata.
    Returns (words, squashed, skeletons): skeletons Devanagari shabdon
    ke consonant skeleton hain, taaki Roman transliteration wale tags
    (#Shahad) bhi traceable rahen."""
    text = " ".join([str(topic.get("title") or ""),
                     str(topic.get("hook") or ""),
                     str(topic.get("desc_extra") or ""),
                     str(topic.get("script") or "")]
                    + [str(k) for k in (keywords or [])])
    words = set(re.findall(r"[\u0900-\u097F]{2,}|[a-zA-Z]{2,}",
                           text.lower()))
    cat = _CATEGORY_PHRASE.get((category or "").strip().lower())
    if cat:
        words |= set(cat.split())
    squashed = set()
    for k in (keywords or []):
        s = re.sub(r"[^0-9a-z\u0900-\u097F]", "", str(k).lower())
        if len(s) >= 3:
            squashed.add(s)
    skeletons = set()
    for w in words:
        if re.search(r"[\u0900-\u097F]", w):
            sk = _deva_skeleton(w)
            if len(sk) >= 2:
                skeletons.add(sk)
    return words, squashed, skeletons


def _word_ok(w, words, squashed, skeletons):
    """Ek shabd is video se juda hai ya nahi: seedha shabd, keyword
    phrase ka squashed roop, ya Roman transliteration (skeleton).
    Plural roop (symptoms -> symptom) bhi chalta hai."""
    low = str(w).lower()
    if low in words or low in squashed:
        return True
    if low.endswith("s") and len(low) > 3:
        if low[:-1] in words or low[:-1] in squashed:
            return True
    sk = _latin_skeleton(low)
    if len(sk) >= 2 and sk in skeletons:
        return True
    if low.endswith("s") and len(low) > 3:
        sk = _latin_skeleton(low[:-1])
        return len(sk) >= 2 and sk in skeletons
    return False


def _split_camel(s):
    """#HighBP -> [high, bp]; #Shahad -> [shahad]."""
    return [p.lower() for p in
            re.findall(r"[A-Z]+(?![a-z])|[A-Z][a-z]+|[a-z]+|[0-9]+", s)]


def _tag_traceable(tag, words, squashed, skeletons=None):
    """Hashtag is video se juda hai ya nahi: brand/slot hamesha allowed;
    warna hashtag ka shabd (ya camelCase ke saare hisse) is video ke
    shabdon me hona chahiye, ya poora hashtag kisi keyword phrase ka
    squashed roop ho."""
    t = str(tag).strip().lstrip("#")
    if not t:
        return False
    low = t.lower()
    if "#" + low in _BRAND_SLOT_TAGS:
        return True
    if low in words or low in squashed:
        return True
    # CamelCase split ORIGINAL case se — lowercase karne ke baad
    # boundaries khatm ho jaati hain (#HighBP -> highbp ek shabd).
    parts = _split_camel(t)
    skeletons = skeletons or set()
    if parts and all(_word_ok(p, words, squashed, skeletons)
                     for p in parts if len(p) >= 2):
        return True
    return re.sub(r"[^0-9a-z\u0900-\u097F]", "", low) in squashed


def _phrase_traceable(phrase, words, squashed, skeletons=None):
    """Tag (phrase) is video se juda hai ya nahi: aadhe se zyada
    significant shabd is video ke shabdon me hon, ya poora phrase kisi
    keyword phrase ka squashed roop ho. Brand/slot phrases allowed."""
    p = str(phrase).strip().lstrip("#")
    if not p:
        return False
    low = p.lower()
    if "#" + re.sub(r"\s+", "", low) in _BRAND_SLOT_TAGS:
        return True
    if re.sub(r"[^0-9a-z\u0900-\u097F]", "", low) in squashed:
        return True
    toks = [t for t in re.split(r"\s+", low) if len(t) >= 2]
    if not toks:
        return low in words
    skeletons = skeletons or set()
    hits = sum(1 for t in toks
               if _word_ok(t, words, squashed, skeletons))
    return hits >= max(1, len(toks) // 2)


def _dedupe_keep_order(items):
    seen, out = set(), []
    for it in items:
        if str(it).lower() not in seen:
            seen.add(str(it).lower())
            out.append(it)
    return out


def _starts_with_keyword(title, keyword):
    """Title main keyword se shuru hai ya nahi — poora keyword, ya
    uska pehla significant shabd (e.g. 'high bp ke lakshan' ke liye
    'high')."""
    t = (title or "").lower().strip()
    k = (keyword or "").lower().strip()
    if not k:
        return True
    if t.startswith(k):
        return True
    toks = [w for w in re.split(r"\s+", k) if len(w) >= 3]
    return bool(toks) and t.startswith(toks[0])


def _verify_seo(meta, topic, keywords=None, category=None,
                thumbnail_text=None):
    """Pre-publish SEO check + repair. Title keyword se shuru na ho to
    prepend karo (90 chars ke andar fit ho to); unrelated
    hashtags/tags hatao; duplicates hatao; IG aur FB ke hashtag sets
    ek jaise hon to FB ko brand+slot+pehla topic tag tak chhota karo.
    Repairs log hote hain. Ye function kabhi raise nahi karta — caller
    verify_seo() use kare jo har exception ko warning me badal deta
    hai. Post kabhi nahi rukti."""
    meta = dict(meta)
    kws = [str(k) for k in (meta.get("keywords") or [])] or \
        [str(k) for k in (keywords or [])]
    mk = str(meta.get("main_keyword") or (kws[0] if kws else "")).strip()
    words, squashed, skeletons = _trace_words(topic, kws, category)
    fixes = []
    # (a) Title main keyword se shuru ho.
    title = str(meta.get("yt_title") or "").strip()
    if mk and title and not _starts_with_keyword(title, mk):
        if len(mk) + 3 + len(title) <= 90:
            meta["yt_title"] = f"{mk} — {title}"
            fixes.append("title: keyword prepended")
        else:
            fixes.append("title: keyword missing, too long to prepend")
    if title and len(title) > 90:
        fixes.append("title: over 90 chars (left as-is)")
    # (b)+(d) Hashtags: sirf traceable + deduped; IG cap 12, FB cap 5.
    for key, cap in (("ig_hashtags", 12), ("fb_hashtags", 5)):
        tags = meta.get(key)
        if tags is None:
            continue
        kept = _dedupe_keep_order(
            [t for t in tags if _tag_traceable(t, words, squashed, skeletons)])
        if not kept:
            kept = ["#KnowledgeDose"]
        if len(kept) > cap:
            kept = kept[:cap]
        if kept != list(tags):
            fixes.append(f"{key}: {len(tags)} -> {len(kept)}")
        meta[key] = kept
    # (e) IG aur FB ke hashtag sets ek jaise na hon.
    ig = {str(t).lower() for t in (meta.get("ig_hashtags") or [])}
    fb = {str(t).lower() for t in (meta.get("fb_hashtags") or [])}
    if ig and fb and ig == fb:
        kept = [t for t in (meta.get("fb_hashtags") or [])
                if str(t).lower() in _BRAND_SLOT_TAGS]
        for t in (meta.get("fb_hashtags") or []):
            if len(kept) >= 3:
                break
            if str(t).lower() not in _BRAND_SLOT_TAGS \
                    and str(t).lower() not in {x.lower() for x in kept}:
                kept.append(t)
        meta["fb_hashtags"] = kept[:3]
        fixes.append("fb_hashtags: identical to IG, trimmed to brand+slot+topic")
    # Captions ki trailing hashtag lines dobara banao (filtered lists se).
    for cap_key, tag_key in (("ig_caption", "ig_hashtags"),
                             ("fb_caption", "fb_hashtags")):
        cap = meta.get(cap_key)
        if cap:
            meta[cap_key] = _with_tag_line(
                cap, meta.get(tag_key) or [])
    # Generic caption ki hashtags bhi filter karo.
    if meta.get("caption"):
        found = re.findall(r"#[\w\u0900-\u097F]+", meta["caption"])
        kept = _dedupe_keep_order(
            [t for t in found if _tag_traceable(t, words, squashed, skeletons)])
        if kept:
            meta["caption"] = _with_tag_line(meta["caption"], kept)
    # YT description ki trailing hashtag line bhi filter karo (ho to).
    if meta.get("yt_description"):
        found = re.findall(r"#[\w\u0900-\u097F]+", meta["yt_description"])
        if found:
            kept = _dedupe_keep_order(
                [t for t in found if _tag_traceable(t, words, squashed, skeletons)])[:5]
            if kept:
                meta["yt_description"] = _with_tag_line(
                    meta["yt_description"], kept)
    # (c) Tags: sirf traceable + deduped; main keyword lazmi pehle.
    tags = meta.get("yt_tags")
    if tags is not None:
        kept = _dedupe_keep_order(
            [t for t in tags if _phrase_traceable(t, words, squashed, skeletons)])
        if mk and not any(str(t).lower() == mk.lower() for t in kept) \
                and _phrase_traceable(mk, words, squashed, skeletons):
            kept.insert(0, mk)
        kept = _clean_tags(kept)
        if kept != list(tags):
            fixes.append(f"yt_tags: {len(tags)} -> {len(kept)}")
        meta["yt_tags"] = kept
    # Description ki pehli line me keyword ho — sirf warning, rewrite
    # nahi (AI ki prose ko code se badalna galat dawa bana sakta hai).
    desc = str(meta.get("yt_description") or meta.get("description") or "")
    if mk and desc:
        first = desc.split("\n")[0].lower()
        if not _starts_with_keyword(first, mk):
            fixes.append("description: first line lacks keyword (left as-is)")
    # Package lint: title + thumbnail as ONE pairing (warning-only —
    # lint kabhi title badalta nahi, post kabhi nahi rokta). The
    # thumbnail overlay text is the topic title (thumbnail.py draws
    # it on the card); None means title-side checks only. Garbage
    # input (no usable title string) skips the lint entirely, so
    # verify_seo still returns such input unchanged.
    if isinstance(meta.get("yt_title"), str) \
            and meta["yt_title"].strip():
        try:
            import package_lint
            lint = package_lint.lint_package(
                meta["yt_title"], thumbnail_text)
            meta["package_lint"] = lint
            for issue in lint["issues"]:
                fixes.append(f"package: {issue}")
            for note in lint["notes"]:
                fixes.append(f"package note: {note}")
        except Exception as e:
            fixes.append(f"package lint skipped ({e})")
    if fixes:
        print("seo check: " + "; ".join(fixes))
    else:
        print("seo check: ok (no repairs)")
    return meta


def verify_seo(meta, topic, keywords=None, category=None,
               thumbnail_text=None):
    """Pre-publish SEO check (see _verify_seo). NEVER raises and NEVER
    blocks a post — worst case it logs a warning and returns the
    metadata unchanged. thumbnail_text is the text drawn on the
    YouTube thumbnail card (the topic title); None means title-side
    package checks only."""
    if not isinstance(meta, dict):
        return meta
    try:
        return _verify_seo(meta, topic, keywords, category,
                           thumbnail_text)
    except Exception as e:
        print(f"[WARN] seo check skipped ({e}) — publishing with "
              "best available metadata")
        return meta


def generate(topics, topic, category=None, safety_notes=None):
    """Returns {yt_title, yt_description, yt_tags, ig_caption,
    fb_caption, caption, description, ig_hashtags, fb_hashtags,
    keywords, main_keyword, question?} or None. Per-platform fields:
    YouTube title/description/tags, Instagram caption (8-12 hashtags),
    Facebook caption (2-5 hashtags) — har platform ke liye alag, ek hi
    copy-paste nahi. main_keyword is the top real searched phrase for
    this video ("" when keyword research found none) — the prompt asks
    the title to lead with it and the description's first line to carry
    it. Provider chain: Gemini, then Groq, then OpenRouter (all free),
    then None — the caller falls back to deterministic rotation.
    Never raises.
    `category` / `safety_notes` (from the topic DB) inject the
    medical-safety rules and disclaimer requirement for health topics
    and the accuracy floor for facts topics into the prompt."""
    keywords = _keyword_hint(topic)
    prompt = _prompt(topics, topic, _trending_hint(), keywords,
                     category=category, safety_notes=safety_notes)
    providers = []
    # OLD vs NEW (2026-12-03): OLD = Gemini -> Groq, then deterministic
    # fallback; NEW = same order + OpenRouter free models third (Gemini
    # primary untouched) — behtar kyunki Gemini down hone par bhi free
    # model se metadata banta hai.
    if os.environ.get("GEMINI_API_KEY"):
        providers.append(("Gemini", _gemini_json))
    if os.environ.get("GROQ_API_KEY"):
        providers.append(("Groq", _groq_json))
    if os.environ.get("OPENROUTER_API_KEY"):
        providers.append(("OpenRouter", _openrouter_json))
    if not providers:
        print("gen_meta: no AI key set — fallback metadata")
        return None
    for name, fn in providers:
        try:
            meta = _validate(fn(prompt), topics, keywords)
            if meta is not None:
                print(f"gen_meta: {name} metadata ready")
                return _ensure_keywords(meta, keywords, topic)
            print(f"gen_meta: {name} output failed validation")
        except Exception as e:
            print(f"gen_meta: {name} failed ({e})")
    print("gen_meta: all providers failed — fallback metadata")
    return None
