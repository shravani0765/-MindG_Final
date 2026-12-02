"""Fetch the model files the backend needs into app/models/ (gitignored).

- emotion/  MindGuard's emotion classifier (ml/export_onnx.py) and
- crisis/   MindGuard's crisis classifier (ml/train_crisis.py + ml/calibrate_crisis.py),
            both from this repo's GitHub release `models-v1` (needs `gh` signed in with access to
            the private repo), unless built locally.
- minilm/   sentence-transformers/all-MiniLM-L6-v2 (Apache-2.0), ONNX export from the HF repo.
            Only used by the crisis detector's semantic fallback when crisis/ is missing.
- whisper/  Systran/faster-whisper-base (MIT), speech to text for voice check-ins.
- tts/      onnx-community/Kokoro-82M-v1.0-ONNX (Apache-2.0): the 8-bit model (92 MB), tokenizer and
            four English voices, served by the backend at /models/tts so spoken replies need no
            third-party fetch. Add --tts-bench for the fp16 model used only by the latency benchmark.
Tone of voice: no model is shipped (none cleared the bar in ml/reports/voice_tone_report.md), so
voice check-ins give a transcript only. ml/export_voice_tone.py writes backend/app/models/voice_tone/
itself if a candidate ever clears it.

Usage: .venv/bin/python scripts/fetch_models.py [--force]
"""

import argparse
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
MODELS = BACKEND / "app" / "models"
REPO = "thanush12200/mindguard"
RELEASE_TAG = "models-v1"


def fetch_minilm(force: bool) -> None:
    from huggingface_hub import hf_hub_download

    dest = MODELS / "minilm"
    if (dest / "model.onnx").exists() and not force:
        print(f"minilm: present at {dest}")
        return
    dest.mkdir(parents=True, exist_ok=True)
    repo = "sentence-transformers/all-MiniLM-L6-v2"
    for remote, local in (("onnx/model.onnx", "model.onnx"), ("tokenizer.json", "tokenizer.json")):
        path = hf_hub_download(repo_id=repo, filename=remote)
        shutil.copyfile(path, dest / local)
    print(f"minilm: downloaded to {dest}")


def fetch_whisper(force: bool) -> None:
    from huggingface_hub import snapshot_download

    dest = MODELS / "whisper"
    if (dest / "model.bin").exists() and not force:
        print(f"whisper: present at {dest}")
        return
    snapshot_download(
        "Systran/faster-whisper-base", local_dir=dest,
        allow_patterns=["model.bin", "config.json", "tokenizer.json", "vocabulary.txt"],
    )
    print(f"whisper: downloaded to {dest}")


TTS_REPO = "onnx-community/Kokoro-82M-v1.0-ONNX"
TTS_VOICES = ("af_heart", "af_bella", "bf_emma", "am_michael")


def fetch_tts(force: bool, bench: bool = False) -> None:
    from huggingface_hub import snapshot_download

    dest = MODELS / "tts" / "Kokoro-82M-v1.0-ONNX"
    files = ["config.json", "tokenizer.json", "tokenizer_config.json", "onnx/model_quantized.onnx",
             *[f"voices/{v}.bin" for v in TTS_VOICES]]
    if bench:
        files.append("onnx/model_fp16.onnx")
    if all((dest / f).exists() for f in files) and not force:
        print(f"tts: present at {dest}")
        return
    snapshot_download(TTS_REPO, local_dir=dest, allow_patterns=files)
    print(f"tts: downloaded to {dest}")


def fetch_release_model(name: str, force: bool) -> None:
    dest = MODELS / name
    if (dest / "model.onnx").exists() and not force:
        print(f"{name}: present at {dest}")
        return
    if shutil.which("gh") is None:
        print(f"{name}: `gh` not found; install GitHub CLI, or build it with the ml/ scripts", file=sys.stderr)
        return
    asset = f"{name}-model.tar.gz"
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(
            ["gh", "release", "download", RELEASE_TAG, "--repo", REPO, "--pattern", asset, "--dir", tmp],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            print(f"{name}: could not download release asset ({r.stderr.strip()})", file=sys.stderr)
            return
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(Path(tmp) / asset) as tar:
            tar.extractall(dest, filter="data")
    print(f"{name}: downloaded to {dest}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", choices=["emotion", "crisis", "minilm", "whisper", "tts"])
    ap.add_argument("--tts-bench", action="store_true", help="also fetch the fp16 TTS model for the latency benchmark")
    args = ap.parse_args()
    for name in ("emotion", "crisis"):
        if args.only in (None, name):
            fetch_release_model(name, args.force)
    if args.only in (None, "minilm"):
        fetch_minilm(args.force)
    if args.only in (None, "whisper"):
        fetch_whisper(args.force)
    if args.only in (None, "tts"):
        fetch_tts(args.force, args.tts_bench)


if __name__ == "__main__":
    main()
