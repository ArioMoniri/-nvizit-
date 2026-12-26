"""Consent enforcement, AI gating, ranker fallback, idempotency, RED, idle expiry, research,
replay equality."""

from __future__ import annotations

import time
import uuid

import asyncpg
import pytest

from onvizit_api import projections
from onvizit_api.booth_service import BoothService
from onvizit_api.consent import AI_CROSS_BORDER, HEALTH_DATA, RESEARCH, VOICE
from onvizit_api.deps import COOKIE_NAME
from tests.conftest import INTERNAL, client_for
from tests.flows import TEXT_HASH, answer_all, give_consent, start, to_questions, to_signed

pytestmark = pytest.mark.integration


async def test_health_data_consent_is_required(client, staff_headers):
    sid = await start(client, staff_headers)
    r = await client.post(
        f"/api/v1/sessions/{sid}/consent",
        json={
            "terms_version": "v1",
            "scopes": [AI_CROSS_BORDER],
            "text_sha256": {AI_CROSS_BORDER: TEXT_HASH},
        },
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "consent_required"
    r = await client.post(
        f"/api/v1/sessions/{sid}/consent", json={"terms_version": "v1", "scopes": [HEALTH_DATA]}
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "consent_text_hash_required"
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    assert r.status_code == 403 and r.json()["error"]["scope"] == HEALTH_DATA


async def test_without_ai_consent_no_inference_calls(client, staff_headers, inference):
    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    assert state["question"]["item_id"] == "cp_present"
    state = await answer_all(client, sid, state)
    assert state["screen"] == "summary"
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    assert summary["readback_text_tr"].startswith("Göğsünüzde ağrı var mı?: no.")
    assert inference.calls == []


async def test_voice_requires_voice_consent(client, staff_headers):
    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    r = await client.post(f"/api/v1/sessions/{sid}/mode", json={"mode": "voice"})
    assert r.status_code == 403 and r.json()["error"]["scope"] == VOICE
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": state["question"]["item_id"], "value": "no", "mode": "voice", "client_ts": "t"},
    )
    assert r.status_code == 403
    r = await client.post(f"/api/v1/sessions/{sid}/mode", json={"mode": "typed"})
    assert r.status_code == 200 and r.json()["mode"] == "typed"


async def test_readback_attested_without_voice_consent(client, staff_headers, issuer):
    from tests.flows import ATTESTATIONS, PNG

    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    await answer_all(client, sid, state)
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    await client.post(
        f"/api/v1/sessions/{sid}/summary/approve",
        json={"section_ids": "all", "document_hash": summary["document_hash"]},
    )
    r = await client.post(
        f"/api/v1/sessions/{sid}/readback",
        files={"audio": ("r.webm", b"abc", "audio/webm")},
        data={"document_hash": summary["document_hash"], "duration_ms": "1"},
    )
    assert r.status_code == 403 and r.json()["error"]["scope"] == VOICE
    r = await client.post(
        f"/api/v1/sessions/{sid}/signature",
        json={
            "document_hash": summary["document_hash"],
            "attestations": ATTESTATIONS,
            "signature_png_b64": PNG,
            "signed_at_client": "t",
        },
    )
    assert r.status_code == 200
    del issuer


async def test_anonymiser_applied_before_extraction(client, staff_headers, inference):
    inference.extract_facts = [
        {
            "item_id": "cp_present",
            "value": "yes",
            "label_tr": "Göğüs ağrısı",
            "value_tr": "Var",
            "spans": [{"start": 0, "end": 5}],
        },
        {"item_id": "not_in_catalogue", "value": {}},
    ]
    text = "Ben Ayşe Yılmaz, protokol P-778899, tel 0532 123 45 67. 12.03.1980 doğumluyum. Göğsüm ağrıyor."
    sid, state = await to_questions(client, staff_headers, narrative=text)
    path, body = next(c for c in inference.calls if c[0] == "/internal/extract")
    for leak in ("Ayşe", "Yılmaz", "P-778899", "0532", "1980"):
        assert leak not in body["text"]
    assert "Göğsüm ağrıyor" in body["text"]
    # identifiers travel transiently for the inference-side scrub; consent flag on every lane call
    assert body["identifiers"] == ["Ayşe", "Yılmaz", "P-778899"]
    assert body["catalogue"] and all("item_id" in c for c in body["catalogue"])
    assert all(b["ai_processing_cross_border"] is True for _, b in inference.calls)
    assert all(h["x-onvizit-actor-role"] == "api" for h in inference.headers)
    assert inference.activity, "session activity is reported to the GPU controller"
    assert state["screen"] == "question"
    r = await client.get("/internal/ops/medlog?lane=extraction", headers=INTERNAL)
    stats = r.json()["data"][0]
    assert stats["schema_valid_rate"] == 0.0
    del sid, path


async def test_rejected_fact_marks_extraction_contradicted(client, staff_headers, inference):
    inference.extract_facts = [
        {
            "item_id": "cp_present",
            "value": "yes",
            "label_tr": "Göğüs ağrısı",
            "value_tr": "Var, 2 gündür",
            "spans": [{"start": 0, "end": 5}],
        }
    ]
    sid = await start(client, staff_headers)
    await give_consent(client, sid)
    await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    state = (
        await client.post(
            f"/api/v1/sessions/{sid}/narrative", json={"text": "Göğsüm ağrıyor", "source": "typed"}
        )
    ).json()
    assert state["screen"] == "confirm"
    fact = state["pending_confirmations"][0]
    assert fact["value_tr"] == "Var, 2 gündür" and fact["label_tr"] == "Göğüs ağrısı"
    r = await client.post(
        f"/api/v1/sessions/{sid}/confirmations",
        json={"decisions": [{"fact_id": str(uuid.uuid4()), "decision": "confirm"}]},
    )
    assert r.status_code == 409
    r = await client.post(
        f"/api/v1/sessions/{sid}/confirmations",
        json={"decisions": [{"fact_id": fact["fact_id"], "decision": "reject"}]},
    )
    assert r.status_code == 200 and r.json()["screen"] == "question"
    stats = (await client.get("/internal/ops/medlog?lane=extraction", headers=INTERNAL)).json()["data"][0]
    assert stats["stages"]["contradicted"] == 1


@pytest.mark.parametrize(
    ("setup", "reason"),
    [({"rank_delay_s": 1.2}, "deadline"), ({"rank_status": 500}, "http"), ({"rank_item": "made_up"}, "out")],
)
async def test_ranker_failures_fall_back_to_static_order(client, staff_headers, inference, setup, reason):
    for k, v in setup.items():
        setattr(inference, k, v)
    started = time.perf_counter()
    sid, state = await to_questions(client, staff_headers)
    assert state["question"]["item_id"] == "cp_present"
    assert time.perf_counter() - started < 3.0
    del sid, reason


async def test_ranker_deadline_is_800ms(app_factory, staff_headers, inference):
    inference.rank_delay_s = 2.0
    app = app_factory()
    async with client_for(app) as client:
        sid, _ = await to_questions(client, staff_headers)
        started = time.perf_counter()
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": "cp_present", "value": "no", "mode": "typed", "client_ts": "x"},
        )
        elapsed = time.perf_counter() - started
    assert r.status_code == 200 and r.json()["question"]["item_id"] == "cp_rest"
    assert elapsed < 1.5


