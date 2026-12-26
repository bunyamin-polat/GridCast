# GridCast

GridCast forecasts tomorrow's hourly electricity demand for two very different grids: the state of New York and the city of Zurich.

Every morning at 10:00, a grid planner needs to know how much power the next day will use. GridCast answers with one number per hour, using past demand, weather forecasts and the calendar.

**Status:** early development. Demand and weather data can be downloaded and checked, explored and turned into model inputs. The model is trained, tested and passes its quality gate. Training runs and model versions are recorded in MLflow. One command forecasts tomorrow and stores it. Stored forecasts can be compared with actual demand. With 28 new days, a new model can compete with the one in use. All of this can run on a schedule, and an API serves the forecast. A web page shows it to everyone. Everything runs in Docker.

## Data

| Source | Used for |
|---|---|
| [NYISO](https://www.nyiso.com/load-data), the operator of New York's grid | Hourly electricity demand of the state and its 11 zones |
| [ewz / Stadt Zürich](https://data.stadt-zuerich.ch/dataset/ewz_stromabgabe_netzebenen_stadt_zuerich) (CC0) | Electricity use of the city of Zurich |
| [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) | Weather forecasts as they were made at the time |

## Regions

Each region has its own settings file in [`configs/regions/`](configs/regions/), its own model and its own forecasts. The rest of the system is shared.

| Key | Region |
|---|---|
| `new_york` | New York State |
| `zurich` | City of Zurich |

Commands use New York unless you say otherwise, for example `make forecast REGION=zurich`.

## Get started

You need [uv](https://docs.astral.sh/uv/), `make` and Docker. Node 22 is only needed to work on the web page.

```bash
make setup   # install Python packages and git hooks
make data    # download demand and weather data and check them (about 30 MB)
make backtest # compare the models on 2025
make tune    # search for better model settings (about 3 minutes)
make search  # a longer search for the model of all zones, with Ray (about 10 minutes)
make up      # start Postgres, MLflow (localhost:5001), Prefect (localhost:4200) and Grafana (localhost:3000)
make train   # train the final model, test it, run the quality gate and record it
make promote # put the model that passed the gate in use, and forecast tomorrow with it
make forecast # forecast tomorrow and store it in Postgres
make backfill # forecast past days without a forecast, as if it were that morning
make compare  # compare stored forecasts with actual demand
make retrain  # check the model on new data and let a new one compete
make challenge # compare changed features or settings with the model in use
make shadow   # let a second model forecast in the background
make backup   # save forecasts, models and raw data, see the runbook
make schedule # run the jobs below on time, until you stop it
make api      # start the API on http://localhost:8000
make start    # run everything in Docker: services, API and scheduled jobs
make stop     # stop the API and the scheduled jobs
make check   # run lint and tests of the Python code
make check-web # run lint, tests and build of the web page
make help    # list all commands
```

## What drives demand?

Demand is lowest at mild temperatures and rises when it is hot or cold. It also follows the hour, the day of the week and a few big holidays. See [`notebooks/01_eda.ipynb`](notebooks/01_eda.ipynb) for the charts.

## Results

Both models were tested once on January-November 2026, a period they had never seen.

| | New York State | City of Zurich |
|---|---|---|
| Average demand per hour | 17,000 MWh | 300 MWh |
| **Average error of GridCast** | **688 MWh (4.0%)** | **8.0 MWh (2.6%)** |
| Error of the simple forecast | 1,670 MWh (9.5%) | 18.2 MWh (6.0%) |
| What makes it hard | Air conditioning, a large area | Data that is a week late, local holidays |

The simple forecast is the same hour in the newest week that is known: last week in New York, two weeks ago in Zurich.

### New York

Average error (MAE) in MWh. Average demand is about 17,000 MWh per hour.

| Hours | Same hour last week | GridCast | Change |
|---|---|---|---|
| **All** | 1,670 | **688** | **-59%** |
| Peak hours (16:00-20:00) | 1,854 | 736 | -60% |
| Weekends | 1,457 | 689 | -53% |
| Holidays (5 days) | 3,278 | 713 | -78% |
| Hottest days (17 days) | 3,645 | 1,292 | -65% |
| Coldest days (17 days) | 1,640 | 972 | -41% |

This is the final test on January-November 2026. The model was chosen on 2025 data, before the test period was used.

The grid operator's own forecast is better: its error is 460 MWh. It is published between 07:00 and 08:30 on the day before, so it does not know more than we do at 10:00. We only use it to compare.

See [`notebooks/02_results.ipynb`](notebooks/02_results.ipynb) for the errors by month and for what the model looks at.

**Newer version:** the model now uses the weather of all 11 zones of the state's grid, not only New York City. On the 2025 validation period this lowered the error from 615 to 541 MWh, mostly in summer. On 2-23 December 2026, days that no model had seen, the old and the new version were equal (397 and 394 MWh).

It also knows how much sunlight is expected, because solar panels on roofs lower the demand on sunny days. This lowered the error on the 2025 validation period again, from 541 to 510 MWh ([decision 11](docs/adr/0011-sunlight-for-solar-panels.md)).

The version in use since 26 December 2026 has two steps: a linear model learns how much demand rises per degree, and XGBoost learns the rest. Its forecast keeps rising on days that are hotter than any it has seen. In a test of such a heat wave, this lowered the error from 818 to 755 MWh. The error on all of 2025 went from 510 to 487 MWh, and on 2-24 December 2026 from 395 to 356 MWh ([decision 12](docs/adr/0012-linear-model-before-xgboost.md)). The table above is from the first version, because the final test is only used once.

### Zurich

The city publishes its electricity data about a week late, so the model works without the last 8 days. It also learned some local habits: use falls on the Mondays of Sechseläuten and Knabenschiessen, on 2 January, and in the week after Christmas. See [decision 7](docs/adr/0007-zurich-with-late-data.md).

**Known limits:** the model depends on the weather forecast. The Zurich model would probably forecast too little in a record heat wave, until it also gets the two steps from above.

## No peeking at the future

The forecast for tomorrow is made at 10:00 today. Every model input must be known by then, so demand has to be at least 48 hours old and weather comes from forecasts, not from measurements. A test changes all demand after 10:00 and checks that the inputs stay the same.

## Web page

Run `make start` and open http://localhost:8000. The page is made for people who know nothing about the project:

- When will the region use the most electricity tomorrow, and how much?
- What would change if it were colder or warmer?
- What did we forecast for a past day or week, and what really happened?
- How good were the last forecasts, next to a simple rule?
- How is a forecast made? With links to the code and the test results.

The page is written in React and TypeScript, in [`web/`](web/). The API serves it, so there is no extra service. All region texts are in `web/src/text.ts`. To work on it with live updates, run `make web-dev` next to the API.

## API

Start it with `make start` or `make api` and try it on http://localhost:8000/docs.

```bash
# Tomorrow's forecast, or any stored day with ?date=2026-12-26
curl localhost:8000/forecast

# What if the whole day were 10 °C colder?
curl -X POST localhost:8000/scenario -H 'content-type: application/json' \
  -d '{"date": "2026-12-26", "temperature_change_c": -10}'

# Can the API answer right now?
curl localhost:8000/health

# How good were the last forecasts? (at most 14 days)
curl 'localhost:8000/performance?region=zurich'

# Forecast and real use of up to 28 past days
curl 'localhost:8000/history?region=zurich'

# Which regions are there?
curl localhost:8000/regions
```

The API reads stored forecasts, so `/forecast` works even when no model can be loaded. It notices a promoted model within about a minute, without a restart.

`make load-test` sends 100 requests per second for one minute. On a laptop, 99% of the `/forecast` answers took less than 67 to 110 ms, depending on what else was running, and no request failed.

## Kubernetes

The API can also run in a small Kubernetes cluster on your own computer. You need [kind](https://kind.sigs.k8s.io/) and `kubectl`.

```bash
make cluster        # start the cluster and the API on http://localhost:8080
make cluster-deploy # put a new version into the cluster, without a break
make canary         # give a new version a part of the requests first, and only keep it when it is good
make cluster-drill  # delete a pod, change the version and break one, and count failed requests
make cluster-load   # keep the pods busy and watch the cluster start more of them
make cluster-search # run a small search for better settings with Ray in the cluster
make cluster-down   # remove the cluster (the data stays)
```

In the drill, no request failed, and going back to the old version took less than 10 seconds. GridCast does not need Kubernetes at its size, see [decision 15](docs/adr/0015-the-api-on-kubernetes.md). To look around yourself, use `kubectl --kubeconfig .kube/config get pods`.

## Daily schedule

New York time. The computer must be on, with `make start` running (or `make up` and `make schedule`).

| Time | Job |
|---|---|
| 10:00 | Forecast tomorrow |
| 11:30 | Compare stored forecasts with actual demand |
| 12:00 on the 1st of the month | Check whether a new model is better |

## When something breaks

There is always a forecast for tomorrow:

| Problem | What happens |
|---|---|
| Yesterday's demand is late | The hours are filled with the day before |
| The demand source is down | The last downloaded file is used |
| MLflow is down | The last saved copy of the model is used |
| No weather, no model, or an impossible result | The forecast is "same hour last week", marked as `fallback` |

## New data, new model?

`make retrain` checks the model in use on the newest days. Once there are 28 of them, a new model competes with it week by week. Neither model has seen the week it forecasts. If the new model passes the quality gate and is at least as good, a person decides whether to use it.

A new idea can also run in the background first. `make shadow` trains a second model that forecasts every morning, without showing the result. The dashboard compares it with the model in use ([decision 16](docs/adr/0016-a-model-in-the-background.md)).

## Dashboard

Open http://localhost:3000/d/gridcast to see both regions at a glance:

- Is tomorrow's forecast ready, and does it come from the model?
- How large was the error on the last days, next to the simple forecast?
- Is the demand data late, and how late was it on each day?
- How good is the model that runs in the background?
- How fast is the API, and does it have errors?

The numbers about forecasts are updated by the daily `compare` job.

## Alerts

GridCast can send a message to your phone with Telegram: when there is no forecast, the model fails often, the error is high, data is late, or a new model waits for your decision. [What to do when an alert arrives](docs/runbook.md) also explains how to connect Telegram.

## Logs

All services write to one place. Open http://localhost:3000/d/gridcast-logs to see what is running and what went wrong. The "Problems" box shows each error with its reason, for example that the weather service could not be reached. Logs are kept for 30 days.

Only services in Docker are included. Commands that you run yourself, such as `make forecast`, only write to your terminal.

## From code to a running image

- **Every pull request:** lint, tests, database tests, web page tests, and a check of the running Docker image, also in Kubernetes.
- **When the model can change:** a comment shows its error before and after, on the 2025 validation period.
- **Every merge:** the image is built, tested and published as `ghcr.io/bunyamin-polat/gridcast`, with the commit as its tag. An older tag is the way back when a release is bad.

## Decisions

Short notes on why things are built this way are in [`docs/adr/`](docs/adr/).

## License

The code has the [MIT license](LICENSE). The data belongs to its sources and has their conditions.
