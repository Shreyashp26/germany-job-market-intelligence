"""Store passages and their vectors in DuckDB, and search them three ways.

    keyword  BM25: finds passages that contain the question's words (good for exact terms like "dbt")
    vector   cosine similarity between vectors (good for related wording: "pipelines" ~ "ETL")
    hybrid   both rankings merged with reciprocal rank fusion (the default, usually the best)

The vectors live in a DuckDB column (FLOAT[]) and the vector search is one SQL query with
list_cosine_similarity. At about 10,000 passages that is instant. A dedicated vector database
(Chroma, pgvector, Qdrant) adds approximate indexes so it also works at millions of passages.
"""
from __future__ import annotations

import math
import re
from collections import Counter
from dataclasses import dataclass
from datetime import UTC, datetime

import duckdb

from jobmarket.dashboard_data import Filters
from jobmarket.rag.chunking import chunk_text

TOKEN = re.compile(r"[a-zäöüß0-9][a-zäöüß0-9+#.]*", re.IGNORECASE)


def tokenize(text: str) -> list[str]:
    return [t.rstrip(".").lower() for t in TOKEN.findall(text or "") if t.rstrip(".")]


@dataclass
class Hit:
    posting_id: str
    title: str
    company: str
    city: str | None
    url: str
    passage: str
    score: float


def build_index(con: duckdb.DuckDBPyConnection, embedder, size: int = 150, overlap: int = 25) -> int:
    """(Re)build rag.chunks from the German postings. Returns the number of passages."""
    import pandas as pd

    postings = con.execute(
        "select posting_id, title, company, coalesce(city, '') as city, description_text "
        "from dim_postings where is_germany order by posting_id"
    ).fetchall()
    records = []
    for posting_id, title, company, city, description in postings:
        for number, chunk in enumerate(chunk_text(description, size, overlap)):
            header = f"{title}. {company}. {city}." if city else f"{title}. {company}."
            records.append((f"{posting_id}#{number}", posting_id, number, chunk, f"{header} {chunk}"))
    if not records:
        raise RuntimeError("No German postings with text to index. Run the pipeline first.")

    texts = [r[4] for r in records]
    embedder.fit(texts)
    vectors = embedder.embed(texts)

    frame = pd.DataFrame(records, columns=["chunk_id", "posting_id", "chunk_no", "text", "search_text"])
    frame["embedding"] = vectors
    con.execute("create schema if not exists rag")
    con.register("chunk_frame", frame)
    con.execute("create or replace table rag.chunks as "
                "select chunk_id, posting_id, chunk_no, text, search_text, embedding::FLOAT[] as embedding "
                "from chunk_frame")
    con.unregister("chunk_frame")
    con.execute("create or replace table rag.index_info as "
                "select ? as embedder, ? as dimensions, ? as built_at, ? as passages",
                [embedder.name, len(vectors[0]), datetime.now(UTC).isoformat(timespec="seconds"), len(records)])
    return len(records)


