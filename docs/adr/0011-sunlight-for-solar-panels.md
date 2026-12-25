# 11. Sunlight as a model input

Status: accepted, 25 December 2026

**Decision:** the model gets one new input, `radiation_mean`: the forecast of sunlight on the ground, averaged over all weather points of the region. It comes from the same weather model as before and is also forecast 48 hours ahead.

**Why:** in 2025, the New York forecast for 10:00-15:00 was 735 MWh too high on sunny days, but 109 MWh too low on cloudy days. The likely reason is solar panels on roofs: on a sunny day, homes take less power from the grid.

We first expected that a newer weather forecast would help most. We compared the ideas on the 2025 validation period (MAE in MWh, average of three random seeds):

| Change | New York | Zurich |
|---|---|---|
| None | 539 | 7.29 |
| Newest GFS forecast that is out at 10:00 | 530 | 7.25 |
| Also the European weather model (ECMWF) | 540 | 7.31 |
| Also the German weather model (ICON) | 536 | 7.32 |
| Forecasts made 24 hours ahead, too new to be used | 520 | 7.21 |
| **Sunlight** | **511** | **7.12** |
| Sunlight and a day counter, for the growing number of panels | 549 | 9.99 |
| Sunlight, trained only on data since February 2024 | 569 | 8.51 |

With `make backtest`, New York went from 541 to 510 MWh (-5.8%). The gain is there in every month and is largest in spring.

**Check on new days:** on 2-24 December 2026, which neither model was trained on, the error fell from 419 to 395 MWh. This is not a fully independent check: errors on two sunny middays in that period gave us the idea.

**Zurich gains little:** about 1% (7.27 to 7.21, average of ten seeds). We keep the input there too, because both regions share the same code and it does no harm.

**Limits:** sunny middays in New York are still about 640 MWh too high. Sunlight forecasts only exist since January 2024, so the model has learned from two years of them at most.

**Not done yet:** the newest GFS forecast lowers the error by another 9 MWh in New York. It needs a different rule for each hour of the day, so it is a separate decision.
