"""Domain adaptation: continue training the released emotion model on in-app-style check-ins.

The base corpora (GoEmotions, dair-ai/emotion, EmpatheticDialogues, SAD) contain almost no
neutral first-person daily updates, so `normal` check-ins were mostly read as happy or stressed
(check-in F1 0.30). This script continues training from the released checkpoint on:
  - ml/emotion_domain/checkins_*.csv: short check-ins written by two independent writers in the
    app's voice (students; young professionals), labelled with the six classes. They never saw
    ml/eval/checkins.csv, and near-duplicates of it were removed.
  - an equal-sized, label-balanced sample of the original training split, so the model keeps what
    it learned (no catastrophic forgetting).
The best checkpoint is chosen on the mean of original-validation and domain-validation macro-F1,
and the temperature is refitted on both. ml/eval/checkins.csv stays held out for evaluate.py.

Outputs CKPT_DIR/<run>/ in the same format as train_transformer.py (best/, calibration.json,
train_log.json), so `evaluate.py --runs ... <run>` and `export_onnx.py` work unchanged.

Usage:
    ~/.mindguard/ml/venv/bin/python -I ml/finetune_domain.py --run distilroberta_v3_domain
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
import torch  # noqa: E402
from sklearn.metrics import f1_score  # noqa: E402
from torch.utils.data import DataLoader  # noqa: E402
from transformers import AutoModelForSequenceClassification, AutoTokenizer  # noqa: E402

from common import CKPT_DIR, LABEL2ID, LABELS, ML_DIR, REPORTS_DIR, SEED, load_split, seed_everything  # noqa: E402
from train_transformer import Collator, fit_temperature, nll_and_ece, pick_device, predict_logits  # noqa: E402

DOMAIN_DIR = ML_DIR / "emotion_domain"


def macro_f1(logits: np.ndarray, y: np.ndarray) -> float:
    return float(f1_score(y, logits.argmax(1), labels=list(range(len(LABELS))), average="macro", zero_division=0))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", default="distilroberta_v3_domain")
    ap.add_argument("--base-run", default="distilroberta_v2_caseaug")
    ap.add_argument("--epochs", type=float, default=2.0)
    ap.add_argument("--lr", type=float, default=2e-5)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--max-length", type=int, default=128)
    ap.add_argument("--case-aug", type=float, default=0.5)
    ap.add_argument("--evals-per-epoch", type=int, default=4)
    args = ap.parse_args()

    seed_everything(SEED)
    device = pick_device()
    out_dir = CKPT_DIR / args.run
    out_dir.mkdir(parents=True, exist_ok=True)

    domain = pd.concat([pd.read_csv(p, keep_default_na=False) for p in sorted(DOMAIN_DIR.glob("checkins_*.csv"))])
    domain = domain[domain["label"].isin(LABELS)].drop_duplicates("text").sample(frac=1.0, random_state=SEED)
    n_dval = max(60, len(domain) // 7)
    d_val, d_train = domain.iloc[:n_dval], domain.iloc[n_dval:]

    base_train, base_val = load_split("train"), load_split("val")
    per_label = max(1, len(d_train) // len(LABELS))
    replay = pd.concat([g.sample(n=min(len(g), per_label), random_state=SEED)
                        for _, g in base_train.groupby("label")])
    train = pd.concat([d_train[["text", "label"]], replay[["text", "label"]]]).sample(frac=1.0, random_state=SEED)
    print(f"domain train {len(d_train)}, domain val {len(d_val)}, replay {len(replay)}, total {len(train)}", flush=True)
    print("domain label counts", d_train["label"].value_counts().to_dict(), flush=True)

    base_dir = CKPT_DIR / args.base_run / "best"
    tok = AutoTokenizer.from_pretrained(base_dir, use_fast=True)
    model = AutoModelForSequenceClassification.from_pretrained(base_dir).to(device)

    pairs = list(zip(train["text"].tolist(), train["label"].map(LABEL2ID).tolist()))
    loader = DataLoader(pairs, batch_size=args.batch_size, shuffle=True,
                        collate_fn=Collator(tok, args.max_length, args.case_aug),
                        generator=torch.Generator().manual_seed(SEED))
    total = int(math.ceil(len(loader) * args.epochs))
    eval_every = max(1, len(loader) // args.evals_per_epoch)
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    warm = max(1, int(0.06 * total))
    sched = torch.optim.lr_scheduler.LambdaLR(opt, lambda s: min(1.0, (s + 1) / warm) * max(0.0, (total - s) / total))
    loss_fn = torch.nn.CrossEntropyLoss()

    yb, yd = base_val["label"].map(LABEL2ID).to_numpy(), d_val["label"].map(LABEL2ID).to_numpy()
    bt, dt = base_val["text"].tolist(), d_val["text"].tolist()

    def evaluate() -> tuple[float, float, float]:
        fb = macro_f1(predict_logits(model, tok, bt, device, args.max_length), yb)
        fd = macro_f1(predict_logits(model, tok, dt, device, args.max_length), yd)
        return (fb + fd) / 2, fb, fd

    start_score = evaluate()
    print(f"start: combined {start_score[0]:.4f} (base val {start_score[1]:.4f}, domain val {start_score[2]:.4f})", flush=True)
    best = (-1.0, 0, 0.0, 0.0)
    log = []
    step, t0 = 0, time.time()
    while step < total:
        for batch in loader:
            model.train()
            batch = {k: v.to(device) for k, v in batch.items()}
            labels = batch.pop("labels")
            loss = loss_fn(model(**batch).logits, labels)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step(); sched.step(); opt.zero_grad()
            step += 1
            if step % eval_every == 0 or step == total:
                comb, fb, fd = evaluate()
                log.append({"step": step, "combined": comb, "base_val": fb, "domain_val": fd})
                print(f"step {step}/{total}: combined {comb:.4f} base {fb:.4f} domain {fd:.4f} ({time.time() - t0:.0f}s)", flush=True)
                if comb > best[0]:
                    best = (comb, step, fb, fd)
                    model.save_pretrained(out_dir / "best")
                    tok.save_pretrained(out_dir / "best")
            if step >= total:
                break

    model = AutoModelForSequenceClassification.from_pretrained(out_dir / "best").to(device)
    lv = np.concatenate([predict_logits(model, tok, bt, device, args.max_length),
                         predict_logits(model, tok, dt, device, args.max_length)])
    yv = np.concatenate([yb, yd])
    t = fit_temperature(lv, yv)
    nll1, ece1 = nll_and_ece(lv, yv, 1.0)
    nllt, ecet = nll_and_ece(lv, yv, t)
    calib = {"temperature": round(t, 4), "max_length": args.max_length, "base_model": "distilroberta-base",
             "best_val_macro_f1": round(best[0], 4), "best_step": best[1],
             "val_nll_t1": round(nll1, 4), "val_nll_t": round(nllt, 4), "val_ece_t1": round(ece1, 4), "val_ece_t": round(ecet, 4),
             "domain_adapted_from": args.base_run, "start_combined_val_macro_f1": round(start_score[0], 4),
             "best_base_val_macro_f1": round(best[2], 4), "best_domain_val_macro_f1": round(best[3], 4)}
    (out_dir / "calibration.json").write_text(json.dumps(calib, indent=2) + "\n")
    train_log = {"args": {k: str(v) for k, v in vars(args).items()}, "train_minutes": round((time.time() - t0) / 60, 2),
                 "domain_rows": {"train": len(d_train), "val": len(d_val)}, "replay_rows": len(replay), "evals": log}
    (out_dir / "train_log.json").write_text(json.dumps(train_log, indent=2) + "\n")
    (REPORTS_DIR / f"train_{args.run}.json").write_text(json.dumps({**train_log, "calibration": calib}, indent=2) + "\n")
    print(json.dumps(calib, indent=2))


if __name__ == "__main__":
    main()
