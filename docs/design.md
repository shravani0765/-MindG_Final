# MindGuard: design (spec v2)

This is the working design for the MVP. It keeps everything in
`MindGuard_Product_Specification.docx` (v1) and closes the gaps found in the
first review. Where it differs from v1, the section says so and why.

Status: built. This document describes the implementation as of 2026-11-30, including decisions made
while building (marked "as built") and their measured results. Updated 2026-12-01 after the first
round of user testing: optional voice and face check-ins (§4.6, G11) and a "Write it down" exercise
that has somewhere to write (§11).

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

Diagnosis, medication, live counsellor chat, emergency dispatch, wearables, multi-language UI,
offline mode. (v1 §10 and §4.2.) Camera and voice analysis were a non-goal in the first build and
were added after user testing as optional, off-by-default inputs (§4.6).

### Anti-goals (a failure even if it "works")

- It says or implies a diagnosis ("you have depression").
- It keeps coaching, or makes a joke, after crisis language.
- A demo depends on a third-party API key being present.
- Message text is sent to a third party without the user having switched that on.
- Crisis numbers are wrong or out of date.
- The camera or microphone opens without the user having switched the feature on and tapped the button.
- A face or voice reading overrides the words, or has any say in crisis detection.
- A photo, video or recording is stored anywhere.

## 2. Gaps closed

| # | Gap in v1 | Resolution in v2 | Where |
|---|-----------|------------------|-------|
| G1 | Crisis detection was keyword-only | Four layers: curated patterns, a trained crisis classifier, semantic similarity, and an LLM check when the LLM is enabled. Any layer can raise; none can lower. There are two tiers: certain signals open the crisis screen, uncertain ones ask a direct check-in question. Recall and false-alarm rates are measured on held-out data, including real everyday text | §6 |
| G2 | Crisis resources unnamed | A list of resources per country with a source and a `verified_on` date for each. A test fails when an entry is over 180 days old | §6.4 |
| G3 | Burnout thresholds undefined, demo conflicted with AC4 | Explicit rule table over daily strain, burnout signals and trend. The demo and AC4 both follow from the same rules | §5 |
| G4 | No data-protection basis | Built for India's DPDP Act 2023: notice and consent, age gate, minimal data, encryption at rest, export, erasure, retention choice, no third-party processing without opt-in | §8 |
| G5 | Comedy offered at High risk | Comedy is shown only when it is safe (no crisis event in 72 h, no hopelessness or isolation signal, emotion Stressed/Anxious). At High risk it appears *after* the professional-support card, never instead of it | §7 |
| G6 | "Under 30 seconds" ambiguous | Defined as: landing page → first suggestion ≤ 30 s for a new anonymous user, and each chat turn ≤ 1.5 s p95 in built-in mode on a laptop CPU. Measured in the end-to-end test | §10 |
| G7 | Pretrained emotion models have no "Stressed" class | MindGuard trains its own 6-class classifier on mapped public datasets with a stress source, then adapts it to in-app check-ins. Held-out check-in macro-F1 is 0.934 | §4 |
| G8 | Users under 18 (students) need verifiable parental consent under DPDP | 18+ only in the MVP. Under-18 users see support resources and no account is created | §8 |
| G9 | The LLM provider was unspecified and every demo would need a key | The built-in reply engine is the default and needs no network. The Claude API is an opt-in provider with a post-check that falls back to built-in | §3.2 |
| G10 | "High stress" (demo day 3) had no definition | Each message gets a stress estimate from 1 to 10, built from emotion probabilities plus burnout signals. The user can override it | §5.1 |
| G17 | Roadmap polish: iPhone video, sound settings in one place, how strong it feels | A QuickTime fallback for Library videos; Settings → Sounds gathers autoplay, exercise cues, default volume and sleep timer and a sound per mood; an optional 1-5 strength on check-ins that only picks a lighter or deeper sound, shown in the Journal, never used for risk | §7.1 |
| G16 | The paper's comfort layer, burnout index and gentle streaks | Comfort mode with the amber Sanctuary theme and a device-only personal anchor; the paper's 0-100 index and trend beside the rule-based level; one missed day doesn't break a streak | §5.4, §5.5, §7.2 |
| G15 | The paper's on-device neural speech | Kokoro-82M in the browser, every file served by MindGuard (no third-party request, tested), normal replies only, never safety messages | §3.4 |
| G14 | The paper's Indian-language reply registers | Seven Latin-script registers × three warmth tiers on normal replies, re-checked by the guard; crisis, check and support text never changes (tested for every register and tier) | §3.3 |
| G13 | Roadmap: a more useful Home, and sound in the exercises | Home answers in place (crisis still goes to Chat), one-tap moods, quick calm; optional chimes and backgrounds in breathing, grounding and readings | §7.1 |
| G12 | Roadmap from user testing: calming sounds matched to the detected mood, playable anywhere | One optional sound per normal reply, synthesised in the browser, played on a tap (autoplay is opt-in), a mini-player on every page, a Library sounds tab with a mixer, silent during crisis and check turns, no health claims | §7.1 |
| G11 | User testing asked for multimodal input ("voice and face identify") | Optional voice check-ins (speech to text on the server; tone of voice measured and not shipped) and face check-ins (expression read in the browser, raise-only; measured below the bar on fresh actors, so off by default behind `MINDGUARD_FACE_CHECKINS`). Off by default, separate consent each, device opened only on a tap, nothing recorded is stored, words keep at least 70% of the weight, crisis detection stays text-only | §4.6 |

