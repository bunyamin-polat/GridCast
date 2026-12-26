# 14. Forecast every zone of New York

Status: accepted, 26 December 2026

**Decision:** the new model `zones` forecasts each of the 11 zones of the state's grid and adds them up. It works in two steps, like the model before ([decision 12](0012-linear-model-before-xgboost.md)): each zone has its own linear rule, and one XGBoost learns the errors of all rules, with the zone as a label.

**Why:** the zones are very different. New York City uses a third of the state's electricity and depends on air conditioning. Buffalo is much smaller and much colder. A model that only sees the total has to guess which weather matters where.

We compared the ideas on the 2025 validation period (MAE in MWh, average of two random seeds):

| Model | Error |
|---|---|
| Only the total, as before | 486 |
| 11 separate models, each with the weather of all zones | 477 |
| 11 separate models, each with its own weather | 461 |
| One XGBoost for all zones, 800 trees | 445 |
| **One XGBoost for all zones, 2000 larger trees** | **435** |

One model is better than 11, because the zones can learn from each other. It is also faster to train. It has 11 times the data, so it can use more trees.

With `make backtest`, every group of hours improved: holidays from 797 to 631 MWh, the coldest days from 484 to 364, the hottest days from 556 to 519. We also repeated the heat wave test: without the hottest days in the training data, the error on such days fell from 789 to 527 MWh.

**Cost:**

- Each hour now has 123 inputs instead of 48. They are stored with every forecast.
- The settings of XGBoost were not searched again. We only tried the two in the table.
- Like `two_step`, this is our own class. `gridcast/training/zones.py` must not be moved or renamed while a version of it is in use.

**Zurich** has no zones, so it does not change.
