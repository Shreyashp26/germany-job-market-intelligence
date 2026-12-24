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
  -- Most skills match on lowercase text. "exact" skills (Excel the program, React the library) match on
  -- the original text, so the verb "excel" and the agent pattern "ReAct" do not count.
  on (s.exact = 0 and {{ regex_match("lower(p.title || ' ' || p.description_text)", "s.pattern") }})
  or (s.exact = 1 and {{ regex_match("p.title || ' ' || p.description_text", "s.pattern") }})
where p.is_germany
