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

-- Places not on the city list (small towns): take the first part of the location text,
-- unless it is a country, a state, or a word like "Remote".
first_part as (
    select
        posting_id,
        trim({{ regex_replace_all(
            regex_replace_all(regex_first_group('location_raw', "'^([^,;/|(]+)'"), "'^DE-'", "''"),
            "'(?i) (office|hq|headquarters?)$'", "''") }}) as part
    from postings
),

parsed_city as (
    select
        posting_id,
        case
            when part is not null
             and length(part) between 3 and 40
             and not {{ regex_match("lower(part)", "'germany|deutschland|remote|home ?office|hybrid|on-?site|europe|worldwide|anywhere|[0-9]'") }}
             and not {{ regex_match("lower(part)", "'^(bayern|bavaria|hessen|hesse|sachsen|saxony|niedersachsen|lower saxony|thüringen|thuringia|brandenburg|saarland|nrw|nordrhein-westfalen|north rhine-westphalia|baden-württemberg|rheinland-pfalz|schleswig-holstein|mecklenburg-vorpommern|sachsen-anhalt|dach|emea)$'") }}
            then part
        end as city
    from first_part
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
    coalesce(b.city, pc.city)                                   as city,
    b.state,
    case when b.city is not null then 'list' when pc.city is not null then 'parsed' end
                                                                as city_source,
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
    -- Level, from the title first, then from Arbeitnow's own tags (job_types).
    --   student  = internship, working student, Praktikum
    --   junior   = junior, graduate, entry level (aimed at people starting out)
    --   experienced = tagged experienced / mid / professional, but not senior or lead
    --   senior   = senior, lead, head of, team lead and management tags
    case
        when {{ regex_match("lower(s.title)", "'\\b(senior|sr\\.?|lead|principal|head of|leiter|leitung)\\b'") }}
            then 'senior'
        when {{ regex_match("lower(s.title)", "'\\b(interns?|internship|werkstudent(in)?|working student|praktikum|praktikant(in)?|student(in)?)\\b'") }}
          or {{ regex_match("s.job_types_text", "'\\b(internship|intern|praktikum|working student|werkstudent|student college|hilfstätigkeit / student)\\b'") }}
            then 'student'
        when {{ regex_match("lower(s.title)", "'\\b(junior|jr\\.?|graduate|entry|berufseinsteiger(in)?|absolvent(in)?|trainee)\\b'") }}
          or {{ regex_match("s.job_types_text", "'\\b(berufseinstieg|entry)\\b'") }}
            then 'junior'
        when {{ regex_match("s.job_types_text", "'\\b(teamleitung|manager|geschäftsleitung|lead)\\b'") }}
            then 'senior'
        when {{ regex_match("s.job_types_text", "'\\b(berufserfahren|experienced|mid|professional)\\b'") }}
            then 'experienced'
        else 'unspecified'
    end                                                         as seniority,
    -- Rough guide from the title only: does this look like a tech / data / AI role?
    {{ regex_match("lower(s.title)",
        "'\\b(data|daten|ml|ai|ki|machine learning|software|devops|developer|entwickler|engineer|ingenieur|informatik|it|cloud|security|backend|frontend|full[ -]?stack|analyst|scientist|python|sap|cyber|platform|sre|qa)\\b'") }}
                                                                as is_tech_role,
    s.description_text
from scored s
left join best_city b using (posting_id)
left join parsed_city pc using (posting_id)
