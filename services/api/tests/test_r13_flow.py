"""Simulation round 13 (rules only: the GPU warming all round) over the API with the real engine and
content/packs: the booth-flow and record defects of the round's review.

- M4: the interpret result carries the read-back of every option it read (``readback``); a multi-choice
  reply not read exactly from its words is checked again at the end, as is a red-flag "no" that was not
  said as a plain "no".
- M6: a told red flag that ended the story, answered "no", lets the patient go on with the story.
- M7: "babam şeker var" said beside an answer is a told family history (asked by no one: the doctor
  completes it) and reaches the staff record.
- M8: "kalkınca da başım dönüyor" is a told fainting-on-standing in gastroenteroloji, and the staff
  haemodynamic prompt quotes it.
- m2: an answer on the RED core screen after the time cap ends the core with ``time_limit``.
- m4: "başım çatlıyor" with a severity is a told pain score; "kuru öksürük" a told "no sputum".

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_capture import events, interpret
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import answer_rest, asked, post_answer, told

pytestmark = pytest.mark.integration
make_app = redflag.make_app


def origins(state: dict[str, Any]) -> dict[str, str]:
    return {f["item_id"]: f.get("origin") or "" for f in state.get("pending_confirmations") or []}


async def until(client, sid: str, state: dict[str, Any], item_id: str, tag: str = "u") -> dict[str, Any]:
    """Answer each question with its safe value until ``item_id`` is asked."""
    n = 0
    while state["screen"] == "question" and state["question"]["item_id"] != item_id:
        n += 1
        assert n < 80
        q = state["question"]
        state = await post_answer(
            client,
            sid,
            {
                "item_id": q["item_id"],
                "value": redflag.safe_value(q),
                "mode": "typed",
                "client_ts": f"{tag}{n}",
            },
        )
    return state


async def thirst_story(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "dahiliye")
    await say(client, sid, text="iki aydir cok su iciyorum, cok susuyorum. gece de su iciyorum")
    await say(client, sid, text="tuvalete cok gidiyorum, gece de kalkiyorum. kilo verdim")
    return sid, await say(client, sid, text="bir de karnim agriyor biraz", done=True)


async def faint_story(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "gastroenteroloji")
    await say(client, sid, text="uc gundur karnim agriyor")
    return sid, await say(client, sid, text="kalkinca da basim donuyor biraz", done=True)


# ------------------------------------------------------------------ M8 dizziness on standing


async def test_m8_dizziness_on_standing_is_a_told_faint_asked_directly(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await faint_story(client, staff_headers)
        assert told(state).get("abd_faint") == "yes"
        seen: dict[str, Any] = {}
        await answer_rest(
            client, sid, state, {"abdominal_pain": ("yes", "evet"), "abd_faint": ("no", "hayir")}, seen=seen
        )
        assert seen.get("abd_faint"), seen  # put as a check of what was told, not cold


async def test_m8_the_staff_haemodynamic_prompt_quotes_what_was_told(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await faint_story(client, staff_headers)
        state = await answer_rest(
            client, sid, state, {"abdominal_pain": ("yes", "evet"), "abd_faint": ("yes", "evet")}
        )
        assert state["screen"] in ("red", "red_core"), state["screen"]
        prompts = (await staff(client, sid, staff_headers))["handoff"]["prompts"]
        text = next(p["text_tr"] for p in prompts if p["code"] == "orthostatic")
        assert text.startswith("Ayağa kalkınca baş dönmesi ya da bayılma — Hasta: "), text
        assert "başım dönüyor" in text and text.endswith("(teyit edin)")


# ------------------------------------------------------------------ M6 story reopened


async def test_m6_a_told_red_flag_answered_no_reopens_the_story(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await faint_story(client, staff_headers)
        state = await answer_rest(
            client, sid, state, {"abdominal_pain": ("yes", "evet"), "abd_faint": ("no", "hayir")}
        )
        assert state["screen"] == "narrative", state["screen"]
        types = [e.type for e in await events(app, sid)]
        assert types.count("narrative_reopened") == 1
        state = await say(client, sid, text="yemekten sonra artiyor", done=True)
        assert state["screen"] in ("question", "confirm")


async def test_m6_breathless_at_night_does_not_end_the_story(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="geceleri nefes alamiyorum, uyaniyorum")
        assert state["screen"] == "narrative", str(state["narrative"])


# ------------------------------------------------------------------ M4 read-back and end check


async def test_m4_interpret_reads_back_every_option(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await faint_story(client, staff_headers)
        state = await answer_rest(
            client, sid, state, {"abdominal_pain": ("yes", "evet"), "abd_faint": ("no", "hayir")}
        )
        state = await say(client, sid, text="yemekten sonra artiyor", done=True)
        state = await until(client, sid, state, "abd_location")
        assert state["screen"] == "question" and state["question"]["item_id"] == "abd_location"
        body = await interpret(client, sid, "abd_location", "sag alt ve sol alt")
        labels = [c["label"] for c in body["candidates"]]
        assert len(labels) >= 2, body
        assert all(lbl.lower() in (body["readback"] or "").lower() for lbl in labels), body


async def test_m4_a_location_reply_read_loosely_is_checked_at_the_end(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await faint_story(client, staff_headers)
        state = await answer_rest(
            client, sid, state, {"abdominal_pain": ("yes", "evet"), "abd_faint": ("no", "hayir")}
        )
        state = await say(client, sid, text="yemekten sonra artiyor", done=True)
        state = await until(client, sid, state, "abd_location")
        text = "burada, orta yani. gobek"
        body = await interpret(client, sid, "abd_location", text)
        values = [c["code"] for c in body["candidates"]]
        assert "gobek_cevresi" in values and "yan_bel" not in values, body
        state = await post_answer(
            client,
            sid,
            {
                "item_id": "abd_location",
                "value": ["gobek_cevresi"],
                "text": text,
                "mode": "typed",
                "client_ts": "l1",
            },
        )
        state = await answer_rest(client, sid, state, {}, tag="z")
        assert state["screen"] == "confirm"
        assert origins(state).get("abd_location") == "answer_check", origins(state)


# ------------------------------------------------------------------ M7 family history beside an answer


async def test_m7_a_parents_diabetes_beside_an_answer_reaches_the_staff_record(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await thirst_story(client, staff_headers)
        words = "bana hic soylenmedi. babam seker var, ben bilmiyorum"
        state = await answer_rest(client, sid, state, {"chronic_conditions": (["none"], "hicbiri", words)})
        assert state["screen"] == "confirm"
        assert told(state).get("family_history") == ["diabetes"], told(state)
        assert "family_history" not in await asked(app, sid)
        rows = {
            i["item_id"]: i for s in (await staff(client, sid, staff_headers))["sections"] for i in s["items"]
        }
        assert rows["family_history"]["status"] == "told_unconfirmed", rows["family_history"]


# ------------------------------------------------------------------ m2 RED core time limit


async def test_m2_an_answer_after_the_time_cap_ends_the_core_as_time_limit(
    make_app, staff_headers, inference
):
    from tests.test_red_core import bleeding_to_red

    async with client_for(make_app(red_core_time_cap_s=0)) as client:
        sid, state = await bleeding_to_red(client, staff_headers, inference)
        assert state["screen"] == "red_core"
        q = state["red_core"].get("question") or {}
        item = q.get("item_id") or "age_years"
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": item, "value": 50, "mode": "typed", "client_ts": "c1"},
        )
        assert r.status_code == 200, r.text
        state = r.json()
        assert state["screen"] == "red" and state["red_core"]["closed_reason"] == "time_limit", state.get(
            "red_core"
        )


# ------------------------------------------------------------------ m4 told pain score and sputum


async def test_m4_a_headache_with_a_severity_is_not_asked_its_pain_score(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        state = await say(client, sid, text="basim catliyo 5 gundur", done=True)
        state = await answer_rest(client, sid, state, {"severity": (8, "8")})
        assert "pain_score" not in await asked(app, sid)
        assert told(state).get("pain_score") == 8, told(state)


async def test_m4_dry_cough_is_a_told_no_sputum(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="iki haftadir kuru oksuruk var", done=True)
        assert told(state).get("sputum") == "none", told(state)
        await answer_rest(client, sid, state, {})
        assert "sputum" not in await asked(app, sid)
