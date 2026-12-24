"""Write a small, public snapshot of the numbers. Counts only: no posting text, titles, companies or links.

    python -m jobmarket.export            # writes public_data/snapshots/<date>.json and public_data/latest.json

The public dashboard (public/app.py) reads only these files, so it can be hosted without the database
and without republishing anyone's job ads.
"""
from __future__ import annotations

import json
import os
from datetime import date
from pathlib import Path

import duckdb

from jobmarket import dashboard_data as dd

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "public_data"
MIN_CELL = 5  # cities and skills with fewer postings are not published


def _frame_rows(frame, columns: list[str]) -> list[dict]:
    return [{c: (v.item() if hasattr(v, "item") else v) for c, v in zip(columns, row, strict=True)}
            for row in frame[columns].itertuples(index=False, name=None)]


def build_snapshot(con: duckdb.DuckDBPyConnection, day: str | None = None) -> dict:
    day = day or date.today().isoformat()
    everyone, tech = dd.Filters(), dd.Filters(tech_only=True)
    snapshot = {
        "date": day,
        "germany_postings": dd.total_postings(con, everyone),
        "tech_postings": dd.total_postings(con, tech),
        "skills_tech": _frame_rows(dd.skill_demand(con, tech, top=30), ["skill", "category", "postings", "share_pct"]),
        "cities_tech": [r for r in _frame_rows(dd.postings_by_city(con, tech, top=20), ["city", "postings"])
                        if r["postings"] >= MIN_CELL and r["city"] != "No city given"],
        "city_missing_tech": int(dd.postings_by_city(con, tech, top=500).query("city == 'No city given'")["postings"].sum()),
        "levels_tech": {},
    }
    levels = con.execute(
        "select seniority, count(*) from dim_postings where is_germany and is_tech_role group by 1 order by 2 desc"
    ).fetchall()
    snapshot["levels_tech"] = {level: n for level, n in levels}
    comparison, counts = dd.level_comparison(con, tech, top=12)
    snapshot["junior_vs_senior"] = {
        "counts": {k: int(v) for k, v in counts.items()},
        "rows": [{"level": r["level"], "skill": r["skill"], "share_pct": r["share_pct"]}
                 for r in _frame_rows(comparison, ["level", "skill", "postings", "share_pct"])
                 if r["postings"] >= MIN_CELL],
    }
    snapshot["skills_tech"] = [r for r in snapshot["skills_tech"] if r["postings"] >= MIN_CELL]
    return snapshot


def write_snapshot(snapshot: dict, out: Path = OUT) -> Path:
    (out / "snapshots").mkdir(parents=True, exist_ok=True)
    text = json.dumps(snapshot, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    path = out / "snapshots" / f"{snapshot['date']}.json"
    path.write_text(text, encoding="utf-8")
    (out / "latest.json").write_text(text, encoding="utf-8")
    return path


def load_snapshots(out: Path = OUT) -> list[dict]:
    files = sorted((out / "snapshots").glob("*.json"))
    return [json.loads(f.read_text(encoding="utf-8")) for f in files]


def main() -> None:
    db = Path(os.environ.get("JOBMARKET_DB", ROOT / "data" / "jobs.duckdb"))
    con = duckdb.connect(str(db), read_only=True)
    path = write_snapshot(build_snapshot(con))
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
