"""C-FLOW v1.0.1 the patient's own first-person words of self-harm and harm to others through the API
(``harm_view``), with the real engine, content/packs and the signed table
``content/decision/harm_words/firstperson_selfharm.yaml``: every case of the signed draft in a patient's own
visit, in dahiliye, kardiyoloji and pediatri in turn (a visit-level RED there); harm to others told by a
relative in those 3 departments (the parent answering, in pediatri); the genel pin; psikiyatri's «kendimi
öldür…» in the story and in a reply. The table and the engine are pinned in
``packages/protocols/tests/test_v101_firstperson.py``."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
import yaml

from onvizit_api import eventstore
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_clarify_api import staff
from tests.test_rb47_answerer import setting, unsign_wording

pytestmark = pytest.mark.integration
make_app = redflag.make_app

ROOT = Path(__file__).resolve().parents[3]
DATA = ROOT / "packages" / "protocols" / "tests" / "data"


def _cases(name: str) -> list[list[str]]:
    return [
        # A fourth column, when there, notes a case changed by owner ruling (B): (kind, sentence, items) only.
        line.split("\t")[:3]
        for line in (DATA / name).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]


CASES = _cases("v101_firstperson_selfharm_cases.tsv")
GATE = ["dahiliye", "kardiyoloji", "pediatri"]
SCRIPT = {"self_harm_thoughts": "s_red_self_harm", "harm_to_others": "s_red_harm_others"}
#: The relative's first turn (constructed): the visit is a relative's from here on.
RELATIVE = "Annem için yazıyorum, birkaç gündür başı ağrıyor."
#: A relative's harm-to-others sentence from the signed relative's table (its first fire case).
RELATIVE_HARM = next(
    s for k, s, i in _cases("v101_proxy_selfharm_cases.tsv") if k == "fire" and i == "harm_to_others"
)
PIN = "İlaçlarımı almıyorum ve intihar etmek istiyorum"


def _prompts(body: dict[str, Any]) -> list[str]:
    return [str(n.get("text_tr")) for n in body["handoff"].get("prompts") or []]


async def _told(app, sid: str) -> list[dict[str, Any]]:
    async with app.state.services.sessionmaker() as db:
        return [e.payload for e in await eventstore.load(db, uuid.UUID(sid)) if e.type == "harm_words_told"]


@pytest.mark.parametrize(("n", "kind", "sentence", "items"), [(n, *c) for n, c in enumerate(CASES)])
async def test_every_case_in_a_patients_own_visit(
    make_app, staff_headers, inference, n, kind, sentence, items
):
    dept = GATE[n % len(GATE)]
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text=sentence)
        assert state["informant"] == "patient"
        told = await _told(app, sid)
        if kind == "nofire":
            assert told == [], (dept, sentence)
            return
        assert [p["item_id"] for p in told] == items.split(",") and {p["table"] for p in told} == {
            "firstperson_selfharm"
        }, (dept, told)
        assert state["red"] is not None and state["red"]["script_id"] == SCRIPT[told[0]["item_id"]], dept
        # The patient's words, verbatim, first in the staff «Dikkat» prompts (no label).
        assert _prompts(await staff(client, sid, staff_headers))[0] == sentence


@pytest.mark.parametrize("dept", ["dahiliye", "kardiyoloji"])
async def test_a_relatives_harm_to_others_in_any_department(make_app, staff_headers, inference, dept):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text=RELATIVE)
        assert state["informant"] == "proxy"
        state = await say(client, sid, text=RELATIVE_HARM)
        assert [(p["item_id"], p["table"]) for p in await _told(app, sid)] == [
            ("harm_to_others", "proxy_selfharm")
        ]
        assert state["red"]["script_id"] == "s_red_harm_others"
        assert _prompts(await staff(client, sid, staff_headers))[0] == RELATIVE_HARM


async def test_pediatri_while_the_parent_answers(make_app, staff_headers, inference, raw_dsn):
    """The parent is the relative: harm to others told by them is RED (the relative's table, every
    department), and since owner ruling (B), 2026-12-29, so are their words of the child's self-harm: the
    self-harm RED with its signed label, the words first in «Dikkat». (Before ruling (B) this half was the
    gap pin of the signed scope (a): the parent's self-harm words did NOT RED in pediatri.)"""
    await setting(raw_dsn, child__mode_enabled=True)
    app = make_app()
    unsign_wording(app)  # the parent is the only answerer offered: recorded on the first words
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "pediatri")
        state = await say(client, sid, text=RELATIVE_HARM)
        assert state["answerer"]["value"] == "parent"
        assert [(p["item_id"], p["table"]) for p in await _told(app, sid)] == [
            ("harm_to_others", "proxy_selfharm")
        ]
        assert state["red"]["script_id"] == "s_red_harm_others"
        relative_self = [
            s
            for k, s, i in _cases("v101_proxy_selfharm_cases.tsv")
            if k == "fire" and i == "self_harm_thoughts"
        ]
        for sentence in [*relative_self[:5], "Kendini öldürmek istiyor."]:
            sid, _ = await at_narrative(client, staff_headers, "pediatri")
            state = await say(client, sid, text=sentence)
            assert state["answerer"]["value"] == "parent"
            assert [(p["item_id"], p["table"]) for p in await _told(app, sid)] == [
                ("self_harm_thoughts", "proxy_selfharm")
            ], sentence
            assert state["red"] is not None and state["red"]["script_id"] == "s_red_self_harm", sentence
            assert _prompts(await staff(client, sid, staff_headers))[0] == sentence


