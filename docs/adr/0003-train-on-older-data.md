# 3. Train on data from April 2021

Status: accepted, 25 December 2026. Changes the training period in [decision 1](0001-date-range-and-split.md).

**Decision:** the training period starts on 1 April 2021 instead of 1 February 2024. The validation and test periods stay the same.

**Why:** we trained the same XGBoost model twice and compared both on the 2025 validation blocks. The table shows the average of four random seeds.

| Hours | MAE, from 2024 | MAE, from 2021 | Change |
|---|---|---|---|
| All | 667 | 625 | -6% |
| Holidays | 1,182 | 867 | -27% |
| Hottest days | 1,276 | 919 | -28% |
| Coldest days | 632 | 504 | -20% |

The older years help most on rare days, because the model sees more of them.

**Cost:**

- Before 2024 the weather source only has temperature. Dew point, wind and cloud cover are missing there. XGBoost and Random Forest can work with missing values. Ridge fills in the median.
- The hours from 30 December 2023 to 20 January 2024 have no temperature forecast. They are left out of training.
- The first download is about 530 MB.
