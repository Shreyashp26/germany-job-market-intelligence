-- One row per posting, with the business columns: is it in Germany, which city,
-- English or German, remote, seniority.
with postings as (
    select * from {{ ref('stg_arbeitnow_postings') }}
),

cities as (
    select * from {{ ref('cities') }}
),

-- A posting can name several cities ("Berlin; Hamburg"). Take the first one named.
city_match as (
    select
        p.posting_id,
        c.city,
        c.state,
        row_number() over (
            partition by p.posting_id
            order by strpos(lower(p.location_raw), c.alias)
        ) as pick
    from postings p
    join cities c
      on {{ regex_match("lower(p.location_raw)", "'(^|[^a-zäöüß])' || c.alias || '([^a-zäöüß]|$)'") }}
),

best_city as (
    select * from city_match where pick = 1
),

scored as (
    select
        p.*,
        {{ regex_count("lower(p.description_text)",
            "'\\b(und|der|die|das|mit|für|wir|sie|ihr|ein|eine|von|auf|bei|werden|als)\\b'") }} as de_words,
        {{ regex_count("lower(p.description_text)",
            "'\\b(and|the|with|for|you|we|our|your|will|are|of|to|in|a)\\b'") }} as en_words
    from postings p
)

select
    s.posting_id,
    s.title,
    s.company,
    s.published_on,
    s.url,
    s.location_raw,
    b.city,
    b.state,
    -- Germany = Arbeitnow's German board (.com), minus the few postings there that name a
    -- foreign place. Other country boards are dropped.
    (s.arbeitnow_site = 'com'
        and not {{ regex_match("lower(coalesce(s.location_raw, ''))",
            "'london|paris|amsterdam|zurich|zürich|vienna|wien|dublin|madrid|barcelona|new york|united kingdom|\\buk\\b|france|switzerland|austria|netherlands'") }})
                                                                as is_germany,
    (s.is_remote_flag
        or {{ regex_match("lower(coalesce(s.location_raw, ''))", "'remote|homeoffice|home office'") }})
                                                                as is_remote,
    case
        when s.de_words + s.en_words < 30 then 'unknown'
        when s.en_words > s.de_words then 'en'
        else 'de'
    end                                                         as language,
    case
        when {{ regex_match("lower(s.title)", "'\\b(senior|sr\\.?|lead|principal|head of|leiter|leitung)\\b'") }}
            then 'senior'
        when {{ regex_match("lower(s.title)", "'\\b(junior|jr\\.?|graduate|entry|berufseinsteiger|trainee|werkstudent|praktik|intern)'") }}
            then 'junior'
        else 'unspecified'
    end                                                         as seniority,
    -- Rough guide from the title only: does this look like a tech / data / AI role?
    {{ regex_match("lower(s.title)",
        "'\\b(data|daten|ml|ai|ki|machine learning|software|devops|developer|entwickler|engineer|ingenieur|informatik|it|cloud|security|backend|frontend|full[ -]?stack|analyst|scientist|python|sap|cyber|platform|sre|qa)\\b'") }}
                                                                as is_tech_role,
    s.description_text
from scored s
left join best_city b using (posting_id)
