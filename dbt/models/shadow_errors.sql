select
    region,
    (target_time at time zone timezone)::date  as day,
    shadow.model_version                       as shadow_version,
    count(*)                                   as hours,
    avg(demand_mwh)                            as average_demand,
    avg(abs(best.forecast_mwh - demand_mwh))   as model_error,
    avg(abs(shadow.forecast_mwh - demand_mwh)) as shadow_error
from {{ source('gridcast', 'shadow_forecasts') }} as shadow
join {{ ref('best_forecasts') }} as best using (region, target_time, issue_time)
join {{ source('gridcast', 'actuals') }} using (region, target_time)
join {{ source('gridcast', 'regions') }} using (region)
where demand_mwh is not null and best.source = 'model'
group by 1, 2, 3
