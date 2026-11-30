"""Fetch the model files the backend needs into app/models/ (gitignored).

- minilm/   sentence-transformers/all-MiniLM-L6-v2 (Apache-2.0), ONNX export from the HF repo,
            used by the crisis detector's semantic layer.
- emotion/  MindGuard's trained emotion classifier, from this repo's GitHub release
            `models-v1` (needs `gh` signed in with access to the private repo), unless it was
            built locally by ml/export_onnx.py.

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


def fetch_emotion(force: bool) -> None:
    dest = MODELS / "emotion"
    if (dest / "model.onnx").exists() and not force:
        print(f"emotion: present at {dest}")
        return
    if shutil.which("gh") is None:
        print("emotion: `gh` not found; install GitHub CLI or build it with ml/export_onnx.py", file=sys.stderr)
        return
    with tempfile.TemporaryDirectory() as tmp:
        r = subprocess.run(
            ["gh", "release", "download", RELEASE_TAG, "--repo", REPO, "--pattern", "emotion-model.tar.gz", "--dir", tmp],
            capture_output=True, text=True,
        )
        if r.returncode != 0:
            print(f"emotion: could not download release asset ({r.stderr.strip()})", file=sys.stderr)
            return
        dest.mkdir(parents=True, exist_ok=True)
        with tarfile.open(Path(tmp) / "emotion-model.tar.gz") as tar:
            tar.extractall(dest, filter="data")
    print(f"emotion: downloaded to {dest}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--only", choices=["minilm", "emotion"])
    args = ap.parse_args()
    if args.only in (None, "minilm"):
        fetch_minilm(args.force)
    if args.only in (None, "emotion"):
        fetch_emotion(args.force)


if __name__ == "__main__":
    main()
