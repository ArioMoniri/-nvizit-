"""Medicine, allergy and condition capture over the API (real engine, content/packs, the draft
lexicons of content/lexicon): interpret returns the parsed entries with a status, the patient's
confirmed entries ride with the answer (vault + event), staff see them, and the signed item's value
stays the confirmed text (P2). Low-confidence speech marks names and numbers for a check."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply, to_question

pytestmark = pytest.mark.integration
make_app = redflag.make_app

LIVE = "her gün aspirin bi de ağrı kesici içiyorum, şeker hastasıyım metformin kullanıyom"


async def interpret(client, sid: str, item_id: str, text: str, **extra: Any) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text, **extra})
    assert r.status_code == 200, r.text
    return r.json()


async def events(app, sid: str) -> list[Any]:
    from onvizit_api import eventstore

    async with app.state.services.sessionmaker() as db:
        return await eventstore.load(db, __import__("uuid").UUID(sid))


def panel_item(state: dict[str, Any], item_id: str) -> dict[str, Any]:
    items = [i for s in state["collected"]["sections"] for i in s["items"] if i["item_id"] == item_id]
    assert len(items) == 1, item_id
    return items[0]


async def test_interpret_returns_entries_with_status(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await to_question(client, staff_headers, inference, "medicine_list")
        body = await interpret(client, sid, "medicine_list", LIVE)
        assert body["lexicon_version"].startswith("medicines_tr@")
        got = [(e["name"], e["ingredient"], e["match"], e["status"]) for e in body["entries"]]
        assert got == [
            ("Aspirin", "asetilsalisilik asit", "exact", "ok"),
            (None, None, "unknown", "unknown"),
            ("metformin", "metformin", "exact", "ok"),
        ]
        assert body["entries"][1]["drug_class"] == "analgesic"
        # unsure: a misheard name is "check" with the lexicon spelling to tap
        body = await interpret(client, sid, "medicine_list", "metformil 1000 mg günde 2")
        [e] = body["entries"]
        assert (e["status"], e["reason"], e["suggestions"], e["dose"], e["unit"]) == (
            "check",
            "fuzzy",
            ["metformin"],
            1000,
            "mg",
        )
        assert e["frequency"]["times"] == 2 and e["frequency"]["per"] == "day"
        # unknown: no name
        [e] = (await interpret(client, sid, "medicine_list", "adını bilmiyorum"))["entries"]
        assert (e["status"], e["reason"]) == ("unknown", "no_name")
        # nothing recorded by interpret
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert state["question"]["item_id"] == "medicine_list"


async def test_low_stt_confidence_turns_an_exact_name_into_a_check(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        words = [{"w": "metformin", "p": 0.32}, {"w": "kullanıyorum", "p": 0.98}]
        [e] = (await interpret(client, sid, "medicine_list", "metformin kullanıyorum", stt_words=words))[
            "entries"
        ]
        assert (e["status"], e["reason"], e["suggestions"]) == ("check", "stt", ["metformin"])
        words = [{"w": "metformin", "p": 0.95}]
        [e] = (await interpret(client, sid, "medicine_list", "metformin kullanıyorum", stt_words=words))[
            "entries"
        ]
        assert e["status"] == "ok"
        # an older relay without probabilities
        [e] = (await interpret(client, sid, "medicine_list", "metformin", stt_words=[{"w": "metformin"}]))[
            "entries"
        ]
        assert e["status"] == "ok"
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/medicine_list/interpret",
            json={"text": "x", "stt_words": [{"w": "x", "p": 1.5}]},
        )
        assert r.status_code == 422


async def test_confirmed_entries_are_kept_for_staff_and_the_value_is_the_text(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        text = "Glifor 1000 sabah akşam, metformil, tansiyon hapı"
        entries = [
            {
                "said": "Glifor 1000 sabah akşam",
                "name": "Glifor",
                "ingredient": "metformin",
                "dose": 1000,
                "unit": "mg",
                "frequency": {"times": 2, "per": "day", "when": ["morning", "evening"]},
                "match": "exact",
                "score": 1.0,
                "decision": "confirmed",
            },
            {
                "said": "metformil",
                "name": "Coraspin",
                "match": "fuzzy",
                "score": 0.5,
                "decision": "corrected",
            },
            {"said": "tansiyon hapı", "name": "Beloc", "match": "unknown", "decision": "typed"},
            {"said": "bir hap daha", "name": None, "decision": "dont_know"},
        ]
        body = {
            "item_id": "medicine_list",
            "value": text,
            "mode": "voice" if False else "typed",
            "client_ts": "med1",
            "text": text,
            "entries": entries,
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        recorded = [e for e in await events(app, sid) if e.type == "answer_recorded"][-1]
        p = recorded.payload
        assert p["item_id"] == "medicine_list" and str(p["value"]).startswith("txt_")
        assert p["lexicon_version"].startswith("medicines_tr@")
        assert p["entries"] == [
            {"match": "exact", "score": 1.0, "decision": "confirmed"},
            {"match": "fuzzy", "score": 0.5, "decision": "corrected"},
            {"match": "unknown", "score": 0.0, "decision": "typed"},
            {"match": "unknown", "score": 0.0, "decision": "dont_know"},
        ]
        assert "Glifor" not in str(p)  # names only in the vault
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [lst] = summary["handoff"]["lists"]
        assert lst["item_id"] == "medicine_list" and lst["label_tr"] == "Kullanılan ilaçlar"
        lines = [(x["line_tr"], x["ingredient"], x["decision_tr"]) for x in lst["entries"]]
        assert lines == [
            ("Glifor (metformin) 1000 mg · günde 2 kez · sabah, akşam", "metformin", "hasta onayladı"),
            ("Coraspin (asetilsalisilik asit)", "asetilsalisilik asit", "hasta düzeltti"),
            ("Beloc (metoprolol)", "metoprolol", "hasta yazdı"),
            ("bir hap daha", None, "hasta adını bilmiyor"),
        ]
        # The patient's own panel: the confirmed, corrected and typed names as chips (not "Bilmiyorum").
        state = r.json()
        assert panel_item(state, "medicine_list")["entries"] == [
            {
                "name": "Glifor",
                "dose": 1000,
                "unit": "mg",
                "frequency": {
                    "times": 2,
                    "per": "day",
                    "when": ["morning", "evening"],
                    "food": None,
                    "as_needed": False,
                    "every_other_day": False,
                },
                "status": "confirmed",
            },
            {"name": "Coraspin", "dose": None, "unit": None, "frequency": None, "status": "corrected"},
            {"name": "Beloc", "dose": None, "unit": None, "frequency": None, "status": "typed"},
        ]


async def test_answer_without_entries_keeps_the_servers_reading_unconfirmed(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        await reply(client, sid, "medicine_list", LIVE, LIVE, "m1")
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [lst] = summary["handoff"]["lists"]
        # what no entry names stays in the patient's words ("şeker hastasıyım", owner report 2026-12-12)
        assert [x["decision_tr"] for x in lst["entries"]] == ["doğrulanmadı"] * 3 + [
            "hastanın sözleri (sözlükte yok)"
        ]
        assert (
            lst["entries"][3]["line_tr"] == "şeker hastasıyım metformin kullanıyorum"
        )  # standard written form
        assert lst["entries"][0]["name"] == "Aspirin"
        # Unconfirmed readings never reach the patient's panel: the answer's text only.
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        item = panel_item(state, "medicine_list")
        assert item["status"] == "done" and item.get("entries") is None


async def test_an_unknown_ingredient_is_dropped_and_a_bad_decision_rejected(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        bad = {
            "item_id": "medicine_list",
            "value": "x ilacı",
            "mode": "typed",
            "client_ts": "b1",
            "entries": [{"name": "x", "decision": "guessed"}],
        }
        assert (await client.post(f"/api/v1/sessions/{sid}/answers", json=bad)).status_code == 422
        ok = {**bad, "entries": [{"name": "Zorbex", "ingredient": "made-up", "decision": "typed"}]}
        assert (await client.post(f"/api/v1/sessions/{sid}/answers", json=ok)).status_code == 200
        summary = (await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)).json()
        [x] = summary["handoff"]["lists"][0]["entries"]
        assert (x["name"], x["ingredient"], x["decision_tr"]) == ("Zorbex", None, "hasta yazdı")


async def test_allergy_list_reads_drug_names(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        body = await interpret(client, sid, "allergy_list", "penisilin ve polen, bir de parasetemol")
        got = [(e["ingredient"], e["code"], e["status"]) for e in body["entries"]]
        # polen is read by the allergen lexicon since 2026-12-12 (tests/test_allergen_capture.py)
        assert got == [("penisilin", None, "ok"), (None, "pollen", "ok"), ("parasetamol", None, "check")]


async def test_other_items_have_no_entries(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await to_question(client, staff_headers, inference, "medicine_list")
        body = await interpret(client, sid, "medicine_list", "ne demek")
        assert body["intent"] == "not_understood" and body["entries"] is None


def test_conditions_entries_unit() -> None:
    """``chronic_illness_list`` reads the conditions lexicon (Turkish sessions only)."""
    from onvizit_protocols.medicines import load_lexicons

    from onvizit_api import list_capture

    lex = load_lexicons()
    got = list_capture.interpret_entries(lex, "chronic_illness_list", "tr", "şekerim ve guatrım var", ())
    assert [(e["code"], e["status"]) for e in got or []] == [("diabetes", "ok"), ("goitre", "ok")]
    assert list_capture.interpret_entries(lex, "chronic_illness_list", "ar", "şeker", ()) is None
    assert list_capture.interpret_entries(lex, "chief_complaint", "tr", "aspirin", ()) is None
    assert list_capture.interpret_entries(None, "medicine_list", "tr", "aspirin", ()) is None
    kept = list_capture.confirmed_entries(
        lex, "chronic_illness_list", [{"name": "Guatr", "decision": "confirmed"}]
    )
    assert kept[0]["code"] == "goitre" and kept[0]["ingredient"] is None
    assert list_capture.unsure_numbers("number", "yüz yetmiş", [{"w": "yetmiş", "p": 0.1}])
    assert not list_capture.unsure_numbers("number", "yüz yetmiş", [])
    assert not list_capture.unsure_numbers("free_text", "yüz yetmiş", [{"w": "yetmiş", "p": 0.1}])


async def test_a_relatives_medicine_is_left_out_and_a_shared_one_is_checked(
    make_app, staff_headers, inference
):
    """Sim review r5 R5-C2: a relative anywhere in the clause makes the entry someone else's; with
    "ben de" it is the patient's too, ``check`` (reason ``relative``), never confirmed unseen."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        body = await interpret(client, sid, "medicine_list", "coraspin annem kullanıyor")
        assert not body["entries"]
        [e] = (await interpret(client, sid, "medicine_list", "annem gibi ben de coraspin içiyorum"))[
            "entries"
        ]
        assert (e["name"], e["status"], e["reason"], e["suggestions"]) == (
            "Coraspin",
            "check",
            "relative",
            ["Coraspin"],
        )


def test_a_relatives_condition_is_never_read_as_the_patients() -> None:
    """Sim review r5 R5-C2: "şeker babam var" was the patient's Diyabet, ``ok``."""
    from onvizit_protocols.medicines import load_lexicons

    from onvizit_api import list_capture

    lex = load_lexicons()
    assert list_capture.interpret_entries(lex, "chronic_illness_list", "tr", "şeker babam var", ()) == []
    assert list_capture.unconfirmed_entries(lex, "chronic_illness_list", "tr", "annem tansiyon hastası") == []
    [e] = (
        list_capture.interpret_entries(lex, "chronic_illness_list", "tr", "babam gibi bende de şeker var", ())
        or []
    )
    assert (e["code"], e["status"], e["reason"]) == ("diabetes", "check", "relative")
