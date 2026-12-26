# 25. The newest weather forecast at 10:00

Status: accepted, 26 December 2026

**Decision:** for New York, a new model gets the newest weather forecast that is already published at 10:00, for each hour of tomorrow. Before, every hour used the forecast from 48 hours earlier. Zurich stays with the forecast from 48 hours earlier.

**How it works:** the weather model GFS starts four times a day, at 00:00, 06:00, 12:00 and 18:00 UTC. A run is complete about 6.5 hours after its start, and we count with 7. When we forecast at 10:00 in New York, the newest complete run is the one from 06:00 UTC. The source gives us two forecasts for each hour, from one and from two days before it:

| Hours of tomorrow, New York in winter | Forecast from one day before | We use |
|---|---|---|
| 00:00-06:00 | Started at 00:00 or 06:00 UTC today, published in time | One day before |
| 07:00-23:00 | Starts at 12:00 UTC or later, not there at 10:00 | Two days before |

In summer it is one hour more. Sunlight has the time stamp of the hour after it, so it is one hour less.

**Why:** we measured it on the 2025 validation period (MAE in MWh).

| Model | 48 hours earlier | Newest at 10:00 | One day before for all hours, too new to be used |
|---|---|---|---|
| New York, `two_step` (three seeds) | 486 | **475** | 457 |
| New York, `zones` (one seed) | 436 | **416** | 390 |
| Zurich, `two_step` (three seeds) | 6.74 | 6.70 | 6.69 |

For New York, the gain is more than luck with every seed: the 95% ranges end between -1 and -6 MWh. With `make backtest`, `two_step` got better on holidays (797 to 750), at peak hours (497 to 480) and on weekends (499 to 486), but worse on the 17 hottest days (556 to 568). `zones` got better on those too (519 to 510).

**Why not Zurich:** the gain is 0.04 MWh, or 0.6%, and it can be zero. Even weather that is too new to be used would only bring 0.05. The city does not need a newer weather forecast. Its problem is demand data that comes a week late.

**Every model keeps its own weather.** A model that learned from one kind of forecast must not suddenly get the other. So the choice is stored with each model, as the tag `weather`. Models without the tag are older and get the forecast from 48 hours earlier. This is true for the daily forecast, the model in the background, past days, a rollback and a competition. In a competition, both models forecast the same hours, each with its own weather.

**When it is used:** not yet. The model in use stays as it is. On 1 January 2027, the monthly check trains a new model with the new weather. If it is at least as good on the newest days and passes the quality gate, a person decides.

**Checked:**

- 288 values of the source (temperature and sunlight, 8-14 December 2026) are the same as in the weather run that we expect.
- The temperatures that the source gave on 26 December at 11:05 in New York came from exactly these runs. So training and the daily forecast see the same numbers.
- Four mistakes, put into the code on purpose, were all found by the tests.

**Careful:** for the hours after 06:00, the source also gives a "one day before" value in the morning. It is only the newest run so far, and it is replaced later. A model that was trained on the stored values would look better than it is.

**Good to know:**

- After this update, run `make data` once for each region. It writes a second table, `weather_newest`. The monthly check needs it.
- The download is twice as large. The source limits the requests per minute, so the program waits for a minute when it has to.

**Not done:** the run from 06:00 UTC covers the whole day, so it could also help in the evening. This source has complete GFS runs only since April 2026. Another archive has them since 2021 ([dynamical.org](https://dynamical.org/catalog/noaa-gfs-forecast/)), but it needs new packages and a large download.
