"""Prepare MELD's test split for the fusion ablation (ml/eval_fusion_meld.py) without unpacking it.

MELD (Poria et al. 2019; annotations GPL-3.0, clips from the TV series Friends, used locally for
research measurement only, never redistributed). Download MELD.Raw.tar.gz from
huggingface.co/datasets/declare-lab/MELD and keep only MELD.Raw/test.tar.gz and the CSVs:

    curl -sL https://huggingface.co/datasets/declare-lab/MELD/resolve/main/MELD.Raw.tar.gz \\
      | tar -xzf - -C $MINDGUARD_ML_HOME/raw/meld --include 'MELD.Raw/test*' --include 'MELD.Raw/*.csv'

This script streams test.tar.gz clip by clip: for each utterance it writes three frames (30%, 50%,
70% of the clip, 640 px wide) and a 16 kHz mono WAV, then drops the clip, so the 2.2 GB of video is
never unpacked. Output: MINDGUARD_ML_HOME/meld/{frames,audio}/dia<D>_utt<U>*.

    ~/.mindguard/ml/venv/bin/python ml/prepare_meld.py
"""

from __future__ import annotations

import re
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ML_HOME  # noqa: E402

TAR = ML_HOME / "raw" / "meld" / "MELD.Raw" / "test.tar.gz"
OUT = ML_HOME / "meld"
NAME = re.compile(r"(dia\d+_utt\d+)\.mp4$")
POSITIONS = (0.3, 0.5, 0.7)


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True)
    try:
        return float(r.stdout.strip())
    except ValueError:
        return 0.0


def main() -> None:
    frames, audio = OUT / "frames", OUT / "audio"
    frames.mkdir(parents=True, exist_ok=True)
    audio.mkdir(parents=True, exist_ok=True)
    done = skipped = 0
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(TAR, "r|gz") as tar:
        for member in tar:
            m = NAME.search(member.name)
            if not member.isfile() or not m or Path(member.name).name.startswith("._"):
                continue
            stem = m.group(1)
            if (audio / f"{stem}.wav").exists() and (frames / f"{stem}_2.jpg").exists():
                done += 1
                continue
            clip = Path(tmp) / f"{stem}.mp4"
            src = tar.extractfile(member)
            if src is None:
                continue
            clip.write_bytes(src.read())
            d = duration(clip)
            if d <= 0:
                skipped += 1
                clip.unlink(missing_ok=True)
                continue
            for k, pos in enumerate(POSITIONS):
                subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * pos:.2f}", "-i", str(clip), "-frames:v", "1",
                                "-vf", "scale=640:-2", "-q:v", "3", str(frames / f"{stem}_{k}.jpg")], check=False)
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-vn", "-ac", "1", "-ar", "16000",
                            "-c:a", "pcm_s16le", str(audio / f"{stem}.wav")], check=False)
            clip.unlink(missing_ok=True)
            done += 1
            if done % 200 == 0:
                print(f"{done} clips", flush=True)
    print(f"done: {done} clips, {skipped} unreadable")


if __name__ == "__main__":
    main()
