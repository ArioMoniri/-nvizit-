"""Pack revision 15 (2026-12-14, docs/review/clinical-signoff-r15-2026-12-14.md) through the API: the
staff-only markers a medicine or allergy list answer sets (items 1 and 4), the "Başka alerjiniz var mı?"
reply that adds to the allergy list (item 13), the onset context on the RED handoff (item 19) and the
signed premise note, on by default (item 32). Real engine and content/packs; synthetic replies only."""

from __future__ import annotations

from typing import Any

import onvizit_protocols as protocols
import pytest

from onvizit_api.config import Settings
from onvizit_api.engine_adapter import catalogue
from onvizit_api.staff_view import ONSET_FOR_TR, PREMISE_NOTE_TR, onset_for
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import OPEN, answer_in_any_order, reply, start_visit, to_question
from tests.test_confirm_redflag import confirm, confirm_all, safe_value, summary_items

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def _step(client, sid: str, state: dict[str, Any], tag: str, n: int) -> dict[str, Any]:
    """One safe step: confirm what is pending, else answer the question on screen safely."""
    if state["screen"] == "confirm":
        r = await confirm(client, sid, confirm_all(state))
    else:
        q = state["question"]
        value = OPEN.get(q["item_id"], safe_value(q))
        body = {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"{tag}{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _until(client, sid: str, state: dict[str, Any], target: str, tag: str) -> dict[str, Any]:
    n = 0
    while not (state["screen"] == "question" and state["question"]["item_id"] == target):
        n += 1
        assert n < 90 and state["screen"] in ("question", "confirm"), state["screen"]
        state = await _step(client, sid, state, tag, n)
    return state


async def _finish(client, sid: str, state: dict[str, Any], tag: str) -> tuple[list[str], dict[str, Any]]:
    """Answer safely to the end; the items asked, in order."""
    asked: list[str] = []
    n = 0
    while state["screen"] in ("question", "confirm"):
        n += 1
        assert n < 90
        if state["screen"] == "question":
            asked.append(state["question"]["item_id"])
        state = await _step(client, sid, state, tag, n)
    return asked, state


# --------------------------------------------------------------------------- items 1 and 4: markers


def test_the_catalogue_carries_the_new_derived_fields() -> None:
    registry = protocols.PackRegistry.load(redflag.PACKS)
    rows = {c["item_id"]: c for c in catalogue(registry, "dahiliye", [])}
    clash = rows["allergy_group_clash"]
    assert clash["derived_from"] == "medicine_list" and clash["derived_also_from"] == ["allergy_list"]
    assert clash["staff_only"] is True
    assert rows["on_blood_thinner"]["staff_only"] is True
    assert "derived_also_from" not in rows["severe_bleeding"]


async def test_a_blood_thinner_opens_the_bleeding_question(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        state = await reply(client, sid, "medicine_list", "Coumadin", "Coumadin kullanıyorum", "b1")
        asked, _ = await _finish(client, sid, state, "b")
        assert "severe_bleeding" in asked
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "medicine_list")
        state = await reply(client, sid, "medicine_list", "Parol", "Parol kullanıyorum", "c1")
        asked, _ = await _finish(client, sid, state, "c")
        assert "severe_bleeding" not in asked


async def test_an_allergy_group_clash_asks_the_current_reaction(make_app, staff_headers, inference):
    """Issue #424: the medicine and allergy lists are answered in whichever order the booth asks them (the
    rules ask the allergy list first); once both are told, the clash asks the current reaction."""
    async with client_for(make_app()) as client:
        sid, state = await start_visit(client, staff_headers, inference)
        said = {
            "medicine_list": ("Largopen", "Largopen kullanıyorum"),
            "allergy_list": ("penisilin", "penisilin alerjim var"),
        }
        state, done = await answer_in_any_order(client, sid, state, said, "a")
        assert done == set(said), done  # both lists were asked
        asked, _ = await _finish(client, sid, state, "d")
        assert {"allergy_hives", "sudden_face_swelling", "breathless_at_rest"} <= set(asked), asked


# --------------------------------------------------------------------------- item 13


async def test_another_allergy_is_added_to_the_list(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        state = await reply(client, sid, "allergy_list", "penisilin", "penisilin", "e1")
        state = await _until(client, sid, state, "allergy_more", "e")
        assert state["question"]["text_tr"] == "Başka alerjiniz var mı? Varsa adını söyleyebilirsiniz."
        state = await reply(client, sid, "allergy_more", "fıstık", "fıstık", "e2")
        await _finish(client, sid, state, "f")
        items = await summary_items(client, sid)
        shown = str(items["allergy_list"]["value_tr"]).casefold()
        assert "penisilin" in shown and "fıstık" in shown


# --------------------------------------------------------------------------- items 19 and 32


def _summary(onset_status: str = "answered") -> dict[str, Any]:
    return {
        "sections": [
            {
                "section_id": "complaint",
                "items": [
                    {
                        "item_id": "dizziness",
                        "label_tr": "Baş dönmesi",
                        "value_tr": "Evet",
                        "status": "answered",
                    },
                    {
                        "item_id": "sudden_one_side_weakness",
                        "label_tr": "Ani tek taraflı güçsüzlük",
                        "value_tr": "Evet",
                        "status": "answered",
                    },
                ],
            },
            {
                "section_id": "onset",
                "items": [
                    {
                        "item_id": "onset",
                        "label_tr": "Başlangıç",
                        "value_tr": "Birkaç gün önce",
                        "status": onset_status,
                    }
                ],
            },
        ]
    }


def test_the_red_handoff_says_which_complaint_the_onset_is_for() -> None:
    trigger = {"rule_id": "r_sudden_weakness", "items": [{"item_id": "sudden_one_side_weakness"}]}
    got = onset_for(_summary(), trigger, "RED")
    assert got is not None and got["context_tr"] == "(baş dönmesi için)"
    assert ONSET_FOR_TR == "({complaint} için)"
    assert onset_for(_summary(), trigger, "YELLOW") is None
    assert onset_for(_summary("not_asked"), trigger, "RED") is None


def test_the_premise_note_is_signed_and_on_by_default() -> None:
    assert PREMISE_NOTE_TR == "(hasta {what} olmadığını belirtti)"
    assert Settings.model_fields["premise_note"].default is True
    assert Settings.model_fields["site_ask"].default is False  # item 34: wording signed, switch off
