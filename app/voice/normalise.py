"""Small text fixes between speech recognition and the agent.

Speech models write employee IDs phonetically: "E102" comes back as "he 100 and
2" or "e one oh two". Without a repair step the record lookup never fires, so
the transcript is normalised before it reaches the guardrails and the agent.

Two other jobs live here: stripping citations and markdown from the text that
is spoken aloud (nobody wants to hear "bracket H R dash L E A V E dash zero
one"), and collapsing whitespace.
"""

from __future__ import annotations

import re

_DIGIT_WORDS = {
    "zero": "0", "oh": "0", "o": "0",
    "one": "1", "won": "1",
    "two": "2", "to": "2", "too": "2",
    "three": "3", "tree": "3",
    "four": "4", "for": "4",
    "five": "5",
    "six": "6",
    "seven": "7",
    "eight": "8", "ate": "8",
    "nine": "9",
}

_E_PREFIX = re.compile(r"\b(?:e|ee|he|we|the e)\s+(\d{3})\b", re.IGNORECASE)
_HUNDRED_AND = re.compile(r"\b([1-9]00)\s+(?:and|n)\s+(\d)\b", re.IGNORECASE)
_CITATION = re.compile(r"\[[A-Z]{2,6}-[A-Z0-9-]+\s*(?:§[^\]]*)?\]")
_SOURCE_LINE = re.compile(r"^\s*source:.*$", re.IGNORECASE | re.MULTILINE)


def _spoken_digits(text: str) -> str:
    """Turn runs of spoken digits ("one oh two") into a number ("102").

    Only runs of two or more digit words are collapsed: a lone "for" or "to" is
    almost always the English word, not a digit.
    """
    tokens = text.split()
    output: list[str] = []
    run: list[tuple[str, str]] = []
    for token in tokens:
        cleaned = token.strip(".,!?").lower()
        if cleaned in _DIGIT_WORDS:
            run.append((_DIGIT_WORDS[cleaned], token))
            continue
        output.extend(_flush(run))
        run = []
        output.append(token)
    output.extend(_flush(run))
    return " ".join(output)


def _flush(run: list[tuple[str, str]]) -> list[str]:
    if not run:
        return []
    if len(run) == 1:
        return [run[0][1]]
    return ["".join(digit for digit, _ in run)]


def normalise_transcript(text: str) -> str:
    text = (text or "").strip()
    if not text:
        return ""
    def _hundred(match: re.Match[str]) -> str:
        return str(int(match.group(1)) + int(match.group(2)))

    # "one hundred and two" arrives as "100 and 2"; fix that before the E-prefix
    text = _HUNDRED_AND.sub(_hundred, text)
    text = _spoken_digits(text)
    text = _E_PREFIX.sub(lambda match: f"E{match.group(1)}", text)
    # "E102" spoken as "e one zero two" is already fixed above; catch "E 102" too.
    text = re.sub(r"\bE\s+(\d{3})\b", r"E\1", text)
    return re.sub(r"\s{2,}", " ", text).strip()


def for_speech(answer: str) -> str:
    """Clean an answer so it reads well when spoken."""
    text = _CITATION.sub("", answer or "")
    text = _SOURCE_LINE.sub("", text)
    text = text.replace("§", "section ").replace("*", "").replace("`", "")
    text = re.sub(r"^\s*[-•]\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s{2,}", " ", text)
    return text.strip()
