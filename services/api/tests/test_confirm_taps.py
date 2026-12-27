"""Fewer approvals (ONVIZIT_LEAN_CONFIRM, patient-web): typical sessions on the real engine and packs.

The booth asks a told fact inline ("Anlattığınıza göre: …. Doğru mu?") only where it feeds a red flag
(an urgent item: a red flag, a RED rule input or the trigger of a red-flag question); every other told
fact waits for the one end check, where it is confirmed with the others in one tap. Nothing told reaches
triage unconfirmed (P2).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"

#: A typical session per department: the story, the yes/no items answered "yes", the list answers typed.
SESSIONS: dict[str, dict[str, Any]] = {
    "kardiyoloji": {
        "story": "İki aydır merdiven çıkarken göğsümde baskı oluyor, nefesim daralıyor. "
        "Tansiyon hastasıyım, sigara içiyorum.",
        "yes": {"current_medicines", "allergies"},
        "lists": {"medicine_list": "Beloc 50 mg günde bir, Coraspin 100", "allergy_list": "penisilin"},
    },
    "ortopedi": {
        "story": "Bir haftadır sağ dizim ağrıyor, merdiven inerken artıyor, biraz şişlik var. Düşmedim.",
        "yes": {"current_medicines"},
        "lists": {"medicine_list": "Arveles"},
    },
    "dermatoloji": {
        "story": "Üç haftadır kollarımda kaşıntılı kızarıklıklar var, geceleri daha çok kaşınıyor.",
        "yes": {"allergies"},
        "lists": {"allergy_list": "penisilin ve nikel"},
    },
}


@pytest.fixture
async def real_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS)),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    app.state.test_inference = inference
    app.state.test_registry = registry
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


def _value(q: dict[str, Any], yes: set[str]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "yes" if q["item_id"] in yes else "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][0]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") if q.get("min") is not None else 3
    return "Yok."


@pytest.mark.parametrize("dept", list(SESSIONS))
async def test_told_facts_are_checked_inline_only_where_they_feed_a_red_flag(
    real_app, staff_headers, inference, dept
):
    inference.rank_status = 500
    plan = SESSIONS[dept]
    urgent = real_app.state.services.engine.urgent_items(real_app.state.test_registry.pack(dept))
    end_checks: list[list[dict[str, Any]]] = []
    inline: list[str] = []
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers, booked_department=dept)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": plan["story"], "source": "typed", "done": True},
            )
        ).json()
        n = 0
        while state["screen"] in ("question", "confirm") and n < 80:
            n += 1
            if state["screen"] == "confirm":
                facts = state["pending_confirmations"]
                end_checks.append(facts)
                decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in facts]
                r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
                assert r.status_code == 200, r.text
                state = r.json()
                continue
            q = state["question"]
            body: dict[str, Any] = {"item_id": q["item_id"], "mode": "typed", "client_ts": f"t{n}"}
            if q.get("confirm_tr"):
                inline.append(q["item_id"])
                body["value"] = q["told"]["value"]
            elif q["kind"] == "free_text" and q["item_id"] in plan["lists"]:
                body["value"] = body["text"] = plan["lists"][q["item_id"]]
            else:
                body["value"] = _value(q, plan["yes"])
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert state["screen"] == "summary", state["screen"]
    # Inline "… Doğru mu?" only for an item that feeds a red flag; never twice for one item.
    assert set(inline) <= urgent, set(inline) - urgent
    assert len(inline) == len(set(inline))
    # Every other told fact is checked once, together, in one end check (one "Evet, hepsi doğru").
    assert len(end_checks) == 1, [len(c) for c in end_checks]
    assert end_checks[0], "the story told something to check"
    # Sim review r15 M8: a told pain site at the place the orthopaedic "where" answered ("Diz" checked
    # inline, "Sağ diz" told) is the same question: it waits for the end check, never asked twice.
    same_place = {"pain_sites"} if "pain_location" in inline else set()
    # The onset is urgent only by a value that can complete a RED rule (VALUE_GATED_URGENT); a told months
    # onset completes none (decision 218), so it waits for the end check too.
    gated = {f["item_id"] for f in end_checks[0] if f["item_id"] == "onset" and f.get("value") == "months"}
    assert not {f["item_id"] for f in end_checks[0]} & (urgent - same_place - gated)
    # A told fact checked inline is not asked again at the end.
    assert not {f["item_id"] for f in end_checks[0]} & set(inline)


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        ("allergy_list", "penisilin ve nikel", [("penisilin", "exact", "ok"), ("Nikel", "exact", "ok")]),
        ("medicine_list", "Arveles", [("Arveles", "exact", "ok")]),
    ],
)
async def test_exact_list_hits_are_marked_exact_and_sure(
    real_app, staff_headers, inference, item, text, expected
):
    """What patient-web's lean list step reads: an exact, sure lexicon hit is ``match: exact``, ``status: ok``
    (shown pre-accepted, still correctable); anything else keeps its own confirm chip."""
    inference.rank_status = 500
    dept = "dermatoloji" if item == "allergy_list" else "ortopedi"
    plan = SESSIONS[dept]
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers, booked_department=dept)
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative",
                json={"text": plan["story"], "source": "typed", "done": True},
            )
        ).json()
        n = 0
        while state["screen"] in ("question", "confirm") and n < 80:
            n += 1
            if state["screen"] == "confirm":
                decisions = [
                    {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
                ]
                state = (
                    await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
                ).json()
                continue
            q = state["question"]
            if q["item_id"] == item:
                r = await client.post(f"/api/v1/sessions/{sid}/answers/{item}/interpret", json={"text": text})
                assert r.status_code == 200, r.text
                got = [(e["name"], e["match"], e["status"]) for e in r.json()["entries"]]
                assert got == expected
                return
            value = q["told"]["value"] if q.get("confirm_tr") else _value(q, plan["yes"])
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers",
                json={"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"t{n}"},
            )
            assert r.status_code == 200, r.text
            state = r.json()
    pytest.fail(f"{item} was never asked")


async def test_decision_218_a_new_exertional_chest_pain_story_is_red_through_the_api(
    real_app, staff_headers, inference
):
    """Decision 218 end to end (r_cp_exertion_new, signed: exertional chest pain begun today, yesterday or a
    few days ago is RED): «İki gündür merdiven çıkarken göğsümde baskı»: the told chest pain, onset and
    trigger are checked inline, the RED card is the cardiac one, and the visit goes to the RED core."""
    inference.rank_status = 500
    story = "İki gündür merdiven çıkarken göğsümde baskı oluyor, nefesim daralıyor."
    inline: list[str] = []
    async with client_for(real_app) as client:
        sid = await start(client, staff_headers, booked_department="kardiyoloji")
        await give_consent(client, sid)
        await client.post(f"/api/v1/sessions/{sid}/department", json={"code": "kardiyoloji"})
        state = (
            await client.post(
                f"/api/v1/sessions/{sid}/narrative", json={"text": story, "source": "typed", "done": True}
            )
        ).json()
        n = 0
        while state["screen"] == "question" and n < 40:
            n += 1
            q = state["question"]
            body: dict[str, Any] = {"item_id": q["item_id"], "mode": "typed", "client_ts": f"r{n}"}
            if q.get("confirm_tr"):
                inline.append(q["item_id"])
                body["value"] = q["told"]["value"]
            else:
                body["value"] = _value(q, set())
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
    assert state["screen"] == "red_core", state["screen"]
    assert (state["red"] or {}).get("script_id") == "s_red_cardiac", state["red"]
    assert {"chest_pain_present", "onset", "cp_trigger"} <= set(inline), inline
    assert inline.index("chest_pain_present") < inline.index("onset")
