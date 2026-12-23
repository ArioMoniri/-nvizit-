"""Simulation round 12 (pack revision 12, rules only: the GPU warming all round) over the API with the real
engine and content/packs: what the patient told is not asked again, and what a reply says beside its
answer is kept. Each case replays the quoted replies of the round-12 transcripts.

- M1: "2 aydır" fills the onset count ("Yaklaşık kaç ay önce başladı?" is not asked); "yeni deterjan ve
  yumuşatıcı" is the told new contact; "su çok içmek" the told thirst; "ateş de yok" a told "no";
  "kolestrol yüksek" said to the heart-history question a told high cholesterol; "ates yok dedim" to the
  combined fever-and-stiff-neck question a told "no" for the headache's fever question.
- M4: "ha aklıma geldi, tansiyon hapının adı belok", said in a reply the reader could not read, is added
  to the answered medicine list (checked at the end), and the reply's words reach the staff brief.
- minor: a list's read-back and stored value have no said-words ("dedim ya"); the chronic-illness
  residue keeps "şeker var".

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_capture import events, interpret
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

Reply = tuple[Any, str] | tuple[Any, str, str]


async def post_answer(client, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def answer_rest(
    client,
    sid: str,
    state: dict[str, Any],
    replies: dict[str, Reply],
    tag: str = "a",
    after: Any = None,
    seen: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Answer every question: the items of ``replies`` with ``(value, words[, earlier words])``, every
    other its safe value. ``after``: ``(item, (value, words, earlier))`` for the first yes/no question
    asked once ``item`` is answered (``None``: the first yes/no question). ``seen``: each question asked
    and its told check (``confirm_tr``), if it was put as one."""
    n = 0
    done: set[str] = set()
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        item = q["item_id"]
        body: dict[str, Any] = {"item_id": item, "mode": "typed", "client_ts": f"{tag}{n}"}
        reply = replies.get(item)
        if seen is not None:
            seen[item] = q.get("confirm_tr")
        ready = after is not None and (after[0] is None or after[0] in done)
        # not the medicine or allergy questions: they read their own lists
        if (
            reply is None
            and ready
            and q["kind"] == "yes_no"
            and item not in ("allergies", "current_medicines")
        ):
            reply, after = after[1], None
        if reply is not None:
            body |= {"value": reply[0], "text": reply[1]}
            if len(reply) > 2:
                body["earlier_text"] = reply[2]
        else:
            body["value"] = safe_value(q)
        state = await post_answer(client, sid, body)
        done.add(item)
    return state


async def asked(app, sid: str) -> list[str]:
    return [e.payload.get("item_id") for e in await events(app, sid) if e.type == "question_presented"]


def told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


