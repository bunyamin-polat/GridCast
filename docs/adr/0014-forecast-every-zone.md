# 14. Forecast every zone of New York

Status: built, not in use yet, 26 December 2026

**Decision:** there is a new model, `zones`. It is better on 2025, but it lost a first competition on new days, so `two_step` stays in use. We compare them again when there are more new days.

**What it does:** it forecasts each of the 11 zones of the state's grid and adds them up. It works in two steps, like the model before ([decision 12](0012-linear-model-before-xgboost.md)): each zone has its own linear rule, and one XGBoost learns the errors of all rules, with the zone as a label.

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

With `make backtest`, every group of hours improved: holidays from 797 to 631 MWh, the coldest days from 484 to 364, the hottest days from 556 to 519. We also repeated the heat wave test: without the hottest days in the training data, the error on such days fell from 789 to 527 MWh. (Decision 12 has 755 instead of 789, because it is the average forecast of two seeds.)

**Check on new days:** on 2-24 December 2026, the new model had an error of 364 MWh and the model in use 356. So it did not pass the quality gate. With 23 days, this is a tie: the new model was better on 12 of them, and the 95% range of the difference is -20 to +39 MWh. We do not change the model to fit these days, and we do not loosen the gate. December also cannot show the gain on hot days.

**Next step:** the model runs in the background from now on ([decision 16](0016-a-model-in-the-background.md)). Compare again at the end of January 2027: choose `final: zones` for New York and run `make challenge`. That gives about 60 new days if version 6 is still in use. On 1 January, the monthly check can propose a new model. If that one is used, the count starts again and only about 30 days are left.

**Cost:**

- The model uses 116 inputs instead of 48. They are already stored with every forecast.
- The settings of XGBoost were not searched again. We only tried the two in the table.
- Like `two_step`, this is our own class. `gridcast/training/zones.py` must not be moved or renamed while a version of it is in use.

**Zurich** has no zones, so it does not change.
