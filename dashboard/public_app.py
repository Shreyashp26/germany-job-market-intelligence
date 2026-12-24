"""Public dashboard: reads only public_data/ (counts, no posting text). Run:  streamlit run dashboard/public_app.py"""
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from jobmarket.export import load_snapshots

DATA = Path(__file__).resolve().parents[1] / "public_data"

st.set_page_config(page_title="Germany job market: skills", layout="wide")
st.title("Which skills do German job postings ask for?")

snapshots = load_snapshots(DATA)
if not snapshots:
    st.error("No snapshot found. Run `python -m jobmarket.export` first.")
    st.stop()
latest = snapshots[-1]

st.caption(
    f"Snapshot of {latest['date']}. Source: Arbeitnow job board API (link back: arbeitnow.com). "
    "Counts only: no job ads are republished here."
)
a, b, c = st.columns(3)
a.metric("Postings in Germany (feed)", f"{latest['germany_postings']:,}")
b.metric("With a tech, data or AI title", f"{latest['tech_postings']:,}")
c.metric("Of those, junior", f"{latest['junior_vs_senior']['counts'].get('junior', 0):,}")


def bars(frame, value, label, title):
    return (alt.Chart(frame).mark_bar()
            .encode(x=alt.X(f"{value}:Q", title=title), y=alt.Y(f"{label}:N", sort="-x", title=None),
                    tooltip=[label, value]))


st.subheader("Most requested skills (tech, data and AI postings)")
skills = pd.DataFrame(latest["skills_tech"]).head(20)
st.altair_chart(bars(skills, "share_pct", "skill", "% of postings"), use_container_width=True)
st.caption("A skill counts when its name appears in the title or description. It shows what ads mention, "
           "not what a job truly requires.")

left, right = st.columns(2)
with left:
    st.subheader("Postings by city")
    cities = pd.DataFrame(latest["cities_tech"])
    st.altair_chart(bars(cities, "postings", "city", "postings"), use_container_width=True)
    st.caption(f"{latest['city_missing_tech']} postings give no usable city; cities with fewer than 5 are hidden.")
with right:
    st.subheader("Junior vs senior")
    counts = latest["junior_vs_senior"]["counts"]
    st.caption(f"Junior postings: {counts.get('junior', 0)}. Senior postings: {counts.get('senior', 0)}. "
               "Small samples: treat differences of a few points as noise.")
    rows = pd.DataFrame(latest["junior_vs_senior"]["rows"])
    chart = (alt.Chart(rows).mark_bar()
             .encode(x=alt.X("share_pct:Q", title="% of postings"), y=alt.Y("skill:N", sort="-x", title=None),
                     color="level:N", yOffset="level:N", tooltip=["level", "skill", "share_pct"]))
    st.altair_chart(chart, use_container_width=True)

st.subheader("Skill share over time")
if len(snapshots) < 2:
    st.info("Only one snapshot so far. A daily run adds one per day, so this chart fills in over the coming weeks.")
else:
    history = pd.DataFrame([{"date": s["date"], "skill": r["skill"], "share_pct": r["share_pct"]}
                            for s in snapshots for r in s["skills_tech"]])
    top = history[history["date"] == latest["date"]].nlargest(6, "share_pct")["skill"]
    st.altair_chart(alt.Chart(history[history["skill"].isin(top)]).mark_line(point=True)
                    .encode(x="date:T", y=alt.Y("share_pct:Q", title="% of tech postings"), color="skill:N"),
                    use_container_width=True)
    st.caption("Each snapshot is the feed at that moment (about a week of postings), so neighbouring days overlap.")

with st.expander("How this was built and its limits"):
    st.markdown(
        "Pipeline: Arbeitnow API, DuckDB, dbt, Dagster, tests in CI. Titles decide what counts as a tech role and "
        "what counts as junior, so both are guesses. The feed mixes several countries; only postings located in "
        "Germany are counted. Code: github.com/Shreyashp26/germany-job-market-intelligence")
