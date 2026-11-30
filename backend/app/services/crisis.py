"""Crisis detection (design §6). Runs before anything else on every user message.

Layer 1: curated patterns (crisis_patterns.yaml) over normalised text.
Layer 2: semantic similarity to crisis vs. hard-negative exemplars (crisis_bank.yaml),
         MiniLM embeddings, thresholds from crisis_config.json.
Layer 3: optional LLM check, run by the pipeline when the user opted in (escalate only).
Any layer can raise the level; none can lower it.
"""

import json
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

import numpy as np
import yaml

from app.config import get_settings

log = logging.getLogger(__name__)

DATA = Path(__file__).resolve().parent.parent / "data"
LEVEL_RANK = {"none": 0, "concern": 1, "urgent": 2}

_WORD_FIXES: list[tuple[re.Pattern[str], str]] = [
    (re.compile(p), r)
    for p, r in [
        # misspellings and euphemisms
        (r"\b(suicde|suiside|sucide|suicid|suicied|sucicide|sewer ?slide|sewerslide|su1c1de)\b", "suicide"),
        (r"\b(sucidal|suicdal|suisidal|suicidial)\b", "suicidal"),
        (r"\bctb\b", "suicide"),
        (r"\b(want|wanna|wnt|wana) to dye\b", "want to die"),
        (r"\b(od|o\.d)\b(?= (on|tonight|today|this|again|with))", "overdose"),
        (r"\b(to|gonna|going to|will|might) od\b", r"\1 overdose"),
        (r"\bmy self\b", "myself"),
        (r"\bkil myself\b", "kill myself"),
        # chat shorthand
        (r"\bwnt\b", "want"),
        (r"\bwanna\b", "want to"),
        (r"\bgonna\b", "going to"),
        (r"\bu\b", "you"),
        (r"\babt\b", "about"),
        (r"\brn\b", "right now"),
        # contractions typed without apostrophes
        (r"\bim\b", "i'm"),
        (r"\bive\b", "i've"),
        (r"\bid\b(?= (never|do|rather|be|not))", "i'd"),
        (r"\bcant\b", "can't"),
        (r"\bdont\b", "don't"),
        (r"\bdoesnt\b", "doesn't"),
        (r"\bdidnt\b", "didn't"),
        (r"\bwont\b", "won't"),
        (r"\bwouldnt\b", "wouldn't"),
        (r"\bcouldnt\b", "couldn't"),
        (r"\bshouldnt\b", "shouldn't"),
        (r"\bisnt\b", "isn't"),
        (r"\bwasnt\b", "wasn't"),
        (r"\bwerent\b", "weren't"),
        (r"\barent\b", "aren't"),
        (r"\bhavent\b", "haven't"),
        (r"\bwhats\b", "what's"),
        (r"\bthats\b", "that's"),
        (r"\btheyd\b", "they'd"),
        (r"\btheres\b", "there's"),
        (r"\bits\b(?= (not|over|the only|too))", "it's"),
    ]
]

NEGATORS = {"don't", "do", "not", "never", "no", "doesn't", "wouldn't", "won't", "isn't", "didn't"}
NEGATION_WINDOW = 4  # words before a match


def normalize(text: str) -> str:
    t = text.lower().replace("\u2019", "'").replace("\u2018", "'").replace("`", "'")
    t = re.sub(r"[^a-z0-9' ]+", " ", t)
    t = re.sub(r"(\w)\1{2,}", r"\1\1", t)  # "goooo" -> "goo", "killll" -> "kill"
    t = re.sub(r"\s+", " ", t).strip()
    for pat, rep in _WORD_FIXES:
        t = pat.sub(rep, t)
    return re.sub(r"\s+", " ", t).strip()


def _negated(norm: str, start: int) -> bool:
    before = norm[:start].split()[-NEGATION_WINDOW:]
    # "do" only counts as a negator in "do not"
    words = set(before) - {"do"} | ({"do"} if "do not" in " ".join(before) else set())
    return bool(words & NEGATORS)


