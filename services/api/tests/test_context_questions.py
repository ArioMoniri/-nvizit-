"""Previous-visit context questions in the booth (RB-46) on PostgreSQL: planning, the order rules, the
answers and what is written back. Every identity and every context is synthetic. The inference lane is a
scripted double; no model is in the loop."""

from __future__ import annotations

import datetime as dt
import json
import logging
import uuid
from pathlib import Path
from typing import Any

import asyncpg
import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import context_questions as cq
from onvizit_protocols.context_questions import InterviewGate
from sqlalchemy import func, select

from onvizit_api import context_questions as svc
from onvizit_api import eventstore
from onvizit_api import previsit_store as store
from onvizit_api.canonical import utcnow
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.inference import LaneResult
from onvizit_api.models import AuditRecord, ContextQuestion, Event, PrevisitRecord, RuntimeSetting
from onvizit_api.storage import FilesystemStorage
from tests import flows
from tests.conftest import client_for, make_settings

pytestmark = pytest.mark.integration

DAY = dt.date(2026, 12, 19)
DRAFT = (
    Path(__file__).resolve().parents[3] / "packages/protocols/tests/fixtures/context_questions_tr.draft.yaml"
)
FRAMES = cq.load_frames(DRAFT)
DOC = {
    "schema": "onvizit.prev-context/1",
    "known": {"conditions": ["hipertansiyon"], "medicines": ["ramipril"]},
    "free_text": "Beloc kullanıyor. Aspirin kesildi. Geçen yıl diz ameliyatı oldu.",
}
CTX = cq.flatten_context(DOC)
OPEN = InterviewGate(interviewing=True)
WORDS = ("ramipril", "Beloc", "hipertansiyon", "ameliyat", "Aspirin", "musunuz", "bıraktım", "GIZLI")


class Lane:
    """The inference client as far as this feature uses it: answers with what the test scripted."""

    def __init__(self, questions: list[dict[str, Any]] | None = None, ok: bool = True) -> None:
        self.questions, self.ok, self.calls = questions, ok, []

    async def context_questions(self, session_id: uuid.UUID, **kw: Any) -> LaneResult:
        self.calls.append(kw)
        body = {"questions": self.questions} if self.ok else None
        return LaneResult("summary", uuid.uuid4(), self.ok, body, 5, "ok" if self.ok else "error", "sha256:x")


def lane_answer(context: str = CTX, mode: str = "all", disclosure: str = "named") -> list[dict[str, Any]]:
    """What the real lane answers for ``context`` with the model down: the lexicon paths."""
    candidates = cq.medicine_candidates(context, FRAMES) + [
        cq.framed(cq.CONDITION, context, s, e, FRAMES) for s, e, _ in cq.condition_spans(context)
    ]
    kept, _ = cq.select(
        candidates, context=context, frames=FRAMES, mode=mode, disclosure=disclosure, max_questions=30
    )
    return [c.as_dict() for c in kept]


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


@pytest.fixture
def pod(db_url, tmp_path):
    return make_settings(
        db_url, tmp_path, deployment="onprem", keycloak_admin_client_id="", context_frames=str(DRAFT)
    )


async def bind(sm, raw_dsn: str, context: Any = DOC, seed: int = 46) -> tuple[uuid.UUID, uuid.UUID]:
    """A session bound to a pre-visit row; the owner's side wrote ``context`` with SQL beforehand."""
    case = IdentityGenerator(seed).case("single", on=DAY)
    appt = case.appointments[0]
    session_id = uuid.uuid4()
    async with sm() as db, db.begin():
        binding = await store.create_or_bind(
            db,
            tc=case.person.tc,
            appointment_id=appt.appointment_id,
            visit_date=DAY,
            session_id=session_id,
            identifiers={
                "patient": {"first_name": case.person.first_name, "last_name": case.person.last_name}
            },
            department=appt.department_name,
            department_code="kardiyoloji",
        )
        await eventstore.append(
            db, session_id, "session_started", {"language": "tr", **store.start_event_payload(binding)}
        )
    if context is not None:
        conn = await asyncpg.connect(raw_dsn)
        try:
            await conn.execute(
                "UPDATE previsit_record SET previous_context = $1::jsonb, previous_context_at = now()"
                " WHERE id = $2",
                json.dumps(context),
                binding.previsit_id,
            )
        finally:
            await conn.close()
    return session_id, binding.previsit_id


