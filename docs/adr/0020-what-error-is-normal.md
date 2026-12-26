# 20. What error is normal for a model

Status: accepted, 26 December 2026

**Decision:** every new model is stored with its errors per month on the 2025 validation period. The alert "the forecasts are worse than usual" and the early start of a new competition compare with these numbers. A model that had its own test, such as the first one of each region, keeps the numbers of its test.

**Why:** until now, every new model got the test errors of the very first model. For New York that was 688 MWh, but the model in use only has 486 on the validation period. In August we would have expected 1,076 instead of 742. The alert would have come far too late.

**Other option:** test every new model on 2026 again. Then we would slowly choose models that fit this period ([decision 2](0002-comparing-models-after-retraining.md)).

**Cost:** we also used 2025 to choose the setup, so its errors are a little too low, and the alert can come a little too early. The limits of 1.3 and 1.5 times leave room for that.

**Is a difference real or luck?** After every competition the log now shows how large the difference between both models could be on other days like these. We draw whole days again and again and look where 95% of the results are. For the model in use and the one in the background, on 24 days in December:

| Model | Error | Difference |
|---|---|---|
| Version 6, in use | 360.0 MWh | |
| Version 7, in the background | 359.7 MWh | -0.4, could be -31 to +33: a tie |

The quality gate does not use this range. It only helps the person who decides.
