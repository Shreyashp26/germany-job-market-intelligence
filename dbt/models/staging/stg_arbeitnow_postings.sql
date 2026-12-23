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
    {{ regex_first_group('url', "'https://www\\.arbeitnow\\.([a-z.]+)/'") }} as arbeitnow_site,
    {{ unix_to_date('created_at') }}                           as published_on,
    tags,
    job_types,
    -- the tags as one lowercase text, so patterns can look for words in it
    lower(coalesce(array_to_string(job_types, ' | '), ''))      as job_types_text,
    -- crude HTML -> text: drop tags, collapse spaces
    trim({{ regex_replace_all(regex_replace_all('description', "'<[^>]*>'", "' '"), "'\\s+'", "' '") }})
                                                             as description_text,
    _fetched_at                                              as fetched_at
from ranked
where copy_rank = 1