async def test_answers_idempotent_and_validated(client, staff_headers):
    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    body = {"item_id": "cp_present", "value": "no", "mode": "typed", "client_ts": "2026-12-10T10:00:00Z"}
    first = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    again = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert first.status_code == again.status_code == 200
    assert first.json() == again.json()
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json={**body, "client_ts": "other"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "question_mismatch"
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={**body, "item_id": "cp_rest", "value": "maybe", "client_ts": "t2"},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_answer"
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={**body, "item_id": "cp_rest", "skipped": True, "client_ts": "t3"},
    )
    assert r.status_code == 422 and r.json()["error"]["code"] == "skip_not_allowed"
    del state


@pytest.mark.parametrize(
    ("answers", "bad_item", "bad"),
    [
        ({"cp_present": "no", "cp_rest": "no", "dyspnea": "no"}, "onset_days", "many"),
        ({"cp_present": "no", "cp_rest": "no", "dyspnea": "no", "onset_days": 3}, "smoker", "sometimes"),
        (
            {"cp_present": "no", "cp_rest": "no", "dyspnea": "no", "onset_days": 3, "smoker": "no"},
            "symptoms",
            [],
        ),
        (
            {
                "cp_present": "no",
                "cp_rest": "no",
                "dyspnea": "no",
                "onset_days": 3,
                "smoker": "no",
                "symptoms": ["fever"],
            },
            "notes",
            "   ",
        ),
    ],
)
async def test_answer_kind_validation(client, staff_headers, answers, bad_item, bad):
    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    n = 0
    while state["question"]["item_id"] != bad_item:
        n += 1
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={
                    "item_id": state["question"]["item_id"],
                    "value": answers[state["question"]["item_id"]],
                    "mode": "typed",
                    "client_ts": f"t{n}",
                },
            )
        ).json()
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": bad_item, "value": bad, "mode": "typed", "client_ts": "bad"},
    )
    assert r.status_code == 422


