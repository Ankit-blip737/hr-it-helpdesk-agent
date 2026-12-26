"""Citation extraction and validation.

A policy answer is only trustworthy if it points at the document it came from,
so the output guardrail checks three things: the answer cites something, every
cited document ID exists in the index, and the answer is not citing a section
that does not exist.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

CITATION_RE = re.compile(
    r"\[(?P<doc>[A-Z]{2,6}-[A-Z0-9]{2,10}-[0-9]{2})(?:\s*(?:§|#|\|)\s*(?P<section>[^\]]{1,80}))?\]"
)


@dataclass
class Citation:
    doc_id: str
    section: str = ""

    def label(self) -> str:
        return f"{self.doc_id} §{self.section}" if self.section else self.doc_id


@dataclass
class CitationReport:
    valid: list[Citation] = field(default_factory=list)
    unknown: list[Citation] = field(default_factory=list)
    missing: bool = False

    @property
    def ok(self) -> bool:
        return bool(self.valid) and not self.unknown


def extract_citations(text: str) -> list[Citation]:
    seen: set[tuple[str, str]] = set()
    citations: list[Citation] = []
    for match in CITATION_RE.finditer(text or ""):
        doc_id = match.group("doc")
        section = (match.group("section") or "").strip()
        key = (doc_id, section)
        if key in seen:
            continue
        seen.add(key)
        citations.append(Citation(doc_id=doc_id, section=section))
    return citations


def validate_citations(answer: str, known_doc_ids: set[str]) -> CitationReport:
    """Split citations into known and unknown; flag answers with none."""
    report = CitationReport()
    for citation in extract_citations(answer):
        if citation.doc_id in known_doc_ids:
            report.valid.append(citation)
        else:
            report.unknown.append(citation)
    report.missing = not report.valid
    return report


def strip_unknown_citations(answer: str, known_doc_ids: set[str]) -> str:
    """Remove citations that point at documents we do not have."""

    def _replace(match: re.Match[str]) -> str:
        return match.group(0) if match.group("doc") in known_doc_ids else ""

    return re.sub(r"\s{2,}", " ", CITATION_RE.sub(_replace, answer)).strip()
