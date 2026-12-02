# SEO Sample — high-bp-silent-killer (before / after)

Topic: **High BP — silent killer ke signs aur lifestyle** (health, evening slot).
Demo date: 3 Dec 2026 (odd day → hook-led title). Sample keyword hints used for
the AI prompt (keyword_research se aane wale asal search phrases jaise):
`high bp ke lakshan | high bp symptoms in hindi | bp normal kaise kare`.

Note: local `queue.json` abhi purani Dec 2 queue hai, isliye topic local
`topics_db.json` se liya gaya hai — usme iski script locally khaali hai
(live DB me 1079-char script hai), isliye fallback description me `...`
dikhta hai. Hashtags/tags/title par iska koi asar nahi.

## 1. Fallback path (`run.texts()` + YT tags) — AI fail hone par

AI metadata (Gemini) aksar 503 se fail hota hai, isliye fallback bhi SEO-full
hona chahiye — pehle fallback me har video par ek hi fixed set chipakta tha.

### Title

- BEFORE: `High BP ka koi symptom nahi hota — isiliye ise silent killer kehte hain | Knowledge Dose` (88 chars)
- AFTER: `High BP ka koi symptom nahi hota — isiliye ise silent killer kehte hain | Knowledge Dose` (88 chars — same)
- Explanation: title pehle se hi keyword-first tha ("High BP" se shuru), isliye
  fallback me title same raha. Fallback me day-alternation (stored title /
  hook-led) barkarar hai; sirf tabhi badalta hai jab title generic opener
  ("क्या आप जानते हैं...") se shuru ho — tab hook-led title jeetta hai.
  60-char target AI path (`gen_meta`) me hai, fallback me nahi.

### Hashtags (caption ke ant me)

- BEFORE: `#KnowledgeDose #HindiFacts #Shorts #HiddenWorld #DidYouKnow #ScienceMystery #RahasyaGyaan`
- AFTER: `#KnowledgeDose #HindiFacts #Shorts #High #BP #silent #HiddenWorld #DidYouKnow #RahasyaGyaan`
- Explanation: beech me 3 topic-specific hashtags (`#High #BP #silent`) jud
  gaye — ye is video ke title/hook ke apne shabd hain, har video me alag
  hote hain. Pool rotation ab sirf aakhiri 2 tags bharata hai.

### YouTube tags (fallback)

- BEFORE: `['Knowledge Dose', 'Hindi Facts', 'Gyaan', 'Rahasya']` — har video par ek hi fixed list.
- AFTER: `['High BP — silent killer ke signs aur lifestyle', 'High BP ka koi symptom nahi hota — isiliye ise silent killer kehte hain', 'High', 'BP', 'silent', 'killer', 'signs', 'lifestyle', 'symptom', 'health tips hindi', 'Knowledge Dose', 'rahasya gyaan']`
- Explanation: tags ab is video ke title/hook/category se bane hain (title
  phrase, hook phrase, story words, `health tips hindi`, brand, slot phrase).
  Static list sirf tabhi pad hoti hai jab derivation se 5 se kam tags milen.

## 2. AI path (`gen_meta.py`) — har video ke liye naya prompt

### Prompt — BEFORE (NIYAM)

```
- yt_title: Devanagari Hindi me, 90 characters se kam, script ke sach par based — jo baat script me nahi hai woh title me daalna MANA hai, jhootha clickbait MANA hai. Ant me "| Knowledge Dose" jodo.
- tags: 15-20 search phrases — is kahani ke sthan, naam, prashn par. Upar diye asal search shabdon ko pehle prathmikta do. Devanagari Hindi + Hinglish + English ka mix.
- hashtags: 5-8, pehla #KnowledgeDose ho.
- caption: pehli line hook wali ho, phir 2-3 chhoti lines, ant me ye line bilkul aisi: "रोज़ सुबह 8 बजे नया ज्ञान, शाम 7 बजे एक रहस्य — Knowledge Dose को सब्सक्राइब कीजिए।" aur phir hashtags.
- description: 3-5 lines — kahani ka saar aur ek sawal jo comment ke liye uksaye, ant me hashtags.
```

### Prompt — AFTER (NIYAM + MAIN KEYWORD line)

