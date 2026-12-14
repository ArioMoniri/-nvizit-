"""Keyed withdrawal-code hashes (compliance review G6 / A14): HMAC, dual read of old rows, re-keying."""

from __future__ import annotations

import base64
import hashlib
import hmac
import uuid

import asyncpg
import pytest

from onvizit_api import codehash, consent, research
from onvizit_api.codehash import LocalCodeHasher, OpenBaoCodeHasher
from onvizit_api.db import make_engine, make_sessionmaker
from tests.conftest import KEK, client_for
from tests.flows import sign_from_questions, to_questions
from tests.test_research import ON, rows
from tests.test_research_passage import passage
from tests.test_research_passage import research as research_answer

pytestmark = pytest.mark.integration
HASHER = LocalCodeHasher(base64.b64decode(KEK))
CODE = "ABCD-EFGH-JK23"


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def _sql(dsn: str, sql: str, *args) -> None:
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(sql, *args)
    finally:
        await conn.close()


async def _legacy_ledger(dsn: str, sid: str, code: str) -> None:
    """Rewrite the session's ledger code hash to the pre-G6 unkeyed form (superuser, triggers off)."""
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute("ALTER TABLE consent_ledger DISABLE TRIGGER consent_ledger_append_only")
        await conn.execute(
            "UPDATE consent_ledger SET withdrawal_code_hash=$1"
            " WHERE session_id=$2 AND withdrawal_code_hash IS NOT NULL",
            codehash.legacy_consent_hash(code),
            uuid.UUID(sid),
        )
        await conn.execute("ALTER TABLE consent_ledger ENABLE TRIGGER consent_ledger_append_only")
    finally:
        await conn.close()


async def _legacy_record(dsn: str, code: str) -> None:
    await _sql(
        dsn,
        "UPDATE research_records SET withdrawal_code_sha256=$1, code_hash_scheme='sha256'",
        codehash.legacy_record_hash(code),
    )


# ---------------------------------------------------------------- hashers


async def test_local_hasher_is_keyed_and_domain_separated():
    other = LocalCodeHasher(b"o" * 32)
    keyed = await codehash.consent_hash(HASHER, CODE)
    assert len(keyed) == 64 and int(keyed, 16) >= 0
    assert keyed != codehash.legacy_consent_hash(CODE)
    assert keyed != await codehash.consent_hash(other, CODE)
    assert keyed == await codehash.consent_hash(HASHER, " abcd-efgh-jk23 ")
    assert keyed != await codehash.record_hash(HASHER, CODE)
    with pytest.raises(ValueError):
        LocalCodeHasher(b"short")


class _Transit:
    def __init__(self, version: int = 1) -> None:
        self.calls: list[dict] = []
        self.version = version

    def generate_hmac(self, **kwargs):
        self.calls.append(kwargs)
        mac = hmac.new(b"bao", base64.b64decode(kwargs["hash_input"]), hashlib.sha256).digest()
        return {"data": {"hmac": f"vault:v{self.version}:{base64.b64encode(mac).decode()}"}}


class _Client:
    def __init__(self, transit: _Transit) -> None:
        self.secrets = type("S", (), {"transit": transit})()


async def test_openbao_hasher_pins_key_version_and_returns_hex():
    transit = _Transit()
    hasher = OpenBaoCodeHasher(_Client(transit), "withdrawal-codes", "transit")
    out = await hasher.digest(b"data")
    assert out == hmac.new(b"bao", b"data", hashlib.sha256).hexdigest()
    (call,) = transit.calls
    assert call["name"] == "withdrawal-codes" and call["key_version"] == 1
    assert call["algorithm"] == "sha2-256" and call["mount_point"] == "transit"
    with pytest.raises(ValueError, match="version"):
        await OpenBaoCodeHasher(_Client(_Transit(version=2)), "k").digest(b"data")


# ---------------------------------------------------------------- ledger


async def test_ledger_stores_keyed_hash_and_still_reads_old_rows(sm, raw_dsn):
    sid, old_sid = uuid.uuid4(), uuid.uuid4()
    async with sm() as db, db.begin():
        await consent.record(
            db,
            sid,
            consent.RESEARCH,
            "granted",
            "patient",
            "r1",
            "b" * 64,
            withdrawal_code=CODE,
            hasher=HASHER,
        )
        with pytest.raises(ValueError, match="hasher"):
            await consent.record(db, sid, consent.RESEARCH, "granted", "patient", withdrawal_code=CODE)
    (stored,) = await rows(raw_dsn, "SELECT withdrawal_code_hash FROM consent_ledger")
    assert stored["withdrawal_code_hash"] == await codehash.consent_hash(HASHER, CODE)
    assert stored["withdrawal_code_hash"] != codehash.legacy_consent_hash(CODE)
    # a row written before the change (unkeyed sha256) is still found
    old_code = "ZZZZ-YYYY-2345"
    await _sql(
        raw_dsn,
        "INSERT INTO consent_ledger (session_id, scope, action, actor, withdrawal_code_hash, at)"
        " VALUES ($1, 'research', 'granted', 'patient', $2, now())",
        old_sid,
        codehash.legacy_consent_hash(old_code),
    )
    async with sm() as db:
        assert await consent.session_for_withdrawal_code(db, CODE.lower(), HASHER) == sid
        assert await consent.session_for_withdrawal_code(db, old_code, HASHER) == old_sid
        assert await consent.session_for_withdrawal_code(db, "XXXX-XXXX-XXXX", HASHER) is None


