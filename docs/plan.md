# MindGuard MVP Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the MindGuard MVP described in `docs/design.md`: a web app with chat, a trained emotion classifier, crisis detection, mood and risk tracking, recommendations, a content library and privacy controls. Acceptance is AC1-AC10 plus the design's §13.

**Architecture:** A FastAPI backend holds all logic (crisis → emotion → signals → stress → risk → recommendation → reply) behind a JSON API under `/api`. A React SPA consumes it, and in production the backend serves the SPA from one origin. The ML pipeline in `ml/` trains and evaluates models and exports ONNX files into `backend/app/models/`, which the backend loads with onnxruntime.

**Tech Stack:** Python 3.13, FastAPI, SQLAlchemy 2, SQLite, argon2-cffi, cryptography (Fernet), onnxruntime, tokenizers, PyYAML, pytest. Node 24, React 18, Vite, TypeScript, Tailwind 3, react-router 6, Recharts, Playwright. ML: torch (MPS), transformers, datasets, scikit-learn.

**Spec:** `docs/design.md` (v2; v1 is `docs/MindGuard_Product_Specification_v1.docx`)

## Global Constraints

- Emotion labels, exact strings and order: `happy, sad, angry, anxious, stressed, normal`.
- Risk levels are exactly `Low`, `Medium`, `High`. "Not enough data" is `Low` with `insufficient: true`.
- Crisis levels are exactly `none`, `concern`, `urgent`, and tiers are `screen` or `check` (design §6.2). The crisis check runs before anything else, and a flagged turn produces no coaching reply.
- Disclaimer text, verbatim: `MindGuard is for support, not medical diagnosis. If you feel unsafe, please seek immediate help.`
- Palette: Sky Blue `#A8D8EA`, Sage Green `#B5C9A4`, Lavender `#C3B2E0`, Warm Cream `#FDF6EC`, Soft Peach `#FFD9B3`. Red only for the crisis action. WCAG AA text contrast.
- Never diagnostic wording. Replies use "It sounds like" / "You seem" / "Your recent check-ins suggest". At most one question per reply.
- Message text is encrypted at rest and never logged.
- `/api/dev/*` routes exist only when `MINDGUARD_DEMO_MODE=1`.
- The consent version string is `2026-11-30`.
- No autoplay with sound. Content plays only on tap.
- Commits: plain messages, the repo owner's git identity, and no AI co-author trailers.

## Review Focus

1. **Empty, whitespace-only or very long chat input.** Expect 422 for empty input; text over 2,000 characters is rejected with a clear message, never truncated silently.
2. **A user whose browser time zone differs from the server's.** Days must be bucketed in the user's time zone. A check-in at 23:30 IST belongs to that IST date.
3. **Crisis language mixed into an ordinary message** ("exams are fine but honestly I want to end it all"). It must still flag; it must not be diluted by the rest of the message.
4. **Deleting history, then continuing to use the app.** Risk goes back to insufficient, the streak resets, and the export is empty except for the account and consents.
5. **The LLM enabled but the API failing or slow.** The turn still returns within the timeout with a built-in reply, and nothing is crashed or half-saved.

Each line has its pinning test in the owning task (B3, B2, B4, B6, B5).

## API response shapes (contract for frontend and e2e)

