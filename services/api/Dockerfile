# syntax=docker/dockerfile:1.7
# Build context: repository root.  docker build -f services/api/Dockerfile .
FROM python:3.12-slim AS build
ENV PIP_NO_CACHE_DIR=1 PIP_DISABLE_PIP_VERSION_CHECK=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.11 /uv /usr/local/bin/uv
WORKDIR /src
COPY pyproject.toml ./
COPY packages/observability packages/observability
COPY packages/protocols packages/protocols
COPY packages/clinical-schemas packages/clinical-schemas
COPY services/api services/api
# --no-sources: the workspace packages are installed from their copied directories first, so the api's
# own dependency list (services/api/pyproject.toml) is resolved from PyPI plus those installed packages.
RUN uv venv /opt/venv \
 && VIRTUAL_ENV=/opt/venv uv pip install --no-cache --no-sources \
      ./packages/clinical-schemas ./packages/protocols ./packages/observability \
 && VIRTUAL_ENV=/opt/venv uv pip install --no-cache --no-sources ./services/api

FROM python:3.12-slim AS runtime
ENV PATH=/opt/venv/bin:$PATH PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    ONVIZIT_PACKS_DIR=/app/content/packs
RUN apt-get update && apt-get upgrade -y --no-install-recommends && rm -rf /var/lib/apt/lists/*
RUN groupadd --system --gid 10001 onvizit \
 && useradd --system --uid 10001 --gid onvizit --home-dir /app --shell /usr/sbin/nologin onvizit
COPY --from=build /opt/venv /opt/venv
COPY --chown=root:root content/packs /app/content/packs
COPY --chown=root:root content/phrases /app/content/phrases
COPY --chown=root:root content/decision /app/content/decision
# Signed medicine and condition lexicons (medicine capture); without them list answers carry no entries.
COPY --chown=root:root content/lexicon /app/content/lexicon
# Signed narrative limits (4 turns / 180 s); without them the story is a single turn.
COPY --chown=root:root content/interview /app/content/interview
# Signed DDx weights (hidden differential, pack revision 11); without them the scorer stays off.
COPY --chown=root:root content/ddx /app/content/ddx
# Signed wording overlays: the open and RB-22 follow prompts, the ask-direct list, the child and parent
# wordings. Sim review r25: without them every one of these was silently off in the image.
COPY --chown=root:root content/overlays /app/content/overlays
# Signed department form maps (the pre-visit row; ONVIZIT_FORMS_DIR empty = content/forms beside the packs).
COPY --chown=root:root content/forms /app/content/forms
# The consent texts' sha256 (12-24 review A2; content/consent beside the packs): without them no consent is
# taken (the patient is sent to staff) and the api logs an error at start (consent_texts.check_startup).
COPY --chown=root:root content/consent /app/content/consent
WORKDIR /app
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=15s --timeout=3s --retries=5 \
  CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=2).status == 200 else 1)"
# Migrations run as a one-off job with the same image: python -m onvizit_api.migrate
CMD ["uvicorn", "onvizit_api.main:app", "--host", "0.0.0.0", "--port", "8000", "--proxy-headers", "--no-server-header", "--no-access-log"]
