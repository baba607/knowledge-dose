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
- Safety rails unchanged: script se bahar ka koi dawa nahi, health topics me
  medical disclaimer + no dose/diagnosis/treatment claims, facts me accuracy
  floor, no clickbait lies. Metadata fail ho to bhi `None` return hota hai —
  post kabhi nahi rukti.
- Naya field: AI se aaya meta ab `main_keyword` bhi deta hai (top keyword hint,
  ya `""` jab keyword research khaali ho), taaki logs/report me dikhe kaun sa
  search phrase target hua. `_ensure_keywords` ab #1 hint ko tags ke aage
  jodta hai (480-char trim peeche se kaat-ta hai, isliye pehla hint kabhi
  nahi katega) aur topic ke title/hook se bhi fit check karta hai.
