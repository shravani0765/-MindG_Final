"""M2 baseline: TF-IDF (word 1-2 grams) + LogisticRegression (class_weight balanced).

C is chosen on the validation split by macro-F1. The fitted pipeline is saved to
CKPT_DIR/baseline/model.joblib; ml/evaluate.py scores it.

Usage:
    python ml/train_baseline.py [--out DIR]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import joblib  # noqa: E402
from sklearn.feature_extraction.text import TfidfVectorizer  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import f1_score  # noqa: E402
from sklearn.pipeline import Pipeline  # noqa: E402

from common import CKPT_DIR, LABELS, SEED, load_split  # noqa: E402


def build(c: float) -> Pipeline:
    return Pipeline([
        ("tfidf", TfidfVectorizer(ngram_range=(1, 2), min_df=2, sublinear_tf=True,
                                  strip_accents="unicode")),
        ("clf", LogisticRegression(C=c, class_weight="balanced", max_iter=3000,
                                   random_state=SEED)),
    ])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--out", type=Path, default=CKPT_DIR / "baseline")
    ap.add_argument("--grid", type=float, nargs="+", default=[1.0, 2.0, 4.0, 8.0, 16.0, 32.0])
    args = ap.parse_args()

    train, val = load_split("train"), load_split("val")
    results = {}
    best_c, best_f1, best_model = None, -1.0, None
    for c in args.grid:
        model = build(c).fit(train["text"], train["label"])
        f1 = f1_score(val["label"], model.predict(val["text"]), labels=LABELS,
                      average="macro")
        results[str(c)] = round(float(f1), 4)
        print(f"C={c}: val macro-F1 {f1:.4f}")
        if f1 > best_f1:
            best_c, best_f1, best_model = c, f1, model

    args.out.mkdir(parents=True, exist_ok=True)
    joblib.dump(best_model, args.out / "model.joblib")
    meta = {"model": "tfidf-logreg", "C": best_c, "val_macro_f1": round(float(best_f1), 4),
            "grid": results, "ngram_range": [1, 2], "class_weight": "balanced"}
    (args.out / "meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"best C={best_c} (val macro-F1 {best_f1:.4f}); saved to {args.out}")


if __name__ == "__main__":
    main()
