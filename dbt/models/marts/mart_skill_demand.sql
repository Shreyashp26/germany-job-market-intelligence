-- The answer to "how many postings ask for each skill", overall and by city.
with german as (
    select count(*) as total_postings from {{ ref('dim_postings') }} where is_germany
)

select
    f.skill,
    f.category,
    count(distinct f.posting_id)                                        as postings,
    round(100.0 * count(distinct f.posting_id) / any_value(g.total_postings), 1) as pct_of_postings
from {{ ref('fct_posting_skills') }} f
cross join german g
group by f.skill, f.category
order by postings desc
