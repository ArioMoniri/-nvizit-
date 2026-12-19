"""Pack revision 20, the review of the build (2026-12-19), through the API with the real engine and
content/packs: the reviewers' sentences. Nothing signed changes: the fetal-movement forms the signed cues do
not say are read by code, an affirmative "-mış" past matches no negated cue stem, and a reliever rate that is
reported, past or conditional is not the patient's use now. See
``packages/protocols/tests/test_signoff_r20_review.py``."""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, say
from tests.test_decision_gate import events
from tests.test_medicine_clarify_api import staff
from tests.test_r23_flow import _story
from tests.test_staff_handoff import answer

pytestmark = pytest.mark.integration
make_app = redflag.make_app

FLAG = "preg_reduced_movements"


def _flagged(handoff: dict[str, Any]) -> set[str]:
    rows = [*(handoff.get("narrative_alert") or []), *handoff["story_red_flags"]]
    return {r["item_id"] for r in rows}


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


# --------------------------------------------------------------------------- item 1: the movement row


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim. bebek sabahtan beri hiç hareket etmedi",
        "34 haftalık hamileyim, bebek dünden beri hiç kıpırdamadı",
        "bebek bugün hiç oynamadı",
        "bebek bugun hic tekme atmadi",
        "hamileyim bebeğin hareketleri çok azaldı",
        "bebek kımıldamıyor",
        "hamileyim, bebekte hareket yok",
        "bebek hareketlerinde azalma var",
        "bebeğin hareketleri azalmış",
        "bebeği hissetmiyorum",
        "bebek hareket etmez oldu",
        "bebeğim hareketsiz",
        "bebek kıpırdamadı",
        "bebeğim hareket etmedi",
    ],
)
async def test_item_1_no_movement_in_any_tense_closes_the_story_and_alerts_the_staff(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"]["closed_reason"] == "red_flag", state["narrative"]
        alerted = [p.get("item_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert alerted == [FLAG], alerted
        assert _told(state).get(FLAG) == "yes", state.get("pending_confirmations")
        body = await staff(client, sid, staff_headers)
        assert FLAG in _flagged(body["handoff"]), body["handoff"]
        assert body["triage"]["level"] != "RED"  # triage waits for the patient's own answer (P2)
        state, _ = await replay(client, sid, state, {}, stop=FLAG, limit=3)
        assert state["question"]["item_id"] == FLAG, state["question"]


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim. bebek sabah hareket etmişti, kontrol için geldim",
        "hamileyim, bebek bugün çok oynamış",
        "spiralim yerinden oynamış galiba",
        "hamileyim, bebek dün gece çok tekme atmıştı",
    ],
)
async def test_item_1_a_baby_that_moved_alerts_nobody(make_app, staff_headers, inference, story):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text=story)
        assert state["narrative"].get("closed_reason") != "red_flag", state["narrative"]
        assert await events(app, sid, "story_red_flag_alerted") == []
        assert FLAG not in _told(state), state.get("pending_confirmations")


async def test_item_1_the_reply_reader_through_the_api(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kadin_dogum")
        state = await say(client, sid, text="hamileyim, kontrol icin geldim", done=True)
        state, _ = await replay(client, sid, state, {"pregnancy": "evet hamileyim"}, stop=FLAG, limit=40)
        assert state["question"]["item_id"] == FLAG, state["question"]
        for reply in ("kımıldamıyor", "hayır hissetmiyorum", "yok azaldı", "hayır durdu tamamen"):
            read = await interpret(client, sid, FLAG, reply)
            cands = read.get("candidates") or []
            assert [c.get("code") for c in cands] == ["yes"], (reply, read)
            assert cands[0].get("confidence") == "needs_check", (reply, read)
        for reply in ("yok sabah hareket etmişti", "azalmadı, normal oynuyor"):
            read = await interpret(client, sid, FLAG, reply)
            assert [c.get("code") for c in read.get("candidates") or []] == ["no"], (reply, read)
        for reply in ("hareketi azaldı mı bilmiyorum ama bugün hissetmedim", "oynuyor ama eskisi gibi değil"):
            read = await interpret(client, sid, FLAG, reply)
            assert "no" not in [c.get("code") for c in read.get("candidates") or []], (reply, read)


# --------------------------------------------------------------------------- item 4: the use now


@pytest.mark.parametrize(
    "story",
    [
        "astımım var. doktor ventolini 2 saatte bir sık dedi ama ben günde 2 kez sıkıyorum",
        "astımım var. geçen sene krizde 2 saatte bir ventolin sıkıyordum, şimdi iyiyim",
        "astımım var. kötüleşirsem 2 saatte bir ventolin sıkarım",
        "astımım var. ventolin sıkınca 2 saatte bir rahatlıyorum",
    ],
)
async def test_item_4_a_rate_that_is_not_the_patients_use_now_alerts_nobody(
    make_app, staff_headers, inference, story
):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", [story])
        assert await events(app, sid, "story_red_flag_alerted") == []
        told = _told(state)
        assert told.get("reliever_per_week") != 84, told
        assert told.get("reliever_failing") != "yes", told


async def test_item_4_the_first_story_keeps_the_use_the_patient_says(make_app, staff_headers, inference):
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        story = "astımım var. doktor ventolini 2 saatte bir sık dedi ama ben günde 2 kez sıkıyorum"
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", [story])
        assert _told(state).get("reliever_per_week") == 14, _told(state)


async def test_item_4_two_hourly_now_still_alerts(make_app, staff_headers, inference):
    """Round-23 P3, as typed: the pre-alert the 24-hour count was approved for is kept."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        turns = [
            "astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum",
            "sprey pek ise yaramiyo artik. gece oksuruk tutuyo uyuyamiyorum",
        ]
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", turns)
        assert _told(state).get("reliever_per_week") == 84, _told(state)
        rules = [p.get("rule_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert rules == ["r_reliever_failing_severe"], rules


async def test_item_4_a_range_is_read_on_its_frequent_end(make_app, staff_headers, inference):
    """ "2-3 saatte bir" is every two hours at its frequent end: 84 a week, the signed threshold."""
    app = make_app(decision_model=True)
    async with client_for(app) as client:
        story = "astımım var. ventolini 2-3 saatte bir sıkıyorum, sprey artık işe yaramıyor"
        sid, state = await _story(client, staff_headers, "gogus_hastaliklari", [story])
        assert _told(state).get("reliever_per_week") == 84, _told(state)
        rules = [p.get("rule_id") for _, p in await events(app, sid, "story_red_flag_alerted")]
        assert rules == ["r_reliever_failing_severe"], rules
        assert state["question"]["item_id"] == "reliever_failing", state["question"]
        state = await answer(client, sid, "reliever_failing", "yes", "rng-1")
        for n in range(6):
            if state["screen"] != "question":
                break
            item = state["question"]["item_id"]
            if item == "reliever_per_week":
                read = await interpret(client, sid, item, "2-3 saatte bir")
                cands = read.get("candidates") or []
                assert cands and cands[0].get("value") == 84, read
                state = await answer(client, sid, item, 84, f"rng-n{n}")
            elif item == "night_waking_per_week":
                state = await answer(client, sid, item, 0, f"rng-n{n}")
            else:
                state, _ = await replay(client, sid, state, {}, limit=1)
        assert state["red"] is not None, state["screen"]
        body = await staff(client, sid, staff_headers)
        assert "r_reliever_failing_severe" in body["triage"]["rules_fired"], body["triage"]
