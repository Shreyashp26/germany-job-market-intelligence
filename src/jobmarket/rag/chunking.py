"""Cut text into overlapping passages of about `size` words.

Why: a search over whole postings (600 words on average) blurs many topics together; short passages
match a question more precisely, and the answer can point at the exact passage.
"""
from __future__ import annotations


def chunk_text(text: str, size: int = 150, overlap: int = 25, max_chunks: int = 8) -> list[str]:
    if size <= overlap:
        raise ValueError("size must be larger than overlap")
    words = (text or "").split()
    if not words:
        return []
    step = size - overlap
    chunks = []
    for start in range(0, len(words), step):
        chunks.append(" ".join(words[start:start + size]))
        if start + size >= len(words) or len(chunks) >= max_chunks:
            break
    return chunks