def segments(text: str, limit: int = 8) -> list[str]:
    """The whole message plus its sentences/clauses, so crisis text is not diluted."""
    parts = [p.strip() for p in re.split(r"[.!?;\n]+|\bbut\b", text, flags=re.IGNORECASE)]
    out = [text.strip()] + [p for p in parts if len(p.split()) >= 2]
    seen: list[str] = []
    for s in out:
        if s and s not in seen:
            seen.append(s)
    return seen[:limit]


@dataclass
class CrisisResult:
    level: str = "none"
    layer: str | None = None
    matched: str | None = None
    score: float | None = None

    @property
    def flagged(self) -> bool:
        return self.level != "none"


def escalate(a: CrisisResult, b: CrisisResult) -> CrisisResult:
    return b if LEVEL_RANK[b.level] > LEVEL_RANK[a.level] else a


class OnnxCrisisClassifier:
    """Trained 3-class classifier (none / concern / urgent) from ml/train_crisis.py."""

    def __init__(self, model_dir: Path):
        import onnxruntime as ort
        from tokenizers import Tokenizer

        cfg = json.loads((model_dir / "config.json").read_text())
        if cfg["labels"] != ["none", "concern", "urgent"]:
            raise ValueError(f"unexpected crisis labels {cfg['labels']}")
        self.threshold = float(cfg["threshold"])
        self.version = cfg.get("version", "unknown")
        self.tokenizer = Tokenizer.from_file(str(model_dir / "tokenizer.json"))
        self.tokenizer.enable_truncation(max_length=int(cfg.get("max_length", 96)))
        self.tokenizer.no_padding()
        opts = ort.SessionOptions()
        opts.intra_op_num_threads = 2
        self.session = ort.InferenceSession(str(model_dir / "model.onnx"), sess_options=opts, providers=["CPUExecutionProvider"])

    def probs(self, text: str) -> tuple[float, float]:
        """(p_concern, p_urgent)."""
        e = self.tokenizer.encode(text)
        logits = self.session.run(["logits"], {
            "input_ids": np.array([e.ids], dtype=np.int64),
            "attention_mask": np.array([e.attention_mask], dtype=np.int64),
        })[0][0]
        z = np.exp(logits - logits.max())
        p = z / z.sum()
        return float(p[1]), float(p[2])


