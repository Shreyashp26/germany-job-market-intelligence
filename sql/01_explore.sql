-- Your first queries on the raw table. Run one at a time:
--   python -m jobmarket.sql sql/01_explore.sql      (runs every query, prints results)
-- or paste into any DuckDB shell opened on data/jobs.duckdb.

-- 1. How big is it, and how many different postings?
select count(*) as rows, count(distinct slug) as unique_postings
from raw.arbeitnow_postings;

-- 2. Which Arbeitnow country site does each posting come from?
select regexp_extract(url, 'https://www\.arbeitnow\.([a-z.]+)/', 1) as site, count(*) as postings
from raw.arbeitnow_postings
group by site
order by postings desc;

-- 3. The ten most common locations (note how messy they are)
select location, count(*) as postings
from raw.arbeitnow_postings
group by location
order by postings desc
limit 10;

-- 4. Postings per day they were published
select to_timestamp(created_at)::date as published, count(*) as postings
from raw.arbeitnow_postings
group by published
order by published desc;

-- 5. First taste of "skills": descriptions mentioning Python or SQL.
--    Caution: '%sql%' also matches MySQL, PostgreSQL and NoSQL. Fixing that is a later step.
select
    count(*) filter (where description ilike '%python%') as python,
    count(*) filter (where description ilike '%sql%')    as sql,
    count(*)                                              as total
from raw.arbeitnow_postings;