async def setting(sm, **values: Any) -> None:
    async with sm() as db, db.begin():
        for n, (key, value) in enumerate(values.items(), start=1):
            key = key.replace("__", ".")
            row = await db.get(RuntimeSetting, key)
            if row is None:
                db.add(
                    RuntimeSetting(key=key, value=value, version=100 + n, updated_at=utcnow(), updated_by="t")
                )
            else:
                row.value = value


async def prepare(sm, pod, lane, session_id, **kw: Any) -> dict[str, Any]:
    kw = {
        "department": "kardiyoloji",
        "complaint": "göğsümde ağrı var",
        "told": [],
        "topics": [],
        "language": "tr",
        "consent": True,
    } | kw
    async with sm() as db, db.begin():
        return await svc.prepare(db, pod, lane, session_id, **kw)


async def nxt(sm, pod, session_id, gate: InterviewGate = OPEN) -> dict[str, Any]:
    async with sm() as db, db.begin():
        return await svc.next_question(db, pod, session_id, gate)


async def reply(sm, pod, session_id, question_id: str, action: str = "answer", **kw: Any) -> dict[str, Any]:
    async with sm() as db, db.begin():
        return await svc.answer(db, pod, session_id, question_id, action=action, **kw)


async def count(sm, model: Any) -> int:
    async with sm() as db:
        return int((await db.execute(select(func.count()).select_from(model))).scalar_one())


async def planned(sm, pod, raw_dsn, **kw: Any) -> uuid.UUID:
    session_id, _ = await bind(sm, raw_dsn, **kw)
    await prepare(sm, pod, Lane(lane_answer(cq.flatten_context(kw.get("context", DOC)))), session_id)
    return session_id


# ------------------------------------------------------------------------------------------ no context


@pytest.mark.parametrize("context", [None, {}, {"free_text": "  "}, {"known": {"allergies": ["penisilin"]}}])
async def test_without_a_context_nothing_is_called_planned_asked_or_written(sm, pod, raw_dsn, context):
    session_id, _ = await bind(sm, raw_dsn, context=context)
    audits = await count(sm, AuditRecord)
    events = await count(sm, Event)
    lane = Lane(lane_answer())
    assert await prepare(sm, pod, lane, session_id) == {"status": "no_context", "planned": 0}
    assert (
        lane.calls == [] and await count(sm, ContextQuestion) == 0 and await count(sm, AuditRecord) == audits
    )
    assert await nxt(sm, pod, session_id) == {"question": None, "remaining": 0, "reason": "none_planned"}
    # The interview's own record is untouched: no event, so replay gives the interview of today.
    assert await count(sm, Event) == events
    async with sm() as db:
        out = await svc.outcome(db, pod, session_id)
    assert out == svc.EMPTY and out.block is None
    content = {"schema": "onvizit.previsit/1", "_onvizit": {"red": {"value": False}}}
    assert svc.apply_block(content, out.block) is content
    sheet = {"facts": [{"id": "a"}], "templates": []}
    assert cq.merge_fact_sheet(sheet, out.doctor) == sheet


async def test_the_cloud_profile_and_a_session_with_no_row_do_nothing(sm, pod, raw_dsn, db_url, tmp_path):
    session_id, _ = await bind(sm, raw_dsn)
    cloud = make_settings(db_url, tmp_path, context_frames=str(DRAFT))
    lane = Lane(lane_answer())
    assert (await prepare(sm, cloud, lane, session_id))["status"] == "off"
    assert (await nxt(sm, cloud, session_id))["reason"] == "off"
    assert (await prepare(sm, pod, lane, uuid.uuid4()))["status"] == "no_context"
    assert lane.calls == [] and await count(sm, ContextQuestion) == 0


