# One image recipe for every Python service in the uv workspace.
#   docker build -f infra/docker/python-app.Dockerfile --build-arg PACKAGE=peopledesk .
# PACKAGE picks which workspace member (and its dependencies) gets installed;
# the container's command picks which script to run.

ARG PYTHON_VERSION=3.12

FROM python:${PYTHON_VERSION}-slim-bookworm AS build
COPY --from=ghcr.io/astral-sh/uv:0.11.21 /uv /bin/uv
ARG PACKAGE
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never
WORKDIR /app
# Dependencies first, so code edits don't invalidate this layer.
COPY pyproject.toml uv.lock ./
COPY core/pyproject.toml core/
COPY foundations/pyproject.toml foundations/
COPY foundations/mocks/pyproject.toml foundations/mocks/
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-workspace --package "${PACKAGE}"
COPY core core
COPY foundations foundations
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --package "${PACKAGE}"

FROM python:${PYTHON_VERSION}-slim-bookworm
RUN useradd --create-home --uid 10001 app
WORKDIR /app
COPY --from=build --chown=app:app /app /app
ENV PATH="/app/.venv/bin:$PATH" PYTHONUNBUFFERED=1
USER app
