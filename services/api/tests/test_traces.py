"""RB-50: anonymised conversation traces on the pod, and the admin panel's "Görüşme izleri" routes.

A trace has a random id and no link to the visit; the patient's words are de-identified before they are
stored. The canary (a name, a TC number) and a phone number and a full date said by the patient never
reach a trace; the patient's clinical words do (contract section 16, ``ALLOWED_COLUMNS``)."""

from __future__ import annotations

import dataclasses
import datetime as dt
import json
import uuid
from contextlib import aclosing
from typing import Any

import asyncpg
import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import traces
from tests.phi_canary import Canary, make_canary
from tests.pod import Pod, case
from tests.test_admin_accounts import _add, _first_login, _operator
from tests.test_local_auth import _onprem_app, _rows, _session

pytestmark = pytest.mark.integration

PHONE = "0532 412 33 21"
BIRTH = "14.02.1979"


def said(canary: Canary) -> str:
    return (
        f"Ben {canary.first_name} {canary.last_name}, TC numaram {canary.tc}, telefonum {PHONE}, "
        f"doğum tarihim {BIRTH}. {canary.phrase}"
    )


async def _trace_rows(pod: Pod) -> tuple[list[Any], list[Any]]:
    heads = await pod.fetch("SELECT * FROM conversation_trace ORDER BY started_on")
    events = await pod.fetch("SELECT * FROM conversation_trace_event ORDER BY trace_id, seq")
    return heads, events


def _dump(rows: list[Any]) -> str:
    return json.dumps([dict(r) for r in rows], default=str, ensure_ascii=False)


async def _visit(pod: Pod, canary: Canary) -> tuple[str, dict[str, Any]]:
    """A visit whose story and one reply say the canary, a phone number and a date of birth."""
    sid, state = await pod.begin(canary.tc)
    state = await pod.narrate(sid, said(canary))
    assert state["screen"] == "question", state["screen"]
    item = state["question"]["item_id"]
    r = await pod.client.post(f"/api/v1/sessions/{sid}/answers/{item}/interpret", json={"text": said(canary)})
    assert r.status_code == 200, r.text
    r = await pod.client.post(f"/api/v1/sessions/{sid}/answers/{item}/interpret", json={"text": "hmm"})
    assert r.status_code == 200, r.text
    state = await pod.drive(sid, state)
    return sid, state


async def test_a_visit_leaves_a_trace_without_the_canary_a_phone_or_a_date(pod_factory):
    canary = make_canary()
    made = case(IdentityGenerator(seed=canary.seed), "dahiliye", age=47, sex="F")
    one = dataclasses.replace(
        made,
        person=dataclasses.replace(
            made.person, tc=canary.tc, first_name=canary.first_name, last_name=canary.last_name
        ),
    )
    pod = pod_factory(one)
    sid, state = await _visit(pod, canary)
    assert state["screen"] == "story", state["screen"]
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200

    (head,), events = await _trace_rows(pod)
    text = _dump([head]) + _dump(events)
    assert canary.kinds_in(text) <= {"phrase"}, canary.mask(text)
    assert "phrase" in canary.kinds_in(text), "the patient's clinical words are kept, de-identified"
    for secret in (PHONE, PHONE.replace(" ", ""), BIRTH, sid, str(uuid.UUID(sid).hex)):
        assert secret not in text
    # No link back: the session ended, so the group hash, the start time and the cursor are gone.
    assert head["group_hash"] is None and head["opened_at"] is None and head["cursor"] is None
    assert head["closed"] is True and head["end_reason"] == "done" and head["department"] == "dahiliye"
    kinds = [e["kind"] for e in events]
    assert {"screen", "question", "reply", "answer", "end"} <= set(kinds)
    assert [e["seq"] for e in events] == list(range(1, len(events) + 1))
    replies = [json.loads(e["data"]) for e in events if e["kind"] == "reply" and e["item_id"] != "narrative"]
    assert (
        "[AD]" in replies[0]["text"] and "[KİMLİK]" in replies[0]["text"] and "[TARİH]" in replies[0]["text"]
    )
    assert replies[1]["unread"] is True and replies[1]["reask"] is True
    assert head["replies"] >= 3 and head["unread"] >= 1 and head["reasks"] >= 1
    asked = [e for e in events if e["kind"] == "question"]
    assert asked and all(e["speaker"] in ("viva", "vela") for e in asked)
    assert all(json.loads(e["data"])["text"] for e in asked) and all(e["wording_id"] for e in asked)
    times = [e["t_ms"] for e in events]
    assert times == sorted(times) or max(times) < 600_000


