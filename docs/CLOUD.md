# Step 6: run the pipeline on Google BigQuery

Status: the code is written and tested offline (fake client, SQL rendered for BigQuery and parsed), but it has **not yet been run
against a real BigQuery project**. The first real run is the test; expect to fix one or two small things.

## What you do once (about 15 minutes, free, no credit card)

Do these yourself, because they involve your Google login and Google's terms.

1. Sign in to <https://console.cloud.google.com/bigquery> with your Google account.
2. On the welcome page choose your country, read and accept the terms, and continue. This starts the **BigQuery sandbox**
   (no billing account needed).
3. Click **Create project**, give it a name such as `job-market-germany`, and create it. Copy the **project ID**
   (shown under the name, for example `job-market-germany-123456`). Do not enable billing.
4. Install the Google Cloud command line tool: `brew install --cask google-cloud-sdk` (or follow
   <https://cloud.google.com/sdk/docs/install>).
5. Log in so code on your computer can use your account: `gcloud auth application-default login`
   (a browser window opens; this stores a token on your Mac, not a password in the repo).
6. Tell the project which Google project to use: `export JOBMARKET_GCP_PROJECT=your-project-id`.

## Then run (in the repo, venv active)

```bash
pip install -e ".[pipeline,cloud,dev]"
python -m jobmarket.arbeitnow                         # raw files (skip if data/raw already has today)
python -m jobmarket.bigquery_load                     # raw files -> BigQuery table raw.arbeitnow_postings
cd dbt
dbt build --profiles-dir . --target bigquery          # staging + marts + 20 tests, inside BigQuery
```

Check in the console (BigQuery Studio): datasets `raw` and `jobmarket`; open `jobmarket.mart_skill_demand` and run
`select * from jobmarket.mart_skill_demand order by postings desc limit 10`. The numbers should match the DuckDB ones
(same data, same rules).

## Known limits of the free sandbox (from Google's sandbox page, December 2026: re-check it)

* 10 GiB storage in total and 1 TiB of query data per month. This project is far below both.
* Tables expire after 60 days, so a table that is not rebuilt disappears. Re-running the steps above recreates everything.
* No DML (INSERT, UPDATE, DELETE, MERGE) and no streaming. This project only loads files and uses
  `create or replace table ... as select`, which should be fine, but that is exactly what the first real run will confirm.

## What is different on BigQuery

The models use five small macros (`dbt/macros/cross_db.sql`) for the places where DuckDB and BigQuery spell the same thing
differently: regular-expression functions, converting a Unix timestamp to a date, and writing patterns as raw strings
(`r'\bdata\b'`). Everything else is plain SQL that both understand. On DuckDB the output is byte-for-byte the same as
before the change.

## Cost safety

The sandbox cannot charge you. If you ever enable billing on the project, set a budget alert first and delete the
project when you are done (console > IAM & Admin > Settings > Shut down).