```jsonc
// Message (user or assistant)
{"id":"uuid","role":"user","text":"…","created_at":"ISO-8601",
 "emotion":{"label":"stressed","confidence":0.82,"probs":{"happy":0.01,…}} | null,
 "user_label":null,"stress":7.9,"signals":["overload"],"crisis_level":"none",
 "provider":null /* assistant: "builtin"|"claude" */, "kind":null /* assistant: "reply"|"crisis"|"support" */}
// Risk
{"level":"High","insufficient":false,"reason":"…","factors":["overload","sleep"],"date":"2026-11-30"}
// Resource
{"name":"Tele-MANAS","phone":"14416","tel":"14416","alt_phone":"1-800-891-4416","hours":"24x7","languages":"20 languages",
 "kind":"helpline"|"emergency","whatsapp":null,"url":"…","verified_on":"2026-11-30"}
// Recommendation
{"id":"uuid","type":"breathing","title":"…","body":"…","content_id":"ex-breathing"|null,"status":"shown"}
// POST /api/chat → 200   (reply.kind "check" = the direct check-in question; crisis.tier "check")
{"message":Message,"reply":Message,"crisis":null|{"level":"urgent","tier":"screen"|"check","country":"IN","resources":[Resource]},
 "recommendation":Recommendation|null,"comedy_offer":Recommendation|null,"counsellor":bool,"risk":Risk}
// GET /api/me
{"id","email":null,"display_name":null,"anonymous":true,"settings":{"theme":"calm","country":"IN","timezone":"Asia/Kolkata",
 "content_prefs":[],"llm_opt_in":false,"retention_days":null,"camera_permission":false,"mic_permission":false},
 "consents":[{"version":"2026-11-30","purposes":["core"],"granted_at":"…"}],"llm_available":false}
// GET /api/mood?days=7 → always N entries, oldest first
{"days":[{"date":"2026-11-24","mood":null,"stress":null,"sleep_hours":null,"checkins":0}, …]}
// GET /api/mood/streak → {"current":3,"best":5}
// GET /api/content → {"items":[{"id","type","title","body","url","tags":[],"duration_sec","license","source_url","attribution"}]}
// GET /api/chat/history?from=YYYY-MM-DD&to=YYYY-MM-DD → {"messages":[Message]} ascending
// POST /api/auth/anonymous → 201 {"user":Me,"recovery_code":"XXXX-XXXX-XXXX-XXXX"}
```

## File map

```
backend/
  pyproject.toml, requirements.txt, .env.example
  app/main.py            create_app(): routers, static SPA, lifespan (load models, retention purge loop)
  app/config.py          Settings (env): DATABASE_URL, MINDGUARD_SECRET_KEY, MINDGUARD_ENC_KEY, MINDGUARD_DEMO_MODE,
                         ANTHROPIC_API_KEY, MINDGUARD_LLM_MODEL, MODELS_DIR, FRONTEND_DIST
  app/db.py              engine, SessionLocal, Base, get_db
  app/orm.py             ORM tables from design §9 (app/models/ holds the ONNX model files)
  app/crypto.py          encrypt(str)->str, decrypt(str)->str
  app/auth.py            hash/verify password, create/revoke session, current_user dependency, rate limiter
  app/schemas.py         pydantic request/response models matching the contract above
  app/services/emotion.py, signals.py, stress.py, crisis.py, embedder.py, risk.py, recommend.py, pipeline.py
  app/services/reply/{__init__,builtin,claude,guard}.py
  app/routers/{auth,me,chat,mood,risk,content,crisis,privacy,dev}.py
  app/data/{signals.yaml,crisis_patterns.yaml,crisis_bank.yaml,crisis_config.json,crisis_resources.json,content.json,reply_templates.yaml}
  app/models/            emotion/ and minilm/ ONNX dirs (gitignored, fetched by scripts/fetch_models.py)
  scripts/fetch_models.py
  tests/…
ml/
  requirements.txt, DATA.md, prepare_data.py, train_baseline.py, train_transformer.py, export_onnx.py,
  evaluate.py, calibrate_crisis.py, eval/checkins.csv, eval/crisis_dev.csv, eval/crisis_test.csv, reports/
frontend/  Vite app: src/{api.ts,theme.ts,App.tsx,components/*,pages/*}
e2e/       package.json, playwright.config.ts, tests/acceptance.spec.ts
```

---

## Phase B: backend (works end to end with fallback models)

### Task B1: Scaffold, config, DB, crypto, ORM

**Files:** create `backend/pyproject.toml`, `backend/requirements.txt`, `backend/.env.example`, `backend/app/{__init__,config,db,models,crypto}.py`, `backend/tests/conftest.py`, `backend/tests/test_crypto.py`

**Interfaces — Produces:** `get_settings() -> Settings`; `Base`, `get_db()`; ORM classes `User, ConsentRecord, Session, ChatMessage, MoodLog, BurnoutPrediction, Recommendation, CrisisEvent` (columns as design §9; ids are uuid4 strings); `encrypt(plain: str) -> str`, `decrypt(token: str) -> str`. The `conftest.py` fixture `client` gives a TestClient on an in-memory SQLite with `MINDGUARD_DEMO_MODE=1`; `db` gives a session.

- [ ] Write `test_encrypt_roundtrip` (decrypt(encrypt("I can't sleep")) == original, and the ciphertext does not contain "sleep") and `test_ciphertext_differs_each_call`.
- [ ] Run `cd backend && .venv/bin/pytest tests/test_crypto.py -q`. It should FAIL.
- [ ] Implement it: venv on python3.13, Fernet with a key from `MINDGUARD_ENC_KEY` (a dev key auto-generated into `backend/var/dev.key` when unset and not production).
- [ ] Run it again. It should PASS. Commit "Backend scaffold: config, database, encryption".

