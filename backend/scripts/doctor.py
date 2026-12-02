"""Check a local MindGuard setup and say exactly what is missing.

Usage: make doctor   (or backend/.venv/bin/python backend/scripts/doctor.py)

Exits 1 if the emotion or crisis model is missing: the app would run on its keyword and pattern
fallbacks, which is fine for poking at the UI but misleading for testing what MindGuard does.
"""

import shutil
import subprocess
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
REPO = BACKEND.parent
MODELS = BACKEND / "app" / "models"

OK, WARN, BAD = "ok  ", "warn", "MISS"


def size_mb(path: Path) -> str:
    total = sum(f.stat().st_size for f in path.rglob("*") if f.is_file()) if path.exists() else 0
    return f"{total / 2**20:.0f} MB"


def run(cmd: list[str]) -> tuple[int, str]:
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
        return r.returncode, (r.stdout or r.stderr).strip().splitlines()[0] if (r.stdout or r.stderr).strip() else ""
    except (OSError, subprocess.TimeoutExpired) as exc:
        return 1, str(exc)


def main() -> int:
    rows: list[tuple[str, str, str]] = []
    required_missing = False

    rows.append((OK if sys.version_info >= (3, 12) else WARN, "Python", sys.version.split()[0]))
    code, out = run(["node", "--version"]) if shutil.which("node") else (1, "not installed")
    rows.append((OK if code == 0 else BAD, "Node", out))
    if shutil.which("gh"):
        code, out = run(["gh", "auth", "status"])
        rows.append((OK if code == 0 else WARN, "GitHub CLI", "signed in" if code == 0 else "not signed in: run `gh auth login`"))
    else:
        rows.append((WARN, "GitHub CLI", "not installed: needed by `make models` (brew install gh)"))

    checks = [
        ("emotion", MODELS / "emotion" / "model.onnx", True, "trained emotion model (release models-v1)"),
        ("crisis", MODELS / "crisis" / "model.onnx", True, "trained crisis classifier (release models-v1)"),
        ("minilm", MODELS / "minilm" / "model.onnx", False, "crisis fallback embedder"),
        ("whisper", MODELS / "whisper" / "model.bin", False, "speech to text for voice check-ins"),
        ("tts", MODELS / "tts" / "Kokoro-82M-v1.0-ONNX" / "onnx" / "model_quantized.onnx", False, "spoken replies (Read aloud)"),
    ]
    for name, path, required, what in checks:
        present = path.exists()
        if required and not present:
            required_missing = True
        status = OK if present else (BAD if required else WARN)
        rows.append((status, f"model: {name}", f"{size_mb(path.parent)}" if present else f"missing ({what})"))

    for name, path in (("frontend deps", REPO / "frontend" / "node_modules"), ("e2e deps", REPO / "e2e" / "node_modules"),
                       ("backend venv", BACKEND / ".venv")):
        rows.append((OK if path.exists() else WARN, name, "present" if path.exists() else "missing: run `make setup`"))

    width = max(len(r[1]) for r in rows)
    for status, name, detail in rows:
        print(f"[{status}] {name.ljust(width)}  {detail}")
    if required_missing:
        print("\nThe app will run on keyword and pattern fallbacks. Fix: `gh auth login`, then `make models`.")
        return 1
    print("\nAll required models are present.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
