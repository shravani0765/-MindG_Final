"""Face check-ins: measure the in-browser expression reader on video it has never seen.

What is measured: the exact reader the app runs (@vladmandic/face-api TinyFaceDetector +
FaceExpressionNet, the weights in frontend/public/models/face, the app's detector options), driven
in headless Chromium by e2e/tools/face_eval.mjs. Nothing is fitted, so every clip is held out.

Data: RAVDESS video-only speech clips (Livingstone & Russo 2018, CC BY-NC-SA 4.0), used only here and
never redistributed. Six actors (01, 02, 05, 06, 13, 14: three men, three women). Download
Video_Speech_Actor_XX.zip for those actors from https://zenodo.org/records/1188976 into
MINDGUARD_ML_HOME/raw/ravdess/video. Three frames per clip (30%, 50%, 70% of its length) stand in for
the app's twelve; a clip with fewer than two single-face frames counts as "no reading".

Scoring is at the level the app uses: both the gold emotion and the reader's scores go through the
app's face mapping (backend/app/services/fusion.py FACE_MAP): neutral+calm -> normal, happy, sad,
angry (+disgust), fearful -> anxious. Surprised has no counterpart and is left out. The bar is the
one used for every model here, fixed before measuring: macro-F1 >= 0.50 and recall >= 0.30 for each
class (a "no reading" counts as wrong). The raw 7-class result is reported too.

Result on the development actors, and what followed (2026-12-01): below the bar (anxious recall
0.19), and fearful and sad faces often read as neutral, so a two-way vote would pull distress towards
"fine". But when the reader says sad, angry or fearful it is right 96% of the time. So the app uses it
raise-only, like its crisis layers: a face reading counts only when it reads distress, and can never
make anyone look fine. Because that rule was chosen after seeing the development numbers, it is
judged on four fresh actors (03, 04, 15, 16) against a bar fixed before they were downloaded:
distress precision >= 0.85 and distress recall >= 0.30 ("distress" = sad, angry or anxious; every
other emotion, surprised included, counts as not distress).

Caveat stated in the report: the actors are speaking, so mouths move; in the app people look at the
camera without talking.

Usage (after `cd frontend && npm install` and `cd e2e && npm install`):
    ~/.mindguard/ml/venv/bin/python ml/eval_face.py
"""

from __future__ import annotations

import datetime as dt
import json
import re
import subprocess
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "backend"))

import numpy as np  # noqa: E402
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, recall_score  # noqa: E402

from app.services.fusion import FACE_LABELS, FACE_MAP  # noqa: E402
from common import ML_DIR, ML_HOME  # noqa: E402

REPO = ML_DIR.parent
VIDEO = ML_HOME / "raw" / "ravdess" / "video"
WORK = ML_HOME / "face_eval"
REPORT = ML_DIR / "reports" / "face_report.md"
DEV_ACTORS = ("01", "02", "05", "06", "13", "14")
CONFIRM_ACTORS = ("03", "04", "15", "16")
DISTRESS = {"sad", "angry", "anxious"}
RAISE_ONLY_BAR = {"distress_precision": 0.85, "distress_recall": 0.30}  # fixed before CONFIRM_ACTORS were seen
POSITIONS = (0.3, 0.5, 0.7)
MIN_GOOD = 2
# RAVDESS emotion code -> face-api class (gold for the raw 7-class score)
RAVDESS_FACE = {"01": "neutral", "02": "neutral", "03": "happy", "04": "sad", "05": "angry", "06": "fearful",
                "07": "disgusted", "08": "surprised"}
APP_LABELS = ["normal", "happy", "sad", "angry", "anxious"]
RAVDESS_NAMES = {"01": "neutral", "02": "calm", "03": "happy", "04": "sad", "05": "angry", "06": "fearful",
                 "07": "disgust", "08": "surprised"}
BAR = {"macro_f1": 0.50, "min_recall": 0.30}
NAME = re.compile(r"^02-01-(0[1-8])-0[12]-0[12]-0[12]-(\d\d)\.mp4$")  # video-only, speech


def extract_clips(actors: tuple[str, ...]) -> list[Path]:
    clips_dir = WORK / "clips"
    clips_dir.mkdir(parents=True, exist_ok=True)
    out = []
    for actor in actors:
        zpath = VIDEO / f"Video_Speech_Actor_{actor}.zip"
        if not zpath.exists():
            sys.exit(f"Missing {zpath}: see the module docstring")
        with zipfile.ZipFile(zpath) as z:
            for member in z.namelist():
                name = Path(member).name
                if not NAME.match(name):
                    continue
                dest = clips_dir / name  # flat, validated name: no path from the archive is used
                if not dest.exists():
                    dest.write_bytes(z.read(member))
                out.append(dest)
    return sorted(out)