async def test_no_wording_file_or_a_draft_in_production_asks_nothing(sm, pod, raw_dsn):
    session_id, _ = await bind(sm, raw_dsn)
    lane = Lane(lane_answer())
    missing = pod.model_copy(update={"context_frames": str(DRAFT) + ".missing"})
    assert (await prepare(sm, missing, lane, session_id))["status"] == "no_frames"
    production = pod.model_copy(update={"env": "production"})
    assert svc.frames_for(production) is None and svc.frames_for(pod) is not None
    # Owner decision 80: unsigned clinical wording is never loaded where patients are.
    assert svc.frames_for(pod.model_copy(update={"env": "staging"})) is None
    assert svc.frames_for(pod.model_copy(update={"env": "dev"})) is not None
    assert (await prepare(sm, production, lane, session_id))["status"] == "no_frames"
    assert lane.calls == [] and await count(sm, ContextQuestion) == 0


@pytest.mark.parametrize(
    "values",
    [{"context__questions_mode": "off"}, {"context__max_questions": 0}],
)
async def test_settings_off_plan_nothing(sm, pod, raw_dsn, values):
    session_id, _ = await bind(sm, raw_dsn)
    await setting(sm, **values)
    lane = Lane(lane_answer())
    assert (await prepare(sm, pod, lane, session_id))["status"] == "off"
    assert (await prepare(sm, pod, lane, session_id, language="en"))["status"] == "off"
    assert lane.calls == [] and await count(sm, ContextQuestion) == 0


# ------------------------------------------------------------------------------------------ planning


async def test_planning_runs_the_gate_again_on_what_the_lane_answers(sm, pod, raw_dsn):
    session_id, _ = await bind(sm, raw_dsn)
    s = CTX.index("Aspirin")
    poisoned = [
        *lane_answer(),
        {"kind": "medicine_still_used", "span": {"start": s, "end": s + 7}, "entity": "Aspirin",
         "text": "Aspirin kullanmaya devam ediyor musunuz?", "wording": "template"},
        {"kind": "followup_on_mention", "span": {"start": 0, "end": 8}, "entity": "ramipril",
         "text": "ramipril ilacını hemen bırakın.", "wording": "model"},
        {"kind": "followup_on_mention", "span": {"start": 900, "end": 950}, "entity": "x", "text": "x?",
         "wording": "frame"},
        {"kind": "followup_on_mention", "text": "Kanser misiniz?", "wording": "model"},
        "not a question",
    ]  # fmt: skip
    lane = Lane(poisoned)
    assert await prepare(sm, pod, lane, session_id) == {"status": "planned", "planned": 3}
    assert await prepare(sm, pod, lane, session_id) == {"status": "already", "planned": 3}
    assert len(lane.calls) == 1
    sent = lane.calls[0]
    assert sent["context_text"] == CTX and sent["mode"] == "all" and sent["disclosure"] == "named"
    assert (
        sent["max_questions"] == 12 and sent["identity_confirmed"] is True and len(sent["identifiers"]) == 3
    )
    async with sm() as db:
        rows = await svc.rows_of(db, session_id)
    assert [r.question_text for r in rows] == [
        "ramipril kullanmaya devam ediyor musunuz?",
        "Beloc kullanmaya devam ediyor musunuz?",
        "Daha önce hipertansiyon not edilmiş. Bu durum hâlâ devam ediyor mu?",
    ]
    for r in rows:
        assert r.state == "planned" and r.context_sha256 == cq.sha256_text(CTX)
        assert r.span_sha256 == cq.sha256_text(CTX[r.span_start : r.span_end])
        assert cq.reject_question(svc.asked_of(r, CTX).candidate, CTX, FRAMES) is None


async def test_with_the_lane_down_the_medicine_questions_are_still_planned(sm, pod, raw_dsn):
    session_id, _ = await bind(sm, raw_dsn)
    assert await prepare(sm, pod, Lane(ok=False), session_id) == {"status": "planned", "planned": 2}
    async with sm() as db:
        assert {r.kind for r in await svc.rows_of(db, session_id)} == {"medicine_still_used"}