```
MAIN KEYWORD (is video ka sabse important search phrase, asal search data se): high bp ke lakshan
Log YouTube/Google/Bing par asal me ye khojte hain (asal search data, keyword_research se): high bp ke lakshan | high bp symptoms in hindi | bp normal kaise kare — ...

- yt_title: Devanagari Hindi me, MAIN KEYWORD (upar diya ho to, warna kahani ka sabse important phrase) se shuru ho — YouTube search me title ke pehle shabd sabse zyada matter karte hain. Target 60 characters ya kam (search me ~60 characters poore dikhte hain), hard limit 90. "| Knowledge Dose" sirf tabhi jodo jab 60 ke andar fit ho. Curiosity gap aur numbers sirf tabhi jab script me sach me hon — jo baat script me nahi hai woh title me daalna MANA hai, jhootha clickbait MANA hai.
- tags: 15-20 search phrases — is kahani ke sthan, naam, prashn par. Pehle 2-3 asal search phrases tags me shabd-shabd (verbatim) aane chahiye jab kahani par fit baithein. Devanagari Hindi + Hinglish + English ka mix.
- hashtags: 5-8, is order me: (1) #KnowledgeDose pehla; (2) 2-3 is kahani ke apne shabdon/naamon se (topic-specific — har video me alag); (3) 1-2 upar diye asal search phrases se bane; (4) slot tag #RahasyaGyaan. Ek hi hashtag set har video par chipkana MANA hai.
- caption: pehli line hook wali ho, phir 2-3 chhoti lines, ant me ye line bilkul aisi: "रोज़ सुबह 8 बजे नया ज्ञान, शाम 7 बजे एक रहस्य — Knowledge Dose को सब्सक्राइब कीजिए।" aur phir hashtags.
- description: PEHLI LINE me main keyword + hook lazmi (YouTube/Google search me sirf pehli 2 lines dikhti hain). Phir 2-3 lines kahani ka saar, phir ek sawal jo comment ke liye uksaye, ant me hashtags.
```

- Explanation (title): ab title main keyword se shuru hota hai aur 60 chars
  target hai — search results me poora title dikhta hai, keyword aage
  hone se ranking/search match behtar hota hai.
- Explanation (description): pehli line me keyword + hook — search me sirf
  pehli 2 lines dikhti hain, isliye keyword wahi hona chahiye.
- Explanation (hashtags): tiered order — brand, topic-specific, search-phrase,
  slot tag — har video ka set uski kahani se banta hai.
- Explanation (tags): pehle 2-3 asal search phrases verbatim — AI ke andaze
  par bharosa nahi, asal search data tags me aata hai.
---

# Round 2 — Per-platform metadata + pre-publish SEO check (2 Dec 2026)

User ka 10-point spec: har video ki metadata usi video ke content se bane;
title main keyword se shuru; hashtags/tags har video me unique; description/
caption main keyword se shuru; metadata PER PLATFORM alag (YT vs IG vs FB —
kabhi ek copy-paste nahi); fallback me bhi koi fixed generic set nahi; sab
automatic; publish se pehle ek final SEO check jo repair kare, kabhi post na
roke.

## Kya badla (code)

- `gen_meta.generate` ab per-platform fields deta hai: `yt_title` +
  `yt_description` + `yt_tags` (YouTube), `ig_caption` + `ig_hashtags`
  (Instagram, 8–12 tiered hashtags), `fb_caption` + `fb_hashtags`
  (Facebook, 2–5 hashtags), generic `caption` (Threads + backward compat),
  `keywords` (main + related search phrases), `main_keyword`.
- `run.platform_texts(topics, topic, category)` — naya fallback function,
  AI path jaisi hi dict shape deta hai. `texts()` ab iska thin wrapper hai.
  Fallback me `common_hashtags` / `hashtag_pools` rotation aur static
  `YT_TAGS` pad **poori tarah hata diye gaye** — hashtags/tags sirf is
  video ke title/hook/desc_extra/FULL script + category phrase + brand/
  slot se bante hain. Brand + slot tail trim se kabhi nahi kat-ti.
