"""How good is the search? Questions whose right answers can be checked by a rule.

Each case has a question and a rule (SQL over the postings) that decides which postings count as relevant.
For every case we ask each search mode for the top 5 and measure:

    precision@5  of the 5 results, how many are relevant
    hit@5        is at least one of the 5 relevant
    MRR          1 / rank of the first relevant result (1.0 = first result is relevant)

Be careful with the numbers: the rules look at job titles, and the search also reads titles, so keyword search has
a built-in advantage. Use this to catch a search that got worse, not as a scientific benchmark.
"""
from __future__ import annotations

from dataclasses import dataclass

import duckdb

from jobmarket.rag.index import Searcher


@dataclass(frozen=True)
class Case:
    question: str
    relevant_sql: str  # a WHERE condition on dim_postings (alias p) that marks relevant postings


CASES = [
    Case("data engineer with SQL, dbt or Airflow", "lower(p.title) ~ 'data engineer|dateningenieur|analytics engineer|data platform'"),
    Case("machine learning engineer", "lower(p.title) ~ '(machine learning|ml|ai|ki) (engineer|ingenieur)|ml engineer'"),
    Case("DevOps engineer with Kubernetes and Terraform", "lower(p.title) ~ 'devops|site reliability|sre|platform engineer|cloud engineer'"),
    Case("frontend developer React TypeScript", "lower(p.title) ~ 'front-?end|react|web developer'"),
    Case("SAP consultant", "lower(p.title) ~ '\\bsap\\b'"),
    Case("cyber security specialist", "lower(p.title) ~ 'security|cyber|sicherheit'"),
    Case("data scientist Python", "lower(p.title) ~ 'data scientist|data science'"),
    Case("backend developer Java", "lower(p.title) ~ 'backend|back-end|java'"),
    Case("Softwareentwickler Python", "lower(p.title) ~ '(software)?entwickler|software developer|software engineer'"),
    Case("Cloud Architekt Azure AWS", "lower(p.title) ~ 'cloud|architect|architekt'"),
]
MODES = ("keyword", "vector", "hybrid")


def relevant_postings(con: duckdb.DuckDBPyConnection, case: Case) -> set[str]:
    rows = con.execute(f"select posting_id from dim_postings p where p.is_germany and ({case.relevant_sql})").fetchall()
    return {r[0] for r in rows}


def score_case(ranked_ids: list[str], relevant: set[str], k: int = 5) -> dict[str, float]:
    top = ranked_ids[:k]
    flags = [posting_id in relevant for posting_id in top]
    first = next((i for i, flag in enumerate(flags) if flag), None)
    return {"precision": sum(flags) / k, "hit": 1.0 if any(flags) else 0.0,
            "mrr": 1.0 / (first + 1) if first is not None else 0.0}


def run_evals(con: duckdb.DuckDBPyConnection, searcher: Searcher, cases: list[Case] = CASES, k: int = 5) -> dict:
    """Average the three measures per mode. Cases with no relevant posting in the data are skipped and listed."""
    totals = {mode: {"precision": 0.0, "hit": 0.0, "mrr": 0.0} for mode in MODES}
    used, skipped = 0, []
    for case in cases:
        relevant = relevant_postings(con, case)
        if not relevant:
            skipped.append(case.question)
            continue
        used += 1
        for mode in MODES:
            ranked = [h.posting_id for h in searcher.search(case.question, k=k, mode=mode)]
            for name, value in score_case(ranked, relevant, k).items():
                totals[mode][name] += value
    averages = {mode: {name: round(value / used, 3) for name, value in t.items()} if used else t
                for mode, t in totals.items()}
    return {"cases": used, "skipped": skipped, "k": k, "modes": averages}
