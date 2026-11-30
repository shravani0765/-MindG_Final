"""M2 transformer: fine-tune distilroberta-base on the 6 labels.

Class-weighted cross-entropy, AdamW with linear warmup/decay, evaluation on the
validation split several times per epoch, the best checkpoint kept by validation
macro-F1, then a temperature fitted on validation logits (LBFGS on NLL).

Outputs (CKPT_DIR/<run>/): best/ (HF model + tokenizer), calibration.json,
train_log.json. A copy of the log goes to ml/reports/train_<run>.json.

Usage:
    python ml/train_transformer.py --run distilroberta [--epochs 3] [--case-aug 0.0]
"""

from __future__ import annotations

import argparse
import json
import math
import os
import random
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import torch  # noqa: E402
from sklearn.metrics import f1_score  # noqa: E402
from torch.utils.data import DataLoader  # noqa: E402
from transformers import (AutoModelForSequenceClassification, AutoTokenizer,  # noqa: E402
                          get_linear_schedule_with_warmup)

from common import (CKPT_DIR, LABEL2ID, LABELS, REPORTS_DIR, SEED, load_split,  # noqa: E402
                    seed_everything)


def pick_device() -> torch.device:
    if os.environ.get("MINDGUARD_DEVICE"):
        return torch.device(os.environ["MINDGUARD_DEVICE"])
    if torch.backends.mps.is_available():
        return torch.device("mps")
    if torch.cuda.is_available():
        return torch.device("cuda")
    return torch.device("cpu")


def surface_aug(text: str, rng: random.Random) -> str:
    """Randomise casing and final punctuation so they cannot identify the source.

    dair-ai/emotion is all lowercase with no punctuation, GoEmotions and SAD are
    mixed. Check-ins are typed both ways. Half the time: lowercase and drop the final
    punctuation; otherwise: capitalise the first letter and the pronoun "i", and end
    with a full stop.
    """
    if rng.random() < 0.5:
        return re.sub(r"[.!?]+$", "", text.lower()).strip() or text
    text = re.sub(r"\bi\b", "I", text)
    text = text[:1].upper() + text[1:]
    return text if re.search(r"[.!?]$", text) else text + "."


class Collator:
    def __init__(self, tokenizer, max_length: int, case_aug: float = 0.0, seed: int = SEED):
        self.tok = tokenizer
        self.max_length = max_length
        self.case_aug = case_aug
        self.rng = random.Random(seed)

    def __call__(self, batch):
        texts = [t for t, _ in batch]
        if self.case_aug > 0:
            texts = [surface_aug(t, self.rng) if self.rng.random() < self.case_aug else t
                     for t in texts]
        enc = self.tok(texts, truncation=True, max_length=self.max_length, padding=True,
                       return_tensors="pt")
        enc["labels"] = torch.tensor([y for _, y in batch], dtype=torch.long)
        return enc


@torch.no_grad()
def predict_logits(model, tokenizer, texts, device, max_length=128, batch_size=128):
    model.eval()
    out = []
    order = np.argsort([len(t) for t in texts])  # length-sorted batches are faster
    for i in range(0, len(texts), batch_size):
        idx = order[i:i + batch_size]
        enc = tokenizer([texts[j] for j in idx], truncation=True, max_length=max_length,
                        padding=True, return_tensors="pt").to(device)
        out.append(model(**enc).logits.float().cpu())
    logits = torch.cat(out).numpy()
    result = np.empty_like(logits)
    result[order] = logits
    return result


def fit_temperature(logits: np.ndarray, labels: np.ndarray) -> float:
    """Minimise validation NLL over a single temperature (optimised as log T)."""
    lg = torch.tensor(logits, dtype=torch.float64)
    y = torch.tensor(labels, dtype=torch.long)
    log_t = torch.zeros(1, dtype=torch.float64, requires_grad=True)
    opt = torch.optim.LBFGS([log_t], lr=0.1, max_iter=200, line_search_fn="strong_wolfe")
    nll = torch.nn.CrossEntropyLoss()

    def closure():
        opt.zero_grad()
        loss = nll(lg / log_t.exp(), y)
        loss.backward()
        return loss

    opt.step(closure)
    return float(log_t.exp().item())


