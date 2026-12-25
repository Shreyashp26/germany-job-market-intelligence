# Public demo (counts only)

`public/app.py` reads only `public_data/` (counts per skill, city and level). It needs no database and
shows no job ads, titles, companies or links, so it can be hosted publicly.

* `python -m jobmarket.export` writes `public_data/snapshots/<date>.json` and `latest.json`.
* `.github/workflows/daily-snapshot.yml` runs the pipeline when started by hand (the daily 06:40 UTC schedule is paused; uncomment it to resume), writes the snapshot and commits
  only `public_data/`. Raw postings and the database never leave the workflow run. The trend chart fills in as days pass.
* Cities and skills with fewer than 5 postings are not published.

## Host it on Streamlit Community Cloud (free; you do these clicks)

1. Sign in at share.streamlit.io with your GitHub account.
2. New app, pick this repository, branch `main`, main file `public/app.py`.
3. Advanced settings: Python 3.13. Dependencies come from `requirements.txt`.
4. Deploy. This project is live at https://germany-job-skills.streamlit.app (the README links it).

The Ask the job market page (`dashboard/pages/`, a different folder) needs the posting text, so it stays local and is not part of this demo.