async def test_red_flag_moves_to_red_and_logs_triage(client, staff_headers):
    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    for n, item in enumerate(["cp_present", "cp_rest"]):
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": item, "value": "yes", "mode": "typed", "client_ts": f"r{n}"},
            )
        ).json()
    assert state["screen"] == "red"
    assert state["red"]["text_tr"] == "Lütfen hemen yanınızdaki görevliye haber verin."
    assert state["can_finish_early"] is False
    triage = (await client.get("/internal/ops/medlog?lane=triage", headers=INTERNAL)).json()["data"][0]
    assert triage["stages"]["validated"] == 1
    red = (await client.get("/internal/ops/red", headers=INTERNAL)).json()["data"]
    assert red == [{"department": "kardiyoloji", "sessions": 1, "clinicalSeverity": "red"}]
    safety = (await client.get("/internal/ops/safety", headers=INTERNAL)).json()
    event = safety["red_events_today"][0]
    # review finding 5: the RED rule, not the alphabetically first fired rule
    assert event["department"] == "kardiyoloji" and event["rule_id"] == "R_CP_REST"
    assert event["time_to_staff_alert_ms"] is None
    staff = {"X-Staff-Authorization": staff_headers["Authorization"]}
    # the staff token alone is enough (the BFF calls this from the staff side, without the booth cookie)
    async with client_for(client._transport.app) as staff_client:
        r = await staff_client.post(f"/api/v1/sessions/{sid}/red/acknowledge", headers=staff)
        assert r.status_code == 200, r.text
        assert (await staff_client.post(f"/api/v1/sessions/{sid}/red/acknowledge")).status_code == 401
    event = (await client.get("/internal/ops/safety", headers=INTERNAL)).json()["red_events_today"][0]
    assert event["time_to_staff_alert_ms"] >= 0 and set(event) == {
        "session_id",
        "at",
        "department",
        "rule_id",
        "time_to_staff_alert_ms",
    }