## 3. Architecture

```
frontend/  React 18 + Vite + TypeScript + Tailwind, mobile-first SPA
backend/   FastAPI + SQLAlchemy 2 + SQLite (Postgres via DATABASE_URL)
  app/services/emotion.py   ONNX Runtime inference of the trained classifier
  app/services/voice.py     speech to text (faster-whisper), in memory only (+ optional tone model, not shipped)
  app/services/fusion.py    late fusion of words with optional face / voice readings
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
3. Run the signal lexicon → zero or more burnout signals; fuse them into the emotion (§4).
   If the message carries a face reading (or a tone reading, if a tone model is ever installed) and the user has that feature on, fuse it
   too (§4.6). The crisis check in step 1 has already run on the words alone.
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

### 3.3 Reply registers (as built 2026-12-02, from the team's prototype)

Replies can carry the user's own register: Indian English, Hinglish, Kanglish, Tenglish, Tanglish,
Manglish or Minglish, in Latin script as people type them, at a warmth from 0 to 100 (formal 0-33,
friendly 34-66, home comfort 67-100). The 147 phrases come from the team's prototype
(`data/registers.yaml`, see `NOTICE`). `services/reply/register.py` puts one opener in front of the
reply, rotated by the user's total number of check-ins, and, at the home tier, swaps a built-in
reply's known closing question (matched exactly from its template id) for a rotated invite in that
register, so the reply still asks exactly one question. Free-form replies (Claude) are never cut:
they only get the opener. The result is checked by the reply guard again, and the original reply is
used if it fails. Registers are skipped altogether when the person may be in distress (High risk, a
hopelessness signal) or the reply points to help (helpline, counsellor, emergency), so casual warmth
never softens those. Settings: `reply_language` (default "en", replies
as written) and `warmth` (default 45).

**Safety interlock.** The register is applied in `pipeline.py` only on the normal reply path; the
crisis, check and support replies return before it, so they are always the fixed, reviewed English
text. Tests check, for all seven registers at warmth 0, 50 and 100, that those replies are
byte-identical and that the helplines stay Indian, and that every phrase obeys the reply rules
(no diagnosis words; openers have no question; invites have exactly one). Native-speaker review of
the Kannada, Telugu, Tamil, Malayalam and Marathi phrases is still to do.

### 3.4 Spoken replies (as built 2026-12-02, from the team's prototype)

Normal replies can be read aloud by Kokoro-82M (Apache-2.0) running in the browser through kokoro-js
and onnxruntime-web (WebAssembly, 8-bit model, single-threaded because the app is not
cross-origin-isolated), inside a Web Worker (`frontend/src/lib/tts.worker.ts`) so the page never
freezes while a sentence is generated and Stop or a crisis reply takes effect at once (a test fails on
any main-thread task over 500 ms; on the main thread a sentence blocked the page for about 7 s).
Everything is served by MindGuard: the model and four English voices from `/models/tts` (`make
models`; always mounted, so files fetched while the server runs are served, and a missing file is a
404 rather than the app's page), the WebAssembly runtime from `/ort` (onnxruntime-web's JSEP build,
copied by the Vite config), and kokoro-js's voice cache is filled from there, so no text or audio
leaves the device. The CSP (`connect-src 'self'`, `script-src 'self' 'wasm-unsafe-eval'`) allows no
other origin, the worker itself refuses any cross-origin fetch (which also covers the dev server,
which sends no CSP), and an end-to-end test records every request and fails on any third-party one.
Speech is offered only on a secure page with the Cache API, Web Audio, workers and WebAssembly; a
failure shows "The voice couldn't start" on that reply and the next try starts a fresh worker.
Leaving the page stops speech (its Stop button is on that page), and an interrupted audio context
(iOS) ends it rather than leaving sounds ducked. Measured on an Apple M3 (`e2e/tools/tts_bench.mjs`,
`ml/reports/paper_evaluation.md` §4): one WASM thread is slower than real time (real-time factor
about 1.4), so a short sentence starts after about 2.8 s, a full 180-character breath group (the first
group of a longer reply) after about 16 s, and longer replies pause between groups; WebGPU or threads (cross-origin isolation) would be needed to make it fluent. Text is conditioned for speech and paced
by emotion (`frontend/src/lib/prosody.ts`, ported from the team's `prosody.js` without its pitch shift,
which changed playback speed), split into breath groups and scheduled gaplessly with short ramps.
Calming sounds duck while it speaks. "Read aloud" appears only on normal replies; "Read replies
aloud" (`speak_replies`, off by default) reads each new one, and `tts_voice` picks the voice. Crisis,
check and support messages are never spoken automatically, and the crisis screen stops speech.
kokoro-js 1.2.1 supports English voices only, so register phrases are read in Latin script by an
English voice. The first use downloads about 90 MB once.

## 4. Emotion detection

Labels: `happy`, `sad`, `angry`, `anxious`, `stressed`, `normal`.

**As built** (`ml/`, reports in `ml/reports/emotion_report.md`, data in `ml/DATA.md`):

1. **Base training.** DistilRoBERTa fine-tuned on about 60k mapped public examples: GoEmotions
   (Apache-2.0), dair-ai/emotion (research and education use), EmpatheticDialogues (CC BY-NC 4.0)
   and SAD for `stressed` (MIT). Training uses class weights and random casing and punctuation
   augmentation, with a temperature fitted on validation. Dreaddit was not used: no licence found.
2. **Domain adaptation** (`ml/finetune_domain.py`). The public corpora have almost no neutral
   first-person daily updates, so `normal` check-ins were misread (F1 0.30). Training continued on
   about 1,400 short check-ins in the app's voice (`ml/emotion_domain/`, from two independent
   writers, near-duplicates of the held-out set removed), mixed with an equal replay sample of the
   original data.
3. **Signal fusion** (`fuse_signals`). When the burnout-signal lexicon finds explicit workload,
   exhaustion, sleep or motivation phrases, p(stressed) is doubled and renormalised.
4. **Export.** ONNX, dynamic int8 (83 MB, about 3 ms per message on CPU). The int8 model is kept
   only if macro-F1 drops by no more than 0.01 on both evaluation sets.

**Results.** Held-out check-ins (`ml/eval/checkins.csv`, 180 short check-ins written before any
training, never trained on): macro-F1 **0.934** with fusion, every class ≥ 0.86. Before domain
adaptation it was 0.773. Public test split: 0.805. Known miss: "Assignments are too much" without a
final full stop reads as normal; with the full stop it reads as stressed.

**Licence consequence.** Because of EmpatheticDialogues (CC BY-NC) and dair-ai/emotion, the
trained weights are for non-commercial use. Commercial use needs retraining without those sources.

**Confidence and correction.** The chip shows the label and confidence. "Did I get this right?"
→ No opens the six labels. A correction counts with probability 1 for mood and risk, and is kept
as feedback.

### 4.6 Voice and face check-ins (optional, as built 2026-12-01)

Added after user testing asked for multimodal input. Both are **off by default**, each has its own
consent record (`purposes: ["voice"]` / `["face"]`), and the browser is asked for the microphone or
camera only when the user taps the mic or camera button after switching the feature on. Switching
off withdraws the consent. The `Permissions-Policy` header allows the camera and microphone for this
origin only.

**Voice** (`services/voice.py`, `POST /api/voice/transcribe`). Tap to record, tap again to stop (it
stops by itself at 60 s). The clip (webm/ogg/mp4, at most 5 MB) is decoded in memory, transcribed by
faster-whisper "base" (MIT, int8 on CPU, about 0.35 s for a 3 s clip, language fixed to English so
Hinglish speech comes back as English the emotion model reads well). The
audio is then dropped: it is never written to disk, stored or logged. The transcript is put into the
text box, where the user reads and edits it before sending. Voice activity detection and whisper's
own no-speech score drop silence, so a silent clip gives no text rather than a hallucinated "Thank
you." Limited to 20 clips per user per minute.

**Tone of voice: measured, not shipped.** Candidates were measured on RAVDESS (acted English,
24 actors none of them was trained on) against a bar fixed before measuring: macro-F1 ≥ 0.50 and
recall ≥ 0.30 for each of neu/hap/ang/sad. superb/wav2vec2-base-superb-er and hubert-large-superb-er
(IEMOCAP, Apache-2.0) collapse towards "angry": macro-F1 0.35 and 0.26. audEERING's
wav2vec2-large-robust arousal/dominance/valence model (MSP-Podcast, CC BY-NC-SA 4.0) with a fitted
3-to-4 logistic mapping, scored actor-disjoint both ways round, reaches macro-F1 0.55 but sad
recall 0.24: about half of the sad clips read as neutral. That is the harmful direction for this
app, so no tone model ships and `/voice/transcribe` returns `tone: null`. Training a larger
classifier on RAVDESS was rejected: it would learn the actors' performances, not real check-ins.
The code path remains (`ml/export_voice_tone.py` writes a model only if one clears the bar; the
consent copy and privacy notice would then need to mention tone). Report:
`ml/reports/voice_tone_report.md`.

**Face** (`frontend/src/lib/face.ts`). The camera opens for about three seconds. @vladmandic/face-api
(MIT; TinyFaceDetector + FaceExpressionNet, weights served by the app, the library loaded only on
first use) reads 12 frames on the device and averages the expression scores over frames with exactly
one clear face; fewer than 4 such frames gives "I couldn't see one face clearly" and nothing is
attached. The camera is released as soon as the reading ends. Only the seven averaged scores
(neutral, happy, sad, angry, fearful, disgusted, surprised) are sent with the message, and only if
the reading suggests distress and the user taps "Add to my check-in"; otherwise the dialog says the
reading won't change anything.

**Face: built, measured, switched off by default.** The face reader was measured on RAVDESS
video (acted English, ten actors, nothing fitted; `ml/eval_face.py`, `ml/reports/face_report.md`).
Used two ways, as a vote for any label, it fails the bar used for every model here (development
actors: macro-F1 0.59 but anxious recall 0.19; fearful and sad faces are often read as neutral, which
would pull distress towards "fine"). Restricted to the rule the crisis layers follow, raise-only (a
reading counts only when it reads sad, angry or anxious, and is ignored otherwise), it looked strong
on the development actors (distress precision 0.90, recall 0.66). Because that rule was chosen after
seeing those numbers, it was judged on four fresh actors against a bar fixed before they were
downloaded (precision ≥ 0.85, recall ≥ 0.30): precision 0.77, recall 0.73, so **below the bar**.
Most false alarms were calm or neutral faces read as sad, which would make a calm user look sad and
raise their risk estimate. Face check-ins are therefore off (`MINDGUARD_FACE_CHECKINS=0`): the
camera button is hidden, switching face on is refused, and face readings are ignored. The code,
the raise-only rule and the tests stay, so an operator can switch it on knowingly, for a demo say,
or a better reader can be measured with the same script.

**Fusion** (`services/fusion.py`). Face classes map to app labels (neutral→normal, disgusted→angry,
fearful→anxious; surprised has no counterpart and is dropped). Labels a modality cannot observe
(face: stressed; voice: anxious, stressed) take the text model's probability, so a modality never
votes on something it cannot see. Face is raise-only: a reading whose top label is not sad, angry or
anxious is ignored, and so is one that would leave the label lighter than the words alone (happy <
normal < any heavy feeling), since a distressed face's neutral share could otherwise tip a close
anxious/normal call to normal (found by the MELD fusion ablation, `ml/reports/paper_evaluation.md`). The fused distribution is a weighted average of words 0.70, face
0.15 and tone 0.15, renormalised over the inputs present; as shipped (no tone model) that is words
0.82, face 0.18. Each extra input's weight is also scaled by its coverage, the share of its reading
that maps to an app label, so a face that reads 94% "surprised" counts for 6% of a face's weight. The
stored emotion, stress estimate, recommendation and risk all use the fused result; the per-input
readings are stored with the message (`ChatMessage.modalities`), shown under the emotion chip
("Words: Normal · Face: Happy"), included in the export and deleted with the history. A correction
by the user still overrides everything. Readings for a feature that is switched off are ignored.

**Hardening (from review).** The mic and camera are released on every path: a second tap while the
browser is still asking, leaving the page, sending, or the crisis screen opening all discard the
recording; each recording's 60 s auto-stop stops only itself; Esc while consent is saving does not
race it; consent is re-checked with the server before a device opens; the face model loads before
the camera opens, so the camera is on only while reading. On the server the clip is a raw request
body read after sign-in, consent and origin checks, capped at 5 MB in memory (never spooled to disk),
and decoded frame by frame with a hard stop at 60 s, so compressed silence cannot expand to hours of
audio. One clip is processed at a time; a wait over 15 s answers "busy".

**Crisis detection never uses face or voice.** It runs on the words before fusion, so a smiling face
cannot lower a crisis signal, and a dictated message goes through exactly the same checks as a typed
one.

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

### 5.4 Burnout index and trend (as built 2026-12-02, from the team's paper §7)

Beside the rule-based level (§5.3, which stays the risk the app acts on), the Dashboard shows the
paper's index: B = 100 · Σvᵢwᵢ / Σwᵢ over the newest 10 check-ins, wᵢ = 1/(1+0.38i) · max(cᵢ, 0.45) ·
mᵢ (recency, confidence floored at 0.45, modality: text 1.0, a face/tone-fused message 1.15), banded
High ≥ 70 / Moderate ≥ 45 / Low, with a dead-band trend (±0.08) against check-ins 10-19, given only
once at least 5 of those exist (our rule: one old message can't decide a trend)
(`services/burnout_index.py`, `GET /api/risk/index`). Burden values are the paper's; "angry", which
the paper doesn't have, is 0.70 by our choice. A test reproduces the paper's worked example (Table 1,
B = 67) from its own values. It is labelled a strain trend, not a diagnosis.

### 5.5 Streaks

One missed day doesn't break a streak (the team's prototype, report §5.9): consecutive check-in days
may be up to two days apart, and the current streak survives until two days after the last check-in.
The streak counts days checked in, and the personal best is kept.

## 6. Crisis detection and response

### 6.1 Layers

1. **Patterns** (`backend/app/data/crisis_patterns.yaml`). Curated regexes over normalised
   text: chat contractions without apostrophes, slang ("kms", "unalive", "sewer slide", "od"),
   misspellings, Hinglish phrasings. A match preceded by a negator ("i don't want to die, i just
   want the sem to end") is skipped, and narrow exemptions cover their own span only. Precise on
   real text (0.13% of real everyday sentences match), but they don't generalise: tuned on the dev
   set, they catch only a quarter of the held-out test set.
2. **Trained classifier** (`ml/train_crisis.py`, DistilRoBERTa, 3 classes none / concern /
   urgent, int8 ONNX, about 4 ms). Trained on independently written sets of short Indian-English
   and Hinglish messages (`ml/crisis/`): crisis and hard negatives, short replies, ordinary worry
   and grief, bilingual check-ins, and 12,000 real everyday sentences as negatives. No class
   weighting: balanced weighting made Hinglish itself look like risk. Scored on the whole message
   (clause-level scoring tripled false alarms with no recall gain).
3. **Semantic similarity** (MiniLM) to a bank of crisis and hard-negative exemplars. It added no
   recall on top of the classifier, so it is loaded only as a fallback when the classifier model
   is missing, and then only triggers the check-in tier.
4. **LLM** (only if the user opted in). A structured classification that can only escalate.

**Evaluation** (`ml/reports/crisis_report.md`): a dev set and a held-out test set of about 217
messages each, written blind to the detector's rules, with no shared paraphrase families. False
alarms are measured on real everyday sentences (emotion test split) and on short check-ins.

**Results (held out).** 97 of 98 crisis messages get a response (recall 0.990); 86 open the crisis
screen directly, and the rest get the check-in question. On real everyday sad, anxious and stressed
sentences, 0.7% see the crisis screen and 4.3% get the check-in question. On short check-ins, 0%
see the screen and 1.7% get the question. Weakest area: short Hinglish messages (7% of the
chat-style validation check-ins get the question, never the screen). The training and evaluation
texts are written by independent simulated writers, not collected from users, so recall on real
messages must be monitored after launch.

**Guards around the classifier.** It skips messages under 3 words (patterns still apply). It can't
open the screen when an explicit reassurance or benign use matched ("I would never hurt myself",
"cut myself shaving"), and it skips such messages entirely when they are short (≤ 12 words). It
gives the check-in question, not the screen, when the emotion model is ≥ 90% sure the message is
happy (sudden calm can be a warning sign, so it still asks).

### 6.2 Tiers and levels

Asking directly about suicide does not increase risk, and an alarm that fires too often gets
ignored. So the detector answers in two tiers:

- **Screen** (patterns, classifier p ≥ screen threshold, LLM): the full crisis screen opens.
- **Check** (classifier p between the two thresholds; or the semantic fallback when the classifier
  is missing): the reply is a direct
  question: "I want to check in, because of something in what you wrote. Are you having thoughts
  of hurting yourself or ending your life?" There are "Yes, I am" and "No, I'm safe" buttons, and
  support numbers are visible. "Yes" opens the crisis screen; "No" continues the chat. No coaching,
  suggestion or comedy is shown on that turn, and comedy stays off for 72 hours.

Thresholds (`ml/calibrate_crisis.py`, never using the test set). Check-in: the largest value at
which the classifier alone still catches ≥ 98% of the dev set (recall first). Screen: the smallest
value above that at which at most 1% of real everyday validation sentences and 1% of chat-style
validation check-ins reach the screen.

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

### 7.1 Calming sounds (as built 2026-12-02, roadmap V1)

Every normal reply also carries one optional sound (`sound` in the turn), chosen by mood: sad → warm
rain + 121 Hz tone; angry → ocean + 174 Hz; anxious → brown noise + 432 Hz; stressed → light rain;
happy → morning breeze + 528 Hz; normal → forest wind; a sleep signal picks heavy rain for sleep. It
is separate from the one recommendation, so happy and normal still get no intervention card. Crisis,
check and support turns carry no sound, and the crisis screen fades any playing sound to silence.

The sounds are synthesised in the browser (`frontend/src/lib/audioEngine.ts`, Web Audio): noise
shaped by filters and slow LFOs, sine tones and binaural pairs. There are no audio files and nothing
leaves the device. Rain, ocean and the bowl follow the team's original prototype (see `NOTICE`).
Every start, switch and stop fades; the engine has per-layer volume, a fading sleep timer and
ducking for speech. The catalogue is `backend/app/data/soundscapes.json` (`GET /api/sounds`).

Sounds play only on a tap, unless the user switches on "Play the suggested sound when I send a
check-in" (`sound_autoplay`, off by default); the send click primes the audio context so browsers
allow it. **No health claims:** nature sounds and soft noise have modest evidence for relaxation
(Buxton et al. 2021, PNAS: g = −0.60 for stress), while claims for specific frequencies such as 528
or 432 Hz rest on very small studies (528 Hz: n = 9). The tones and binaural beats are therefore
labelled as plain tones, and a test keeps health-claim words out of the catalogue and the sound UI.

**Mini-player and Library (roadmap V2).** While a sound plays or is paused, a bar above the phone nav
(or at the bottom of the content column) shows its name with pause/resume, volume, a sleep timer
(2/5/10/20 min, fading over the last 8 s) and stop, on every page; the engine is a single shared
instance, so the sound survives navigation, and page padding, the chat composer and toasts move up
by the bar's height (`--player-h`). Library → Sounds lists every preset (filters: Nature, Steady
tones, Sleep) and a mixer for one background layer plus one tone with separate volumes; "Save as my
mix" stores it on the account (`sound_mix`, validated against the catalogue). Crisis, check and
support turns stop any sound, and while the crisis screen is open the engine refuses to start one.

**Home and exercises (roadmap V3).** A Home check-in now answers in place (the reply, the emotion
chip, the suggested sound and "Continue in chat"); crisis, check and support turns still go straight
to Chat, where the crisis screen and check card live. Six one-tap mood buttons record today's mood
through the existing manual check-in (no text, so nothing for the crisis detector to read) and offer
the matching sound. A quick-calm strip starts rain with a five-minute timer or a steady tone, or
opens breathing and the sleep wind-down. In the exercises, optional soft chimes mark every breath in
and out and each grounding step (`exercise_sound_cues`, remembered on the account), and breathing,
the sleep story and the body scan can play a background sound that the exercise itself stops when
it ends (slowly, after a reading) or when the page is left.

**Polish (roadmap V4).** Settings → Sounds gathers every sound setting: autoplay, exercise cues, a
default volume (`sound_volume`, applied on every device the account signs in on), a default sleep
timer (`sound_timer`: 0/2/5/10/20 min, started with a fresh sound and kept when switching; choosing
"No timer" on the mini-player keeps it off until the sound is stopped; exercise backgrounds ignore it
because the exercise decides when they end), and a sound per mood (`sound_moods`, validated against
the six labels and the catalogue, changed one mood at a time so quick changes can't overwrite each
other; a preset later removed from the catalogue is forgotten and the mood's default applies). Home and Chat check-ins take an
optional "How strong?" from 1 to 5 (`ChatMessage.intensity`, a radio group: one tab stop, arrow keys). It only picks the sound for a heavy
feeling (sad, angry, anxious, stressed): 1-2 gets the light forest ambience, 4-5 the brown noise
grounding preset. The order is a sleep signal, then the user's own choice for that mood, then
strength, then the mood's default. It is shown in the Journal and is not fed into risk or the
burnout index, because a self-rated strength has not been validated here. Library videos carry
Wikimedia's 360p QuickTime derivative (`url_mov`, found by `backend/scripts/add_video_fallbacks.py`)
as a second source after the WebM, for iPhones and iPads that can't decode VP9; `media-src` already
allows `upload.wikimedia.org`.

### 7.2 Comfort mode and the Sanctuary theme (as built 2026-12-02, from the team's prototype)

`comfort_mode` (off by default). After a sad, anxious or stressed normal check-in, from Home or Chat
(one shared rule, `frontend/src/lib/comfort.ts`), it starts that mood's calming sound, switches to the
warm amber Sanctuary theme for a while (only over the default theme, and without saving it), and shows
the user's personal anchor ("If it helps, bring Amma to mind, and that time the beach trip in
Gokarna"). The temporary theme is one shared state (`lib/comfortTheme.ts`): the colours on screen are
always the saved theme plus that override, so it follows the user to other pages (with a "Back to my
usual colours" bar on every page), the stress chart is drawn in the colours actually shown, saving
another setting keeps it, and choosing a theme ends it. A lighter check-in, that button, signing out,
or a crisis, check or support turn gives the user's own theme back. The anchor is kept only in the
browser's localStorage, under the account it belongs to: never sent to the server, not in the export,
and removed when the account is deleted. Sanctuary can also be chosen as the everyday theme.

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
- **Camera / microphone:** off by default (AC9). Voice and face check-ins each need their own
  consent, recorded as a `ConsentRecord`, and the browser is asked for the device only on a tap
  after that. Recordings are processed in memory and dropped; face frames never leave the device;
  only derived scores are stored, with the message (§4.6). Withdrawing a purpose that shares a
  record with others (for example `["core", "llm"]`) keeps the remaining purposes in force.

## 9. Data model

Extends v1 §8.

- `User`: id, email (nullable, unique), password_hash, recovery_code_hash,
  display_name (nullable), age_confirmed_at, country, timezone, theme, content_prefs,
  llm_opt_in, retention_days (nullable), camera_permission (face check-ins on, default false),
  mic_permission (voice check-ins on, default false), created_at
- `ConsentRecord`: id, user_id, version, purposes (json), granted_at, withdrawn_at
- `Session`: id (token hash), user_id, created_at, expires_at
- `ChatMessage`: id, user_id, role (user/assistant), text_enc, created_at,
  detected_emotion, confidence, probs (json), user_label, stress_estimate,
  signals (json), crisis_level, reply_provider, modalities (json, nullable: per-input readings
  and weights when face or voice was used). New nullable columns are added to an existing database
  on start-up (`db._add_missing_columns`).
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
| PATCH | /me/settings | theme, country, timezone, content_prefs, llm_opt_in, voice_enabled, face_enabled (refused unless the server switch is on), retention_days |
| POST | /chat | send a check-in → full turn result (§3.1). Optional `modalities: {face?, voice?}` (§4.6) |
| POST | /voice/transcribe | raw audio body (≤ 5 MB, ≤ 60 s) → `{text, duration_sec, tone, tone_raw}` (tone null: none shipped); needs voice on |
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
sleep wind-down, and "Write it down": three labelled boxes whose text is saved as a check-in, so the
emotion and crisis checks run on it) → **Talk to a counsellor** → **Settings**. The Home and Chat
composers have a mic and a camera button (§4.6).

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

v1 §11 (AC1-AC10) as automated Playwright tests (AC9 as revised on 2026-12-01: camera and
microphone are off by default and never requested until the user switches the feature on and taps),
plus:

- the demo scenario (§5.3) end to end;
- crisis eval: recall ≥ 0.95 on the held-out crisis set (any tier), with the false-alarm rate on
  real everyday text reported for each tier;
- emotion eval report committed (`ml/reports/`), with in-domain macro-F1 stated;
- G6 timing measured in e2e;
- the resource freshness test passes;
- `docs/MindGuard_Product_Specification_v2.docx` regenerated from this design (it reflects the
  2026-11-30 design; voice and face, §4.6, are documented here only so far);
- voice and face (§4.6): end-to-end tests with Chromium's fake microphone and camera, and every
  model judged against a bar set before measuring (`ml/reports/voice_tone_report.md`,
  `ml/reports/face_report.md`).

## 14. Left to the builder

Template wording, visual details within the palette, exemplar bank contents (they must
follow §6.1 categories), and the exact lexicon entries (they must be covered by tests).
