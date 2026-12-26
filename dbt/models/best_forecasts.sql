-- A forecast that was made in time always wins, so the past never changes. Then a model forecast
-- wins over the fallback, then the newest one.
select distinct on (region, target_time)
    region,
    target_time,
    forecast_mwh,
    source,
    model_version,
    issue_time,
    saved_at,
    problem
from {{ source('gridcast', 'forecasts') }}
order by
    region,
    target_time,
    ({{ made_in_time() }}) desc,
    (source = 'model') desc,
    saved_at desc
