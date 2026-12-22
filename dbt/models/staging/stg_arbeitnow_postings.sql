-- One row per posting. Cleans types and names; no business rules here.
-- The same posting can be in several daily files: keep the most recent copy.
with ranked as (
    select
        *,
        row_number() over (partition by slug order by _fetched_at desc) as copy_rank
    from {{ source('raw', 'arbeitnow_postings') }}
)

select
    slug                                                     as posting_id,
    title,
    company_name                                             as company,
    nullif(trim(location), '')                               as location_raw,
    coalesce(remote, false)                                  as is_remote_flag,
    url,
    regexp_extract(url, 'https://www\.arbeitnow\.([a-z.]+)/', 1) as arbeitnow_site,
    to_timestamp(created_at)::date                           as published_on,
    tags,
    job_types,
    -- crude HTML -> text: drop tags, collapse spaces
    trim(regexp_replace(regexp_replace(description, '<[^>]*>', ' ', 'g'), '\s+', ' ', 'g'))
                                                             as description_text,
    _fetched_at                                              as fetched_at
from ranked
where copy_rank = 1
