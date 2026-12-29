"""C-FLOW v1.0.1 relative's self-harm and harm-to-others words through the API (``harm_view``), with the
real engine, content/packs and the signed table ``content/decision/harm_words/proxy_selfharm.yaml``: all 52
cases of the signed draft in a relative's visit, in genel (psikiyatri for harm to others only). The table
and the engine are pinned in ``packages/protocols/tests/test_v101_harm_words.py``."""

from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

import pytest
from onvizit_protocols import SessionEngine

from onvizit_api import eventstore
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import replay
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

ROOT = Path(__file__).resolve().parents[3]
CASES = [
    line.split("\t")
    for line in (ROOT / "packages" / "protocols" / "tests" / "data" / "v101_proxy_selfharm_cases.tsv")
    .read_text(encoding="utf-8")
    .splitlines()
    if line.strip()
]
#: The relative's first turn (constructed): the visit is a relative's from here on.
RELATIVE = "Annem için yazıyorum, birkaç gündür başı ağrıyor."
PATIENT_ONLY = ("self_harm_thoughts", "harm_to_others")


def _dept(items: str) -> str:
    return "psikiyatri" if items.strip() == "harm_to_others" else "genel"


def _prompts(body: dict[str, Any]) -> list[str]:
    return [str(n.get("text_tr")) for n in body["handoff"].get("prompts") or []]


async def _events(app, sid: str) -> list[Any]:
    async with app.state.services.sessionmaker() as db:
        return list(await eventstore.load(db, uuid.UUID(sid)))


async def _relative(client, staff_headers, dept: str, sentence: str) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, dept)
    state = await say(client, sid, text=RELATIVE)
    assert state["informant"] == "proxy"
    if state["screen"] == "narrative":
        state = await say(client, sid, text=sentence)
    return sid, state


@pytest.mark.parametrize(("kind", "sentence", "items"), CASES)
async def test_all_52_cases_in_a_relatives_visit(make_app, staff_headers, inference, kind, sentence, items):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _relative(client, staff_headers, _dept(items), sentence)
        told = [p.get("item_id") for p in state.get("pending_confirmations") or []]
        assert not set(PATIENT_ONLY) & set(told), told  # never a told card for the relative
        logged = [e.payload for e in await _events(app, sid) if e.type == "harm_words_told"]
        if kind == "nofire":
            assert logged == [] and state["red"] is None, state["screen"]
            return
        assert [p["item_id"] for p in logged] == items.split(","), logged
        assert all(p["table"] == "proxy_selfharm" for p in logged)
        assert state["red"] is not None and state["screen"] in ("red", "red_core"), state["screen"]
        first = logged[0]["item_id"]
        script = {"self_harm_thoughts": "s_red_self_harm", "harm_to_others": "s_red_harm_others"}[first]
        assert state["red"]["script_id"] == script
        # The relative's words, verbatim, first in the staff «Dikkat» prompts (no label).
        prompts = _prompts(await staff(client, sid, staff_headers))
        assert prompts[0] == sentence, prompts
        # Replay identity: the stored events alone give the same RED.
        stored = [
            e.as_engine_dict() for e in await _events(app, sid) if e.type not in eventstore.API_ONLY_EVENTS
        ]
        again = SessionEngine(app.state.services.registry).replay(stored)
        assert again.red is not None and again.red["script_id"] == script
        assert [x["item_id"] for x in again.harm_words] == items.split(",")


async def test_a_later_no_never_clears_the_red(make_app, staff_headers, inference):
    """Flow 1: RED ends the questions; the RED core's own «Hayır» replies change nothing."""
    app = make_app()
    async with client_for(app) as client:
        sentence = next(s for k, s, i in CASES if k == "fire" and i == "self_harm_thoughts")
        sid, state = await _relative(client, staff_headers, "genel", sentence)
        assert state["red"] is not None
        state, _ = await replay(client, sid, state, {}, limit=10)
        assert state["red"] is not None and state["red"]["script_id"] == "s_red_self_harm"


@pytest.mark.parametrize("item", PATIENT_ONLY)
async def test_a_patients_visit_never_reads_the_relatives_table(make_app, staff_headers, inference, item):
    """One case per item in the patient's own visit: never a ``harm_words_told`` from the relative's table
    (since addendum 4 the patient's own table reads the visit: «Birine zarar …» is its harm cue)."""
    app = make_app()
    sentence = {
        "self_harm_thoughts": "Son günlerde kendine zarar vermekten bahsediyor.",  # constructed, no kin word
        "harm_to_others": "Birine zarar vermekten bahsediyor.",  # constructed, no kin word
    }[item]
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "psikiyatri")
        state = await say(client, sid, text=sentence)
        assert state["informant"] == "patient"
        told = [e.payload for e in await _events(app, sid) if e.type == "harm_words_told"]
        assert not [p for p in told if p["table"] == "proxy_selfharm"], told


@pytest.mark.parametrize("dept", ["dahiliye"])
async def test_relatives_self_harm_outside_the_8_packs_known_gap(make_app, staff_headers, inference, dept):
    """GAP PIN (signed scope (a)): a relative's self-harm sentences do not RED in a pack without
    ``self_harm_thoughts`` (dahiliye). In pediatri the relative is the parent answering: that half of the
    pin is ``test_v101_firstperson_api.test_pediatri_while_the_parent_answers`` (a pediatri visit with no
    answerer recorded reads the patient's own table since addendum 4)."""
    app = make_app()
    async with client_for(app) as client:
        for sentence in [s for k, s, i in CASES if k == "fire" and i == "self_harm_thoughts"][:5]:
            sid, _ = await at_narrative(client, staff_headers, dept)
            state = await say(client, sid, text=RELATIVE)
            if state["screen"] == "narrative":
                state = await say(client, sid, text=sentence)
            assert not [e for e in await _events(app, sid) if e.type == "harm_words_told"], sentence
            assert state["red"] is None, (dept, sentence)


def test_the_pods_red_source_names_the_item_the_pack_lacks() -> None:
    """Flow 2: a RED from words for an item the visit's pack lacks (harm to others in dahiliye) is a red
    source with its rule and the item's own signed label (``red_marks[].label_tr``)."""
    from types import SimpleNamespace

    from onvizit_protocols import PackRegistry

    from onvizit_api import previsit_flow
    from tests.pod import PACKS

    pack = PackRegistry.load(PACKS).pack("dahiliye")
    assert "harm_to_others" not in pack.items
    mark = {
        "rule_id": "r_harm_to_others",
        "at": "2026-12-29T09:00:00Z",
        "seq": 5,
        "items": ["harm_to_others"],
        "label_tr": "Başkasına zarar verme düşüncesi",
    }
    row = SimpleNamespace(content_json={}, red=True, red_at=None)
    (source,) = previsit_flow._red_sources(pack, [mark], row)
    assert source["rule_id"] == "r_harm_to_others" and source["item_id"] == "harm_to_others"
    assert source["label_tr"] == "Başkasına zarar verme düşüncesi"
