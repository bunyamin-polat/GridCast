-- Adds a made-up region where everything goes wrong, to see whether the alerts arrive.
-- The real regions are not touched. Remove it with end.sql.
INSERT INTO regions VALUES ('drill', 'DRILL (not real)', 'UTC', 1) ON CONFLICT DO NOTHING;

-- Demand stops 6 days ago, and the forecasts before that were far too high.
INSERT INTO actuals (region, target_time, demand_mwh, naive_mwh, expected_error)
SELECT 'drill', hour, 100, 100, 5
FROM generate_series(date_trunc('day', now()) - interval '14 days',
                     date_trunc('day', now()) - interval '6 days 1 hour', '1 hour') AS hour
ON CONFLICT DO NOTHING;

-- The model fails since 5 days, and there is no forecast for tomorrow.
INSERT INTO forecasts (region, target_time, issue_time, model_version, source, forecast_mwh)
SELECT 'drill', hour, hour - interval '1 day', 'drill',
       CASE WHEN hour > now() - interval '5 days' THEN 'fallback' ELSE 'model' END, 120
FROM generate_series(date_trunc('day', now()) - interval '14 days',
                     date_trunc('day', now()) + interval '23 hours', '1 hour') AS hour
ON CONFLICT DO NOTHING;
