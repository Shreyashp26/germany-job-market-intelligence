"""All the questions the dashboard asks the database. No Streamlit in here, so it is easy to test.

Every function takes an open DuckDB connection and the same filters:
    city        one city name, or None for all of Germany
    seniority   "junior", "senior", "unspecified", or None for all
    language    "en", "de", or None for all
    remote_only True to keep only remote postings
    tech_only   True to keep only postings whose title looks like a tech, data or AI role
"""
from __future__ import annotations

import shutil
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path

import duckdb


def db_stamp(path: Path) -> float:
    """Changes whenever the database file (or its write-ahead log) changes."""
    files = [path, path.with_name(path.name + ".wal")]
    return max((f.stat().st_mtime_ns for f in files if f.exists()), default=0)


def open_snapshot(path: Path) -> duckdb.DuckDBPyConnection:
    """Open a read-only connection to a private COPY of the database.

    A DuckDB file that one program has open cannot be written by another. If the dashboard held the real
    file open, the daily pipeline (or `rag build`) would fail while the dashboard is running. Reading a
    copy keeps the real file free. Call this again when `db_stamp` changes to pick up new data.
    """
    folder = Path(tempfile.mkdtemp(prefix="jobmarket-snapshot-"))
    target = folder / path.name
    shutil.copy2(path, target)
    wal = path.with_name(path.name + ".wal")
    if wal.exists():
        shutil.copy2(wal, target.with_name(target.name + ".wal"))
    return duckdb.connect(str(target), read_only=True)


@dataclass(frozen=True)
class Filters:
    city: str | None = None
    seniority: str | None = None
    language: str | None = None
    remote_only: bool = False
    tech_only: bool = False

    def where(self, alias: str = "p") -> tuple[str, list]:
        """SQL condition plus its values. Values are passed separately, never pasted into the text."""
        parts, values = [f"{alias}.is_germany"], []
        for column, value in (("city", self.city), ("seniority", self.seniority),
                              ("language", self.language)):
            if value:
                parts.append(f"{alias}.{column} = ?")
                values.append(value)
        if self.remote_only:
            parts.append(f"{alias}.is_remote")
        if self.tech_only:
            parts.append(f"{alias}.is_tech_role")
        return " and ".join(parts), values


def total_postings(con: duckdb.DuckDBPyConnection, f: Filters) -> int:
    where, values = f.where()
    return con.execute(f"select count(*) from dim_postings p where {where}", values).fetchone()[0]


def skill_demand(con: duckdb.DuckDBPyConnection, f: Filters, top: int = 20):
    """Postings that mention each skill, within the filtered postings."""
    where, values = f.where()
    total = total_postings(con, f)
    frame = con.execute(
        f"""
        select s.skill, s.category, count(distinct s.posting_id) as postings
        from fct_posting_skills s
        join dim_postings p using (posting_id)
        where {where}
        group by s.skill, s.category
        order by postings desc, s.skill
        limit ?
        """,
        [*values, top],
    ).df()
    frame["share_pct"] = (100.0 * frame["postings"] / total).round(1) if total else 0.0
    return frame


def postings_by_city(con: duckdb.DuckDBPyConnection, f: Filters, top: int = 15):
    where, values = f.where()
    return con.execute(
        f"""
        select coalesce(p.city, 'No city given') as city, count(*) as postings
        from dim_postings p where {where}
        group by 1 order by postings desc, 1 limit ?
        """,
        [*values, top],
    ).df()


def language_split(con: duckdb.DuckDBPyConnection, f: Filters):
    where, values = f.where()
    return con.execute(
        f"select p.language, count(*) as postings from dim_postings p where {where} group by 1 order by 2 desc",
        values,
    ).df()


def city_options(con: duckdb.DuckDBPyConnection) -> list[str]:
    rows = con.execute(
        "select city from dim_postings where is_germany and city is not null "
        "group by city order by count(*) desc, city"
    ).fetchall()
    return [r[0] for r in rows]


