"""Simulation round 17 (rules only) over the API: end-check edits and the other-allergies reply. Each case
replays a quoted reply or edit of the round-17 transcripts.

- M1: "Merdiven çıkarken ya da inerken, yürürken" adds the stairs option ("çıkarken" is no removal); an
  edit that maps to the codes the fact already held ("Sızlama, bazen zonklama") keeps the words as the
  note and is ``noted``, never "applied" with nothing changed.
- m1: "yok başka yok" to "Başka alerjiniz var mı?" is stored as "Yok", never as an allergy's name; an
  allergen already listed ("pisik" for cat) is not added again, "dedim ya" never reaches the list.
"""

from __future__ import annotations

import pytest

from onvizit_api.booth_service import BoothService
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import reply, to_question
from tests.test_confirm_redflag import summary_items
from tests.test_r15_records import _reader, _spec, _terms
from tests.test_signoff_r15_api import _finish, _until

make_app = redflag.make_app

# ------------------------------------------------------------------ M1 (unit, no database)


def test_m1_the_stairs_edit_adds_the_stairs_option() -> None:
    spec = _spec("ortopedi", "aggravating_activity")
    reading = _reader().read_edit(None, spec, ["yurume"], "Merdiven çıkarken ya da inerken, yürürken")  # type: ignore[arg-type]
    assert sorted(reading.value) == ["merdiven", "yurume"], reading


def test_m1_an_edit_mapping_to_the_same_codes_is_noted() -> None:
    spec = _spec("ortopedi", "pain_qualities")
    reader = _reader()
    # The pack's own terms, with the signed aliases ("sızlama" was an alias of Diğer, sign-off item 22;
    # pack revision 16 item 6: it is the option Sızlayıcı now, so the same codes are Sızlayıcı and
    # Zonklayıcı).
    reader.reader_terms = lambda loaded, spec, question=None: _terms("ortopedi", "pain_qualities")  # type: ignore[method-assign]
    reading = reader.read_edit(None, spec, ["sizlayici", "zonklayici"], "Sızlama, bazen zonklama")  # type: ignore[arg-type]
    assert sorted(reading.value) == ["sizlayici", "zonklayici"] and reading.noted, reading


# ------------------------------------------------------------------ m1


@pytest.mark.parametrize("text", ["yok baska yok", "hayır, başka yok"])
def test_m1_no_other_allergy_is_stored_as_yok(text: str) -> None:
    assert BoothService.list_text("allergy_more", text) == "Yok"


def test_m1_said_words_never_stay_in_the_other_allergies_answer() -> None:
    assert "dedim" not in BoothService.list_text("allergy_more", "pisik ve toz dedim ya, başka yok")


@pytest.mark.integration
async def test_m1_an_allergen_already_listed_is_not_added_again(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        state = await reply(client, sid, "allergy_list", "kedi tüyü ve toz", "kedi tüyü ve toz", "r1")
        state = await _until(client, sid, state, "allergy_more", "r")
        text = "pisik ve toz dedim ya, başka yok"
        state = await reply(client, sid, "allergy_more", text, text, "r2")
        await _finish(client, sid, state, "s")
        items = await summary_items(client, sid)
        shown = str(items["allergy_list"]["value_tr"]).casefold()
        assert "pisik" not in shown and "dedim" not in shown and "başka yok" not in shown, shown
        assert "dedim" not in str(items["allergy_more"]["value_tr"]), items["allergy_more"]


@pytest.mark.integration
async def test_m1_yok_baska_yok_names_no_allergy(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await to_question(client, staff_headers, inference, "allergy_list")
        state = await reply(client, sid, "allergy_list", "penisilin", "penisilin", "t1")
        state = await _until(client, sid, state, "allergy_more", "t")
        state = await reply(client, sid, "allergy_more", "yok baska yok", "yok baska yok", "t2")
        await _finish(client, sid, state, "u")
        items = await summary_items(client, sid)
        assert "başka" not in str(items["allergy_list"]["value_tr"]).casefold()
        more = items.get("allergy_more")
        assert more is None or "başka" not in str(more.get("value_tr")).casefold(), more
