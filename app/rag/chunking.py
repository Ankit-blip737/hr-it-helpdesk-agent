"""Turn policy markdown files into citable chunks.

Each policy file starts with a small front-matter block that carries the
document ID used in citations. Chunks never cross a section boundary, so every
chunk can be cited as `<DOC-ID> §<section>` and the section text is exactly what
the model was shown.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

FRONT_MATTER_RE = re.compile(r"\A---\s*\n(?P<body>.*?)\n---\s*\n", re.DOTALL)
SECTION_RE = re.compile(r"^##\s+(?P<title>.+)$", re.MULTILINE)
MAX_CHARS = 1100
OVERLAP_CHARS = 150


@dataclass
class Chunk:
    id: str
    text: str
    metadata: dict = field(default_factory=dict)

    @property
    def doc_id(self) -> str:
        return self.metadata["doc_id"]

    @property
    def section(self) -> str:
        return self.metadata["section"]


@dataclass
class PolicyDocument:
    doc_id: str
    title: str
    path: str
    meta: dict
    body: str


def _parse_front_matter(raw: str) -> tuple[dict, str]:
    match = FRONT_MATTER_RE.match(raw)
    if not match:
        return {}, raw
    meta: dict[str, str] = {}
    for line in match.group("body").splitlines():
        if ":" not in line:
            continue
        key, value = line.split(":", 1)
        meta[key.strip()] = value.strip().strip('"')
    return meta, raw[match.end():]


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "section"


def _split_long(text: str) -> list[str]:
    """Split one section into overlapping windows on paragraph boundaries."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if p.strip()]
    windows: list[str] = []
    current = ""
    for paragraph in paragraphs:
        if len(current) + len(paragraph) + 2 <= MAX_CHARS:
            current = f"{current}\n\n{paragraph}".strip()
            continue
        if current:
            windows.append(current)
        current = paragraph[-MAX_CHARS:]
    if current:
        windows.append(current)
    if not windows:
        return []
    # add a little overlap so a sentence split across windows is still findable
    overlapped = [windows[0]]
    for previous, window in zip(windows, windows[1:]):
        tail = previous[-OVERLAP_CHARS:]
        overlapped.append(f"{tail}\n\n{window}".strip())
    return overlapped


def chunk_document(document: PolicyDocument) -> list[Chunk]:
    sections: list[tuple[str, str]] = []
    matches = list(SECTION_RE.finditer(document.body))
    if not matches:
        sections.append(("Overview", document.body.strip()))
    else:
        for index, match in enumerate(matches):
            start = match.end()
            end = matches[index + 1].start() if index + 1 < len(matches) else len(document.body)
            sections.append((match.group("title").strip(), document.body[start:end].strip()))

    chunks: list[Chunk] = []
    for section_title, section_text in sections:
        if not section_text:
            continue
        for index, window in enumerate(_split_long(section_text)):
            digest = hashlib.sha1(f"{document.doc_id}|{section_title}|{index}".encode()).hexdigest()[:10]
            chunks.append(
                Chunk(
                    id=f"{document.doc_id}-{_slug(section_title)}-{index}-{digest}",
                    text=window,
                    metadata={
                        "doc_id": document.doc_id,
                        "doc_title": document.title,
                        "section": section_title,
                        "path": document.path,
                        "chunk_index": index,
                        "owner": document.meta.get("owner", ""),
                        "effective": document.meta.get("effective", ""),
                        "version": document.meta.get("version", ""),
                    },
                )
            )
    return chunks


def load_policies(policy_dir: str | Path) -> tuple[list[PolicyDocument], list[Chunk]]:
    documents: list[PolicyDocument] = []
    chunks: list[Chunk] = []
    for path in sorted(Path(policy_dir).glob("*.md")):
        raw = path.read_text(encoding="utf-8")
        meta, body = _parse_front_matter(raw)
        doc_id = meta.get("doc_id") or path.stem.upper()
        document = PolicyDocument(
            doc_id=doc_id,
            title=meta.get("title", path.stem.replace("_", " ").title()),
            path=str(path),
            meta=meta,
            body=body,
        )
        documents.append(document)
        chunks.extend(chunk_document(document))
    return documents, chunks
