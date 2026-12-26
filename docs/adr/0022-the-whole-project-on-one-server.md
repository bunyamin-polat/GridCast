# 22. The whole project on one server in AWS

Status: accepted, 26 December 2026

**Decision:** `make cloud-up` runs the whole project on one server in AWS, with the same Docker Compose file as on your own computer. Terraform describes everything that is needed. The project does not stay online. We bring it up, try it and delete it, and the code stays here for everybody who wants to run it in their own account.

**Why one server:** the goal is to run all of it, also MLflow, Prefect and Grafana. On one server nothing in our code has to change, and one command starts and deletes everything.

| Way | Per day | Per month | Why not |
|---|---|---|---|
| **One server (`t4g.large`, 8 GB)** | **2.10 $** | **64 $** | |
| Fargate, RDS and a load balancer, with MLflow | about 3 $ | about 90 $ | More parts to explain and to delete, and no place for the log collector |
| Lambda and a database that sleeps | 0.05 to 0.50 $ | 2 to 15 $ | Good for a page that stays online, but large parts of the code would have to change |
| Kubernetes (EKS) | about 6 $ | about 170 $ | Far too much for this size |

Prices are for Frankfurt in December 2026, from the public price lists of AWS, without tax.

**Safety:**

- **Nobody can reach the server from the internet.** No port is open. `make cloud-open` makes a private tunnel through AWS, only for people who can log in to the account. Grafana and MLflow have no login of their own, so this matters.
- **A forgotten server deletes itself** after 72 hours. A budget can also send an email, but it does not stop anything, and it comes hours later.
- **The database password is made on the server.** It is not in the Terraform state.
- The disk is encrypted, and the bucket with the backup is private.

**How we test it without paying:** `make check-cloud` runs in CI with a made-up provider. It checks, for example, that no port is open and that the server deletes itself. The script that sets up the server also ran on an empty Ubuntu in a container on a laptop, from the first package to a page that answers:

| Start | Time on the laptop | Result |
|---|---|---|
| With a backup | 163 s | Both regions with their models, 4.8 GB of memory in use |
| Without a backup, only Zurich | 186 s | Data downloaded, model trained and in use, tomorrow's forecast stored |

This does not replace a real run. The network, the rights and the private tunnel only exist in AWS.

**Limits:**

- One server is one point of failure. When it stops, everything stops. That is fine for a trial, not for a real grid operator.
- The data on the server is gone after `make cloud-down`. The main copy stays on your own computer.
- The Terraform state is a file on your computer. A team would keep it in a shared place.
