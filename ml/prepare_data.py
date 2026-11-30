"""M1: build the 6-class training data.

Sources (licences and citations in ml/DATA.md):
  goemotions    GoEmotions (simplified), mapped per design section 4
  dair_emotion  dair-ai/emotion ("split" config), surprise dropped
  sad           SAD, Stress Annotated Dataset: short everyday-stressor sentences -> stressed
  empathetic    EmpatheticDialogues situation prompts (optional, --sources)

Writes DATA_DIR/{train,val,test}.csv (text,label,source) and
ml/reports/data_counts.{json,md}.

Usage:
    python ml/prepare_data.py [--sources goemotions dair_emotion sad empathetic]
                              [--cap 8000] [--out DIR]
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
import sys
import tarfile
import urllib.request
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import pandas as pd  # noqa: E402
from sklearn.model_selection import train_test_split  # noqa: E402

from common import CHECKINS_CSV, DATA_DIR, LABELS, RAW_DIR, REPORTS_DIR, SEED  # noqa: E402

GOEMOTIONS_MAP = {
    "happy": ["joy", "amusement", "excitement", "gratitude", "love", "optimism",
              "relief", "pride", "admiration", "caring"],
    "sad": ["sadness", "grief", "disappointment", "remorse"],
    "angry": ["anger", "annoyance", "disgust"],
    "anxious": ["fear", "nervousness"],
    "normal": ["neutral"],
}
GOEMOTIONS_TO_CLASS = {emo: cls for cls, emos in GOEMOTIONS_MAP.items() for emo in emos}

DAIR_MAP = {"sadness": "sad", "joy": "happy", "love": "happy", "anger": "angry",
            "fear": "anxious"}  # surprise is dropped

# EmpatheticDialogues has 32 situation emotions. Only those that clearly name one of
# our classes are used; the rest (surprised, nostalgic, guilty, jealous, prepared,
# anticipating, disgusted, ...) are dropped.
EMPATHETIC_MAP = {
    "happy": ["joyful", "excited", "proud", "grateful", "content", "hopeful"],
    "sad": ["sad", "lonely", "devastated", "disappointed"],
    "angry": ["angry", "annoyed", "furious"],
    "anxious": ["anxious", "afraid", "terrified", "apprehensive"],
}
EMPATHETIC_TO_CLASS = {emo: cls for cls, emos in EMPATHETIC_MAP.items() for emo in emos}

SAD_URL = ("https://github.com/PervasiveWellbeingTech/Stress-Annotated-Dataset-SAD/"
           "raw/main/SAD_v1.zip")
EMPATHETIC_URL = ("https://dl.fbaipublicfiles.com/parlai/empatheticdialogues/"
                  "empatheticdialogues.tar.gz")

# dair-ai/emotion labels by the emotion word in the text, and its taxonomy has no
# stress class, so "i feel stressed" is labelled sadness or anger and "overwhelmed" /
# "pressured" fear. Rows from the non-stress sources that use explicit stress
# vocabulary would contradict the `stressed` class, so they are dropped (not relabelled).
STRESS_TERMS = re.compile(
    r"\b(?:stress\w*|overwhelm\w*|pressur\w*|burden\w*|frazzl\w*|swamped|"
    r"overwork\w*|burn(?:ed|t)\s+out|burnout)\b",
    re.IGNORECASE,
)
# The reverse case: SAD marks a sentence as a stressor, not an emotion. A SAD sentence
# that names worry/fear, sadness or anger and no stress term ("I'm worried about my
# exam") is an anxious/sad/angry example as much as a stressed one, so with
# --sad-drop-other-emotions it is dropped.
OTHER_EMOTION_TERMS = re.compile(
    r"\b(?:worr\w*|nervous\w*|anxi\w*|scared|scary|afraid|fear\w*|panic\w*|terrif\w*|"
    r"frighten\w*|sad|sadness|depress\w*|lonel\w*|cry|crying|heartbr\w*|grie\w*|"
    r"angry|anger|annoy\w*|pissed|furious|irritat\w*|mad at)\b",
    re.IGNORECASE,
)

PLACEHOLDER_NAMES = ["Alex", "Sam", "Priya", "Rahul", "Jordan", "Ananya", "Chris", "Meera"]


def clean(text: str) -> str:
    return re.sub(r"\s+", " ", str(text)).strip()


def dedupe_key(text: str) -> str:
    return re.sub(r"[^a-z0-9 ]", "", text.lower()).strip()


def fill_placeholders(text: str, row_id: str) -> str:
    """GoEmotions masks names as [NAME]; a literal token would be a source tell."""
    h = int(hashlib.md5(row_id.encode()).hexdigest(), 16)
    text = text.replace("[NAME]", PLACEHOLDER_NAMES[h % len(PLACEHOLDER_NAMES)])
    return text.replace("[RELIGION]", "religion")


def load_goemotions(args) -> tuple[pd.DataFrame, dict]:
    from datasets import load_dataset

    ds = load_dataset("google-research-datasets/go_emotions", "simplified")
    names = ds["train"].features["labels"].feature.names
    rows, stats = [], {"total": 0, "multi_class": 0, "unmapped_only": 0}
    for split in ds:
        for ex in ds[split]:
            stats["total"] += 1
            classes = {GOEMOTIONS_TO_CLASS[names[i]] for i in ex["labels"]
                       if names[i] in GOEMOTIONS_TO_CLASS}
            if not classes:
                stats["unmapped_only"] += 1
                continue
            if len(classes) > 1:
                stats["multi_class"] += 1
                continue
            rows.append({"text": clean(fill_placeholders(ex["text"], ex["id"])),
                         "label": classes.pop(), "source": "goemotions"})
    return pd.DataFrame(rows), stats


def load_dair(args) -> tuple[pd.DataFrame, dict]:
    from datasets import load_dataset

    ds = load_dataset("dair-ai/emotion", "split")
    names = ds["train"].features["label"].names
    rows, stats = [], {"total": 0, "surprise_dropped": 0}
    for split in ds:
        for ex in ds[split]:
            stats["total"] += 1
            name = names[ex["label"]]
            if name not in DAIR_MAP:
                stats["surprise_dropped"] += 1
                continue
            rows.append({"text": clean(ex["text"]), "label": DAIR_MAP[name],
                         "source": "dair_emotion"})
    return pd.DataFrame(rows), stats


def download(url: str, target: Path) -> Path:
    if not target.exists():
        target.parent.mkdir(parents=True, exist_ok=True)
        print(f"downloading {url}")
        urllib.request.urlretrieve(url, target)
    return target


def load_sad(args) -> tuple[pd.DataFrame, dict]:
    xlsx = args.sad_path or RAW_DIR / "sad" / "extracted" / "SAD_v1.xlsx"
    if not xlsx.exists():
        zpath = download(SAD_URL, RAW_DIR / "sad" / "SAD_v1.zip")
        with zipfile.ZipFile(zpath) as zf:
            zf.extract("SAD_v1.xlsx", xlsx.parent)
    df = pd.read_excel(xlsx)
    df["sentence"] = df["sentence"].map(clean)
    stats = {"total": int(len(df)),
             "not_stressor": int((df["is_stressor"] != 1).sum())}
    keep = df["is_stressor"] == 1
    low_conf = keep & (df["is_stressor_conf"] < args.sad_min_conf)
    stats["low_agreement"] = int(low_conf.sum())
    keep &= ~low_conf
    # "Emotional Turmoil" sentences describe a feeling ("I'm so lonely", "I was so
    # nervous", "I'm depressed") more than a stressor, and overlap sad/anxious.
    turmoil = keep & (df["top_label"] == "Emotional Turmoil")
    stats["emotional_turmoil_dropped"] = int(turmoil.sum())
    keep &= ~turmoil
    if args.sad_drop_other_emotions:
        other = (keep & df["sentence"].str.contains(OTHER_EMOTION_TERMS)
                 & ~df["sentence"].str.contains(STRESS_TERMS))
        stats["other_emotion_word_dropped"] = int(other.sum())
        keep &= ~other
    out = pd.DataFrame({"text": df.loc[keep, "sentence"], "label": "stressed",
                        "source": "sad"})
    return out, stats


def load_empathetic(args) -> tuple[pd.DataFrame, dict]:
    root = RAW_DIR / "empatheticdialogues"
    data_dir = root / "empatheticdialogues"
    if not (data_dir / "train.csv").exists():
        tpath = download(EMPATHETIC_URL, root / "empatheticdialogues.tar.gz")
        with tarfile.open(tpath) as tf:
            tf.extractall(root, filter="data")
    situations = {}
    for split in ("train", "valid", "test"):
        with open(data_dir / f"{split}.csv", newline="", encoding="utf-8") as f:
            reader = csv.reader(f)
            next(reader)
            for line in reader:
                if len(line) >= 4:  # one situation prompt per conversation
                    situations[line[0]] = (line[2], line[3].replace("_comma_", ","))
    stats = {"conversations": len(situations), "unmapped_emotion": 0}
    rows = []
    for emotion, prompt in situations.values():
        if emotion not in EMPATHETIC_TO_CLASS:
            stats["unmapped_emotion"] += 1
            continue
        rows.append({"text": clean(prompt), "label": EMPATHETIC_TO_CLASS[emotion],
                     "source": "empathetic"})
    return pd.DataFrame(rows), stats


LOADERS = {"goemotions": load_goemotions, "dair_emotion": load_dair, "sad": load_sad,
           "empathetic": load_empathetic}
NON_STRESS_SOURCES = {"goemotions", "dair_emotion", "empathetic"}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--sources", nargs="+", default=list(LOADERS), choices=list(LOADERS))
    ap.add_argument("--cap", type=int, default=8000, help="max rows per source+label")
    ap.add_argument("--sad-path", type=Path, default=None, help="local SAD_v1.xlsx")
    ap.add_argument("--sad-min-conf", type=float, default=0.8,
                    help="min share of SAD raters agreeing it is a stressor")
    ap.add_argument("--sad-drop-other-emotions", action=argparse.BooleanOptionalAction,
                    default=True)
    ap.add_argument("--out", type=Path, default=DATA_DIR)
    ap.add_argument("--reports", type=Path, default=REPORTS_DIR)
    args = ap.parse_args()

    frames, filters = [], {}
    for name in args.sources:
        df, stats = LOADERS[name](args)
        if name in NON_STRESS_SOURCES:
            hit = df["text"].str.contains(STRESS_TERMS)
            stats["stress_vocab_dropped"] = int(hit.sum())
            df = df[~hit]
        frames.append(df)
        filters[name] = stats

    pool = pd.concat(frames, ignore_index=True)
    pool["key"] = pool["text"].map(dedupe_key)
    pool = pool[pool["key"] != ""]
    n_labels = pool.groupby("key")["label"].nunique()
    conflicted = set(n_labels[n_labels > 1].index)
    dedupe = {"before": int(len(pool)),
              "conflicting_label_rows_dropped": int(pool["key"].isin(conflicted).sum())}
    pool = pool[~pool["key"].isin(conflicted)].drop_duplicates("key")
    # The check-in eval set must stay unseen: drop exact matches from the pool.
    if CHECKINS_CSV.exists():
        held_out = set(pd.read_csv(CHECKINS_CSV)["text"].map(dedupe_key))
        overlap = pool["key"].isin(held_out)
        dedupe["checkins_overlap_dropped"] = int(overlap.sum())
        dedupe["checkins_overlap_texts"] = sorted(pool.loc[overlap, "text"].tolist())
        pool = pool[~overlap]
    dedupe["after"] = int(len(pool))
    pre_cap = pool.groupby(["source", "label"]).size()

    capped = [grp.sample(n=min(len(grp), args.cap), random_state=SEED)
              for _, grp in pool.groupby(["source", "label"])]
    pool = pd.concat(capped, ignore_index=True)

    parts = {"train": [], "val": [], "test": []}
    for _, grp in pool.groupby("source"):
        strat = grp["label"] if grp["label"].nunique() > 1 else None
        tr, rest = train_test_split(grp, test_size=0.2, random_state=SEED, stratify=strat)
        strat_rest = rest["label"] if strat is not None else None
        va, te = train_test_split(rest, test_size=0.5, random_state=SEED,
                                  stratify=strat_rest)
        parts["train"].append(tr)
        parts["val"].append(va)
        parts["test"].append(te)

    args.out.mkdir(parents=True, exist_ok=True)
    counts = {}
    for split, frames_ in parts.items():
        df = pd.concat(frames_).sample(frac=1.0, random_state=SEED)
        df[["text", "label", "source"]].to_csv(args.out / f"{split}.csv", index=False)
        counts[split] = df.groupby(["source", "label"]).size()

    table = pd.DataFrame(counts).fillna(0).astype(int)
    table["total"] = table.sum(axis=1)
    table["pre_cap"] = pre_cap.reindex(table.index).astype(int)
    all_rows = pd.concat([pd.concat(f) for f in parts.values()])
    words = all_rows.assign(n=all_rows["text"].str.split().str.len())
    table["median_words"] = words.groupby(["source", "label"])["n"].median() \
        .reindex(table.index)
    by_label = table.groupby(level="label")[["train", "val", "test", "total"]].sum()
    by_label = by_label.reindex(LABELS).fillna(0).astype(int)

    print("Rows per source and label:")
    print(table.to_string())
    print("\nRows per label (all sources):")
    print(by_label.to_string())
    print("\nFilters:", json.dumps(filters, indent=1))
    print("Dedupe:", dedupe)

    args.reports.mkdir(parents=True, exist_ok=True)
    settings = {"sources": args.sources, "cap_per_source_label": args.cap,
                "sad_min_conf": args.sad_min_conf,
                "sad_drop_other_emotions": args.sad_drop_other_emotions, "seed": SEED}
    out_json = {
        "settings": settings, "filters": filters, "dedupe": dedupe,
        "per_source_label": {f"{s}/{lab}": {k: (float(v) if k == "median_words" else int(v))
                                            for k, v in row.items()}
                             for (s, lab), row in table.iterrows()},
        "per_label": {lab: {k: int(v) for k, v in row.items()}
                      for lab, row in by_label.iterrows()},
    }
    (args.reports / "data_counts.json").write_text(json.dumps(out_json, indent=2) + "\n")
    md = ["# Training data counts", "",
          f"Generated by `ml/prepare_data.py`: sources {', '.join(args.sources)}; cap "
          f"{args.cap} per source+label; split 80/10/10 stratified per source; seed {SEED}.",
          "", "## Per label", "", by_label.to_markdown(), "",
          "## Per source and label", "",
          "`pre_cap` is the row count after mapping, filtering and dedupe, before the cap. "
          "`median_words` checks that length does not give the label away.", "",
          table.to_markdown(), "",
          "## Filters", "", "```json", json.dumps(filters, indent=2), "```", "",
          "## Dedupe", "", "```json", json.dumps(dedupe, indent=2), "```", ""]
    (args.reports / "data_counts.md").write_text("\n".join(md))
    print(f"\nWrote {args.out}/{{train,val,test}}.csv and {args.reports}/data_counts.*")


if __name__ == "__main__":
    main()
