"""Records real /ops/v1 responses (served from the upstream doubles) for the ops-web e2e test server.

Run from services/metrics: .venv/bin/python tests/record_ops_fixtures.py
Writes apps/ops-web/tests/fixtures/ops/*.json and ops-empty/*.json.
"""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

HERE = Path(__file__).parent
sys.path[:0] = [str(HERE), str(HERE.parent / "src")]

import jwt  # noqa: E402
import respx  # noqa: E402
from conftest import NOW  # noqa: E402
from cryptography.hazmat.primitives.asymmetric import rsa  # noqa: E402
from doubles import GLITCHTIP, ISSUER, Upstreams  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402
from onvizit_metrics.app import create_app  # noqa: E402

OUT = HERE.parents[2] / "apps" / "ops-web" / "tests" / "fixtures"
RANGED = ["overview", "slo", "load", "funnel", "fatigue", "safety", "medlog", "voice"]
PLAIN = [
    "events",
    "monitors",
    "packs",
    "models",
    "gpu",
    "access",
    "actions/pending",
    "voice/elevenlabs",
    "secrets",
    "stats/resets",
    "health",
    "alerts",
    "errors",
    "research",
]
PANELS = ["api_latency", "error_rate", "sessions"]


def main() -> None:
    import conftest

    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)
    jwks = {"keys": [{**jwk, "kid": "rec", "use": "sig", "alg": "RS256"}]}
    now = int(time.time())
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": "ops-console",
            "sub": "u-ops-2",
            "iat": now,
            "exp": now + 600,
            "amr": ["webauthn"],
            "realm_access": {"roles": ["platform_operator"]},
        },
        key,
        algorithm="RS256",
        headers={"kid": "rec"},
    )
    headers = {"Authorization": f"Bearer {token}"}
    from dataclasses import replace

    settings = replace(
        conftest.settings.__wrapped__(),
        glitchtip_url=GLITCHTIP,
        glitchtip_org="onvizit",
        glitchtip_token="recording-token",  # noqa: S106
        glitchtip_public_url="https://glitchtip.example.test",
    )
    for variant in ("ops", "ops-empty"):
        with respx.mock(assert_all_called=False) as router:
            ups = Upstreams(router, jwks)
            ups.empty = variant == "ops-empty"
            with TestClient(create_app(settings, clock=lambda: NOW, telemetry=False)) as c:
                calls = [
                    (f"{n}-{r}", f"/ops/v1/{n}?range={r}")
                    for n in RANGED
                    for r in ("day", "week", "month", "6m")
                ]
                calls += [(n.replace("/", "-"), f"/ops/v1/{n}") for n in PLAIN]
                calls += [
                    (f"timeseries-{p}-{r}", f"/ops/v1/timeseries?panel={p}&range={r}")
                    for p in PANELS
                    for r in ("1h", "24h", "7d")
                ]
                calls += [
                    ("medlog-run", "/ops/v1/medlog?range=day&run_id=0193a1b2-0000-7000-8000-0000000000aa"),
                    ("pack-diff", "/ops/v1/packs/kardiyoloji@2.5.0/diff"),
                ]
                for name, path in calls:
                    r = c.get(path, headers=headers)
                    assert r.status_code == 200, (path, r.text)
                    dest = OUT / variant / f"{name}.json"
                    dest.parent.mkdir(parents=True, exist_ok=True)
                    dest.write_text(
                        json.dumps(r.json(), ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
                    )


if __name__ == "__main__":
    main()