async def test_traces_off_keep_nothing_and_a_withdrawal_deletes_the_trace(pod_factory):
    canary = make_canary()
    made = case(IdentityGenerator(seed=canary.seed ^ 7), "dahiliye", age=33, sex="M")
    pod = pod_factory(made)
    await pod.execute(
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('traces.enabled', 'false'::jsonb, 1, now(), 'test')"
    )
    pod.services.live._values = None
    sid, state = await pod.begin(made.person.tc)
    await pod.narrate(sid)
    assert await pod.fetch("SELECT id FROM conversation_trace") == []

    await pod.execute("UPDATE runtime_settings SET value = 'true'::jsonb WHERE key = 'traces.enabled'")
    pod.services.live._values = None
    r = await pod.client.get(f"/api/v1/sessions/{sid}/state")
    assert r.status_code == 200
    assert len(await pod.fetch("SELECT id FROM conversation_trace")) == 1
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/consent/withdraw", json={"scopes": ["health_data_processing"]}
    )
    assert r.status_code == 200, r.text
    assert await pod.fetch("SELECT id FROM conversation_trace") == []
    assert await pod.fetch("SELECT trace_id FROM conversation_trace_event") == []


async def test_a_failing_trace_never_costs_the_turn(pod_factory, monkeypatch):
    made = case(IdentityGenerator(seed=5023), "dahiliye", age=58, sex="F")
    pod = pod_factory(made)

    async def broken(*args: Any, **kwargs: Any) -> None:
        raise RuntimeError("trace store down")

    monkeypatch.setattr(traces, "_observe", broken)
    monkeypatch.setattr(traces, "_reading", broken)
    sid, state = await pod.begin(made.person.tc)
    state = await pod.narrate(sid)
    assert state["screen"] == "question"
    item = state["question"]["item_id"]
    r = await pod.client.post(f"/api/v1/sessions/{sid}/answers/{item}/interpret", json={"text": "evet"})
    assert r.status_code == 200, r.text
    assert await pod.fetch("SELECT id FROM conversation_trace") == []


def test_deidentify_masks_names_numbers_and_dates_and_keeps_clinical_words():
    out = traces.deidentify(
        "Ayşe Kaya, TC 1 2 3 4 5 6 7 8 9 0 2, 0532 412 33 21, 05.03.2021 tarihinden beri 3 gündür ateşim var",
        ["Ayşe", "Kaya"],
    )
    assert "Ayşe" not in out and "Kaya" not in out and "0532" not in out and "05.03.2021" not in out
    assert "1 2 3 4 5" not in out and "3 gündür ateşim var" in out
    assert len(traces.deidentify("a" * 5000)) == traces.TEXT_MAX


def test_the_shape_of_a_model_answer_names_no_model_and_no_text():
    shape = traces._shape({"candidates": [1, 2], "intent": "x", "model_id": "m", "run_id": "r", "e": ""})
    assert shape == {"candidates": "list[2]", "intent": "text", "e": "empty"}


# --- retention, append-only, the admin routes --------------------------------------------------------


