# 2. Comparing models after retraining

Status: accepted, 25 December 2026

**Decision:** compare models on the data that arrived after the current model was trained (at least 28 days). Go week by week: before each week from the second one on, retrain the new model on everything up to 48 hours before it, then let both models forecast that week. The 2026 test period is used once, at the end of Phase 1.

**Why:** if every new model is checked on the same test period, we slowly start choosing models that fit that period. If the new model is trained on the days it is scored on, it wins unfairly.

**Other option:** keep the fixed test period for every model. It is simpler, but it gets old and stops being a fair check.

**Also considered:** train the new model only on data before the whole 28 days. In the first run that is the same data the current model has, so the comparison would show nothing.

**Cost:** a few weeks do not cover all seasons, so the result is noisier.
