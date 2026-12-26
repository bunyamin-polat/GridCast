# 15. The API can also run on Kubernetes

Status: accepted, 26 December 2026

**Decision:** `make cluster` runs the API in a small Kubernetes cluster on your own computer, made with kind. Docker Compose stays the normal way to run GridCast.

**Why:** this project does not need Kubernetes. One pod answers far more requests than we have. We use it to learn and to show how a service keeps running when something breaks.

**Only the API moves.** It keeps no data of its own, so its pods can come and go. Postgres, MLflow and the scheduled jobs stay in Docker Compose. A second scheduler would run every job twice, and a database should not disappear together with a test cluster. The cluster joins the network of Docker Compose, so the same settings work in both places.

**What we measured** (`make cluster-drill` and `make cluster-load`, on a laptop, with 40 to 60 requests per second):

| Test | Result |
|---|---|
| A pod is deleted | No failed request |
| A new version starts | No failed request, 7 to 9 seconds |
| Going back to the old version | No failed request, 7 to 9 seconds (goal: under 5 minutes) |
| A broken version is deployed | It never gets a request, the old pods keep answering |
| The pods are busy | From 2 to 4 pods after about 60 seconds. The slowest 5% of answers took more than 243 ms before, and more than 66 to 137 ms in the minute after |

To be sure that the drill notices problems, we deleted all pods at the same moment. It counted 32 failed requests.

**What makes this work:**

- **Two different health checks.** A pod gets requests only after it has tried to load the models, and only while the database answers (`/ready`). It is restarted only when the program itself hangs (`/live`). With one check for both, a problem with Postgres would restart every pod.
- **A short wait before a pod stops,** so that no request is on its way to it any more.
- **A tag from the content of the image.** With the same tag for every version, there is no way back.

**Limits:**

- The cluster is one computer. When it is off, everything is off.
- A new pod downloads the models from MLflow. When MLflow is down, a new pod still starts and shows stored forecasts, but it cannot answer "what if" questions. We tested this: such a pod is ready after 12 seconds.
- Metrics and logs of the pods are not in Grafana.
