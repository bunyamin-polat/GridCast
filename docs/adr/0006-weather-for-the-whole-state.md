# 6. Weather for the whole state of New York

Status: accepted, 25 December 2026

**Decision:** the New York model uses the weather of 11 places, one for each load zone of the state's grid. New York City stays the main point. For the other 10, only temperature and dew point are used.

**Why:** we forecast the demand of the whole state, but only looked at the weather of one city. Buffalo is 470 km away and about 4 °C colder in winter.

We compared the options on the 2025 validation period (MAE in MWh, average of two or three random seeds):

| Weather from | Inputs | All hours | Peak hours | Hottest days |
|---|---|---|---|---|
| New York City only | 17 | 615 | 672 | 926 |
| City + Buffalo, Albany, Long Island | 26 | 538 | 542 | 748 |
| City + average of the other 10 zones | 20 | 543 | 533 | 702 |
| **All 11 zones** | 47 | 540 | 538 | **635** |

The three larger options are equal on average. We chose all zones because of the hottest days, and because one city per zone needs no guessing about which cities matter.

**When does it help?** Mostly in summer: -29% in June and -25% in July 2025, but only -1% in February and -8% in December.

**Check on new days:** on 2-23 December 2026, which neither model had seen, the new model had an error of 394 MWh and the old one 397. That is a tie. It fits the small gain in winter, but it does not prove the gain in summer. Summer 2027 will show it.

**Cost:** 47 inputs instead of 17, so training is slower and the model is harder to explain. The hottest days are only 17 days, so that number is uncertain. The model also forecasts slightly more too high than before (+116 MWh on average in 2025, before +82).
