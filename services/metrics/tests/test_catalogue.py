import re
from pathlib import Path

import pytest
import yaml

from onvizit_metrics import catalogue
from onvizit_metrics.config import Settings

ROOT = Path(__file__).resolve().parents[3]
USED = Path(__file__).resolve().parents[1] / "metrics_used.yaml"
SUFFIX = re.compile(r"_(bucket|count|sum)$")


def _used() -> set[str]:
    raw = yaml.safe_load(USED.read_text(encoding="utf-8"))
    return {m["name"] for m in raw["metrics"] + raw.get("requested", [])} | set(raw.get("builtin", []))


def _base(name: str) -> str:
    return SUFFIX.sub("", name)


def test_catalogue_is_versioned_and_parses():
    cat = catalogue.load()
    assert cat.version >= 1
    assert cat.targets["ranker_latency_budget_ms"] == 800
    assert cat.focal_slo == "api/intake-on-time"


def test_every_expression_metric_is_declared():
    cat = catalogue.load()
    used = _used()
    for text in cat.queries.values():
        for name in re.findall(r"\bonvizit_[a-z0-9_]+", text):
            assert _base(name) in used, name
    for name in cat.metric_names():
        assert _base(name) in used, name


def test_declared_metrics_exist_in_repo_catalogue():
    path = ROOT / "metrics_catalog.yaml"
    if not path.is_file():
        pytest.skip("metrics_catalog.yaml not present yet (owned by infra)")
    from onvizit_obs import load_catalog

    catalogued = load_catalog(path)
    raw = yaml.safe_load(USED.read_text(encoding="utf-8"))
    missing = sorted(m["name"] for m in raw["metrics"] if m["name"] not in catalogued)
    assert not missing, f"metrics_catalog.yaml lacks: {missing}"
    requested = [m["name"] for m in raw.get("requested", [])]
    promoted = sorted(n for n in requested if n in catalogued)
    assert not promoted, f"move from requested to metrics in metrics_used.yaml: {promoted}"


def test_expr_substitution():
    cat = catalogue.load()
    assert "[3600s]" in cat.expr("intakes_completed", step="3600s")


def test_settings_from_env(monkeypatch):
    monkeypatch.setenv("OPS_OIDC_ISSUER", "https://id.example/realms/ops/")
    monkeypatch.setenv("OPS_WEBAUTHN_AMR", "hwk, webauthn ,")
    s = Settings.from_env()
    assert s.oidc_issuer == "https://id.example/realms/ops"
    assert s.jwks_url == "https://id.example/realms/ops/protocol/openid-connect/certs"
    assert s.webauthn_amr == frozenset({"hwk", "webauthn"})
    assert str(s.timezone) == "Europe/Istanbul"


def test_app_with_telemetry(monkeypatch, settings, upstreams):
    from fastapi.testclient import TestClient

    from onvizit_metrics.app import create_app

    monkeypatch.setenv("OTEL_SDK_DISABLED", "true")
    with TestClient(create_app(settings)) as c:
        assert c.get("/healthz").status_code == 200