- `gen_meta.verify_seo(meta, topic, category)` — naya pre-publish check:
  (a) title main keyword se shuru na ho aur keyword fit ho to prepend
  karke repair; (b) script/title/hook/keywords/category se trace na hone
  wale hashtags/tags DROP; (c) duplicate hashtags/tags dedupe; (d) IG vs
  FB hashtag sets ek jaise hon to FB ko brand+slot+pehla topic tag tak
  trim karo. Check kabhi raise nahi karta, kabhi post nahi rokta — worst
  case warning log + best available metadata se publish.
- `run.main()` metadata chunte hi `verify_seo` chalata hai (AI ya fallback,
  dono), phir vault entry me `ig_caption`, `fb_caption`, `yt_description`
  store karta hai; ek log line: final title + main keyword + per-platform
  hashtag/tag counts.
- `publish_entry` routing: Facebook `fb_caption`, Instagram `ig_caption`
  (ig_flow + _ig_fallback, fb-unpublished description me bhi fb_caption),
  YouTube `yt_description` + `yt_tags`, Threads generic `caption`. Purane
  vault entries (bermuda/chalte-patthar/octopus) me platform fields nahi
  hain — `or entry["caption"]` / `or entry["description"]` fallback lazmi
  hai, test se cover hai.

## Demo notes (imaandari se)

- Demo topic: **high-bp-silent-killer** (health, evening). Local `queue.json`
  abhi bhi purani Dec 2 queue hai (diabetes + upi-fraud); local
  `topics_db.json` me high-bp ki script **khaali** hai (live DB me 1079-char
  script hai). Isliye fallback demo me script **reconstructed** hai — sirf
  topic ke apne title/hook se likhi gayi (demo-only, kabhi publish nahi
  hogi). Title/hook/hashtags/tags par iska koi asar nahi.
- **AI sample SIMULATED hai** — Gemini call nahi hua; haath se likha
  AI-jaisa reply (per-platform fields) asal `gen_meta._prompt` +
  `_validate` + `verify_seo` se guzara gaya hai. Fallback sample 100% real
  code (`run.platform_texts` + `verify_seo`) hai.
- Demo script: `/tmp/seo_demo.py` (temporary, repo me nahi).

## 1. AI path — per-platform outputs (simulated reply, real validation + check)

Main keyword: `high bp ke lakshan`. Keyword hints (keyword_research jaise):
`high bp ke lakshan | high bp symptoms in hindi | bp normal kaise kare`.

### YouTube

- **Title:** `High BP ke Lakshan — Silent Killer ke Signs aur Lifestyle | Knowledge Dose` (76 chars — 60-char target se upar, 90-char hard cap ke andar; title pehle se keyword-first hai, isliye check ne kuch nahi badla)
- **Description (pehli line = keyword + hook):**
  `High BP ke Lakshan — silent killer ke signs jaanna zaroori hai, kyunki High BP ka koi symptom nahi hota.` + summary + sawal + disclaimer (dawa/ilaj ke liye doctor se salah lein)
- **Tags (7, sab topic/keyword se):** `high bp ke lakshan, high bp symptoms in hindi, bp normal kaise kare, silent killer, high bp signs, blood pressure hindi, bp control tips`

### Instagram (8 hashtags — brand + topic + search-phrase + slot)

- **Caption pehli line:** `High BP ke Lakshan — silent killer ke signs!`
- **Hashtags:** `#KnowledgeDose #HighBP #SilentKiller #HighBPKELakshan #BPSymptoms #HealthTips #BPControl #RahasyaGyaan`

### Facebook (3 hashtags — brand + 1 topic + slot)

- **Caption pehli line:** `High BP ke Lakshan — silent killer ke signs!` (conversational: "Doston, High BP ka koi symptom nahi hota…")
- **Hashtags:** `#KnowledgeDose #HighBP #RahasyaGyaan`
- IG aur FB ke sets **alag** hain — ek copy-paste nahi.

## 2. Fallback-only sample — AI fail hone par kya milta hai (real code)

