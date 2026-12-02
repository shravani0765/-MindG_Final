# Emotion classifier data

This file records every dataset used to train or evaluate the MindGuard emotion
classifier: where it comes from, its licence as stated at the source (checked
2026-11-30), how it is mapped to the six labels, and what is filtered out.
`ml/prepare_data.py` rebuilds everything from the original downloads; nothing in
this directory is hand-edited training data.

Labels, in model output order: `happy, sad, angry, anxious, stressed, normal`.

## Licence summary (read this first)

| source | used for | licence at the source | restriction that matters |
|---|---|---|---|
| GoEmotions | happy, sad, angry, anxious, normal | Apache License 2.0 | attribution; underlying text is Reddit comments |
| dair-ai/emotion | happy, sad, angry, anxious | no standard licence; the card says "The dataset should be used for educational and research purposes only." | **education and research only; unclear beyond that** |
| SAD (Stress Annotated Dataset) | stressed | MIT License | attribution; part of the text was scraped from LiveJournal |
| EmpatheticDialogues | happy, sad, angry, anxious | CC BY-NC 4.0 | **non-commercial only**, attribution |
| distilroberta-base (base model) | weights | Apache License 2.0 | attribution |
| `ml/eval/checkins.csv` | evaluation only | written by the author of this repo for MindGuard | none |

**Consequence.** The trained model inherits the strictest terms of its data: it is fit
for an educational, research or other non-commercial deployment of MindGuard.
dair-ai/emotion has no formal licence, only the "educational and research purposes
only" statement, so even that use rests on the card's wording rather than a licence
grant. If MindGuard is ever offered commercially, retrain with
`python ml/prepare_data.py --sources goemotions sad` (Apache 2.0 + MIT only) and re-run
the evaluation: the check-in scores will drop (see `ml/reports/notes.md` for why the
other two sources were added). The same applies before publishing the ONNX file as a
release asset (plan task E2): the asset should carry this notice.

## Sources

### GoEmotions

- Citation: Dorottya Demszky, Dana Movshovitz-Attias, Jeongwoo Ko, Alan Cowen, Gaurav
  Nemade, Sujith Ravi. 2020. *GoEmotions: A Dataset of Fine-Grained Emotions.* ACL 2020.
  https://aclanthology.org/2020.acl-main.372/ (arXiv:2005.00547)
- Data: Hugging Face `google-research-datasets/go_emotions`, config `simplified`
  (54,263 Reddit comments with one or more of 27 emotions or neutral; all three
  original splits are pooled and re-split).
  Original: https://github.com/google-research/google-research/tree/master/goemotions
- Licence: Apache License 2.0. The Hugging Face card states "The GitHub repository
  which houses this dataset has an Apache License 2.0", and the root `LICENSE` of
  google-research/google-research is Apache 2.0. The `goemotions/` folder has no
  separate data licence of its own. The comments themselves come from Reddit.
- Mapping (design section 4): happy <- joy, amusement, excitement, gratitude, love,
  optimism, relief, pride, admiration, caring; sad <- sadness, grief, disappointment,
  remorse; angry <- anger, annoyance, disgust; anxious <- fear, nervousness;
  normal <- neutral. A comment whose labels map to more than one class (1,943), or only
  to unmapped emotions (10,061), is dropped. Unmapped emotions alongside one mapped
  class do not block the row.
- Masked names (`[NAME]`) are replaced with a name from a fixed list, and
  `[RELIGION]` with "religion", so the mask token cannot identify the source.

### dair-ai/emotion

- Citation: Elvis Saravia, Hsien-Chi Toby Liu, Yen-Hao Huang, Junlin Wu, Yi-Shin Chen.
  2018. *CARER: Contextualized Affect Representations for Emotion Recognition.* EMNLP
  2018, pp. 3687-3697. https://doi.org/10.18653/v1/D18-1404
- Data: https://huggingface.co/datasets/dair-ai/emotion, config `split` (20,000 English
  tweets, mostly "i feel ..." sentences, all lowercase without punctuation).
- Licence: **unclear**. The card gives no standard licence, only: "The dataset should
  be used for educational and research purposes only."
- Mapping: sadness -> sad, joy and love -> happy, anger -> angry, fear -> anxious;
  surprise is dropped (719 rows).

### SAD: Stress Annotated Dataset (the stress source)

- Citation: Matthew Louis Mauriello, Emmanuel Thierry Lincoln, Grace Hon, Dorien Simon,
  Dan Jurafsky, Pablo E. Paredes. 2021. *SAD: A Stress Annotated Dataset for Recognizing
  Everyday Stressors in SMS-like Conversational Systems.* CHI 2021 Extended Abstracts.
  https://doi.org/10.1145/3411763.3451799
- Data: https://github.com/PervasiveWellbeingTech/Stress-Annotated-Dataset-SAD
  (`SAD_v1.zip` -> `SAD_v1.xlsx`, 6,850 short sentences, median 12 words, from a chatbot
  pilot, Mechanical Turk and LiveJournal via the Inquire tool, each rated by five
  annotators for whether it describes a stressor and which category).
