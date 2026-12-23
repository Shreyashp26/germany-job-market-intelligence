# Build log

Step-by-step notes written while the project was built (setup commands, what each step added, known limits). The main README is [../README.md](../README.md).

What do junior AI and data jobs in Germany actually ask for? This project collects public job postings, turns them into clean tables, and answers that with numbers. Later it adds a chat ("ask the job market") that answers from the postings and shows its sources.

**Status:** setup. Nothing is built yet.

## Plan

1. Ingest postings from public APIs (Arbeitnow, Bundesagentur für Arbeit) into raw files
2. Model them with SQL and dbt in DuckDB: raw, cleaned, analysis tables
3. Run daily with Dagster, with data-quality tests and CI
4. Dashboard: skills by city and level
5. Move storage and the app to a cloud
6. RAG question answering with a vector database, sources and evals

## Setup

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -e ".[pipeline,dev]"
pytest
```

Raw postings and the database are not committed (`data/` is git-ignored): the ads belong to their publishers.

## Data sources

| Source | Key needed | Notes |
|---|---|---|
| [Arbeitnow](https://www.arbeitnow.com/blog/job-board-api) | no | Up to 300 postings per page, full HTML description. Includes non-German cities, so filter. |
| [Bundesagentur für Arbeit, Jobsuche](https://github.com/bundesAPI/jobsuche-api) | public header key | Official German listings. Search results have no description; it comes from a detail call. |

## Step 1: download Arbeitnow postings

```bash
python -m jobmarket.arbeitnow            # all pages (about 30 s), writes data/raw/arbeitnow/dt=YYYY-MM-DD/jobs.jsonl
python -m jobmarket.arbeitnow --max-pages 2
```

Raw data only: nothing is filtered here. The feed mixes countries (London, Paris, Amsterdam),
so the "Germany only" filter happens in SQL in the next steps. Re-running the same day replaces
that day's file (a `--max-pages` try-out also replaces it, so run the full download afterwards).

## Step 2: load into DuckDB and write first SQL

```bash
python -m jobmarket.load                       # data/raw/*  ->  data/jobs.duckdb, table raw.arbeitnow_postings
python -m jobmarket.sql sql/01_explore.sql     # runs the five starter queries
```

`load` rebuilds the table from all raw files each time, so it is safe to repeat. Read the queries in
`sql/01_explore.sql`, change them, and run again: that is how you learn SQL here.

## Step 3: dbt models (clean, Germany filter, cities, language, skills)

```bash
cd dbt
dbt build --profiles-dir .     # loads seeds, builds models, runs 20 data tests
```

| Model | What it is |
|---|---|
| `stg_arbeitnow_postings` | one row per posting, cleaned types, HTML removed, newest copy kept |
| `dim_postings` | adds `is_germany`, `city`, `language` (en/de), `is_remote`, `seniority` |
| `fct_posting_skills` | one row per (German posting, skill mentioned) |
| `mart_skill_demand` | postings and share per skill: the "how many skills" answer |

Seeds in `dbt/seeds/`: `cities.csv` (name variants to one city) and `skills.csv` (skill, category, regex).
Known limits: about 29% of German postings have no city (small towns, "Germany", remote); language and
seniority are simple rules, not machine learning; skills are word matches, so "Go" and "R" are left out.

## Step 4: Dagster and CI

```bash
dagster dev -m jobmarket.orchestration     # web UI at http://localhost:3000
dagster job execute -m jobmarket.orchestration -j daily_pipeline   # one run from the terminal
```

Three assets run in order: `raw_arbeitnow_files` (download) -> `raw_arbeitnow_table` (DuckDB) -> `dbt_models`
(`dbt build`). A check fails the run if the table has fewer than 1,000 rows. The schedule `daily_pipeline_schedule`
runs it every day at 07:30 Berlin time while `dagster dev` (or a Dagster daemon) is running on your computer.
A failing dbt test fails the run, so bad data is noticed instead of silently used.

CI (`.github/workflows/ci.yml`) runs ruff and the offline tests on every pull request. It never touches the internet.

## Step 5: dashboard

```bash
pip install -e ".[pipeline,dashboard,dev]"
streamlit run dashboard/app.py        # needs data/jobs.duckdb: run the pipeline first
```

Filters: city, level, ad language, remote, and "tech, data and AI roles only" (on by default; a guess from the job
title, because the feed also holds sales, marketing and more). Charts show the share of matching postings that
mention each skill, and a table lists the real postings behind the numbers so you can check them by eye.
The queries live in `src/jobmarket/dashboard_data.py` and are tested without a browser.

### Dashboard extras: trends and companies

"Postings per day" shows when matching postings were published (the feed holds about a week, so the chart grows as
the daily run keeps collecting). "Companies with the most postings" lists the top hirers with the three skills their
ads mention most. Recruiters and agencies post for other firms, so a big number is not always a big employer.

### Dashboard extras: skills together, junior vs senior

"Skills that appear together": pick a skill and see which other skills the same postings mention. "Junior vs senior":
skill shares side by side, with the sidebar Level filter ignored. Both warn about small groups; "junior" and "senior"
come only from words in the title.

## Step 6: BigQuery (cloud)

The same pipeline can run on Google BigQuery: `python -m jobmarket.bigquery_load` loads the raw files and
`dbt build --target bigquery` builds the models there. Setup steps (one-time, free sandbox, no credit card) and known
limits are in [docs/CLOUD.md](docs/CLOUD.md). Status: tested offline only, not yet run on a real project.

## One command with Docker

With Docker Desktop installed:

```bash
docker compose up --build        # downloads the data, builds the models, starts the dashboard
# open http://localhost:8501
docker compose --profile orchestrate up --build dagster    # optional: Dagster UI with the daily schedule at http://localhost:3100
```

Data is kept in `./data` on your computer. `docker compose down` stops everything. The first start takes a few minutes (image build) plus about a minute for the download.
`python -m jobmarket.pipeline` runs the same three steps without Docker.
### Data quality fixes (December 2026)

* **Cities:** towns that are not on the city list are now taken from the first part of the location text
  (`city_source` says whether a city came from the list or was parsed). German postings without a city dropped from 29% to 12%.
* **Level:** a bug made "International ..." titles look like internships. Level now uses the title, then Arbeitnow's own tags, and has
  five values: `student` (internship, working student), `junior`, `experienced`, `senior`, `unspecified`.
  Junior German postings went from 250 to 161 because students and false matches were removed.