async def test_told_today_is_not_planned_and_open_disclosure_names_nothing(sm, pod, raw_dsn):
    session_id, _ = await bind(sm, raw_dsn)
    await prepare(sm, pod, Lane(lane_answer()), session_id, told=["Beloc içiyorum, tansiyonum var"])
    async with sm() as db:
        assert [r.question_text for r in await svc.rows_of(db, session_id)] == [
            "ramipril kullanmaya devam ediyor musunuz?"
        ]
    other, _ = await bind(sm, raw_dsn, seed=47)
    await setting(sm, context__disclosure="open")
    await prepare(sm, pod, Lane(lane_answer(disclosure="open")), other)
    async with sm() as db:
        rows = await svc.rows_of(db, other)
    assert [r.wording for r in rows] == ["open", "open"]
    assert not any(w in r.question_text for r in rows for w in ("ramipril", "Beloc", "hipertansiyon"))


# ------------------------------------------------------------------------------------------ asking


@pytest.mark.parametrize(
    ("gate", "reason"),
    [
        (InterviewGate(True, red=True), "red"),
        (InterviewGate(True, red_core=True), "red_core"),
        (InterviewGate(True, red_flag_open=True), "red_flag_open"),
        (InterviewGate(True, core_open=True), "core_open"),
        (InterviewGate(False), "not_interviewing"),
        (InterviewGate(True, language="en"), "language"),
    ],
)
async def test_nothing_is_asked_while_red_or_before_the_departments_own_questions(
    sm, pod, raw_dsn, gate, reason
):
    session_id = await planned(sm, pod, raw_dsn)
    out = await nxt(sm, pod, session_id, gate)
    assert out["question"] is None and out["reason"] == reason and out["remaining"] == 3
    async with sm() as db:
        assert {r.state for r in await svc.rows_of(db, session_id)} == {"planned"}
    assert (await nxt(sm, pod, session_id))["question"]["id"] == "cq-1"


async def test_the_colleague_asks_through_the_hand_over_device(sm, pod, raw_dsn):
    session_id = await planned(sm, pod, raw_dsn)
    q = (await nxt(sm, pod, session_id))["question"]
    assert q["speaker"] == "vela" and q["origin"] == "previous_context" and q["skippable"] is True
    # colleague.mode defaults to video (owner request 2026-12-23, "video and voice for Viva and Vida").
    assert q["colleague"] == {"mode": "video", "name": "Vida"}
    assert (
        q["handover"]["text"] == "Meslektaşımın size bir sorusu var." and q["handover"]["speaker"] == "viva"
    )
    assert q["return"]["text"] == "Teşekkürler, not aldım. Devam edelim."
    u = q["utterance"]
    assert u["source"] == "followup" and u["speaker"] == "vela" and u["origin"] == "previous_context"
    assert u["text"] == "ramipril kullanmaya devam ediyor musunuz?"
    assert u["audio"] == {"kind": "live", "url": f"/api/v1/sessions/{session_id}/tts"}
    assert u["mascot"] == {"state": "checking_notes", "video_url": None} and q["choices"] == [
        "yes",
        "no",
        "unknown",
    ]
    # The question on screen is handed out again unchanged, even when the gate has closed meanwhile.
    assert (await nxt(sm, pod, session_id))["question"]["id"] == "cq-1"
    await setting(sm, colleague__mode="off")
    q = (await nxt(sm, pod, session_id))["question"]
    assert q["speaker"] == "vela" and q["handover"] is None and q["return"] is None
    assert q["utterance"]["speaker"] == "vela"


