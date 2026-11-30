"""M2 evaluation: score the baseline and transformer runs on the test split and on
the in-domain check-in set, pick the release model, and write
ml/reports/metrics.json and ml/reports/emotion_report.md.

The release model is the one with the best check-in macro-F1 (ties: test macro-F1).
An "export" block written by ml/export_onnx.py is kept across re-runs.

Usage:
    python ml/evaluate.py [--runs RUN ...] [--no-baseline]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
from sklearn.metrics import confusion_matrix, f1_score, precision_recall_fscore_support  # noqa: E402

from common import CKPT_DIR, LABEL2ID, LABELS, REPORTS_DIR, load_split  # noqa: E402

METRICS_JSON = REPORTS_DIR / "metrics.json"
REPORT_MD = REPORTS_DIR / "emotion_report.md"
NOTES_MD = REPORTS_DIR / "notes.md"


def softmax(z: np.ndarray, t: float = 1.0) -> np.ndarray:
    z = z / t
    z = z - z.max(axis=1, keepdims=True)
    e = np.exp(z)
    return e / e.sum(axis=1, keepdims=True)


def calibration(probs: np.ndarray, y: np.ndarray, bins: int = 15) -> dict:
    conf, pred = probs.max(1), probs.argmax(1)
    ece, edges = 0.0, np.linspace(0, 1, bins + 1)
    for lo, hi in zip(edges[:-1], edges[1:]):
        m = (conf > lo) & (conf <= hi)
        if m.any():
            ece += m.mean() * abs((pred[m] == y[m]).mean() - conf[m].mean())
    nll = float(-np.log(probs[np.arange(len(y)), y] + 1e-12).mean())
    return {"nll": round(nll, 4), "ece": round(float(ece), 4)}


def score(y_true: np.ndarray, y_pred: np.ndarray, labels=None) -> dict:
    labels = list(range(len(LABELS))) if labels is None else labels
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels,
                                                 zero_division=0)
    return {
        "n": int(len(y_true)),
        "accuracy": round(float((y_true == y_pred).mean()), 4),
        "macro_f1": round(float(f1_score(y_true, y_pred, labels=labels, average="macro",
                                         zero_division=0)), 4),
        "per_class": {LABELS[c]: {"precision": round(float(p[i]), 4),
                                  "recall": round(float(r[i]), 4),
                                  "f1": round(float(f[i]), 4), "support": int(s[i])}
                      for i, c in enumerate(labels)},
        "confusion": confusion_matrix(y_true, y_pred,
                                      labels=list(range(len(LABELS)))).tolist(),
    }


def evaluate_probs(name: str, probs: dict, data: dict, extra: dict) -> dict:
    res = {"name": name, **extra}
    for split in ("test", "checkins"):
        y = data[split]["label"].map(LABEL2ID).to_numpy()
        pred = probs[split].argmax(1)
        res[split] = score(y, pred)
        if extra.get("calibrated"):
            res[split]["calibration"] = calibration(probs[split], y)
    # The check-in set is small (30 per label), so give a bootstrap 95% interval.
    y = data["checkins"]["label"].map(LABEL2ID).to_numpy()
    pred = probs["checkins"].argmax(1)
    rng = np.random.default_rng(0)
    boots = []
    for _ in range(2000):
        idx = rng.integers(0, len(y), len(y))
        boots.append(f1_score(y[idx], pred[idx], labels=list(range(len(LABELS))),
                              average="macro", zero_division=0))
    res["checkins"]["macro_f1_ci95"] = [round(float(np.percentile(boots, 2.5)), 4),
                                        round(float(np.percentile(boots, 97.5)), 4)]
    # Robustness probe, not used for selection: the same check-ins typed in lowercase
    # without final punctuation, as people often type on a phone.
    y = data["checkins_lower"]["label"].map(LABEL2ID).to_numpy()
    low = score(y, probs["checkins_lower"].argmax(1))
    res["checkins_lower"] = {k: low[k] for k in ("n", "accuracy", "macro_f1")}
    res["checkins_lower"]["f1"] = {k: v["f1"] for k, v in low["per_class"].items()}
    test = data["test"]
    y = test["label"].map(LABEL2ID).to_numpy()
    pred = probs["test"].argmax(1)
    res["test_by_source"] = {}
    for src in sorted(test["source"].unique()):
        m = (test["source"] == src).to_numpy()
        present = sorted(set(y[m].tolist()))
        s = score(y[m], pred[m], labels=present)
        res["test_by_source"][src] = {"n": s["n"], "accuracy": s["accuracy"],
                                      "macro_f1_over_present_labels": s["macro_f1"],
                                      "labels": [LABELS[c] for c in present]}
    ck = data["checkins"]
    cp = probs["checkins"]
    res["checkins_errors"] = [
        {"text": t, "label": lab, "pred": LABELS[int(cp[i].argmax())],
         "confidence": round(float(cp[i].max()), 3)}
        for i, (t, lab) in enumerate(zip(ck["text"], ck["label"]))
        if LABELS[int(cp[i].argmax())] != lab]
    return res


def baseline_probs(data: dict) -> tuple[dict, dict]:
    import joblib

    path = CKPT_DIR / "baseline"
    model = joblib.load(path / "model.joblib")
    meta = json.loads((path / "meta.json").read_text())
    order = [list(model.classes_).index(lab) for lab in LABELS]
    probs = {s: model.predict_proba(data[s]["text"])[:, order] for s in data}
    return probs, {"kind": "tfidf-logreg", "C": meta["C"],
                   "val_macro_f1": meta["val_macro_f1"], "calibrated": False}


def transformer_probs(run: str, data: dict) -> tuple[dict, dict]:
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    from train_transformer import pick_device, predict_logits

    run_dir = CKPT_DIR / run
    calib = json.loads((run_dir / "calibration.json").read_text())
    log = json.loads((run_dir / "train_log.json").read_text())
    device = pick_device()
    tok = AutoTokenizer.from_pretrained(run_dir / "best")
    model = AutoModelForSequenceClassification.from_pretrained(run_dir / "best").to(device)
    t = calib["temperature"]
    probs = {s: softmax(predict_logits(model, tok, data[s]["text"].tolist(), device,
                                       calib["max_length"]), t) for s in data}
    extra = {"kind": "transformer", "base_model": calib["base_model"], "temperature": t,
             "val_macro_f1": calib["best_val_macro_f1"], "best_step": calib["best_step"],
             "train_minutes": log.get("train_minutes"),
             "train_args": {k: log["args"][k] for k in
                            ("epochs", "lr", "batch_size", "max_length", "case_aug",
                             "class_weight_power") if k in log["args"]},
             "val_calibration": {k: calib[k] for k in
                                 ("val_nll_t1", "val_nll_t", "val_ece_t1", "val_ece_t")},
             "calibrated": True}
    return probs, extra


def fmt_cm(cm: list) -> list[str]:
    head = "| true \\ pred | " + " | ".join(LABELS) + " |"
    lines = [head, "|" + "---|" * (len(LABELS) + 1)]
    for lab, row in zip(LABELS, cm):
        lines.append(f"| **{lab}** | " + " | ".join(str(v) for v in row) + " |")
    return lines


def fmt_per_class(res: dict) -> list[str]:
    lines = ["| label | precision | recall | F1 | support |", "|---|---|---|---|---|"]
    for lab in LABELS:
        c = res["per_class"][lab]
        lines.append(f"| {lab} | {c['precision']:.4f} | {c['recall']:.4f} | "
                     f"{c['f1']:.4f} | {c['support']} |")
    lines.append(f"| **macro** | | | **{res['macro_f1']:.4f}** | {res['n']} |")
    return lines


def render_report(metrics: dict) -> str:
    models, release = metrics["models"], metrics["release"]
    out = ["# Emotion classifier report", "",
           f"Generated {metrics['generated']} by `ml/evaluate.py`"
           + (" and `ml/export_onnx.py`" if "export" in metrics else "") + ".", "",
           "Labels, in model output order: `" + ", ".join(LABELS) + "`.", "",
           "- **test**: the held-out 10% of each training source (GoEmotions, dair-ai/emotion, "
           "SAD, EmpatheticDialogues), mapped to the six labels (see `ml/DATA.md`).",
           "- **checkins**: `ml/eval/checkins.csv`, 180 short author-labelled check-ins "
           "(30 per label). Never used for training or for checkpoint selection; used only "
           "to choose the release model.", "",
           "## Summary", "",
           "| model | val macro-F1 | test macro-F1 | test acc | checkins macro-F1 (95% CI) "
           "| checkins acc | checkins lowercase macro-F1 |",
           "|---|---|---|---|---|---|---|"]
    for name, m in models.items():
        mark = " (release)" if name == release["model"] else ""
        lo, hi = m["checkins"]["macro_f1_ci95"]
        out.append(f"| {name}{mark} | {m['val_macro_f1']:.4f} | {m['test']['macro_f1']:.4f} | "
                   f"{m['test']['accuracy']:.4f} | {m['checkins']['macro_f1']:.4f} "
                   f"({lo:.2f}-{hi:.2f}) | {m['checkins']['accuracy']:.4f} | "
                   f"{m['checkins_lower']['macro_f1']:.4f} |")
    out += ["", "The 95% interval is a bootstrap over the 180 check-ins: with 30 rows per "
            "label, one row moves a class's recall by 0.033, so small differences between "
            "models are within noise. `checkins lowercase` is a robustness probe (the same "
            "check-ins lowercased, final punctuation removed); it is reported, not used to "
            "choose the model."]
    out += ["", "Per-class F1:", "",
            "| model | set | " + " | ".join(LABELS) + " |", "|---|---|" + "---|" * len(LABELS)]
    for name, m in models.items():
        for split in ("test", "checkins"):
            out.append(f"| {name} | {split} | " + " | ".join(
                f"{m[split]['per_class'][lab]['f1']:.4f}" for lab in LABELS) + " |")
    out += ["", f"**Release model: `{release['model']}`** ({release['reason']}).", ""]

    if NOTES_MD.exists():
        out += [NOTES_MD.read_text().strip(), ""]

    if "export" in metrics:
        ex = metrics["export"]
        out += ["## ONNX export", ""]
        out += [f"- {k}: {v}" for k, v in ex.items() if not isinstance(v, (dict, list))]
        out += [f"- io: inputs {', '.join(ex['io']['inputs'])}; outputs "
                f"{', '.join(ex['io']['outputs'])}", ""]
        if "int8_variants" in ex:
            ic = ex["int8_check"]
            out += [f"fp32 reference: checkins macro-F1 {ic['checkins_macro_f1_fp32']}, test "
                    f"macro-F1 {ic['test_macro_f1_fp32']}.", "",
                    "| int8 variant | MB | checkins macro-F1 | test macro-F1 | agreement checkins "
                    "| agreement test |", "|---|---|---|---|---|---|"]
            for name, r in ex["int8_variants"].items():
                out.append(f"| {name} | {r['mb']} | {r['checkins_macro_f1']} | {r['test_macro_f1']} "
                           f"| {r['agreement_checkins']} | {r['agreement_test']} |")
            out.append("")
        lat = [(k.replace("latency_cpu_", ""), v) for k, v in ex.items()
               if k.startswith("latency_cpu_")]
        if lat:
            out += ["| CPU latency per message | median ms | p95 ms | mean ms | n |",
                    "|---|---|---|---|---|"]
            out += [f"| {k} | {v['median_ms']} | {v['p95_ms']} | {v['mean_ms']} | {v['n']} |"
                    for k, v in lat]
            out.append("")

    for name, m in models.items():
        out += [f"## {name}", ""]
        if m["kind"] == "transformer":
            vc = m["val_calibration"]
            out += [f"- base model `{m['base_model']}`, best step {m['best_step']}, "
                    f"training {m['train_minutes']} min, args {m['train_args']}",
                    f"- temperature {m['temperature']} (val NLL {vc['val_nll_t1']} -> "
                    f"{vc['val_nll_t']}, val ECE {vc['val_ece_t1']} -> {vc['val_ece_t']}); "
                    f"test NLL {m['test']['calibration']['nll']}, "
                    f"test ECE {m['test']['calibration']['ece']}", ""]
        else:
            out += [f"- TF-IDF word 1-2 grams + LogisticRegression, class_weight balanced, "
                    f"C={m['C']} (chosen on val)", ""]
        for split in ("test", "checkins"):
            out += [f"### {name}: {split}", ""] + fmt_per_class(m[split]) + [""]
            out += ["Confusion matrix (rows true, columns predicted):", ""]
            out += fmt_cm(m[split]["confusion"]) + [""]
        out += [f"Test split by source (accuracy; macro-F1 over the labels that source has):", "",
                "| source | n | labels | accuracy | macro-F1 |", "|---|---|---|---|---|"]
        for src, s in m["test_by_source"].items():
            out.append(f"| {src} | {s['n']} | {', '.join(s['labels'])} | {s['accuracy']:.4f} | "
                       f"{s['macro_f1_over_present_labels']:.4f} |")
        out.append("")
        errs = m["checkins_errors"]
        out += [f"Check-in errors ({len(errs)} of {m['checkins']['n']}):", "",
                "| text | label | predicted | confidence |", "|---|---|---|---|"]
        for e in errs:
            out.append(f"| {e['text']} | {e['label']} | {e['pred']} | {e['confidence']:.3f} |")
        out.append("")
    return "\n".join(out)


def write_outputs(metrics: dict) -> None:
    REPORTS_DIR.mkdir(parents=True, exist_ok=True)
    METRICS_JSON.write_text(json.dumps(metrics, indent=2) + "\n")
    REPORT_MD.write_text(render_report(metrics))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--runs", nargs="*",
                    default=["distilroberta_v2", "distilroberta_v2_caseaug"])
    ap.add_argument("--no-baseline", action="store_true")
    args = ap.parse_args()

    data = {"test": load_split("test"), "checkins": load_split("checkins")}
    data["checkins_lower"] = data["checkins"].assign(
        text=data["checkins"]["text"].str.lower().str.replace(r"[.!?]+$", "", regex=True))
    models = {}
    if not args.no_baseline:
        probs, extra = baseline_probs(data)
        models["tfidf-logreg"] = evaluate_probs("tfidf-logreg", probs, data, extra)
    for run in args.runs:
        probs, extra = transformer_probs(run, data)
        models[run] = evaluate_probs(run, probs, data, extra)

    best = max(models, key=lambda n: (models[n]["checkins"]["macro_f1"],
                                      models[n]["test"]["macro_f1"]))
    metrics = {"generated": dt.date.today().isoformat(), "labels": LABELS, "models": models,
               "release": {"model": best, "reason": "best checkins macro-F1 "
                           f"{models[best]['checkins']['macro_f1']:.4f}"}}
    if METRICS_JSON.exists():
        old = json.loads(METRICS_JSON.read_text())
        if "export" in old and old["export"].get("source_model") == best:
            metrics["export"] = old["export"]
    write_outputs(metrics)

    for name, m in models.items():
        print(f"{name:>24}: test macro-F1 {m['test']['macro_f1']:.4f} | checkins macro-F1 "
              f"{m['checkins']['macro_f1']:.4f} | checkins F1 " + " ".join(
                  f"{lab}={m['checkins']['per_class'][lab]['f1']:.3f}" for lab in LABELS))
    print(f"release: {best}; wrote {METRICS_JSON} and {REPORT_MD}")


if __name__ == "__main__":
    main()
