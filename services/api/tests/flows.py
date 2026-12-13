"""Reusable booth flow steps for integration tests."""

from __future__ import annotations

import base64
from typing import Any

import httpx

from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, VOICE

TEXT_HASH = "a" * 64
PNG = base64.b64encode(b"\x89PNG\r\n\x1a\n" + b"\x00" * 32).decode()
ATTESTATIONS = ["read_aloud", "content_correct", "kvkk_ack"]


async def start(client: httpx.AsyncClient, staff_headers: dict[str, str], **extra: Any) -> str:
    body = {"first_name": "Ayşe", "last_name": "Yılmaz", "protocol_no": "P-778899", "language": "tr", **extra}
    r = await client.post("/api/v1/booth/sessions", json=body, headers=staff_headers)
    assert r.status_code == 201, r.text
    return r.json()["session_id"]


async def give_consent(
    client: httpx.AsyncClient,
    sid: str,
    scopes: list[str] | None = None,
    research_interest: bool | None = None,
) -> dict[str, Any]:
    scopes = scopes or [HEALTH_DATA, AI_CROSS_BORDER, VOICE]
    body: dict[str, Any] = {
        "terms_version": "kvkk-2026-01",
        "scopes": scopes,
        "text_sha256": {s: TEXT_HASH for s in scopes},
    }
    if research_interest is not None:
        body["research_interest"] = research_interest
    r = await client.post(f"/api/v1/sessions/{sid}/consent", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def to_questions(
    client: httpx.AsyncClient,
    staff_headers: dict[str, str],
    scopes: list[str] | None = None,
    narrative: str = "Göğsümde iki gündür ağrı var.",
) -> tuple[str, dict[str, Any]]:
    sid = await start(client, staff_headers)
    await give_consent(client, sid, scopes)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    assert r.status_code == 200, r.text
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"text": narrative, "source": "typed"})
    assert r.status_code == 200, r.text
    state = r.json()
    if state["screen"] == "confirm":
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        state = r.json()
    return sid, state


GREEN_ANSWERS = {
    "cp_present": "no",
    "cp_rest": "no",
    "dyspnea": "no",
    "onset_days": 2,
    "smoker": "former",
    "symptoms": ["cough"],
    "notes": "Geceleri daha kötü oluyor.",
    "palpitations": "no",
    "edema": "no",
}


async def answer_all(
    client: httpx.AsyncClient, sid: str, state: dict[str, Any], answers: dict[str, Any] | None = None
) -> dict[str, Any]:
    answers = answers or GREEN_ANSWERS
    n = 0
    while state["screen"] == "question":
        q = state["question"]
        n += 1
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": q["item_id"],
                "value": answers[q["item_id"]],
                "mode": "typed",
                "client_ts": f"2026-12-10T10:00:{n:02d}Z",
            },
        )
        assert r.status_code == 200, r.text
        state = r.json()
    return state


async def to_signed(client: httpx.AsyncClient, staff_headers: dict[str, str]) -> tuple[str, dict[str, Any]]:
    sid, state = await to_questions(client, staff_headers)
    return sid, await sign_from_questions(client, sid, state)


async def sign_from_questions(client: httpx.AsyncClient, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    state = await answer_all(client, sid, state)
    assert state["screen"] == "summary"
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    r = await client.post(
        f"/api/v1/sessions/{sid}/summary/approve",
        json={"section_ids": "all", "document_hash": summary["document_hash"]},
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"/api/v1/sessions/{sid}/readback",
        files={"audio": ("r.webm", b"\x1aE\xdf\xa3" + b"0" * 100, "audio/webm")},
        data={
            "document_hash": summary["document_hash"],
            "duration_ms": "4200",
            "transcript": summary["readback_text_tr"],
        },
    )
    assert r.status_code == 200, r.text
    r = await client.post(
        f"/api/v1/sessions/{sid}/signature",
        json={
            "document_hash": summary["document_hash"],
            "attestations": ATTESTATIONS,
            "signature_png_b64": PNG,
            "signed_at_client": "2026-12-10T10:05:00Z",
        },
    )
    assert r.status_code == 200, r.text
    return r.json()


async def patient_summary(client: httpx.AsyncClient, sid: str) -> dict[str, Any]:
    """The patient's summary. ``GET /summary`` answers from the end check on (sim review r11, C3: 409
    ``invalid_screen`` before); earlier, the tests that check what the patient's summary holds read the
    same summary from the service (the content the route serves later)."""
    r = await client.get(f"/api/v1/sessions/{sid}/summary")
    if r.status_code == 409 and r.json()["error"]["code"] == "invalid_screen":
        import uuid

        from onvizit_api.booth_service import BoothService

        svc = client._transport.app.state.services  # type: ignore[attr-defined]
        async with svc.sessionmaker() as db, db.begin():
            return await BoothService(svc).summary(db, uuid.UUID(sid))
    assert r.status_code == 200, r.text
    return r.json()
