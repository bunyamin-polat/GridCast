# 16. A model that forecasts in the background

Status: accepted, 26 December 2026

**Decision:** a region can have a second model, called the shadow. Every morning it forecasts the same day with the same inputs as the model in use. The result is stored, but never shown. New York starts with the model for all zones ([decision 14](0014-forecast-every-zone.md)).

**Why:** `zones` was 10% better on 2025, but a little worse on the first 23 new days. More days will decide. We can calculate old days again at any time, but real mornings are a better test: data can be late, a value can be missing, and nobody can choose the days afterwards.

**How it stays harmless:**

- Its forecasts have their own table, `shadow_forecasts`. The API and the page do not read it.
- It runs after the real forecast is stored. When it fails, the job still succeeds and writes the reason to the log.
- It has its own label in MLflow, `shadow`. `make promote` cannot choose it, and it sends no alert.

**How to use it:** choose a model with `shadow:` in the settings of the region and run `make shadow`. The dashboard and the daily `compare` job show both errors. A good shadow is a reason to run `make challenge`. The quality gate and a person still decide.

**Not a shadow of the API:** the web page mostly shows stored forecasts. Only the "what if" slider uses the model directly, so copying the traffic of the API would tell us little.

**Cost:** one more model to load each morning, a few seconds.
