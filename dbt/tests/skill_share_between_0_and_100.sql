-- A singular test: any row returned is a failure.
select * from {{ ref('mart_skill_demand') }}
where pct_of_postings < 0 or pct_of_postings > 100