async def test_the_count_ceiling_and_the_time_budget_end_the_questions(sm, pod, raw_dsn):
    session_id = await planned(sm, pod, raw_dsn)
    await setting(sm, context__max_questions=1)
    assert (await nxt(sm, pod, session_id))["question"]["id"] == "cq-1"
    await reply(sm, pod, session_id, "cq-1", choice="yes")
    out = await nxt(sm, pod, session_id)
    assert out["question"] is None and out["reason"] == "count_budget"
    async with sm() as db:
        assert [r.state for r in await svc.rows_of(db, session_id)] == ["confirmed", "expired", "expired"]

    other = await planned(sm, pod, raw_dsn, seed=48)
    await setting(sm, context__max_questions=12, context__time_budget_s=15)
    await nxt(sm, pod, other)
    await reply(sm, pod, other, "cq-1", action="skip")
    async with sm() as db, db.begin():
        first = (await svc.rows_of(db, other))[0]
        first.asked_at = utcnow() - dt.timedelta(seconds=16)
    assert (await nxt(sm, pod, other))["reason"] == "time_budget"


async def test_switching_the_mode_off_mid_session_stops_the_questions(sm, pod, raw_dsn):
    session_id = await planned(sm, pod, raw_dsn)
    await setting(sm, context__questions_mode="off")
    assert (await nxt(sm, pod, session_id))["reason"] == "off"
    async with sm() as db:
        assert {r.state for r in await svc.rows_of(db, session_id)} == {"expired"}


# ------------------------------------------------------------------------------------------ answering


async def test_a_tap_is_confirmed_words_are_shown_back_first_and_only_confirmed_is_written(sm, pod, raw_dsn):
    session_id = await planned(sm, pod, raw_dsn)
    await nxt(sm, pod, session_id)
    out = await reply(sm, pod, session_id, "cq-1", text="GIZLI dozu yarıya indi")
    assert out["state"] == "heard" and out["needs_confirmation"] is True
    assert out["reading"] == {"status": "changed", "said": "GIZLI dozu yarıya indi"}
    async with sm() as db:
        block = (await svc.outcome(db, pod, session_id)).block
    assert block["medicines"][0]["status"] == "not_asked" and "GIZLI" not in json.dumps(
        block, ensure_ascii=False
    )

    assert (await reply(sm, pod, session_id, "cq-1", action="reject"))["state"] == "asked"
    assert (await reply(sm, pod, session_id, "cq-1", text="bilmem ki ne desem şimdi"))["state"] == "heard"
    assert (await reply(sm, pod, session_id, "cq-1", action="confirm"))["state"] == "confirmed"
    with pytest.raises(Exception, match="context_question_state"):
        await reply(sm, pod, session_id, "cq-1", choice="no")
    with pytest.raises(Exception, match="context_question_not_found"):
        await reply(sm, pod, session_id, "cq-99", choice="no")

    assert (await nxt(sm, pod, session_id))["question"]["id"] == "cq-2"
    assert (await reply(sm, pod, session_id, "cq-2", choice="no"))["state"] == "confirmed"
    async with sm() as db:
        out = await svc.outcome(db, pod, session_id)
    assert [(m["name"], m["status"]) for m in out.block["medicines"]] == [
        ("ramipril", "changed"),
        ("Beloc", "stopped"),
    ]
    assert out.block["medicines"][0]["said"] == "bilmem ki ne desem şimdi"
    assert [t["text"] for t in out.doctor["templates"]] == [
        "Önceki kayıttaki ramipril için hastanın sözü: “bilmem ki ne desem şimdi”.",
        "Önceki kayıttaki Beloc: artık kullanmadığını belirtti.",
    ]
    assert out.patient["templates"][1]["text"] == "Kaydımdaki Beloc ilacını artık kullanmıyorum."
    assert all(f["classes"] == ["previous_context"] for f in out.doctor["facts"])
    content = svc.apply_block(
        {"schema": "onvizit.previsit/1", "_onvizit": {"red": {"value": False}}}, out.block
    )
    assert content["_onvizit"]["red"] == {"value": False}
    assert content["_onvizit"]["context_followups"]["context_sha256"] == cq.sha256_text(CTX)


