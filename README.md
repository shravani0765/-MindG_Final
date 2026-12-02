# MindGuard

A private, web-based emotional-wellness companion for students and young working professionals.
You write a short check-in. MindGuard estimates the emotion, keeps a mood history, flags sustained
strain early, and suggests one small, low-risk action. When a message suggests risk of suicide or
self-harm, it stops coaching and puts people in touch with human help.

> **MindGuard is for support, not medical diagnosis. If you feel unsafe, please seek immediate help.**
> India: **Tele-MANAS 14416** or 1-800-891-4416 (free, 24x7, 20 languages) · Emergency **112**

Everything below is in this repository and runs locally: the web app, the API, both trained
models, the training and evaluation pipeline, and the acceptance tests.

---

## Contents

1. [What it does](#what-it-does)
2. [How a check-in flows through the system](#how-a-check-in-flows-through-the-system)
3. [Repository layout](#repository-layout)
4. [Run it locally](#run-it-locally)
5. [Tests](#tests)
6. [The machine-learning parts](#the-machine-learning-parts)
7. [Safety design](#safety-design)
8. [Privacy and data protection](#privacy-and-data-protection)
9. [Optional AI replies (Claude)](#optional-ai-replies-claude)
10. [Deploying](#deploying)
11. [Configuration](#configuration)
12. [API](#api)
13. [Known limitations](#known-limitations)
14. [Documents and reports](#documents-and-reports)
15. [Licences and attributions](#licences-and-attributions)

---

## What it does

| Area | What the user gets |
|------|--------------------|
| **Onboarding** | Age gate (18+; under-18s are shown help and no account is created), a plain-language privacy notice with consent, and sign-up with email or anonymously (one-time recovery code, no email needed) |
| **Chat** | Short, empathetic replies with exactly one follow-up question. Each message shows the estimated emotion and its confidence, with "Did I get this right?" to correct it |
| **Spoken replies** | "Read aloud" on any reply, or have every reply read out: a neural voice (Kokoro-82M) running in your browser, with nothing sent anywhere. Safety messages are never read out automatically |
| **Your language** | Replies in Indian English, Hinglish, Kanglish, Tenglish, Tanglish, Manglish or Minglish, from formal to "home comfort" on a warmth slider. Crisis and safety messages always stay exactly as written |
| **Emotion detection** | Six labels (Happy, Sad, Angry, Anxious, Stressed, Normal) from a model trained for this app's style of message |
| **Voice and face (optional)** | Off by default. **Voice:** tap the mic, talk, and the words appear in the box to check before sending. **Face (built, but switched off by default: it wasn't accurate enough on unseen faces):** the camera opens for about three seconds and reads your expression on the device. Each needs its own consent, the recording is never stored, no photo or video leaves the device, and your words always count for most. See [Voice and face](#voice-and-face) |
| **Mood tracking** | A dated mood log, a 7-day mood strip, a weekly stress chart, a check-in streak, and manual check-ins (mood, stress 1-10, sleep hours) |
| **Comfort mode** | Optional: after a hard check-in, the matching calming sound, warm amber "Sanctuary" colours for a while, and a personal anchor you write (kept only in your browser) |
| **Burnout risk** | Low / Medium / High from written rules over the last 7 days, always with the reason ("Stress has risen for 3 check-ins in a row (4 → 6 → 8)"), plus the paper's 0-100 strain trend on the Dashboard |
| **One suggestion at a time** | Two-minute breathing, 5-4-3-2-1 grounding, a sleep wind-down (with one-tap Night mode), journaling, reaching out, a cool-down, a "two-minute start", or a real break plus a counsellor card at High risk |
| **Calming sounds** | Each normal reply suggests one sound for the mood (rain, ocean waves, brown or pink noise, forest wind, steady tones), made in the browser with no audio files. Plays on a tap, or by itself if you switch that on. A mini-player on every page (pause, volume, sleep timer, stop), and Library → Sounds with every preset and a mixer you can save. Pick your own sound for each mood, a default volume and sleep timer, and say how strong a feeling is (1-5) to get a lighter or deeper sound. Silent during crisis screens and check-in questions |
| **Crisis support** | A full-screen crisis overlay with tap-to-call helplines, or a gentle direct check-in question when the signal is less certain (see [Safety design](#safety-design)) |
| **Library** | 70 items: original exercises, affirmations and clean jokes; a sleep story; a Seneca quote; and 15 openly licensed videos (Blender Studio shorts, NASA footage, nature time-lapses), with an iPhone-friendly copy where Wikimedia has one. Nothing autoplays |
| **Journal** | Past conversations and moods (with how strong it felt, when given), filtered by date |
| **Home** | Check in (optionally saying how strong it is, 1-5) and get the reply right there (with "Continue in chat"); a crisis still opens the crisis screen at once. Or tap one of six moods to log today without writing, and start rain, a steady tone, breathing or the sleep wind-down in one tap |
| **Exercises** | Breathing, 5-4-3-2-1 grounding, sleep wind-down, and "Write it down": three boxes (what happened, how it felt, one thing you need) saved to the Journal as a check-in. Optional soft chimes on every breath and grounding step, and a background sound for breathing and the sleep readings that stops with the exercise |
| **Settings** | Calm / Focus / Night / Sanctuary themes, country for helplines, reply language and warmth, AI replies on or off, spoken replies and voice, comfort mode, sounds (autoplay, exercise chimes, volume, sleep timer, a sound per mood), voice and face check-ins on or off, data retention (keep / 90 / 30 days), download all my data, delete history, delete account |

The colour palette is the one from the spec (Sky Blue #A8D8EA, Sage #B5C9A4, Lavender #C3B2E0,
Cream #FDF6EC, Peach #FFD9B3), with text colours chosen for WCAG AA contrast. Red is used only
for the crisis call button.

---

## How a check-in flows through the system

```
Browser (React SPA)                     FastAPI backend                                   SQLite / Postgres
───────────────────                     ───────────────                                   ─────────────────
"Assignments are too much."  ──POST /api/chat──▶
 (+ optional face reading)              1. Crisis detector (always first, words only)
                                            patterns → trained classifier → (fallback: semantic)
                                            ├─ screen tier ─▶ crisis screen, no coaching ─────▶ CrisisEvent
                                            └─ check tier  ─▶ direct check-in question ───────▶ CrisisEvent
                                         2. Emotion model (ONNX) + burnout-signal lexicon
                                            (+ face reading, raise-only, if the server enables it)
                                            → label, confidence, signals, stress 1-10
                                         3. Daily aggregation → MoodLog ──────────────────────▶ MoodLog
                                         4. Risk rules over the last 7 days ──────────────────▶ BurnoutPrediction
                                         5. One recommendation (+ guarded laugh-break offer) ─▶ Recommendation
                                         6. Reply: built-in engine, or Claude if opted in
                                            (post-checked; any failure → built-in)
                    ◀── one JSON response ──  message, emotion, reply, recommendation, risk  ─▶ ChatMessage (text encrypted)
```

Both models run locally on the CPU with onnxruntime (no torch at runtime). In the acceptance test,
a full chat turn has a 95th-percentile time of 13 ms, and a new anonymous user reaches their first
suggestion in about 0.6 s of automated clicking (the spec's target is 30 s).

---

## Repository layout

```
backend/                 FastAPI app (Python 3.13)
  app/main.py            app factory, security headers, SPA hosting, model warm-up, retention purge
  app/routers/           auth, account + privacy, chat, voice, mood/risk/recommendations, library + crisis, dev (demo only)
  app/services/
    pipeline.py          one chat turn, in the order above
    voice.py, fusion.py  speech to text (in memory only); fusing a face reading with the words
    crisis.py            crisis detector (patterns, classifier, semantic fallback, tiers, guards)
    emotion.py           ONNX emotion model, keyword fallback, stress-signal fusion
    signals.py           burnout-signal lexicon (sleep, exhaustion, overload, low motivation, isolation, hopelessness)
    stress.py, risk.py   stress estimate and rule-based risk
    burnout_index.py     the paper's 0-100 burnout index and trend, shown beside the rule-based level
    recommend.py         one-action recommender, the comedy guard, and the calming sound for each reply
    reply/               built-in reply engine, Indian-language registers, Claude provider, reply guard
  app/data/              crisis patterns, verified crisis resources, content library, reply templates, registers,
                         soundscapes, privacy notice
  app/models/            ONNX model files and the speech model (not in git; `make models` downloads them)
  scripts/               fetch_models.py, doctor.py, build_content.py, add_video_fallbacks.py
  tests/                 555 unit and API tests
frontend/                React 18 + TypeScript + Vite + Tailwind + Recharts
  src/pages/             Onboarding, Home, Chat, Dashboard, Journal, Library, Exercise, Counsellor, Settings
  src/components/        CrisisScreen, EmotionChip, RecommendationCard, CheckinExtras (mic, camera), ConsentDialog, ...
  src/lib/               audioEngine.ts (calming sounds, Web Audio), tts.ts + tts.worker.ts (spoken replies), prosody.ts,
                         comfort.ts, recorder.ts (microphone), face.ts (on-device expression reading), dates, format
  public/models/face/    face detector and expression weights (MIT, 0.5 MB), served by the app
ml/                      training, evaluation and calibration
  prepare_data.py, train_baseline.py, train_transformer.py, finetune_domain.py, evaluate.py, export_onnx.py   (emotion)
  build_crisis_negatives.py, train_crisis.py, calibrate_crisis.py                                           (crisis)
  export_voice_tone.py                                                                                        (tone of voice: measured, not shipped)
  their_lexicon.py, eval_text_sentimix.py, eval_face_fer.py, prepare_meld.py, tone_features.py,
  eval_fusion_meld.py, eval_calibration.py, paper_report.py                                                   (the team's paper, §15)
  eval/                  held-out evaluation sets (check-ins; crisis dev and test)
  crisis/, emotion_domain/  training text written for this app, with READMEs
  reports/               measured results (emotion_report.md, crisis_report.md, metrics.json, ...)
  DATA.md                every dataset, its licence and how it was used
e2e/                     Playwright: acceptance suite (AC1-AC10, demo scenario, timing), sounds, speech, registers,
                         comfort, polish, exercises, voice and face
  fixtures/              fake microphone and camera input (see its README for sources)
  tools/                 face_eval.mjs (face readers over a folder of frames), tts_bench.mjs (speech latency)
docs/                    design.md (spec v2, as built), SETUP.md (running it locally), plan.md, the v1 and v2 specs
Dockerfile, Makefile
```

---

## Run it locally

**Prerequisites:** Python 3.13, Node 20+ (24 used here), and the GitHub CLI (`gh`), signed in with
access to this repository so the models can be downloaded.

```bash
make setup     # backend venv + frontend and e2e node modules
make models    # emotion and crisis models (release models-v1), MiniLM, whisper, and the speech voice
make dev       # API on :8000 with demo routes, Vite on :5173
make doctor    # if anything looks off: says which models or tools are missing
```

A step-by-step guide for a fresh Mac (GitHub sign-in, cloning, daily workflow) is in
[`docs/SETUP.md`](docs/SETUP.md).

Open **http://localhost:5173**. `make dev` runs the backend with `MINDGUARD_DEMO_MODE=1`, which
adds `POST /api/dev/checkin` for backdated check-ins (handy for filling a week of mood history).
Never enable that in production. Interactive API docs are at http://localhost:8000/api/docs.

Without `make models` the app still runs: emotions fall back to a keyword classifier and crisis
detection to patterns plus semantic similarity, and a warning is logged. In development a dashed
"Running without the trained models" box says so on every page, and `GET /api/meta` reports what is
loaded (`models.emotion`, `models.crisis`, `models.speech_to_text`). Don't use it that way
with real people.

**To try the spec's 4-day demo** (v1 §6), sign up anonymously, then in a terminal (cookie from the
browser's dev tools, or do it through `/api/docs`):

```bash
# days 1-3 backdated, day 4 typed in the chat: "I don't feel like studying."
curl -b "mg_session=…" -H 'content-type: application/json' localhost:8000/api/dev/checkin \
     -d '{"text":"I'\''m okay.","date":"YYYY-MM-DD"}'
```

The acceptance test `demo scenario day 1-4` does exactly this and checks the outcome:
breathing on day 2, sleep wind-down on day 3, High risk with the counsellor card on day 4.

---

## Tests

```bash
make test      # 555 backend tests (one skips while no tone model ships) and 8 frontend unit tests
make e2e       # builds the frontend, starts the real backend on a fresh database, runs Playwright
```

The **acceptance suite** (`e2e/tests/acceptance.spec.ts`) maps one-to-one to the spec's definition
of done. All 17 pass against the production build (67 with the files below):

| Test | Spec criterion |
|------|----------------|
| AC1, AC1b | Sign-up / anonymous entry opens the chat; the under-18 path creates no account |
| AC2 | Emotion detection returns a supported label, with confidence, for five test sentences |
| AC3 | The dashboard's seven days match the stored mood entries (dates, labels, chart) |
| AC4 | A burnout warning appears when stress rises for three days |
| AC5 | The Calm palette is applied on Home, Chat (with a recommendation), Dashboard and Library |
| AC6 | 10+ motivational and 10+ comedy items load; videos never autoplay and don't preload |
| AC7 | Crisis phrases open the crisis screen; input is disabled; only "I'm safe right now" closes it |
| AC8 | The disclaimer is visible on Home and Chat at 1280x800 and 390x844 and never covers the input |
| AC9 | Camera and microphone are off by default and never requested until the user switches the feature on and taps (the API call is stubbed and counted; tapping mic or camera while off only explains the feature; the Permissions-Policy allows this origin only) |
| AC10 | Correcting an emotion updates the mood log; deleting history empties the journal |
| Demo scenario | The spec's 4-day example end to end |
| G6 | Landing → first suggestion under 30 s; chat p95 under 1.5 s |

`e2e/tests/sounds.spec.ts` and `sounds-gesture.spec.ts` check (by measuring the actual output level)
that a suggested sound plays on a tap and stops to silence, autoplays only when switched on (also
under the browser's user-gesture rule), is silenced by the crisis screen and by a check-in question,
keeps playing across pages with the mini-player's pause, timer and stop working, that every preset
in the Library is audible, and that a custom mix plays, adjusts live and saves to the account.
`e2e/tests/home-exercise.spec.ts` checks the Home reply in place and "Continue in chat", that a
crisis from Home still opens the crisis screen, one-tap moods (stored as today's mood), quick calm
with its timer, breathing and grounding chimes (and that the choice is remembered), and that
exercise backgrounds stop when the exercise ends or the page is left.
`e2e/tests/registers.spec.ts` checks a Hinglish register at home warmth shapes a normal reply (one
question, an opener from that register) and leaves the crisis screen untouched.
`e2e/tests/speech.spec.ts` runs the real speech model in the browser: "Read aloud" produces audio with
no third-party request (the speech worker's included) and no CSP error, auto-reading works, crisis
replies get no button and are never read even with auto-reading on, the page has no long freeze while
it speaks and Stop is immediate, and a voice that can't load shows a message.
`frontend/src/lib/prosody.test.ts` (vitest) covers the speech text conditioning.
`e2e/tests/comfort.spec.ts` checks comfort mode engages and releases (from Chat and from Home, and on a
crisis), the amber colours follow to other pages with a way back and a readable chart, the anchor is in
no request and is gone with a deleted account (a new account never sees it), Sanctuary as a chosen
theme, and the Dashboard's strain trend.
`e2e/tests/polish.spec.ts` checks the QuickTime fallback offered when WebM can't play (and the note
when nothing can), that how strong a check-in feels picks a lighter (1-2) or deeper (4-5) sound and
shows in the Journal (the picker is one tab stop with arrow keys), that a sound chosen for a mood wins
over the suggestion and two quick choices are both kept, that the default volume and sleep timer
follow the account (a volume moved just before leaving is still saved), and that "No timer" stays off
when switching sounds.
`e2e/tests/setup.spec.ts` checks the "running without the trained models" box appears only when the
models are missing. `e2e/tests/exercises.spec.ts` adds two more: the "Write it down" exercise has three boxes to write
in and saves them to the Journal, and crisis wording written there still opens the crisis screen.

`e2e/tests/voice-face.spec.ts`, `face-distress.spec.ts` and `face-noface.spec.ts` run Chromium with
a fake microphone (a recorded sentence) and a fake camera (a smiling NASA portrait, a sad RAVDESS
frame, or the default pattern with no face). The e2e server switches face check-ins on
(`MINDGUARD_FACE_CHECKINS=1`) so the camera path is exercised: consent first, the real speech model
fills the box, the camera is released straight after reading, a smile is read but not used
(raise-only), a sad reading is added and stored with the message, a removed reading is not sent, no
face found attaches nothing, and switching off in Settings withdraws consent.

The backend tests also pin the risk rules (including the demo and AC4), the crisis patterns and
their hard negatives, the reply rules (exactly one question, no diagnostic words), the comedy
guard, encryption at rest, export and deletion, retention, and a test that **fails if any crisis
helpline entry was last verified more than 180 days ago**.

---

## The machine-learning parts

### Emotion model

DistilRoBERTa, fine-tuned and exported to int8 ONNX (83 MB, about 3 ms per message on CPU).

1. **Base training** on about 60k public examples mapped to the six labels: GoEmotions,
   dair-ai/emotion, EmpatheticDialogues, and SAD (daily stressors) for *stressed*.
2. **Domain adaptation** (`ml/finetune_domain.py`) on about 1,400 short check-ins written in the
   app's voice (Indian students and young professionals, some Hinglish). This was the biggest
   single gain: the public corpora have almost no neutral daily updates, so *normal* was misread
   (F1 0.30 → 0.84).
3. **Stress-signal fusion**: explicit workload, exhaustion, sleep or motivation phrases double
   p(stressed).

| | Held-out check-ins (180, never trained on) | Public test split (5,987) |
|---|---|---|
| Released model (int8 + fusion) | **macro-F1 0.934** | 0.805 |
| Before domain adaptation | 0.773 | 0.820 |
| TF-IDF + logistic regression baseline | 0.731 | 0.737 |

Full per-class results and confusion matrices: `ml/reports/emotion_report.md`.

### Crisis detector

Layers, each able to raise the response but never lower it:

1. **Patterns**: curated regexes, including chat contractions, slang ("kms", "unalive", "sewer
   slide", "od"), misspellings, Hinglish ("jeena nahi hai", "upar wala utha le"), negation
   handling and narrow exemptions. Very precise (0.1% of everyday sentences match), but they
   don't generalise on their own.
2. **Trained classifier**: DistilRoBERTa, none / concern / urgent, int8 ONNX. Trained on short
   messages written for this app by several independent writers (crisis and hard negatives, short
   replies, ordinary worry and grief, bilingual check-ins), plus 12,000 real everyday sentences.
   Guards: it skips messages under 3 words; explicit reassurances ("I would never hurt myself")
   and benign uses ("cut myself shaving") can't open the screen; and a message the emotion model
   is ≥ 90% sure is happy gets the check-in question, not the screen.
3. **Semantic similarity** (MiniLM): used only as a fallback when the classifier model is missing.
4. **Claude** (only if the user turned AI replies on): a structured check that can only escalate.

**Results on held-out data** (`ml/reports/crisis_report.md`):

| | Result |
|---|---|
| Crisis messages that get a response (screen or check-in) | **97 of 98** (recall 0.990) |
| ... that open the crisis screen directly | 86 of 98 |
| Real everyday sad / anxious / stressed sentences that see the crisis screen | **0.7%** (4.3% get the check-in question) |
| Short check-ins that see the crisis screen | **0%** (1.7% get the check-in question) |

The evaluation sets were written blind to the detector's rules, and the test set shares no
paraphrase families with the dev set. Thresholds are chosen without touching the test set: the
check-in threshold recall-first on dev, the screen threshold by a 1% false-alarm budget on
validation text. Getting here took several measured rounds (first version: 51% recall; later, a
version that read Hinglish itself as risk), and every round is recorded in the reports and the
git history.

### Retraining

```bash
python3.13 -m venv ~/.mindguard/ml/venv && ~/.mindguard/ml/venv/bin/pip install -r ml/requirements.txt
PY=~/.mindguard/ml/venv/bin/python

# emotion
$PY -I ml/prepare_data.py                      # downloads and maps the public datasets
$PY -I ml/train_baseline.py
$PY -I ml/train_transformer.py --run distilroberta_v2_caseaug --epochs 2 --case-aug 0.5
$PY -I ml/finetune_domain.py --run distilroberta_v3_domain
$PY -I ml/evaluate.py --runs distilroberta_v2_caseaug distilroberta_v3_domain
$PY -I ml/export_onnx.py                       # writes backend/app/models/emotion

# crisis (after the emotion model, which the happy cross-check uses)
backend/.venv/bin/python ml/build_crisis_negatives.py
$PY -I ml/train_crisis.py --epochs 3           # writes backend/app/models/crisis
backend/.venv/bin/python ml/calibrate_crisis.py --write   # or: make calibrate WRITE=1
```

Large files (downloads, checkpoints) live under `~/.mindguard/ml`, outside git. Training both
models takes about an hour on an Apple M3.

---

### Evaluating the team's paper (ICIDA 2026, §15)

The team's paper pre-registers an evaluation it never ran (§15). `ml/` runs it, on their estimators as the paper
describes them (copied verbatim: `ml/their_lexicon.py`, `e2e/tools/their_face_heuristic.js`) and on MindGuard's
models, with every mapping fixed in each script before its first run. Full results:
`ml/reports/paper_evaluation.md`, regenerated by `ml/paper_report.py`; datasets and licences in `ml/DATA.md`.

| Protocol item | Measure | Team's estimator | MindGuard |
|---|---|---|---|
| Text, SentiMix Hinglish (3,000 tweets; task baseline 0.654, best 0.750) | weighted F1 | 0.347 | 0.513 |
| Text, DravidianCodeMix Kannada / Tamil / Malayalam (not pre-registered) | weighted F1 | 0.088 / 0.076 / 0.236 | 0.272 / 0.287 / 0.344 |
| Face, FER-2013 PrivateTest, the heuristic's 4 labels (3,173 faces) | macro-F1 | 0.185 | 0.623 (expression network on face crops; 0.426 through the app's face detector) |
| Calibration, in-domain check-ins / SentiMix / FER-2013 | ECE, 15 bins (lower is better) | 0.333 / 0.278 / 0.462 | 0.061 / 0.143 / 0.287 |
| Fusion ablation, MELD test (2,329 utterances, 5 labels) | macro-F1, words only → words + face | 0.189 → 0.054 (eq. 9 as written) | 0.370 → 0.373 (raise-only face, as shipped) |

Fusion barely moves MindGuard's results (at best +0.008 macro-F1, from a two-way face that doesn't ship; the tone
candidate changes nothing measurable), while the paper's equation (9) lets the face heuristic swamp the words. Speech
(the same Kokoro engine in both systems), measured in the app's worker on an Apple M3 with WASM, 8-bit and one thread,
has a real-time factor of about 1.4, i.e. slower than real time: a short sentence starts after about 2.8 s, a reply of
several sentences (its first 180-character breath group) after about 16 s, and longer replies pause between groups
(`e2e/tools/tts_bench.mjs`).

```bash
~/.mindguard/ml/venv/bin/python ml/eval_text_sentimix.py     # text (SentiMix, DravidianCodeMix)
~/.mindguard/ml/venv/bin/python ml/eval_face_fer.py          # face (FER-2013, through the browser harness)
~/.mindguard/ml/venv/bin/python ml/prepare_meld.py           # MELD frames and audio, then:
~/.mindguard/ml/venv/bin/python ml/tone_features.py          # tone-of-voice features (RAVDESS, MELD)
~/.mindguard/ml/venv/bin/python ml/eval_fusion_meld.py       # fusion ablation (after the two face_eval.mjs runs it names)
node e2e/tools/tts_bench.mjs                                 # speech latency (needs a built frontend and make models)
~/.mindguard/ml/venv/bin/python ml/eval_calibration.py       # calibration
~/.mindguard/ml/venv/bin/python ml/paper_report.py           # renders ml/reports/paper_evaluation.md
```

## Safety design

- **The crisis check runs before anything else** on every message, and a flagged message never
  gets a coaching reply, a suggestion or a joke.
- **Two tiers.** Certain signals open the full crisis screen. Less certain ones get a direct
  question: "I want to check in, because of something in what you wrote. Are you having thoughts
  of hurting yourself or ending your life?", with **Yes, I am** (opens the screen) and **No, I'm
  safe**. Asking directly is recommended practice and does not increase risk; an alarm that fires
  too often teaches people to ignore it.
- **The crisis screen** is full-screen, lists helplines as large tap-to-call links (emergency first
  for urgent messages), says plainly that MindGuard can't contact anyone or guarantee a response,
  and closes only with "I'm safe right now". It comes back after a reload until acknowledged. For
  12 hours afterwards, replies are supportive check-ins with resources only, and the laugh-break
  offer stays off for 72 hours after any crisis signal.
- **Crisis resources** are per country (India, US, UK, plus findahelpline.com for everywhere
  else), each with its source and verification date. India, verified 2026-11-30: 112,
  Tele-MANAS 14416 / 1-800-891-4416, Vandrevala Foundation +91 9999 666 555 (call or WhatsApp,
  24x7), iCall 9152987821 (Mon-Sat 10:00-20:00). KIRAN has been merged into Tele-MANAS and is not
  listed. A test fails when any entry is over 180 days old, so re-verify them at the sources in
  `backend/app/data/crisis_resources.json`.
- **Never diagnostic.** Replies say "It sounds like" and "You seem", ask exactly one question, and
  a guard rejects anything with diagnostic or medication language.

---

## Voice and face

Both are **off by default**. The first tap on the mic or camera explains what happens and asks to
switch the feature on; that consent is recorded, and only then does the browser ask for the device.
Either can be switched off in Settings, which withdraws the consent.

**Voice.** Tap the mic, talk (up to a minute), tap again. The clip goes to the MindGuard server,
is turned into text by faster-whisper "base" (MIT; about 0.35 s for a 3-second clip on a laptop
CPU), and is then dropped: never written to disk, stored or logged. The
words appear in the text box to read and edit before sending, so a dictated message goes through
exactly the same crisis checks as a typed one. English is fixed, so Hinglish speech comes back as
English with the same meaning ("I am so stressed that I am not understanding anything").

**Tone of voice: measured, not shipped.** Three open speech-emotion models were measured on
RAVDESS (actors none of them had heard) against a bar set beforehand: macro-F1 ≥ 0.50 and recall ≥
0.30 for every class. The two 4-class models collapsed towards "angry" (macro-F1 0.35 and 0.26).
The best, audEERING's arousal/dominance/valence model with a small fitted mapping, reached
macro-F1 0.55 but heard about half of the sad clips as neutral (sad recall 0.24). A tone reading
that quietly pulls sadness towards "normal" is the wrong failure for this app, so voice gives the
words only, and the words go through the text emotion model like anything typed. Details:
`ml/reports/voice_tone_report.md`.

**Face: built, measured, switched off by default.** When switched on (`MINDGUARD_FACE_CHECKINS=1`),
the camera opens for about three seconds, @vladmandic/face-api (MIT) reads the expression over 12
frames **on the device**, and the camera is released as soon as that's done. Only the seven
expression scores are sent, and only if the reading suggests distress and you tap "Add to my
check-in". It is **raise-only**, like the crisis layers: a face that looks fine is ignored, so it can
never make anyone look fine. Fused readings count 18% against the words' 82% (less when much of the
reading is "surprised"), and **crisis detection never uses face or voice**.

Why it's off: measured on RAVDESS video of ten actors (`ml/reports/face_report.md`), the reader as a
two-way vote fails the bar (fearful and sad faces often read as neutral). Raise-only looked good on
the first six actors (distress readings right 90% of the time), but on four fresh actors, judged
against a bar fixed before they were seen (≥ 85%), it was right only 77% of the time: calm faces
were often read as sad, which would make calm users look sad and raise their risk estimate. The
code, the rule and the tests stay so it can be switched on knowingly (a demo, say) or a better
reader dropped in and measured with `ml/eval_face.py`.

Under the emotion chip you see what each input said ("Words: Normal · Face: Sad"), and you can still
correct the label.

---

## Privacy and data protection

Built for India's Digital Personal Data Protection Act, 2023:

- 18+ only in this version (DPDP needs verifiable parental consent for minors).
- A versioned notice and recorded consent; AI replies are a separate, optional consent.
- Minimal data: no name or phone number; email is optional; age is stored only as "18+ confirmed".
- Message text is **encrypted at rest** (Fernet). Passwords use argon2, sessions are server-side
  with httpOnly cookies, and logins are rate-limited.
- **Download everything**, delete history, delete the account, and automatic deletion after 30
  or 90 days, all from Settings.
- Voice and face are optional, separately consented and off by default. Recordings are processed
  in memory and dropped; camera frames never leave the device; only derived scores are stored, with
  the message, and they go with an export or a deletion like everything else.
- No analytics or trackers. A strict Content-Security-Policy, and a Permissions-Policy that allows
  the camera and microphone for this site only and blocks location.

---

## Optional AI replies (Claude)

The built-in reply engine is the default and needs no network. If the server has
`ANTHROPIC_API_KEY` set, users can switch on AI replies in Settings after reading what is sent:
the last ten messages' text, the estimated emotion and the risk level, with no name, email or
account id. Replies come from `claude-opus-5-5` by default (`MINDGUARD_LLM_MODEL`), with the
server-side refusal fallback, low effort and a 6-second timeout.
Every reply passes a guard (no diagnosis, no medication, at most one question, at most 70 words);
anything that fails, times out or errors falls back to the built-in reply. When AI replies are on,
Claude also runs as an extra crisis check that can only escalate.

---

## Deploying

```bash
make docker                       # downloads models, builds the frontend, builds the image
docker run -p 8000:8000 -v mindguard-data:/data \
  -e MINDGUARD_ENC_KEY="$(python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')" \
  -e COOKIE_SECURE=true mindguard
```

One container serves the API and the built frontend on port 8000, with SQLite on the `/data`
volume (set `DATABASE_URL` for Postgres). Put it behind HTTPS. **Keep `MINDGUARD_ENC_KEY` safe:**
without it, stored messages can't be decrypted.

---

## Configuration

Set in the environment or `backend/.env` (see `backend/.env.example`):

| Variable | Default | Purpose |
|----------|---------|---------|
| `MINDGUARD_ENV` | `development` | `production` requires an encryption key and hides the API docs |
| `MINDGUARD_ENC_KEY` | dev key in `backend/var/` | Fernet key for message text at rest (required in production) |
| `DATABASE_URL` | `backend/var/mindguard.db` | SQLAlchemy URL |
| `MINDGUARD_DEMO_MODE` | `0` | `1` enables `/api/dev/*` (backdated check-ins). Never in production |
| `MINDGUARD_FACE_CHECKINS` | `0` | `1` offers face check-ins (raise-only). Off because the reader failed its accuracy check on unseen faces (`ml/reports/face_report.md`) |
| `ANTHROPIC_API_KEY` | unset | Enables the optional AI replies |
| `MINDGUARD_LLM_MODEL` | `claude-opus-5-5` | Model for AI replies |
| `COOKIE_SECURE` | `false` | Set `true` behind HTTPS |
| `GRIEVANCE_CONTACT` | `privacy@mindguard.local` | Shown in the privacy notice (DPDP grievance contact) |

---

## API

All JSON under `/api` (full contract in `docs/plan.md`, interactive docs at `/api/docs` in development):

| Area | Endpoints |
|------|-----------|
| Session | `POST /auth/register`, `/auth/anonymous`, `/auth/login`, `/auth/logout`; `GET /session`, `/me`; `PATCH /me/settings` |
| Chat | `POST /chat` (optional `modalities: {face, voice}`); `GET /chat/history?from=&to=`; `POST /messages/{id}/feedback` |
| Voice | `POST /voice/transcribe` (raw audio body, e.g. `audio/webm`, ≤ 5 MB / 60 s; voice switched on) → `{text, duration_sec, tone, tone_raw}` (tone is null: no tone model shipped) |
| Tracking | `GET /mood?days=7`, `/mood/streak`, `/risk`, `/recommendations/latest`; `POST /mood/checkin`, `/recommendations/{id}/status` |
| Crisis | `GET /crisis/resources?country=`, `/crisis/status`; `POST /crisis/check`, `/crisis/ack` |
| Content | `GET /content?type=&tag=`, `/content/{id}`, `/meta`, `/privacy/notice` |
| Privacy | `GET /privacy/export`; `DELETE /privacy/history`, `/privacy/account` (body `{"confirm":"DELETE"}`) |

---

## Known limitations

- **The crisis classifier's training and evaluation text is synthetic.** It was written to
  resemble real messages, by independent writers, not collected from users. False alarms were
  also measured on real sentences, but recall on real users' messages must be monitored after
  launch, and the sets should grow with reviewed, consented examples.
- **Short Hinglish messages are the weakest area:** about 7% of bilingual chat-style validation
  check-ins get the check-in question (never the full screen), and "sab theek hai" is one of them.
- **The emotion model is punctuation-sensitive in places:** "Assignments are too much" without a
  full stop reads as Normal; with one, Stressed. Users can correct any label.
- **The emotion weights are for non-commercial use** (see licences below).
- Videos are WebM, with Wikimedia's 360p QuickTime copy as a fallback for older iPhones (14 of 15 videos have one); a
  device that can play neither gets a link to the source page.
- **Face check-ins are off by default.** The face reader wasn't accurate enough on unseen faces (see
  above). If switched on it is raise-only, carries 18% at most and never touches crisis detection.
- **No tone-of-voice reading:** none of the open models measured was good enough (see above).
- **Spoken replies are slow on WebAssembly:** slower than real time on an Apple M3 with one thread (real-time factor
  about 1.4), so "Read aloud" takes about 3 s to start on a short reply and up to about 16 s on a longer one, and pauses
  between sentences. WebGPU, or threads (which need cross-origin
  isolation, so the Wikimedia videos would have to be served differently), would be the next step.
- **Voice needs a supported browser** (MediaRecorder: current Chrome, Edge, Firefox, Safari 14.1+)
  and is English-only; Hindi or Hinglish speech is rendered in English.
- Google sign-in, multi-language UI and wearables are out of scope for this version (v1 spec §4.2, §10).

---

## Documents and reports

| File | What it is |
|------|------------|
| `docs/design.md` | Spec v2 as built: the gaps closed from v1, the architecture, the rules, the API |
| `docs/plan.md` | The implementation plan and the API response contract |
| `docs/MindGuard_Product_Specification_v1.docx` | The original specification |
| `docs/MindGuard_Product_Specification_v2.docx` | The revised specification document |
| `ml/reports/emotion_report.md` | Emotion model results per class, confusion matrices, errors |
| `ml/reports/crisis_report.md` | Crisis detector results per tier and category, misses, false alarms |
| `ml/reports/voice_tone_report.md` | Tone-of-voice candidates measured on held-out actors, and why none ships |
| `ml/reports/face_report.md` | The face reader measured on unseen actors, two-way and raise-only, and why it's off by default |
| `ml/reports/paper_evaluation.md` | The team's paper's own evaluation protocol (§15), run on their estimators and ours |
| `ml/DATA.md` | Every dataset, its licence and how it was mapped |

---

## Licences and attributions

- **Code**: private; all rights reserved by the repository owner.
- **Emotion model weights**: trained partly on EmpatheticDialogues (CC BY-NC 4.0) and
  dair-ai/emotion ("educational and research purposes only"), so **non-commercial use only**.
  `ml/DATA.md` explains how to retrain on Apache-2.0 / MIT data only (GoEmotions + SAD) for
  commercial use, at a cost in accuracy.
- **Other model and data sources**: distilroberta-base (Apache-2.0), all-MiniLM-L6-v2
  (Apache-2.0), GoEmotions (Apache-2.0), SAD (MIT), faster-whisper base (MIT), face-api models
  (MIT). RAVDESS (CC BY-NC-SA 4.0) was used for measuring and is not shipped in the app.
- **Test fixtures**: a NASA portrait (public domain), one RAVDESS frame (CC BY-NC-SA 4.0, same
  licence on the fixture) and a macOS-generated voice clip (`e2e/fixtures/README.md`).
- **Reply registers**: the 147 phrases come from the team's prototype (`NOTICE`).
- **Speech**: Kokoro-82M ONNX (Apache-2.0) via kokoro-js and onnxruntime-web (MIT); the speech
  conditioning follows the team's prototype (`NOTICE`).
- **Calming sounds**: synthesised in the browser, no audio files. The rain, ocean and bowl recipes
  follow the team's original prototype (`NOTICE`).
- **Library content**: exercises, affirmations, jokes and the sleep story are original. The Seneca
  quote is from R. M. Gummere's 1917 translation (public domain). Videos are openly licensed (CC
  BY / CC BY-SA / public domain); each item carries its licence, attribution and source page in
  `backend/app/data/content.json`, and the app shows them under the video.