async def test_finish_early_keeps_t0_t1(client, staff_headers):
    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    r = await client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": "tired"})
    state = r.json()
    asked = []
    while state["screen"] == "question":
        item = state["question"]["item_id"]
        asked.append(item)
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={
                    "item_id": item,
                    "value": {"onset_days": 1}.get(item, "no"),
                    "mode": "typed",
                    "client_ts": item,
                },
            )
        ).json()
    assert asked == ["cp_present", "cp_rest", "dyspnea", "onset_days"]
    assert state["screen"] == "summary"
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    statuses = {i["item_id"]: i["status"] for i in summary["sections"][0]["items"]}
    assert statuses["smoker"] == "not_asked"
    fatigue = (await client.get("/internal/ops/fatigue", headers=INTERNAL)).json()
    assert fatigue["finish_early"] == {"rate": 1.0, "count": 1, "sessions": 1}
    keys = {(w["dimension"], w["key"]) for w in fatigue["where"]}
    assert ("department", "kardiyoloji") in keys and any(d == "previous_questions" for d, _ in keys)


async def test_progress_never_decreases_when_plan_adds_items(client, staff_headers, inference):
    inference.plan_items = ["palpitations", "edema", "unknown_item"]
    inference.rank_status = 500
    sid, state = await to_questions(client, staff_headers)
    fractions = [state["progress"]["fraction"]]
    n = 0
    from tests.flows import GREEN_ANSWERS

    while state["screen"] == "question":
        n += 1
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={
                    "item_id": state["question"]["item_id"],
                    "value": GREEN_ANSWERS[state["question"]["item_id"]],
                    "mode": "typed",
                    "client_ts": f"p{n}",
                },
            )
        ).json()
        fractions.append(state["progress"]["fraction"])
    assert fractions == sorted(fractions)
    assert n == 9
    planner = (await client.get("/internal/ops/medlog?lane=planner", headers=INTERNAL)).json()["data"][0]
    assert planner["stages"]["partial"] == 1


async def test_summary_edit_and_hash_change(client, staff_headers):
    sid, state = await to_questions(client, staff_headers, scopes=[HEALTH_DATA])
    await answer_all(client, sid, state)
    before = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    r = await client.post(
        f"/api/v1/sessions/{sid}/summary/edits", json={"item_id": "notes", "value": "Sabahları"}
    )
    after = r.json()
    assert after["document_hash"] != before["document_hash"]
    notes = next(i for i in after["sections"][0]["items"] if i["item_id"] == "notes")
    assert notes["value_tr"] == "Sabahları"
    r = await client.post(
        f"/api/v1/sessions/{sid}/summary/approve",
        json={"section_ids": ["complaint"], "document_hash": before["document_hash"]},
    )
    assert r.status_code == 409


async def test_idle_cookie_expires(client, staff_headers, raw_dsn):
    sid = await start(client, staff_headers)
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute("UPDATE booth_cookies SET last_seen_at = now() - interval '11 minutes'")
    finally:
        await conn.close()
    r = await client.get(f"/api/v1/sessions/{sid}/state")
    assert r.status_code == 401 and r.json()["error"]["code"] == "session_idle"
    r = await client.get(f"/api/v1/sessions/{sid}/state")
    assert r.status_code == 401 and r.json()["error"]["code"] in (
        "booth_cookie_invalid",
        "booth_cookie_missing",
    )


async def test_an_active_visit_keeps_its_cookie_past_the_first_idle_window(client, staff_headers):
    """Owner's Chrome visit (2026-12-24): the cookie was sent once with Max-Age=idle window, so the browser
    dropped it ten minutes into an active visit (booth_cookie_missing). Each accepted booth call now sends it
    again with a fresh Max-Age; an error answer does not."""
    sid = await start(client, staff_headers)
    token = client.cookies.get("__Host-onvizit_booth")
    r = await client.get(f"/api/v1/sessions/{sid}/state")
    assert r.status_code == 200
    slid = [
        v for k, v in r.headers.multi_items() if k == "set-cookie" and v.startswith("__Host-onvizit_booth=")
    ]
    assert len(slid) == 1
    assert f"__Host-onvizit_booth={token};" in slid[0]
    assert "Max-Age=600" in slid[0] and "HttpOnly" in slid[0] and "SameSite=strict" in slid[0]
    assert "Path=/" in slid[0]
    other = await client.get(f"/api/v1/sessions/{uuid.uuid4()}/state")
    assert other.status_code == 401
    assert not [v for k, v in other.headers.multi_items() if k == "set-cookie" and "onvizit_booth=" in v]
    assert (await client.get("/api/v1/booth/departments")).headers.get("set-cookie") is None


