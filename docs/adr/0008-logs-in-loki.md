# 8. All logs in one place with Loki

Status: accepted, 25 December 2026

**Decision:** our code writes logs as JSON when it runs in Docker. Grafana Alloy reads the output of all containers and sends it to Loki. We search the logs in Grafana.

**Why:** logs were in four places: Prefect, Docker, MLflow and the terminal. To find out why a forecast failed, we had to know where to look. Now every message has the job and the region, and an error has its reason.

**Other options:**

- Only Prefect: it has the logs of the jobs, but not of the API, and it cannot send alerts from them.
- Elasticsearch: a stronger search, but it needs much more memory than we have use for.

**Cost:** three more containers, about 460 MB of memory together. Alloy can read from Docker directly, which is fine on your own computer but not on a shared server.
