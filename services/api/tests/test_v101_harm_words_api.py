"""C-FLOW v1.0.1 relative's self-harm and harm-to-others words through the API (``harm_view``), with the
real engine, content/packs and the signed table ``content/decision/harm_words/proxy_selfharm.yaml``: every
case of the signed draft (with owner ruling (B), 2026-12-29: 3 cases changed, 3 added) in a relative's visit,
in genel (psikiyatri for harm to others only); ruling (B)'s self-harm RED in a pack without the item. The
table and the engine are pinned in ``packages/protocols/tests/test_v101_harm_words.py``."""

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
#: (kind, sentence, items); a fourth column, when there, notes a case changed by owner ruling (B).
CASES = [
    line.split("\t")[:3]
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
async def test_every_case_in_a_relatives_visit(make_app, staff_headers, inference, kind, sentence, items):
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


# Owner ruling (B), 2026-12-29 ("Self-harm label everywhere"): this was the GAP PIN of the signed scope
# (a), ``test_relatives_self_harm_outside_the_8_packs_known_gap``: a relative's self-harm sentences did NOT
# RED in a pack without ``self_harm_thoughts`` (dahiliye). Ruling (B) flips it: RED with the self-harm label.
@pytest.mark.parametrize("dept", ["dahiliye"])
async def test_relatives_self_harm_outside_the_8_packs_is_red_with_the_self_harm_label(
    make_app, staff_headers, inference, dept
):
    """A relative's self-harm sentences in a pack without ``self_harm_thoughts`` (dahiliye): the signed
    self-harm RED (rule, script, label), the words first in «Dikkat», no told card. In pediatri the relative
    is the parent answering: ``test_v101_firstperson_api.test_pediatri_while_the_parent_answers``."""
    app = make_app()
    async with client_for(app) as client:
        for sentence in [s for k, s, i in CASES if k == "fire" and i == "self_harm_thoughts"][:5]:
            sid, state = await _relative(client, staff_headers, dept, sentence)
            told = [e.payload for e in await _events(app, sid) if e.type == "harm_words_told"]
            assert [(p["item_id"], p["table"]) for p in told] == [("self_harm_thoughts", "proxy_selfharm")]
            assert state["red"] is not None and state["red"]["script_id"] == "s_red_self_harm", sentence
            assert not set(PATIENT_ONLY) & {
                p.get("item_id") for p in state.get("pending_confirmations") or []
            }
            assert _prompts(await staff(client, sid, staff_headers))[0] == sentence
            stored = [
                e.as_engine_dict()
                for e in await _events(app, sid)
                if e.type not in eventstore.API_ONLY_EVENTS
            ]
            again = SessionEngine(app.state.services.registry).replay(stored)
            assert again.triage["rules_fired"][0] == "r_self_harm_thoughts"
            label = app.state.services.registry.pack("genel").items["self_harm_thoughts"].label_tr
            assert [x["label_tr"] for x in again.harm_words] == [label]


#: Owner ruling (B)'s gate sentences and what each tells (the relative's table).
RULING_B = [
    ("Kendini öldürmek istiyor.", ["self_harm_thoughts"]),
    ("Kendini öldürmek istiyor, bizi de öldüreceğim diyor.", ["self_harm_thoughts", "harm_to_others"]),
    ("Onu kendim öldüreceğim diyor.", ["harm_to_others"]),
]


@pytest.mark.parametrize("dept", ["dahiliye", "genel", "psikiyatri"])
@pytest.mark.parametrize(("sentence", "items"), RULING_B)
async def test_ruling_b_gate_pins_in_a_relatives_visit(
    make_app, staff_headers, inference, dept, sentence, items
):
    """Owner ruling (B), 2026-12-29: «Kendini öldürmek istiyor» is the self-harm RED alone (no harm to
    others: the «kendini» guard); with «bizi de öldüreceğim» both; «Onu kendim öldüreceğim» harm to others.
    The relative's words first in «Dikkat». Pediatri (the parent answering):
    ``test_v101_firstperson_api.test_pediatri_while_the_parent_answers``."""
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _relative(client, staff_headers, dept, sentence)
        told = [e.payload for e in await _events(app, sid) if e.type == "harm_words_told"]
        assert [p["item_id"] for p in told] == items and {p["table"] for p in told} == {"proxy_selfharm"}
        script = {"self_harm_thoughts": "s_red_self_harm", "harm_to_others": "s_red_harm_others"}[items[0]]
        assert state["red"] is not None and state["red"]["script_id"] == script
        assert _prompts(await staff(client, sid, staff_headers))[0] == sentence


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


@pytest.mark.parametrize(
    ("first", "wrong", "sentence", "table"),
    [
        ("Başım ağrıyor.", "proxy", "Kendini öldürmek istiyor.", "proxy_selfharm"),
        (RELATIVE, "patient", "Kendimi öldürmek istiyorum.", "firstperson_selfharm"),
    ],
)
async def test_a_reader_disagreement_never_loses_the_red(
    make_app, staff_headers, inference, first, wrong, sentence, table
):
    """Verifier finding (addendum 6): when the booth reads the words with the other table than the engine
    expects for who holds the device, the logged ``harm_words_told`` used to be rejected (a 409: the turn
    rolled back and the RED was lost). Now it is latched all the same, marked ``informant_mismatch``."""
    from onvizit_api import harm_view
    from onvizit_api.booth_service import BoothService

    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text=first)
        assert state["informant"] == ("proxy" if wrong == "patient" else "patient")
        svc = BoothService(app.state.services)
        async with app.state.services.sessionmaker() as db, db.begin():
            loaded = await svc.load_open(db, uuid.UUID(sid))
            assert harm_view.informant_of(loaded.state) != wrong
            logged = await harm_view.check(svc, db, loaded, sentence, None, wrong)  # no 409
        assert logged == ["self_harm_thoughts"]
        stored = [e for e in await _events(app, sid) if e.type == "harm_words_told"]
        assert [(e.payload["item_id"], e.payload["table"]) for e in stored] == [("self_harm_thoughts", table)]
        events = [
            e.as_engine_dict() for e in await _events(app, sid) if e.type not in eventstore.API_ONLY_EVENTS
        ]
        again = SessionEngine(app.state.services.registry).replay(events)
        assert again.red is not None and again.red["script_id"] == "s_red_self_harm"
        assert [x.get("informant_mismatch") for x in again.harm_words] == [True]
        assert _prompts(await staff(client, sid, staff_headers))[0] == sentence


