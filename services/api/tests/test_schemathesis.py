"""Property-based API fuzzing from the generated OpenAPI document (schemathesis)."""

from __future__ import annotations

import contextlib
import shutil
import signal
import sys
from collections.abc import Iterator
from pathlib import Path

import pytest
import schemathesis
from hypothesis import HealthCheck, settings
from schemathesis.checks import not_a_server_error

from onvizit_api import consent_texts
from onvizit_api.app import create_app
from tests.conftest import INTERNAL_TOKEN, make_settings
from tests.engine_double import ProtocolEngineDouble, RegistryDouble
from tests.stubs import InferenceDouble, IssuerDouble, network

pytestmark = pytest.mark.integration
ISSUER = IssuerDouble()


@schemathesis.serializer("audio/webm", "audio/ogg")
def _raw_audio(ctx, value):
    return value if isinstance(value, bytes) else str(value).encode()


#: The shipped consent text hashes (12-24 review A2), the one content file ``GET /booth/consent-texts`` reads.
CONSENT = Path(__file__).resolve().parents[3] / "content" / consent_texts.FILE


@pytest.fixture
def api_schema(db_url, tmp_path):
    # The suite runs from services/api, where the default relative packs_dir finds nothing: the consent text
    # hashes are put where the endpoint looks (beside an empty packs dir), and nothing else of the content.
    packs = tmp_path / "content" / "packs"
    packs.mkdir(parents=True)
    (packs.parent / consent_texts.FILE).parent.mkdir()
    shutil.copy(CONSENT, packs.parent / consent_texts.FILE)
    app = create_app(
        make_settings(db_url, tmp_path, db_pool="null", packs_dir=str(packs)),
        engine=ProtocolEngineDouble(),
        registry=RegistryDouble(),
        http_client=network(ISSUER, InferenceDouble()),
        telemetry=False,
    )
    return schemathesis.openapi.from_asgi("/openapi.json", app)


schema = schemathesis.pytest.from_fixture("api_schema")

#: Seconds one fuzzed request may take. A request that never returns would be a booth that hangs; without
#: this bound it used the whole CI shard (90 min) and named nothing.
CASE_DEADLINE_S = 60


class CaseHung(AssertionError):
    pass


@contextlib.contextmanager
def deadline(case) -> Iterator[None]:
    """Fail this case by name (method, path, query, body) when it is still running after CASE_DEADLINE_S."""

    def _hung(signum, frame):
        what = (
            f"{case.method} {case.formatted_path} did not answer in {CASE_DEADLINE_S} s: "
            f"query={case.query!r} body={case.body!r}"
        )
        # Printed at once: in the log even if the teardown after the raise hangs too.
        print(f"\ntest_schemathesis: {what}", file=sys.stderr, flush=True)
        raise CaseHung(what)

    previous = signal.signal(signal.SIGALRM, _hung)
    signal.alarm(CASE_DEADLINE_S)
    try:
        yield
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, previous)


@schema.parametrize()
@settings(max_examples=8, deadline=None, suppress_health_check=list(HealthCheck))
def test_no_server_errors(case):
    headers = {
        "X-Internal-Token": INTERNAL_TOKEN,
        "Authorization": f"Bearer {ISSUER.token('staff', 'staff', ['booth_staff'])}",
    }
    if case.path.startswith(
        (
            "/internal/ops/audit",
            "/internal/ops/actions",
            "/internal/ops/packs",
            "/api/v1/signed-documents",
        )
    ):
        ops_token = ISSUER.token("ops", "ops-a", ["platform_operator"], acr="webauthn", amr=["pwd", "hwk"])
        headers["Authorization"] = f"Bearer {ops_token}"
    with deadline(case):
        case.call_and_validate(headers=headers, checks=[not_a_server_error])
