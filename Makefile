# Önvizit developer entry points. Requires uv and pnpm. Targets marked "cloud development only" also need
# docker (compose v2): they run today's hosted stack. The on-prem pod has no Docker; its gates are
# `make gates`, `make guards`, `make phi-canary`, `make test` and `make lint`.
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
dev-up: .env ## Cloud development only: start infra + app services (builds app images); http://onvizit.localhost:8080, http://ops.localhost:8080
	$(COMPOSE) --profile apps up -d --build --wait --wait-timeout 900
	@$(COMPOSE) --profile apps ps --format 'table {{.Service}}\t{{.Status}}'

.PHONY: infra-up
infra-up: .env ## Cloud development only: start platform services (no app images needed)
	$(COMPOSE) up -d --wait --wait-timeout 600 $(INFRA)

.PHONY: dev-down
dev-down: ## Cloud development only: stop everything (keeps volumes; use dev-clean to delete data)
	$(COMPOSE) --profile apps --profile prod down --remove-orphans

.PHONY: dev-clean
dev-clean: ## Cloud development only: stop everything and delete all volumes
	$(COMPOSE) --profile apps --profile prod down --remove-orphans --volumes

.PHONY: test
test: ## Python tests with coverage gates + Node unit tests
	scripts/ci/coverage_gates.sh
	pnpm -r test

.PHONY: lint
lint: ## ruff, import-linter, typecheck, eslint, semgrep (custom PHI rules)
	uv run ruff check .
	uv run ruff format --check .
	uv run --with import-linter lint-imports .importlinter
	pnpm -r typecheck
	pnpm -r lint
	uvx --python 3.12 semgrep scan --metrics=off --error --severity ERROR --config .semgrep/ \
	  --exclude node_modules --exclude .next --exclude '**/tests/**'
	SEMGREP="uvx --python 3.12 semgrep" scripts/ci/semgrep_rule_tests.sh

.PHONY: bundle
bundle: ## The on-prem bundle: dist/onvizit-<version>-linux-x86_64.run (CLIPS=<clip export> or CLIPS=none)
	@test -n "$(CLIPS)" || { echo "make bundle CLIPS=<clip export folder> (or CLIPS=none)"; exit 2; }
	scripts/bundle/build_bundle.sh $(if $(filter none,$(CLIPS)),--no-clips,--clips $(CLIPS))

.PHONY: installer-test
installer-test: ## Installer tests: build two bundles, install, re-run, upgrade, rollback (needs ONVIZIT_TEST_PG)
	shellcheck --severity=style scripts/bundle/install.sh scripts/bundle/build_bundle.sh scripts/bundle/selfextract.sh
	ONVIZIT_TEST_PG=$(ONVIZIT_TEST_PG) uv run pytest -q -o addopts="" scripts/bundle/tests

.PHONY: gates
gates: ## Repository gates that need no project dependencies
	scripts/ci/no_placeholders.sh
	scripts/ci/allowlist_shrinks.sh
	python3 scripts/ci/check_no_raw_form.py
	python3 scripts/ci/check_no_model_names.py
	$(PYRUN) scripts/ci/check_egress.py
	$(PYRUN) scripts/ci/check_metrics_catalog.py
	$(PYRUN) scripts/ci/gen_slo_rules.py --check

.PHONY: guards
guards: ## Repository guards: raw form, model names, property index, rebuild documents, access logs, CI wiring
	python3 scripts/ci/check_no_raw_form.py
	python3 scripts/ci/check_no_model_names.py
	uv run pytest -q -o addopts="" scripts/tests --ignore=scripts/tests/test_apply_wording_proposal.py

# Needs a PostgreSQL 16 the tests may create databases on. ONVIZIT_TEST_PG_LOG names its server log when
# it is not under /var/log/postgresql; ONVIZIT_CANARY_REQUIRE_PG_LOG=1 fails instead of skipping that scan.
ONVIZIT_TEST_PG ?= postgresql://postgres:onvizit_test@127.0.0.1:55433/postgres
.PHONY: phi-canary
phi-canary: ## PHI canary: a planted TC, name and phrase appear only in the columns the contract names
	cd services/api && ONVIZIT_TEST_PG=$(ONVIZIT_TEST_PG) uv run pytest -q -o addopts="" tests/test_phi_canary.py
	cd services/inference && uv run pytest -q -o addopts="" tests/test_server_logs.py

.PHONY: slo-rules
slo-rules: ## Regenerate Prometheus SLO rules from docs/slo
	$(PYRUN) scripts/ci/gen_slo_rules.py

.PHONY: config-check
config-check: .env ## Cloud development only: validate compose files, Prometheus rules and the OTel collector config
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
