# 12. A linear model before XGBoost

Status: accepted, 26 December 2026

**Decision:** there is a new model, `two_step`. First, a linear model learns the general rule, such as "each degree above 17 °C adds this much demand". Then XGBoost learns the errors of the linear model. New York uses it for new models. Zurich follows when there are enough new days to test it.

**Why:** XGBoost cannot go beyond what it has seen. At a record 40 °C, it answers as if it were 35 °C. In a record heat wave the forecast would be too low, exactly when it matters most. The linear rule keeps rising.

We tested this in two ways on 2025 (MAE in MWh, for the average forecast of two to five random seeds). For the heat wave, we removed the hottest 3% of all days from the training data and then forecast the days of 2025 that were as hot.

| | New York, before | New York, two steps | Zurich, before | Zurich, two steps |
|---|---|---|---|---|
| All days | 508 | **486** | 7.18 | **6.72** |
| Hottest 5% of days | 622 | **559** | 10.25 | **8.43** |
| Heat wave, never seen | 818 | **755** | 11.75 | **8.96** |
| Heat wave, average error from 16:00 to 21:00 | -834 | +506 | -9.02 | -6.07 |

It helps on normal days too, because XGBoost only has to learn the details.

**Where it is worse:** in New York in June (+12%), August (+3%) and December (+4%). In Zurich on the coldest days (6.4 to 7.1) and in December (+2%). The gain in New York is not certain: the 95% range is 1 to 43 MWh.

**Check on new days:** on 2-24 December 2026, which neither model was trained on, the error in New York fell from 395 to 356 MWh. The new model was better on 16 of 23 days. December says nothing about heat, so the gain in summer still has to be shown.

**Other options:**

- XGBoost plus a fixed amount per degree above the hottest day: the best in the heat wave test for New York (729), but no gain on normal days.
- The average of XGBoost and a linear model: clearly worse everywhere.

**Cost:** this is our own class, not one from a library. MLflow stores its name and place with every version, so `gridcast/training/two_step.py` must not be moved or renamed while such a version is in use. The running services need the new code before such a model is promoted. The other way round, an older image cannot load it: run `make rollback` on the model before going back to an older image.
