{#
  The issue time is always 10:00 the day before, so the day itself begins 14 hours later. A forecast
  that was saved after that is a calculation about the past, not what we really said.
  The program uses the same rule: IN_TIME in src/gridcast/adapters/forecast_store.py.
#}
{% macro made_in_time() -%}
saved_at < issue_time + interval '14 hours'
{%- endmacro %}
