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

Click on a name to open its home page.

| Part | Tools |
|---|---|
| **Data and models** | [![Python](https://img.shields.io/badge/Python-3776AB?logo=python&logoColor=white)](https://www.python.org/) [![pandas](https://img.shields.io/badge/pandas-150458?logo=pandas&logoColor=white)](https://pandas.pydata.org/) [![NumPy](https://img.shields.io/badge/NumPy-013243?logo=numpy&logoColor=white)](https://numpy.org/) [![scikit-learn](https://img.shields.io/badge/scikit--learn-F7931E?logo=scikitlearn&logoColor=white)](https://scikit-learn.org/) [![XGBoost](docs/images/tools/xgboost.svg)](https://xgboost.ai/) [![Pandera](docs/images/tools/pandera.svg)](https://pandera.readthedocs.io/) [![Ray](https://img.shields.io/badge/Ray-028CF0?logo=ray&logoColor=white)](https://www.ray.io/) [![Apache Arrow](https://img.shields.io/badge/Apache%20Arrow-000000?logo=apachearrow&logoColor=white)](https://arrow.apache.org/) [![Jupyter](https://img.shields.io/badge/Jupyter-F37626?logo=jupyter&logoColor=white)](https://jupyter.org/) [![Matplotlib](docs/images/tools/matplotlib.svg)](https://matplotlib.org/) |
| **Storage and jobs** | [![PostgreSQL](https://img.shields.io/badge/PostgreSQL-4169E1?logo=postgresql&logoColor=white)](https://www.postgresql.org/) [![dbt](docs/images/tools/dbt.svg)](https://www.getdbt.com/) [![MLflow](https://img.shields.io/badge/MLflow-0194E2?logo=mlflow&logoColor=white)](https://mlflow.org/) [![Prefect](https://img.shields.io/badge/Prefect-070E10?logo=prefect&logoColor=white)](https://www.prefect.io/) |
| **API and web page** | [![FastAPI](https://img.shields.io/badge/FastAPI-009688?logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/) [![Pydantic](https://img.shields.io/badge/Pydantic-E92063?logo=pydantic&logoColor=white)](https://pydantic.dev/) [![Uvicorn](docs/images/tools/uvicorn.svg)](https://uvicorn.dev/) [![HTTPX](docs/images/tools/httpx.svg)](https://www.python-httpx.org/) [![React](https://img.shields.io/badge/React-61DAFB?logo=react&logoColor=black)](https://react.dev/) [![TypeScript](https://img.shields.io/badge/TypeScript-3178C6?logo=typescript&logoColor=white)](https://www.typescriptlang.org/) [![Vite](https://img.shields.io/badge/Vite-9135FF?logo=vite&logoColor=white)](https://vite.dev/) [![Node.js](https://img.shields.io/badge/Node.js-5FA04E?logo=nodedotjs&logoColor=white)](https://nodejs.org/) |
| **Watching** | [![Grafana](https://img.shields.io/badge/Grafana-F46800?logo=grafana&logoColor=white)](https://grafana.com/) [![Loki](docs/images/tools/loki.svg)](https://grafana.com/oss/loki/) [![Alloy](docs/images/tools/alloy.svg)](https://grafana.com/oss/alloy-opentelemetry-collector/) [![Prometheus](https://img.shields.io/badge/Prometheus-E6522C?logo=prometheus&logoColor=white)](https://prometheus.io/) [![Telegram](https://img.shields.io/badge/Telegram-26A5E4?logo=telegram&logoColor=white)](https://telegram.org/) |
| **Running** | [![Docker](https://img.shields.io/badge/Docker-6172FF?logo=docker&logoColor=white)](https://www.docker.com/) [![Kubernetes](https://img.shields.io/badge/Kubernetes-326CE5?logo=kubernetes&logoColor=white)](https://kubernetes.io/) [![kind](docs/images/tools/kind.svg)](https://kind.sigs.k8s.io/) [![Terraform](https://img.shields.io/badge/Terraform-844FBA?logo=terraform&logoColor=white)](https://developer.hashicorp.com/terraform) [![AWS](docs/images/tools/aws.svg)](https://aws.amazon.com/) [![GitHub Actions](https://img.shields.io/badge/GitHub%20Actions-2088FF?logo=githubactions&logoColor=white)](https://github.com/features/actions) |
| **Quality and docs** | [![uv](https://img.shields.io/badge/uv-DE5FE9?logo=uv&logoColor=white)](https://docs.astral.sh/uv/) [![Ruff](https://img.shields.io/badge/Ruff-D7FF64?logo=ruff&logoColor=black)](https://docs.astral.sh/ruff/) [![pytest](https://img.shields.io/badge/pytest-0A9EDC?logo=pytest&logoColor=white)](https://docs.pytest.org/) [![pre-commit](https://img.shields.io/badge/pre--commit-FAB040?logo=precommit&logoColor=black)](https://pre-commit.com/) [![Vitest](https://img.shields.io/badge/Vitest-6e9f18?logo=vitest&logoColor=white)](https://vitest.dev/) [![Testing Library](https://img.shields.io/badge/Testing%20Library-E33332?logo=testinglibrary&logoColor=white)](https://testing-library.com/) [![Oxlint](https://img.shields.io/badge/Oxlint-0b7a75?logo=oxc&logoColor=white)](https://oxc.rs/) [![Locust](https://img.shields.io/badge/Locust-B8EE4B?logo=locust&logoColor=black)](https://locust.io/) [![Dependabot](https://img.shields.io/badge/Dependabot-025E8C?logo=dependabot&logoColor=white)](https://github.com/dependabot) [![Material for MkDocs](https://img.shields.io/badge/Material%20for%20MkDocs-526CFE?logo=materialformkdocs&logoColor=white)](https://squidfunk.github.io/mkdocs-material/) |

Smaller helpers are listed in [`pyproject.toml`](pyproject.toml) and [`web/package.json`](web/package.json). All names and logos belong to their owners.

## Try it

You need [uv](https://docs.astral.sh/uv/), `make` and Docker.

```bash
git clone https://github.com/bunyamin-polat/GridCast.git && cd GridCast
make setup     # uv sync, and the git hooks
make data      # download demand and weather (about 45 MB)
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