async def _plant(dsn: str, day: dt.date, **cols: Any) -> uuid.UUID:
    tid = uuid.uuid4()
    conn = await asyncpg.connect(dsn)
    try:
        await conn.execute(
            "INSERT INTO conversation_trace (id, group_hash, opened_at, started_on, department, red, unread,"
            " reasks, model_errors, replies, questions) VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, 2, 1)",
            tid,
            cols.get("group_hash"),
            cols.get("opened_at"),
            day,
            cols.get("department", "dahiliye"),
            cols.get("red", False),
            cols.get("unread", 0),
            cols.get("reasks", 0),
            cols.get("model_errors", 0),
        )
        for seq, (kind, item, data) in enumerate(
            [
                ("question", "chest_pain", {"text": "Göğüs ağrınız var mı?", "source": "pack"}),
                ("reply", "chest_pain", {"text": "hmm", "unread": True}),
                ("reply", "chest_pain", {"text": "evet", "reask": True}),
            ],
            start=1,
        ):
            await conn.execute(
                "INSERT INTO conversation_trace_event (trace_id, seq, kind, t_ms, item_id, speaker, data)"
                " VALUES ($1, $2, $3, $4, $5, 'viva', $6::jsonb)",
                tid,
                seq,
                kind,
                seq * 1000,
                item,
                json.dumps(data, ensure_ascii=False),
            )
    finally:
        await conn.close()
    return tid


async def test_retention_seals_old_links_and_deletes_old_traces(app_factory, raw_dsn):
    app, _ = _onprem_app(app_factory)
    now = dt.datetime(2026, 12, 21, 12, 0, tzinfo=dt.UTC)
    old = await _plant(raw_dsn, now.date() - dt.timedelta(days=91))
    kept = await _plant(raw_dsn, now.date() - dt.timedelta(days=89))
    linked = await _plant(raw_dsn, now.date(), group_hash="a" * 64, opened_at=now - dt.timedelta(hours=25))
    fresh = await _plant(raw_dsn, now.date(), group_hash="b" * 64, opened_at=now - dt.timedelta(hours=1))
    assert await traces.retention_round(app.state.services, now=now) == (1, 1)
    rows = {
        r["id"]: r for r in await _rows(raw_dsn, "SELECT id, group_hash, opened_at FROM conversation_trace")
    }
    assert set(rows) == {kept, linked, fresh}
    assert rows[linked]["group_hash"] is None and rows[linked]["opened_at"] is None
    assert rows[fresh]["group_hash"] == "b" * 64
    events = await _rows(raw_dsn, "SELECT trace_id FROM conversation_trace_event WHERE trace_id = $1", old)
    assert events == []
    actions = [r["action"] for r in await _rows(raw_dsn, "SELECT action FROM audit_log ORDER BY id")]
    assert "traces.expired" in actions
    conn = await asyncpg.connect(raw_dsn)
    try:
        with pytest.raises(asyncpg.PostgresError):
            await conn.execute("UPDATE conversation_trace_event SET kind = 'end' WHERE trace_id = $1", kept)
    finally:
        await conn.close()


