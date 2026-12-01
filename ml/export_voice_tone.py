"""Voice tone: choose, export and measure the speech emotion model the backend uses.

Shipped model: audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim (CC BY-NC-SA 4.0), a
wav2vec2-large-robust (12 layers) fine-tuned on MSP-Podcast, i.e. natural speech, to predict arousal,
dominance and valence. A 3 -> 4 multinomial logistic regression (class-balanced) maps those three
numbers to the tone classes the app fuses: neu, hap, ang, sad. The mapping is the only part we fit.

Why this one: on RAVDESS, a set none of the candidates was trained on, the two IEMOCAP-trained
4-class models (wav2vec2-base and hubert-large, superb) collapse towards "angry" and score near chance
(run with --compare to reproduce). The dimensional model plus the mapping clears the bar we set before
measuring: macro-F1 >= 0.50 and recall >= 0.30 for every class, actor-disjoint.

Evaluation data: RAVDESS speech (Livingstone & Russo 2018, CC BY-NC-SA 4.0; 24 actors, North
American English, acted), used only here and never redistributed. neutral+calm -> neu, happy -> hap,
angry -> ang, sad -> sad; fearful, disgust and surprised are left out. Download
Audio_Speech_Actors_01-24.zip from https://zenodo.org/records/1188976 and extract it to
MINDGUARD_ML_HOME/raw/ravdess/audio.

Method: 2-fold actor-disjoint cross-validation (fit the mapping on actors 1-12, test on 13-24, and the
reverse); the reported numbers pool both test folds. The shipped mapping is then fitted on all 24
actors and built into the ONNX graph, so the backend gets four logits directly.

Writes, into --out (default <repo>/backend/app/models/voice_tone):
  model.onnx    input input_values float32 [1, samples] (16 kHz mono, zero-mean unit-variance: see
                config "normalize"); output logits [1, 4] in LABELS order
  config.json   {"labels", "sampling_rate", "normalize", "version", "license", "mapping", "eval"}

Int8 (MatMul only) is kept if pooled macro-F1 drops by <= 0.01 versus fp32.
Report: ml/reports/voice_tone_report.md.

Usage:
    ~/.mindguard/ml/venv/bin/python ml/export_voice_tone.py [--out DIR] [--compare]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import math
import shutil
import sys
import tempfile
import time
import wave
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import onnx  # noqa: E402
import onnxruntime as ort  # noqa: E402
import torch  # noqa: E402
from onnxruntime.quantization import QuantType, quantize_dynamic  # noqa: E402
from scipy.signal import resample_poly  # noqa: E402
from sklearn.linear_model import LogisticRegression  # noqa: E402
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score  # noqa: E402
from transformers import AutoModelForAudioClassification, Wav2Vec2Model, Wav2Vec2PreTrainedModel  # noqa: E402

from common import ML_DIR, ML_HOME  # noqa: E402

MODEL_ID = "audeering/wav2vec2-large-robust-12-ft-emotion-msp-dim"
LICENSE = "CC-BY-NC-SA-4.0"
LABELS = ["neu", "hap", "ang", "sad"]
SR = 16000
OPSET = 17
DEFAULT_OUT = ML_DIR.parent / "backend" / "app" / "models" / "voice_tone"
RAVDESS = ML_HOME / "raw" / "ravdess" / "audio"
REPORT = ML_DIR / "reports" / "voice_tone_report.md"
RAVDESS_MAP = {"01": "neu", "02": "neu", "03": "hap", "04": "sad", "05": "ang"}
BAR = {"macro_f1": 0.50, "min_recall": 0.30}


# --- the model (class definitions from the model card) -----------------------------------------

class RegressionHead(torch.nn.Module):
    def __init__(self, config):
        super().__init__()
        self.dense = torch.nn.Linear(config.hidden_size, config.hidden_size)
        self.dropout = torch.nn.Dropout(config.final_dropout)
        self.out_proj = torch.nn.Linear(config.hidden_size, config.num_labels)

    def forward(self, x):
        return self.out_proj(self.dropout(torch.tanh(self.dense(self.dropout(x)))))


class EmotionModel(Wav2Vec2PreTrainedModel):
    """Returns [arousal, dominance, valence], each roughly 0..1."""

    def __init__(self, config):
        super().__init__(config)
        self.wav2vec2 = Wav2Vec2Model(config)
        self.classifier = RegressionHead(config)
        self.post_init()

    def forward(self, input_values):
        return self.classifier(self.wav2vec2(input_values)[0].mean(dim=1))


class WithMapping(torch.nn.Module):
    """Dimensional model + the fitted 3 -> 4 logistic mapping: outputs tone logits in LABELS order."""

    def __init__(self, model: EmotionModel, coef: np.ndarray, intercept: np.ndarray):
        super().__init__()
        self.model = model
        self.mapping = torch.nn.Linear(3, 4)
        with torch.no_grad():
            self.mapping.weight.copy_(torch.from_numpy(coef.astype(np.float32)))
            self.mapping.bias.copy_(torch.from_numpy(intercept.astype(np.float32)))

    def forward(self, input_values):
        return self.mapping(self.model(input_values))


# --- data ---------------------------------------------------------------------------------------

def load_wav(path: Path) -> np.ndarray:
    with wave.open(str(path), "rb") as w:
        assert w.getsampwidth() == 2, f"{path}: expected 16-bit PCM"
        sr, ch = w.getframerate(), w.getnchannels()
        pcm = np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").astype(np.float32) / 32768.0
    audio = pcm.reshape(-1, ch).mean(axis=1)
    if sr != SR:  # polyphase resampling with an anti-alias filter, like the backend's PyAV decoder
        g = math.gcd(SR, sr)
        audio = resample_poly(audio, SR // g, sr // g).astype(np.float32)
    return audio


def normalize(audio: np.ndarray) -> np.ndarray:
    return ((audio - audio.mean()) / np.sqrt(audio.var() + 1e-7)).astype(np.float32)


def ravdess() -> tuple[list[np.ndarray], np.ndarray, np.ndarray]:
    paths = [p for p in sorted(RAVDESS.rglob("*.wav")) if p.stem.split("-")[2] in RAVDESS_MAP]
    if not paths:
        sys.exit(f"No RAVDESS audio under {RAVDESS}: see the module docstring")
    gold = np.array([RAVDESS_MAP[p.stem.split("-")[2]] for p in paths])
    actor = np.array([int(p.stem.split("-")[6]) for p in paths])
    return [load_wav(p) for p in paths], gold, actor


def scores(gold, pred) -> dict:
    rec = recall_score(gold, pred, labels=LABELS, average=None, zero_division=0)
    return {
        "n": int(len(gold)),
        "accuracy": round(float(accuracy_score(gold, pred)), 4),
        "macro_f1": round(float(f1_score(gold, pred, labels=LABELS, average="macro")), 4),
        "recall": {lab: round(float(r), 4) for lab, r in zip(LABELS, rec)},
        "confusion": confusion_matrix(gold, pred, labels=LABELS).tolist(),
    }


def fit_mapping(x: np.ndarray, y: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    lr = LogisticRegression(max_iter=2000, class_weight="balanced").fit(x, y)
    order = [list(lr.classes_).index(lab) for lab in LABELS]
    return lr.coef_[order], lr.intercept_[order]


def predict(x: np.ndarray, coef: np.ndarray, intercept: np.ndarray) -> np.ndarray:
    return np.array(LABELS)[np.argmax(x @ coef.T + intercept, axis=1)]


def cross_validate(feats: np.ndarray, gold: np.ndarray, actor: np.ndarray) -> dict:
    pred = np.empty_like(gold)
    for test in (actor > 12, actor <= 12):
        coef, intercept = fit_mapping(feats[~test], gold[~test])
        pred[test] = predict(feats[test], coef, intercept)
    return scores(gold, pred)


def onnx_features(sess: ort.InferenceSession, audios) -> tuple[np.ndarray, float]:
    out, times = [], []
    for a in audios:
        t = time.perf_counter()
        out.append(sess.run(None, {"input_values": normalize(a)[None, :]})[0][0])
        times.append(time.perf_counter() - t)
    return np.array(out), round(1000 * float(np.median(times)), 1)


# --- the IEMOCAP-trained 4-class candidates, for --compare --------------------------------------

def compare_superb(audios, gold) -> dict:
    results = {}
    for model_id, backbone in (("superb/wav2vec2-base-superb-er", "wav2vec2"), ("superb/hubert-large-superb-er", "hubert")):
        m = AutoModelForAudioClassification.from_pretrained(model_id).eval()
        norm = model_id.endswith("hubert-large-superb-er")  # its feature extractor normalises; wav2vec2-base's doesn't
        preds = []
        with torch.no_grad():
            for a in audios:
                x = torch.from_numpy(normalize(a) if norm else a)[None]
                # Written out: transformers 5.24's own forward gets 12 of the 13 hidden states this
                # weighted layer sum needs. Calling the encoder with the flag directly returns all 13.
                hs = torch.stack(getattr(m, backbone)(x, output_hidden_states=True).hidden_states, dim=1)
                h = (hs * torch.softmax(m.layer_weights, dim=-1).view(-1, 1, 1)).sum(dim=1)
                preds.append(m.config.id2label[int(m.classifier(m.projector(h).mean(dim=1))[0].argmax())])
        results[model_id] = scores(gold, np.array(preds))
        print(model_id, results[model_id])
        del m
    return results


# --- main ---------------------------------------------------------------------------------------

def export(module: torch.nn.Module, path: Path, output: str) -> None:
    dummy = torch.randn(1, SR * 2)
    torch.onnx.export(module.eval(), (dummy,), str(path), opset_version=OPSET, dynamo=False,
                      input_names=["input_values"], output_names=[output],
                      dynamic_axes={"input_values": {1: "samples"}})
    onnx.save(onnx.load(str(path)), str(path))  # one self-contained file


def session(path: Path) -> ort.InferenceSession:
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 4
    return ort.InferenceSession(str(path), opts, providers=["CPUExecutionProvider"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--compare", action="store_true", help="also measure the IEMOCAP-trained 4-class candidates")
    args = ap.parse_args()

    audios, gold, actor = ravdess()
    print(f"RAVDESS: {len(gold)} clips, {len(set(actor))} actors")
    candidates = compare_superb(audios, gold) if args.compare else {}

    model = EmotionModel.from_pretrained(MODEL_ID).eval()
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp)
        export(model, tmp / "adv_fp32.onnx", "adv")
        quantize_dynamic(str(tmp / "adv_fp32.onnx"), str(tmp / "adv_int8.onnx"), weight_type=QuantType.QInt8,
                         op_types_to_quantize=["MatMul"])  # quantising the conv feature encoder wrecks wav2vec2

        x = torch.randn(1, int(SR * 3.3)) * 0.1
        with torch.no_grad():
            ref = model(x).numpy()
        parity = float(np.abs(session(tmp / "adv_fp32.onnx").run(None, {"input_values": x.numpy()})[0] - ref).max())
        print(f"max |adv diff| onnx fp32 vs torch: {parity:.2e}")
        assert parity < 1e-3, parity

        evals, feats = {}, {}
        for kind in ("fp32", "int8"):
            feats[kind], ms = onnx_features(session(tmp / f"adv_{kind}.onnx"), audios)
            evals[kind] = cross_validate(feats[kind], gold, actor) | {"median_ms": ms}
            print(kind, evals[kind])
        use = "int8" if evals["fp32"]["macro_f1"] - evals["int8"]["macro_f1"] <= 0.01 else "fp32"
        shipped = evals[use]
        passes = shipped["macro_f1"] >= BAR["macro_f1"] and min(shipped["recall"].values()) >= BAR["min_recall"]
        if not passes:
            write_report({"source": MODEL_ID, "license": LICENSE, "version": None, "mapping": None,
                          "eval": {"bar": BAR, "fp32": evals["fp32"], "int8": evals["int8"], "shipped": None,
                                   "candidate_kind": use, "torch_parity_max_abs": parity, "candidates": candidates}})
            sys.exit(f"Below the bar {BAR}: {shipped}. Nothing exported; report written to {REPORT}.")

        coef, intercept = fit_mapping(feats[use], gold)  # final mapping: all 24 actors
        export(WithMapping(model, coef, intercept), tmp / "tone_fp32.onnx", "logits")
        final = tmp / "tone_fp32.onnx"
        if use == "int8":
            quantize_dynamic(str(final), str(tmp / "tone_int8.onnx"), weight_type=QuantType.QInt8, op_types_to_quantize=["MatMul"])
            final = tmp / "tone_int8.onnx"
        # The exported graph must agree with mapping-on-features for every clip.
        sess = session(final)
        graph_pred = np.array([LABELS[int(np.argmax(sess.run(None, {"input_values": normalize(a)[None, :]})[0][0]))] for a in audios])
        agree = float(np.mean(graph_pred == predict(feats[use], coef, intercept)))
        print(f"graph vs mapping agreement {agree:.4f}")
        assert agree > 0.99, agree

        args.out.mkdir(parents=True, exist_ok=True)
        for old in args.out.iterdir():
            old.unlink()
        shutil.copy(final, args.out / "model.onnx")
        size_mb = round((args.out / "model.onnx").stat().st_size / 2**20, 1)

    version = f"voice-tone-{dt.date.today().isoformat()}-w2v2-msp-dim-{use}"
    cfg = {
        "labels": LABELS,
        "sampling_rate": SR,
        "normalize": True,
        "version": version,
        "source": MODEL_ID,
        "license": LICENSE,
        "mapping": {"inputs": ["arousal", "dominance", "valence"], "coef": np.round(coef, 4).tolist(),
                    "intercept": np.round(intercept, 4).tolist(), "fitted_on": "RAVDESS, all 24 actors"},
        "eval": {"set": "RAVDESS speech, 4 classes, 2-fold actor-disjoint", "bar": BAR, "fp32": evals["fp32"],
                 "int8": evals["int8"], "shipped": use, "size_mb": size_mb, "torch_parity_max_abs": parity,
                 "graph_mapping_agreement": agree, "candidates": candidates},
    }
    (args.out / "config.json").write_text(json.dumps(cfg, indent=2) + "\n")
    write_report(cfg)
    print(f"wrote {args.out} ({size_mb} MB, {use})")


def write_report(cfg: dict) -> None:
    ev = cfg["eval"]
    shipped = ev["shipped"]
    s = ev[shipped or ev["candidate_kind"]]
    lines = [
        "# Voice tone model",
        "",
        f"Generated by `ml/export_voice_tone.py` on {dt.date.today().isoformat()}.",
        "",
        "**Shipped:** " + (f"`{cfg['version']}`." if shipped else
                          "**nothing.** No candidate cleared the bar, so voice check-ins give a transcript only "
                          "(the words then go through the text emotion model). The tone code path stays in "
                          "`backend/app/services/voice.py` and switches on only when this script exports a model."),
        "",
        "## Candidates, measured on RAVDESS (acted English, 24 actors, never seen by any candidate)",
        "",
        f"Bar set before measuring: macro-F1 >= {ev['bar']['macro_f1']:.2f} and recall >= {ev['bar']['min_recall']:.2f} "
        "for every class. Chance is 0.25.",
        "",
        "| Candidate | Licence | Accuracy | Macro-F1 | Recall neu / hap / ang / sad | Clears the bar |",
        "|---|---|---|---|---|---|",
    ]
    lic = {"superb/wav2vec2-base-superb-er": "Apache-2.0", "superb/hubert-large-superb-er": "Apache-2.0"}

    def ok(r):
        return "yes" if r["macro_f1"] >= ev["bar"]["macro_f1"] and min(r["recall"].values()) >= ev["bar"]["min_recall"] else "no"

    for name, r in ev["candidates"].items():
        rc = " / ".join(f"{r['recall'][k]:.2f}" for k in LABELS)
        lines.append(f"| `{name}` (IEMOCAP, 4 classes) | {lic.get(name, '?')} | {r['accuracy']:.3f} | {r['macro_f1']:.3f} | {rc} | {ok(r)} |")
    rc = " / ".join(f"{s['recall'][k]:.2f}" for k in LABELS)
    lines += [
        f"| `{cfg['source']}` + mapping (MSP-Podcast, arousal/dominance/valence) | {cfg['license']} | "
        f"{s['accuracy']:.3f} | {s['macro_f1']:.3f} | {rc} | {ok(s)} |",
        "",
        "The two IEMOCAP models are scored on all clips with no fitting; both collapse towards \"angry\". The",
        "dimensional model's mapping (3 numbers to 4 classes, logistic regression, 12 parameters) is fitted on",
        "one half of the actors and scored on the other half, both ways round, so no test actor's voice is",
        "seen during fitting. A single split (fit 1-12, test 13-24) gave sad recall 0.35; pooled over both",
        "splits it is lower, which is why the pooled figure is the one judged.",
        "",
        f"| Dimensional model export | Accuracy | Macro-F1 | Median CPU time per clip |",
        "|---|---|---|---|",
        f"| ONNX fp32 | {ev['fp32']['accuracy']:.3f} | {ev['fp32']['macro_f1']:.3f} | {ev['fp32']['median_ms']} ms |",
        f"| ONNX int8 (MatMul only) | {ev['int8']['accuracy']:.3f} | {ev['int8']['macro_f1']:.3f} | {ev['int8']['median_ms']} ms |",
        "",
        "Confusion matrix (rows gold, columns predicted; neu, hap, ang, sad), pooled over both test halves:",
        "",
        "| | neu | hap | ang | sad |",
        "|---|---|---|---|---|",
    ]
    for lab, row in zip(LABELS, s["confusion"]):
        lines.append(f"| {lab} | " + " | ".join(str(v) for v in row) + " |")
    if shipped:
        m = cfg["mapping"]
        lines += ["", f"Shipped {shipped}, {ev['size_mb']} MB. Final mapping (all 24 actors):", "",
                  "| | arousal | dominance | valence | intercept |", "|---|---|---|---|---|"]
        lines += [f"| {lab} | {c[0]} | {c[1]} | {c[2]} | {b} |" for lab, c, b in zip(LABELS, m["coef"], m["intercept"])]
    if not shipped:
        lines += [
            "",
            "## Why not ship it anyway",
            "",
            "About half of the sad clips are heard as neutral. In a wellness app a tone reading that quietly",
            "pulls sadness towards \"normal\" does harm, even at a small weight. Fitting a larger classifier",
            "on RAVDESS would clear the bar on RAVDESS but mostly learn how 24 actors perform emotions, which",
            "says little about real check-ins, so that was not done.",
        ]
    lines += ["", "## Reproduce", "", "    ~/.mindguard/ml/venv/bin/python ml/export_voice_tone.py --compare", ""]
    REPORT.write_text("\n".join(lines))


if __name__ == "__main__":
    main()
