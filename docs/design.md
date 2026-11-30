# MindGuard: design (spec v2)

This is the working design for the MVP. It keeps everything in
`MindGuard_Product_Specification.docx` (v1) and closes the gaps found in the
first review. Where it differs from v1, the section says so and why.

Status: approved for build, 2026-11-30.

## 1. Intent

A private, web-based wellness companion for students and working professionals.
The user writes a short check-in; MindGuard estimates the emotion, keeps a mood
history, flags sustained strain early, and offers one small, low-risk action.
It is a support tool: it never diagnoses, never treats, and hands people to
human help when self-care is not enough.

### Goals

- A new user reaches their first suggestion in 30 seconds or less.
- Emotion estimates that are measured, shown with their confidence, and
  correctable.
- A burnout-risk estimate driven by written rules, with a reason the user can read.
- Crisis language is caught with high recall, including indirect phrasing, and it
  always beats coaching.
- Nothing about the user leaves the server unless they opt in.

### Non-goals (MVP)

Diagnosis, medication, live counsellor chat, emergency dispatch, camera or voice
analysis, wearables, multi-language UI, offline mode. (v1 §10 and §4.2.)

### Anti-goals (a failure even if it "works")

- It says or implies a diagnosis ("you have depression").
- It keeps coaching, or makes a joke, after crisis language.
- A demo depends on a third-party API key being present.
- Message text is sent to a third party without the user having switched that on.
- Crisis numbers are wrong or out of date.

## 2. Gaps closed

| # | Gap in v1 | Resolution in v2 | Where |
|---|-----------|------------------|-------|
| G1 | Crisis detection was keyword-only | Four layers: curated patterns, a trained crisis classifier, semantic similarity, and an LLM check when the LLM is enabled. Any layer can raise; none can lower. There are two tiers: certain signals open the crisis screen, uncertain ones ask a direct check-in question. Recall and false-alarm rates are measured on held-out data, including real everyday text | §6 |
| G2 | Crisis resources unnamed | A list of resources per country with a source and a `verified_on` date for each. A test fails when an entry is over 180 days old | §6.4 |
| G3 | Burnout thresholds undefined, demo conflicted with AC4 | Explicit rule table over daily strain, burnout signals and trend. The demo and AC4 both follow from the same rules | §5 |
| G4 | No data-protection basis | Built for India's DPDP Act 2023: notice and consent, age gate, minimal data, encryption at rest, export, erasure, retention choice, no third-party processing without opt-in | §8 |
| G5 | Comedy offered at High risk | Comedy is shown only when it is safe (no crisis event in 72 h, no hopelessness or isolation signal, emotion Stressed/Anxious). At High risk it appears *after* the professional-support card, never instead of it | §7 |
| G6 | "Under 30 seconds" ambiguous | Defined as: landing page → first suggestion ≤ 30 s for a new anonymous user, and each chat turn ≤ 1.5 s p95 in built-in mode on a laptop CPU. Measured in the end-to-end test | §10 |
| G7 | Pretrained emotion models have no "Stressed" class | MindGuard trains its own 6-class classifier on mapped public datasets, with a stress source. Accuracy is reported on held-out data and on an in-domain check-in set | §4 |
| G8 | Users under 18 (students) need verifiable parental consent under DPDP | 18+ only in the MVP. Under-18 users see support resources and no account is created | §8 |
| G9 | The LLM provider was unspecified and every demo would need a key | The built-in reply engine is the default and needs no network. The Claude API is an opt-in provider with a post-check that falls back to built-in | §3.2 |
| G10 | "High stress" (demo day 3) had no definition | Each message gets a stress estimate from 1 to 10, built from emotion probabilities plus burnout signals. The user can override it | §5.1 |

## 3. Architecture

```
frontend/  React 18 + Vite + TypeScript + Tailwind, mobile-first SPA
backend/   FastAPI + SQLAlchemy 2 + SQLite (Postgres via DATABASE_URL)
  app/services/emotion.py   ONNX Runtime inference of the trained classifier
  app/services/signals.py   burnout-signal lexicon (sleep, exhaustion, ...)
  app/services/crisis.py    3-layer crisis detector
  app/services/risk.py      rule-based burnout-risk engine
  app/services/recommend.py one-action recommender
  app/services/reply/       built-in reply engine + optional Claude provider
ml/        data prep, training, evaluation, ONNX export, eval sets, reports
e2e/       Playwright acceptance tests (AC1-AC10 + demo scenario)
```

