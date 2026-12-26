# Code

These pages are made from the code: every public class and function, with its types and what it does. A check makes sure that none of them is without a description.

| Part | What it does | May talk to the outside? |
|---|---|---|
| [core](core.md) | Pure logic: time, inputs of the model, checks of the data, the quality gate | No |
| [adapters](adapters.md) | Data sources, Postgres, MLflow, files | Yes, and nothing else does |
| [training](training.md) | Models, the backtest, competitions between models, the likely range | No, it only reads the saved tables |
| [inference](inference.md) | The forecast for one day, and the simple rule for bad days | No, it gets everything passed in |
| [jobs](jobs.md) | What the commands and the schedule run. They connect all other parts | Through the adapters |
| [serving](serving.md) | The web API | Through the adapters |
| [settings and logs](config.md) | Loads `configs/` and writes the logs | Reads the settings files |
| [tables in Postgres](tables.md) | The views that show how good we are, made with dbt | They are inside Postgres |

**Where to start:** `forecast_day` in [inference](inference.md) is the heart of the daily run. `build_features` in [core](core.md) makes the inputs of the model, the same way for training and for the daily run.
