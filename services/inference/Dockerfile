# Build from the repository root so the cloud-init template is included:
#   docker build -f services/inference/Dockerfile -t onvizit-inference .
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1
WORKDIR /src
COPY packages/clinical-schemas /src/packages/clinical-schemas
COPY packages/protocols /src/packages/protocols
COPY packages/observability /src/packages/observability
COPY services/inference /src/services/inference
RUN python -m venv /opt/venv \
 && /opt/venv/bin/pip install --upgrade pip \
 && /opt/venv/bin/pip install /src/packages/clinical-schemas /src/packages/protocols /src/packages/observability \
 && /opt/venv/bin/pip install /src/services/inference \
 && /opt/venv/bin/pip install --upgrade "setuptools>=78.1.1" \
 && /opt/venv/bin/pip uninstall -y pip

FROM python:3.12-slim
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 onvizit \
 && useradd --system --uid 10001 --gid onvizit --no-create-home --shell /usr/sbin/nologin onvizit \
 && mkdir -p /var/lib/onvizit/clips /var/lib/onvizit/state /app/infra/lambda \
 && chown -R onvizit:onvizit /var/lib/onvizit
COPY --from=build /opt/venv /opt/venv
COPY infra/lambda/cloud-init.yaml.tmpl /app/infra/lambda/cloud-init.yaml.tmpl
ENV PATH=/opt/venv/bin:$PATH \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    ONVIZIT_GPU_USER_DATA_TEMPLATE=/app/infra/lambda/cloud-init.yaml.tmpl \
    ONVIZIT_GPU_STATE_PATH=/var/lib/onvizit/gpu-state.json \
    ONVIZIT_CLIP_FS_ROOT=/var/lib/onvizit/clips
USER 10001:10001
WORKDIR /app
EXPOSE 8080
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8080/healthz', timeout=2).status == 200 else 1)"
CMD ["uvicorn", "onvizit_inference.app:create_app", "--factory", "--host", "0.0.0.0", "--port", "8080", "--proxy-headers", "--no-access-log"]
