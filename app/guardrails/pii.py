"""PII detection and redaction.

Applied twice: to tool output before it reaches the model, and to the final
answer before it reaches the employee (typed or spoken). Redaction is
pattern-based and deliberately conservative - employee IDs, dates and amounts
are not personal data and stay readable.

Card numbers are only redacted when they pass the Luhn check, which keeps
random long numbers (order IDs, account references) intact.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}\b")
_AADHAAR = re.compile(r"(?<!\d)\d{4}\s?\d{4}\s?\d{4}(?!\d)")
_PAN = re.compile(r"\b[A-Z]{5}\d{4}[A-Z]\b")
_IFSC = re.compile(r"\b[A-Z]{4}0[A-Z0-9]{6}\b")
_PHONE = re.compile(r"(?<![\d+])(?:\+91[\s\-]?|0)?[6-9]\d{4}[\s\-]?\d{5}(?!\d)")
_CARD_CANDIDATE = re.compile(r"(?<!\d)(?:\d[ \-]?){13,19}(?!\d)")

_LABELS = {
    "email": "[EMAIL_REDACTED]",
    "aadhaar": "[AADHAAR_REDACTED]",
    "pan": "[PAN_REDACTED]",
    "ifsc": "[IFSC_REDACTED]",
    "phone": "[PHONE_REDACTED]",
    "card": "[CARD_REDACTED]",
}


@dataclass
class Redaction:
    text: str
    findings: dict[str, int] = field(default_factory=dict)

    @property
    def total(self) -> int:
        return sum(self.findings.values())

    def as_dict(self) -> dict:
        return {"findings": self.findings, "total": self.total}


def luhn_valid(number: str) -> bool:
    digits = [int(c) for c in number if c.isdigit()]
    if len(digits) < 13:
        return False
    checksum = 0
    for index, digit in enumerate(reversed(digits)):
        if index % 2 == 1:
            digit *= 2
            if digit > 9:
                digit -= 9
        checksum += digit
    return checksum % 10 == 0


def redact(text: str) -> Redaction:
    """Replace personal data with typed placeholders and report the counts."""
    if not text:
        return Redaction(text or "", {})

    findings: dict[str, int] = {}

    def _sub(kind: str, pattern: re.Pattern[str], value: str) -> str:
        def _replace(match: re.Match[str]) -> str:
            findings[kind] = findings.get(kind, 0) + 1
            return _LABELS[kind]

        return pattern.sub(_replace, value)

    result = _sub("email", _EMAIL, text)

    # Cards go first: a 16-digit card would otherwise be clipped by the
    # 12-digit Aadhaar pattern that sits inside it.
    def _card_replace(match: re.Match[str]) -> str:
        if not luhn_valid(match.group(0)):
            return match.group(0)
        findings["card"] = findings.get("card", 0) + 1
        return _LABELS["card"]

    result = _CARD_CANDIDATE.sub(_card_replace, result)
    result = _sub("aadhaar", _AADHAAR, result)
    result = _sub("pan", _PAN, result)
    result = _sub("ifsc", _IFSC, result)
    result = _sub("phone", _PHONE, result)
    return Redaction(result, findings)


def redact_value(value, findings: dict[str, int]) -> object:
    """Recursively redact strings inside JSON-like tool output."""
    if isinstance(value, str):
        result = redact(value)
        for kind, count in result.findings.items():
            findings[kind] = findings.get(kind, 0) + count
        return result.text
    if isinstance(value, list):
        return [redact_value(item, findings) for item in value]
    if isinstance(value, dict):
        return {key: redact_value(item, findings) for key, item in value.items()}
    return value
