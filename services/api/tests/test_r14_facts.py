"""Simulation round 14 (rules only) over the API with the real engine and content/packs: what the patient
volunteers is kept. Each case replays quoted replies of the round-14 transcripts.

- Persona 6 replay: the story, then the medicine list asked before the allergy question ("ventalin
  dedim ya … largopen verdi onu iciyorum hala"), then "penisiline alerjim var, kurdeşen yapıyo …": the
  staff view carries the signed "Doktor dikkatine" penicillin group line naming Largopen.
- M9: a painkiller named after a "no" to the regular-medicine question is the told list's note; a
  swelling said to the hot-joint flag fills the joint-swelling item, never asked again.
- M11: the staff quote of the melena "yes" starts with "kapkara", not the denials.
- M8 (medicines): "belok galiba" keeps the hedge for staff ("(doğrulayınız)").
- m1: a medicine list told in part is kept when the list question is answered with other names.
- m4: the partial skin option goes to the end check beside the full one.
- m5: the asthma story fills the exposure options (dust, animals).
- m7: an end-check edit of the medicine list reads the names ("majesik" → Majezik); a told list shows
  "Ator" as the lexicon writes it.
- m8: the surgery yes names the told surgery list; "sezaryen dedim ya" is stored without "dedim ya".

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import Reply, answer_rest, staff_rows, told

pytestmark = pytest.mark.integration
make_app = redflag.make_app


async def _confirm_all(
    client, sid: str, state: dict[str, Any], reject: tuple[str, ...] = ()
) -> dict[str, Any]:
    if state["screen"] != "confirm":
        return state
    decisions = [
        {"fact_id": f["fact_id"], "decision": "reject" if f["item_id"] in reject else "confirm"}
        for f in state["pending_confirmations"]
    ]
    r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    assert r.status_code == 200, r.text
    return r.json()


async def _finish(client, sid: str, state: dict[str, Any], reject: tuple[str, ...] = ()) -> dict[str, Any]:
    """The end check (every fact confirmed but ``reject``), then any question it brings back."""
    for _ in range(4):
        state = await _confirm_all(client, sid, state, reject)
        if state["screen"] != "question":
            break
        state = await answer_rest(client, sid, state, {}, tag="f")
    return state


def _shown(state: dict[str, Any], item_id: str) -> list[Any]:
    return [f["value_tr"] for f in state.get("pending_confirmations") or [] if f["item_id"] == item_id]


# ------------------------------------------------------------------ persona 6 replay


P6_STORY = (
    "merhaba, astımım var kucuklukten beri. son zamanlar cok sıkıştırıyo ozellikle geceleri, nefes "
    "alamıyorum hırıltı yapıyo uyanıyorum",
    "babannemlerde pisik var ona gidince daha da kotu oluyo, evde toz olunca da. mavi ventalini "
    "kullanıyorum haftada 4 5 kere oldu son zamanlar",
    "bi de gogsum sıkısıyo gibi oluyo ama gecince geciyo. o kadar",
)
P6_LIST = "ventalin dedim ya. bi de bogazım agrıyodu doktor largopen verdi onu iciyorum hala"
P6_ALLERGY = "penisiline alerjim var, kurdeşen yapıyo. parfum, yumusatıcı kokusu da oksurtuyo beni"


async def _p6_story(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
    for n, text in enumerate(P6_STORY):
        state = await say(client, sid, text=text, done=n == len(P6_STORY) - 1)
    return sid, state


async def test_persona6_replay_penicillin_and_largopen_reach_the_staff_view(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p6_story(client, staff_headers)
        order: list[str] = []
        replies: dict[str, Reply] = {
            "chest_pain_present": ("yes", "evet", "evet dedim ya sıkışma oluyo, agrı degil tam"),
            "medicine_list": (P6_LIST, P6_LIST),
            "breathless_at_rest": ("no", "yok su an iyiyim"),
            "allergies": ("yes", P6_ALLERGY),
            "cough_present": ("yes", "var, ozellikle gece"),
        }
        seen: dict[str, Any] = {}
        state = await answer_rest(client, sid, state, replies, seen=seen)
        order = list(seen)
        # the exact order of the run: the medicine list is asked before the allergy question
        assert "medicine_list" in order and "allergies" in order, order
        assert order.index("medicine_list") < order.index("allergies"), order
        state = await _finish(client, sid, state, reject=("pain_present",))
        assert state["screen"] == "summary", state["screen"]
        handoff = (await staff(client, sid, staff_headers))["handoff"]
        checks = [p["text_tr"] for p in handoff["prompts"] if p["code"] == "medicine_check"]
        assert any(
            t.startswith("Doktor dikkatine") and "enisilin" in t and "Largopen" in t for t in checks
        ), handoff["prompts"]
        # never shown to the patient
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert "Doktor dikkatine" not in json.dumps(state, ensure_ascii=False)


async def test_m5_the_asthma_story_fills_the_exposure_options(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        _, state = await _p6_story(client, staff_headers)
        assert told(state).get("exposure") == ["dust", "animals"], state["pending_confirmations"]


# ------------------------------------------------------------------ M9


async def _answer_until(
    client, sid: str, state: dict[str, Any], item: str, value: Any, text: str
) -> dict[str, Any]:
    """Safe answers until ``item`` is asked, then ``value`` with the patient's ``text``."""
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        body: dict[str, Any] = {"item_id": q["item_id"], "mode": "typed", "client_ts": f"u{n}"}
        if q["item_id"] == item:
            body |= {"value": value, "text": text}
        else:
            body["value"] = redflag.safe_value(q)
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
        if q["item_id"] == item:
            return state
    raise AssertionError(f"{item} was not asked")


