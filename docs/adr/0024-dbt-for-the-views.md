# 24. dbt for the views in Postgres

Status: accepted, 26 December 2026

**Decision:** the four views that the dashboard, the alerts and the API read are now dbt models in the folder `dbt/`. dbt builds them on top of our Postgres tables, checks them and draws where each one comes from. The program still creates and fills the tables.

**Why:** the SQL of these views was a long text inside a Python file. They decide what counts as "our forecast" and how large its error was, but only a few of their rules had a test. In dbt every view has its own file, a description and tests next to it.

**Two kinds of tests:**

| | What it checks | Example |
|---|---|---|
| 6 unit tests | The SQL, with a few made-up rows | A forecast that was made in time never changes, even when a newer model calculates the day again |
| 15 data tests | The real rows | One row per hour, a day has at most 25 hours |

To be sure that the unit tests notice mistakes, we broke five rules in the SQL, one after the other. Each time a test failed.

**Nothing changed for the readers:** the old and the new views had the same columns and the same rows (1,104, 36, 3 and 1). While dbt replaced them, the API answered every request as before.

**Why no more than that:**

- **BigQuery** is made for billions of rows. We have about 50,000 per region, and Postgres is already there. The SQL in dbt would be a good start if we ever need to move.
- **Airbyte** copies data from many common sources. Ours have their own formats, arrive late and need care with the clock changes. That code exists and is tested.

**Good to know:**

- They are views, so they are always as new as the tables. Nothing has to run every day.
- `make up` builds them. A new version of the program with an old view would be a problem, so do not skip it.
- We use dbt 1.12, the version in Python. It gets fixes until July 2027. Version 2 is a new program and reads the same kind of project.
- dbt normally sends statistics about its use to its makers. We switched that off.