def sample_postings(con: duckdb.DuckDBPyConnection, f: Filters, skill: str | None, limit: int = 25):
    """Real postings behind the numbers, so every chart can be checked by eye."""
    where, values = f.where()
    skill_sql = ""
    if skill:
        skill_sql = " and p.posting_id in (select posting_id from fct_posting_skills where skill = ?)"
        values = [*values, skill]
    return con.execute(
        f"""
        select p.title, p.company, p.city, p.language, p.seniority, p.published_on, p.url
        from dim_postings p where {where}{skill_sql}
        order by p.published_on desc, p.title limit ?
        """,
        [*values, limit],
    ).df()


def postings_per_day(con: duckdb.DuckDBPyConnection, f: Filters):
    """How many matching postings were published each day. The feed only holds about a week,
    so this grows longer as the daily pipeline keeps running."""
    where, values = f.where()
    return con.execute(
        f"""
        select p.published_on as day, count(*) as postings
        from dim_postings p where {where}
        group by 1 order by 1
        """,
        values,
    ).df()


def top_companies(con: duckdb.DuckDBPyConnection, f: Filters, top: int = 15):
    """Companies with the most matching postings, with the skills their ads mention most.

    Recruiters and agencies post for other firms, so a big number is not always a big employer.
    """
    where, values = f.where()
    return con.execute(
        f"""
        with matching as (
            select p.posting_id, p.company, p.city from dim_postings p where {where}
        ),
        company_skills as (
            select m.company, s.skill, count(distinct m.posting_id) as n
            from matching m join fct_posting_skills s using (posting_id)
            group by 1, 2
        ),
        ranked_skills as (
            select company, skill, row_number() over (partition by company order by n desc, skill) as rank
            from company_skills
        )
        select
            m.company,
            count(distinct m.posting_id) as postings,
            count(distinct m.city) as cities,
            (select string_agg(skill, ', ' order by rank) from ranked_skills r
             where r.company = m.company and r.rank <= 3) as top_skills
        from matching m
        group by m.company
        order by postings desc, m.company
        limit ?
        """,
        [*values, top],
    ).df()


def skills_with(con: duckdb.DuckDBPyConnection, f: Filters, skill: str, top: int = 12):
    """Among the filtered postings that mention `skill`, how many also mention each other skill."""
    where, values = f.where()
    frame = con.execute(
        f"""
        with with_skill as (
            select distinct s.posting_id
            from fct_posting_skills s join dim_postings p using (posting_id)
            where {where} and s.skill = ?
        )
        select o.skill, o.category, count(distinct o.posting_id) as postings
        from fct_posting_skills o
        where o.posting_id in (select posting_id from with_skill) and o.skill <> ?
        group by o.skill, o.category
        order by postings desc, o.skill
        limit ?
        """,
        [*values, skill, skill, top],
    ).df()
    base = con.execute(
        f"""
        select count(distinct s.posting_id)
        from fct_posting_skills s join dim_postings p using (posting_id)
        where {where} and s.skill = ?
        """,
        [*values, skill],
    ).fetchone()[0]
    frame["share_pct"] = (100.0 * frame["postings"] / base).round(1) if base else 0.0
    frame.attrs["base"] = base
    return frame


def level_comparison(con: duckdb.DuckDBPyConnection, f: Filters, top: int = 12):
    """Skill share among junior vs senior postings (the Level filter is ignored here).

    Returns (long frame with level, skill, share_pct, and a dict of posting counts per level).
    """
    import pandas as pd

    counts, frames = {}, []
    for level in ("junior", "senior"):
        lf = replace(f, seniority=level)
        counts[level] = total_postings(con, lf)
        frame = skill_demand(con, lf, top=60)
        frame["level"] = level
        frames.append(frame[["level", "skill", "postings", "share_pct"]])
    both = pd.concat(frames, ignore_index=True)
    # Keep the skills that matter most across both levels.
    order = both.groupby("skill")["postings"].sum().sort_values(ascending=False).head(top).index
    return both[both["skill"].isin(order)].reset_index(drop=True), counts