def staff_rows(body: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {i["item_id"]: i for s in body.get("sections") or [] for i in s.get("items") or []}


# ------------------------------------------------------------------ M1 (i) onset counts


async def test_m1_knee_two_months_is_not_asked_again(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        await say(client, sid, text="agrim var")
        await say(client, sid, text="sag dizim. 2 aydir agriyo merdivende beter")
        state = await say(client, sid, text="aksama sisiyo. parol iciyom arada", done=True)
        state = await answer_rest(client, sid, state, {})
        assert "onset_months_count" not in await asked(app, sid)
        assert state["screen"] == "confirm"
        assert told(state).get("onset_months_count") == 2


# ------------------------------------------------------------------ M1 (ii) cue stems


async def test_m1_dermatitis_new_detergent_and_three_weeks_are_not_asked_again(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
        await say(client, sid, text="kizariklik var")
        await say(client, sid, text="ellerimde, iki elde de, parmak aralarinda. cok kasiniyo. 3 hafta oldu")
        state = await say(
            client, sid, text="yeni deterjan ve yumusatici aldiydim ondan sonra basladi galiba", done=True
        )
        state = await answer_rest(client, sid, state, {})
        questions = await asked(app, sid)
        assert "skin_new_contact" not in questions and "onset_weeks_count" not in questions
        facts = told(state)
        assert facts.get("skin_new_contact") == ["deterjan"] and facts.get("onset_weeks_count") == 3


async def test_m1_thirst_said_beside_a_no_is_never_asked_cold(make_app, staff_headers, inference):
    """Thirst opens the hyperglycaemia screens, so a told thirst is put as a told check (P6), never as
    the plain question again."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="sekerim yuksek cikti, cok yorgunum", done=True)
        assert state["screen"] == "question" and state["question"]["item_id"] != "polydipsia"
        seen: dict[str, Any] = {}
        reply = ("no", "yok, biraz agri. ben su cok icmek asil")
        state = await answer_rest(client, sid, state, {}, after=(None, reply), seen=seen)
        assert "polydipsia" not in seen or seen["polydipsia"], seen.get("polydipsia")
        if "polydipsia" not in seen:
            assert told(state).get("polydipsia") == "yes"


# ------------------------------------------------------------------ M1 (iii) denied story cues


async def test_m1_neurosurgery_no_fever_and_five_days_are_not_asked_again(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        await say(client, sid, text="basim catliyo 5 gundur")
        await say(client, sid, text="sabahlari daha kotu oluyo kalkinca")
        state = await say(client, sid, text="bi yere carpmadim ates de yok", done=True)
        state = await answer_rest(client, sid, state, {"headache_present": ("yes", "evet dedim ya")})
        questions = await asked(app, sid)
        assert "ha_fever" not in questions and "onset_days_count" not in questions
        facts = told(state)
        assert facts.get("ha_fever") == "no" and facts.get("onset_days_count") == 5
        # the red flag of fever with a stiff neck is still asked (P6/P9)
        assert "ha_fever_stiff_neck" in questions


# ------------------------------------------------------------------ M1 (iv) list replies


async def test_m1_no_fever_said_to_the_combined_question_is_not_asked_again(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        state = await say(client, sid, text="basim catliyo", done=True)
        replies: dict[str, Reply] = {
            "headache_present": ("yes", "evet dedim ya"),
            "ha_fever_stiff_neck": ("no", "ates yok dedim, ensem de sert degil"),
        }
        state = await answer_rest(client, sid, state, replies)
        questions = await asked(app, sid)
        assert "ha_fever_stiff_neck" in questions and "ha_fever" not in questions
        assert told(state).get("ha_fever") == "no"


async def test_m1_cholesterol_said_to_the_heart_history_question_is_not_asked_again(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(
            client,
            sid,
            text="bogrumda sikisma var aylardir, merdiven cikarken geliyi, durunca geciyi",
            done=True,
        )
        # Kit 3f: the cholesterol question now comes before the heart history (the rules' blocks, #424), so
        # the history is also said to the question before it (previous surgery), where it can still be told.
        words = "tansiyon. bi de kolestrol yuksek dedi doktor"
        replies: dict[str, Reply] = {
            "previous_surgery": ("no", "ameliyat olmadim. " + words),
            "heart_history": (["hypertension"], words),
            "chronic_illness": ("yes", words),
        }
        state = await answer_rest(client, sid, state, replies)
        questions = await asked(app, sid)
        said_at = [q for q in ("previous_surgery", "heart_history", "chronic_illness") if q in questions]
        assert said_at, "a history question is asked"
        assert "high_cholesterol" not in questions[questions.index(said_at[0]) :]
        assert told(state).get("high_cholesterol") == "yes"


# ------------------------------------------------------------------ M4 a medicine said in any reply


async def test_m4_a_medicine_remembered_in_an_unread_reply_joins_the_list(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        await say(client, sid, text="bogrumda sikisma var aylardir, merdiven cikarken geliyi, durunca geciyi")
        # a nameless blood-pressure pill: the list is asked during the questions (r11b M7), as in the visit
        state = await say(client, sid, text="tansiyonum da var, tansiyon hapi iciyrum her gun", done=True)
        late = "simdi yok. ha aklima geldi, tansiyon hapinin adi belok, sabah bir tane iciyrum"
        listed = "tansiyon hapi iste, adini bilmeyrum. kolestrol ilaci ator"
        replies: dict[str, Reply] = {
            "chest_pain_present": ("yes", "dedim ya, evet"),
            "current_medicines": ("yes", "var dedum ya, tansiyon hapi. bi de kolestrol ilaci"),
            "medicine_list": (listed, listed),
        }
        state = await answer_rest(
            client, sid, state, replies, after=("medicine_list", ("no", "yok dedum", late))
        )
        assert state["screen"] == "confirm"
        pending = [f for f in state["pending_confirmations"] if f["item_id"] == "medicine_list"]
        assert len(pending) == 1 and "Beloc" in pending[0]["value_tr"], pending
        assert "ator" in pending[0]["value_tr"].casefold()  # the answer's own words stay
        app_events = await events(app, sid)
        late_reply = next(
            e
            for e in app_events
            if e.type == "answer_recorded"
            and e.payload.get("item_id") not in replies
            and e.payload.get("residue")
        )
        rows = staff_rows(await staff(client, sid, staff_headers))
        said = rows[late_reply.payload["item_id"]].get("residue_tr") or ""
        assert "belok" in said, said
        # confirmed at the end check, the list holds both
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        summary = json.dumps(await patient_summary(client, sid), ensure_ascii=False)
        assert "Beloc" in summary and "ator" in summary.casefold()


# ------------------------------------------------------------------ minor: filler and residue


async def test_minor_a_list_read_back_and_value_have_no_said_words(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        state = await say(client, sid, text="karnim agriyor", done=True)
        replies: dict[str, Reply] = {"current_medicines": ("yes", "var")}
        n = 0
        while state["screen"] == "question" and state["question"]["item_id"] != "medicine_list":
            n += 1
            assert n < 80
            q = state["question"]
            reply = replies.get(q["item_id"])
            value = reply[0] if reply else safe_value(q)
            state = await post_answer(
                client, sid, {"item_id": q["item_id"], "value": value, "mode": "typed", "client_ts": f"m{n}"}
            )
        assert state["screen"] == "question" and state["question"]["item_id"] == "medicine_list"
        words = "dedim ya glifo, coraspin"
        read = await interpret(client, sid, "medicine_list", words)
        labels = [c["label"] for c in read["candidates"]]
        assert labels and all("dedim" not in label for label in labels), labels
        body = {"item_id": "medicine_list", "value": words, "text": words, "mode": "typed", "client_ts": "ml"}
        await post_answer(client, sid, body)
        rows = staff_rows(await staff(client, sid, staff_headers))
        assert "dedim" not in str(rows["medicine_list"]["value_tr"]), rows["medicine_list"]


async def test_minor_the_chronic_illness_residue_keeps_every_clause(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
        state = await say(client, sid, text="kizariklik var, ellerimde", done=True)
        replies: dict[str, Reply] = {
            "chronic_illness": ("yes", "seker var, bi de dizlerim kirecli"),
            "chronic_illness_list": ("seker, diz kireclenmesi", "seker dedim ya, bi de diz kireclenmesi"),
        }
        await answer_rest(client, sid, state, replies)
        assert "chronic_illness" in await asked(app, sid)
        said = staff_rows(await staff(client, sid, staff_headers))["chronic_illness"].get("residue_tr") or ""
        assert "seker var" in said and "kirecli" in said, said