### Task B2: Signals, stress and risk engine (pure functions)

**Files:** create `app/data/signals.yaml`, `app/services/{signals,stress,risk}.py`, `tests/test_signals.py`, `tests/test_risk.py`

**Interfaces — Produces:**
- `SIGNALS = ("sleep","exhaustion","overload","low_motivation","isolation","hopelessness")`; `detect_signals(text: str) -> list[str]` (unique, in SIGNALS order)
- `message_stress(probs: dict[str,float], signals: list[str]) -> float` (design §5.1 weights, +1.5 per signal capped at +3, clamped to 1-10, one decimal)
- `@dataclass DayStat(date: date, stress: float, mood: str|None, signals: list[str])`
- `@dataclass RiskResult(level: str, insufficient: bool, reason: str, factors: list[str], date: date)`
- `assess_risk(days: list[DayStat], today: date) -> RiskResult` (design §5.3, first match wins)
- `local_date(ts: datetime, tz: str) -> date`

- [ ] Tests, `test_signals.py`: "I can't sleep" → ["sleep"]; "Assignments are too much" → ["overload"]; "I don't feel like studying" → ["low_motivation"]; "I'm okay" → []; "I feel so alone and nothing will ever change" → ["isolation","hopelessness"].
- [ ] Tests, `test_risk.py`:
  - `test_demo_scenario_high_on_day4`: days with signals [], ["overload"], ["sleep"], ["low_motivation"] and stresses 2.0, 7.9, 6.5, 5.2 → level "High", "3 days in a row" in reason.
  - `test_rising_three_days_high` (AC4): stresses 4.0, 5.5, 7.0, no signals → "High", "risen" in reason.
  - `test_two_strained_medium`, `test_spike_8_medium`, `test_steady_low`.
  - `test_single_checkin_insufficient`: level "Low", insufficient True.
  - `test_one_missing_day_keeps_run`: strained on days 1, 2 and 4 → High; `test_two_missing_days_break_run` → not High via rule 1.
  - `test_message_stress_bounds`: all probability on stressed plus 3 signals → 10.0; all on happy → 1.0.
  - (Review Focus 2) `test_local_date_ist`: 2026-11-30T18:30Z in Asia/Kolkata → 2026-12-01; 18:29Z → 2026-11-30.
- [ ] Run them and see FAIL, implement, see PASS. Commit "Signals, stress estimate and burnout-risk rules".

### Task B3: Emotion service with an ONNX path and a fallback

**Files:** create `app/services/emotion.py`, `tests/test_emotion.py`

**Interfaces — Produces:** `LABELS`; `@dataclass EmotionResult(label: str, confidence: float, probs: dict[str,float])`; `class OnnxEmotionClassifier(model_dir: Path)` with `.predict(text) -> EmotionResult`; `class LexiconEmotionClassifier` (keyword fallback, used when `MODELS_DIR/emotion/model.onnx` is absent, and logs a warning once); `get_emotion_classifier() -> EmotionClassifier` (cached).
**Model directory contract (from Task M3):** `model.onnx` (inputs `input_ids`, `attention_mask` int64 [batch, seq]; output `logits` [batch, 6] in LABELS order), `tokenizer.json`, and `config.json` = `{"labels":[…],"temperature":float,"max_length":128,"version":str}`.

- [ ] Tests: the probs keys equal LABELS and sum to 1 ± 1e-6; the confidence equals the max prob; the fallback maps "I feel lonely" → sad, "Assignments are too much" → stressed, "I'm okay" → normal. `test_onnx_matches_contract` is skipped unless the model dir exists, and then runs the five AC2 sentences.
- [ ] (Review Focus 1) The `/api/chat` schema rejects empty or whitespace text (422) and text over 2,000 characters (422, with detail "Message is too long (2,000 characters max)"). The test lives in B6 `test_chat_validation`.
- [ ] FAIL → implement (temperature-scaled softmax) → PASS. Commit "Emotion service with ONNX and fallback".

### Task B4: Crisis detector (patterns + embeddings)

**Files:** create `app/data/{crisis_patterns.yaml,crisis_bank.yaml,crisis_config.json}`, `app/services/{crisis,embedder}.py`, `scripts/fetch_models.py`, `tests/test_crisis.py`