async def test_m9_a_painkiller_after_no_is_kept_as_the_occasional_note(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        await say(client, sid, text="5 gundur basim cok agriyo, catliyo resmen")
        state = await say(client, sid, text="sabahlari daha kotu oluyo", done=True)
        said = "yok sadece agri kesici iciyom bas icin"
        state = await _answer_until(client, sid, state, "current_medicines", "no", said)
        shown = _shown(state, "medicine_list")
        assert shown == ["Ara sıra: ağrı kesici"], state["pending_confirmations"]
        recorded = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert "medicine_list" not in (recorded.get("answers") or {})


async def test_m9_the_swelling_said_to_the_hot_joint_flag_is_not_asked_again(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        state = await say(client, sid, text="sag dizim agriyo 2 aydir. merdivende beter", done=True)
        said = "aksam sisiyo dedim. kizarik sicak degil"
        state = await _answer_until(client, sid, state, "hot_swollen_joint", "no", said)
        assert told(state).get("joint_swelling") == "yes", state["pending_confirmations"]
        seen: dict[str, Any] = {}
        state = await answer_rest(client, sid, state, {}, seen=seen)
        assert "joint_swelling" not in seen, list(seen)


# ------------------------------------------------------------------ M11


async def test_m11_the_melena_quote_starts_with_kapkara(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gastroenteroloji")
        state = await say(client, sid, text="karnim agriyo bi haftadir, siskinlik var", done=True)
        said = "evet dedim ya kapkara, kan gormedim ama kusmadim da"
        state = await answer_rest(client, sid, state, {"blood_vomit_stool": ("yes", said)})
        row = staff_rows(await staff(client, sid, staff_headers)).get("blood_vomit_stool")
        assert row is not None
        assert "(Hastanın sözleri: evet dedim ya kapkara" in str(row["value_tr"]), row


# ------------------------------------------------------------------ M8 hedge, m1 told list


RIZE_LIST = (
    "dedim ya, tansiyon hapi bir de ator. tansiyon hapinin adi belok galiba, sabahlari bir tane iciyrum "
    "ufak beyaz, kalp doktoru verdi"
)


async def _rize(client, staff_headers, listed: str) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
    await say(client, sid, text="merhaba. merdiven cikarken bogrum sikisiyi, aylardir boyle. duruyrum geciyi")
    await say(
        client,
        sid,
        text="tansiyonum var yillardir, hap iciyrum adini bilmeyrum. kirk senedir de sigara iciyrum",
    )
    state = await say(
        client,
        sid,
        text="nefesim da daraliyi merdivende. kolestrol ilaci da var ator diye, onu da iciyrum",
        done=True,
    )
    state = await answer_rest(client, sid, state, {"medicine_list": (listed, listed)})
    return sid, state


async def test_m8_belok_galiba_reaches_staff_as_a_hedged_entry(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _rize(client, staff_headers, RIZE_LIST)
        await _finish(client, sid, state)
        lists = {x["item_id"]: x for x in (await staff(client, sid, staff_headers))["handoff"]["lists"]}
        rows = (lists.get("medicine_list") or {}).get("entries") or []
        beloc = [r for r in rows if r.get("name") == "Beloc"]
        assert beloc and beloc[0]["uncertain"] and "(doğrulayınız)" in beloc[0]["line_tr"], rows
        assert all(not r["uncertain"] for r in rows if r.get("name") == "Ator"), rows


async def test_m1_the_told_medicine_is_kept_when_the_list_names_another(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _rize(client, staff_headers, "belok, sabahlari bir tane")
        state = await _finish(client, sid, state)
        body = await staff(client, sid, staff_headers)
        listed = json.dumps(
            [x for x in body["handoff"]["lists"] if x["item_id"] == "medicine_list"], ensure_ascii=False
        )
        assert "Ator" in listed and "Beloc" in listed, listed


async def test_m7_a_told_list_shows_the_lexicon_name(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(
            client, sid, text="gogsum sikisiyo merdivende. kolestrol ilaci ator iciyorum", done=True
        )
        shown = _shown(state, "medicine_list")
        assert shown and "Ator" in shown[0], state["pending_confirmations"]


# ------------------------------------------------------------------ m7 end-check edit


async def test_m7_the_end_check_edit_reads_the_medicine_names(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "ortopedi")
        await say(client, sid, text="sag dizim agriyo 2 aydir. merdivende beter")
        state = await say(client, sid, text="aksama sisiyo biraz. parol iciyom arada", done=True)
        state = await answer_rest(client, sid, state, {})
        assert state["screen"] == "confirm"
        fact = next(f for f in state["pending_confirmations"] if f["item_id"] == "medicine_list")
        decisions = [
            {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
            if f["fact_id"] != fact["fact_id"]
        ]
        decisions.append(
            {
                "fact_id": fact["fact_id"],
                "decision": "edit",
                "value": {"text": "arada parol, bi kere de majesik ictim"},
            }
        )
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        result = next(x for x in r.json()["edit_results"] if x["fact_id"] == fact["fact_id"])
        assert result["status"] == "applied" and "Majezik" in result["value_tr"], result


# ------------------------------------------------------------------ m4


async def test_m4_the_partial_skin_option_is_kept_as_the_patient_s_words(make_app, staff_headers, inference):
    # Sim review r16 M9 (replaces r14 m4): the option named in part ("kırmızı" of "Kırmızı ve kabarık")
    # is never coded, not even as a pending fact; its words stay with the answer for staff.
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dermatoloji")
        state = await say(client, sid, text="ellerimde kasinti var 3 haftadir", done=True)
        said = "kirmizi, bi de kuruyup catliyo"
        state = await answer_rest(client, sid, state, {"skin_appearance": (["kuru_catlak"], said)})
        assert state["screen"] == "confirm", state["screen"]
        pending = [f for f in state["pending_confirmations"] if f["item_id"] == "skin_appearance"]
        assert all("kirmizi_kabarik" not in (f["value"] or []) for f in pending), pending
        state = await _finish(client, sid, state)
        rows = staff_rows(await staff(client, sid, staff_headers))
        shown = str(rows["skin_appearance"]["value_tr"])
        assert "Kuru" in shown and "Kırmızı ve kabarık" not in shown, shown
        assert "kirmizi" in shown, shown


# ------------------------------------------------------------------ m8


async def test_m8_the_surgery_yes_names_the_told_list(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        await say(client, sid, text="5 gundur basim cok agriyo")
        state = await say(client, sid, text="sabahlari daha kotu oluyo", done=True)
        seen: dict[str, Any] = {}
        replies: dict[str, Reply] = {
            "previous_surgery": ("yes", "sezaryen oldum bi kere"),
            "surgery_list": ("sezaryen dedim ya", "sezaryen dedim ya"),
        }
        state = await answer_rest(client, sid, state, replies, seen=seen)
        assert "previous_surgery" in seen
        # the yes named the surgery: the told list waits for the end check, the list is not asked
        assert "surgery_list" not in seen, list(seen)
        shown = _shown(state, "surgery_list")
        assert shown and "sezaryen" in shown[0] and "kere" not in shown[0].split()[:1], state[
            "pending_confirmations"
        ]


async def test_m8_the_surgery_list_answer_drops_the_said_filler(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        await say(client, sid, text="5 gundur basim cok agriyo")
        state = await say(client, sid, text="sabahlari daha kotu oluyo", done=True)
        replies: dict[str, Reply] = {
            "previous_surgery": ("yes", "evet"),
            "surgery_list": ("sezaryen dedim ya", "sezaryen dedim ya"),
        }
        seen: dict[str, Any] = {}
        state = await answer_rest(client, sid, state, replies, seen=seen)
        assert "surgery_list" in seen, list(seen)
        state = await _finish(client, sid, state)
        rows = staff_rows(await staff(client, sid, staff_headers))
        assert rows["surgery_list"]["value_tr"] == "sezaryen", rows["surgery_list"]
