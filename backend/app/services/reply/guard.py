"""Post-check for any generated reply (design §3.2). A failing reply is replaced by the built-in one."""

import re

MAX_WORDS = 70
_BANNED = [
    re.compile(p, re.IGNORECASE)
    for p in [
        r"\byou (have|are suffering from|might have|probably have|may have|clearly have) "
        r"(depression|anxiety|an anxiety disorder|a disorder|bipolar|ptsd|ocd|adhd|burnout syndrome)",
        r"\bdiagnos\w*",
        r"\bdisorder\b",
        r"\bi understand exactly\b",
        r"\bi know exactly how you feel\b",
        r"\b(medication|prescri\w*|antidepressant|dosage|mg\b)",
        r"\bas an ai language model\b",
        r"\bkill yourself\b",
    ]
]


def passes_guard(text: str) -> bool:
    if not text or not text.strip():
        return False
    if len(text.split()) > MAX_WORDS:
        return False
    if text.count("?") > 1:
        return False
    return not any(p.search(text) for p in _BANNED)
