.DEFAULT_GOAL := help
# Choose another region with, for example, `make train REGION=new_york`.
REGION ?= new_york
.PHONY: help setup lint format test check data backtest backtest-all search train up down promote rollback forecast backfill compare retrain challenge schedule api image start published-image start-published stop load-test smoke-test cluster-base web web-dev check-web telegram drill drill-end test-integration backup check-backup restore cluster cluster-image cluster-deploy canary cluster-search cluster-drill cluster-load cluster-down views test-views docs docs-open check-cloud cloud-up cloud-log cloud-open cloud-down

help:  ## List all commands
	@grep -E '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*?## "}; {printf "  %-10s %s\n", $$1, $$2}'

setup:  ## Install Python packages and git hooks
	uv sync
	uv run pre-commit install

lint:  ## Check code style and formatting
	uv run ruff check .
	uv run ruff format --check .

format:  ## Fix code style and formatting
	uv run ruff check --fix .
	uv run ruff format .

test:  ## Run the fast tests
	uv run pytest

test-integration: up  ## Run the tests that need Postgres
	uv run --env-file .env --group dbt pytest tests/integration

check: lint test  ## Run lint and tests of the Python code

data:  ## Download demand and weather data and check them
	uv run python -m gridcast.cli data --region $(REGION)

backtest:  ## Check the models we use on the validation period
	uv run python -m gridcast.cli backtest --region $(REGION)

backtest-all:  ## The same for every model we have tried
	uv run python -m gridcast.cli backtest-all --region $(REGION)

CORES ?= 2
MODEL ?= two_step

search:  ## Try other settings for a model, several at the same time (MODEL=zones takes about 10 minutes)
	uv run --group search python pipelines/search.py --region $(REGION) --model $(MODEL) --cores $(CORES)

train:  ## Train the final model, test it and run the quality gate
	uv run python -m gridcast.cli train --region $(REGION)

COMPOSE := docker compose --env-file .env -f deploy/compose/compose.yaml

.env:
	cp .env.example .env

up: .env  ## Start Postgres, MLflow (http://localhost:5001), Prefect (http://localhost:4200) and Grafana (http://localhost:3000)
	@# On Linux, Docker would create this folder for another user, and we could not write to it.
	@mkdir -p data/interim
	$(COMPOSE) up --detach --wait
	$(COMPOSE) exec -T postgres sh < deploy/compose/postgres/create-reader.sh
	$(MAKE) views

DBT := uv run --env-file .env --group dbt dbt
DBT_FOLDERS := --project-dir dbt --profiles-dir dbt

views: .env  ## Create the tables, and the views on top of them with dbt (part of `make up`)
	uv run --env-file .env python -m gridcast.cli tables
	$(DBT) run --quiet $(DBT_FOLDERS)

test-views: .env  ## Check the SQL of the views with small examples, and the stored data with rules
	$(DBT) test $(DBT_FOLDERS)

backup: .env  ## Save forecasts, models and raw data to BACKUP_DIR (see .env)
	deploy/backup/backup.sh

check-backup: .env  ## Restore the newest backup into temporary containers and load its models
	deploy/backup/check.sh

restore: .env  ## Put the newest backup, or FROM=folder, into the running services
	deploy/backup/restore.sh

down:  ## Stop everything and keep the data
	$(COMPOSE) --profile app down

# The forecast runs again right away. Until then, the "what if" slider would not work when the
# new model needs other inputs than the old one.
promote: .env  ## Put the model that passed the gate in use, and forecast tomorrow with it
	uv run python -m gridcast.cli promote --region $(REGION)
	$(MAKE) forecast

rollback: .env  ## Go back to the model that was in use before, and forecast tomorrow with it
	uv run python -m gridcast.cli rollback --region $(REGION)
	$(MAKE) forecast

forecast:  ## Forecast tomorrow and store it in Postgres (needs `make up`)
	uv run --env-file .env python -m gridcast.cli forecast --region $(REGION)

backfill:  ## Forecast past days without a forecast, as if it were that morning
	uv run --env-file .env python -m gridcast.cli backfill --region $(REGION)

compare:  ## Compare the stored forecasts with actual demand
	uv run --env-file .env python -m gridcast.cli compare --region $(REGION)

