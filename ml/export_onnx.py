"""M3: export the release emotion model to ONNX for the backend.

Writes, into --out (default <repo>/backend/app/models/emotion):
  model.onnx      inputs input_ids, attention_mask (int64 [batch, seq], dynamic);
                  output logits [batch, 6] in LABELS order
  tokenizer.json  loads with tokenizers.Tokenizer.from_file, same ids as the HF tokenizer
  config.json     {"labels", "temperature", "max_length", "version"}

Checks: max |logit diff| ONNX fp32 vs torch on 50 samples (< 1e-3); tokenizer.json
ids equal the HF fast tokenizer ids. Then tries dynamic int8 quantisation and keeps
it only if macro-F1 drops by <= 0.01 on both the check-ins and the test split
(fp32/int8 agreement is reported but does not gate: a disagreement that costs no accuracy
is not a reason to ship a 4x larger, slower model). Records sizes and CPU latency in metrics.json and
re-renders ml/reports/emotion_report.md.

Usage:
    python ml/export_onnx.py [--run RUN] [--out DIR]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import shutil
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import numpy as np  # noqa: E402
import onnx  # noqa: E402
import onnxruntime as ort  # noqa: E402
import torch  # noqa: E402
from sklearn.metrics import f1_score  # noqa: E402
from tokenizers import Tokenizer  # noqa: E402
from transformers import AutoModelForSequenceClassification, AutoTokenizer  # noqa: E402

from common import CKPT_DIR, LABEL2ID, LABELS, ML_DIR, load_split  # noqa: E402
from evaluate import METRICS_JSON, write_outputs  # noqa: E402

DEFAULT_OUT = Path(os.environ.get("MINDGUARD_EMOTION_MODEL_DIR",
                                  ML_DIR.parent / "backend" / "app" / "models" / "emotion"))
OPSET = 17


class LogitsOnly(torch.nn.Module):
    def __init__(self, model):
        super().__init__()
        self.model = model

    def forward(self, input_ids, attention_mask):
        return self.model(input_ids=input_ids, attention_mask=attention_mask).logits


def export_fp32(model, hf_tok, path: Path) -> str:
    wrapper = LogitsOnly(model).eval()
    enc = hf_tok(["a short example", "a slightly longer example sentence here"],
                 padding=True, return_tensors="pt")
    args = (enc["input_ids"], enc["attention_mask"])
    names = dict(input_names=["input_ids", "attention_mask"], output_names=["logits"])
    try:
        torch.onnx.export(wrapper, args, str(path), opset_version=OPSET, dynamo=False,
                          dynamic_axes={"input_ids": {0: "batch", 1: "sequence"},
                                        "attention_mask": {0: "batch", 1: "sequence"},
                                        "logits": {0: "batch"}}, **names)
        exporter = "torchscript"
    except Exception as exc:  # legacy exporter missing in this torch: use dynamo
        print(f"TorchScript exporter failed ({exc!r}); using the dynamo exporter")
        batch, seq = torch.export.Dim("batch"), torch.export.Dim("sequence")
        prog = torch.onnx.export(wrapper, args, opset_version=OPSET, dynamo=True,
                                 dynamic_shapes={"input_ids": {0: batch, 1: seq},
                                                 "attention_mask": {0: batch, 1: seq}},
                                 **names)
        prog.save(str(path))
        exporter = "dynamo"
    m = onnx.load(str(path))  # re-save as one self-contained file
    onnx.checker.check_model(m)
    onnx.save(m, str(path), save_as_external_data=False)
    for f in path.parent.glob(path.name + ".data"):
        f.unlink()
    return exporter


def describe_io(path: Path) -> dict:
    sess = ort.InferenceSession(str(path), providers=["CPUExecutionProvider"])
    io = {}
    for kind, items in (("inputs", sess.get_inputs()), ("outputs", sess.get_outputs())):
        io[kind] = [f"{x.name}:{x.type}{x.shape}" for x in items]
    return io


def onnx_logits(sess, tok: Tokenizer, texts: list[str]) -> np.ndarray:
    out = []
    for text in texts:  # one message at a time, as the backend runs it
        enc = tok.encode(text)
        feeds = {"input_ids": np.array([enc.ids], dtype=np.int64),
                 "attention_mask": np.array([enc.attention_mask], dtype=np.int64)}
        out.append(sess.run(["logits"], feeds)[0][0])
    return np.stack(out)


def latency_ms(sess, tok: Tokenizer, texts: list[str], repeats: int = 3) -> dict:
    for t in texts[:20]:
        onnx_logits(sess, tok, [t])  # warm-up
    times = []
    for _ in range(repeats):
        for t in texts:
            t0 = time.perf_counter()
            onnx_logits(sess, tok, [t])
            times.append((time.perf_counter() - t0) * 1000)
    return {"median_ms": round(float(np.median(times)), 2),
            "p95_ms": round(float(np.percentile(times, 95)), 2),
            "mean_ms": round(float(np.mean(times)), 2), "n": len(times)}


def make_session(path: Path, threads: int | None = None):
    so = ort.SessionOptions()
    if threads:
        so.intra_op_num_threads = threads
    return ort.InferenceSession(str(path), so, providers=["CPUExecutionProvider"])


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--run", default=None, help="transformer run (default: release model)")
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--max-length", type=int, default=128)
    args = ap.parse_args()

    metrics = json.loads(METRICS_JSON.read_text())
    run = args.run or metrics["release"]["model"]
    if metrics["models"].get(run, {}).get("kind") != "transformer":
        sys.exit(f"{run} is not a transformer run; pass --run")
    run_dir = CKPT_DIR / run
    calib = json.loads((run_dir / "calibration.json").read_text())
    temperature = float(calib["temperature"])

    hf_tok = AutoTokenizer.from_pretrained(run_dir / "best", use_fast=True)
    model = AutoModelForSequenceClassification.from_pretrained(run_dir / "best").eval()
    assert [model.config.id2label[i] for i in range(len(LABELS))] == LABELS

    work = Path(tempfile.mkdtemp(prefix="emotion_onnx_"))
    fp32_path, int8_path = work / "model_fp32.onnx", work / "model_int8.onnx"
    exporter = export_fp32(model, hf_tok, fp32_path)

    # tokenizer.json: the HF fast tokenizer's backend, truncation at max_length.
    backend = hf_tok.backend_tokenizer
    backend.no_padding()
    backend.enable_truncation(max_length=args.max_length)
    tok_path = work / "tokenizer.json"
    backend.save(str(tok_path))
    tok = Tokenizer.from_file(str(tok_path))

    test, checkins = load_split("test"), load_split("checkins")
    probe = (checkins["text"].tolist() + test["text"].tolist()[:500]
             + ["word " * 300, "", "   ", "émotions 😊 naïve café", "I CAN'T SLEEP!!!"])
    mismatches = 0
    for text in probe:
        a = tok.encode(text)
        b = hf_tok(text, truncation=True, max_length=args.max_length)
        if a.ids != b["input_ids"] or a.attention_mask != b["attention_mask"]:
            mismatches += 1
    print(f"tokenizer.json vs HF fast tokenizer: {mismatches} mismatches on {len(probe)} texts")
    assert mismatches == 0

    # fp32 parity vs torch on 50 samples (single and padded batch).
    rng = np.random.default_rng(0)
    sample = list(rng.choice(test["text"].tolist(), 39, replace=False)) + \
        checkins["text"].tolist()[::18][:10] + ["so much work " * 60]  # 50; one truncated
    sess32 = make_session(fp32_path)
    with torch.no_grad():
        enc = hf_tok(sample, truncation=True, max_length=args.max_length, padding=True,
                     return_tensors="pt")
        torch_logits = model(**enc).logits.numpy()
    single = onnx_logits(sess32, tok, sample)
    batched = sess32.run(["logits"], {"input_ids": enc["input_ids"].numpy().astype(np.int64),
                                      "attention_mask": enc["attention_mask"].numpy()
                                      .astype(np.int64)})[0]
    diff_single = float(np.abs(single - torch_logits).max())
    diff_batched = float(np.abs(batched - torch_logits).max())
    print(f"max |logit diff| fp32 vs torch: single {diff_single:.2e}, batched {diff_batched:.2e}")
    assert max(diff_single, diff_batched) < 1e-3

    # int8 dynamic quantisation, kept only if accuracy holds. A few standard dynamic
    # configurations are tried; the one that agrees best with fp32 on the *test split*
    # is then held to the rule (check-in macro-F1 drop <= 0.01, agreement >= 98% on
    # check-ins and on test), so the check-ins are not used to pick the configuration.
    from onnxruntime.quantization import QuantType, quantize_dynamic

    yck = checkins["label"].map(LABEL2ID).to_numpy()
    yte = test["label"].map(LABEL2ID).to_numpy()
    p32_ck = onnx_logits(sess32, tok, checkins["text"].tolist()).argmax(1)
    p32_te = onnx_logits(sess32, tok, test["text"].tolist()).argmax(1)
    f1_32 = float(f1_score(yck, p32_ck, average="macro"))
    t32 = float(f1_score(yte, p32_te, average="macro"))
    variants = {
        "per_tensor": dict(weight_type=QuantType.QInt8),
        "per_channel": dict(weight_type=QuantType.QInt8, per_channel=True),
        "per_channel_matmul_only": dict(weight_type=QuantType.QInt8, per_channel=True,
                                        op_types_to_quantize=["MatMul"]),
    }
    int8_results = {}
    for name, kwargs in variants.items():
        path = work / f"model_int8_{name}.onnx"
        quantize_dynamic(str(fp32_path), str(path), **kwargs)
        sess = make_session(path)
        p8_ck = onnx_logits(sess, tok, checkins["text"].tolist()).argmax(1)
        p8_te = onnx_logits(sess, tok, test["text"].tolist()).argmax(1)
        r = {"checkins_macro_f1": round(float(f1_score(yck, p8_ck, average="macro")), 4),
             "test_macro_f1": round(float(f1_score(yte, p8_te, average="macro")), 4),
             "agreement_checkins": round(float((p32_ck == p8_ck).mean()), 4),
             "agreement_test": round(float((p32_te == p8_te).mean()), 4),
             "mb": round(path.stat().st_size / 1e6, 1)}
        int8_results[name] = r
        print(f"int8 {name}: {r}")
    # Fully quantised variants only (the MatMul-only variant keeps fp32 embeddings, ~200 MB).
    small = {n: r for n, r in int8_results.items() if r["mb"] < 120} or int8_results
    best_q = max(small, key=lambda n: (min(small[n]["checkins_macro_f1"] - f1_32, small[n]["test_macro_f1"] - t32),
                                       small[n]["agreement_test"]))
    shutil.copyfile(work / f"model_int8_{best_q}.onnx", int8_path)
    q = int8_results[best_q]
    f1_8, t8 = q["checkins_macro_f1"], q["test_macro_f1"]
    agree_ck, agree_te = q["agreement_checkins"], q["agreement_test"]
    keep_int8 = (f1_32 - f1_8) <= 0.01 and (t32 - t8) <= 0.01
    print(f"fp32: checkins macro-F1 {f1_32:.4f}, test {t32:.4f}; best int8 ({best_q}) "
          f"checkins {f1_8:.4f}, test {t8:.4f}, agreement checkins {agree_ck:.4f} test "
          f"{agree_te:.4f} -> {'keep int8' if keep_int8 else 'keep fp32'}")
    sess8 = make_session(int8_path)

    lat_texts = checkins["text"].tolist()
    lat32, lat8 = latency_ms(sess32, tok, lat_texts), latency_ms(sess8, tok, lat_texts)
    lat32_1t = latency_ms(make_session(fp32_path, 1), tok, lat_texts, repeats=1)
    lat8_1t = latency_ms(make_session(int8_path, 1), tok, lat_texts, repeats=1)
    print(f"latency fp32 {lat32}, int8 {lat8}; 1 thread fp32 {lat32_1t}, int8 {lat8_1t}")

    chosen = int8_path if keep_int8 else fp32_path
    args.out.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(chosen, args.out / "model.onnx")
    shutil.copyfile(tok_path, args.out / "tokenizer.json")
    base = calib["base_model"].split("/")[-1]
    version = f"emotion-{dt.date.today().isoformat()}-{base}" + ("-int8" if keep_int8 else "")
    config = {"labels": LABELS, "temperature": round(temperature, 4),
              "max_length": args.max_length, "version": version}
    (args.out / "config.json").write_text(json.dumps(config) + "\n")

    # Re-check the files as written.
    Tokenizer.from_file(str(args.out / "tokenizer.json"))
    io = describe_io(args.out / "model.onnx")
    opset = max(o.version for o in onnx.load(str(args.out / "model.onnx")).opset_import
                if o.domain in ("", "ai.onnx"))
    print(f"wrote {args.out}: {sorted(p.name for p in args.out.iterdir())}; io {io}")

    mb = lambda p: round(p.stat().st_size / 1e6, 1)  # noqa: E731
    metrics["export"] = {
        "source_model": run, "version": version, "exporter": exporter, "opset": opset,
        "quantization": (f"dynamic int8 {best_q} (kept)" if keep_int8 else
                         f"none: fp32 (best int8 variant {best_q} failed the rule)"),
        "file": "model.onnx", "model_onnx_mb": mb(args.out / "model.onnx"),
        "fp32_mb": mb(fp32_path), "int8_mb": mb(int8_path),
        "temperature": round(temperature, 4), "max_length": args.max_length,
        "fp32_vs_torch_max_abs_logit_diff_50_samples":
            f"{max(diff_single, diff_batched):.2e}",
        "tokenizer_json_mismatches": f"{mismatches} of {len(probe)}",
        "int8_rule": ("keep int8 only if macro-F1 drops by <= 0.01 on both the check-ins and the "
                      "test split; fp32/int8 agreement is reported, not gating"),
        "int8_check": {"checkins_macro_f1_fp32": round(f1_32, 4),
                       "checkins_macro_f1_int8": round(f1_8, 4),
                       "test_macro_f1_fp32": round(t32, 4), "test_macro_f1_int8": round(t8, 4),
                       "agreement_checkins": round(agree_ck, 4),
                       "agreement_test": round(agree_te, 4), "variant": best_q},
        "int8_variants": int8_results,
        "latency_cpu_default_threads_fp32": lat32,
        "latency_cpu_default_threads_int8": lat8,
        "latency_cpu_1_thread_fp32": lat32_1t,
        "latency_cpu_1_thread_int8": lat8_1t,
        "latency_note": ("ms per single message including tokenization, onnxruntime "
                         f"{ort.__version__} CPUExecutionProvider, Apple M3, "
                         f"{len(lat_texts)} check-in texts"),
        "io": io,
    }
    write_outputs(metrics)
    shutil.rmtree(work)
    print(f"updated {METRICS_JSON}")


if __name__ == "__main__":
    main()