- Licence: MIT License, "Copyright (c) 2021 PervasiveWellbeingTech" (repo `LICENSE`).
  The licence is the dataset authors' grant; part of the text (sources `Inquire`,
  `InquireComposited`) was scraped from public LiveJournal posts.
- Mapping: `is_stressor == 1` -> stressed, keeping only rows where at least 4 of 5
  raters agreed (`is_stressor_conf >= 0.8`; 396 lower-agreement rows dropped).
  Rows whose top category is "Emotional Turmoil" are dropped (654): they describe a
  feeling ("I'm so lonely", "I was so nervous", "I'm depressed") more than a stressor,
  and overlap the sad and anxious classes.
  SAD labels a sentence as a stressor, not an emotion, so a SAD sentence that names
  worry, fear, sadness or anger and has no stress word ("I'm worried about my exam")
  is dropped as well (560 rows). The 374 non-stressor rows are not used.

### EmpatheticDialogues (added as a domain-fit fix, see below)

- Citation: Hannah Rashkin, Eric Michael Smith, Margaret Li, Y-Lan Boureau. 2019.
  *Towards Empathetic Open-domain Conversation Models: a New Benchmark and Dataset.*
  ACL 2019. https://aclanthology.org/P19-1534/ (arXiv:1811.00207)
- Data: https://github.com/facebookresearch/EmpatheticDialogues,
  https://dl.fbaipublicfiles.com/parlai/empatheticdialogues/empatheticdialogues.tar.gz.
  Only the **situation prompt** of each conversation is used: a short first-person
  description written by a crowd worker of a time they felt a given emotion (median 16
  words). Dialogue turns are not used. 23,149 conversations.
- Licence: Creative Commons Attribution-NonCommercial 4.0 International (repo `LICENSE`).
- Mapping (only emotions that clearly name one of our classes): happy <- joyful,
  excited, proud, grateful, content, hopeful; sad <- sad, lonely, devastated,
  disappointed; angry <- angry, annoyed, furious; anxious <- anxious, afraid, terrified,
  apprehensive. The other 18 emotions are dropped (10,527 situations).

### Considered and not used: Dreaddit

- Citation: Elsbeth Turcan, Kathleen McKeown. 2019. *Dreaddit: A Reddit Dataset for
  Stress Analysis in Social Media.* LOUHI 2019. https://doi.org/10.18653/v1/D19-6213
- Data: http://www.cs.columbia.edu/~eturcan/data/dreaddit.zip
- Not used because no licence or terms of use could be found: the download is a bare
  zip, the paper states none, and the Hugging Face mirror (`andreagasparini/dreaddit`)
  lists none. Its segments are also multi-sentence Reddit posts, which risks the
  stressed class being learnt as "long Reddit post". SAD covers the stress class with
  short sentences under a clear licence instead.

## Processing (ml/prepare_data.py)

1. Load and map each source as above. Whitespace is collapsed.
2. **Stress-vocabulary filter.** dair-ai/emotion labels a tweet by the emotion word in
   it, and its taxonomy has no stress class: "i feel stressed" is labelled sadness or
   anger, "overwhelmed" and "pressured" fear, "burdened" sadness. Rows from the
   non-stress sources (GoEmotions, dair-ai/emotion, EmpatheticDialogues) that contain
   stress vocabulary (stress*, overwhelm*, pressur*, burden*, frazzl*, swamped,
   overwork*, burned/burnt out, burnout) would contradict the `stressed` class, so they
   are dropped (99 + 536 + 66 rows), not relabelled.
3. **Dedupe** on lowercased alphanumeric text across all sources. Texts that occur with
   different labels are dropped entirely; otherwise one copy is kept. Any training text
   that matches a check-in text is dropped (none did).
4. **Cap** each source+label at 8,000 rows (random sample, seed 13), so no source
   dominates a class.
5. **Split** 80/10/10 per source, stratified by label (seed 13). The test split is
   therefore the held-out 10% of every source.

Class counts per split and per source, and the median length per source+label (to
check that length does not give the label away) are in
[`reports/data_counts.md`](reports/data_counts.md) and `reports/data_counts.json`.

Processed CSVs, raw downloads and the Hugging Face cache live outside the repo, under
`$MINDGUARD_ML_HOME` (default `~/.mindguard/ml`).

## The in-domain check-in set (ml/eval/checkins.csv)

- 180 short check-ins, 30 per label, **written and labelled by the author of this
  repo** for MindGuard. It is not drawn from any dataset above.
