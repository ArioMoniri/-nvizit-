"""Booth BFF integration: departments, X-Staff-Authorization, RED acknowledgement, STT relay."""

from __future__ import annotations

import asyncio
import contextlib
import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from onvizit_api.app import create_app
from onvizit_api.consent import HEALTH_DATA
from tests.conftest import INTERNAL, make_settings
from tests.engine_double import ProtocolEngineDouble, RegistryDouble
from tests.flows import TEXT_HASH, to_questions
from tests.stubs import InferenceDouble, network

pytestmark = pytest.mark.integration


NO_NAMES = {"en": None, "ar": None, "ru": None}


async def test_departments_listing(client):
    r = await client.get("/api/v1/booth/departments")
    assert r.json() == [
        {"code": "kardiyoloji", "name_tr": "Kardiyoloji", "names": NO_NAMES},
        {"code": "noroloji", "name_tr": "Nöroloji", "names": NO_NAMES},
    ]


async def test_start_accepts_x_staff_authorization(client, issuer):
    token = issuer.token("staff", "staff-9", ["booth_staff"])
    r = await client.post(
        "/api/v1/booth/sessions",
        headers={"X-Staff-Authorization": f"Bearer {token}"},
        json={"first_name": "A", "last_name": "B", "protocol_no": "P", "language": "tr"},
    )
    assert r.status_code == 201


async def test_red_acknowledgement(client, staff_headers, issuer, raw_dsn):
    import asyncpg

    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    staff = {"X-Staff-Authorization": f"Bearer {issuer.token('staff', 'nurse-1', ['booth_staff'])}"}
    r = await client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=staff)
    assert r.status_code == 409
    for n, item in enumerate(["cp_present", "cp_rest"]):
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": item, "value": "yes", "mode": "typed", "client_ts": f"r{n}"},
            )
        ).json()
    assert state["screen"] == "red"
    assert (await client.post(f"/api/v1/sessions/{sid}/red/acknowledge")).status_code == 401
    patient_token = {"X-Staff-Authorization": f"Bearer {issuer.token('staff', 'x', ['kiosk'])}"}
    assert (
        await client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=patient_token)
    ).status_code == 403
    r = await client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=staff)
    assert r.status_code == 200 and r.json()["screen"] == "red"
    r2 = await client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=staff)
    assert r2.json() == r.json()
    conn = await asyncpg.connect(raw_dsn)
    try:
        types = [row["type"] for row in await conn.fetch("SELECT type FROM events ORDER BY seq")]
        audits = await conn.fetch("SELECT action, actor_sub FROM audit_log WHERE stream='admin_audit.v1'")
    finally:
        await conn.close()
    assert types.count("red_acknowledged") == 1
    assert [(a["action"], a["actor_sub"]) for a in audits] == [("red.acknowledged", "nurse-1")]
    chains = (await client.get("/internal/ops/chains", headers=INTERNAL)).json()["data"]
    assert all(v["ok"] for v in chains.values())


class UpstreamDouble:
    """Stands in for the inference STT WebSocket (tests only)."""

    def __init__(self) -> None:
        self.sent: list[bytes | str] = []
        self.queue: asyncio.Queue[str | None] = asyncio.Queue()

    async def send(self, message: bytes | str) -> None:
        self.sent.append(message)
        if isinstance(message, bytes):
            await self.queue.put(
                json.dumps({"type": "final", "text": "göğsüm ağrıyor", "words": [], "stt_run_id": "r-1"})
            )
        elif json.loads(message).get("type") == "end":
            await self.queue.put(None)

    def __aiter__(self):
        return self

    async def __anext__(self) -> str:
        item = await self.queue.get()
        if item is None:
            raise StopAsyncIteration
        return item


def _ws_app(db_url, tmp_path, issuer, upstream: UpstreamDouble | None, fail: bool = False):
    @contextlib.asynccontextmanager
    async def connect(url, headers):
        assert (
            url.endswith("/internal/stt/" + url.rsplit("/", 1)[1])
            and headers["Authorization"] == "Bearer inf"
        )
        if fail:
            raise OSError("down")
        yield upstream

    return create_app(
        make_settings(db_url, tmp_path, db_pool="null"),
        engine=ProtocolEngineDouble(),
        registry=RegistryDouble(),
        http_client=network(issuer, InferenceDouble()),
        telemetry=False,
        stt_connect=connect,
    )


def _cookie(tc: TestClient) -> dict[str, str]:
    from onvizit_api.deps import COOKIE_NAME

    value = tc.cookies.get(COOKIE_NAME)
    return {"cookie": f"{COOKIE_NAME}={value}"} if value else {}