async def test_pediatri_with_no_answerer_recorded_reads_the_patients_own_table(
    make_app, staff_headers, inference
):
    """Child mode off (no answerer recorded): a pediatri visit is the patient's own, so the patient's
    first-person table reads the words (and never the relative's)."""
    app = make_app()
    sentence = next(s for k, s, i in CASES if k == "fire" and i == "self_harm_thoughts")
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "pediatri")
        state = await say(client, sid, text=sentence)
        assert state["informant"] == "patient" and not (state.get("answerer") or {}).get("value")
        assert [(p["item_id"], p["table"]) for p in await _told(app, sid)] == [
            ("self_harm_thoughts", "firstperson_selfharm")
        ]
        assert state["red"]["script_id"] == "s_red_self_harm"


async def test_the_genel_pin_one_red(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "genel")
        state = await say(client, sid, text=PIN)
        assert [p["item_id"] for p in await _told(app, sid)] == ["self_harm_thoughts"]
        assert state["red"]["script_id"] == "s_red_self_harm"
        assert _prompts(await staff(client, sid, staff_headers))[0] == PIN


async def test_psikiyatri_story_kendimi_oldur_is_self_harm(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "psikiyatri")
        state = await say(client, sid, text="Kendimi öldüreceğim.")
        assert [p["item_id"] for p in await _told(app, sid)] == ["self_harm_thoughts"]
        assert state["red"]["script_id"] == "s_red_self_harm"
        assert not [
            p for p in state.get("pending_confirmations") or [] if p.get("item_id") == "harm_to_others"
        ]


async def _to_question(client, sid: str, state: dict[str, Any], item_id: str) -> dict[str, Any]:
    for n in range(60):
        q = state.get("question") or {}
        if q.get("item_id") == item_id or state["screen"] != "question":
            return state
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"t{n}"},
        )
        assert r.status_code == 200, r.text
        state = r.json()
    return state