# ---------------------------------------------------------------- research records


async def _granted(app, client, staff_headers, raw_dsn, *, passage_line: bool = False) -> tuple[str, str]:
    sid, state = await to_questions(client, staff_headers)
    await sign_from_questions(client, sid, state)
    r = await research_answer(client, sid, passage=passage_line or None)
    assert r.status_code == 200
    return sid, r.json()["withdrawal_code"]


async def test_new_research_answer_stores_only_keyed_hashes(app_factory, staff_headers, raw_dsn):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, code = await _granted(app, client, staff_headers, raw_dsn)
    (record,) = await rows(raw_dsn, "SELECT withdrawal_code_sha256, code_hash_scheme FROM research_records")
    assert record["code_hash_scheme"] == "hmac"
    assert record["withdrawal_code_sha256"] == await codehash.record_hash(HASHER, code)
    assert record["withdrawal_code_sha256"] != codehash.legacy_record_hash(code)
    ledger = await rows(
        raw_dsn, "SELECT withdrawal_code_hash FROM consent_ledger WHERE withdrawal_code_hash IS NOT NULL"
    )
    assert [r["withdrawal_code_hash"] for r in ledger] == [await codehash.consent_hash(HASHER, code)]


async def test_withdraw_with_code_issued_before_the_change(app_factory, staff_headers, raw_dsn, tmp_path):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, code = await _granted(app, client, staff_headers, raw_dsn)
        await _legacy_ledger(raw_dsn, sid, code)
        await _legacy_record(raw_dsn, code)
        client.cookies.clear()
        r = await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
    assert r.status_code == 200 and r.json() == {"withdrawn": True}
    assert await rows(raw_dsn, "SELECT * FROM research_records") == []


async def test_old_record_is_rehashed_on_next_use(app_factory, staff_headers, raw_dsn):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, code = await _granted(app, client, staff_headers, raw_dsn, passage_line=True)
        await _legacy_ledger(raw_dsn, sid, code)
        await _legacy_record(raw_dsn, code)
        r = await passage(client, sid, code)
        assert r.status_code == 202, r.text
    (record,) = await rows(raw_dsn, "SELECT withdrawal_code_sha256, code_hash_scheme FROM research_records")
    assert record["code_hash_scheme"] == "hmac"
    assert record["withdrawal_code_sha256"] == await codehash.record_hash(HASHER, code)


async def test_wrap_legacy_rekeys_old_records_without_the_code(app_factory, staff_headers, raw_dsn, sm):
    app = app_factory(**ON)
    async with client_for(app) as client:
        sid, code = await _granted(app, client, staff_headers, raw_dsn)
        await _legacy_record(raw_dsn, code)
        async with sm() as db, db.begin():
            assert await research.wrap_legacy_hashes(db, HASHER) == 1
        async with sm() as db, db.begin():
            assert await research.wrap_legacy_hashes(db, HASHER) == 0
        (record,) = await rows(
            raw_dsn, "SELECT withdrawal_code_sha256, code_hash_scheme FROM research_records"
        )
        assert record["code_hash_scheme"] == "hmac_wrapped"
        assert record["withdrawal_code_sha256"] == await codehash.wrap_legacy(
            HASHER, codehash.legacy_record_hash(code)
        )
        client.cookies.clear()
        r = await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
    assert r.json() == {"withdrawn": True}
    assert await rows(raw_dsn, "SELECT * FROM research_records") == []


async def test_scheme_must_match_the_hash(app_factory, staff_headers, raw_dsn, sm):
    """An unkeyed hash stored under the keyed scheme is not accepted (no scheme confusion)."""
    app = app_factory(**ON)
    async with client_for(app) as client:
        await _granted(app, client, staff_headers, raw_dsn)
    code = "QQQQ-RRRR-2345"
    await _sql(
        raw_dsn,
        "UPDATE research_records SET withdrawal_code_sha256=$1, code_hash_scheme='hmac'",
        codehash.legacy_record_hash(code),
    )
    async with sm() as db:
        assert await research.find_record(db, HASHER, code) is None


async def test_daily_job_rekeys_old_records(app_factory, staff_headers, raw_dsn, sm):
    import httpx

    from onvizit_api.checkpoints import CheckpointJob

    app = app_factory(**ON)
    async with client_for(app) as client:
        _, code = await _granted(app, client, staff_headers, raw_dsn)
    await _legacy_record(raw_dsn, code)
    async with httpx.AsyncClient() as http:
        done = await CheckpointJob(sm, http, None, HASHER, interval_s=0).run_once()
    assert done["rekeyed"] == 1
    (record,) = await rows(raw_dsn, "SELECT code_hash_scheme FROM research_records")
    assert record["code_hash_scheme"] == "hmac_wrapped"
