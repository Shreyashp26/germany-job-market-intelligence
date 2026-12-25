# Germany job market intelligence

**Which skills do German job postings ask for, in which cities, at which level?**
A small end-to-end data project: it downloads about 4,500 job postings from a public API, cleans and models them with SQL,
runs on a schedule, checks its own data quality, shows the answers in a dashboard, and lets you search the posting text
(keyword + vector search, measured on a small test set). A BigQuery version is written but has not run on a real project yet.

**Live demo (counts only, updated daily): https://germany-job-skills.streamlit.app**

![Dashboard](docs/images/dashboard-overview.png)

| Junior vs senior | Search the posting text (local) | Public live dashboard |
|---|---|---|
| ![Junior vs senior](docs/images/dashboard-compare.png) | ![Ask the job market](docs/images/ask-the-job-market.png) | ![Public dashboard](docs/images/public-dashboard.png) |

## What it found (one week of data, 16 to 23 December 2026)

Of 4,447 postings in the feed, 1,792 are on Arbeitnow's German board. Of those, **538 have a tech, data or AI job title**.
Among those 538:

| Skill | Postings mentioning it |
|---|---|
| Python | 32% |
| Git | 22% |
| CI/CD | 22% |
| AWS | 17% |
| LLM | 16% |
| Linux | 16% |

Only 39 of the 538 are junior-level, so any junior result is a rough hint (the dashboard warns when a group is small).
Skills are found by their name in the title or description: that shows what ads *mention*, not what a job truly requires.

## How it works

```mermaid
flowchart LR
    A[Arbeitnow API] -->|download, dedupe| B[Raw JSONL files<br/>one folder per day]
    B -->|load| C[(DuckDB<br/>raw.arbeitnow_postings)]
    C -->|dbt: staging| D[stg_arbeitnow_postings]
    D -->|dbt: marts| E[dim_postings<br/>fct_posting_skills<br/>mart_skill_demand]
    E --> F[Streamlit dashboard]
    E -.->|same models, BigQuery target| G[(BigQuery)]
    H[Dagster: daily 07:30 Berlin,<br/>quality checks] -.->|runs| A
```

| Layer | Tool | What it does |
|---|---|---|
| Ingest | Python, requests | Paginated download, retries, polite pace, atomic writes, safe to re-run |
| Storage | DuckDB | One file database, fast for this size |
| Transform | dbt | Staging and marts, 15 data tests, seeds for cities and 48 skills |
| Orchestrate | Dagster | Three assets in order, a row-count check, daily schedule |
| Serve | Streamlit | Filters, skill charts, trends, companies, junior vs senior, real postings table |
| Cloud (ready, not yet run) | BigQuery | Loader plus the same dbt models through database-neutral macros |
| Package | Docker Compose | One command starts everything |
| Quality | pytest, ruff, GitHub Actions | 79 offline tests, lint, Docker build check on every pull request |

## Run it

**With Docker Desktop (simplest):**

```bash
git clone https://github.com/Shreyashp26/germany-job-market-intelligence
cd germany-job-market-intelligence
docker compose up --build          # downloads, models, then starts the dashboard
# open http://localhost:8501
```

**Without Docker (Python 3.12 or newer):**

```bash
python3 -m venv .venv && source .venv/bin/activate
python -m pip install -e ".[pipeline,dashboard,dev]"
python -m pytest -q                       # 79 tests, no internet needed
python -m jobmarket.pipeline              # download -> DuckDB -> dbt (about a minute)
python -m streamlit run dashboard/app.py  # http://localhost:8501
dagster dev -m jobmarket.orchestration -p 3100   # optional: Dagster UI with the daily schedule
```

**Back up your raw files.** Arbeitnow keeps only about a week of postings, and your daily files are the only history.
The pipeline copies them (compressed) to `data/backup` after every download. For real protection, point it at another
disk or a synced folder: `export JOBMARKET_BACKUP_DIR=~/Dropbox/job-market-backup`. Restore with `python -m jobmarket.backup --restore`.
The same run rebuilds the search index (`--skip-rag` to skip). Keep the backup private: the ads belong to their publishers.

**Older database?** `python -m jobmarket.pipeline` and Dagster already run `dbt build --full-refresh`. If you run dbt by hand
on a database made before the skills seed gained its `exact` column, use `cd dbt && dbt build --full-refresh --profiles-dir .` once,
otherwise the seed step fails.

## Design decisions worth knowing

* **Raw stays raw.** The download step stores postings exactly as received. Cleaning happens in SQL, where it can be changed and re-run.
* **Re-running is safe.** One file per day, replaced atomically; the DuckDB load rebuilds the table; dbt rebuilds the models.
* **Data quality is tested, not hoped for.** dbt tests (unique, not null, accepted values, relationships), a Dagster check that fails the run if the feed shrinks, and a unit test of the dbt models on made-up postings.
* **Bugs found by looking at real rows:** the title rule once treated "International" as an internship; a mutation-checked test now guards it.
* **Portable SQL.** The same models run on DuckDB and BigQuery; five macros isolate the differences (see `dbt/macros/cross_db.sql`).

## Limits, stated plainly

* One week of data from one source. Trends need weeks of daily runs; the schedule only fires while Dagster is running.
* 12% of German postings have no city (remote or vague locations). City comes from a list plus the first part of the location text.
* "Tech role" and "level" are rules on the job title and Arbeitnow tags. They are good enough to explore, not a ground truth.
  The tech flag was checked on 120 random German titles (60 flagged, 60 not; labels in `tests/data/tech_title_labels.csv`). The labels were written by an AI assistant (Claude) reading the titles, not by me, and I have not yet reviewed them. Titles only, one labeller.
  Of 60 flagged, 46 are clearly tech (77%), 7 are borderline (AI product/project managers, SAP finance consultants), 7 are wrong ("Chief of Staff - AI Startup", "Senior Marketing Manager ... AI"). Counting borderline as right, precision is 88%.
  Of 60 not flagged, none was clearly tech and 4 were borderline (AI product managers, People Analytics). The sample is small: treat the real precision as roughly 70 to 90%, and the 538 as a slight overcount.
* The BigQuery path is tested offline only and has not run on a real project yet ([docs/CLOUD.md](docs/CLOUD.md)).
* Search ("Ask the job market", [docs/RAG.md](docs/RAG.md)): vectors are TF-IDF + SVD (not a neural model) and the
  10-question test set is judged by job titles, which favours keyword search. On the same data, Ollama embeddings (nomic-embed-text) raised vector precision@5 from 0.58 to 0.80 (keyword 0.78, hybrid 0.80, MRR 1.00); with only 10 questions judged by job titles, that is a small test, not a benchmark.
* The public dashboard ([docs/PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md)) shows counts only; the Ask page needs the local database.

## Data and licensing

Postings come from the free [Arbeitnow job board API](https://www.arbeitnow.com/blog/job-board-api) (please link back to them). Raw postings and the database are
not committed to this repository because the ads belong to their publishers; each person downloads their own copy. Arbeitnow asks for contact
before commercial use.

## More

* [docs/BUILD_LOG.md](docs/BUILD_LOG.md): step-by-step notes on how it was built
* [docs/RAG.md](docs/RAG.md): how the search works and how it was measured
* [docs/PUBLIC_DEMO.md](docs/PUBLIC_DEMO.md): counts-only public dashboard and daily snapshots
* [docs/CLOUD.md](docs/CLOUD.md): BigQuery setup checklist and limits of the free sandbox
* `sql/01_explore.sql`: starter queries for learning SQL on the raw table
