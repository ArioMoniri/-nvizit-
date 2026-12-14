"""OpenBao service token lifecycle: renew-self, re-read of a re-issued token, readiness (no database).

Incident 2026-12-13: the periodic tokens issued by infra/openbao/init.sh were never renewed and expired
after 72 h; transit failed with 403 and every new booth session returned 500 while /readyz said ok.
"""

from __future__ import annotations

import asyncio
import logging
import types

import hvac.exceptions
import pytest
from prometheus_client import REGISTRY

from onvizit_api import app as app_module
from onvizit_api.config import Settings
from onvizit_api.crypto import OpenBaoKeyProvider, open_sealed, seal
from onvizit_api.openbao_token import OpenBaoToken
from onvizit_api.signing import OpenBaoTransitSigner, verify_ed25519
from tests.test_unit import TransitDouble

OLD = "s.old-token-value"  # noqa: S105 - test double values
NEW = "s.new-token-value"  # noqa: S105


class TokenApiDouble:
    """Imitates hvac's ``client.token`` + ``client.auth.token`` + ``client.secrets.transit``."""

    def __init__(self, valid: set[str], token: str = OLD) -> None:
        self.token = token
        self.valid = valid
        self.auth = types.SimpleNamespace(
            token=types.SimpleNamespace(renew_self=self.renew_self, lookup_self=self.lookup_self)
        )
        self.renewals: list[str] = []
        self.lookups: list[str] = []
        self._transit = TransitDouble()
        self.secrets = self
        self.transit = self

    def _require(self) -> None:
        if self.token not in self.valid:
            raise hvac.exceptions.Forbidden("permission denied")

    # client.auth.token
    def renew_self(self, increment=None):
        self._require()
        self.renewals.append(self.token)
        return {"auth": {"lease_duration": 259200, "renewable": True}}

    def lookup_self(self):
        self._require()
        self.lookups.append(self.token)
        return {"data": {"ttl": 200000, "period": 259200}}

    # client.secrets.transit (delegates to the real-key double after the token check)
    def __getattr__(self, name):
        method = getattr(self._transit, name)

        def call(*args, **kwargs):
            self._require()
            return method(*args, **kwargs)

        return call


def _sample(name: str, labels: dict[str, str] | None = None) -> float:
    return REGISTRY.get_sample_value(name, labels or {}) or 0.0


def _renewals(outcome: str) -> float:
    return _sample("onvizit_api_openbao_token_renewals_total", {"outcome": outcome})


@pytest.fixture
def token_file(tmp_path):
    path = tmp_path / "token"
    path.write_text(OLD + "\n")
    return path


async def test_renew_self_success_counts_and_sets_ttl(token_file):
    client = TokenApiDouble({OLD})
    tok = OpenBaoToken(client, str(token_file))
    before = _renewals("renewed")
    assert await tok.renew_once() is True
    assert client.renewals == [OLD]
    assert _renewals("renewed") == before + 1
    assert _sample("onvizit_api_openbao_token_ttl_seconds") == 259200


async def test_renew_rereads_reissued_token_after_403(token_file, caplog):
    client = TokenApiDouble({NEW})  # the old token expired; openbao-init re-issued one
    token_file.write_text(NEW + "\n")
    tok = OpenBaoToken(client, str(token_file))
    with caplog.at_level(logging.INFO):
        assert await tok.renew_once() is True
    assert client.token == NEW
    assert client.renewals == [NEW]
    text = caplog.text
    assert "openbao_token_reloaded" in text
    assert OLD not in text and NEW not in text


async def test_renew_failure_logs_status_only(token_file, caplog):
    client = TokenApiDouble(set())
    tok = OpenBaoToken(client, str(token_file))
    before = _renewals("failed")
    with caplog.at_level(logging.INFO):
        assert await tok.renew_once() is False
    assert _renewals("failed") == before + 1
    assert "openbao_token_renew_failed status=403" in caplog.text
    assert OLD not in caplog.text


async def test_renew_network_error_is_a_failure(token_file, caplog):
    class Down(TokenApiDouble):
        def renew_self(self, increment=None):
            raise ConnectionError("refused")

    tok = OpenBaoToken(Down({OLD}), str(token_file))
    with caplog.at_level(logging.WARNING):
        assert await tok.renew_once() is False
    assert "openbao_token_renew_failed status=unreachable" in caplog.text


def test_initial_token_read_from_file_when_env_token_empty(token_file):
    client = TokenApiDouble({OLD}, token="")
    OpenBaoToken(client, str(token_file))
    assert client.token == OLD


def test_missing_token_file_is_tolerated(tmp_path):
    client = TokenApiDouble({OLD})
    tok = OpenBaoToken(client, str(tmp_path / "absent"))
    assert tok.reload_from_file() is False
    assert client.token == OLD
    assert OpenBaoToken(client, "").reload_from_file() is False


