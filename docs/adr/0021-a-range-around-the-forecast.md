# 21. A range around the forecast

Status: accepted, 26 December 2026

**Decision:** every forecast comes with a range that should hold the real demand 8 out of 10 times. A small XGBoost model learns the range from the errors that our model made on hours it had not seen, from 2023 to 2025. It is stored next to each model version, and the daily job uses both.

**Why:** a planner does not only need "18,698 MWh". They also need to know that 18,024 to 19,351 is likely. The average error does not tell this, because some hours are much harder than others.

**What we measured:** each way learned from the errors of 2023 and 2024, and was checked on 2025. The score is the quantile loss: lower is better, and it punishes ranges that are too wide as well as too narrow.

| Way | New York: inside, width, score | Zurich: inside, width, score |
|---|---|---|
| The same range for every hour | 81%, 1,618 MWh, 118 | 81%, 26 MWh, 1.94 |
| A share of the forecast | 82%, 1,598 MWh, 115 | 82%, 25 MWh, 1.84 |
| By month | 79%, 1,559 MWh, 117 | 78%, 26 MWh, 1.98 |
| By temperature and time of day | 79%, 1,489 MWh, 108 | 83%, 26 MWh, 1.80 |
| **A small XGBoost model** | **81%, 1,442 MWh, 102** | **81%, 24 MWh, 1.79** |

On the known days of December 2026, which nobody had seen, 84% of the real values were inside for New York (24 days) and 82% for Zurich (11 days).

**Limits:**

- 80% is an average over the year. On holidays in New York it was only 66%. In the worst month of 2025 it was 70% for New York and 62% for Zurich.
- The errors of 2023 come from a model with less training data, so they are a little larger than today's.
- A forecast of the simple rule has no range.

**If it fails:** the forecast is stored without a range. The range never stops a forecast.
