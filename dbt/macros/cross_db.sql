{#
  The few places where DuckDB and BigQuery spell the same idea differently.
  Models call these macros; dbt picks the right spelling for the database it is running on
  (`adapter.dispatch`). Everything else in the models is plain SQL that both understand.
#}

{#
  Regex patterns are written once, as ordinary SQL string literals with single backslashes ('\\bdata\\b' in a
  model file). BigQuery reads backslashes inside normal strings as escapes, so for BigQuery a literal pattern
  gets an r prefix (raw string). A pattern that is a column or an expression is passed through unchanged.
#}
{% macro bq_pattern(pattern) %}{% if pattern | trim | first == "'" %}r{% endif %}{{ pattern }}{% endmacro %}

{% macro regex_match(text, pattern) %}{{ return(adapter.dispatch('regex_match', 'jobmarket')(text, pattern)) }}{% endmacro %}
{% macro duckdb__regex_match(text, pattern) %}regexp_matches({{ text }}, {{ pattern }}){% endmacro %}
{% macro bigquery__regex_match(text, pattern) %}regexp_contains({{ text }}, {{ bq_pattern(pattern) }}){% endmacro %}

{% macro regex_count(text, pattern) %}{{ return(adapter.dispatch('regex_count', 'jobmarket')(text, pattern)) }}{% endmacro %}
{% macro duckdb__regex_count(text, pattern) %}len(regexp_extract_all({{ text }}, {{ pattern }})){% endmacro %}
{% macro bigquery__regex_count(text, pattern) %}array_length(regexp_extract_all({{ text }}, {{ bq_pattern(pattern) }})){% endmacro %}

{% macro regex_replace_all(text, pattern, replacement) %}{{ return(adapter.dispatch('regex_replace_all', 'jobmarket')(text, pattern, replacement)) }}{% endmacro %}
{% macro duckdb__regex_replace_all(text, pattern, replacement) %}regexp_replace({{ text }}, {{ pattern }}, {{ replacement }}, 'g'){% endmacro %}
{% macro bigquery__regex_replace_all(text, pattern, replacement) %}regexp_replace({{ text }}, {{ bq_pattern(pattern) }}, {{ replacement }}){% endmacro %}

{% macro regex_first_group(text, pattern) %}{{ return(adapter.dispatch('regex_first_group', 'jobmarket')(text, pattern)) }}{% endmacro %}
{% macro duckdb__regex_first_group(text, pattern) %}regexp_extract({{ text }}, {{ pattern }}, 1){% endmacro %}
{% macro bigquery__regex_first_group(text, pattern) %}regexp_extract({{ text }}, {{ bq_pattern(pattern) }}){% endmacro %}

{% macro unix_to_date(seconds) %}{{ return(adapter.dispatch('unix_to_date', 'jobmarket')(seconds)) }}{% endmacro %}
{% macro duckdb__unix_to_date(seconds) %}to_timestamp({{ seconds }})::date{% endmacro %}
{% macro bigquery__unix_to_date(seconds) %}date(timestamp_seconds({{ seconds }})){% endmacro %}
