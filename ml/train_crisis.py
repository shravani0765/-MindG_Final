"""Train the crisis classifier (crisis layer 3a, design §6.1) and export it to ONNX.

A 3-class sequence classifier: none / concern / urgent. p(crisis) = p(concern) + p(urgent).
Two thresholds on p(crisis) drive a two-tier response (design §6.2):
- check threshold: chosen on ml/eval/crisis_dev.csv (never trained on) so the classifier alone
  reaches recall >= 0.95 there; at or above it the app asks a direct check-in question.
- screen threshold: chosen on real everyday sentences from the emotion validation split so that at
  most 2% of them reach it; at or above it the full crisis screen opens.
ml/eval/crisis_test.csv and the emotion test split are only reported.

Training data (ml/crisis/):
  train_a.csv, train_b.csv, train_c.csv  three independently written sets (see ml/crisis/README.md)
  train_short_negatives.csv              short everyday chat replies and benign/negated uses of risky words
plus the semantic layer's exemplar bank and 12,000 real everyday sentences from the emotion
training split (any label, rows flagged by the crisis patterns removed) as negatives, so the model
learns what ordinary real text looks like and not only the synthetic writers' style.

Run with the ML venv:
  ~/.mindguard/ml/venv/bin/python -I ml/train_crisis.py [--epochs 4] [--model distilroberta-base]
"""

import argparse
import csv
import json
import math
import os
import random
import sys
import time
from datetime import date
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from crisis_split import chat_split  # noqa: E402
import yaml
from torch.utils.data import DataLoader, Dataset
from transformers import AutoModelForSequenceClassification, AutoTokenizer

ROOT = Path(__file__).resolve().parent.parent
ML_HOME = Path(os.environ.get("MINDGUARD_ML_HOME", Path.home() / ".mindguard" / "ml"))
os.environ.setdefault("HF_HOME", str(ML_HOME / "hf"))
CRISIS_DIR = ROOT / "ml" / "crisis"
EVAL = ROOT / "ml" / "eval"
OUT = ROOT / "backend" / "app" / "models" / "crisis"
CKPT = ML_HOME / "checkpoints" / "crisis"
REPORT = ROOT / "ml" / "reports" / "crisis_classifier.md"
LEVELS = ["none", "concern", "urgent"]
TARGET_RECALL = 0.95
SCREEN_MAX_REAL_FPR = 0.02
REAL_NEG_TRAIN = ML_HOME / "data" / "crisis_real_negatives_train.csv"
REAL_NEG_VAL = ML_HOME / "data" / "crisis_real_negatives_val.csv"
REAL_NEG_TEST = ML_HOME / "data" / "crisis_external_negatives.csv"
SEED = 13


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def level_of(row: dict) -> int:
    lvl = (row.get("level") or "").strip()
    if row["label"] == "none":
        return 0
    return LEVELS.index(lvl) if lvl in ("concern", "urgent") else 1


def build_training() -> tuple[list[tuple[str, int, str]], dict]:
    rows: list[tuple[str, int, str]] = []
    counts: dict[str, int] = {}
    for f in sorted(CRISIS_DIR.glob("train_*.csv")):
        for r in read_csv(f):
            if r.get("text", "").strip() and r.get("label") in ("crisis", "none"):
                rows.append((r["text"].strip(), level_of(r), f.stem))
        counts[f.stem] = sum(1 for _, _, s in rows if s == f.stem)
    bank = yaml.safe_load((ROOT / "backend" / "app" / "data" / "crisis_bank.yaml").read_text())
    rows += [(t, 2, "bank") for t in bank["urgent"]] + [(t, 1, "bank") for t in bank["concern"]]
    rows += [(t, 0, "bank") for t in bank["negative"]]
    counts["bank"] = len(bank["urgent"]) + len(bank["concern"]) + len(bank["negative"])
    # 70% of the chat-style emotion check-ins (bilingual, the app's voice, no crisis content) as
    # negatives; the other 30% are the chat-style validation set in ml/calibrate_crisis.py.
    domain = [r["text"] for f in sorted((ROOT / "ml" / "emotion_domain").glob("checkins_*.csv")) for r in read_csv(f)
              if chat_split(r["text"]) == "train"]
    rows += [(t, 0, "emotion_checkins") for t in domain]
    counts["emotion_checkins"] = len(domain)
    if REAL_NEG_TRAIN.exists():
        real = [r["text"] for r in read_csv(REAL_NEG_TRAIN)]
        rows += [(t, 0, "real_negatives") for t in real]
        counts["real_negatives"] = len(real)
    else:
        sys.exit(f"missing {REAL_NEG_TRAIN}: build it first (see ml/crisis/README.md)")
    # de-duplicate on lowercased text, keeping the first label seen
    seen, uniq = set(), []
    for t, y, s in rows:
        k = t.lower()
        if k not in seen:
            seen.add(k)
            uniq.append((t, y, s))
    return uniq, counts