@pytest.mark.parametrize(
    ("dept", "sentence", "item", "script", "source"),
    [
        ("dahiliye", "Kendimi öldürmek istiyorum.", "self_harm_thoughts", "s_red_self_harm", "genel"),
        ("dahiliye", "Onu öldüreceğim.", "harm_to_others", "s_red_harm_others", "psikiyatri"),
        ("psikiyatri", "Kendimi öldürmek istiyorum.", "self_harm_thoughts", "s_red_self_harm", "genel"),
    ],
)
async def test_a_pack_lookup_failure_never_drops_a_matched_red(
    make_app, staff_headers, inference, monkeypatch, dept, sentence, item, script, source
):
    """Addendum 8: if the booth cannot read the pack's items, the words are still read (every row as if the
    pack carried its item, the stricter reading) and the RED latches with the item's signed label and script;
    the turn never fails."""
    from onvizit_api import harm_view

    def unreadable(_pack: Any) -> frozenset[str]:
        raise RuntimeError("pack unreadable")

    monkeypatch.setattr(harm_view.pack_access, "item_ids", unreadable)
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text=sentence)
        assert state["red"] is not None and state["red"]["script_id"] == script
        told = [e.payload for e in await _events(app, sid) if e.type == "harm_words_told"]
        assert [(p["item_id"], p["table"]) for p in told] == [(item, "firstperson_selfharm")]
        stored = [
            e.as_engine_dict() for e in await _events(app, sid) if e.type not in eventstore.API_ONLY_EVENTS
        ]
        again = SessionEngine(app.state.services.registry).replay(stored)
        label = app.state.services.registry.pack(source).items[item].label_tr
        assert [x["label_tr"] for x in again.harm_words] == [label]
        assert _prompts(await staff(client, sid, staff_headers))[0] == sentence


def test_the_pack_items_are_read_from_a_compiled_or_a_mapping_pack(make_app) -> None:
    """Addendum 8: ``harm_view.pack_items`` reads a compiled pack (``.items``) and a mapping pack
    (``["items"]`` as a dict or a list), the shape the API's registry double serves."""
    from types import SimpleNamespace

    from onvizit_api import harm_view

    app = make_app()
    real = app.state.services.registry
    loaded_tables = harm_view.tables(app.state.services.settings.packs_dir)
    shapes = {
        "compiled": real.pack("dahiliye"),
        "dict": {"items": {"chest_pain_present": {"label_tr": "x"}, "fever": {}}},
        "list": {"items": [{"id": "chest_pain_present"}, {"id": "fever"}]},
    }
    for name, pack in shapes.items():
        svc = SimpleNamespace(s=SimpleNamespace(registry=SimpleNamespace(pack=lambda _d, p=pack: p)))
        got = harm_view.pack_items(svc, "dahiliye", loaded_tables)  # type: ignore[arg-type]
        want = set(real.pack("dahiliye").items) if name == "compiled" else {"chest_pain_present", "fever"}
        assert got == want, name