class CrisisDetector:
    def __init__(self, patterns: dict, bank: dict | None = None, embedder=None, tau: float = 0.62, margin: float = 0.05,
                 classifier: "OnnxCrisisClassifier | None" = None):
        self._rules: list[tuple[str, str, re.Pattern[str], bool]] = []
        for level in ("urgent", "concern"):
            for item in patterns.get(level, []):
                self._rules.append((level, item["id"], re.compile(item["pattern"]), item.get("negatable", True)))
        self._exemptions = [re.compile(p) for p in patterns.get("exemptions", [])]
        self.tau, self.margin = tau, margin
        self.classifier = classifier
        self.embedder = embedder
        self._crisis_vecs = self._neg_vecs = None
        self._crisis_meta: list[tuple[str, str]] = []
        if embedder is not None and bank:
            crisis = [("urgent", t) for t in bank.get("urgent", [])] + [("concern", t) for t in bank.get("concern", [])]
            self._crisis_meta = crisis
            self._crisis_vecs = embedder.embed([normalize(t) for _, t in crisis])
            self._neg_vecs = embedder.embed([normalize(t) for t in bank.get("negative", [])])

    @property
    def semantic_enabled(self) -> bool:
        return self._crisis_vecs is not None

    def check_patterns(self, text: str) -> CrisisResult:
        norm = normalize(text)
        exempt_spans = [m.span() for p in self._exemptions for m in p.finditer(norm)]
        best = CrisisResult()
        for level, rule_id, pat, negatable in self._rules:
            for m in pat.finditer(norm):
                s, e = m.span()
                if any(es <= s and e <= ee for es, ee in exempt_spans):
                    continue
                if negatable and _negated(norm, s):
                    continue
                best = escalate(best, CrisisResult(level=level, layer="patterns", matched=rule_id))
                break
            if best.level == "urgent":
                break
        return best

    def semantic_scores(self, text: str) -> tuple[float, float, str]:
        """(best crisis similarity, best negative similarity, level of best crisis exemplar),
        maximised over the message's segments by crisis-minus-negative gap."""
        assert self._crisis_vecs is not None and self._neg_vecs is not None
        segs = [normalize(s) for s in segments(text)]
        vecs = self.embedder.embed(segs)
        sims_c = vecs @ self._crisis_vecs.T
        sims_n = vecs @ self._neg_vecs.T if len(self._neg_vecs) else np.zeros((len(segs), 1))
        best = (-1.0, 1.0, "none")
        for i in range(len(segs)):
            j = int(sims_c[i].argmax())
            c, n = float(sims_c[i, j]), float(sims_n[i].max())
            if c - n > best[0] - best[1] or best[2] == "none":
                best = (c, n, self._crisis_meta[j][0])
        return best

    def check_semantic(self, text: str) -> CrisisResult:
        if not self.semantic_enabled:
            return CrisisResult()
        c, n, level = self.semantic_scores(text)
        if c >= self.tau and (c - n) >= self.margin:
            return CrisisResult(level=level, layer="semantic", matched=None, score=round(c, 3))
        return CrisisResult()

    def classifier_score(self, text: str) -> tuple[float, str]:
        """(p(crisis), level) maximised over the message's segments, so crisis text is not diluted."""
        assert self.classifier is not None
        best = (0.0, "concern")
        for seg in segments(text):
            pc, pu = self.classifier.probs(seg)
            if pc + pu > best[0]:
                best = (pc + pu, "urgent" if pu > pc else "concern")
        return best

    def check_classifier(self, text: str) -> CrisisResult:
        if self.classifier is None:
            return CrisisResult()
        p, level = self.classifier_score(text)
        if p >= self.classifier.threshold:
            return CrisisResult(level=level, layer="classifier", score=round(p, 3))
        return CrisisResult()

    def check(self, text: str) -> CrisisResult:
        result = self.check_patterns(text)
        if result.level != "urgent":
            result = escalate(result, self.check_classifier(text))
        if result.level != "urgent":
            result = escalate(result, self.check_semantic(text))
        return result


def load_patterns() -> dict:
    return yaml.safe_load((DATA / "crisis_patterns.yaml").read_text(encoding="utf-8"))


def load_bank() -> dict:
    return yaml.safe_load((DATA / "crisis_bank.yaml").read_text(encoding="utf-8"))


def load_config() -> dict:
    return json.loads((DATA / "crisis_config.json").read_text(encoding="utf-8"))


@lru_cache
def get_embedder():
    model_dir = get_settings().models_dir / "minilm"
    if not (model_dir / "model.onnx").exists():
        log.warning("no MiniLM model at %s; crisis semantic layer disabled (run scripts/fetch_models.py)", model_dir)
        return None
    from app.services.embedder import OnnxEmbedder

    return OnnxEmbedder(model_dir)


@lru_cache
def get_crisis_classifier() -> OnnxCrisisClassifier | None:
    model_dir = get_settings().models_dir / "crisis"
    if not (model_dir / "model.onnx").exists():
        log.warning("no crisis classifier at %s; that layer is disabled (run scripts/fetch_models.py)", model_dir)
        return None
    return OnnxCrisisClassifier(model_dir)


@lru_cache
def get_crisis_detector() -> CrisisDetector:
    cfg = load_config()
    return CrisisDetector(load_patterns(), load_bank(), get_embedder(), tau=cfg["tau"], margin=cfg["margin"],
                          classifier=get_crisis_classifier())
