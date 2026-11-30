## How we got here

### 1. First data version: the stressed class learnt the wrong thing

The first data build used only the three sources the plan names: GoEmotions,
dair-ai/emotion and SAD (stress-vocabulary filter on, SAD other-emotion filter off).
Both models did well on that data's own test split and badly on the check-ins
(numbers in `earlier_runs.json`; that test split is different from the one below):

| v1 data | val macro-F1 | v1 test macro-F1 | checkins macro-F1 | checkins lowercase |
|---|---|---|---|---|
| TF-IDF + LR | 0.7716 | 0.7574 | 0.5551 | n/a |
| distilroberta (stopped at epoch 1.33) | 0.8513 | 0.8358 | 0.4153 | 0.4722 |

The transformer called 24 of the 30 sad check-ins `stressed`, "I feel lonely."
included, and most angry and anxious ones too. The TF-IDF model did the same with
anything mentioning work, exams, family or worry (stressed recall 0.933, precision
0.346). The cause is the shape of the data, not the emotion:

- SAD was the only source of first-person sentences about everyday life (work, exams,
  family, money), written in sentence case. Every SAD row is `stressed`.
- The other emotions came from dair-ai/emotion tweets ("i feel ...", all lowercase,
  no punctuation) and GoEmotions Reddit comments, which rarely talk about one's own day.

So `stressed` was learnt as "a sentence-case, first-person sentence about daily life",
which describes nearly every check-in. Lowercasing the check-ins raised the v1
transformer from 0.4153 to 0.4722, which confirms that surface form was part of the
signal. This is the check-in version of the "stressed = long Reddit post" risk.

### 2. Fixes

All fixes are in the data or in training. None looks at the check-in labels, and the
check-in file was not changed after the first model was scored.

1. **SAD other-emotion filter.** SAD labels stressors, not emotions. SAD sentences
   that name worry, fear, sadness or anger and have no stress word are dropped
   (560 rows), so "I'm worried about my exam" does not teach `stressed`.
2. **EmpatheticDialogues situation prompts** for happy, sad, angry and anxious: short
   first-person descriptions of everyday situations in sentence case, the same shape
   as SAD and as the check-ins, so shape no longer identifies `stressed`.
   It also nearly doubles the smallest emotion class (anxious, 2,952 -> 5,662 rows).
3. **Casing and punctuation augmentation** (run `distilroberta_v2_caseaug`): each
   training example has a 50% chance of being re-cased, either lowercased without
   final punctuation or capitalised with a full stop, so casing cannot identify the
   source.

TF-IDF ablation (C=8, check-in macro-F1, val macro-F1 in brackets): v1 0.5551
(0.7716); + SAD filter 0.6160 (0.7725); + EmpatheticDialogues 0.7146 (0.7292); both
0.7307 (0.7383). Validation scores fall because the added source makes the validation
split harder; they are not comparable across data versions.

### 3. Runs on the final data

| run | epochs | case aug | best step (epoch) | val macro-F1 | test macro-F1 | checkins macro-F1 (95% CI) | checkins lowercase | T | train min |
|---|---|---|---|---|---|---|---|---|---|
| tfidf-logreg | - | - | C=4 | 0.7422 | 0.7372 | 0.7311 (0.67-0.79) | 0.7311 | - | <1 |
| distilroberta_v2 | 3 | no | 4491 (3.0) | 0.8377 | 0.8304 | 0.7674 (0.71-0.82) | 0.6892 | 1.3672 | 39.65 |
| distilroberta_v2_caseaug | 2 | 0.5 | 2495 (1.67) | 0.8275 | 0.8202 | 0.7726 (0.72-0.82) | 0.7621 | 1.1743 | 36.92 |

Both transformer runs use distilroberta-base, max length 128, lr 3e-5, batch 32,
class-weighted cross-entropy (weights N / (6 n_c)), AdamW with 6% warmup and linear
decay, checkpoint selection by validation macro-F1 (three evaluations per epoch) and
a temperature fitted on validation NLL.

