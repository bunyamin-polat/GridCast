# GridCast

[![CI](https://github.com/bunyamin-polat/GridCast/actions/workflows/ci.yml/badge.svg)](https://github.com/bunyamin-polat/GridCast/actions/workflows/ci.yml)

GridCast forecasts tomorrow's electricity demand, hour by hour, for two very different grids: the state of New York and the city of Zurich.

Every morning at 10:00, a grid planner needs to know how much power the next day will use. GridCast answers with one number per hour and a likely range. It runs by itself: it collects the data, makes the forecast, checks it against reality and sends an alert when something is wrong.

![The web page with tomorrow's forecast for New York](docs/images/page.png)

## How good is it?

Average error per hour. The simple forecast is the same hour in the newest week that is known: last week in New York, two weeks ago in Zurich.

| | New York State | City of Zurich |
|---|---|---|
| Average demand per hour | 17,100 MWh | 294 MWh |
| **GridCast on 2025** | **486 MWh (2.8%)** | **7.2 MWh (2.4%)** |
| Simple forecast on 2025 | 1,556 MWh (9.1%) | 16.0 MWh (5.4%) |
| GridCast on new days in December 2026 | 360 MWh (24 days) | 8.2 MWh (11 days) |
| Simple forecast on the same days | 850 MWh | 8.8 MWh |

We used 2025 to choose the models, so these errors are a little too low. The fair test was January to November 2026, a period the first version had never seen: **688 MWh (4.0%)** for New York and **8.0 MWh (2.6%)** for Zurich, less than half the error of the simple forecast (1,670 and 18.2 MWh). We only use this period once, so there is no such number for the newer New York model.

The grid operator of New York publishes its own forecast. In that test it was better than ours: 460 MWh. On 2 to 24 December 2026, our current model was better: 357 against 391 MWh. We only compare with it and do not use it as an input.

## How it works

```mermaid
flowchart LR
    sources["Demand: NYISO, ewz<br>Weather: Open-Meteo"] --> jobs
    subgraph jobs["Daily jobs (Prefect)"]
        forecast["10:00<br>forecast tomorrow"]
        compare["11:30<br>compare with reality"]
        retrain["Monthly<br>a new model competes"]
    end
    models[("MLflow<br>models and results")] --> forecast
    retrain -- "wins: a person decides" --> models
    forecast --> db[("Postgres")]
    compare --> db
    db --> api["FastAPI"] --> page["Web page"]
    db --> grafana["Grafana"] --> phone["Alerts on the phone"]
```

- **The model** has two steps for New York: a linear model learns how much demand rises per degree, XGBoost learns the rest. Zurich uses XGBoost alone.
- **No peeking:** a model input must be known at 10:00 the day before. Demand is at least 48 hours old, and weather comes from old forecasts, not from measurements. A test checks this.
- **There is always a forecast.** When the weather service, the model or MLflow is down, a saved copy or a simple rule takes over.
- **A new model has to earn its place.** It must beat the simple forecast by 10% and be at least as good as the current model, on days neither has seen. It can also run in the background first.
- **What we said stays.** A forecast that was made in time is never replaced later.

## What is inside

| Part | Tools |
|---|---|
| Model | XGBoost, scikit-learn, pandas, Pandera, Ray for the search of settings |
| Models and jobs | MLflow, Prefect, Postgres |
| Web | FastAPI, React, TypeScript |
| Watching | Grafana, Loki, Prometheus, Telegram |
| Running | Docker Compose, a small Kubernetes cluster with kind, GitHub Actions, Terraform for AWS |

## Try it

You need [uv](https://docs.astral.sh/uv/), `make` and Docker.

```bash
make setup     # install the packages
make data      # download demand and weather (about 30 MB)
make up        # start Postgres, MLflow, Prefect and Grafana
make train     # train, test and record a model
make promote   # put it in use and forecast tomorrow
make start     # run everything, then open http://localhost:8000
```

Add `REGION=zurich` to `data`, `train` and `promote` for the second region. `make help` lists all commands.

## Read more

- [Guide](docs/guide.md): all commands, the API, the dashboard, Kubernetes
- [Run it in your own AWS account](docs/guide.md#in-your-own-aws-account): the whole project on one server, for about 2 dollars a day. We [tried it](docs/adr/0022-the-whole-project-on-one-server.md) and deleted it again, so there is no public address
- [Runbook](docs/runbook.md): what to do when an alert arrives, and backups
- [Decisions](docs/adr/): short notes on why things are built this way, with the numbers behind them
- Notebooks: [what drives demand](notebooks/01_eda.ipynb), and [what the model looks at](notebooks/02_results.ipynb)

## Data and license

| Source | Used for |
|---|---|
| [NYISO](https://www.nyiso.com/load-data), the operator of New York's grid | Hourly demand of the state and its 11 zones |
| [ewz / Stadt Zürich](https://data.stadt-zuerich.ch/dataset/ewz_stromabgabe_netzebenen_stadt_zuerich) (CC0) | Electricity use of the city of Zurich |
| [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) | Weather forecasts as they were made at the time |

The code has the [MIT license](LICENSE). The data belongs to its sources and has their conditions.