async def test_skip_why_and_decline(sm, pod, raw_dsn):
    session_id = await planned(sm, pod, raw_dsn)
    await nxt(sm, pod, session_id)
    out = await reply(sm, pod, session_id, "cq-1", text="neden bunu soruyorsunuz")
    assert out["state"] == "asked" and out["why"]["text"] == FRAMES.why and out["why"]["source"] == "signed"
    assert (await reply(sm, pod, session_id, "cq-1", action="why"))["state"] == "declined"
    await nxt(sm, pod, session_id)
    assert (await reply(sm, pod, session_id, "cq-2", action="skip"))["state"] == "skipped"
    async with sm() as db:
        block = (await svc.outcome(db, pod, session_id)).block
    assert [m["status"] for m in block["medicines"]] == ["not_asked", "not_asked"]
    assert [a["state"] for a in block["audit"]][:2] == ["declined", "skipped"]


async def test_an_ongoing_condition_is_followed_by_its_relation_in_the_patients_own_words(sm, pod, raw_dsn):
    session_id = await planned(sm, pod, raw_dsn)
    for qid in ("cq-1", "cq-2"):
        await nxt(sm, pod, session_id)
        await reply(sm, pod, session_id, qid, action="skip")
    assert (await nxt(sm, pod, session_id))["question"]["kind"] == "past_condition_relation"
    await reply(sm, pod, session_id, "cq-3", choice="yes")
    q = (await nxt(sm, pod, session_id))["question"]
    assert q["id"] == "cq-3r" and q["step"] == "relation" and q["answer_type"] == "short_text"
    assert q["utterance"]["text"] == FRAMES.question("relation")
    out = await reply(sm, pod, session_id, "cq-3r", text="tansiyonum çıkınca göğsüm sıkışıyor")
    assert out["needs_confirmation"] is True
    await reply(sm, pod, session_id, "cq-3r", action="confirm")
    assert (await nxt(sm, pod, session_id))["reason"] == "done"
    async with sm() as db:
        out = await svc.outcome(db, pod, session_id)
    assert out.block["conditions"][0]["status"] == "ongoing"
    assert out.block["conditions"][0]["relation_said"] == "tansiyonum çıkınca göğsüm sıkışıyor"
    assert "“tansiyonum çıkınca göğsüm sıkışıyor”" in out.doctor["templates"][-1]["text"]


async def test_a_context_changed_under_a_question_ungrounds_it(sm, pod, raw_dsn):
    session_id = await planned(sm, pod, raw_dsn)
    await nxt(sm, pod, session_id)
    conn = await asyncpg.connect(raw_dsn)
    try:
        await conn.execute(
            "UPDATE previsit_record SET previous_context = $1::jsonb WHERE session_id = $2",
            json.dumps({"free_text": "Glifor kullanıyor."}),
            session_id,
        )
    finally:
        await conn.close()
    with pytest.raises(Exception, match="context_question_state"):
        await reply(sm, pod, session_id, "cq-1", choice="yes")
    async with sm() as db:
        assert await svc.outcome(db, pod, session_id) == svc.EMPTY


# ------------------------------------------------------------------------------------------ no text leaks


async def test_audit_rows_and_logs_hold_offsets_and_hashes_and_no_text(sm, pod, raw_dsn, caplog):
    caplog.set_level(logging.DEBUG)
    session_id = await planned(sm, pod, raw_dsn)
    await nxt(sm, pod, session_id)
    await reply(sm, pod, session_id, "cq-1", text="GIZLI bıraktım")
    await reply(sm, pod, session_id, "cq-1", action="confirm")
    async with sm() as db:
        rows = list(
            (await db.execute(select(AuditRecord).where(AuditRecord.action.like("context.%")))).scalars()
        )
    assert [r.action for r in rows] == [svc.AUDIT_PLANNED, svc.AUDIT_ASKED, svc.AUDIT_ANSWERED]
    assert rows[1].details["source"] == {"start": 0, "end": 8, "sha256": cq.sha256_text("ramipril")}
    assert rows[2].details["status"] == "stopped" and rows[2].details["text_sha256"]
    dumped = json.dumps([r.details for r in rows], ensure_ascii=False) + caplog.text
    assert not [w for w in WORDS if w in dumped]