def _sync_session(tc: TestClient, issuer, scopes: list[str]) -> str:
    r = tc.post(
        "/api/v1/booth/sessions",
        headers={"Authorization": f"Bearer {issuer.token('staff', 's', ['booth_staff'])}"},
        json={"first_name": "A", "last_name": "B", "protocol_no": "P", "language": "tr"},
    )
    sid = r.json()["session_id"]
    r = tc.post(
        f"/api/v1/sessions/{sid}/consent",
        json={"terms_version": "v", "scopes": scopes, "text_sha256": {s: TEXT_HASH for s in scopes}},
    )
    assert r.status_code == 200
    return sid


def test_stt_relay(db_url, tmp_path, issuer):
    upstream = UpstreamDouble()
    with TestClient(_ws_app(db_url, tmp_path, issuer, upstream), base_url="https://testserver") as tc:
        sid = _sync_session(
            tc, issuer, ["health_data_processing", "ai_processing_cross_border", "voice_recording"]
        )
        with tc.websocket_connect(f"/api/v1/sessions/{sid}/stt", headers=_cookie(tc)) as ws:
            ws.send_bytes(b"\x00\x01" * 160)
            assert ws.receive_json()["type"] == "final"
            ws.send_text(json.dumps({"type": "end"}))
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
    assert upstream.sent[0] == b"\x00\x01" * 160


def test_stt_requires_cookie_and_consent(db_url, tmp_path, issuer):
    with TestClient(_ws_app(db_url, tmp_path, issuer, UpstreamDouble()), base_url="https://testserver") as tc:
        sid = _sync_session(tc, issuer, ["health_data_processing"])
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            tc.websocket_connect(f"/api/v1/sessions/{sid}/stt", headers=_cookie(tc)) as ws,
        ):
            ws.receive_json()
        assert exc.value.code == 4403
        tc.cookies.clear()
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            tc.websocket_connect(f"/api/v1/sessions/{sid}/stt", headers=_cookie(tc)) as ws,
        ):
            ws.receive_json()
        assert exc.value.code == 4401


def test_stt_needs_the_ai_consent_in_the_cloud_only(db_url, tmp_path, issuer):
    """Issue #271 (site report: "Mikrofona ulaşamadım"): on the pod speech to text is the hospital's own,
    so the relay takes health + voice; the cloud still needs the AI / cross-border consent too (owner
    decision 149)."""
    upstream = UpstreamDouble()
    app = _ws_app(db_url, tmp_path, issuer, upstream)
    with TestClient(app, base_url="https://testserver") as tc:
        sid = _sync_session(tc, issuer, ["health_data_processing", "voice_recording"])
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            tc.websocket_connect(f"/api/v1/sessions/{sid}/stt", headers=_cookie(tc)) as ws,
        ):
            ws.receive_json()
        assert exc.value.code == 4403  # cloud: unchanged
        svc = app.state.services
        svc.settings = svc.settings.model_copy(update={"deployment": "onprem"})
        with tc.websocket_connect(f"/api/v1/sessions/{sid}/stt", headers=_cookie(tc)) as ws:
            ws.send_bytes(b"\x00\x01" * 160)
            assert ws.receive_json()["type"] == "final"
            ws.send_text(json.dumps({"type": "end"}))
            with pytest.raises(WebSocketDisconnect):
                ws.receive_json()
        only_health = _sync_session(tc, issuer, ["health_data_processing"])
        with (
            pytest.raises(WebSocketDisconnect) as exc,
            tc.websocket_connect(f"/api/v1/sessions/{only_health}/stt", headers=_cookie(tc)) as ws,
        ):
            ws.receive_json()
        assert exc.value.code == 4403  # the voice consent is still needed on the pod


def test_stt_upstream_failure(db_url, tmp_path, issuer):
    with TestClient(_ws_app(db_url, tmp_path, issuer, None, fail=True), base_url="https://testserver") as tc:
        sid = _sync_session(
            tc, issuer, ["health_data_processing", "ai_processing_cross_border", "voice_recording"]
        )
        with tc.websocket_connect(f"/api/v1/sessions/{sid}/stt", headers=_cookie(tc)) as ws:
            assert ws.receive_json() == {"type": "error", "code": "stt_unavailable", "stt_run_id": None}


def test_upstream_url():
    import uuid

    from onvizit_api.stt import upstream_url

    sid = uuid.UUID(int=1)
    assert upstream_url("https://inf:8000/", sid) == f"wss://inf:8000/internal/stt/{sid}?language=tr"
    assert upstream_url("http://inf", sid, "ar") == f"ws://inf/internal/stt/{sid}?language=ar"
    assert upstream_url("http://inf", sid) == f"ws://inf/internal/stt/{sid}?language=tr"
