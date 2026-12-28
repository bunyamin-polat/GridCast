# Guide

How to run GridCast and what each part does. For a short overview, see the [README](https://github.com/bunyamin-polat/GridCast#readme). When an alert arrives, see the [runbook](runbook.md).

## Commands

You need [uv](https://docs.astral.sh/uv/), `make` and Docker. Node 22 is only needed to work on the web page.

```bash
make setup   # install Python packages and git hooks
make data    # download demand and weather data and check them (about 45 MB, up to 2 minutes)
make backtest # check the models we use on 2025 (backtest-all: every model we have tried)
make search  # try other settings for a model, with Ray
make up      # start Postgres, MLflow (localhost:5001), Prefect (localhost:4200) and Grafana (localhost:3000)
make train   # train the final model, test it, run the quality gate and record it
make promote # put the model that passed the gate in use, and forecast tomorrow with it
make forecast # forecast tomorrow and store it in Postgres
make backfill # forecast past days without a forecast, as if it were that morning
make compare  # compare stored forecasts with actual demand
make retrain  # check the model on new data and let a new one compete
make challenge # compare changed features or settings with the model in use
make shadow   # let a second model forecast in the background
make views    # build the views in Postgres with dbt (`make up` does this too)
make test-views # check these views and the stored data
make backup   # save forecasts, models and raw data, see the runbook
make schedule # run the jobs below on time, until you stop it
make api      # start the API on http://localhost:8000
make start    # run everything in Docker: services, API and scheduled jobs
make start-published  # the same with the image from the last merge, without building it
make stop     # stop the API and the scheduled jobs
make check   # run lint and tests of the Python code
make check-web # run lint, tests and build of the web page
make docs-open # show the website with this guide while you change it
make help    # list all commands
```

## Regions

Each region has its own settings file in [`configs/regions/`](https://github.com/bunyamin-polat/GridCast/tree/main/configs/regions), its own model and its own forecasts. The rest of the system is shared.

| Key | Region |
|---|---|
| `new_york` | New York State |
| `zurich` | City of Zurich |

Commands use New York unless you say otherwise, for example `make forecast REGION=zurich`.

## Web page

Run `make start` and open http://localhost:8000. The page is made for people who know nothing about the project:

- When will the region use the most electricity tomorrow, and how much?
- What would change if it were colder or warmer?
- What did we forecast for a past day or week, and what really happened?
- How good were the last forecasts, next to a simple rule?
- How is a forecast made? With links to the code and the test results.

The page is written in React and TypeScript, in [`web/`](https://github.com/bunyamin-polat/GridCast/tree/main/web). The API serves it, so there is no extra service. All region texts are in `web/src/text.ts`. To work on it with live updates, run `make web-dev` next to the API.

## API

Start it with `make start` or `make api` and try it on http://localhost:8000/docs.

```bash
# Tomorrow's forecast, or any stored day with ?date=2026-12-26
curl localhost:8000/forecast

# What if the whole day were 10 °C colder?
curl -X POST localhost:8000/scenario -H 'content-type: application/json' \
  -d '{"date": "2026-12-26", "temperature_change_c": -10}'

# Can the API answer right now?
curl localhost:8000/health

# How good were the last forecasts? (at most 14 days)
curl 'localhost:8000/performance?region=zurich'

# Forecast and real use of up to 28 past days
curl 'localhost:8000/history?region=zurich'

# Which regions are there?
curl localhost:8000/regions
```

The API reads stored forecasts, so `/forecast` works even when no model can be loaded. It notices a promoted model within about a minute, without a restart.

`make load-test` sends 100 requests per second for one minute. On a laptop, 99% of the `/forecast` answers took less than 67 to 110 ms, depending on what else was running, and no request failed.

## Daily schedule

Local time of each region. The computer must be on, with `make start` running (or `make up` and `make schedule`).

| Time | Job |
|---|---|
| 10:00 | Forecast tomorrow |
| Every hour from 11:05 to 23:05 | Forecast tomorrow, if that has not happened yet |
| 11:30 | Compare stored forecasts with actual demand |
| 12:00 on the 1st of the month | Check whether a new model is better |

## When something breaks

There is always a forecast for tomorrow:

| Problem | What happens |
|---|---|
| Yesterday's demand is late | The hours are filled with the day before |
| The demand source is down | The last downloaded file is used |
| The computer was off at 10:00 | The forecast is made within an hour after it is on again. It only uses what was known at 10:00 |
| MLflow is down | The last saved copy of the model is used. The real errors are still stored, and the daily check for a new model sends an alert |
| No weather, no model, or an impossible result | The forecast is "same hour last week", marked as `fallback` |

## New data, new model?

`make retrain` checks the model in use on the newest days. Once there are 28 of them, a new model competes with it week by week. Neither model has seen the week it forecasts. If the new model passes the quality gate and is at least as good, a person decides whether to use it.

A new idea can also run in the background first. `make shadow` trains a second model that forecasts every morning, without showing the result. The dashboard compares it with the model in use ([decision 16](adr/0016-a-model-in-the-background.md)).

## Dashboard

![The dashboard with both regions](images/dashboard.png)

Open http://localhost:3000/d/gridcast to see both regions at a glance:

- Is tomorrow's forecast ready, and does it come from the model?
- How large was the error on the last days, next to the simple forecast?
- Is the demand data late, and how late was it on each day?
- How good is the model that runs in the background?
- How fast is the API, and does it have errors?

The numbers about forecasts are updated by the daily `compare` job.

## Alerts

GridCast can send a message to your phone with Telegram: when there is no forecast, the model fails often, the error is high, data is late, or a new model waits for your decision. [What to do when an alert arrives](runbook.md) also explains how to connect Telegram.

## Logs

All services write to one place. Open http://localhost:3000/d/gridcast-logs to see what is running and what went wrong. The "Problems" box shows each error with its reason, for example that the weather service could not be reached. Logs are kept for 30 days.

Only services in Docker are included. Commands that you run yourself, such as `make forecast`, only write to your terminal.

## Kubernetes

The API can also run in a small Kubernetes cluster on your own computer. You need [kind](https://kind.sigs.k8s.io/) and `kubectl`.

```bash
make cluster        # start the cluster and the API on http://localhost:8080
make cluster-deploy # put a new version into the cluster, without a break
make canary         # give a new version a part of the requests first, and only keep it when it is good
make cluster-drill  # delete a pod, change the version and break one, and count failed requests
make cluster-load   # keep the pods busy and watch the cluster start more of them
make cluster-search # run a small search for better settings with Ray in the cluster
make cluster-down   # remove the cluster (the data stays)
```

In the drill, no request failed, and going back to the old version took less than 10 seconds. GridCast does not need Kubernetes at its size, see [decision 15](adr/0015-the-api-on-kubernetes.md). To look around yourself, use `kubectl --kubeconfig .kube/config get pods`.

## In your own AWS account

`make cloud-up` runs the whole project on one server in AWS: the page, the API, the daily jobs, MLflow, Prefect and Grafana. See [decision 22](adr/0022-the-whole-project-on-one-server.md).

**It costs money: about 2.10 US dollars per day in Frankfurt, without tax.** The server deletes itself after 72 hours, in case you forget it.

You need [Terraform](https://developer.hashicorp.com/terraform/install), the [AWS CLI](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html) with a login to your account, and the [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html).

```bash
export AWS_PROFILE=name   # only when your login has its own profile
make cloud-up     # lists everything and waits for your "yes"
make cloud-log    # watch the server, until it says "GridCast is ready"
make cloud-open   # the page on http://localhost:18000, MLflow on 15001, Prefect on 14200, Grafana on 13000
make cloud-down   # delete everything again
```

The server downloads the data and trains its own models. To start with your own forecasts and models instead, use a backup: `make cloud-up BACKUP=data/backups/20261226T132117Z`.

A new model must pass the same quality gate as ours. If one does not, its region starts with the simple forecast, and everything else still works.

**If `make cloud-up` stops with an error,** nothing is lost: fix the reason and run it again. Two common reasons:

| Message | Reason |
|---|---|
| `VcpuLimitExceeded` | The account may use fewer than 2 processors. New accounts start with a low limit. Ask for more in the AWS console under Service Quotas, EC2 |
| The server type is not eligible for the free tier | The account is probably on the free plan. `t4g.large` is not in [its list of servers](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/ec2-free-tier-usage.html), and the whole project needs 8 GB. It works with the paid plan |

Settings go into `deploy/aws/terraform.tfvars`, which is never committed:

```hcl
alert_email = "you@example.com" # a message at 5 and at 10 dollars per month
hours       = 24                # delete the server earlier
region      = "eu-central-2"    # Zurich, about 10% more expensive
```

`make cloud-down` asks AWS at the end whether something is left, for example something you made by hand.

## From code to a running image

- **Every pull request:** lint, the fast tests and this website. What else runs depends on the changed files: the database tests, the web page tests, the running Docker image, and the same image in Kubernetes. A change of only texts takes about a minute instead of six. The rules are in [`.github/needed.py`](https://github.com/bunyamin-polat/GridCast/blob/main/.github/needed.py). A file it does not know starts everything.
- **Every Monday:** everything runs, whatever has changed.
- **When the model can change:** a comment shows its error before and after, on the 2025 validation period.
- **Every merge:** the image is built, tested and published as `ghcr.io/bunyamin-polat/gridcast`, with the commit as its tag. This happens for Intel or AMD processors and for ARM, each on a real one. An older tag is the way back when a release is bad.
- **Where it runs:** `make start-published` downloads this image instead of building a new one. The server in AWS does the same. See [decision 27](adr/0027-build-once-run-everywhere.md).

## Results of the first test

January to November 2026, with the first version of the New York model. Average demand is about 17,000 MWh per hour. The table shows the average error in MWh.

| Hours | Same hour last week | GridCast | Change |
|---|---|---|---|
| **All** | 1,670 | **688** | **-59%** |
| Peak hours (16:00-20:00) | 1,854 | 736 | -60% |
| Weekends | 1,457 | 689 | -53% |
| Holidays (5 days) | 3,278 | 713 | -78% |
| Hottest days (17 days) | 3,645 | 1,292 | -65% |
| Coldest days (17 days) | 1,640 | 972 | -41% |

After that, the model got better in steps, each measured on 2025:

| Step | Error | Decision |
|---|---|---|
| First version | 615 MWh | |
| Weather of all 11 zones | 541 MWh | [6](adr/0006-weather-for-the-whole-state.md) |
| Sunlight, because of solar panels on roofs | 510 MWh | [11](adr/0011-sunlight-for-solar-panels.md) |
| A linear model before XGBoost | 486 MWh | [12](adr/0012-linear-model-before-xgboost.md) |

Zurich publishes its data about a week late, so its model works without the last 8 days. It also learned some local habits: use falls on the Mondays of Sechseläuten and Knabenschiessen, on 2 January, and in the week after Christmas ([decision 7](adr/0007-zurich-with-late-data.md)).
