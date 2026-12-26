---
hide:
  - navigation
  - toc
title: Home
---

# GridCast

**Tomorrow's electricity demand, hour by hour, for New York State and the city of Zurich.**

Every morning at 10:00, a grid planner needs to know how much power the next day will use. GridCast answers with one number per hour and a likely range. It collects the data, makes the forecast, checks it against reality, trains its own successor and sends a message when something is wrong.

![The web page with tomorrow's forecast for New York](images/page.png)

<div class="grid cards" markdown>

-   :material-book-open-variant: **[Guide](guide.md)**

    How to use it: all commands, the API, the dashboard, Kubernetes and AWS.

-   :material-scale-balance: **[Decisions](adr/index.md)**

    Why it is built this way: short notes, with the numbers behind them.

-   :material-code-braces: **[Code](reference/index.md)**

    What every part of the code does. Made from the code itself, so it is never out of date.

-   :material-alarm-light: **[Runbook](runbook.md)**

    What to do when an alert arrives, and how backups work.

</div>

## How it works

![Three data sources, three scheduled jobs, MLflow and Postgres, the web page and Grafana](images/architecture-light.svg#only-light)
![Three data sources, three scheduled jobs, MLflow and Postgres, the web page and Grafana](images/architecture-dark.svg#only-dark)

## How good is it?

Average error on 2025, as a share of demand. The simple forecast is the same hour in the newest week that is known.

![New York: GridCast 2.8%, simple forecast 9.1%. Zurich: GridCast 2.4%, simple forecast 5.4%](images/results-light.svg#only-light)
![New York: GridCast 2.8%, simple forecast 9.1%. Zurich: GridCast 2.4%, simple forecast 5.4%](images/results-dark.svg#only-dark)

More numbers, and how to read them, are in the [README](https://github.com/bunyamin-polat/GridCast#how-good-is-it). Two notebooks show [what drives demand](https://github.com/bunyamin-polat/GridCast/blob/main/notebooks/01_eda.ipynb) and [what the models look at](https://github.com/bunyamin-polat/GridCast/blob/main/notebooks/02_results.ipynb).
