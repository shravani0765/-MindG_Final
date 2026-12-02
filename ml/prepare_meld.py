"""Prepare MELD's test split for the fusion ablation (ml/eval_fusion_meld.py) without unpacking it.

MELD (Poria et al. 2019; annotations GPL-3.0, clips from the TV series Friends, used locally for
research measurement only, never redistributed). Download MELD.Raw.tar.gz from
huggingface.co/datasets/declare-lab/MELD and keep only MELD.Raw/test.tar.gz and the CSVs:

    curl -sL https://huggingface.co/datasets/declare-lab/MELD/resolve/main/MELD.Raw.tar.gz \\
      | tar -xzf - -C $MINDGUARD_ML_HOME/raw/meld --include 'MELD.Raw/test*' --include 'MELD.Raw/*.csv'

This script streams test.tar.gz clip by clip: for each utterance it writes three frames (30%, 50%,
70% of the clip, 640 px wide) and a 16 kHz mono WAV, then drops the clip, so the 2.2 GB of video is
never unpacked. Output: MINDGUARD_ML_HOME/meld/{frames,audio}/dia<D>_utt<U>*. A frame that ffmpeg
can't decode is simply missing (a few utterances end up with one or two frames).

The archive holds two clips for 131 utterances (dia<D>_utt<U>.mp4 and final_videos_testdia<D>_utt<U>.mp4)
and one of each pair is cut badly (on average over a second longer than the annotated span). For
those, every candidate is measured and the one whose length is closest to the CSV's EndTime-StartTime
is used; the choice is recorded in meld/chosen.json. A first pass lists the archive to find them.

    ~/.mindguard/ml/venv/bin/python ml/prepare_meld.py
"""

from __future__ import annotations

import csv
import json
import re
import subprocess
import sys
import tarfile
import tempfile
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ML_HOME  # noqa: E402

TAR = ML_HOME / "raw" / "meld" / "MELD.Raw" / "test.tar.gz"
CSV = ML_HOME / "raw" / "meld" / "MELD.Raw" / "test_sent_emo.csv"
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


def seconds(ts: str) -> float:
    h, m, rest = ts.split(":")
    sec, ms = rest.split(",")
    return int(h) * 3600 + int(m) * 60 + int(sec) + int(ms) / 1000


def spans() -> dict[str, float]:
    with CSV.open(encoding="utf-8") as f:
        return {f"dia{r['Dialogue_ID']}_utt{r['Utterance_ID']}": seconds(r["EndTime"]) - seconds(r["StartTime"])
                for r in csv.DictReader(f)}


def stem_of(member: tarfile.TarInfo) -> str | None:
    m = NAME.search(member.name)
    if not member.isfile() or not m or Path(member.name).name.startswith("._"):
        return None
    return m.group(1)


def extract(clip: Path, stem: str, frames: Path, audio: Path) -> bool:
    d = duration(clip)
    if d <= 0:
        return False
    for k, pos in enumerate(POSITIONS):
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * pos:.2f}", "-i", str(clip), "-frames:v", "1",
                        "-vf", "scale=640:-2", "-q:v", "3", str(frames / f"{stem}_{k}.jpg")], check=False)
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", str(clip), "-vn", "-ac", "1", "-ar", "16000",
                    "-c:a", "pcm_s16le", str(audio / f"{stem}.wav")], check=False)
    return True


def main() -> None:
    frames, audio = OUT / "frames", OUT / "audio"
    frames.mkdir(parents=True, exist_ok=True)
    audio.mkdir(parents=True, exist_ok=True)
    chosen_path = OUT / "chosen.json"
    chosen: dict[str, dict] = json.loads(chosen_path.read_text()) if chosen_path.exists() else {}
    span = spans()
    with tarfile.open(TAR, "r|gz") as tar:
        counts = Counter(s for m in tar if (s := stem_of(m)))
    dupes = {s for s, n in counts.items() if n > 1}
    print(f"{len(counts)} utterances, {len(dupes)} with two clips", flush=True)
    done = skipped = 0
    pending: dict[str, list[tuple[str, Path, float]]] = {}
    with tempfile.TemporaryDirectory() as tmp, tarfile.open(TAR, "r|gz") as tar:
        for member in tar:
            stem = stem_of(member)
            if stem is None:
                continue
            ready = (audio / f"{stem}.wav").exists() and (frames / f"{stem}_2.jpg").exists()
            if ready and (stem not in dupes or stem in chosen):
                done += 1
                continue
            src = tar.extractfile(member)
            if src is None:
                continue
            clip = Path(tmp) / f"{stem}__{len(pending.get(stem, []))}.mp4"
            clip.write_bytes(src.read())
            if stem in dupes:
                pending.setdefault(stem, []).append((member.name, clip, duration(clip)))
                if len(pending[stem]) < counts[stem]:
                    continue  # wait for the other clip of this utterance
                cands = pending.pop(stem)
                target = span.get(stem, 0.0)
                name, clip, d = min(cands, key=lambda c: abs(c[2] - target))
                chosen[stem] = {"member": name, "seconds": round(d, 3), "annotated": round(target, 3),
                                "others": [{"member": n, "seconds": round(x, 3)} for n, _, x in cands if n != name]}
                for _, other, _ in cands:
                    if other != clip:
                        other.unlink(missing_ok=True)
            if extract(clip, stem, frames, audio):
                done += 1
            else:
                skipped += 1
            clip.unlink(missing_ok=True)
            if done % 200 == 0:
                print(f"{done} clips", flush=True)
    chosen_path.write_text(json.dumps(chosen, indent=1) + "\n")
    print(f"done: {done} clips, {skipped} unreadable, {len(chosen)} chosen between two clips")


if __name__ == "__main__":
    main()