- They imitate what Indian students and young professionals would type: exams,
  assignments, placements, internships, hostel and PG life, work, deadlines,
  managers, family, sleep, loneliness, good days and ordinary days. The v1 examples
  are included ("I'm okay." normal, "Assignments are too much." stressed, "I can't
  sleep." stressed, "I don't feel like studying." stressed, "I feel lonely." sad);
  the stressed labels for the last two follow the v1 demo, where day 3 is "High
  stress" and day 4 offers the comedy clip that design section 7 allows only for
  Stressed or Anxious.
- Some rows are mildly ambiguous on purpose (for example "I'm okay, a bit tired but
  fine." normal, "Results come out tomorrow and I can't stop thinking about it."
  anxious), but each label is one a reasonable annotator would choose. Anxious rows
  are about worry or fear of an outcome; stressed rows are about load, pressure and
  lack of time.
- It contains no self-harm or suicide content; crisis language has its own evaluation
  set (task M4).
- It was written before any model was trained and is used only to report in-domain
  accuracy and to choose the release model. It is never used for training or for
  checkpoint selection, and nothing was changed in it after seeing model output.

## Voice and face models (added 2026-12-01)

Not trained by us; chosen and measured. See `ml/reports/voice_tone_report.md`.

| source | used for | licence | restriction that matters |
|---|---|---|---|
| [Systran/faster-whisper-base](https://huggingface.co/Systran/faster-whisper-base) (OpenAI Whisper base, CTranslate2) | speech to text | MIT | attribution |
| [audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim](https://huggingface.co/audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim) | tone of voice candidate (arousal, dominance, valence) + a fitted 3-to-4 mapping: **measured, not shipped** (sad recall 0.24, below the bar) | CC BY-NC-SA 4.0 | non-commercial; would need the same licence on any shared adaptation |
| [RAVDESS](https://zenodo.org/records/1188976) speech (Livingstone & Russo 2018) | measuring the tone candidates, and fitting the candidate mapping (actor-disjoint) | CC BY-NC-SA 4.0 | non-commercial; used locally, never redistributed |
| superb/wav2vec2-base-superb-er, superb/hubert-large-superb-er | candidates measured and rejected (near chance on RAVDESS) | Apache-2.0 | not shipped |
| [@vladmandic/face-api](https://github.com/vladmandic/face-api) TinyFaceDetector + FaceExpressionNet | facial expression, in the browser: **built, off by default** (raise-only distress precision 0.77 on fresh actors, below the 0.85 bar) | MIT | attribution; weights in `frontend/public/models/face/` |
| [RAVDESS](https://zenodo.org/records/1188976) video-only speech clips, actors 01-06 and 13-16 | measuring the face reader (`ml/eval_face.py`); one frame of actor 06 is the e2e fixture `face_sad.mjpeg` | CC BY-NC-SA 4.0 | non-commercial; the fixture frame carries the same licence and attribution |

The face expression network is used as published (nothing fitted). See `ml/reports/face_report.md`.

## Evaluating the team's paper (added 2026-12-02)

Test sets for the ICIDA 2026 paper's own protocol (§15), run on the team's estimators and on ours. Used
only for measurement, kept under `MINDGUARD_ML_HOME/raw`, never committed; only aggregate numbers are
published (`ml/reports/paper_evaluation.md`), with per-item predictions kept locally
(`MINDGUARD_ML_HOME/paper_eval`). Nothing is trained or tuned on them.

| source | used for | licence | restriction that matters |
|---|---|---|---|
| [SentiMix](https://zenodo.org/records/3974927) (SemEval-2020 Task 9, Patwa et al. 2020), Hinglish test, 3,000 tweets | text, the pre-registered set (`ml/eval_text_sentimix.py`) | CC BY 4.0 | attribution |
| [DravidianCodeMix](https://zenodo.org/records/4750858) (Chakravarthi et al.), Kannada, Tamil and Malayalam test sets | text, for the app's other registers (not pre-registered, flagged as such) | CC BY 4.0 | attribution |
| FER-2013 (Goodfellow et al. 2013), PrivateTest, 3,589 faces; Hugging Face mirror `DerrickUnleashed/FER-2013`, md5 checked | the visual estimator (`ml/eval_face_fer.py`) | unclear (Kaggle challenge data) | local use and aggregate numbers only; no images published |
| [MELD](https://huggingface.co/datasets/declare-lab/MELD) (Poria et al. 2019), test split, 2,610 utterances | the fusion ablation (`ml/prepare_meld.py`, `ml/tone_features.py`, `ml/eval_fusion_meld.py`): transcript, three frames and 16 kHz audio per utterance | annotations GPL-3.0; clips are from the TV series Friends | local measurement only, clips and frames never redistributed |
| RAVDESS speech (above) | refitting the tone candidate's mapping for the fusion ablation, exactly as in `ml/export_voice_tone.py` | CC BY-NC-SA 4.0 | as above |

`ml/prepare_meld.py` streams `test.tar.gz` clip by clip and keeps up to three frames and a WAV per
utterance (about 0.5 GB), so the 2.2 GB of video is never unpacked. The archive holds two clips for 131
utterances (one under `final_videos_test…`), and one of each pair is cut badly; the one whose length
matches the annotated span is used, and the choice is recorded in `meld/chosen.json`.
