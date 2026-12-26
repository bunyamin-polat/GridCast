# 19. A real forecast never changes

Status: accepted, 26 December 2026

**Decision:** a forecast that was stored before its day began always wins, on the page and in the dashboard. `make backfill` leaves these days out. A forecast that was calculated later is only used for days without a real one, and the page says so.

**Why:** one hour can have several forecasts: from different model versions, from the simple fallback, or calculated days later with `make backfill`. Until now the newest one was shown. So a new model could quietly replace what we had really said that morning, and our past would look better than it was.

**Also changed:** real demand is stored next to every forecast that still waits for it, whichever model made it. Before, only days after the training of the model in use were compared. Demand for Zurich arrives a week late, so a new model would have stopped the comparison with an error, and the days of the old model would never have been checked.

**What follows:**

- A day where only the fallback ran keeps the fallback, even when a model could calculate it later. That is what we really said.
- The dashboard does not show how a new model would have done on old days. That is the job of `make challenge` and of the [model in the background](0016-a-model-in-the-background.md).