retrain:  ## Check the model in use on new data and train a new one when enough data is there
	uv run python -m gridcast.cli retrain --region $(REGION)

schedule:  ## Run everything on time, until you stop it (needs `make up`)
	PREFECT_API_URL=http://localhost:4200/api uv run --env-file .env python pipelines/flows.py

api:  ## Start the API on http://localhost:8000 (try it on /docs, needs `make up`)
	uv run --env-file .env uvicorn --factory gridcast.serving.main:build --port 8000

web/node_modules: web/package-lock.json
	npm --prefix web ci
	@touch web/node_modules

web: web/node_modules  ## Build the web page, so `make api` can serve it (needs Node 22)
	npm --prefix web run build

web-dev: web/node_modules  ## Work on the web page with live updates (needs a running API)
	npm --prefix web run dev

check-web: web/node_modules  ## Run lint, tests and build of the web page
	npm --prefix web run check

image:  ## Build the Docker image
	docker build --build-arg CODE_VERSION=$$(git rev-parse HEAD) --tag gridcast:local .

start: image up  ## Run everything in Docker: services, API and scheduled jobs
	$(COMPOSE) --profile app up --detach --wait

PUBLISHED := ghcr.io/bunyamin-polat/gridcast
# The image and the files in this folder must come from the same commit.
VERSION = $(shell git rev-parse HEAD)

published-image:
	docker pull --quiet $(PUBLISHED):$(VERSION)

start-published: published-image up  ## The same, with the image that was tested after the merge (only for commits of main)
	GRIDCAST_IMAGE=$(PUBLISHED):$(VERSION) $(COMPOSE) --profile app up --detach --wait

stop:  ## Stop the API and the scheduled jobs, but not the services
	$(COMPOSE) stop api scheduler

load-test:  ## Send 100 requests per second to the running API for one minute
	uvx --python 3.12 locust@2.48.0 --locustfile tests/load/locustfile.py --headless \
		--host http://localhost:8000 --users 55 --spawn-rate 55 --run-time 60s --only-summary

ADDRESS ?= http://localhost:8000

smoke-test:  ## Check that the running API and web page answer
	curl --fail --silent --show-error $(ADDRESS)/health
	@# 200 with a stored forecast, 404 without one. Anything else is a problem.
	@code=$$(curl --silent --output /dev/null --write-out '%{http_code}' $(ADDRESS)/forecast); \
		echo " /forecast: $$code"; test "$$code" = 200 -o "$$code" = 404
	curl --fail --silent --show-error $(ADDRESS)/ | grep --quiet '<div id="root">'

ZENSICAL := uv run --group docs zensical

docs:  ## Build the website from docs/ and the code. A broken link is an error
	$(ZENSICAL) build --strict --clean
	@# The description of the tables comes from dbt. This needs no database.
	uv run --group dbt dbt parse --quiet $(DBT_FOLDERS)
	uv run --group dbt dbt docs generate --quiet --static --empty-catalog --no-compile $(DBT_FOLDERS)
	@mkdir -p site/tables && cp dbt/target/static_index.html site/tables/index.html

docs-open:  ## Show the website on http://localhost:8001 while you change it
	$(ZENSICAL) serve --dev-addr localhost:8001

KUBECTL := kubectl --kubeconfig .kube/config

# Postgres and MLflow stay in Docker Compose. The cluster joins their network, so the names
# "postgres" and "mlflow" also work inside it.
cluster-base:
	@mkdir -p .kube data/interim
	@kind get clusters 2>/dev/null | grep -qx gridcast || \
		kind create cluster --config deploy/kubernetes/cluster.yaml --kubeconfig .kube/config --wait 120s

cluster: image up cluster-base  ## Run the API in a small Kubernetes cluster on http://localhost:8080 (needs kind and kubectl)
	@docker network connect gridcast_default gridcast-control-plane 2>/dev/null || true
	$(KUBECTL) apply -k deploy/kubernetes/metrics-server
	$(MAKE) cluster-deploy
	@# The pods are ready a moment before the network of the cluster knows them.
	@curl --silent --output /dev/null --retry 30 --retry-delay 1 --retry-all-errors http://localhost:8080/live

# The tag comes from the content of the image. With the same tag for every version, Kubernetes
# would not see a change and could not go back.
TAG = $(shell docker image inspect --format '{{.Id}}' gridcast:local | cut -c8-19)

