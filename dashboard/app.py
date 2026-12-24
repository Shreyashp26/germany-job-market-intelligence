"""Streamlit dashboard. Run:  streamlit run dashboard/app.py"""
import os
from pathlib import Path

import altair as alt
import streamlit as st

from jobmarket import dashboard_data as dd

DB = Path(os.environ.get("JOBMARKET_DB", Path(__file__).resolve().parents[1] / "data" / "jobs.duckdb"))

st.set_page_config(page_title="Germany job market: skills", layout="wide")
st.title("Which skills do German job postings ask for?")

if not DB.exists():
    st.error(f"No database at {DB}. Run the pipeline first: dagster dev -m jobmarket.orchestration")
    st.stop()


@st.cache_resource(max_entries=1)
def connect(path: str, stamp: float):
    # a private copy, so this page never blocks the pipeline from writing the real file
    return dd.open_snapshot(Path(path))


con = connect(str(DB), dd.db_stamp(DB))

_columns = {r[0] for r in con.execute("describe dim_postings").fetchall()} if con.execute(
    "select count(*) from information_schema.tables where table_name = 'dim_postings'").fetchone()[0] else set()
if "is_tech_role" not in _columns:
    st.error("The database is out of date (it has no is_tech_role column). Rebuild it: in Dagster click "
             "Materialize all, or run `cd dbt && dbt build --profiles-dir .`, then reload this page.")
    st.stop()


def bar(frame, value, label, title):
    """Horizontal bars, longest on top."""
    return (
        alt.Chart(frame).mark_bar()
        .encode(x=alt.X(f"{value}:Q", title=title), y=alt.Y(f"{label}:N", sort="-x", title=None),
                tooltip=[label, value])
    )

with st.sidebar:
    st.header("Filters")
    city = st.selectbox("City", ["All Germany", *dd.city_options(con)])
    seniority = st.selectbox("Level", ["All", "student", "junior", "experienced", "senior", "unspecified"])
    language = st.selectbox("Posting language", ["All", "en", "de"])
    remote_only = st.checkbox("Remote only")
    tech_only = st.checkbox("Tech, data and AI roles only", value=True,
                            help="Guessed from the job title. The feed also holds sales, marketing and more.")

f = dd.Filters(
    city=None if city == "All Germany" else city,
    seniority=None if seniority == "All" else seniority,
    language=None if language == "All" else language,
    remote_only=remote_only,
    tech_only=tech_only,
)

total = dd.total_postings(con, f)
st.metric("Postings matching the filters", f"{total:,}")
if total == 0:
    st.warning("No postings match. Loosen a filter.")
    st.stop()
if total < 30:
    st.warning("Fewer than 30 postings: percentages jump around a lot at this size.")

skills = dd.skill_demand(con, f)
left, right = st.columns([3, 2])
with left:
    st.subheader("Most requested skills")
    st.altair_chart(bar(skills, "share_pct", "skill", "% of postings"), use_container_width=True)
    st.caption("A skill counts when its name appears in the title or description. "
               "It shows what ads mention, not what a job truly requires.")
with right:
    st.subheader("Postings by city")
    st.altair_chart(bar(dd.postings_by_city(con, f), "postings", "city", "postings"),
                    use_container_width=True)
    st.subheader("Language of the ad")
    st.dataframe(dd.language_split(con, f), hide_index=True)

trend_col, company_col = st.columns(2)
with trend_col:
    st.subheader("Postings per day")
    per_day = dd.postings_per_day(con, f)
    st.altair_chart(
        alt.Chart(per_day).mark_bar().encode(
            x=alt.X("day:T", title=None), y=alt.Y("postings:Q", title="postings"),
            tooltip=["day", "postings"]),
        use_container_width=True,
    )
    st.caption("Arbeitnow keeps about a week of postings, so this chart gets longer as the daily run "
               "collects more days. The first and last days can be partial.")
with company_col:
    st.subheader("Companies with the most postings")
    st.dataframe(dd.top_companies(con, f), hide_index=True)
    st.caption("Recruiters and agencies post for other firms, so a big number is not always a big employer.")

st.divider()
st.header("Skills that appear together")
pick = st.selectbox("Pick a skill", skills["skill"].tolist(), key="pair_skill")
together = dd.skills_with(con, f, pick)
st.write(f"{together.attrs['base']:,} matching postings mention **{pick}**. Of those, this share also mention:")
if together.empty:
    st.info("No other skill is mentioned together with this one in the current filter.")
else:
    st.altair_chart(bar(together, "share_pct", "skill", f"% of postings that mention {pick}"),
                    use_container_width=True)

st.divider()
st.header("Junior vs senior postings")
comparison, level_counts = dd.level_comparison(con, f)
st.write(f"Junior postings: **{level_counts['junior']}**. Senior postings: **{level_counts['senior']}**. "
         "The Level filter in the sidebar is ignored here; the other filters still apply.")
if min(level_counts.values()) < 30:
    st.warning("Fewer than 30 postings in one group: treat these shares as a rough hint, not a result.")
if not comparison.empty:
    st.altair_chart(
        alt.Chart(comparison).mark_bar().encode(
            y=alt.Y("skill:N", sort="-x", title=None),
            x=alt.X("share_pct:Q", title="% of postings"),
            yOffset="level:N", color=alt.Color("level:N", title="Level"),
            tooltip=["level", "skill", "postings", "share_pct"]),
        use_container_width=True,
    )
st.caption("Level comes from words in the job title and from Arbeitnow's own tags (entry, experienced, team lead). "
           "Internships and working-student roles are kept apart as 'student'. Many postings state no level at all.")

st.subheader("Look at the real postings")
choice = st.selectbox("Only postings mentioning", ["Any", *skills["skill"].tolist()])
st.dataframe(
    dd.sample_postings(con, f, None if choice == "Any" else choice),
    hide_index=True,
    column_config={"url": st.column_config.LinkColumn("link")},
)
