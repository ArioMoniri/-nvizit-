"""Pack revision 22, the independent review of the build (2026-12-19), through the API with the real engine
and content/packs: the check of a told "no" is read as that "no" only when the booth showed it (SC8), and the
story readings the reviewer found wrong tell nothing (P1, SC2, P2, SC4). Sentences are the reviewer's own;
see ``packages/protocols/tests/test_signoff_r22_review.py`` for the reader. On the pod a story alert only
orders the question first (decision 1)."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import replay
from tests.test_confirm_redflag import at_narrative, say
from tests.test_decision_gate import events
from tests.test_r23_flow import _story

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def interpret_shown(client, sid: str, item_id: str, text: str, shown: bool = True) -> dict[str, Any]:
    """The booth's interpret call for a reply to the question as shown (``check_shown``)."""
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text, "check_shown": shown}
    )
    assert r.status_code == 200, r.text
    return r.json()


def _codes(read: dict[str, Any]) -> list[Any]:
    return [c.get("code") for c in read.get("candidates") or []]


async def _at_told_no_fever(client, staff_headers) -> tuple[str, dict[str, Any]]:
    # Pack revision 33 (owner decision 160, on-site round 4): uroloji's `r_uro_fever_colic` reads the fever
    # and `t_uro_fever` opens red flags, so there the fever guards a red flag and a told "no" is its own
    # question (test_sc8_uroloji_fever_guards_a_red_flag_since_revision_33). SC8's calm check is read
    # where the fever guards none: enfeksiyon_hastaliklari.
    sid, state = await _story(
        client, staff_headers, "enfeksiyon_hastaliklari", ["üç gündür halsizim, ateşim yok"]
    )
    state, _ = await replay(client, sid, state, {}, stop="fever_present", limit=25)
    q = state["question"]
    assert q["item_id"] == "fever_present" and q["confirm_tr"] == "Anlattığınıza göre ateş yok, doğru mu?", q
    return sid, state


@pytest.mark.parametrize("text", ["evet", "he", "evet evet", "aynen öyle", "evet ateş", "he ateşim"])
async def test_sc8_without_the_check_shown_a_yes_word_is_a_yes(make_app, staff_headers, inference, text):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await _at_told_no_fever(client, staff_headers)
        read = await interpret_shown(client, sid, "fever_present", text, shown=False)
        assert _codes(read) == ["yes"] and not read["told_confirmed"], read


@pytest.mark.parametrize("text", ["evet ateş", "he ateşim"])
async def test_sc8_the_item_named_without_a_negation_is_a_yes(make_app, staff_headers, inference, text):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await _at_told_no_fever(client, staff_headers)
        read = await interpret_shown(client, sid, "fever_present", text)
        assert _codes(read) == ["yes"] and not read["told_confirmed"], read


async def test_sc8_with_the_check_shown_only_a_plain_confirmation_is_unchecked(
    make_app, staff_headers, inference
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await _at_told_no_fever(client, staff_headers)
        read = await interpret_shown(client, sid, "fever_present", "evet")
        assert _codes(read) == ["no"] and read["told_confirmed"], read
        for text in ("he", "hee", "tmm"):  # dialect and short forms: read back
            read = await interpret_shown(client, sid, "fever_present", text)
            assert _codes(read) == ["no"] and not read["told_confirmed"], (text, read)
            assert read["candidates"][0]["confidence"] == "needs_check", (text, read)


async def test_sc8_uroloji_fever_guards_a_red_flag_since_revision_33(make_app, staff_headers, inference):
    """Pack revision 33 (owner decision 160): uroloji's fever is read by the RED rule `r_uro_fever_colic` and
    opens the uro_fever red flags, so, as dahiliye's (SC2), a told "no" is never put as the calm check."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "uroloji", ["sol böğrümde çok ağrı var, ateşim yok"])
        state, _ = await replay(client, sid, state, {}, stop="fever_present", limit=25)
        q = state["question"]
        assert q["item_id"] == "fever_present", q
        assert not q.get("confirm_tr"), q
        for text in ("he", "evet evet", "aynen öyle"):
            read = await interpret_shown(client, sid, "fever_present", text, shown=False)
            assert _codes(read) == ["yes"] and not read["told_confirmed"], (text, read)


async def test_sc8_dahiliye_fever_guards_a_red_flag_and_is_its_own_question(
    make_app, staff_headers, inference
):
    """dahiliye's fever opens the red flag ``low_urine`` (SC2): a told "no" is never put as the calm check,
    and "he" to the plain question is a yes."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["iki gündür halsizim, ateşim yok"])
        state, _ = await replay(client, sid, state, {}, stop="fever_present", limit=30)
        q = state["question"]
        assert q["item_id"] == "fever_present", q
        assert not q.get("confirm_tr"), q
        for text in ("he", "evet evet", "aynen öyle"):
            read = await interpret_shown(client, sid, "fever_present", text, shown=False)
            assert _codes(read) == ["yes"] and not read["told_confirmed"], (text, read)


@pytest.mark.parametrize(
    ("dept", "story"),
    [
        ("kadin_dogum", "çocuğum hasta, sabahtan beri kıpırdamıyor yatıyor"),
        ("kadin_dogum", "çocuğumun bacağı hareket etmiyor düştü"),
        ("kadin_dogum", "yavru kedim hareket etmiyor"),
        ("kadin_dogum", "torunum hiç oynamıyor hasta"),
        ("kadin_dogum", "ikizlerin biri hiç oynamıyor ateşli"),
        ("kadin_dogum", "evin suyu geldi sonunda"),
        ("kadin_dogum", "yeğenimin suyu geldi dün doğurdu"),
        ("dahiliye", "geçen yıl idrarım azalmıştı şimdi iyi"),
        ("gogus_hastaliklari", "geçen kış konuşurken nefesim yetmiyordu şimdi iyiyim"),
    ],
)
async def test_false_alerts_close_nothing(make_app, staff_headers, inference, dept, story):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []


async def test_the_unborn_baby_with_the_pregnancy_stated_still_alerts(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="hamileyim, çocuğum 2 gündür kıpırdamıyor")
        assert state["narrative"].get("closed_reason") == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert "preg_reduced_movements" in alerted, alerted
