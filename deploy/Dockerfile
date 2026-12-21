# syntax=docker/dockerfile:1
# Harness image: the `vaa` package + the legacy FastAPI service (vaa_legacy.service.app) on :8000.
# Build from the repo root:  docker build -f deploy/Dockerfile -t vaa-harness .
# No `rag` extra (fastembed/onnxruntime): the default `hash` embedder needs no model. Target size < 600 MB.

ARG PYTHON_IMAGE=python:3.12-slim-bookworm

FROM ghcr.io/astral-sh/uv:0.13.7 AS uv

FROM ${PYTHON_IMAGE} AS builder
COPY --from=uv /uv /usr/local/bin/uv
ENV UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy UV_PYTHON_DOWNLOADS=never UV_PROJECT_ENVIRONMENT=/app/.venv
WORKDIR /app
# dependencies first (cached layer), then the project itself (non-editable, so /app/src is not needed at runtime)
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-install-project --extra service
COPY src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --no-editable --extra service

FROM ${PYTHON_IMAGE} AS runtime
RUN useradd --create-home --uid 10001 --shell /usr/sbin/nologin app
WORKDIR /app
COPY --from=builder --chown=app:app /app/.venv /app/.venv
COPY --chown=app:app prompts ./prompts
# only the synthetic scenarios; .dockerignore keeps every other data file (incl. label files) out of the context
COPY --chown=app:app data/scenarios.jsonl ./data/scenarios.jsonl
RUN mkdir -p /app/results && chown app:app /app/results
ENV PATH=/app/.venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    VAA_PROMPTS_DIR=/app/prompts VAA_DATA=/app/data/scenarios.jsonl \
    VAA_BACKEND=mock VAA_MODEL=mock
USER app
EXPOSE 8000
HEALTHCHECK --interval=10s --timeout=3s --start-period=20s --retries=5 \
    CMD ["python", "-c", "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2)"]
CMD ["uvicorn", "vaa_legacy.service.app:app", "--host", "0.0.0.0", "--port", "8000"]
