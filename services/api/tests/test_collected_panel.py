"""The patient's live "collected information" panel (``SessionState.collected``) against the real engine:
statuses through a story, a question and the end check, RED (no panel), the session language, and
a patient ``/summary`` that stays byte-identical whatever the panel shows."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network
from tests.test_real_engine import confirm_all, drive, safe_value

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
# ``/summary`` of the flow in ``test_patient_summary_is_byte_identical_with_the_panel`` as origin/main
# served it before the panel existed (5015604): the response bytes and the document hash. Regenerate
# only for a deliberate change to the signed summary or to content/packs/kardiyoloji, never for the panel.
# Regenerated for pack revision 7 (content/packs/SIGNOFF.md: kardiyoloji and common wording, new pack hash).
# Regenerated for pack revision 10 together with sim review r8 F13 ("Uzun süreli hastalık: Hayır" implies
# the diabetes and blood-pressure "Hayır", confirmed at the end).
# Regenerated for pack revision 11 (ddx-depth signed: new kardiyoloji/common items and hash, shorter core).
# Regenerated for pack revision 11 "shorten the core" (doctor-completed items no longer asked, discriminators
# optional, the question budget).
# Regenerated for the story brief (2026-12-12, onvizit_protocols.story; templates signed in
# content/phrases/SIGNOFF.md): only `readback_text_tr` changed (anamnez sentences instead of
# "<label>: <value>." lines); sections, statuses, values and evidence are byte-identical,
# and the new hashes repeat run to run.
# Regenerated for the story-brief follow-up (2026-12-12, same sign-off): the read-back's sex sentence
# reads "Cinsiyet olarak kadın belirttiniz." instead of "Cinsiyet: Kadın."; with that one sentence
# switched back the old hashes come out exactly, so nothing else in the document changed.
# Regenerated on merging sim review r10 m3 (implied "Hayır" source) into pack revision 11 "shorten the core".
# Regenerated for the owner report 2026-12 (read-back too long and raw): only `readback_text_tr` changed (the
# brief history of today's visit, story.brief_text, the complaint first); every other field is identical
# to the previous golden.
# Regenerated for pack revision 15 (2026-12-14, item 12): the new "worst severity" item is asked and sits in
# the complaint section, so the answer event numbers after it shift; the readback text is unchanged.
# Regenerated for pack revision 16 (2026-12-15, item 17): palpitations = yes now asks the palpitation history
# (`palpitation_pattern`, `palpitation_dizzy`), which sit in the details section.
# Regenerated for pack revision 17 (2026-12-15, item 2): leg swelling is always asked in cardiology (T1), so
# it is answered ("Hayır") instead of "Sorulmadı", and the answer event numbers after it shift by two.
# Regenerated for pack revision 23 (2026-12-19, sign-off items H1 to H8): the family block is asked last (the
# answers and summary rows after the department's questions are new).
# Regenerated for pack revision 31 (2026-12-22, owner decisions 134/143): common items moved between tiers
# (content/packs/common.yaml), so the answered rows of the cardiology visit change; the panel still matches.
# Regenerated for pack revision 32 (2026-12-22, owner decisions 140 and 141): alcohol use and the fall-risk
# question are asked of every adult, at the end and outside the question limit (smoking was already asked in
# cardiology), so their answers and summary rows are new and the answer events after them shift.
# Regenerated for pack revision 33 (2026-12-23, owner decision 160; decision 151): the adult sibling
# counts (`siblings_sisters`, `siblings_brothers`) are asked nowhere, so their two answered rows leave this
# cardiology summary and the answer events after them shift; the family history is still asked here
# (kardiyoloji's `tier_overrides`). Every other row, value and the read-back are identical to the
# revision-32 golden.
# Regenerated for the owner-signed plain read-back (2026-12-24): only `readback_text_tr` changed (the plain
# lines, «… var.» / «… yok.»), so the document hash and the summary sha256 are new (checked field by field
# against the revision-33 body: only readback_text_tr and document_hash differ; «Çarpıntı olduğunu
# belirttiniz.» → «Çarpıntı var.»).
GOLDEN_SUMMARY_SHA256 = "945bc2807985bc46690b82ae7d3bde8149d25d2be9a858296b1ee3ee7df28b72"
GOLDEN_DOCUMENT_HASH = "dd8b9af96b37df5017df8ad8fb1ca1994062ce45c7a5eac5d367d537ca96e758"
# Revision 38 (decision 201) changes no row of this cardiology visit.
STATUSES = {"done", "to_check", "asking", "upcoming", "skipped", "not_needed"}
STAFF_ONLY = ("triage", "level", "red_flag", "tier", "rules_fired", "handoff", "staff", "conflict", "score")


@pytest.fixture
async def real_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    app.state.test_inference = inference
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


def items_of(state: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in state["collected"]["sections"] for i in s["items"]}


def keys_of(obj: Any) -> set[str]:
    if isinstance(obj, dict):
        return set(obj) | {k for v in obj.values() for k in keys_of(v)}
    if isinstance(obj, list):
        return {k for v in obj for k in keys_of(v)}
    return set()


async def to_story(client, staff_headers, inference, language: str = "tr") -> tuple[str, dict[str, Any]]:
    inference.extract_facts = [
        {"item_id": "palpitations", "value": "yes", "spans": [{"start": 0, "end": 5}]},
    ]
    inference.rank_status = 500
    sid = await start(client, staff_headers, language=language)
    await give_consent(client, sid)
    await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
    r = await client.post(
        f"/api/v1/sessions/{sid}/narrative",
        json={"text": "Kalbim çarpıyor", "source": "typed", "done": True},
    )
    assert r.status_code == 200, r.text
    return sid, r.json()


async def test_statuses_through_story_question_and_end_check(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        state = await give_consent(client, sid)
        assert state["collected"] is None  # no department yet: nothing to collect
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        inference.extract_facts = [
            {"item_id": "palpitations", "value": "yes", "spans": [{"start": 0, "end": 5}]},
        ]
        inference.rank_status = 500
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": "Kalbim çarpıyor", "source": "typed", "done": True},
            )
        ).json()
        assert state["screen"] == "question"
        items = items_of(state)
        assert {i["status"] for i in items.values()} <= STATUSES
        # Told in the story: to check, with the value as the end check will show it.
        assert items["palpitations"]["status"] == "to_check"
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert items["palpitations"]["value_tr"] == pending["palpitations"]["value_tr"]
        assert items["chief_complaint"]["status"] == "to_check"
        assert items["chief_complaint"]["value_tr"] == "Kalbim çarpıyor"
        q = state["question"]
        assert items[q["item_id"]]["status"] == "asking"
        assert any(i["status"] == "upcoming" for i in items.values())
        assert state["collected"]["progress"]["done"] == 0
        # Patient-safe: no triage, red-flag logic, scores or staff-only data.
        assert not keys_of(state["collected"]) & set(STAFF_ONLY)

        # A question answered: done, with the summary's own rendering.
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": "c1"},
        )
        state = r.json()
        items = items_of(state)
        assert items[q["item_id"]]["status"] == "done"
        assert state["collected"]["progress"]["done"] == 1
        total = sum(s["progress"]["total"] for s in state["collected"]["sections"])
        assert state["collected"]["progress"]["total"] == total

        # The end check: every pending fact is to check, nothing is asked any more.
        state = await drive(client, sid, state, confirm=False)
        assert state["screen"] == "confirm"
        items = items_of(state)
        to_check = {k for k, v in items.items() if v["status"] == "to_check"}
        assert to_check == {f["item_id"] for f in state["pending_confirmations"]}
        assert not {v["status"] for v in items.values()} & {"asking", "upcoming"}

        # Confirmed: done; the panel agrees with the summary the patient reads and signs.
        state = await confirm_all(client, sid, state)
        assert state["screen"] == "summary"
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        answered = {
            i["item_id"]: (i["label_tr"], i["value_tr"])
            for s in summary["sections"]
            for i in s["items"]
            if i["status"] in {"answered", "unknown"}
        }
        done = {
            k: (v["label_tr"], v["value_tr"]) for k, v in items_of(state).items() if v["status"] == "done"
        }
        assert done == answered
        titles = {s["section_id"]: s["title_tr"] for s in summary["sections"]}
        for s in state["collected"]["sections"]:
            assert titles.get(s["section_id"], s["title_tr"]) == s["title_tr"]


async def test_red_session_has_no_panel(real_app, staff_headers, inference):
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        inference.rank_status = 500
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": "Ağrım var.", "source": "typed", "done": True},
            )
        ).json()
        assert state["collected"] is not None
        n = 0
        while state["screen"] == "question" and n < 40:
            n += 1
            q = state["question"]
            value = "yes" if q["kind"] == "yes_no" and q["tier"] == "T0" else safe_value(q)
            state = (
                await client.post(
                    f"/api/v1/sessions/{sid}/answers",
                    json={"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"r{n}"},
                )
            ).json()
        assert state["screen"] == "red_core"
        assert state["collected"] is None
        assert (await client.get(f"/api/v1/sessions/{sid}/state")).json()["collected"] is None


@pytest.mark.parametrize("language", ["en", "ar", "ru"])
async def test_panel_is_in_the_session_language(db_url, tmp_path, issuer, inference, staff_headers, language):
    from tests.test_languages import _app, to_questions_in

    app, net = await _app(
        db_url, tmp_path, issuer, inference, booth_languages="tr,en,ar,ru", allow_unreviewed_translations=True
    )
    inference.rank_status = 500
    try:
        async with client_for(app) as client:
            sid, state = await to_questions_in(client, staff_headers, language)
            assert state["collected"]["language"] == language
            q = state["question"]
            state = (
                await client.post(
                    f"/api/v1/sessions/{sid}/answers",
                    json={"item_id": q["item_id"], "value": "no", "mode": "typed", "client_ts": "e1"},
                )
            ).json()
            done = [i for i in items_of(state).values() if i["status"] == "done"]
            no = {"en": "No", "ar": "لا", "ru": "Нет"}[language]
            assert done and done[0]["value_tr"] == no
            loc = app.state.services.engine.registry.localized("kardiyoloji", language)
            for s in state["collected"]["sections"]:
                assert s["title_tr"] == loc.sections[s["section_id"]]
                for i in s["items"]:
                    assert i["label_tr"] == loc.labels[i["item_id"]]
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()


async def test_patient_summary_is_byte_identical_with_the_panel(real_app, staff_headers, inference):
    """The panel is computed beside the summary, never inside it: ``/summary`` and its document hash
    are the same bytes before and after the panel is rendered, and equal the engine's summary."""
    async with client_for(real_app) as client:
        sid, state = await to_story(client, staff_headers, inference)
        state = await drive(client, sid, state)
        assert state["screen"] == "summary" and state["collected"] is not None
        first = await client.get(f"/api/v1/sessions/{sid}/summary")
        for _ in range(2):
            assert (await client.get(f"/api/v1/sessions/{sid}/state")).json()["collected"] is not None
        second = await client.get(f"/api/v1/sessions/{sid}/summary")
        assert first.content == second.content
        # Both reported in one failure, so a regeneration needs one run.
        got = (first.json()["document_hash"], hashlib.sha256(first.content).hexdigest())
        assert got == (GOLDEN_DOCUMENT_HASH, GOLDEN_SUMMARY_SHA256), got
        body = first.json()
        # Pack revision 32 (decisions 140, 141): the three end questions are answered rows of the summary.
        rows = {i["item_id"]: i for sec in body["sections"] for i in sec["items"]}
        assert all(rows[k]["status"] == "answered" for k in ("smoking", "alcohol_use", "fall_risk"))
        assert "collected" not in body
        assert not any("progress" in s for s in body["sections"])
        # The panel's own fields never reach the signed document.
        for s in body["sections"]:
            for i in s["items"]:
                assert set(i) <= {
                    "item_id",
                    "label_tr",
                    "value_tr",
                    "status",
                    "evidence",
                    "source",
                    "confirmed",
                }