def duration(path: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(path)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def extract_frames(clips: list[Path]) -> Path:
    frames = WORK / "frames"
    frames.mkdir(parents=True, exist_ok=True)
    for clip in clips:
        d = duration(clip)
        for k, pos in enumerate(POSITIONS):
            dest = frames / f"{clip.stem}_{k}.jpg"
            if dest.exists():
                continue
            subprocess.run(["ffmpeg", "-v", "error", "-y", "-ss", f"{d * pos:.2f}", "-i", str(clip), "-frames:v", "1",
                            "-vf", "scale=640:-2", "-q:v", "3", str(dest)], check=True)
    return frames


def to_app(probs: dict[str, float]) -> str | None:
    out: dict[str, float] = {}
    for src, dst in FACE_MAP.items():
        out[dst] = out.get(dst, 0.0) + probs[src]
    return max(out, key=lambda k: out[k]) if sum(out.values()) > 0 else None


def scores(gold: list[str], pred: list[str], labels: list[str]) -> dict:
    rec = recall_score(gold, pred, labels=labels, average=None, zero_division=0)
    return {
        "n": len(gold),
        "accuracy": round(float(accuracy_score(gold, pred)), 4),
        "macro_f1": round(float(f1_score(gold, pred, labels=labels, average="macro", zero_division=0)), 4),
        "recall": {lab: round(float(r), 4) for lab, r in zip(labels, rec)},
        "confusion": confusion_matrix(gold, pred, labels=labels + ["no reading"]).tolist(),
    }


def evaluate(actors: tuple[str, ...], tag: str) -> dict:
    clips = extract_clips(actors)
    frames = extract_frames(clips)
    raw_json = WORK / f"face_scores_{tag}.json"
    # Score only this set's frames: the frames folder is shared between sets.
    set_dir = WORK / f"frames_{tag}"
    set_dir.mkdir(exist_ok=True)
    for clip in clips:
        for k in range(len(POSITIONS)):
            link = set_dir / f"{clip.stem}_{k}.jpg"
            if not link.exists():
                link.symlink_to(frames / link.name)
    subprocess.run(["node", str(REPO / "e2e" / "tools" / "face_eval.mjs"), str(set_dir), str(raw_json)], check=True, cwd=REPO / "e2e")
    result = json.loads(raw_json.read_text())
    by_frame = result["out"]

    gold7, pred7, gold_app, pred_app, no_face = [], [], [], [], 0
    read_distress, gold_distress, false_alarms = [], [], {}
    for clip in clips:
        code = clip.stem.split("-")[2]
        good = [by_frame[f"{clip.stem}_{k}.jpg"] for k in range(len(POSITIONS))]
        good = [g for g in good if "faces" not in g]
        if len(good) >= MIN_GOOD:
            avg = {c: float(np.mean([g[c] for g in good])) for c in FACE_LABELS}
            p7 = max(avg, key=lambda c: avg[c])
            papp = to_app(avg) or "no reading"
        else:
            no_face += 1
            p7 = papp = "no reading"
        gold7.append(RAVDESS_FACE[code])
        pred7.append(p7)
        gold_label = FACE_MAP.get(RAVDESS_FACE[code])  # None for surprised
        read_distress.append(papp in DISTRESS)
        gold_distress.append(gold_label in DISTRESS)
        if papp in DISTRESS and gold_label not in DISTRESS:
            key = f"{RAVDESS_NAMES[code]} read as {papp}"
            false_alarms[key] = false_alarms.get(key, 0) + 1
        if gold_label is not None:
            gold_app.append(gold_label)
            pred_app.append(papp)

    rd, gd = np.array(read_distress), np.array(gold_distress)
    raise_only = {
        "read_distress": int(rd.sum()),
        "distress_precision": round(float((rd & gd).sum() / max(1, rd.sum())), 4),
        "distress_recall": round(float((rd & gd).sum() / max(1, gd.sum())), 4),
        "false_alarms": dict(sorted(false_alarms.items(), key=lambda kv: -kv[1])),
    }
    app = scores(gold_app, pred_app, APP_LABELS)
    return {"actors": list(actors), "clips": len(clips), "frames": len(by_frame), "backend": result["backend"],
            "no_reading": no_face, "app": app, "seven": scores(gold7, pred7, list(FACE_LABELS)),
            "passes_two_way": app["macro_f1"] >= BAR["macro_f1"] and min(app["recall"].values()) >= BAR["min_recall"],
            "raise_only": raise_only,
            "passes_raise_only": raise_only["distress_precision"] >= RAISE_ONLY_BAR["distress_precision"]
            and raise_only["distress_recall"] >= RAISE_ONLY_BAR["distress_recall"]}


def main() -> None:
    summary = {"bar": BAR, "raise_only_bar": RAISE_ONLY_BAR, "dev": evaluate(DEV_ACTORS, "dev")}
    if all((VIDEO / f"Video_Speech_Actor_{a}.zip").exists() for a in CONFIRM_ACTORS):
        summary["confirm"] = evaluate(CONFIRM_ACTORS, "confirm")
    (WORK / "summary.json").write_text(json.dumps(summary, indent=2))
    for tag in ("dev", "confirm"):
        if tag in summary:
            r = summary[tag]
            print(tag, {"two_way": (r["app"]["macro_f1"], r["app"]["recall"], r["passes_two_way"]),
                        "raise_only": (r["raise_only"], r["passes_raise_only"]), "no_reading": r["no_reading"]})
    write_report(summary)


def _app_table(r: dict) -> list[str]:
    a = r["app"]
    lines = [
        "| n | Accuracy | Macro-F1 | " + " | ".join(f"Recall {l}" for l in APP_LABELS) + " |",
        "|---|---|---|" + "---|" * len(APP_LABELS),
        f"| {a['n']} | {a['accuracy']:.3f} | {a['macro_f1']:.3f} | " + " | ".join(f"{a['recall'][l]:.2f}" for l in APP_LABELS) + " |",
        "",
        "Confusion (rows gold, columns predicted; last column is \"no reading\"):",
        "",
        "| | " + " | ".join(APP_LABELS + ["no reading"]) + " |",
        "|---|" + "---|" * (len(APP_LABELS) + 1),
    ]
    lines += [f"| {lab} | " + " | ".join(str(v) for v in row) + " |" for lab, row in zip(APP_LABELS, a["confusion"])]
    return lines


def write_report(s: dict) -> None:
    dev, conf = s["dev"], s.get("confirm")
    ro = lambda r: r["raise_only"]  # noqa: E731
    shipped = bool(conf and conf["passes_raise_only"])
    lines = [
        "# Face expression reader",
        "",
        f"Generated by `ml/eval_face.py` on {dt.date.today().isoformat()}.",
        "",
        "Reader: @vladmandic/face-api (MIT), TinyFaceDetector + FaceExpressionNet, exactly as the app runs it",
        f"(headless Chromium, {dev['backend']} backend). Nothing is fitted. Data: RAVDESS video-only speech clips,",
        f"{len(POSITIONS)} frames per clip; a clip with fewer than {MIN_GOOD} single-face frames is \"no reading\".",
        "",
        "**Decision: " + ("shipped raise-only**: a face reading counts only when it reads sad, angry or anxious, and "
                          "never moves anyone towards normal or happy." if shipped else
                          "not switched on.** Face check-ins are off by default (`MINDGUARD_FACE_CHECKINS=0`). The "
                          "raise-only code stays, so an operator can switch it on knowingly (for a demo, say) or a "
                          "better reader can be dropped in and measured with this script."),
        "",
        f"## 1. Development actors ({', '.join(dev['actors'])}; {dev['clips']} clips, {dev['no_reading']} with no reading)",
        "",
        f"Two-way use, judged against the bar used for every model here (macro-F1 >= {s['bar']['macro_f1']:.2f},",
        f"recall >= {s['bar']['min_recall']:.2f} per class; chance is 0.20): **{'clears' if dev['passes_two_way'] else 'below the bar'}**.",
        "",
        *_app_table(dev),
        "",
        "Fearful and sad faces are often read as neutral, so a two-way vote would pull distress towards",
        "\"fine\". But when the reader says sad, angry or anxious it is usually right:",
        f"distress precision **{ro(dev)['distress_precision']:.2f}** ({ro(dev)['read_distress']} readings), distress recall "
        f"{ro(dev)['distress_recall']:.2f}. That led to the raise-only rule, the same rule the crisis layers follow.",
        "",
        f"Raw seven-class result: accuracy {dev['seven']['accuracy']:.3f}, macro-F1 {dev['seven']['macro_f1']:.3f}.",
        "",
    ]
    if conf:
        lines += [
            f"## 2. Confirmation actors ({', '.join(conf['actors'])}; {conf['clips']} clips, {conf['no_reading']} with no reading)",
            "",
            "The raise-only rule was chosen after seeing section 1, so it is judged on actors downloaded afterwards,",
            f"against a bar fixed before they were seen: distress precision >= {s['raise_only_bar']['distress_precision']:.2f}",
            f"and distress recall >= {s['raise_only_bar']['distress_recall']:.2f}.",
            "",
            "| Readings of distress | Distress precision | Distress recall | Result |",
            "|---|---|---|---|",
            f"| {ro(conf)['read_distress']} | {ro(conf)['distress_precision']:.3f} | {ro(conf)['distress_recall']:.3f} | "
            f"**{'clears the bar' if conf['passes_raise_only'] else 'below the bar'}** |",
            "",
            "Where the false distress readings came from: "
            + ", ".join(f"{k} ({v})" for k, v in ro(conf)["false_alarms"].items()) + ".",
            "Calm and neutral faces read as sad would make a calm user look sad, raising their risk estimate",
            "and changing their suggestions; that is a harm too, which is why the bar is on precision.",
            "",
            "For reference, two-way on these actors:",
            "",
            *_app_table(conf),
            "",
        ]
    lines += [
        "## Caveats",
        "",
        "- Acted, exaggerated expressions: real faces are subtler, so in-app recall will be lower.",
        "- The actors are speaking, so mouths move; in the app people look at the camera without talking.",
        "- Ten North American actors in all. No licensed, representative data for Indian users was available.",
        "",
        "## Reproduce",
        "",
        "    ~/.mindguard/ml/venv/bin/python ml/eval_face.py",
        "",
    ]
    REPORT.write_text("\n".join(lines))


if __name__ == "__main__":
    main()
