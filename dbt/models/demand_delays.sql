with checks as (
    select
        region,
        checked_at,
        (checked_at at time zone timezone)::date                            as day,
        ((newest_hour + interval '1 hour') at time zone timezone)::date - 1 as newest_day
    from {{ source('gridcast', 'demand_arrivals') }}
    join {{ source('gridcast', 'regions') }} using (region)
    -- More data can still arrive before the forecast, so earlier checks do not count.
    where (checked_at at time zone timezone)::time >= '10:00'
)

select distinct on (region, day)
    region,
    day,
    checked_at,
    day - newest_day as days_behind
from checks
order by region, day, checked_at