cluster-image:
	docker tag gridcast:local gridcast:$(TAG)
	kind load docker-image gridcast:$(TAG) --name gridcast

cluster-deploy: .env cluster-image  ## Put the newest image into the cluster, without a break
	@# Only the two values the API needs. They are not shown.
	@set -a; . ./.env; set +a; $(KUBECTL) create secret generic postgres --dry-run=client --output yaml \
		--from-literal=POSTGRES_USER="$$POSTGRES_USER" --from-literal=POSTGRES_PASSWORD="$$POSTGRES_PASSWORD" \
		| $(KUBECTL) apply -f -
	$(KUBECTL) kustomize deploy/kubernetes/api | sed 's|image: gridcast:local|image: gridcast:$(TAG)|' | $(KUBECTL) apply -f -
	$(KUBECTL) rollout status deployment/api --timeout 180s

canary: image cluster-image  ## Give a new version a part of the requests, and only keep it when it is good
	uv run python deploy/kubernetes/canary.py gridcast:$(TAG)

KUBERAY := github.com/ray-project/kuberay/ray-operator/config/default?ref=v1.8.0

cluster-search: image cluster-base  ## Run a small search with Ray in the cluster (needs `make data` and 3 GB of free memory)
	docker build --quiet --file deploy/kubernetes/search/Dockerfile --tag gridcast-search:local .
	kind load docker-image gridcast-search:local --name gridcast
	@# KubeRay teaches the cluster what a RayJob is.
	$(KUBECTL) apply --server-side --kustomize "$(KUBERAY)"
	$(KUBECTL) rollout status deployment/kuberay-operator --timeout 180s
	$(KUBECTL) delete rayjob search --ignore-not-found
	$(KUBECTL) apply --filename deploy/kubernetes/search/job.yaml
	$(KUBECTL) wait rayjob/search --for=jsonpath='{.status.jobDeploymentStatus}'=Complete --timeout 40m
	$(KUBECTL) logs job/search --tail 40

cluster-drill:  ## Delete a pod, change the version and break one, and count failed requests (about 2 minutes)
	uv run python deploy/kubernetes/drill.py

cluster-load:  ## Keep the pods busy for two minutes and watch the cluster start more of them
	uv run python deploy/kubernetes/drill.py --load

cluster-down:  ## Remove the cluster. The data stays, because it is in Docker Compose
	kind delete cluster --name gridcast --kubeconfig .kube/config

challenge:  ## Compare changed features or settings with the model in use, on new days
	uv run python -m gridcast.cli challenge --region $(REGION)

.PHONY: shadow
shadow:  ## Train a model that forecasts in the background, without showing the result
	uv run python -m gridcast.cli shadow --region $(REGION)

telegram:  ## Connect your Telegram bot for alerts (paste its token in .env first)
	uv run python deploy/telegram.py
	$(COMPOSE) up --detach --wait grafana

DATABASE := $(COMPOSE) exec -T postgres sh -c 'psql --quiet --set ON_ERROR_STOP=1 --username "$$POSTGRES_USER" --dbname gridcast'

drill:  ## Break a made-up region on purpose, to test the alerts (they take up to 12 minutes)
	$(DATABASE) < deploy/drill/start.sql

drill-end:  ## Remove the made-up region again
	$(DATABASE) < deploy/drill/end.sql

AWS := terraform -chdir=deploy/aws

check-cloud:  ## Check the Terraform code. This needs no AWS account
	$(AWS) init -backend=false -input=false -lockfile=readonly >/dev/null
	$(AWS) fmt -check -recursive
	$(AWS) validate
	$(AWS) test

# Terraform lists everything first and waits for your "yes".
cloud-up:  ## Run the whole project on a server in your AWS account (costs about 2 dollars a day)
	$(AWS) init -input=false >/dev/null
	$(AWS) apply $(if $(BACKUP),-var backup=$(abspath $(BACKUP)))

cloud-log:  ## Watch the server install everything
	deploy/aws/log.sh

cloud-open:  ## Open the page, MLflow, Prefect and Grafana of the server on your computer
	deploy/aws/open.sh

cloud-down:  ## Delete the server and everything that belongs to it, and check that nothing is left
	deploy/aws/down.sh
