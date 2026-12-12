"""Medicine clarification over the API (ONVIZIT_MED_CLARIFY, on in tests): interpret marks each medicine
entry for clarification, the clarify endpoint gives lexicon names to pick and narrowing questions,
the answer's taps are recomputed by the server (a forged pick is never kept), an unidentified medicine
reaches staff with every detail and never counts as a medicine (P2), a pick that did not fit leaves a
staff note, and the allergy and condition checks are staff only (never in the patient's views)."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import OPEN, to_question
from tests.test_confirm_redflag import safe_value
from tests.test_medicine_capture import events, interpret

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def clarify(client, sid: str, entry: dict[str, Any], history: list[dict[str, Any]], mode: str = "dig"):
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers/medicine_list/clarify",
        json={"entry": {k: entry.get(k) for k in CLARIFY_KEYS}, "mode": mode, "history": history},
    )
    assert r.status_code == 200, r.text
    return r.json()


CLARIFY_KEYS = (
    "said",
    "heard",
    "name",
    "ingredient",
    "status",
    "match",
    "reason",
    "drug_class",
    "dose",
    "frequency",
)


def record(entry: dict[str, Any], history: list[dict[str, Any]], mode: str = "dig") -> dict[str, Any]:
    return {
        "mode": mode,
        "heard": entry.get("heard"),
        "status": entry.get("status"),
        "reason": entry.get("reason"),
        "drug_class": entry.get("drug_class"),
        "history": history,
    }


async def answer_list(
    client, sid: str, text: str, entries: list[dict[str, Any]], ts: str, item: str = "medicine_list"
):
    body = {
        "item_id": item,
        "value": text,
        "mode": "typed",
        "client_ts": ts,
        "text": text,
        "entries": entries,
    }
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def staff(client, sid: str, staff_headers) -> dict[str, Any]:
    r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    return r.json()


def medicine_lines(summary: dict[str, Any]) -> list[dict[str, Any]]:
    return next(x for x in summary["handoff"]["lists"] if x["item_id"] == "medicine_list")["entries"]


async def test_interpret_marks_entries_and_a_partial_name_is_confirmed_through_its_use(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        body = await interpret(client, sid, "medicine_list", "Beloc ve kopersil")
        assert [(e["name"], e["clarify"]) for e in body["entries"]] == [
            ("Beloc", "verify"),
            ("Coversyl", "dig"),
        ]
        # a reply the reader names nothing in, that still names a medicine, is one entry to dig
        [e] = (await interpret(client, sid, "medicine_list", "glif"))["entries"]
        assert (e["name"], e["status"], e["clarify"]) == (None, "unknown", "dig")
        first = await clarify(client, sid, e, [])
        assert first["kind"] == "options" and first["options"][0] == {
            "name": "Glifor",
            "ingredient": "metformin",
        }
        history = [
            {"step": "options", "offered": [o["ingredient"] for o in first["options"]], "answer": "metformin"}
        ]
        asked = await clarify(client, sid, e, history)
        assert (asked["kind"], asked["question"]) == ("question", "indication")
        assert "diabetes" in asked["choices"]["answer"]
        history.append({"step": "question", "id": "indication", "answer": "diabetes"})
        done = await clarify(client, sid, e, history)
        assert done["kind"] == "done" and done["result"] == {
            "outcome": "picked",
            "name": "Glifor",
            "ingredient": "metformin",
        }
        state = await answer_list(
            client,
            sid,
            "Glifor (glif)",
            [{"said": "glif", "name": "Glifor", "decision": "picked", "clarify": record(e, history)}],
            "c1",
        )
        recorded = [x for x in await events(app, sid) if x.type == "answer_recorded"][-1]
        assert recorded.payload["entries"] == [
            {
                "match": "unknown",
                "score": 0.0,
                "decision": "picked",
                "clarify": {"outcome": "picked", "turns": 2},
            }
        ]
        assert "glif" not in json.dumps(recorded.payload)  # names and words only in the vault
        staff_view = await staff(client, sid, staff_headers)
        [line] = medicine_lines(staff_view)
        assert (line["line_tr"], line["ingredient"], line["decision_tr"]) == (
            "Glifor (glif) · metformin · şeker için",
            "metformin",
            "hasta seçeneklerden seçti",
        )
        # The story brief reads the entry's structured fields, never the "Glifor (glif)" display text.
        assert "şu ilaçları kullanıyor: Glifor (şeker için)." in staff_view["story_text_tr"]
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        assert r.status_code == 200, r.text
        assert "şu ilaçları kullanıyorsunuz: Glifor (şeker için)." in r.json()["readback_text_tr"]
        assert state["screen"] in ("question", "summary", "end_check", "readback", "red")


async def test_an_unidentified_medicine_reaches_staff_with_its_details_and_never_counts(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        [e] = (await interpret(client, sid, "medicine_list", "beyaz küçük hap"))["entries"]
        history: list[dict[str, Any]] = []
        answers = {
            "indication": "blood_pressure",
            "prescriber": "cardiology",
            "times": "1",
            "timing": {"when": ["morning"], "food": "fasting"},
        }
        for _ in range(8):
            step = await clarify(client, sid, e, history)
            if step["kind"] == "done":
                break
            if step["kind"] == "options":
                history.append(
                    {
                        "step": "options",
                        "offered": [o["ingredient"] for o in step["options"]],
                        "answer": "none",
                    }
                )
            else:
                history.append(
                    {"step": "question", "id": step["question"], "answer": answers[step["question"]]}
                )
        assert step["kind"] == "done" and step["result"]["name"] is None
        assert len(history) <= 5
        # a forged pick (a name the taps never led to) is not kept
        await answer_list(
            client,
            sid,
            "beyaz küçük hap",
            [
                {
                    "said": "beyaz küçük hap",
                    "name": "Coumadin",
                    "decision": "picked",
                    "clarify": record(e, history),
                }
            ],
            "c2",
        )
        [line] = medicine_lines(await staff(client, sid, staff_headers))
        assert line["line_tr"] == (
            "Tanımlanamayan ilaç: “beyaz küçük hap” — tansiyon için, günde 1 kez · sabah · aç karnına, "
            "kardiyoloji yazmış"
        )
        assert (line["name"], line["ingredient"], line["decision"]) == (None, None, "dont_know")
        # Nameless: the patient's own words, then what the patient tapped (never the forged name).
        story = (await staff(client, sid, staff_headers))["story_text_tr"]
        assert "beyaz küçük hap (tansiyon için; günde 1; kardiyoloji yazdı)" in story
        assert "Coumadin" not in story
        stored = [x for x in await events(app, sid) if x.type == "answer_recorded"][-1]
        assert stored.payload["entries"][0]["decision"] == "dont_know"


async def test_a_pick_that_does_not_fit_leaves_a_staff_note_never_shown_to_the_patient(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        [e] = (await interpret(client, sid, "medicine_list", "glif"))["entries"]
        first = await clarify(client, sid, e, [])
        history = [
            {
                "step": "options",
                "offered": [o["ingredient"] for o in first["options"]],
                "answer": "metformin",
            },
            {"step": "question", "id": "indication", "answer": "blood_pressure"},
        ]
        again = await clarify(client, sid, e, history)
        assert again["kind"] == "options" and "metformin" not in [o["ingredient"] for o in again["options"]]
        history.append(
            {"step": "options", "offered": [o["ingredient"] for o in again["options"]], "answer": "unknown"}
        )
        done = await clarify(client, sid, e, history)
        assert done["result"]["outcome"] == "mismatch"
        state = await answer_list(
            client,
            sid,
            "glif",
            [{"said": "glif", "name": None, "decision": "dont_know", "clarify": record(e, history)}],
            "c3",
        )
        summary = await staff(client, sid, staff_headers)
        note = (
            "Belirtilen kullanım amacı (tansiyon) ile seçilen ilaç (Glifor, metformin) uyuşmuyor"
            " — doğrulayınız"
        )
        assert {"code": "medicine_mismatch", "text_tr": note} in summary["handoff"]["prompts"]
        assert "uyuşmuyor" not in json.dumps(state, ensure_ascii=False)
        patient = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert "uyuşmuyor" not in json.dumps(patient, ensure_ascii=False)


async def test_penicillin_allergy_and_amoxicillin_give_a_staff_only_flag(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await to_question(client, staff_headers, inference, "current_medicines")
        done: set[str] = set()
        for n in range(80):
            if state["screen"] != "question":
                break
            q = state["question"]
            item = q["item_id"]
            if item == "medicine_list":
                state = await answer_list(
                    client,
                    sid,
                    "Largopen",
                    [
                        {
                            "said": "Largopen",
                            "name": "Largopen",
                            "ingredient": "amoksisilin",
                            "decision": "confirmed",
                        }
                    ],
                    f"p{n}",
                )
                done.add(item)
                continue
            if item == "allergy_list":
                state = await answer_list(
                    client,
                    sid,
                    "penisilin",
                    [
                        {
                            "said": "penisilin",
                            "name": "penisilin",
                            "ingredient": "penisilin",
                            "decision": "confirmed",
                        }
                    ],
                    f"p{n}",
                    item="allergy_list",
                )
                done.add(item)
                continue
            value = OPEN.get(item, safe_value(q))
            body = {"item_id": item, "value": value, "mode": "typed", "client_ts": f"p{n}"}
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
            if done == {"medicine_list", "allergy_list"}:
                break
        assert done == {"medicine_list", "allergy_list"}
        summary = await staff(client, sid, staff_headers)
        flag = (
            "Doktor dikkatine: penisilin grubu alerjisi bildirildi (penisilin);"
            " kullandığı ilaç aynı grupta: Largopen"
        )
        assert {"code": "medicine_check", "text_tr": flag} in summary["handoff"]["prompts"]
        # never shown to the patient: not in the booth state, the collected panel or the patient summary
        patient_state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert "Doktor dikkatine" not in json.dumps(patient_state, ensure_ascii=False)
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        if r.status_code == 200:
            assert "Doktor dikkatine" not in json.dumps(r.json(), ensure_ascii=False)


async def test_clarification_off_keeps_the_previous_behaviour(make_app, staff_headers, inference):
    app = make_app(med_clarify=False)
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        body = await interpret(client, sid, "medicine_list", "glif")
        assert body["entries"] == []
        [e] = (await interpret(client, sid, "medicine_list", "kopersil"))["entries"]
        assert e["clarify"] is None
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/medicine_list/clarify",
            json={"entry": {"said": "x"}, "history": []},
        )
        assert r.status_code == 404
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "medicine_list",
                "value": "glif",
                "mode": "typed",
                "client_ts": "off1",
                "entries": [{"said": "glif", "name": "Glifor", "decision": "picked"}],
            },
        )
        assert r.status_code == 422
