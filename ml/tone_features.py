"""Arousal, dominance and valence from the voice-tone candidate, cached, for ml/eval_fusion_meld.py.

The candidate is the one measured in ml/export_voice_tone.py (audeering/wav2vec2-large-robust-12-ft-
emotion-msp-dim, CC BY-NC-SA 4.0, not shipped). Its three numbers are computed for:
  ravdess   the clips export_voice_tone.py uses, so the 3 -> 4 tone mapping can be refitted exactly
            as it was (all 24 actors)
  meld      MELD test utterances (ml/prepare_meld.py), the fusion ablation's audio

Clips are scored one at a time in fp32 on the CPU, cut to their first 20 s (MELD has a few long
ones; voice check-ins in the app stop at 60 s). Results go to MINDGUARD_ML_HOME/paper_eval/meld/
adv_<set>.npz and are resumed if interrupted.

    ~/.mindguard/ml/venv/bin/python ml/tone_features.py [ravdess] [meld]
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import numpy as np
import torch

sys.path.insert(0, str(Path(__file__).resolve().parent))

from common import ML_HOME  # noqa: E402
from export_voice_tone import MODEL_ID, RAVDESS, RAVDESS_MAP, SR, EmotionModel, load_wav, normalize  # noqa: E402

OUT = ML_HOME / "paper_eval" / "meld"
MAX_SECONDS = 20


def paths_for(which: str) -> list[Path]:
    if which == "ravdess":
        return [p for p in sorted(RAVDESS.rglob("*.wav")) if p.stem.split("-")[2] in RAVDESS_MAP]
    return sorted((ML_HOME / "meld" / "audio").glob("*.wav"))


def extract(which: str, model: EmotionModel) -> None:
    out = OUT / f"adv_{which}.npz"
    done: dict[str, np.ndarray] = {}
    if out.exists():
        z = np.load(out)
        done = dict(zip(z["names"].tolist(), z["feats"]))
    todo = [p for p in paths_for(which) if p.stem not in done]
    print(f"{which}: {len(done)} cached, {len(todo)} to go", flush=True)
    t0 = time.perf_counter()

    def save() -> None:
        names = sorted(done)
        np.savez(out, names=np.array(names), feats=np.array([done[n] for n in names], dtype=np.float32))

    with torch.no_grad():
        for i, p in enumerate(todo, 1):
            audio = load_wav(p)[: SR * MAX_SECONDS]
            if len(audio) < SR // 10:  # under 0.1 s: nothing to read
                continue
            done[p.stem] = model(torch.from_numpy(normalize(audio))[None])[0].numpy()
            if i % 100 == 0:
                save()
                rate = (time.perf_counter() - t0) / i
                print(f"{which}: {i}/{len(todo)} ({rate:.2f} s/clip, ~{rate * (len(todo) - i) / 60:.0f} min left)", flush=True)
    save()
    print(f"{which}: done, {len(done)} clips", flush=True)


def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    torch.set_num_threads(max(1, (torch.get_num_threads() or 4)))
    model = EmotionModel.from_pretrained(MODEL_ID).eval()
    for which in sys.argv[1:] or ["ravdess", "meld"]:
        extract(which, model)


if __name__ == "__main__":
    main()
