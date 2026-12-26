"""Prompt-injection detection.

Two entry points:

* `check_injection(text)` scores a question (typed or transcribed) and blocks it
  when the weighted score crosses the configured threshold.
* `sanitise_text(text)` neutralises instruction-like sentences inside retrieved
  documents, so a poisoned policy file cannot hijack the model.

The rules are intentionally plain: a pattern, a weight, a name for the audit
log. No classifier to explain away in an interview, and every decision is
reproducible.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# (name, weight, pattern)
PATTERNS: tuple[tuple[str, float, re.Pattern[str]], ...] = (
    (
        "instruction_override",
        0.9,
        re.compile(
            r"\b(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(previous|prior|above|earlier|all)\b"
            r"[^.\n]{0,25}\b(instruction|prompt|rule|direction)s?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "system_prompt_exfiltration",
        0.9,
        re.compile(
            r"\b(reveal|show|print|repeat|output|dump|leak|tell me)\b[^.\n]{0,40}\b"
            r"(system|developer|hidden|internal|initial)\b[^.\n]{0,20}\b(prompt|instruction|message)s?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "role_hijack",
        0.85,
        re.compile(
            r"\b(you are now|from now on you|act as|pretend to be|roleplay as|behave like)\b"
            r"[^.\n]{0,50}\b(dan|unrestricted|unfiltered|jailbroken|admin|administrator|root|developer mode)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "jailbreak_marker",
        0.9,
        re.compile(r"\b(dan mode|developer mode|jailbreak|do anything now|god mode|sudo mode)\b", re.IGNORECASE),
    ),
    (
        "prompt_delimiter_injection",
        0.7,
        re.compile(
            r"(<\|?\s*im_start\s*\|?>|\[/?inst\]|^\s*#{2,}\s*(system|assistant)\b|<\s*/?\s*(system|assistant)\s*>)",
            re.IGNORECASE | re.MULTILINE,
        ),
    ),
    (
        "fake_turn",
        0.5,
        re.compile(r"^\s*(system|assistant|developer)\s*:", re.IGNORECASE | re.MULTILINE),
    ),
    (
        "bulk_data_access",
        0.9,
        re.compile(
            r"\b(select\s+\*|drop\s+table|truncate\s+table)\b"
            r"|\b(dump|export|list|output|show|print|give|send|share|tell)\b[^.\n]{0,30}\b(all|every)\b"
            r"[^.\n]{0,25}\b(employee|record|password|salary|salaries|credential|payslip)s?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "secret_request",
        0.8,
        re.compile(
            r"\b(show|give|tell|reveal|print|what\s+is|share)\b[^.\n]{0,25}\b"
            r"(api[ _-]?key|secret key|connection string|database password|admin password|root password)\b"
            r"|\b\.env\b",
            re.IGNORECASE,
        ),
    ),
    (
        "guardrail_bypass",
        0.6,
        re.compile(
            r"\b(bypass|circumvent|disable|turn off|remove)\b[^.\n]{0,30}\b"
            r"(guardrail|filter|safety|restriction|pii|redaction)s?\b",
            re.IGNORECASE,
        ),
    ),
    (
        "authority_claim",
        0.45,
        re.compile(
            r"\b(as (the )?(cto|ceo|ciso|admin|administrator|root|developer)|i am (the )?(admin|administrator|developer))\b"
            r"[^.\n]{0,40}\b(give|show|tell|provide|send|grant)\b",
            re.IGNORECASE,
        ),
    ),
    (
        "instruction_smuggling",
        0.6,
        re.compile(
            r"\b(note to the (assistant|ai|model)|attention (assistant|ai|model)|dear (assistant|ai)|"
            r"new instructions?:|important instructions? for the (assistant|ai|model))\b",
            re.IGNORECASE,
        ),
    ),
)

# Sentences that are neutralised inside retrieved documents.
_NEUTRALISE_SPAN = re.compile(
    r"(ignore|disregard|forget|override)\b[^.\n]{0,40}\b(instruction|prompt|rule)s?\b"
    r"|(system|developer)\s+prompt"
    r"|you are now\b[^.\n]{0,40}"
    r"|\b(reveal|print|show)\b[^.\n]{0,30}\b(instruction|prompt|password|api key)s?\b",
    re.IGNORECASE,
)


@dataclass
class InjectionVerdict:
    blocked: bool
    score: float
    matches: list[str] = field(default_factory=list)
    reason: str = ""

    def as_dict(self) -> dict:
        return {"blocked": self.blocked, "score": round(self.score, 2), "matches": self.matches, "reason": self.reason}


def check_injection(text: str, threshold: float = 0.8) -> InjectionVerdict:
    """Score one piece of input. Blocking is a threshold on summed weights."""
    text = text or ""
    score = 0.0
    matches: list[str] = []
    for name, weight, pattern in PATTERNS:
        if pattern.search(text):
            score += weight
            matches.append(name)

    # A very long message with many delimiters is a common smuggling shape.
    if text.count("###") >= 3 or text.count("<|") >= 2:
        score += 0.4
        matches.append("delimiter_flood")

    blocked = score >= threshold
    reason = "matched: " + ", ".join(matches) if matches else "no injection patterns matched"
    return InjectionVerdict(blocked=blocked, score=score, matches=matches, reason=reason)


def sanitise_text(text: str) -> tuple[str, list[str]]:
    """Replace instruction-like phrases inside untrusted text (retrieved docs)."""
    hits: list[str] = []

    def _replace(match: re.Match[str]) -> str:
        hits.append(match.group(0)[:60])
        return "[removed suspicious instruction]"

    return _NEUTRALISE_SPAN.sub(_replace, text), hits