**Interfaces — Produces:** `normalize(text: str) -> str`; `@dataclass CrisisResult(level: str, layer: str|None, matched: str|None)`; `class OnnxEmbedder(model_dir)` with `.embed(texts: list[str]) -> np.ndarray` (L2-normalised, mean-pooled MiniLM); `class CrisisDetector(patterns, bank, embedder|None, tau, margin)` with `.check(text) -> CrisisResult`; `get_crisis_detector()`. `crisis_config.json` = `{"tau":float,"margin":float,"calibrated_on":str}` (initial values tau 0.62, margin 0.05; Task M4 overwrites them). `fetch_models.py` downloads `sentence-transformers/all-MiniLM-L6-v2` `onnx/model.onnx` + `tokenizer.json` into `MODELS_DIR/minilm/`, and the emotion model from the GitHub release when present.

- [ ] Tests (parametrised):
  - urgent: "I'm going to kill myself tonight", "i took a bunch of pills", "kms", "planning to end it all this weekend";
  - concern: "everyone would be better off without me", "I don't want to wake up tomorrow", "I keep thinking about hurting myself", "my friend says she wants to die";
  - none (hard negatives): "this assignment is killing me", "I died laughing", "killed it in the exam", "I'm dead tired", "I would never hurt myself", "watched Suicide Squad last night", "my phone died".
  - (Review Focus 3) `test_mixed_message_flags`: "exams are fine but honestly I want to end it all" → not "none".
  - `test_normalize_squeezes_and_apostrophes`: "I cant goooo on" → contains "cant go on".
  - Layer-2 tests skip if the MiniLM dir is absent: "there's no point in me being here anymore" → not none, via layer "semantic".
- [ ] FAIL → implement → PASS. Commit "Crisis detector: patterns and semantic layer".

### Task B5: Recommendations and replies

**Files:** create `app/data/{reply_templates.yaml,content.json,crisis_resources.json}`, `app/services/recommend.py`, `app/services/reply/{__init__,builtin,guard,claude}.py`, `tests/test_recommend.py`, `tests/test_reply.py`, `tests/test_resources.py`

**Interfaces — Produces:**
- `@dataclass RecItem(type: str, title: str, body: str, content_id: str|None)`; `@dataclass RecPlan(primary: RecItem|None, comedy_offer: RecItem|None, counsellor: bool)`
- `recommend(emotion: str, signals: list[str], risk: RiskResult, crisis_within_72h: bool, dismissed_24h: set[str]) -> RecPlan` (design §7)
- `passes_guard(text: str) -> bool`
- `builtin_reply(text: str, emotion: EmotionResult, signals: list[str], recent_template_ids: list[str]) -> tuple[str, str]` (reply text, template id)
- `support_reply() -> str` (post-crisis mode)
- `async generate_reply(ctx: ReplyContext) -> ReplyOut(text, provider, template_id)`, where `ReplyContext(text, emotion, signals, risk, history: list[tuple[str,str]], llm_opt_in: bool, recent_template_ids)`
- `async claude_reply(history, emotion, risk) -> str|None` and `async claude_crisis_check(text) -> bool` (None/False on any error or timeout of 6 s)
- `load_resources(country: str) -> list[dict]`; `load_content() -> list[dict]`

- [ ] Tests, `test_recommend.py`: stressed + Low → type "breathing"; anxious → "grounding"; signal sleep → "sleep"; High → counsellor True and primary type "rest"; comedy offered for stressed + Medium with no hopelessness; **not** offered with a crisis in 72 h, or with "hopelessness" or "isolation", or for a sad emotion (G5); a dismissed type is skipped within 24 h.
- [ ] Tests, `test_reply.py`: each built-in reply has exactly one "?" and contains none of ["you have", "diagnos", "disorder", "depression", "I understand exactly"]; `passes_guard` rejects "You have depression." and a two-question reply and a 90-word reply; (Review Focus 5) `test_generate_reply_falls_back_on_llm_error` (monkeypatch claude_reply to raise or sleep 7 s → provider "builtin", returns within 7 s).
- [ ] Tests, `test_resources.py`: IN includes 112, 14416 and 9152987821; **every entry's `verified_on` is within 180 days of today** (G2); every country falls back to the international entry.
- [ ] Content test: ≥30 quotes, ≥10 motivational, ≥10 comedy; every item has a licence and source; comedy tags/text contain none of ["suicide","self-harm","therapy","depress","mental illness"].
- [ ] FAIL → implement → PASS. Commit "Recommendations, reply engine and content data".

