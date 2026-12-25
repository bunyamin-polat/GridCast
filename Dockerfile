# One image for the API and the scheduled jobs. The command decides what it does.

FROM python:3.12-slim-trixie AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.30 /uv /bin/
# Use the Python of the image, and prepare the bytecode so the app starts faster.
ENV UV_PYTHON_PREFERENCE=only-system UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
WORKDIR /app

# Packages change less often than our code. As a separate step, Docker can reuse them.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

COPY README.md ./
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-editable


FROM node:22-slim AS web
WORKDIR /web
COPY web/package.json web/package-lock.json ./
RUN --mount=type=cache,target=/root/.npm npm ci
COPY web ./
RUN npm run build


FROM python:3.12-slim-trixie
# XGBoost needs this library to use several processor cores.
RUN apt-get update \
    && apt-get install --yes --no-install-recommends libgomp1 \
    && rm -rf /var/lib/apt/lists/*

# Do not run as root. The app may only write to /app/data.
RUN useradd --uid 10001 --create-home gridcast \
    && mkdir -p /app/data \
    && chown gridcast /app/data
WORKDIR /app
COPY --from=build /app/.venv ./.venv
COPY configs ./configs
COPY pipelines ./pipelines
# The API also serves the web page.
COPY --from=web /web/dist ./web/dist

# Shows the image on the page of this repository.
LABEL org.opencontainers.image.source=https://github.com/bunyamin-polat/GridCast

# There is no git inside the image, so the build passes the commit.
ARG CODE_VERSION=unknown
ENV PATH=/app/.venv/bin:$PATH PYTHONUNBUFFERED=1 CODE_VERSION=$CODE_VERSION
USER gridcast
EXPOSE 8000
CMD ["uvicorn", "--factory", "gridcast.serving.main:build", "--host", "0.0.0.0", "--port", "8000"]
