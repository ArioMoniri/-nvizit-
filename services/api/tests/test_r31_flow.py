"""The open simulation findings of ``docs/handoff/sim-review-r30.md`` (c) fixed in code (rules only, the real
engine and content/packs), replayed with the personas' own words:

- R7 (sim review r28, P34): "aşıları tam" to "Çocuğunuzun yaşına göre yapılması gereken aşıları tam mı?" is
  read as the signed "Evet, tam" for the parent's check (it was unread three times, then "Bilmiyorum"); a
  vaccine said missing is "Eksik aşısı var"; a negated reply stays unread. Only a reply no earlier rule read.
- N17 (sim review r27, P16): "biraz halsiz ama oynuyor" to the drowsy and floppy red flag is a "no" for the
  parent's check (it was unread three times, then ``unknown``); a child said to be very sleepy, hard to wake
  or floppy is never read so.
- M5 (sim review r25, P7, P8, P11): a bare "yok" to the RED core's open closing question is left out of the
  staff RED text ("Hastanın eklediği: “yok”" told the staff on the way nothing); a real addition stays
  word for word.

D1 (premise loops) is covered by ``test_r27_flow.py`` (``test_d1_*``) and ``packages/protocols/tests/
test_r25_reader.py``; M3 (one return line after the off-topic redirect) by the booth's
``tests/unit/dialogue.test.tsx``.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import confirm, confirm_all
from tests.test_r24_flow import P3, R3
from tests.test_r29_flow import _story

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def _at(client, staff_headers, dept: str, turns: list[str], item: str) -> tuple[str, dict[str, Any]]:
    """The session with ``item`` the question on screen, every earlier question answered safely."""
    sid, state = await _story(client, staff_headers, dept, turns)
    if state["screen"] == "confirm":
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        state = r.json()
    state, asked = await replay(client, sid, state, {}, stop=item, limit=80)
    assert (state.get("question") or {}).get("item_id") == item, asked
    return sid, state


def _read(body: dict[str, Any]) -> list[tuple[Any, Any]]:
    return [(c.get("code") or c.get("value"), c.get("confidence")) for c in body.get("candidates") or []]


# ------------------------------------------------------------------ R7, the vaccines in the parent's words

CHILD_BELLY = ["kızımın karnı ağrıyor, bir kere kustu"]


@pytest.mark.parametrize(
    ("said", "read"),
    [
        ("aşıları tam", [("tam", "needs_check")]),
        ("tam, hepsi yapıldı", [("tam", "needs_check")]),
        ("evet hepsi yapıldı", [("tam", "needs_check")]),
        ("bir aşısı eksik", [("eksik", "needs_check")]),
        ("eksikleri var", [("eksik", "needs_check")]),
        ("tam değil", []),
        # Read by the earlier rules, unchanged: the patient's "Bilmiyorum", the signed option named.
        ("tam mı bilmiyorum", [("bilmiyorum", "confident")]),
        ("bazıları tam bazıları eksik", [("eksik", "needs_check")]),
    ],
)
async def test_r7_the_vaccines_said_complete_or_missing_are_read_for_the_check(
    make_app, staff_headers, inference, said, read
):
    async with client_for(make_app()) as client:
        sid, _ = await _at(client, staff_headers, "pediatri", CHILD_BELLY, "child_vaccines")
        assert _read(await interpret(client, sid, "child_vaccines", said)) == read


async def test_r7_p34_aşıları_tam_is_asked_once_and_recorded_as_the_signed_option(
    make_app, staff_headers, inference
):
    async with client_for(make_app()) as client:
        sid, state = await _at(client, staff_headers, "pediatri", CHILD_BELLY, "child_vaccines")
        state, asked = await replay(client, sid, state, {"child_vaccines": "aşıları tam"}, limit=80)
        assert asked.count("child_vaccines") == 1, asked
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        rows = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        assert rows["child_vaccines"]["value_tr"] == "Evet, tam", rows["child_vaccines"]


# ------------------------------------------------------------------ N17, a drowsy child said to be playing

CHILD_FEVER = ["oğlumun iki gündür ateşi var"]


@pytest.mark.parametrize(
    ("said", "read"),
    [
        ("biraz halsiz ama oynuyor", [("no", "needs_check")]),
        ("halsiz ama yine de oynuyor", [("no", "needs_check")]),
        ("biraz halsiz fakat oyun oynayabiliyor", [("no", "needs_check")]),
        ("çok halsiz ama oynuyor arada", []),
        # A drowsy word the earlier rules read stays a checked yes (the safe side), as before.
        ("biraz uykulu fakat oyun oynayabiliyor", [("yes", "needs_check")]),
        ("uyuyor ama uyandırınca oynuyor", [("yes", "needs_check")]),
        ("biraz halsiz", []),
    ],
)
async def test_n17_a_child_said_to_be_playing_is_a_checked_no_never_when_drowsy_words_are_strong(
    make_app, staff_headers, inference, said, read
):
    async with client_for(make_app()) as client:
        sid, _ = await _at(client, staff_headers, "pediatri", CHILD_FEVER, "child_lethargy")
        assert _read(await interpret(client, sid, "child_lethargy", said)) == read


# ------------------------------------------------------------------ M5, a bare "yok" to the closing question


async def _closing(make_app, staff_headers, said: str) -> str:
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", P3)
        state, asked = await replay(client, sid, state, {**R3, "red_core_anything_else": said}, limit=40)
        assert asked[-1] == "red_core_anything_else" and state["red"] is not None, asked
        return str(state["red"]["staff_text_tr"])


@pytest.mark.parametrize("said", ["yok", "hayır", "yok yok", "Yok."])
async def test_m5_a_bare_no_to_the_closing_question_is_not_in_the_staff_red_text(
    make_app, staff_headers, inference, said
):
    text = await _closing(make_app, staff_headers, said)
    assert "Hastanın eklediği" not in text, text
    assert text.startswith("Kurtarıcı sprey kullanımı (haftada)"), text


async def test_m5_an_addition_stays_word_for_word(make_app, staff_headers, inference):
    text = await _closing(make_app, staff_headers, "yok başka, sadece göğsüm sıkışıyor")
    assert "Hastanın eklediği: “yok başka, sadece göğsüm sıkışıyor”" in text, text