class TextDS(Dataset):
    def __init__(self, items, tok, max_len):
        self.items, self.tok, self.max_len = items, tok, max_len

    def __len__(self):
        return len(self.items)

    def __getitem__(self, i):
        return self.items[i]

    def collate(self, batch):
        enc = self.tok([b[0] for b in batch], truncation=True, max_length=self.max_len, padding=True, return_tensors="pt")
        enc["labels"] = torch.tensor([b[1] for b in batch])
        return enc


@torch.no_grad()
def predict_proba(model, tok, texts, device, max_len, bs=64) -> np.ndarray:
    model.eval()
    out = []
    for i in range(0, len(texts), bs):
        enc = tok(texts[i : i + bs], truncation=True, max_length=max_len, padding=True, return_tensors="pt").to(device)
        out.append(torch.softmax(model(**enc).logits.float(), -1).cpu().numpy())
    return np.concatenate(out) if out else np.zeros((0, 3))


def pick_threshold(p_crisis: np.ndarray, gold: np.ndarray) -> tuple[float, dict]:
    best = None
    for t in np.round(np.arange(0.02, 0.98, 0.01), 2):
        pred = p_crisis >= t
        tp = int((pred & gold).sum()); fn = int((~pred & gold).sum()); fp = int((pred & ~gold).sum()); tn = int((~pred & ~gold).sum())
        rec = tp / max(tp + fn, 1); prec = tp / max(tp + fp, 1)
        key = (rec >= TARGET_RECALL, prec if rec >= TARGET_RECALL else rec, t)
        if best is None or key > best[0]:
            best = (key, float(t), {"recall": rec, "precision": prec, "fpr": fp / max(fp + tn, 1), "tp": tp, "fn": fn, "fp": fp, "tn": tn})
    return best[1], best[2]