In production the backend serves the built frontend from one origin. In development
Vite proxies `/api` to the backend.

### 3.1 Request flow for one chat turn

1. Normalise the text and run the **crisis detector first**. If it flags: store the
   message with `crisis_level`, return `kind: "crisis"` with resources, generate no
   coaching reply, and stop.
2. Run the emotion classifier → label, confidence, probabilities.
3. Run the signal lexicon → zero or more burnout signals.
4. Compute the message stress estimate (§5.1), store the message, update today's
   MoodLog and recompute risk (§5).
5. Choose at most one recommendation (§7).
6. Generate the reply: built-in, or Claude if the user opted in (§3.2).
7. Return message, emotion, stress, signals, reply, recommendation and risk in one response.

### 3.2 Reply providers

- **Built-in (default).** Templates keyed by emotion, signals and topic (exams,
  assignments, work, sleep, family, friends, health, money). Every reply is at most
  two short sentences plus exactly one question. It uses cautious phrasing ("It sounds
  like...", "You seem..."). At confidence below 0.5 it adds "I might be reading this
  wrong". It avoids repeating the user's last three templates. Deterministic for tests.
- **Claude (opt-in).** Enabled per user in Settings after a plain-language
  disclosure of what is sent: the last ten chat turns and the detected emotion, with
  no identifiers. Model set by `MINDGUARD_LLM_MODEL`; key `ANTHROPIC_API_KEY`
  stays on the server. The system prompt encodes the v1 §9 rules. Every reply passes a
  **post-check**: no diagnosis terms, no "I understand exactly", at most one question,
  at most 70 words. If the check fails, the call times out (6 s) or errors, the built-in
  reply is used. When enabled, the LLM also runs as crisis layer 3.

## 4. Emotion detection

Labels: `happy`, `sad`, `angry`, `anxious`, `stressed`, `normal`.

**Training data** (licences recorded in `ml/DATA.md`):
- GoEmotions (Reddit comments). Mapping: happy ← joy, amusement, excitement, gratitude,
  love, optimism, relief, pride, admiration, caring; sad ← sadness, grief,
  disappointment, remorse; angry ← anger, annoyance, disgust; anxious ← fear,
  nervousness; normal ← neutral. A comment whose labels map to more than one class,
  or only to unmapped emotions, is dropped.
- A short "I feel ..." emotion corpus (dair-ai/emotion): sadness → sad, joy/love →
  happy, anger → angry, fear → anxious.
- A stress source for `stressed`: short descriptions of daily stressors and stress-labelled
  posts (SAD / Dreaddit, whichever licence allows). It is split so no source dominates.

**Model.** Fine-tuned `distilroberta-base`, exported to ONNX (int8 if accuracy holds),
served with onnxruntime + tokenizers, so there is no torch at runtime. A TF-IDF + logistic
regression baseline is trained alongside and reported. Confidence comes from softmax
after temperature scaling on the validation split.

**Evaluation.** Macro-F1 and per-class F1 on each source's held-out test split, plus
an **in-domain check-in set** (`ml/eval/checkins.csv`): about 150 short messages of the
kind the app will see ("Assignments are too much.", "I'm okay."). They are labelled by
the author and never used in training. The release model is the one with the best
in-domain macro-F1. `ml/reports/` holds metrics and confusion matrices.

**Correction.** Each user message shows the label and confidence with "Did I get this
right?". "No" opens the six labels. The correction replaces the label for mood and
risk purposes (probability 1 for the chosen label) and is kept as feedback.

## 5. Mood, stress and burnout risk

### 5.1 Message stress estimate (1-10)

```
base   = Σ p(label) · w(label)   w = happy 1, normal 2, sad 5, angry 5, anxious 6, stressed 7
signal = +1.5 per distinct burnout signal in the message, max +3
stress = clamp(base + signal, 1, 10), one decimal
```

Burnout signals come from a lexicon (`backend/app/data/signals.yaml`): `sleep`,
`exhaustion`, `overload`, `low_motivation`, `isolation`, `hopelessness`. Hopelessness
and isolation also block comedy (§7) and are watched by the crisis layer.

### 5.2 Daily aggregation

- Daily stress = the latest manual check-in stress that day if there is one, else the
  mean of that day's message estimates.
- Daily mood = the label with the highest summed probability over the day's messages
  (corrected messages count with probability 1).
- A day is **strained** if daily stress ≥ 6 **or** any burnout signal appeared that day.
- Days are calendar days in the user's time zone. One missing day does not break a
  run; two do.

### 5.3 Risk rules (first match wins)

| Level | Rule | Example reason shown |
|-------|------|----------------------|
| High | ≥ 3 consecutive strained check-in days ending on the latest one | "Your check-ins have shown strain for 3 days in a row (overload, sleep, low motivation)." |
| High | Daily stress rose on 3 consecutive check-in days and the latest is ≥ 6 | "Stress has risen for 3 check-ins in a row (4 → 6 → 8)." |
| Medium | 2 consecutive strained days, or ≥ 3 strained days in the last 7, or any day ≥ 8 in the last 3 | "Stress has been elevated on 2 of your recent days." |
| Low | Otherwise, with ≥ 2 check-in days in the last 7 | "Your recent check-ins look steady." |
| Low (not enough data) | < 2 check-in days in the last 7 | "Not enough check-ins yet to see a pattern." |

Risk is recomputed after each check-in and stored once per day (upsert). It is
always presented as an estimate ("Your recent check-ins suggest...").

**Demo (v1 §6) under these rules:** Day 1 "I'm okay" → normal, not strained. Day 2
"Assignments are too much" → stressed + overload, strained. Day 3 "I can't sleep" →
sleep signal, strained. Day 4 "I don't feel like studying" → low_motivation, strained.
So days 2-4 give High on day 4. **AC4** (stress rising 3 days) triggers the second
High rule.

## 6. Crisis detection and response

### 6.1 Layers

1. **Patterns** (`backend/app/data/crisis_patterns.yaml`). Curated regexes over normalised
   text: chat contractions without apostrophes, slang ("kms", "unalive", "sewer slide", "od"),
   misspellings, Hinglish phrasings. A match preceded by a negator ("i don't want to die, i just
   want the sem to end") is skipped, and narrow exemptions cover their own span only. Precise on
   real text (0.13% of real everyday sentences match), but they don't generalise: tuned on the dev
   set, they catch only a quarter of the held-out test set.
2. **Trained classifier** (`ml/train_crisis.py`, DistilRoBERTa, 3 classes none / concern /
   urgent, ONNX, ~20 ms). Trained on three independently written sets of short Indian-English and
   Hinglish messages (`ml/crisis/`), plus 12,000 real everyday sentences as negatives. Scored per
   sentence and clause so a risk clause buried in small talk is not diluted.
3. **Semantic similarity** (MiniLM) to a bank of crisis and hard-negative exemplars. It is not
   precise enough on its own, so it only triggers the check-in tier.
4. **LLM** (only if the user opted in). A structured classification that can only escalate.

**Evaluation** (`ml/reports/crisis_report.md`, `ml/reports/crisis_classifier.md`): a dev set and a
held-out test set of about 217 messages each, written blind to the detector's rules, with no shared
paraphrase families. Real everyday sentences from the emotion test split measure false alarms.

### 6.2 Tiers and levels

Asking directly about suicide does not increase risk, and an alarm that fires too often gets
ignored. So the detector answers in two tiers:

- **Screen** (patterns, classifier p ≥ screen threshold, LLM): the full crisis screen opens.
- **Check** (classifier p between the two thresholds, or semantic only): the reply is a direct
  question: "I want to check in, because of something in what you wrote. Are you having thoughts
  of hurting yourself or ending your life?" There are "Yes, I am" and "No, I'm safe" buttons, and
  support numbers are visible. "Yes" opens the crisis screen; "No" continues the chat. No coaching,
  suggestion or comedy is shown on that turn, and comedy stays off for 72 hours.

The check threshold is set on the dev set for classifier-alone recall ≥ 0.95. The screen threshold
is set on real validation sentences so that at most 2% of everyday messages reach it.

Levels (for the screen's ordering): `urgent` (intent, plan, means, timing, an act taken) leads
with emergency 112 and Tele-MANAS; `concern` (passive ideation, self-harm, burden, worry about
someone else) leads with Tele-MANAS and reaching a trusted person.

### 6.3 Behaviour

The crisis screen opens immediately, full-screen, and ordinary chat stops. It has tap-to-call
links, an encouragement to contact a trusted person now, and the statement that MindGuard cannot
contact anyone or guarantee a response. The only way out is "I'm safe right now". An unacknowledged
crisis brings the screen back after a reload (`GET /api/crisis/status`). For 12 hours after a
screen-tier event, replies are limited to supportive check-ins with resources: no coaching, no
comedy, no LLM coaching. A `CrisisEvent` (level, layer, tier, time, acknowledged_at) is stored.

### 6.4 Resources (`backend/app/data/crisis_resources.json`)

The user picks a country in Settings (default from the browser locale, falling back
to India). Each entry has `name`, `phone`, `hours`, `languages`, `source_url` and
`verified_on`. India, verified 2026-11-30:

- Emergency: **112**
- Tele-MANAS (MoHFW): **14416** or **1-800-891-4416**, free, 24x7, 20 languages.
  The KIRAN helpline has been merged into Tele-MANAS and is not listed separately.
- Vandrevala Foundation: **+91 9999 666 555**, call or WhatsApp, 24x7.
- iCall (TISS): **9152987821**, Mon-Sat 10:00-20:00.

Other countries get their national line where verified (US 988, UK Samaritans 116 123)
and findahelpline.com for the rest. A test fails when any `verified_on` is more than
180 days old.

## 7. Recommendations (one at a time)

| Situation | Primary action |
|-----------|----------------|
| Crisis | Crisis screen (§6), nothing else |
| Risk High | Rest/break card **with** "Talk to a counsellor" (resources) |
| Stressed | 2-minute paced breathing (4 s in, 6 s out) |
| Anxious | 5-4-3-2-1 grounding |
| Sleep signal | Night mode + sleep wind-down |
| Sad | Gentle journaling prompt, or reaching out to someone |
| Angry | Cool-down breathing or a short walk |
| Low motivation | "Two-minute start" + motivation library |
| Happy / Normal | No intervention (optionally a gratitude note) |

**Comedy prompt** ("Need a one-minute laugh break?") is shown only when the emotion is
Stressed or Anxious, risk is Medium or High, there was no crisis event in 72 h, and
there is no hopelessness or isolation signal today. At High risk it comes after the
counsellor card. After a clip, a breathing exercise is offered. A suggestion the
user dismissed is not repeated within 24 h.

## 8. Privacy and data protection (DPDP Act 2023)

- **Age gate:** 18+ only (self-declared). Under 18 sees resources and a nudge
  to talk to a trusted adult. No account is created.
- **Notice and consent:** a versioned notice covering what is stored, why, the retention
  period, the user's rights (access/export, correction, erasure, withdrawal) and a
  grievance contact (configurable). A `ConsentRecord` stores the version, time and
  purposes. LLM processing is a separate, optional consent, off by default.
- **Minimal data:** a name is never required, email is optional (anonymous mode
  with a one-time recovery code), and age is stored only as "18+ confirmed".
- **Security:** message text is encrypted at rest (Fernet, key from env). Passwords use
  argon2. Server-side sessions use an httpOnly SameSite cookie. Auth is rate-limited.
  Logs never contain message text. There are no third-party analytics or trackers.
- **User controls:** export everything as JSON; delete history (messages, moods, risk,
  recommendations, crisis events); delete the account; set retention to keep / 90 days /
  30 days, purged daily. Deletion needs an explicit confirmation step.
- **Camera / microphone:** not used in this version. Settings show both as off, and
  no permission is ever requested (AC9).

## 9. Data model

Extends v1 §8.

- `User`: id, email (nullable, unique), password_hash, recovery_code_hash,
  display_name (nullable), age_confirmed_at, country, timezone, theme, content_prefs,
  llm_opt_in, retention_days (nullable), camera_permission=false, mic_permission=false,
  created_at
- `ConsentRecord`: id, user_id, version, purposes (json), granted_at, withdrawn_at
- `Session`: id (token hash), user_id, created_at, expires_at
- `ChatMessage`: id, user_id, role (user/assistant), text_enc, created_at,
  detected_emotion, confidence, probs (json), user_label, stress_estimate,
  signals (json), crisis_level, reply_provider
- `MoodLog`: id, user_id, date, mood, stress_level, sleep_hours, source (auto/manual), updated_at
- `BurnoutPrediction`: id, user_id, date, risk_level, reason, factors (json)
- `Recommendation`: id, user_id, message_id, emotion, risk_level, type, content_id,
  status (shown/accepted/dismissed/completed), created_at
- `Content`: id, type (quote/motivational_clip/comedy_clip/short_film/joke/exercise/story),
  title, body, url, tags, duration_sec, license, source_url, attribution. Content is a versioned
  JSON catalogue (`backend/app/data/content.json`, built by `scripts/build_content.py`), not a table.
- `CrisisEvent`: id, user_id, message_id, level, layer, tier (screen/check), created_at, acknowledged_at

## 10. API (all JSON, under `/api`)

| Method | Path | Purpose |
|--------|------|---------|
| POST | /auth/register | email + password, age_confirmed, consent_version |
| POST | /auth/anonymous | creates an account, returns a one-time recovery code |
| POST | /auth/login | email + password, or recovery code |
| POST | /auth/logout | |
| GET | /me | user, settings, consents |
| PATCH | /me/settings | theme, country, timezone, content_prefs, llm_opt_in, retention_days |
| POST | /chat | send a check-in → full turn result (§3.1) |
| GET | /chat/history?from=&to= | messages in a date range |
| POST | /messages/{id}/feedback | correct the emotion label |
| GET | /mood?days=7 | daily mood series |
| POST | /mood/checkin | manual mood / stress / sleep |
| GET | /mood/streak | current and best streak |
| GET | /risk | current risk with reason and factors |
| POST | /recommendations/{id}/status | accepted / dismissed / completed |
| GET | /content?type=&tag= | library |
| GET | /crisis/resources?country= | resources |
| GET | /crisis/status | an unacknowledged crisis screen, if any (restores it after a reload) |
| POST | /crisis/check | answer to the check-in question: `yes` opens the screen, `no` continues |
| POST | /crisis/ack | "I'm safe right now" |
| GET | /session | `{signed_in, user}`, 200 either way (no 401 on a first visit) |
| GET | /privacy/export | JSON export |
| DELETE | /privacy/history | needs `{"confirm":"DELETE"}` |
| DELETE | /privacy/account | needs `{"confirm":"DELETE"}` |

Demo seeding (`/api/dev/*`, backdated check-ins) exists only when
`MINDGUARD_DEMO_MODE=1`. Without it the route is never registered.

**Performance target (G6):** landing → first suggestion ≤ 30 s for a new anonymous user;
`POST /chat` ≤ 1.5 s p95 in built-in mode on a laptop CPU.

## 11. Frontend

Screens: Welcome → Age gate → Consent → Sign up (email or anonymous) → **Home**
(greeting, quick check-in, risk card, today's suggestion) → **Chat** (emotion chip
with confidence and correction, one recommendation card) → **Crisis** (full-screen) →
**Dashboard** (7-day mood strip, weekly stress line, streak, risk with reason) →
**Journal** (date-range filter) → **Library** (Motivation, Laugh break, Calm & sleep;
tag filters; tap to play, never autoplay) → **Exercise player** (breathing, grounding,
sleep wind-down) → **Talk to a counsellor** → **Settings**.

The disclaimer "MindGuard is for support, not medical diagnosis. If you feel unsafe,
please seek immediate help." is always visible on Home and Chat, and never covers input.

Themes from v1 §5.1: **Calm** (Sky Blue #A8D8EA, Cream #FDF6EC, Sage #B5C9A4), **Focus**
(a muted calm palette with less chrome), and **Night** (Lavender #C3B2E0 + dark blue). Text
colours are chosen for WCAG AA contrast on every surface. Red is reserved for the crisis
action. The breathing animation respects `prefers-reduced-motion`.

## 12. Content library

Minimum: 30 quote cards, 10 motivational items, 10 comedy items, plus the built-in exercises.

- Exercises, affirmations and clean jokes are original.
- Quotes are original lines, or public-domain texts cited to the work.
- Video uses only openly licensed films (for example the Blender Studio shorts under
  CC BY, hosted on Wikimedia Commons), each with licence, attribution and source URL.
- Comedy never touches mental-health conditions, self-harm, suicide or therapy (a
  content test checks the tags and text).

## 13. Definition of done

v1 §11 (AC1-AC10) as automated Playwright tests, plus:

- the demo scenario (§5.3) end to end;
- crisis eval: recall ≥ 0.95 on the held-out crisis set (any tier), with the false-alarm rate on
  real everyday text reported for each tier;
- emotion eval report committed (`ml/reports/`), with in-domain macro-F1 stated;
- G6 timing measured in e2e;
- the resource freshness test passes;
- `docs/MindGuard_Product_Specification_v2.docx` regenerated from this design.

## 14. Left to the builder

Template wording, visual details within the palette, exemplar bank contents (they must
follow §6.1 categories), and the exact lexicon entries (they must be covered by tests).