class Searcher:
    """Loads the passages once, then answers many searches."""

    def __init__(self, con: duckdb.DuckDBPyConnection, embedder, k1: float = 1.5, b: float = 0.75):
        self.con, self.embedder, self.k1, self.b = con, embedder, k1, b
        rows = con.execute("select chunk_id, posting_id, text, search_text from rag.chunks order by chunk_id").fetchall()
        self.chunk_ids = [r[0] for r in rows]
        self.posting_of = {r[0]: r[1] for r in rows}
        self.text_of = {r[0]: r[2] for r in rows}
        self._tokens = [Counter(tokenize(r[3])) for r in rows]
        self._lengths = [sum(c.values()) for c in self._tokens]
        self._avg_length = sum(self._lengths) / max(1, len(self._lengths))
        document_frequency = Counter()
        for counter in self._tokens:
            document_frequency.update(counter.keys())
        n = len(rows)
        self._idf = {t: math.log(1 + (n - df + 0.5) / (df + 0.5)) for t, df in document_frequency.items()}

    # --- the three searches, each returns chunk ids best first -----------------------------------

    def keyword_ranking(self, query: str, allowed: set[str] | None, pool: int) -> list[str]:
        terms = [t for t in tokenize(query) if t in self._idf]
        scored = []
        for index, counter in enumerate(self._tokens):
            chunk_id = self.chunk_ids[index]
            if allowed is not None and self.posting_of[chunk_id] not in allowed:
                continue
            score = 0.0
            for term in terms:
                frequency = counter.get(term, 0)
                if frequency:
                    norm = 1 - self.b + self.b * self._lengths[index] / self._avg_length
                    score += self._idf[term] * frequency * (self.k1 + 1) / (frequency + self.k1 * norm)
            if score > 0:
                scored.append((score, chunk_id))
        scored.sort(key=lambda pair: (-pair[0], pair[1]))
        return [chunk_id for _, chunk_id in scored[:pool]]

    def vector_ranking(self, query: str, allowed: set[str] | None, pool: int) -> list[str]:
        """Closest passages. Filters are applied INSIDE the query: filtering after taking the closest
        passages in all of Germany would leave a small city with no results at all."""
        vector = self.embedder.embed([query])[0]
        if allowed is None:
            rows = self.con.execute(
                "select chunk_id, list_cosine_similarity(embedding, ?::FLOAT[]) as sim from rag.chunks "
                "order by sim desc, chunk_id limit ?", [vector, pool]).fetchall()
        else:
            rows = self.con.execute(
                "select chunk_id, list_cosine_similarity(embedding, ?::FLOAT[]) as sim from rag.chunks "
                "where list_contains(?::VARCHAR[], posting_id) order by sim desc, chunk_id limit ?",
                [vector, sorted(allowed), pool]).fetchall()
        return [r[0] for r in rows if r[1] is not None]

    def search(self, query: str, k: int = 5, mode: str = "hybrid", filters: Filters | None = None,
               pool: int = 60) -> list[Hit]:
        if mode not in ("keyword", "vector", "hybrid"):
            raise ValueError("mode must be keyword, vector or hybrid")
        allowed = self._allowed_postings(filters)
        if mode == "keyword":
            ranking = self.keyword_ranking(query, allowed, pool)
            scores = {c: 1.0 / (rank + 1) for rank, c in enumerate(ranking)}
        elif mode == "vector":
            ranking = self.vector_ranking(query, allowed, pool)
            scores = {c: 1.0 / (rank + 1) for rank, c in enumerate(ranking)}
        else:
            scores = {}
            for ranking in (self.keyword_ranking(query, allowed, pool), self.vector_ranking(query, allowed, pool)):
                for rank, chunk_id in enumerate(ranking):
                    scores[chunk_id] = scores.get(chunk_id, 0.0) + 1.0 / (60 + rank + 1)  # reciprocal rank fusion
            ranking = sorted(scores, key=lambda c: (-scores[c], c))
        return self._to_hits(ranking, scores, k)

    # --- helpers ---------------------------------------------------------------------------------

    def _allowed_postings(self, filters: Filters | None) -> set[str] | None:
        if filters is None:
            return None
        where, values = filters.where()
        return {r[0] for r in self.con.execute(f"select posting_id from dim_postings p where {where}", values).fetchall()}

    def _to_hits(self, ranking: list[str], scores: dict[str, float], k: int) -> list[Hit]:
        best_chunk: dict[str, str] = {}
        for chunk_id in ranking:  # first (best) chunk per posting wins
            best_chunk.setdefault(self.posting_of[chunk_id], chunk_id)
            if len(best_chunk) >= k:
                break
        if not best_chunk:
            return []
        marks = ",".join("?" for _ in best_chunk)
        meta = {r[0]: r[1:] for r in self.con.execute(
            f"select posting_id, title, company, city, url from dim_postings where posting_id in ({marks})",
            list(best_chunk)).fetchall()}
        return [Hit(posting_id, *meta[posting_id], self.text_of[chunk_id], scores[chunk_id])
                for posting_id, chunk_id in best_chunk.items()]