- **Release: `distilroberta_v2_caseaug`**, by the rule (best check-in macro-F1). The
  margin over `distilroberta_v2` (0.7726 vs 0.7674) is well inside the bootstrap
  interval, so on the check-ins alone the two are a tie. The case-augmented model is
  much steadier on lowercase input (0.7621 vs 0.6892), which was not used to choose
  but is how many people type on a phone. It gives up 0.0102 test macro-F1, mostly
  on GoEmotions (0.7088 vs 0.7290 macro-F1 over that source's labels).
- The case-augmented run has 2 epochs, not 3. A 3-epoch attempt was stopped at about
  step 900 when another training job started on the same GPU and the step time
  doubled. It was restarted with 2 epochs to stay close to the time budget; in
  `distilroberta_v2` validation macro-F1 gained only 0.004 after epoch 2. Wall-clock
  training was about 101 minutes in total (13 for the v1-data run, 40 + 11 + 37 for
  the rest), over the 90-minute guide, partly because of that GPU contention.
- The v1-data transformer run was stopped at epoch 1.33 once the check-in failure was
  clear and validation had flattened.

### 4. Known weaknesses (read before relying on the labels)

1. **`normal` is weak on check-ins: F1 0.300, recall 0.200 (6 of 30).** Ordinary-day
   check-ins go to happy (12), stressed (6), sad (4) and anxious (2). "I'm okay." is
   read as happy (0.95), "Nothing much, just a regular day." as stressed (0.90). The
   only `normal` source is GoEmotions `neutral`, Reddit replies that rarely narrate
   one's own day, and in the training data "okay / fine / alright" phrasing appears
   more often under happy (189 rows) than under normal (33). No licensed source of
   neutral first-person daily narration was found: SAD's non-stressor rows are too
   few and mixed (188 rows with at least 4 of 5 raters agreeing, many not neutral),
   and DailyDialog is CC BY-NC-SA with its homepage gone. For the backend this
   matters because an ordinary day read as `stressed` raises the design section 5.1
   stress estimate (weight 7 instead of 2); the "Did I get this right?" correction is
   the mitigation until better data exists.
2. Two v1 demo sentences come out differently from the v1 table: "I'm okay." -> happy
   (v1: Normal) and "Assignments are too much." -> normal (v1: Stressed). Day 2 of the
   demo still counts as strained through the `overload` signal, but the chip will
   show the model's label. They were not patched: tuning on single check-ins would
   just memorise the evaluation set.
3. Sad or angry check-ins about home, work or hostel life are sometimes read as
   stressed ("Haven't spoken to anyone properly in days." stressed 0.96, "My parents
   are fighting again and it makes me sad." stressed 0.94).
4. The check-in set is small (180 rows) and written by one person, so its scores carry
   wide intervals and the author's own sense of the labels.
5. Licences: the model is trained on dair-ai/emotion ("educational and research
   purposes only") and EmpatheticDialogues (CC BY-NC 4.0). See `ml/DATA.md`.

### Reproduce

```bash
python3.13 -m venv ~/.mindguard/ml/venv && ~/.mindguard/ml/venv/bin/pip install -r ml/requirements.txt
PY=~/.mindguard/ml/venv/bin/python
$PY ml/prepare_data.py                     # downloads, maps, splits -> ~/.mindguard/ml/data/processed
$PY ml/train_baseline.py
$PY ml/train_transformer.py --run distilroberta_v2
$PY ml/train_transformer.py --run distilroberta_v2_caseaug --case-aug 0.5 --epochs 2
$PY ml/evaluate.py --runs distilroberta_v2 distilroberta_v2_caseaug
$PY ml/export_onnx.py --out backend/app/models/emotion
$PY ml/smoke_onnx.py backend/app/models/emotion
```
