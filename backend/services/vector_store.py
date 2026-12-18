"""Persistent ChromaDB wrapper with isolated collections per session."""
from __future__ import annotations
import hashlib
import logging
from pathlib import Path
from typing import Any
import chromadb

logger = logging.getLogger(__name__)


class VectorStore:
    """Manage document chunks in a persistent Chroma client."""
    def __init__(self, persist_dir: str | Path):
        Path(persist_dir).mkdir(parents=True, exist_ok=True)
        self.client = chromadb.PersistentClient(path=str(persist_dir))

    @staticmethod
    def collection_name(session_id: str) -> str:
        """Return a Chroma-safe deterministic collection name."""
        digest = hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:24]
        return f"session_{digest}"

    def _collection(self, session_id: str):
        return self.client.get_or_create_collection(
            name=self.collection_name(session_id), metadata={"hnsw:space": "cosine"}
        )

    def add(self, session_id: str, ids: list[str], texts: list[str], embeddings: list[list[float]],
            metadatas: list[dict[str, Any]]) -> None:
        """Insert or replace embedded chunks."""
        if not ids:
            return
        self._collection(session_id).upsert(ids=ids, documents=texts, embeddings=embeddings, metadatas=metadatas)

    def search(self, session_id: str, query_embedding: list[float], top_k: int = 5) -> list[dict[str, Any]]:
        """Retrieve nearest chunks and convert cosine distance to similarity."""
        collection = self._collection(session_id)
        if collection.count() == 0:
            return []
        result = collection.query(query_embeddings=[query_embedding], n_results=min(top_k, collection.count()),
                                  include=["documents", "metadatas", "distances"])
        hits: list[dict[str, Any]] = []
        for text, metadata, distance in zip(result["documents"][0], result["metadatas"][0], result["distances"][0]):
            hits.append({"text": text, "metadata": metadata, "similarity": max(-1.0, 1.0 - float(distance))})
        return hits

    def delete_file(self, session_id: str, file_name: str) -> None:
        """Delete all chunks belonging to a file."""
        collection = self._collection(session_id)
        collection.delete(where={"file_name": file_name})

    def delete_session(self, session_id: str) -> None:
        """Delete a session collection if present."""
        name = self.collection_name(session_id)
        try:
            self.client.delete_collection(name)
        except Exception as exc:
            logger.debug("Collection cleanup skipped: %s", exc)
