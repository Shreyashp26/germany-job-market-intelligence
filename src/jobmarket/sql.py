"""Run every query in a .sql file against the DuckDB database and print the results.

    python -m jobmarket.sql sql/01_explore.sql
"""
from __future__ import annotations

import argparse
from pathlib import Path

import duckdb


def split_queries(text: str) -> list[str]:
    """Split a file on semicolons; ignore blocks that hold only comments."""
    queries = []
    for block in text.split(";"):
        code = "\n".join(
            line for line in block.splitlines() if line.strip() and not line.strip().startswith("--")
        )
        if code:
            queries.append(block.strip())
    return queries


def run_file(path: Path, db_path: Path) -> None:
    con = duckdb.connect(str(db_path), read_only=True)
    try:
        for query in split_queries(Path(path).read_text(encoding="utf-8")):
            print(query)
            result = con.execute(query)
            print("->", [d[0] for d in result.description])
            for row in result.fetchall():
                print("  ", row)
            print()
    finally:
        con.close()


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Run a .sql file on the job database.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--db", type=Path, default=Path("data/jobs.duckdb"))
    args = parser.parse_args(argv)
    run_file(args.file, args.db)


if __name__ == "__main__":
    main()
