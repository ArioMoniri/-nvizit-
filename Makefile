# Önvizit developer entry points. Requires docker (compose v2), uv and pnpm.
SHELL := /usr/bin/env bash
.SHELLFLAGS := -euo pipefail -c
.DEFAULT_GOAL := help

COMPOSE      := docker compose
INFRA        := postgres keycloak openbao openbao-init valkey unleash unleash-init glitchtip-migrate \
                glitchtip-web glitchtip-worker otel-collector prometheus alertmanager loki tempo grafana blackbox
PYRUN        := uv run --no-project --with pyyaml python

.PHONY: help
help: ## List targets
	@grep -hE '^[a-z0-9-]+:.*## ' $(MAKEFILE_LIST) | awk -F':.*## ' '{printf "  %-14s %s\n", $$1, $$2}'

.env:
	infra/scripts/gen-env.sh .env

.PHONY: dev-up
dev-up: .env ## Start infra + app services (builds app images); http://onvizit.localhost:8080, http://ops.localhost:8080
	$(COMPOSE) --profile apps up -d --build --wait --wait-timeout 900
	@$(COMPOSE) --profile apps ps --format 'table {{.Service}}\t{{.Status}}'

.PHONY: infra-up
infra-up: .env ## Start platform services only (no app images needed)
	$(COMPOSE) up -d --wait --wait-timeout 600 $(INFRA)

.PHONY: dev-down
dev-down: ## Stop everything (keeps volumes; use dev-clean to delete data)
	$(COMPOSE) --profile apps --profile prod down --remove-orphans

.PHONY: dev-clean
dev-clean: ## Stop everything and delete all volumes
	$(COMPOSE) --profile apps --profile prod down --remove-orphans --volumes

.PHONY: test
test: ## Python tests with coverage gates + Node unit tests
	scripts/ci/coverage_gates.sh
	pnpm -r test

.PHONY: lint
lint: ## ruff, import-linter, typecheck, eslint, semgrep (custom PHI rules)
	uv run ruff check .
	uv run ruff format --check .
	uv run --with import-linter lint-imports --config .importlinter
	pnpm -r typecheck
	pnpm -r lint
	uvx --python 3.12 semgrep scan --metrics=off --error --severity ERROR --config .semgrep/ \
	  --exclude node_modules --exclude .next --exclude '**/tests/**'

.PHONY: gates
gates: ## Repository gates that need no project dependencies
	scripts/ci/no_placeholders.sh
	scripts/ci/allowlist_shrinks.sh
	$(PYRUN) scripts/ci/check_egress.py
	$(PYRUN) scripts/ci/check_metrics_catalog.py
	$(PYRUN) scripts/ci/gen_slo_rules.py --check

.PHONY: slo-rules
slo-rules: ## Regenerate Prometheus SLO rules from docs/slo
	$(PYRUN) scripts/ci/gen_slo_rules.py

.PHONY: config-check
config-check: .env ## Validate compose files, Prometheus rules and the OTel collector config
	$(COMPOSE) config -q
	$(COMPOSE) --profile apps --profile prod config -q
	$(COMPOSE) -f docker-compose.yml -f infra/compose/prod.yml --profile apps --profile prod config -q
	docker run --rm --entrypoint sh -v "$(CURDIR)/infra/observability/prometheus:/p:ro" \
	  prom/prometheus:v3.7.3 -c 'promtool check rules /p/rules/*.yml'
	docker run --rm -v "$(CURDIR)/infra/observability/otel-collector/config.yaml:/c.yaml:ro" \
	  otel/opentelemetry-collector-contrib:0.140.0 validate --config=/c.yaml

.PHONY: ci-local
ci-local: gates config-check lint test ## Run the CI gates locally (no e2e, trivy or nightly jobs)
	@echo "ci-local: OK"