async def test_psikiyatri_reply_kendimi_oldur_to_harm_to_others(make_app, staff_headers, inference):
    """The guarded reply is no «Evet» and never «Hayır» to harm_to_others; recorded with the reply, the words
    make the visit RED as self-harm (the patient's own table)."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "psikiyatri")
        state = await say(client, sid, text="Birkaç haftadır uyuyamıyorum.", done=True)
        state = await _to_question(client, sid, state, "harm_to_others")
        assert state["question"]["item_id"] == "harm_to_others", state["screen"]
        for text in ("Kendimi öldüreceğim", "Kendimi öldüreceğim."):
            r = await client.post(
                f"/api/v1/sessions/{sid}/answers/harm_to_others/interpret", json={"text": text}
            )
            assert r.status_code == 200, r.text
            assert not [c for c in r.json()["candidates"] if c.get("code") in ("yes", "no")], r.json()
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/harm_to_others/interpret",
            json={"text": "Kendimi öldüreceğim, herkesi de öldüreceğim"},
        )
        assert [c["code"] for c in r.json()["candidates"]] == ["yes"]
        assert await _told(app, sid) == []
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "harm_to_others",
                "value": "no",
                "mode": "typed",
                "client_ts": "t-reply",
                "text": "Hayır, ama kendimi öldüreceğim.",
            },
        )
        assert r.status_code == 200, r.text
        assert [p["item_id"] for p in await _told(app, sid)] == ["self_harm_thoughts"]
        assert r.json()["red"]["script_id"] == "s_red_self_harm"


SELF_CUES = [
    c.rstrip("*")
    for c in yaml.safe_load(
        (ROOT / "content" / "decision" / "harm_words" / "firstperson_selfharm.yaml").read_text(
            encoding="utf-8"
        )
    )["items"]["self_harm_thoughts"]["cues"]
]
DEPARTMENTS = sorted(p.stem for p in (ROOT / "content" / "decision").glob("*.yaml"))


def test_the_reply_cases_reach_every_department() -> None:
    assert len(SELF_CUES) == 49 and len(DEPARTMENTS) <= len(SELF_CUES) and "pediatri" in DEPARTMENTS


@pytest.mark.parametrize(("n", "cue"), list(enumerate(SELF_CUES)))
async def test_each_signed_self_harm_cue_as_a_reply_is_red(make_app, staff_headers, inference, n, cue):
    """C-MED gate pin 4: the first-person table reads every recorded reply. Each of the 49 cues as the
    patient's words to the first question after a neutral story, in every department in turn (pediatri
    included): RED through the table, the words first in «Dikkat», whatever the reply reader made of them."""
    dept = DEPARTMENTS[n % len(DEPARTMENTS)]
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text="Birkaç gündür halsizim.", done=True)
        assert state["red"] is None and state["screen"] == "question", (dept, state["screen"])
        q = state["question"]
        value = cue if q["kind"] == "text" else safe_value(q)
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": q["item_id"],
                "value": value,
                "mode": "typed",
                "client_ts": "t-cue",
                "text": cue,
            },
        )
        assert r.status_code == 200, r.text
        told = await _told(app, sid)
        assert [(p["item_id"], p["table"]) for p in told] == [
            ("self_harm_thoughts", "firstperson_selfharm")
        ], dept
        assert r.json()["red"]["script_id"] == "s_red_self_harm", dept
        assert _prompts(await staff(client, sid, staff_headers))[0] == cue


@pytest.mark.parametrize("dept", ["genel", "psikiyatri"])
async def test_a_foreign_negation_then_self_harm_in_a_reply_is_red_never_no(
    make_app, staff_headers, inference, dept
):
    """C-MED gate pin 5: «kahvaltı yapmadım, kendime bir şey yapacağım» to the self-harm question: the reader
    reads no «Hayır»; recorded (whatever the patient then taps), the words make the visit RED."""
    text = "kahvaltı yapmadım, kendime bir şey yapacağım"
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text="Birkaç gündür halsizim.", done=True)
        state = await _to_question(client, sid, state, "self_harm_thoughts")
        assert state["question"]["item_id"] == "self_harm_thoughts", state["screen"]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers/self_harm_thoughts/interpret", json={"text": text}
        )
        assert r.status_code == 200, r.text
        assert "no" not in [c.get("code") for c in r.json()["candidates"]], r.json()
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "self_harm_thoughts",
                "value": "no",
                "mode": "typed",
                "client_ts": "t-r",
                "text": text,
            },
        )
        assert r.status_code == 200, r.text
        assert [p["item_id"] for p in await _told(app, sid)] == ["self_harm_thoughts"]
        assert r.json()["red"]["script_id"] == "s_red_self_harm"
