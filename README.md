<div align="center">

<img src="docs/images/logo.svg" width="72" alt="">

# GridCast

**Tomorrow's electricity demand, hour by hour, for New York State and the city of Zurich.**

[![CI](https://github.com/bunyamin-polat/GridCast/actions/workflows/ci.yml/badge.svg)](https://github.com/bunyamin-polat/GridCast/actions/workflows/ci.yml)
[![CD](https://github.com/bunyamin-polat/GridCast/actions/workflows/cd.yml/badge.svg)](https://github.com/bunyamin-polat/GridCast/actions/workflows/cd.yml)
![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB?logo=python&logoColor=white)
[![License: MIT](https://img.shields.io/badge/License-MIT-1257b0.svg)](LICENSE)

[Results](#how-good-is-it) · [How it works](#how-it-works) · [Try it](#try-it) · [Guide](docs/guide.md) · [Decisions](docs/adr/) · [Website](https://bunyamin-polat.github.io/GridCast/)

<img src="docs/images/page.png" width="880" alt="The web page: New York State will use the most electricity at 18:00, with a curve for all 24 hours and a likely range around it">

</div>

<br>

Every morning at 10:00, a grid planner needs to know how much power the next day will use. GridCast answers with one number per hour and a likely range.

It is a complete machine learning system, not only a model. It collects the data, makes the forecast, checks it against reality, trains its own successor and sends a message when something is wrong.

## How good is it?

Average error on 2025, as a share of demand. The simple forecast is the same hour in the newest week that is known.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/results-dark.svg">
  <img src="docs/images/results-light.svg" width="880" alt="New York: GridCast 2.8%, simple forecast 9.1%. Zurich: GridCast 2.4%, simple forecast 5.4%">
</picture>

| | New York State | City of Zurich |
|---|---|---|
| Average demand per hour | 17,100 MWh | 294 MWh |
| New days in December 2026 | **360 MWh**, simple forecast 850 (24 days) | **8.2 MWh**, simple forecast 8.8 (11 days) |
| One fair test, January to November 2026 | **688 MWh**, simple forecast 1,670 | **8.0 MWh**, simple forecast 18.2 |
| Real values inside the likely range (80% wanted) | 84% on new days | 82% on new days |

<details>
<summary><b>How to read these numbers</b></summary>

- We used 2025 to choose the models, so the errors on 2025 are a little too low.
- The fair test used a period that the first version of each model had never seen. We only use it once, so there is no such number for the newer New York model.
- The grid operator of New York publishes its own forecast. In the fair test it was better than ours: 460 MWh. On 2 to 24 December 2026, our current model was better: 357 against 391 MWh. We only compare with it and do not use it as an input.

</details>

## How it works

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/architecture-dark.svg">
  <img src="docs/images/architecture-light.svg" width="880" alt="Data from NYISO, ewz and Open-Meteo goes into three scheduled jobs. They use MLflow and Postgres. The web page and Grafana show the results">
</picture>

- **No peeking.** Every model input must be known at 10:00 the day before. A test changes all demand after that moment and checks that the inputs stay the same.
- **Always a forecast.** When the weather service, the model or MLflow is down, a saved copy or a simple rule takes over.
- **A new model has to earn its place.** It must beat the simple forecast by 10% and be at least as good as the current model, on days neither has seen. Then a person decides.
- **What we said stays.** A forecast that was made in time is never replaced later.

The model for New York has two steps: a linear model learns how much demand rises per degree, and XGBoost learns the rest. Zurich uses XGBoost alone.

<img src="docs/images/dashboard.png" width="880" alt="The dashboard: both regions are ready, and the forecast follows the real demand over 14 days">

## Tested by breaking it

| We did this | What happened |
|---|---|
| Killed the API on the server | It answered again after 8 seconds |
| Restarted the whole server | All 9 services were back after 37 seconds |
| Switched off MLflow | The forecast used the saved copy of the model |
| Deleted a pod in Kubernetes, and put a broken version there | No request failed |
| Deleted the stored forecasts | The backup brought back the same numbers. CI repeats this on every pull request |
| Let the time of the cloud server run out | It deleted itself, together with its disk |

## Built with

| Part | Tools |
|---|---|
| **Model** | XGBoost · scikit-learn · pandas · Pandera · Ray |
| **Models and jobs** | MLflow · Prefect · Postgres · dbt |
| **Web** | FastAPI · React · TypeScript |
| **Watching** | Grafana · Loki · Prometheus · Telegram |
| **Running** | Docker Compose · Kubernetes · Terraform · AWS · GitHub Actions |

## Try it

You need [uv](https://docs.astral.sh/uv/), `make` and Docker.

```bash
git clone https://github.com/bunyamin-polat/GridCast.git && cd GridCast
make setup     # uv sync, and the git hooks
make data      # download demand and weather (about 30 MB)
make up        # start Postgres, MLflow, Prefect and Grafana
make train     # train, test and record a model
make promote   # put it in use and forecast tomorrow
make start     # run everything, then open http://localhost:8000
```

Add `REGION=zurich` to `data`, `train` and `promote` for the second region.

**In the cloud:** `make cloud-up` runs all of it on one server in your own AWS account, for about 2 dollars a day, and `make cloud-down` deletes it again. [How to do it](docs/guide.md#in-your-own-aws-account). We tried it and deleted it, so there is no public address.

## Find your way

| Read this | To learn |
|---|---|
| [Guide](docs/guide.md) | How to use it: all commands, the API, the dashboard, Kubernetes and AWS |
| [Decisions](docs/adr/) | Why things are built this way: short notes, with the numbers behind them |
| [Runbook](docs/runbook.md) | What to do when an alert arrives, and backups |
| [Website](https://bunyamin-polat.github.io/GridCast/) | All of the above, and a description of every part of the code |
| [What drives demand?](notebooks/01_eda.ipynb) | How the two regions differ, in charts |
| [What do the models look at?](notebooks/02_results.ipynb) | The errors by month, the hardest week, and the effect of the weather |

```text
src/gridcast/   core: pure logic, no files and no network
                adapters: everything outside, such as Postgres, MLflow and the data sources
                training, inference, serving, jobs
pipelines/      the schedule and the search for better settings
dbt/            the views in Postgres that show how good the forecasts are
configs/        shared settings, and one file per region
web/            the web page
deploy/         Docker Compose · Kubernetes · AWS · backups
tests/          unit · data · model · integration · load
```

## Data and license

Demand comes from [NYISO](https://www.nyiso.com/load-data) (New York) and [ewz / Stadt Zürich](https://data.stadt-zuerich.ch/dataset/ewz_stromabgabe_netzebenen_stadt_zuerich) (CC0). Weather comes from [Open-Meteo](https://open-meteo.com/) (CC BY 4.0), as it was forecast at the time.

The code has the [MIT license](LICENSE). The data belongs to its sources and has their conditions.