async def test_erasure_removes_the_questions_and_answers(sm, pod, raw_dsn, tmp_path):
    session_id, _ = await bind(sm, raw_dsn)
    await prepare(sm, pod, Lane(lane_answer()), session_id)
    await nxt(sm, pod, session_id)
    await reply(sm, pod, session_id, "cq-1", choice="yes")
    async with sm() as db:
        tc = (
            await db.execute(select(PrevisitRecord.tc).where(PrevisitRecord.session_id == session_id))
        ).scalar_one()
    async with sm() as db, db.begin():
        await store.erase_person(db, FilesystemStorage(tmp_path / "objects"), tc, actor="t")
    assert await count(sm, ContextQuestion) == 0


# ------------------------------------------------------------------------------------------ routes


async def test_the_cloud_app_has_no_context_question_route(app):
    paths = app.openapi()["paths"]
    assert not [p for p in paths if "context-questions" in p]


async def test_the_pod_app_serves_the_three_routes(app_factory):
    app = app_factory(deployment="onprem", keycloak_admin_client_id="", context_frames=str(DRAFT))
    paths = app.openapi()["paths"]
    base = "/api/v1/sessions/{session_id}/context-questions"
    assert {p for p in paths if "context-questions" in p} == {
        f"{base}/prepare",
        f"{base}/next",
        f"{base}/{{question_id}}",
    }


async def test_over_http_the_gate_follows_the_interview_and_the_colleague_asks_after_the_core(
    app_factory, staff_headers, raw_dsn
):
    app = app_factory(deployment="onprem", keycloak_admin_client_id="", context_frames=str(DRAFT))
    sm = app.state.services.sessionmaker
    async with client_for(app) as client:
        sid, state = await flows.to_questions(client, staff_headers)
        session_id = uuid.UUID(sid)
        case = IdentityGenerator(49).case("single", on=DAY)
        async with sm() as db, db.begin():
            binding = await store.create_or_bind(
                db,
                tc=case.person.tc,
                appointment_id=case.appointments[0].appointment_id,
                visit_date=DAY,
                session_id=session_id,
                department_code="kardiyoloji",
            )
        conn = await asyncpg.connect(raw_dsn)
        try:
            await conn.execute(
                "UPDATE previsit_record SET previous_context = $1::jsonb WHERE id = $2",
                json.dumps(DOC),
                binding.previsit_id,
            )
        finally:
            await conn.close()
        base = f"/api/v1/sessions/{sid}/context-questions"
        r = await client.post(f"{base}/prepare")
        assert r.status_code == 202 and r.json() == {"status": "accepted"}
        # The inference double has no such lane: the medicine questions are planned from the lexicon.
        assert await count(sm, ContextQuestion) == 2
        r = await client.get(f"{base}/next")
        assert r.status_code == 200 and r.json()["question"] is None
        assert r.json()["reason"] in ("red_flag_open", "core_open")
        answered = 0
        while (out := (await client.get(f"{base}/next")).json())["question"] is None:
            # Closed while a red-flag or core question of the department is still open.
            assert out["reason"] in ("red_flag_open", "core_open") and state["screen"] == "question"
            item = state["question"]["item_id"]
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={
                    "item_id": item,
                    "value": flows.GREEN_ANSWERS[item],
                    "mode": "typed",
                    "client_ts": "2026-12-19T10:00:00Z",
                },
            )
            assert r.status_code == 200, r.text
            state, answered = r.json(), answered + 1
        assert answered >= 3 and state["screen"] in ("question", "confirm", "summary")
        q = out["question"]
        assert q["id"] == "cq-1" and q["speaker"] == "vela" and q["utterance"]["source"] == "followup"
        r = await client.post(f"{base}/cq-1", json={"action": "answer", "choice": "yes"})
        assert r.status_code == 200 and r.json()["state"] == "confirmed"
        assert (await client.post(f"{base}/cq-1", json={"action": "skip"})).status_code == 409
        assert (await client.post(f"{base}/cq-9", json={"action": "skip"})).status_code == 404
        assert (await client.post(f"{base}/cq-2", json={"action": "answer"})).status_code == 422
        assert (await client.get(f"/api/v1/sessions/{uuid.uuid4()}/context-questions/next")).status_code in (
            401,
            404,
        )
