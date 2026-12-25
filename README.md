# GridCast

GridCast forecasts tomorrow's hourly electricity demand for New York.

Every morning at 10:00, a grid planner needs to know how much power the next day will use. GridCast answers with one number per hour, using past demand, weather forecasts and the calendar.

**Status:** early development. Demand and weather data can be downloaded and checked, explored and turned into model inputs. Three models are trained and compared. The final test comes next.

## Data

| Source | Used for |
|---|---|
| [EIA-930](https://www.eia.gov/electricity/gridmonitor/) | Hourly electricity demand |
| [Open-Meteo](https://open-meteo.com/) (CC BY 4.0) | Weather forecasts as they were made at the time |

## Get started

You need [uv](https://docs.astral.sh/uv/) and `make`.

```bash
make setup   # install Python packages and git hooks
make data    # download demand and weather data and check them (about 530 MB)
make backtest # compare the models on 2025
make tune    # search for better model settings (about 3 minutes)
make check   # run lint and tests, the same as CI
make help    # list all commands
```

## What drives demand?

Demand is lowest at mild temperatures and rises when it is hot or cold. It also follows the hour, the day of the week and a few big holidays. See [`notebooks/01_eda.ipynb`](notebooks/01_eda.ipynb) for the charts.

## Results so far

Average error (MAE) on February-December 2025. Average demand in this period is about 17,000 MWh per hour.

| Model | MAE (MWh) | Compared with last week |
|---|---|---|
| Same hour last week | 1,556 | |
| Ridge | 872 | -44% |
| Random Forest | 746 | -52% |
| **XGBoost** | **615** | **-60%** |

These numbers were used to choose the model, so they are a little too good. The final test on 2026 will show the real error.

## No peeking at the future

The forecast for tomorrow is made at 10:00 today. Every model input must be known by then, so demand has to be at least 48 hours old and weather comes from forecasts, not from measurements. A test changes all demand after 10:00 and checks that the inputs stay the same.

## Decisions

Short notes on why things are built this way are in [`docs/adr/`](docs/adr/).