def test_schedule_is_jittered_and_retries_sooner(token_file):
    tok = OpenBaoToken(TokenApiDouble({OLD}), str(token_file), renew_interval_s=43200, retry_interval_s=300)
    delays = {tok.next_delay(ok=True) for _ in range(50)}
    assert all(43200 * 0.9 <= d <= 43200 * 1.1 for d in delays)
    assert len(delays) > 1
    assert all(300 * 0.9 <= tok.next_delay(ok=False) <= 300 * 1.1 for _ in range(20))
    # A renewal interval longer than the 72 h token period would let the token lapse.
    with pytest.raises(ValueError):
        OpenBaoToken(TokenApiDouble({OLD}), "", renew_interval_s=72 * 3600)


async def test_renewal_loop_renews_at_start_and_on_schedule(token_file):
    client = TokenApiDouble({OLD})
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)
        if len(sleeps) >= 3:
            raise RuntimeError("stop")

    tok = OpenBaoToken(client, str(token_file), renew_interval_s=1000, retry_interval_s=10, sleep=fake_sleep)
    with pytest.raises(RuntimeError):
        await tok.run_renewal_loop()
    assert len(client.renewals) == 3  # renews immediately at start, then after each wait
    assert all(900 <= s <= 1100 for s in sleeps)


async def test_renewal_loop_retries_sooner_after_failure(token_file):
    client = TokenApiDouble(set())
    sleeps: list[float] = []

    async def fake_sleep(s: float) -> None:
        sleeps.append(s)
        if len(sleeps) == 2:
            client.valid.add(OLD)  # OpenBao reachable again
        if len(sleeps) >= 3:
            raise RuntimeError("stop")

    tok = OpenBaoToken(client, str(token_file), renew_interval_s=1000, retry_interval_s=10, sleep=fake_sleep)
    with pytest.raises(RuntimeError):
        await tok.run_renewal_loop()
    assert sleeps[0] <= 11 and sleeps[1] <= 11
    assert sleeps[2] >= 900


async def test_start_and_stop_run_the_loop_task(token_file):
    client = TokenApiDouble({OLD})
    tok = OpenBaoToken(client, str(token_file))
    tok.start()
    tok.start()  # idempotent
    for _ in range(20):
        if client.renewals:
            break
        await asyncio.sleep(0.01)
    await tok.stop()
    await tok.stop()
    assert client.renewals == [OLD]


async def test_call_retries_once_with_reissued_token(token_file):
    client = TokenApiDouble({NEW})
    tok = OpenBaoToken(client, str(token_file))
    provider = OpenBaoKeyProvider(client, "pii-data", token=tok)
    with pytest.raises(hvac.exceptions.Forbidden):
        await seal(provider, b"x", b"a")  # file still holds the dead token
    token_file.write_text(NEW)
    sealed = await seal(provider, "Ayşe".encode(), b"a")
    assert (await open_sealed(provider, sealed, b"a")).decode() == "Ayşe"
    signer = OpenBaoTransitSigner(client, "doc-signing", token=tok)
    sig, key_id = await signer.sign(b"doc")
    assert verify_ed25519(await signer.public_key(key_id), b"doc", sig)


async def test_readiness_check_is_cached_and_heals_after_reissue(token_file):
    now = [1000.0]
    client = TokenApiDouble({OLD})
    tok = OpenBaoToken(client, str(token_file), check_cache_s=60, clock=lambda: now[0])
    assert await tok.check() is True
    assert await tok.check() is True
    assert len(client.lookups) == 1  # cached
    client.valid.clear()  # the token expired
    now[0] += 61
    assert await tok.check() is False
    now[0] += 10
    assert await tok.check() is False  # failure cached too: /readyz stays cheap
    client.valid.add(NEW)
    token_file.write_text(NEW)
    now[0] += 61
    assert await tok.check() is True  # re-read the re-issued token
    assert client.token == NEW
    assert _sample("onvizit_api_openbao_token_ttl_seconds") == 200000


async def test_readiness_check_never_raises(token_file):
    class Down(TokenApiDouble):
        def lookup_self(self):
            raise ConnectionError("refused")

    tok = OpenBaoToken(Down({OLD}), str(token_file))
    assert await tok.check() is False


def test_builder_shares_one_token_manager():
    local = Settings(env="test", vault_backend="local")
    assert app_module.build_openbao_token(local) is None
    prod = Settings(
        env="production",
        database_url="postgresql+asyncpg://onvizit:generated@postgres:5432/onvizit",
        openbao_token="x",
        openbao_token_file="/nonexistent/token",
    )
    tok = app_module.build_openbao_token(prod)
    assert isinstance(tok, OpenBaoToken)
    assert isinstance(app_module.build_key_provider(prod, tok), OpenBaoKeyProvider)
    assert isinstance(app_module.build_signer(prod, tok), OpenBaoTransitSigner)
    checks = app_module.readiness_checks(None, tok)  # type: ignore[arg-type]
    assert set(checks) == {"database", "openbao"}
    assert set(app_module.readiness_checks(None, None)) == {"database"}  # type: ignore[arg-type]
