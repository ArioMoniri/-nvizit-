"""Simulation round 15 (rules only) over the API: end-check edits, stored lists, the complaint and the
read-back. Each case replays a quoted reply or edit of the round-15 transcripts.

- M2: a severity edit in words ("şu an 3, gece 7-8", "simdi yok, merdivende olunca 6-7") is read (the
  number for now, the night's numbers kept as a note and the peak), never a dead end and never "noted"
  without a note; "haftalardır değil, 5 gündür var" on "Haftalar içinde artan baş ağrısı" needs
  clarification; "Babam şeker hastası" on "Ailede hastalık" is diabetes only, the relative kept as a note.
- M3: the told and answered medicine list shows "Beloc (tansiyon hapı), Ator" in the end check and the
  summary, the filler left out; the stored words stay the evidence.
- M4: the complaint to check never carries "bırakamadım" nor ".,".
- m6: the patient's read-back keeps the complaint when its medicine sentence reads the row.
"""

from __future__ import annotations

from typing import Any

import pytest
from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, item_terms

from onvizit_api.booth_service import BoothService, item_terms_of
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import PACKS, at_narrative, say
from tests.test_r12_told import answer_rest, staff_rows
from tests.test_r14_facts import _finish

_REPO = PackRegistry.load(PACKS)
make_app = redflag.make_app


def _spec(dept: str, item_id: str) -> dict[str, Any]:
    it = _REPO.pack(dept).items[item_id]
    return {
        "item_id": item_id,
        "kind": it.kind,
        "label_tr": it.label_tr,
        "text_tr": it.text_tr,
        "min": it.min,
        "max": it.max,
        "options": [{"code": o.code, "text_tr": o.text_tr} for o in it.options],
    }


def _terms(dept: str, item_id: str) -> ItemTerms:
    return item_terms(_REPO.pack(dept), item_id)


def _reader() -> BoothService:
    """``read_edit`` without a database: the pack's own terms, no lexicon."""
    svc = object.__new__(BoothService)
    svc.lexicons = None
    svc.reader_terms = lambda loaded, spec, question=None: item_terms_of(spec)  # type: ignore[method-assign]
    return svc


# ------------------------------------------------------------------ M2 (unit, no database)


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("şu an 3, gece 7-8", 3),
        ("simdi yok, merdivende olunca 6-7", 0),
        ("su an 3 ama gece olunca 7 8 oluyo", 3),
    ],
)
def test_m2_a_severity_edit_in_words_is_read_with_a_note(text: str, value: int) -> None:
    spec = _spec("genel", "severity")
    reading = _reader().read_edit(None, spec, 3, text)  # type: ignore[arg-type]
    assert reading.value == value and reading.noted, reading


def test_m2_a_bare_number_edit_keeps_no_note() -> None:
    spec = _spec("genel", "severity")
    reading = _reader().read_edit(None, spec, 0, "7")  # type: ignore[arg-type]
    assert reading.value == 7 and not reading.noted


def test_m2_the_premise_denied_edit_needs_clarification() -> None:
    spec = _spec("noroloji", "ha_progressive")
    text = "haftalardir degil, 5 gundur var, son gunlerde biraz artti gibi"
    assert _reader().read_edit(None, spec, "yes", text).value is None  # type: ignore[arg-type]


def test_m2_babam_seker_hastasi_on_the_family_item() -> None:
    spec = _spec("endokrinoloji", "family_history")
    reading = _reader().read_edit(None, spec, None, "Babam şeker hastası")  # type: ignore[arg-type]
    assert reading.value == ["diabetes"] and reading.noted, reading


# ------------------------------------------------------------------ integration


P1_STORY = (
    "merhaba. bogrum sıkıştırıyi merdiven cikarken, aylardir boyle. duruyrum geciyi",
    "sigara iciyrum kirk senedir, birakamadum. tansiyonum da var, tansiyon hapi iciyrum ama adini bilmeyrum",
    "bi de nefesum daraliyi yokusta. kolestrol ilaci da iciyrum ator",
)
P1_LIST = (
    "dedim ya tansiyon hapi bi de ator. dur aklima geldi tansiyon hapinin adi belok, sabahlari bi tane "
    "iciyrum ufak beyaz hap, kalp doktoru verdi"
)


async def _p1(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
    for text in P1_STORY[:-1]:
        await say(client, sid, text=text)
    state = await say(client, sid, text=P1_STORY[-1], done=True)
    return sid, state


@pytest.mark.integration
async def test_m4_the_complaint_to_check_has_no_history_fragment(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p1(client, staff_headers)
        state = await answer_rest(client, sid, state, {"medicine_list": (P1_LIST, P1_LIST)})
        complaint = [
            f["value_tr"] for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"
        ]
        assert complaint, state["pending_confirmations"]
        assert "birakamadum" not in complaint[0].lower() and ".," not in complaint[0], complaint


@pytest.mark.integration
async def test_m3_the_medicine_list_shows_entries_and_the_readback_keeps_the_complaint(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p1(client, staff_headers)
        state = await answer_rest(client, sid, state, {"medicine_list": (P1_LIST, P1_LIST)})
        state = await _finish(client, sid, state)
        summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
        rows = staff_rows(summary)
        shown = str(rows["medicine_list"]["value_tr"])
        # Sim review r16 M6: Beloc's own words are inside its entry.
        assert shown.startswith("Beloc (tansiyon hapı; ") and shown.endswith(", Ator"), shown
        for filler in ("dedim", "aklıma geldi"):
            assert filler not in shown, shown
        readback = summary["readback_text_tr"]
        # m6: the read-back is the brief (the complaint first), not only the onset and the medicines
        assert "Beloc" in readback and not readback.startswith("Başlangıç"), readback