- **YT title:** `High BP — silent killer ke signs aur lifestyle` (keyword-first — stored title se)
- **YT description pehli line:** `High BP — silent killer ke signs aur lifestyle — High BP ka koi symptom nahi hota — isiliye ise silent killer kehte hain` (keyword + hook, phir desc_extra, script excerpt, outro, channel line, hashtags)
- **YT tags (15):** `High BP — silent killer ke signs aur lifestyle, High BP ka koi symptom nahi hota — isiliye ise silent killer kehte hain, High, BP, silent, killer, signs, lifestyle, symptom, health tips hindi, dard, thakan, saans, Knowledge Dose, rahasya gyaan` — `saans`/`dard`/`thakan` sirf FULL script se aaye hain (title/hook me nahi hain); `health tips hindi` category phrase hai; brand + slot tail hamesha rehti hai, kabhi trim nahi hoti.
- **IG caption (7 hashtags):** `#KnowledgeDose #High #BP #silent #killer #signs #RahasyaGyaan`
- **FB caption (4 hashtags):** `#KnowledgeDose #High #BP #RahasyaGyaan`
- **SEO-check log line (fallback sample):** `seo check: ok (no repairs)` — aur `main()` me log hota hai: `seo check: title="High BP — silent killer ke signs aur lifestyle" keyword="High BP — silent killer ke signs aur lifestyle" ig_hashtags=7 fb_hashtags=4 yt_tags=15`

## 3. SEO check — kya repair karta hai (test se)

- Title me keyword missing ho aur fit ho (≤90 chars) to prepend karta hai; bahut lamba title ho to chhedta nahi, sirf warning.
- `#Cricket` jaisa unrelated hashtag aur `cricket match` / `movie download` jaise unrelated tags DROP hote hain; `#Shahad` (Roman transliteration, skeleton match) bachta hai.
- Duplicate hashtags/tags dedupe hote hain; IG = FB sets hon to FB trim hota hai (brand+slot+pehla topic tag, ≤3).
- **Bug jo demo me mila aur fix hua:** `#HighBP` / `#SilentKiller` / `#BPSymptoms` pehle verify_seo se kat jaate the — camelCase split lowercase karne ke baad hota tha (boundary khatm). Ab split original case se hota hai + plural roop (`symptoms` → `symptom`) bhi traceable hai. Regression test: `test_squashed_camelcase_hashtag_survives`.
- Garbage input (`verify_seo(None)`, `{"yt_title": 123}`) kabhi raise nahi karta — meta waisa ka waisa wapas.

## 4. Tests — 278 tests, 0 failures

- `test_gen_meta_seo.py`: `TestPlatformMeta` (distinct IG/FB captions, FB ≤5 / IG 5–12 hashtags, sets differ, keywords[0]==main_keyword, first lines keyword se shuru, missing platform fields degrade to generic) + `TestVerifySeo` (title repair, too-long title untouched, unrelated hashtag/tag drop, dedupe, identical IG/FB trim, garbage never raises, camelCase regression).
- `test_pipeline.py`: `TestPlatformTexts` (sab platform keys, title/caption/description keyword-first, IG ≥8 / FB ≤5, sets differ, saare fallback hashtags/tags is video ke title/hook/script/category/brand/slot se traceable, script-only words + category phrase + brand tail, do topics ke alag sets) + `TestPlatformRouting` (nayi entry platform fields use karti hai; purani entry generic caption/description par girti hai) + `TestMainMetadata` (main() verify_seo call karta hai aur platform fields vault entry me store karta hai; YouTube fail → PARTIAL, entry pending rehti hai).

## Deliberately NOT changed

- Publishing logic, scheduling, vault, IG-host code (`public_host.py`,
  `_ig_fallback`, `gh_release.py`), `topics_db.json` / `queue.json` /
  `state.json`, koi workflow file — sab untouched.
- `publish_yt.py` ke `__main__` CLI demo block me `YT_TAGS` literal abhi bhi
  hai — out of scope, production path use nahi karta.
- `gen_meta._validate` ka generic-hashtag check abhi bhi `topics.json` ke
  `common_hashtags` / `hashtag_pools` ko validation data ke roop me padhta
  hai (fallback metadata ke liye nahi — wahan se hata diya gaya hai).
- Fallback title me day-alternation barkarar hai; 60-char target sirf AI
  path par hai. Safety rails unchanged: script se bahar ka dawa nahi, health
  disclaimer, facts accuracy floor, no clickbait lies, metadata fail → `None`
  → fallback, post kabhi nahi rukti.

