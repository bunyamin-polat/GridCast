# Tables in Postgres

The daily jobs fill the tables. On top of them, dbt builds four views, which the dashboard, the alerts and the API read.

**[Open the description of all tables and views](https://bunyamin-polat.github.io/GridCast/tables/)**, with every column and every test. The round button at the bottom right of that page draws where each view comes from.

| View | What it answers |
|---|---|
| `best_forecasts` | What did we say? One row per hour, chosen from all stored forecasts |
| `daily_errors` | How good was it? One row per day |
| `demand_delays` | How late was the demand data? |
| `shadow_errors` | How good is the model in the background, next to the one in use? |

`make views` builds them, and `make test-views` checks the SQL with small examples and the stored data with rules. The reasons are in [decision 24](../adr/0024-dbt-for-the-views.md).