def nll_and_ece(logits: np.ndarray, labels: np.ndarray, t: float, bins: int = 15):
    z = logits / t
    z = z - z.max(axis=1, keepdims=True)
    p = np.exp(z) / np.exp(z).sum(axis=1, keepdims=True)
    nll = float(-np.log(p[np.arange(len(labels)), labels] + 1e-12).mean())
    conf, pred = p.max(axis=1), p.argmax(axis=1)
    ece = 0.0
    edges = np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            ece += m.mean() * abs((pred[m] == labels[m]).mean() - conf[m].mean())
    return nll, float(ece)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", default="distilroberta")
    ap.add_argument("--model", default="distilroberta-base")
    ap.add_argument("--epochs", type=float, default=3.0)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--batch-size", type=int, default=32)
    ap.add_argument("--max-length", type=int, default=128)
    ap.add_argument("--warmup", type=float, default=0.06)
    ap.add_argument("--weight-decay", type=float, default=0.01)
    ap.add_argument("--evals-per-epoch", type=int, default=3)
    ap.add_argument("--case-aug", type=float, default=0.0,
                    help="probability of randomising casing/final punctuation per example")
    ap.add_argument("--class-weight-power", type=float, default=1.0,
                    help="weights = (N / (K * n_c)) ** power; 0 disables weighting")
    ap.add_argument("--out", type=Path, default=None)
    ap.add_argument("--max-steps", type=int, default=0, help="debug: stop after N steps")
    args = ap.parse_args()

    seed_everything(SEED)
    device = pick_device()
    out_dir = args.out or (CKPT_DIR / args.run)
    out_dir.mkdir(parents=True, exist_ok=True)
    print(f"device={device} run={args.run} out={out_dir}", flush=True)

    train, val = load_split("train"), load_split("val")
    y_train = train["label"].map(LABEL2ID).to_numpy()
    y_val = val["label"].map(LABEL2ID).to_numpy()
    counts = np.bincount(y_train, minlength=len(LABELS))
    weights = (len(y_train) / (len(LABELS) * counts)) ** args.class_weight_power
    print("train counts", dict(zip(LABELS, counts.tolist())), flush=True)
    print("class weights", dict(zip(LABELS, np.round(weights, 3).tolist())), flush=True)

    tokenizer = AutoTokenizer.from_pretrained(args.model, use_fast=True)
    model = AutoModelForSequenceClassification.from_pretrained(
        args.model, num_labels=len(LABELS),
        id2label=dict(enumerate(LABELS)), label2id=LABEL2ID).to(device)

    pairs = list(zip(train["text"].tolist(), y_train.tolist()))
    loader = DataLoader(pairs, batch_size=args.batch_size, shuffle=True,
                        collate_fn=Collator(tokenizer, args.max_length, args.case_aug),
                        generator=torch.Generator().manual_seed(SEED))
    steps_per_epoch = len(loader)
    total_steps = int(math.ceil(steps_per_epoch * args.epochs))
    if args.max_steps:
        total_steps = min(total_steps, args.max_steps)
    eval_every = max(1, steps_per_epoch // args.evals_per_epoch)

    no_decay = ("bias", "LayerNorm.weight", "layer_norm.weight")
    groups = [
        {"params": [p for n, p in model.named_parameters() if not n.endswith(no_decay)],
         "weight_decay": args.weight_decay},
        {"params": [p for n, p in model.named_parameters() if n.endswith(no_decay)],
         "weight_decay": 0.0},
    ]
    opt = torch.optim.AdamW(groups, lr=args.lr)
    sched = get_linear_schedule_with_warmup(opt, int(args.warmup * total_steps), total_steps)
    loss_fn = torch.nn.CrossEntropyLoss(
        weight=torch.tensor(weights, dtype=torch.float32, device=device))

    val_texts = val["text"].tolist()
    log = {"args": {k: str(v) for k, v in vars(args).items()}, "device": str(device),
           "train_counts": dict(zip(LABELS, counts.tolist())),
           "class_weights": dict(zip(LABELS, [round(float(w), 4) for w in weights])),
           "steps_per_epoch": steps_per_epoch, "total_steps": total_steps, "evals": []}
    best_f1, best_step = -1.0, -1
    step, t0, running = 0, time.time(), 0.0
    done = False
    while not done:
        for batch in loader:
            model.train()
            batch = {k: v.to(device) for k, v in batch.items()}
            labels = batch.pop("labels")
            loss = loss_fn(model(**batch).logits, labels)
            loss.backward()
            torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0)
            opt.step()
            sched.step()
            opt.zero_grad(set_to_none=True)
            step += 1
            running += loss.item()
            if step % 100 == 0:
                el = time.time() - t0
                print(f"step {step}/{total_steps} loss {running / 100:.4f} "
                      f"{el / step:.3f}s/step eta {el / step * (total_steps - step) / 60:.1f}m",
                      flush=True)
                running = 0.0
            if step % eval_every == 0 or step == total_steps:
                logits = predict_logits(model, tokenizer, val_texts, device, args.max_length)
                pred = logits.argmax(1)
                f1 = float(f1_score(y_val, pred, average="macro"))
                acc = float((pred == y_val).mean())
                per = f1_score(y_val, pred, average=None, labels=range(len(LABELS)))
                entry = {"step": step, "epoch": round(step / steps_per_epoch, 3),
                         "val_macro_f1": round(f1, 4), "val_acc": round(acc, 4),
                         "val_f1": dict(zip(LABELS, [round(float(x), 4) for x in per])),
                         "elapsed_min": round((time.time() - t0) / 60, 2)}
                log["evals"].append(entry)
                tag = ""
                if f1 > best_f1:
                    best_f1, best_step = f1, step
                    model.save_pretrained(out_dir / "best")
                    tokenizer.save_pretrained(out_dir / "best")
                    tag = " *best*"
                print(f"EVAL step {step} epoch {entry['epoch']} val macro-F1 {f1:.4f} "
                      f"acc {acc:.4f} {entry['val_f1']}{tag}", flush=True)
            if step >= total_steps:
                done = True
                break

    log["best_step"], log["best_val_macro_f1"] = best_step, round(best_f1, 4)
    log["train_minutes"] = round((time.time() - t0) / 60, 2)

    # Temperature on validation logits of the best checkpoint.
    best = AutoModelForSequenceClassification.from_pretrained(out_dir / "best").to(device)
    val_logits = predict_logits(best, tokenizer, val_texts, device, args.max_length)
    t = fit_temperature(val_logits, y_val)
    nll1, ece1 = nll_and_ece(val_logits, y_val, 1.0)
    nllt, ecet = nll_and_ece(val_logits, y_val, t)
    calib = {"temperature": round(t, 4), "val_nll_t1": round(nll1, 4), "val_ece_t1": round(ece1, 4),
             "val_nll_t": round(nllt, 4), "val_ece_t": round(ecet, 4),
             "best_step": best_step, "best_val_macro_f1": round(best_f1, 4),
             "base_model": args.model, "max_length": args.max_length}
    (out_dir / "calibration.json").write_text(json.dumps(calib, indent=2) + "\n")
    log["calibration"] = calib
    (out_dir / "train_log.json").write_text(json.dumps(log, indent=2) + "\n")
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    (REPORTS_DIR / f"train_{args.run}.json").write_text(json.dumps(log, indent=2) + "\n")
    print(f"DONE best step {best_step} val macro-F1 {best_f1:.4f}; T={t:.4f} "
          f"(val NLL {nll1:.4f} -> {nllt:.4f}, ECE {ece1:.4f} -> {ecet:.4f}); "
          f"{log['train_minutes']} min", flush=True)


if __name__ == "__main__":
    main()