async def test_cookie_bound_to_one_session(client, staff_headers):
    first = await start(client, staff_headers)
    second = await start(client, staff_headers)
    assert (await client.get(f"/api/v1/sessions/{first}/state")).status_code == 401
    assert (await client.get(f"/api/v1/sessions/{second}/state")).status_code == 200


async def test_resume_window(client, staff_headers, app, raw_dsn):
    sid = await start(client, staff_headers)
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute("UPDATE session_projection SET resume_until = now() - interval '1 minute'")
    finally:
        await conn.close()
    r = await client.post(f"/api/v1/booth/sessions/{sid}/resume", headers=staff_headers)
    assert r.status_code == 410
    assert app.state.services.settings.resume_days == 7


async def test_withdraw_health_consent_closes_session(client, staff_headers):
    sid = await start(client, staff_headers)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [VOICE]})
    assert r.status_code == 200
    r = await client.post(f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": [HEALTH_DATA]})
    assert r.status_code == 200 and r.json()["screen"] == "done"
    assert (await client.get(f"/api/v1/sessions/{sid}/state")).status_code == 401


async def test_research_disabled_by_default(client, staff_headers):
    sid, _ = await to_signed(client, staff_headers)
    r = await client.post(f"/api/v1/sessions/{sid}/research", json={"consent": True})
    assert r.status_code == 404 and r.json()["error"]["code"] == "research_disabled"


async def test_research_consent_and_withdrawal(app_factory, staff_headers):
    app = app_factory(research_enabled=True, ethics_approval_ref="ETK-2026-17")
    async with client_for(app) as client:
        sid, _ = await to_signed(client, staff_headers)
        r = await client.post(f"/api/v1/sessions/{sid}/research", json={"consent": True})
        assert r.status_code == 422
        r = await client.post(
            f"/api/v1/sessions/{sid}/research",
            json={"consent": True, "terms_version": "r1", "text_sha256": TEXT_HASH},
        )
        code = r.json()["withdrawal_code"]
        assert len(code) == 14
        r = await client.post(f"/api/v1/sessions/{sid}/research", json={"consent": False})
        assert r.status_code == 409
        assert (await client.get(f"/api/v1/sessions/{sid}/state")).json()["screen"] == "done"
        client.cookies.clear()
        r = await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
        assert r.json() == {"withdrawn": True}
        r = await client.post("/api/v1/research/withdraw", json={"withdrawal_code": code})
        assert r.status_code == 409
        r = await client.post("/api/v1/research/withdraw", json={"withdrawal_code": "ZZZZ-ZZZZ-ZZZZ"})
        assert r.status_code == 404
        async with app.state.services.sessionmaker() as db:
            from onvizit_api.consent import current_scopes

            assert RESEARCH not in await current_scopes(db, uuid.UUID(sid))


async def test_replay_equality_and_projection_rebuild(client, staff_headers, app):
    sid, _ = await to_signed(client, staff_headers)
    live = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
    svc = app.state.services
    booth = BoothService(svc)
    async with svc.sessionmaker() as db:
        loaded = await booth.load(db, uuid.UUID(sid))
        first = svc.engine.replay([e.as_engine_dict() for e in loaded.events])
        second = svc.engine.replay([e.as_engine_dict() for e in loaded.events])
        assert first == second
        before = await projections.get_projection(db, uuid.UUID(sid))
        before_row = {
            c: getattr(before, c)
            for c in (
                "status",
                "screen",
                "answered",
                "progress_fraction",
                "furthest_screen",
                "triage_level",
                "signed_at",
            )
        }
    async with svc.sessionmaker() as db, db.begin():
        assert await projections.rebuild_all(db, svc.engine, 7) == 1
    async with svc.sessionmaker() as db:
        after = await projections.get_projection(db, uuid.UUID(sid))
        after_row = {c: getattr(after, c) for c in before_row}
        rendered = await booth.render_state(db, await booth.load(db, uuid.UUID(sid)))
    assert after_row == before_row
    assert rendered == live
    chains = (await client.get("/internal/ops/chains", headers=INTERNAL)).json()["data"]
    assert all(v["ok"] for v in chains.values())


async def test_closed_session_rejects_mutations(client, staff_headers):
    sid, _ = await to_signed(client, staff_headers)
    await client.get(f"/api/v1/sessions/{sid}/done")
    async with client_for(client._transport.app) as other:
        r = await other.get(f"/api/v1/sessions/{sid}/state")
    assert r.status_code == 401
    assert COOKIE_NAME.startswith("__Host-")


async def test_state_reports_granted_consents(client, staff_headers):
    sid, _ = await to_questions(client, staff_headers, scopes=[HEALTH_DATA, VOICE])
    state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
    assert state["consents"] == sorted([HEALTH_DATA, VOICE])


async def test_reset_ends_the_session_and_a_replayed_cookie_is_refused(client, staff_headers):
    """RB-66: the booth's end of turn (idle, "not me", staff reset) kills the cookie server side, so a
    request replayed with the old cookie or session id shows nothing."""
    sid = await start(client, staff_headers)
    old = client.cookies.get(COOKIE_NAME)
    cookie = {"Cookie": f"{COOKIE_NAME}={old}"}
    async with client_for(client._transport.app) as before:
        assert (await before.get(f"/api/v1/sessions/{sid}/state", headers=cookie)).status_code == 200
    r = await client.post("/api/v1/booth/reset")
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert r.headers["cache-control"] == "no-store" and "max-age=0" in r.headers["set-cookie"].lower()
    async with client_for(client._transport.app) as replay:
        r = await replay.get(f"/api/v1/sessions/{sid}/state", headers=cookie)
        assert r.status_code == 401 and r.json()["error"]["code"] == "booth_cookie_invalid"
        body = {"text": "x", "source": "typed"}
        r = await replay.post(f"/api/v1/sessions/{sid}/narrative", json=body, headers=cookie)
        assert r.status_code == 401
        # With a dead cookie (or none) the reset answers the same: it never says which.
        assert (await replay.post("/api/v1/booth/reset", headers=cookie)).json() == {"ok": True}
    async with client_for(client._transport.app) as bare:
        assert (await bare.post("/api/v1/booth/reset")).status_code == 200


async def test_done_cookie_replayed_is_refused(client, staff_headers):
    sid, _ = await to_signed(client, staff_headers)
    old = client.cookies.get(COOKIE_NAME)
    assert (await client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    async with client_for(client._transport.app) as replay:
        r = await replay.get(f"/api/v1/sessions/{sid}/state", headers={"Cookie": f"{COOKIE_NAME}={old}"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "booth_cookie_invalid"


async def test_over_plain_http_the_booth_cookie_drops_the_host_prefix(app_factory, staff_headers):
    """Browsers drop a ``__Host-`` cookie that is not Secure. Over plain HTTP the booth cookie has the bare
    name (as the admin and device cookies do), and the booth's next calls are read under that name."""
    async with client_for(app_factory(cookie_secure=False)) as plain:
        sid = await start(plain, staff_headers)
        assert plain.cookies.get("onvizit_booth")
        assert plain.cookies.get("__Host-onvizit_booth") is None
        r = await plain.get(f"/api/v1/sessions/{sid}/state")
        assert r.status_code == 200
        slid = [v for k, v in r.headers.multi_items() if k == "set-cookie"]
        assert len(slid) == 1 and slid[0].startswith("onvizit_booth=") and "Secure" not in slid[0]
