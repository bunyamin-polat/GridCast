# Decisions

Short notes on why things are built this way. Each one says what we decided, why, what we measured, and what it costs. An old note is never deleted. When we change our mind, a new one says so.

## Data

| | Decision |
|---|---|
| 1 | [Date range and split](0001-date-range-and-split.md) |
| 3 | [Train on data from April 2021](0003-train-on-older-data.md) |
| 6 | [Weather for the whole state of New York](0006-weather-for-the-whole-state.md) |
| 7 | [Forecasting Zurich with data that is a week late](0007-zurich-with-late-data.md) |
| 11 | [Sunlight as a model input](0011-sunlight-for-solar-panels.md) |
| 13 | [New York demand from the grid operator](0013-new-york-demand-from-the-grid-operator.md) |
| 25 | [The newest weather forecast at 10:00](0025-the-newest-weather-at-10.md) |

## Models

| | Decision |
|---|---|
| 2 | [Comparing models after retraining](0002-comparing-models-after-retraining.md) |
| 5 | [Several regions in one system](0005-several-regions.md) |
| 9 | [How we notice that the data has changed](0009-drift.md) |
| 12 | [A linear model before XGBoost](0012-linear-model-before-xgboost.md) |
| 14 | [Forecast every zone of New York](0014-forecast-every-zone.md) |
| 16 | [A model that forecasts in the background](0016-a-model-in-the-background.md) |
| 18 | [Ray for the search of better settings](0018-ray-for-the-search.md) |
| 20 | [What error is normal for a model](0020-what-error-is-normal.md) |
| 21 | [A range around the forecast](0021-a-range-around-the-forecast.md) |

## Running it

| | Decision |
|---|---|
| 4 | [No separate object store on the local computer](0004-no-separate-object-store.md) |
| 8 | [All logs in one place with Loki](0008-logs-in-loki.md) |
| 10 | [The API serves the web page](0010-web-page-in-the-api.md) |
| 15 | [The API can also run on Kubernetes](0015-the-api-on-kubernetes.md) |
| 17 | [A new version gets few requests first](0017-a-new-version-gets-few-requests-first.md) |
| 19 | [A real forecast never changes](0019-a-real-forecast-never-changes.md) |
| 22 | [The whole project on one server in AWS](0022-the-whole-project-on-one-server.md) |
| 23 | [A website made from the code](0023-a-website-from-the-code.md) |
| 24 | [dbt for the views in Postgres](0024-dbt-for-the-views.md) |
| 26 | [Zensical builds the website](0026-zensical-builds-the-website.md) |
| 27 | [Build the image once and run it everywhere](0027-build-once-run-everywhere.md) |
