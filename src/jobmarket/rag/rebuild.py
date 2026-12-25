"""Rebuild the search index from the current database, keeping whichever embedder it was built with."""
from __future__ import annotations

from pathlib import Path

import duckdb

from jobmarket.rag import index
from jobmarket.rag.embeddings import OllamaEmbedder, TfidfSvdEmbedder

DEFAULT_MODEL = Path(__file__).resolve().parents[3] / "data" / "rag_tfidf.pkl"


def rebuild(db_path: Path, model_path: Path = DEFAULT_MODEL) -> int:
    """Re-chunk and re-embed all German postings. Returns the number of passages.

    If an index already exists, it is rebuilt with the same embedder (so a neural Ollama index stays neural).
    Needs the `rag` extra (scikit-learn) for the default TF-IDF embedder.
    """
    con = duckdb.connect(str(db_path))
    try:
        previous = None
        if con.execute("select count(*) from information_schema.tables where table_schema = 'rag' "
                       "and table_name = 'index_info'").fetchone()[0]:
            previous = con.execute("select embedder from rag.index_info").fetchone()[0]
        if previous and previous.startswith("ollama:"):
            embedder = OllamaEmbedder(model=previous.split(":", 1)[1])
        else:
            embedder = TfidfSvdEmbedder()
        count = index.build_index(con, embedder)
    finally:
        con.close()
    if isinstance(embedder, TfidfSvdEmbedder):
        embedder.save(model_path)
    return count
