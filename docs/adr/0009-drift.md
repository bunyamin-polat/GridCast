# 9. How we notice that the data has changed

Status: accepted, 25 December 2026

**Decision:** for every forecast we check whether an input is outside everything the model has learned from, such as a record temperature. This is shown on the dashboard and in the logs. It does not send an alert and does not start training. Only the real error does.

**Why:** we tried three ways to measure change, on 44 windows of 28 days in 2025. The last column shows how closely each one follows the error of the model (1 is perfect, 0 means no link).

| Method | Windows with a warning, New York / Zurich | Link with the error, New York / Zurich |
|---|---|---|
| PSI, a common drift score | 100% / 100% | -0.30 / -0.06 |
| Outside the normal range of the season | 16% / 32% | -0.30 / 0.40 |
| **Outside everything seen in training** | 23% / 18% | **0.32 / 0.45** |

Weather and demand change all the time, so a general drift score warns every week. A tree model has a real problem only when it has never seen a value: it cannot continue a trend.

**Other option:** Evidently, the tool we planned to use. It offers many such scores and nice reports, but the scores are not the problem here, and it adds more than 20 packages.

**Cost:** we do not notice slow changes inside the known range directly. We notice them when the error rises.
