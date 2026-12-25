# 1. Date range and split

Status: accepted, 25 December 2026. The start of the training period was changed by [decision 3](0003-train-on-older-data.md).

**Decision:** use target days from 1 February 2024 to 30 November 2026. Train on the first year, validate on February-December 2025, test on January-November 2026.

**Why:** the weather archive has a 516-hour gap that ends on 20 January 2024. Starting on 1 February avoids it. Training covers every month once, and data from December 2026 stays unseen for the first retraining run.

**Other option:** start in April 2021 and drop the gap. That gives almost three more years, with more holidays and extreme days, but older demand patterns.

**Cost:** fewer rare days to learn from. If holidays or extreme days are weak, we can measure whether older data helps.