async def test_the_operator_lists_filters_opens_and_exports_traces(app_factory, raw_dsn):
    app, clock = _onprem_app(app_factory)
    today = dt.date.today()
    red = await _plant(raw_dsn, today, red=True, unread=1, reasks=1, department="kardiyoloji")
    calm = await _plant(raw_dsn, today - dt.timedelta(days=1))
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        r = await c.get("/admin/v1/traces")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["total"] == 2 and body["enabled"] is True and body["retention_days"] == 90
        assert body["departments"] == ["dahiliye", "kardiyoloji"]
        assert [i["trace_id"] for i in body["items"]] == [str(red), str(calm)]
        assert set(body["items"][0]) >= {
            "started_on",
            "department",
            "red",
            "unread",
            "reasks",
            "model_errors",
        }
        for query, want in (
            ("red=true", [red]),
            ("red=false", [calm]),
            ("unread=1", [red]),
            ("model_errors=1", []),
            ("department=dahiliye", [calm]),
            (f"from={today.isoformat()}", [red]),
        ):
            r = await c.get(f"/admin/v1/traces?{query}")
            assert [i["trace_id"] for i in r.json()["items"]] == [str(t) for t in want], query
        assert (await c.get("/admin/v1/traces?from=dün")).status_code == 422
        r = await c.get("/admin/v1/traces/summary")
        summary = r.json()
        assert summary["traces"] == 2 and summary["red"] == 1
        assert summary["most_unread"] == [{"item_id": "chest_pain", "n": 2}]
        assert summary["most_reasked"] == [{"item_id": "chest_pain", "n": 2}]
        r = await c.get(f"/admin/v1/traces/{red}")
        assert r.status_code == 200 and [e["kind"] for e in r.json()["events"]] == [
            "question",
            "reply",
            "reply",
        ]
        assert r.json()["events"][0]["speaker"] == "viva"
        assert (await c.get(f"/admin/v1/traces/{uuid.uuid4()}")).status_code == 404
        r = await c.post("/admin/v1/traces/export", json={"red": "true"}, headers=h)
        assert r.status_code == 200, r.text
        assert r.headers["content-type"].startswith("application/x-ndjson")
        lines = [json.loads(x) for x in r.text.splitlines()]
        assert [x["trace_id"] for x in lines] == [str(red)] and lines[0]["schema"] == traces.SCHEMA
        assert len(lines[0]["events"]) == 3
        assert (
            await c.post("/admin/v1/traces/export", json={"department": "yok"}, headers=h)
        ).status_code == 404
        one_time = (await _add(c, h, "kayit-t", "records_viewer")).json()["one_time_password"]
    actions = [r["action"] for r in await _rows(raw_dsn, "SELECT action FROM audit_log ORDER BY id")]
    assert {"traces.viewed", "traces.exported"} <= set(actions)
    secret = await _first_login(app, clock, "kayit-t", one_time)
    viewer, _ = await _session(app, clock, secret, "kayit-t")
    async with aclosing(viewer):
        for path in ("/admin/v1/traces", "/admin/v1/traces/summary", f"/admin/v1/traces/{red}"):
            assert (await viewer.get(path)).status_code == 403, path


# Sim review r28 R5: a third person's first name said in passing (synthetic names only).
@pytest.mark.parametrize(
    ("text", "gone", "kept"),
    [
        ("kızım Ayşe de geldi, onun da ateşi var", "Ayşe", "onun da ateşi var"),
        ("eşim Mehmet ilaçlarımı biliyor", "Mehmet", "ilaçlarımı biliyor"),
        ("Ayşe Hanım tansiyonumu ölçtü", "Ayşe", "tansiyonumu ölçtü"),
        ("Ali Bey'e sordum", "Ali", "sordum"),
        ("hemşire Zeynep hanım tansiyonumu ölçtü", "Zeynep", "tansiyonumu ölçtü"),
        ("komşumuz ayşe hanım getirdi", "ayşe", "getirdi"),
        ("doktor Selim baktı", "Selim", "baktı"),
        ("Dr. Ahmet'e gittim", "Ahmet", "gittim"),
        ("eşimin adı Selin, o da biliyor", "Selin", "o da biliyor"),
        ("annem Fatma teyze ile geldim", "Fatma", "ile geldim"),
    ],
)
def test_deidentify_masks_a_third_persons_first_name_after_kin_titles_and_before_honorifics(
    text: str, gone: str, kept: str
) -> None:
    out = traces.deidentify(text)
    assert gone not in out and kept in out, out


@pytest.mark.parametrize(
    "text",
    [
        "Coumadin kullanıyorum, kızım ateşi var dedi",  # a brand name, a relative with no name
        "doktor bey dedi ki ağrı geçer",  # a role before an honorific
        "o hanım söyledi",
        "Kızım. Ateşi var",  # never across a full stop
        "ilacın adı Coumadin",  # "adı" after a thing, not a person
    ],
)
def test_deidentify_keeps_clinical_words_roles_and_brands(text: str) -> None:
    out = traces.deidentify(text)
    assert "[AD]" not in out, out
