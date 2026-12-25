# 7. Forecasting Zurich with data that is a week late

Status: accepted, 25 December 2026

**Decision:** the Zurich model never uses electricity data from the last 8 days before a forecast hour. It uses the same hour two weeks ago, averages that end 8 days ago, weather and the calendar.

**Why:** the city's electricity company, ewz, publishes its open data several days late. On 25 December 2026, the newest full day was 18 December. A model that counts on last week's value would often miss it.

We compared the options on the 2025 validation period (average use is 294 MWh per hour):

| Setup | MAE (MWh) |
|---|---|
| Same hour two weeks ago (simple forecast) | 16.0 |
| Trained with last week's value, but it is late | 8.8 |
| Only data that is always there | 7.7 |
| **The same, with fewer lags (chosen)** | **7.2** |

**Local days matter.** Three groups of days are not in a normal holiday calendar:

- 2 January is not an official holiday, but use is about 20% lower.
- 24 December and 27-31 December are quiet: about 15% lower.
- On the Mondays of Sechseläuten and Knabenschiessen, two local festivals, use is about 5% lower.

Teaching the model the first two groups lowered the error from 8.5 to 7.8 MWh. The festivals only change two days a year, but on those days the error fell from 15.5 to 9.5 MWh.

**Final test, January-November 2026, used once:** MAE 8.0 MWh (2.6%), against 18.2 for the simple forecast. All checks of the quality gate passed.

**Cost:** if ewz publishes faster one day, the model does not use the newer data. The festival dates must be added every year.
