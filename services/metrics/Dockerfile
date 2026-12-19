# syntax=docker/dockerfile:1.7
# Build context: repository root (needs packages/observability).
#   docker build -f services/metrics/Dockerfile -t onvizit-metrics .
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY packages/observability packages/observability
COPY services/metrics/pyproject.toml services/metrics/pyproject.toml
COPY services/metrics/src services/metrics/src
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install ./packages/observability ./services/metrics

FROM python:3.12-slim
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PORT=8000
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 onvizit \
 && useradd --system --uid 10001 --gid onvizit --no-create-home --shell /usr/sbin/nologin onvizit
COPY --from=build /opt/venv /opt/venv
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=30s --timeout=3s --retries=3 \
  CMD ["python", "-c", "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz').status == 200 else 1)"]
CMD ["uvicorn", "onvizit_metrics.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-access-log"]
