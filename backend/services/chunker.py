"""Character-based text chunking with overlap."""
from __future__ import annotations
from typing import Any


def chunk_text(text: str, chunk_size: int = 800, overlap: int = 100) -> list[str]:
    """Split text into overlapping chunks, preferring paragraph/sentence boundaries."""
    clean = "\n".join(line.strip() for line in (text or "").splitlines()).strip()
    if not clean:
        return []
    if chunk_size <= 0 or overlap < 0 or overlap >= chunk_size:
        raise ValueError("chunk_size must be positive and overlap must be smaller than chunk_size")
    chunks: list[str] = []
    start = 0
    while start < len(clean):
        end = min(start + chunk_size, len(clean))
        if end < len(clean):
            boundary = max(clean.rfind("\n", start, end), clean.rfind(". ", start, end), clean.rfind(" ", start, end))
            if boundary > start + int(chunk_size * 0.6):
                end = boundary + (1 if clean[boundary:boundary + 1] == "\n" else 0)
        piece = clean[start:end].strip()
        if piece:
            chunks.append(piece)
        if end >= len(clean):
            break
        start = max(start + 1, end - overlap)
    return chunks


def row_batches(frame: Any, batch_size: int = 20) -> list[str]:
    """Render a DataFrame as readable batches of rows."""
    batches: list[str] = []
    for start in range(0, len(frame), batch_size):
        subset = frame.iloc[start:start + batch_size]
        batches.append(f"Rows {start + 1}-{start + len(subset)}:\n{subset.to_string(index=False)}")
    return batches
