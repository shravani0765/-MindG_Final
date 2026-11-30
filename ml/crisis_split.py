"""Deterministic 70/30 split of the chat-style emotion check-ins (ml/emotion_domain) for crisis work.

'train' rows are crisis-classifier negatives (ml/train_crisis.py); 'val' rows are the chat-style
validation set for threshold selection (ml/calibrate_crisis.py). No third-party imports, so both
the ML venv and the backend venv can use it.
"""

import hashlib


def chat_split(text: str) -> str:
    return "train" if int(hashlib.sha256(text.strip().lower().encode()).hexdigest(), 16) % 10 < 7 else "val"
