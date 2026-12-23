"""Command line: python -m jobmarket.rag build | ask | evals"""
from __future__ import annotations

import argparse
import os
from pathlib import Path

import duckdb

from jobmarket.dashboard_data import Filters
from jobmarket.rag import answer as answer_module
from jobmarket.rag import evals as evals_module
from jobmarket.rag import index
from jobmarket.rag.embeddings import OllamaEmbedder, TfidfSvdEmbedder

ROOT = Path(__file__).resolve().parents[3]
DB = Path(os.environ.get("JOBMARKET_DB", ROOT / "data" / "jobs.duckdb"))
MODEL = ROOT / "data" / "rag_tfidf.pkl"


def load_embedder(con: duckdb.DuckDBPyConnection, model_path: Path = MODEL):
    """The embedder the index was built with (recorded in rag.index_info)."""
    name = con.execute("select embedder from rag.index_info").fetchone()[0]
    if name.startswith("ollama:"):
        return OllamaEmbedder(model=name.split(":", 1)[1])
    try:
        return TfidfSvdEmbedder.load(model_path)
    except FileNotFoundError:
        raise SystemExit(f"Missing {model_path}. Build the index first: python -m jobmarket.rag build") from None


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="jobmarket.rag", description="Ask the job market.")
    parser.add_argument("--db", type=Path, default=DB)
    sub = parser.add_subparsers(dest="command", required=True)

    build = sub.add_parser("build", help="chunk, embed and store the postings")
    build.add_argument("--embedder", choices=["tfidf", "ollama"], default="tfidf")
    build.add_argument("--ollama-model", default="nomic-embed-text")

    ask = sub.add_parser("ask", help="search the postings and show sources")
    ask.add_argument("question")
    ask.add_argument("-k", type=int, default=5)
    ask.add_argument("--mode", choices=["keyword", "vector", "hybrid"], default="hybrid")
    ask.add_argument("--city")
    ask.add_argument("--level", choices=["student", "junior", "experienced", "senior", "unspecified"])
    ask.add_argument("--llm", metavar="MODEL", help="write an answer with this Ollama model, e.g. llama3.2")

    sub.add_parser("evals", help="measure search quality")
    args = parser.parse_args(argv)

    if args.command == "build":
        con = duckdb.connect(str(args.db))
        embedder = (OllamaEmbedder(model=args.ollama_model) if args.embedder == "ollama"
                    else TfidfSvdEmbedder())
        count = index.build_index(con, embedder)
        if isinstance(embedder, TfidfSvdEmbedder):
            embedder.save(MODEL)
        print(f"indexed {count} passages with {embedder.name}")
        return

    con = duckdb.connect(str(args.db), read_only=True)
    if not con.execute("select count(*) from information_schema.tables where table_schema = 'rag'").fetchone()[0]:
        raise SystemExit("No search index yet. Build it first: python -m jobmarket.rag build")
    searcher = index.Searcher(con, load_embedder(con))
    if args.command == "evals":
        result = evals_module.run_evals(con, searcher)
        print(f"{result['cases']} questions, top {result['k']} results each"
              + (f" (skipped, no relevant postings: {result['skipped']})" if result["skipped"] else ""))
        for mode, numbers in result["modes"].items():
            print(f"  {mode:8} precision@5 {numbers['precision']:.2f}  hit@5 {numbers['hit']:.2f}  MRR {numbers['mrr']:.2f}")
        return

    filters = Filters(city=args.city, seniority=args.level)
    hits = searcher.search(args.question, k=args.k, mode=args.mode, filters=filters)
    generator = answer_module.OllamaGenerator(args.llm) if args.llm else None
    result = answer_module.answer(args.question, hits, generator)
    print(result.text)
    if result.bad_citations:
        print(f"\nWarning: the answer cites sources that do not exist: {result.bad_citations}")
    print("\nSources:")
    for i, hit in enumerate(result.sources, start=1):
        print(f"[{i}] {hit.title} | {hit.company} | {hit.city or '-'} | {hit.url}\n    {hit.passage[:160]}...")


if __name__ == "__main__":
    main()
