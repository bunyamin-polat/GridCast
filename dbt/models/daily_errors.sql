-- All errors use the same hours.
select
    region,
    (target_time at time zone timezone)::date as day,
    count(*)                                  as hours,
    avg(demand_mwh)                           as average_demand,
    avg(abs(forecast_mwh - demand_mwh))       as model_error,
    avg(abs(naive_mwh - demand_mwh))          as naive_error,
    avg(abs(operator_mwh - demand_mwh))       as operator_error,
    bool_or(source = 'fallback')              as used_fallback,
    avg(expected_error)                       as expected_error,
    -- Not a distance: above zero, the forecasts were too high.
    avg(forecast_mwh - demand_mwh)            as model_bias
from {{ source('gridcast', 'actuals') }}
join {{ ref('best_forecasts') }} using (region, target_time)
join {{ source('gridcast', 'regions') }} using (region)
where demand_mwh is not null
group by 1, 2
