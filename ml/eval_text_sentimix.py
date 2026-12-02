"""Paper §15, text: both text classifiers on code-mixed sentiment test sets they were never trained on.

Pre-specified in the paper: SentiMix (SemEval-2020 Task 9, Hinglish), reporting per-class precision,
recall, macro-F1 and a confusion matrix against the task baseline and a fine-tuned transformer. The
task's official metric is support-weighted F1 (Patwa et al. 2020): the mBERT baseline scored 0.654
and the best system 0.750, so weighted F1 is the number compared with those, and macro-F1 is
reported alongside.

Systems
  team lexicon   ml/their_lexicon.py: the paper's §4 classifier, verbatim from the team's backend
  mindguard      backend/app/services/emotion.py: the trained DistilRoBERTa emotion model + signal fusion

Both emit emotions, not sentiment, so both are mapped. The mappings below were fixed before the first
run and are not tuned on the data:
  team lexicon   happy, calm -> positive; neutral -> neutral; sad, fatigued, anxious, stressed -> negative
  mindguard      happy -> positive; normal -> neutral; sad, angry, anxious, stressed -> negative

Data (local only, never committed; CC BY 4.0, Zenodo 3974927): download Semeval_2020_task9_data.zip
to MINDGUARD_ML_HOME/raw/sentimix and extract it to raw/sentimix/data. The Hinglish test file is
token-per-line CoNLL; tweets are rebuilt by joining tokens, dropping @user handles and URLs, and
repairing mis-encoded emoji. Test gold labels: Hinglish_test_labels.txt (3,000 tweets).

Also reported (not pre-registered, flagged as such): DravidianCodeMix (Zenodo 4750858, CC BY 4.0)
Kannada, Tamil and Malayalam test sets, because the app offers those registers. Their labels map
Positive -> positive, Negative -> negative, unknown_state -> neutral; Mixed_feelings and not-<language>
have no counterpart and are left out.

Writes ml/reports/paper_eval/text.json (summary) and the per-item details under
MINDGUARD_ML_HOME/paper_eval (ml/paper_eval_io.py). Run:
    ~/.mindguard/ml/venv/bin/python ml/eval_text_sentimix.py
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ML = Path(__file__).resolve().parent
sys.path.insert(0, str(ML))
sys.path.insert(0, str(ML.parent / "backend"))

import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_recall_fscore_support  # noqa: E402

from common import ML_HOME  # noqa: E402
from paper_eval_io import save  # noqa: E402
from their_lexicon import analyze as lexicon_analyze  # noqa: E402

SENT = ["positive", "neutral", "negative"]
LEXICON_MAP = {"happy": "positive", "calm": "positive", "neutral": "neutral", "sad": "negative", "fatigued": "negative",
               "anxious": "negative", "stressed": "negative"}
OURS_MAP = {"happy": "positive", "normal": "neutral", "sad": "negative", "angry": "negative", "anxious": "negative",
            "stressed": "negative"}
SENTIMIX = ML_HOME / "raw" / "sentimix" / "data" / "Semeval_2020_task9_data" / "Hinglish"
DRAVIDIAN = ML_HOME / "raw" / "dravidian" / "data"
PUBLISHED = {"baseline_mbert_weighted_f1": 0.654, "best_system_weighted_f1": 0.750}
BOOTSTRAP = 1000


def repair(token: str) -> str:
    try:
        return token.encode("cp1252").decode("utf-8")
    except (UnicodeEncodeError, UnicodeDecodeError):
        return token


def read_conll(path: Path) -> dict[str, str]:
    tweets: dict[str, list[str]] = {}
    uid = None
    for line in path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        parts = line.split("\t")
        if parts[0] == "meta":
            uid = parts[1].strip()
            tweets[uid] = []
        elif uid is not None:
            tweets[uid].append(parts[0])
    out = {}
    for uid, toks in tweets.items():
        kept, skip = [], False
        for t in toks:
            if skip:
                skip = False
                continue
            if t == "@":
                skip = True
                continue
            if t.startswith("http") or t in ("_", "RT"):
                continue
            kept.append(repair(t))
        out[uid] = " ".join(kept).replace(" ' ", "'").strip()
    return out


def sentimix_test() -> tuple[list[str], list[str]]:
    texts = read_conll(SENTIMIX / "Hinglish_test_unalbelled_conll_updated.txt")
    with (SENTIMIX / "Hinglish_test_labels.txt").open(encoding="utf-8") as f:
        gold = {r["Uid"].strip(): r["Sentiment"].strip() for r in csv.DictReader(f)}
    uids = [u for u in gold if u in texts]
    return [texts[u] for u in uids], [gold[u] for u in uids]


def dravidian_test(lang: str) -> tuple[list[str], list[str]] | None:
    """Kannada / Tamil / Malayalam test sets, labels mapped as in the module docstring.
    Lines are "text;label;" and the text itself may contain ';', so split from the right."""
    files = {"kannada": "kannada_sentiment_test.csv", "tamil": "tamil_sentiment_full_test.csv",
             "malayalam": "mal_full_sentiment_test.csv"}
    path = DRAVIDIAN / "DravidianCodeMix" / files[lang]
    if not path.exists():
        return None
    lab_map = {"positive": "positive", "negative": "negative", "unknown_state": "neutral"}
    texts, gold = [], []
    for line in path.read_text(encoding="utf-8").splitlines():
        parts = line.rsplit(";", 2)
        if len(parts) != 3:
            continue
        text, label = parts[0].strip(), parts[1].strip().lower()
        if label in lab_map and text:
            texts.append(text)
            gold.append(lab_map[label])
    return (texts, gold) if texts else None


def scores(gold: list[str], pred: list[str]) -> dict:
    p, r, f, s = precision_recall_fscore_support(gold, pred, labels=SENT, zero_division=0)
    g, pr = np.array(gold), np.array(pred)
    rng = np.random.RandomState(13)
    boots = []
    for _ in range(BOOTSTRAP):
        idx = rng.randint(0, len(g), len(g))
        boots.append(f1_score(g[idx], pr[idx], labels=SENT, average="weighted", zero_division=0))
    return {
        "n": len(gold),
        "accuracy": round(float(accuracy_score(gold, pred)), 4),
        "weighted_f1": round(float(f1_score(gold, pred, labels=SENT, average="weighted", zero_division=0)), 4),
        "weighted_f1_ci95": [round(float(np.percentile(boots, 2.5)), 4), round(float(np.percentile(boots, 97.5)), 4)],
        "macro_f1": round(float(f1_score(gold, pred, labels=SENT, average="macro", zero_division=0)), 4),
        "per_class": {lab: {"precision": round(float(p[i]), 4), "recall": round(float(r[i]), 4), "f1": round(float(f[i]), 4),
                            "support": int(s[i])} for i, lab in enumerate(SENT)},
        "confusion": confusion_matrix(gold, pred, labels=SENT).tolist(),
        "predicted_share": {lab: round(pred.count(lab) / len(pred), 4) for lab in SENT},
    }


def run_systems(texts: list[str]) -> dict[str, dict]:
    from app.services.emotion import fuse_signals, get_emotion_classifier
    from app.services.signals import detect_signals

    clf = get_emotion_classifier()
    assert clf.name.startswith("onnx:"), f"trained emotion model not loaded ({clf.name}): run make models"
    lex_pred, lex_conf, ours_pred, ours_conf = [], [], [], []
    for t in texts:
        emo, conf, _ = lexicon_analyze(t)
        lex_pred.append(LEXICON_MAP[emo])
        lex_conf.append(conf)
        e = fuse_signals(clf.predict(t), detect_signals(t))
        sent = OURS_MAP[e.label]
        ours_pred.append(sent)
        ours_conf.append(sum(v for k, v in e.probs.items() if OURS_MAP[k] == sent))
    return {"team_lexicon": {"pred": lex_pred, "conf": lex_conf, "model": "lexicon (paper §4)"},
            "mindguard": {"pred": ours_pred, "conf": ours_conf, "model": clf.name}}


def evaluate(name: str, texts: list[str], gold: list[str]) -> dict:
    runs = run_systems(texts)
    out = {"set": name, "n": len(gold), "gold_share": {lab: round(gold.count(lab) / len(gold), 4) for lab in SENT}, "systems": {}}
    for sys_name, r in runs.items():
        out["systems"][sys_name] = scores(gold, r["pred"]) | {"model": r["model"]}
        out["systems"][sys_name]["_pred"] = r["pred"]
        out["systems"][sys_name]["_conf"] = [round(c, 4) for c in r["conf"]]
    out["_gold"] = gold
    return out


def main() -> None:
    results = {"published": PUBLISHED, "mappings": {"team_lexicon": LEXICON_MAP, "mindguard": OURS_MAP}, "sets": {}}
    texts, gold = sentimix_test()
    print(f"SentiMix Hinglish test: {len(texts)} tweets")
    results["sets"]["sentimix_hinglish"] = evaluate("SentiMix Hinglish test (pre-registered)", texts, gold) | {"pre_registered": True}
    for lang in ("kannada", "tamil", "malayalam"):
        data = dravidian_test(lang)
        if data is None:
            print(f"DravidianCodeMix {lang}: not found, skipped")
            continue
        print(f"DravidianCodeMix {lang} test: {len(data[0])} comments")
        results["sets"][f"dravidian_{lang}"] = evaluate(f"DravidianCodeMix {lang.title()} test", *data) | {"pre_registered": False}
    save("text", results)
    for key, s in results["sets"].items():
        for sys_name, r in s["systems"].items():
            print(f"{key:22} {sys_name:13} weighted-F1 {r['weighted_f1']:.3f} {r['weighted_f1_ci95']}  macro-F1 {r['macro_f1']:.3f}  "
                  f"pred share {r['predicted_share']}")


if __name__ == "__main__":
    main()
