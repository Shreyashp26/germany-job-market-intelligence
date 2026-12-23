-- One row per (posting, skill mentioned). Only German postings.
select
    p.posting_id,
    p.city,
    p.language,
    p.seniority,
    p.is_remote,
    s.skill,
    s.category
from {{ ref('dim_postings') }} p
join {{ ref('skills') }} s
  on {{ regex_match("lower(p.title || ' ' || p.description_text)", "s.pattern") }}
where p.is_germany