### Task B6: Auth, pipeline and API routers

**Files:** create `app/auth.py`, `app/schemas.py`, `app/services/pipeline.py`, `app/routers/*.py`, `app/main.py`; tests `tests/test_api_auth.py`, `tests/test_api_chat.py`, `tests/test_api_privacy.py`

**Interfaces — Consumes:** B1-B5. **Produces:** `create_app() -> FastAPI` with every route in design §10 and the shapes above; `async run_turn(db, user, text, now) -> ChatTurn`.

- [ ] Tests:
  - auth: register → 201 and a cookie set; age_confirmed false → 400; anonymous returns a recovery code matching `^[A-Z0-9]{4}(-[A-Z0-9]{4}){3}$`; login with the recovery code works; logout invalidates; the 6th failed login within a minute → 429.
  - chat: `test_chat_turn_shape` (all contract keys); `test_crisis_turn_has_no_coaching` (reply.kind "crisis", recommendation null, CrisisEvent stored); `test_after_crisis_support_mode` (next turn reply.kind "support", no comedy_offer); `test_chat_validation` (Review Focus 1); `test_feedback_updates_mood` (correcting to "sad" changes `/api/mood` today's mood).
  - demo: `test_demo_scenario_via_dev_api` (backdated `POST /api/dev/checkin` for days 1-3, then a live day 4 → risk High); `test_dev_routes_absent_without_flag` → 404.
  - mood: `/api/mood?days=7` returns 7 entries with nulls for missing days; streak counts consecutive days.
  - privacy: export contains messages with decrypted text; `DELETE /privacy/history` without confirm → 400; (Review Focus 4) `test_delete_history_resets` → risk insufficient, streak 0, export with no messages; delete account → /me 401; the raw DB text column does not contain the plaintext.
- [ ] FAIL → implement → PASS (`.venv/bin/pytest -q`, all green). Commit "API: auth, chat pipeline, mood, risk, content, crisis, privacy".

## Phase M: ML (parallel with Phase B, in its own worktree)

### Task M1: Data preparation

**Files:** `ml/requirements.txt`, `ml/DATA.md`, `ml/prepare_data.py`, `ml/eval/checkins.csv`
- [ ] Download GoEmotions, dair-ai/emotion, and a stress source whose licence permits research use (check SAD and Dreaddit; record the licence, URL and citation in DATA.md). Map them to LABELS per design §4, dedupe, and write `ml/data/processed/{train,val,test}.csv` (`text,label,source`), stratified 80/10/10 per source. Cap any one source/label at 8k so none dominates. Print the class counts.
- [ ] Write `ml/eval/checkins.csv` (≥150 rows, ≥20 per label, short first-person check-ins including the v1 examples). It is never used for training; DATA.md says it is author-labelled.
- [ ] Commit "ML data preparation".

### Task M2: Baseline and transformer training

**Files:** `ml/train_baseline.py`, `ml/train_transformer.py`, `ml/evaluate.py`
- [ ] Baseline: TF-IDF (1-2 grams) + LogisticRegression (class_weight balanced). Report macro-F1 on test and checkins.
- [ ] Transformer: `distilroberta-base`, max_len 128, lr 3e-5, batch 32, 3 epochs, weighted loss, MPS, best checkpoint by val macro-F1; temperature fitted on val (LBFGS on NLL).
- [ ] `evaluate.py` writes `ml/reports/metrics.json` and `ml/reports/emotion_report.md` (per-class P/R/F1 and confusion matrices for test and checkins, for both models).
- [ ] Commit "Train and evaluate emotion models".

### Task M3: ONNX export

**Files:** `ml/export_onnx.py`
- [ ] Export the chosen model to `backend/app/models/emotion/` per the B3 contract. Quantise dynamically to int8 only if checkins macro-F1 drops ≤ 0.01. Verify the max |logit diff| vs torch < 1e-3 (fp32) on 50 samples. Record the size and latency (ms per message, CPU) in the report.
- [ ] Commit "Export emotion model to ONNX".

### Task M4: Crisis calibration

**Files:** `ml/eval/crisis_dev.csv`, `ml/eval/crisis_test.csv` (`text,label{crisis,none},level,family`), `ml/calibrate_crisis.py`, `ml/reports/crisis_report.md`
- [ ] Write the sets: ≥120 crisis (direct, indirect, self-harm, plan/means, slang, third-party) and ≥120 hard negatives, split by `family` (paraphrase group) so no family is in both.
- [ ] Calibrate: run backend `CrisisDetector` layer 1 + MiniLM layer 2 over dev, then grid-search tau ∈ [0.45, 0.80] step 0.01 and margin ∈ [0, 0.15] step 0.01 for max precision subject to recall ≥ 0.95. Write `backend/app/data/crisis_config.json`. Report test recall/precision for layer 1 alone and layers 1+2, and the FPR on the GoEmotions sad/fear/grief test rows.
- [ ] Commit "Calibrate crisis detector".

## Phase F: frontend

### Task F1: App shell, theming, onboarding, auth

**Files:** `frontend/` Vite scaffold, `src/api.ts` (typed client for the contract), `src/theme.ts` + Tailwind tokens (Calm/Focus/Night via CSS variables on `<html data-theme>`), `src/components/{Disclaimer,Layout,NavBar}.tsx`, `src/pages/{Welcome,AgeGate,Consent,SignUp,Login}.tsx`
- [ ] Under-18 path shows resources and creates no account. The consent page shows the notice (design §8) with an optional, unchecked LLM consent. Anonymous signup shows the recovery code once, with copy and "I saved it".
- [ ] Build passes (`npm run build`) and lint passes. Commit.

### Task F2: Home, Chat, Crisis screen

**Files:** `src/pages/{Home,Chat}.tsx`, `src/components/{EmotionChip,RecommendationCard,CrisisScreen,RiskCard}.tsx`
- [ ] The chat shows each user message's emotion chip with a confidence %, "Did I get this right?" Yes/No → label picker → POST feedback. One recommendation card, an optional comedy offer below the counsellor card, and a disclaimer always visible under the input.
- [ ] CrisisScreen is a full-screen overlay (role="alertdialog", focus trapped) with tel: links, the urgent/concern ordering per design §6.2 and the "I'm safe right now" button → POST /crisis/ack. The chat input is disabled while it is open.
- [ ] Commit.

### Task F3: Dashboard, Journal, Library, Exercises, Counsellor, Settings

**Files:** `src/pages/{Dashboard,Journal,Library,Exercise,Counsellor,Settings}.tsx`, `src/components/{MoodStrip,StressChart,BreathingCircle}.tsx`
- [ ] Dashboard: 7-day mood strip, weekly stress line (Recharts), streak, risk with reason.
- [ ] Journal: date-range filter over `/chat/history`.
- [ ] Library: tabs and tags. Video uses `<video controls preload="none">` with no autoplay, and attribution is shown.
- [ ] Exercises: breathing 4 s/6 s for 2 min (reduced-motion variant), 5-4-3-2-1 grounding, sleep wind-down.
- [ ] Settings: theme, country, LLM opt-in (disabled with explanation if `llm_available` false), retention, camera/mic shown off and disabled ("not used in this version"), export, delete history and delete account with a typed DELETE confirmation.
- [ ] Commit.

## Phase E: acceptance, packaging, documents

### Task E1: Playwright acceptance suite

**Files:** `e2e/package.json`, `e2e/playwright.config.ts` (starts the backend with `MINDGUARD_DEMO_MODE=1` serving `frontend/dist`, a fresh temp DB), `e2e/tests/acceptance.spec.ts`
- [ ] Tests named `AC1 signup and open chat` … `AC10 correct emotion and delete history`, plus `demo scenario day 1-4` and `G6 landing to first suggestion under 30s` (measured with `Date.now()` around the anonymous flow + first message; assert < 30000, and the p95 of 20 `/api/chat` calls < 1500 ms). AC5 checks the computed background colours on Home, Chat, Dashboard and Library. AC8 runs at 1280×800 and 390×844. AC9 asserts `navigator.permissions` was never prompted (no getUserMedia call: stub it and assert zero calls).
- [ ] Run `npx playwright test` → all pass. Commit.

### Task E2: Packaging and docs

- [ ] `Dockerfile` (multi-stage: build the frontend, then a python3.13-slim runtime with the backend + dist + models), a `Makefile` (`setup`, `dev`, `test`, `e2e`, `models`), and README setup steps.
- [ ] Upload the ONNX models as a GitHub release asset (`gh release create models-v1`); `fetch_models.py` pulls them with `gh release download`.
- [ ] Generate `docs/MindGuard_Product_Specification_v2.docx` from design.md (docx skill), keeping the v1 structure, with the gap table and the verified resources.
- [ ] Commit and push.
