"""Chroma-backed vector store for the policy documents.

Embeddings run locally by default (all-MiniLM-L6-v2 through Chroma's ONNX
embedding function), so indexing and retrieval work without an API key. Set
`EMBEDDING_PROVIDER=openai` to use text-embedding-3-small instead; re-ingest
after changing providers, because the vectors are not comparable across models.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

import chromadb
from chromadb.utils import embedding_functions

from app.config import Settings
from app.rag.chunking import Chunk, load_policies

log = logging.getLogger(__name__)


@dataclass
class RetrievedChunk:
    doc_id: str
    doc_title: str
    section: str
    path: str
    text: str
    score: float
    distance: float

    def as_dict(self) -> dict:
        return {
            "doc_id": self.doc_id,
            "doc_title": self.doc_title,
            "section": self.section,
            "path": self.path,
            "score": round(self.score, 3),
        }

    def citation(self) -> str:
        return f"[{self.doc_id} \u00a7{self.section}]"


def _embedding_function(settings: Settings):
    if settings.embedding_provider == "openai":
        return embedding_functions.OpenAIEmbeddingFunction(
            api_key=settings.llm_api_key,
            model_name=settings.embedding_model,
        )
    return embedding_functions.DefaultEmbeddingFunction()


class PolicyStore:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = chromadb.PersistentClient(path=settings.chroma_dir)
        self._collection = self._client.get_or_create_collection(
            name=settings.collection_name,
            embedding_function=_embedding_function(settings),
            metadata={"hnsw:space": "cosine"},
        )

    # -- writing ------------------------------------------------------------
    def ingest(self, reset: bool = True) -> dict:
        documents, chunks = load_policies(self._settings.policy_dir)
        if not chunks:
            raise RuntimeError(f"no policy documents found in {self._settings.policy_dir}")

        if reset:
            try:
                self._client.delete_collection(self._settings.collection_name)
            except Exception:  # noqa: BLE001 - first run has nothing to delete
                pass
            self._collection = self._client.create_collection(
                name=self._settings.collection_name,
                embedding_function=_embedding_function(self._settings),
                metadata={"hnsw:space": "cosine"},
            )

        batch_size = 64
        for start in range(0, len(chunks), batch_size):
            batch = chunks[start : start + batch_size]
            self._collection.add(
                ids=[chunk.id for chunk in batch],
                documents=[chunk.text for chunk in batch],
                metadatas=[chunk.metadata for chunk in batch],
            )
        log.info("indexed %s chunks from %s documents", len(chunks), len(documents))
        return {
            "documents": len(documents),
            "chunks": len(chunks),
            "collection": self._settings.collection_name,
            "embedding_provider": self._settings.embedding_provider,
        }

    # -- reading ------------------------------------------------------------
    def count(self) -> int:
        return self._collection.count()

    def search(self, query: str, k: int | None = None, min_relevance: float | None = None) -> list[RetrievedChunk]:
        if self.count() == 0:
            return []
        k = k or self._settings.top_k
        threshold = self._settings.min_relevance if min_relevance is None else min_relevance
        result = self._collection.query(
            query_texts=[query],
            n_results=min(k, self.count()),
            include=["documents", "metadatas", "distances"],
        )
        documents = result.get("documents") or [[]]
        metadatas = result.get("metadatas") or [[]]
        distances = result.get("distances") or [[]]

        chunks: list[RetrievedChunk] = []
        for text, metadata, distance in zip(documents[0], metadatas[0], distances[0]):
            score = 1.0 - float(distance)
            if score < threshold:
                continue
            chunks.append(
                RetrievedChunk(
                    doc_id=metadata.get("doc_id", ""),
                    doc_title=metadata.get("doc_title", ""),
                    section=metadata.get("section", ""),
                    path=metadata.get("path", ""),
                    text=text,
                    score=score,
                    distance=float(distance),
                )
            )
        return chunks

    def documents(self) -> list[dict]:
        """Index summary for /api/policies and the README."""
        if self.count() == 0:
            return []
        payload = self._collection.get(include=["metadatas"])
        grouped: dict[str, dict] = {}
        for metadata in payload.get("metadatas") or []:
            doc_id = metadata.get("doc_id", "")
            entry = grouped.setdefault(
                doc_id,
                {"doc_id": doc_id, "title": metadata.get("doc_title", ""), "sections": [], "chunks": 0},
            )
            entry["chunks"] += 1
            section = metadata.get("section", "")
            if section and section not in entry["sections"]:
                entry["sections"].append(section)
        return sorted(grouped.values(), key=lambda item: item["doc_id"])