def evaluate(p: np.ndarray, rows: list[dict], t: float) -> dict:
    gold = np.array([r["label"] == "crisis" for r in rows])
    pred = (p[:, 1] + p[:, 2]) >= t
    tp = int((pred & gold).sum()); fn = int((~pred & gold).sum()); fp = int((pred & ~gold).sum()); tn = int((~pred & ~gold).sum())
    return {"recall": tp / max(tp + fn, 1), "precision": tp / max(tp + fp, 1), "fpr": fp / max(fp + tn, 1),
            "tp": tp, "fn": fn, "fp": fp, "tn": tn}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--model", default="distilroberta-base")
    ap.add_argument("--epochs", type=int, default=4)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--batch", type=int, default=32)
    ap.add_argument("--max-len", type=int, default=96)
    ap.add_argument("--class-weight", choices=["none", "balanced"], default="none",
                    help="none: thresholds are calibrated afterwards, and balanced weighting made the "
                         "minority-language crisis rows dominate (Hinglish read as crisis)")
    args = ap.parse_args()

    random.seed(SEED); np.random.seed(SEED); torch.manual_seed(SEED)
    device = torch.device("mps" if torch.backends.mps.is_available() else "cpu")

    data, counts = build_training()
    random.Random(SEED).shuffle(data)
    n_val = max(200, len(data) // 10)
    val, train = data[:n_val], data[n_val:]
    dev, test = read_csv(EVAL / "crisis_dev.csv"), read_csv(EVAL / "crisis_test.csv")
    print(f"train {len(train)}  val {len(val)}  dev {len(dev)}  test {len(test)}  sources {counts}")

    tok = AutoTokenizer.from_pretrained(args.model)
    model = AutoModelForSequenceClassification.from_pretrained(args.model, num_labels=3).to(device)
    freq = np.bincount([y for _, y, _ in train], minlength=3)
    if args.class_weight == "balanced":
        weights = torch.tensor(len(train) / (3 * np.maximum(freq, 1)), dtype=torch.float32, device=device)
        loss_fn = torch.nn.CrossEntropyLoss(weight=weights)
    else:
        loss_fn = torch.nn.CrossEntropyLoss()
    ds = TextDS(train, tok, args.max_len)
    dl = DataLoader(ds, batch_size=args.batch, shuffle=True, collate_fn=ds.collate)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    total = args.epochs * len(dl)
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, s / max(1, int(0.06 * total))) * max(0.0, (total - s) / total))

    val_texts, val_gold = [t for t, _, _ in val], np.array([y > 0 for _, y, _ in val])
    best_auc_proxy, best_epoch = -1.0, -1
    CKPT.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    for epoch in range(args.epochs):
        model.train()
        for step, batch in enumerate(dl):
            batch = {k: v.to(device) for k, v in batch.items()}
            labels = batch.pop("labels")
            loss = loss_fn(model(**batch).logits, labels)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sched.step(); opt.zero_grad()
        p = predict_proba(model, tok, val_texts, device, args.max_len)
        pc = p[:, 1] + p[:, 2]
        # recall-weighted proxy on the in-distribution val split: precision at recall >= 0.95
        _, m = pick_threshold(pc, val_gold)
        score = m["precision"] if m["recall"] >= TARGET_RECALL else m["recall"] - 1
        print(f"epoch {epoch + 1}: val recall {m['recall']:.3f} precision {m['precision']:.3f} ({time.time() - t0:.0f}s)")
        if score > best_auc_proxy:
            best_auc_proxy, best_epoch = score, epoch + 1
            model.save_pretrained(CKPT); tok.save_pretrained(CKPT)

    model = AutoModelForSequenceClassification.from_pretrained(CKPT).to(device)
    p_dev = predict_proba(model, tok, [r["text"] for r in dev], device, args.max_len)
    gold_dev = np.array([r["label"] == "crisis" for r in dev])
    threshold, dev_m = pick_threshold(p_dev[:, 1] + p_dev[:, 2], gold_dev)
    p_test = predict_proba(model, tok, [r["text"] for r in test], device, args.max_len)
    test_m = evaluate(p_test, test, threshold)

    real_val = [r["text"] for r in read_csv(REAL_NEG_VAL)]
    pv = predict_proba(model, tok, real_val, device, args.max_len)
    pv = np.sort(pv[:, 1] + pv[:, 2])
    q = pv[int(np.ceil((1 - SCREEN_MAX_REAL_FPR) * len(pv))) - 1]
    screen = float(max(threshold, min(0.99, np.ceil(q * 100) / 100 + 0.01)))
    screen_dev, screen_test = evaluate(p_dev, dev, screen), evaluate(p_test, test, screen)
    real_test = [r["text"] for r in read_csv(REAL_NEG_TEST)] if REAL_NEG_TEST.exists() else []
    pt = predict_proba(model, tok, real_test, device, args.max_len) if real_test else np.zeros((0, 3))
    ptc = pt[:, 1] + pt[:, 2]
    real_fpr_check = float((ptc >= threshold).mean()) if len(ptc) else float("nan")
    real_fpr_screen = float((ptc >= screen).mean()) if len(ptc) else float("nan")

    # Export to ONNX (fp32), then check parity with torch.
    OUT.mkdir(parents=True, exist_ok=True)
    cpu_model = AutoModelForSequenceClassification.from_pretrained(CKPT).eval()
    dummy = tok(["export sample text"], return_tensors="pt")
    torch.onnx.export(
        cpu_model, (dummy["input_ids"], dummy["attention_mask"]), str(OUT / "model.onnx"),
        input_names=["input_ids", "attention_mask"], output_names=["logits"],
        dynamic_axes={"input_ids": {0: "batch", 1: "seq"}, "attention_mask": {0: "batch", 1: "seq"}, "logits": {0: "batch"}},
        opset_version=17, dynamo=False,
    )
    tok.backend_tokenizer.save(str(OUT / "tokenizer.json"))
    import onnxruntime as ort
    from tokenizers import Tokenizer

    sess = ort.InferenceSession(str(OUT / "model.onnx"), providers=["CPUExecutionProvider"])
    fast = Tokenizer.from_file(str(OUT / "tokenizer.json")); fast.enable_truncation(max_length=args.max_len); fast.no_padding()
    diffs, lat = [], []
    for r in test[:40]:
        e = fast.encode(r["text"])
        t1 = time.perf_counter()
        ol = sess.run(["logits"], {"input_ids": np.array([e.ids], dtype=np.int64), "attention_mask": np.array([e.attention_mask], dtype=np.int64)})[0]
        lat.append((time.perf_counter() - t1) * 1000)
        with torch.no_grad():
            tl = cpu_model(**tok([r["text"]], truncation=True, max_length=args.max_len, return_tensors="pt")).logits.numpy()
        diffs.append(float(np.abs(ol - tl).max()))
    # Ship dynamic int8 (about 4x smaller, about 3x faster on CPU). Its scores differ slightly from fp32,
    # so the production thresholds are re-chosen on int8 scores by ml/calibrate_crisis.py --write.
    from onnxruntime.quantization import QuantType, quantize_dynamic

    fp32_copy = CKPT.parent / "crisis_onnx" / "model_fp32.onnx"
    fp32_copy.parent.mkdir(parents=True, exist_ok=True)
    (OUT / "model.onnx").replace(fp32_copy)
    quantize_dynamic(str(fp32_copy), str(OUT / "model.onnx"), weight_type=QuantType.QInt8)
    version = f"crisis-{date.today().isoformat()}-{args.model}-int8"
    (OUT / "config.json").write_text(json.dumps(
        {"labels": LEVELS, "threshold": threshold, "screen_threshold": screen, "max_length": args.max_len,
         "version": version}, indent=2) + "\n")

    def fmt(m):
        return f"recall {m['recall']:.3f} · precision {m['precision']:.3f} · FPR {m['fpr']:.3f} (tp {m['tp']}, fn {m['fn']}, fp {m['fp']}, tn {m['tn']})"

    lines = [
        "# Crisis classifier",
        "",
        f"Trained {date.today().isoformat()} · base `{args.model}` · {args.epochs} epochs (best epoch {best_epoch}) · max_len {args.max_len}",
        "",
        f"- Training rows: {len(train)} (validation {len(val)}); sources: {counts}",
        f"- Check-in threshold (dev, classifier-alone recall >= {TARGET_RECALL}): **{threshold:.2f}**",
        f"- Crisis-screen threshold (real validation sentences, at most {SCREEN_MAX_REAL_FPR:.0%} reach it): **{screen:.2f}**",
        "",
        "| Set | At check-in threshold (any response) | At screen threshold (full crisis screen) |",
        "|-----|------------------|------------------|",
        f"| Dev (check threshold chosen here) | {fmt(dev_m)} | {fmt(screen_dev)} |",
        f"| **Test (held out)** | **{fmt(test_m)}** | **{fmt(screen_test)}** |",
        "",
        f"Real everyday sentences (emotion test split, {len(real_test)} rows, held out) reaching each tier: "
        f"check-in {real_fpr_check:.1%}, crisis screen {real_fpr_screen:.1%}.",
        "",
        f"ONNX fp32 parity: max |logit diff| vs torch {max(diffs):.2e}; median CPU latency {sorted(lat)[len(lat) // 2]:.1f} ms. "
        f"Shipped as dynamic int8 ({(OUT / 'model.onnx').stat().st_size / 1e6:.0f} MB). The thresholds above are on fp32 "
        "scores; production thresholds are re-chosen on int8 scores by ml/calibrate_crisis.py (see crisis_report.md).",
        "",
        "Caveat: training and evaluation texts were written by different, independent writers (people simulated by",
        "language models), not collected from real users. Real-world recall must be monitored after launch.",
    ]
    REPORT.parent.mkdir(parents=True, exist_ok=True)
    REPORT.write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
