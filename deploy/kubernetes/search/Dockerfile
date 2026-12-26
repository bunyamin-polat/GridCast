# The normal image plus Ray. The API does not need Ray, so it stays out of the normal image.
FROM ghcr.io/astral-sh/uv:0.11.30 AS uv

FROM gridcast:local
USER root
COPY --from=uv /uv /bin/
COPY pyproject.toml uv.lock README.md ./
ENV UV_PYTHON_PREFERENCE=only-system UV_PYTHON_DOWNLOADS=never UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
# "inexact" keeps the packages that are already there, also our own code.
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --group search --no-install-project --inexact \
    # KubeRay starts Ray in a new shell, which does not know our folder with programs.
    && ln -s /app/.venv/bin/ray /usr/local/bin/ray
ENV RAY_USAGE_STATS_ENABLED=0
USER gridcast
