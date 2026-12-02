"""Where the paper-evaluation results go: per-item details stay local, summaries are committed.

save() writes the full results (with per-item predictions and confidences, keys starting with "_")
to MINDGUARD_ML_HOME/paper_eval/<name>.json, and a copy without those keys to
ml/reports/paper_eval/<name>.json, which ml/paper_report.py renders.
"""

import json
from pathlib import Path

from common import ML_HOME

ML = Path(__file__).resolve().parent
LOCAL = ML_HOME / "paper_eval"
SUMMARY = ML / "reports" / "paper_eval"


def _strip(x):
    if isinstance(x, dict):
        return {k: _strip(v) for k, v in x.items() if not k.startswith("_")}
    if isinstance(x, list):
        return [_strip(v) for v in x]
    return x


def save(name: str, results: dict) -> None:
    LOCAL.mkdir(parents=True, exist_ok=True)
    SUMMARY.mkdir(parents=True, exist_ok=True)
    (LOCAL / f"{name}.json").write_text(json.dumps(results, indent=1, ensure_ascii=False))
    (SUMMARY / f"{name}.json").write_text(json.dumps(_strip(results), indent=1, ensure_ascii=False) + "\n")


def details(name: str) -> dict:
    return json.loads((LOCAL / f"{name}.json").read_text())
