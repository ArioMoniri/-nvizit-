"""Simulation round 18 (rules only) over the API with the real engine and content/packs: the end check
and what it settles. Each case replays the quoted replies of the round-18 transcripts.

- M3: the answers most likely to be wrong wait in the end check: the medicine and allergy lists and the
  regular-medicine answer read from the patient's words, and any yes/no or number the reader gave only
  with a check ("3 hafta galiba").
- M7: a medicine list the patient confirms at the end check is confirmed: the allergy–drug line no
  longer says "(doğrulanmadı)".

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import Reply, answer_rest
from tests.test_r13_flow import origins

pytestmark = pytest.mark.integration
make_app = redflag.make_app

P1_STORY = [
    "merhaba, 4 gundur bogazim agriyor yutkunurken cok aciyor",
    "dun aksam biraz atesim de cikti 38 gibiydi. aile hekimine gitmistim",
]
P1_REPLIES: dict[str, Reply] = {
    "allergies": ("yes", "penisiline alerjim var, kasintili dokuntu yapmisti"),
    "current_medicines": ("yes", "aile hekimi augmentin verdi 2 gundur iciyorum"),
    "medicine_list": ("augmentin", "dedim ya augmentin, baska yok"),
}


async def _confirm_all(client, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    if state["screen"] == "confirm":
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        state = r.json()
    return state


async def _p1(client, staff_headers) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "kulak_burun_bogaz")
    for n, text in enumerate(P1_STORY):
        state = await say(client, sid, text=text, done=n == len(P1_STORY) - 1)
    return sid, await answer_rest(client, sid, state, P1_REPLIES)


async def test_m3_the_medicine_answers_read_from_words_wait_in_the_end_check(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        _, state = await _p1(client, staff_headers)
        assert state["screen"] == "confirm", state["screen"]
        waiting = origins(state)
        for item in ("medicine_list", "current_medicines", "allergy_list"):
            assert item in waiting, waiting


async def test_m3_a_number_read_with_a_check_waits_in_the_end_check(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        state = await say(client, sid, text="merhaba, oksurugum var, bi turlu gecmiyo", done=True)
        state = await answer_rest(client, sid, state, {"cough_weeks": (3, "3 hafta galiba")})
        assert state["screen"] == "confirm", state["screen"]
        assert origins(state).get("cough_weeks") == "answer_check", origins(state)


async def test_m3_a_bare_no_to_the_medicine_question_is_not_checked_again(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kulak_burun_bogaz")
        state = await say(client, sid, text=P1_STORY[0], done=True)
        state = await answer_rest(client, sid, state, {"current_medicines": ("no", "hayır")})
        assert "current_medicines" not in origins(state), origins(state)


async def test_m7_a_medicine_list_confirmed_at_the_end_check_is_no_longer_unconfirmed(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p1(client, staff_headers)
        state = await _confirm_all(client, sid, state)
        body = await staff(client, sid, staff_headers)
        lines = [p["text_tr"] for p in body["handoff"]["prompts"] if p["code"] == "medicine_check"]
        hit = [t for t in lines if "Augmentin" in t]
        assert hit, lines
        assert all("doğrulanmadı" not in t for t in hit), hit


# ------------------------------------------------------------------ M9 end-check edits


async def _edit(client, sid: str, state: dict[str, Any], item_id: str, text: str) -> dict[str, Any]:
    assert state["screen"] == "confirm", state["screen"]
    facts = state["pending_confirmations"]
    assert any(f["item_id"] == item_id for f in facts), [f["item_id"] for f in facts]
    decisions = [
        {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": text}}
        if f["item_id"] == item_id
        else {"fact_id": f["fact_id"], "decision": "confirm"}
        for f in facts
    ]
    r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
    assert r.status_code == 200, r.text
    return r.json()


P3_STORY = [
    "merhaba kizim, valla 3 haftadir kalbim pir pir ediyo boyle hizli hizli carpiyo, bi de cok yorgunum "
    "hicbisey yapasim gelmiyo",
    "seker icin glifor iciyorum, bi de tansiyon hapi var adini bilmiyorum, beyaz kucuk. sekerim de "
    "tansiyonum da var yani yillardir",
]


async def test_m9_an_edit_saying_bilmiyorum_records_not_known(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        for n, text in enumerate(P3_STORY):
            state = await say(client, sid, text=text, done=n == len(P3_STORY) - 1)
        replies: dict[str, Reply] = {
            "heart_history": (["hypertension", "diabetes"], "tansiyon ile seker, onlari soyledim zaten"),
            "high_cholesterol": ("no", "bilmiyorum kizim, doktor bi sey demedi"),
            "medicine_list": (
                "glifor, tansiyon hapı",
                "dedim ya kizim glifor bi de tansiyon hapi, kutusu evde",
            ),
        }
        seen: dict[str, Any] = {}
        state = await answer_rest(client, sid, state, replies, seen=seen)
        assert "high_cholesterol" in seen, list(seen)
        state = await _edit(client, sid, state, "high_cholesterol", "bilmiyorum, doktor bisey demedi")
        state = await answer_rest(client, sid, state, {}, tag="b")
        state = await _confirm_all(client, sid, state)
        rows = {
            i["item_id"]: i for sec in (await patient_summary(client, sid))["sections"] for i in sec["items"]
        }
        assert rows["high_cholesterol"]["status"] == "unknown", rows["high_cholesterol"]


P2_STORY = [
    "basim agriyo hocam 10 gundur gecmiyo",
    "sabah kalkinca daha cok oluyo, egilince de artiyo. gittikce kotulesiyo yani",
]


async def test_m9_an_edit_naming_another_item_records_it_as_told(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        for n, text in enumerate(P2_STORY):
            state = await say(client, sid, text=text, done=n == len(P2_STORY) - 1)
        state = await answer_rest(client, sid, state, {})
        assert "ha_nausea" not in origins(state), origins(state)
        # P2 edited "Baş ağrısıyla kusma: Hayır" so; here the told progression carries the same words
        state = await _edit(
            client, sid, state, "ha_progressive", "evet, kusmadim ama sabahlari biraz midem bulaniyo"
        )
        told = {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}
        assert told.get("ha_nausea") == "yes", (state["screen"], told, state.get("edit_results"))


# ------------------------------------------------------------------ M4, m5 a parent's story (P7)

P7_STORY = [
    "merhaba oglum icin yaziyorum 16 yasinda. dun aksamdan beri karni agriyor once gobek etrafindaydi "
    "simdi sag alt tarafa kaydi",
    "iki kere kusdu sabahtan beri hic birsey yemedi istahi yok. atesi de var biraz 37.8 olctuk. yururken "
    "de agriyor diyor",
]


async def test_m5_a_parent_s_story_gives_the_age_the_fever_and_an_informant_flag(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        for n, text in enumerate(P7_STORY):
            state = await say(client, sid, text=text, done=n == len(P7_STORY) - 1)
        seen: dict[str, Any] = {}
        state = await answer_rest(client, sid, state, {}, seen=seen)
        told = {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}
        assert told.get("age_years") == 16, told
        assert told.get("fever_present") == "yes" or seen.get("fever_present"), (told, seen)
        assert told.get("fever_max") == 37.8, told
        assert "sex" not in told  # never inferred from "oğlum" silently
        state = await _confirm_all(client, sid, state)
        body = await staff(client, sid, staff_headers)
        assert body["informant"] == "proxy"
        assert "kendi sözleriyle" not in body["story_text_tr"], body["story_text_tr"]


async def test_m9_the_read_back_shows_the_site_note_never_diger(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p1(client, staff_headers)
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert "pain_sites" in pending, list(pending)
        state = await _edit(client, sid, state, "pain_sites", "bogaz")
        state = await _confirm_all(client, sid, await answer_rest(client, sid, state, {}, tag="b"))
        readback = (await patient_summary(client, sid))["readback_text_tr"]
        assert "Ağrının yeri: diğer" not in readback, readback
        assert "boğaz" in readback or "bogaz" in readback, readback


# ------------------------------------------------------------------ m11, m12 staff text and patient summary


async def test_m11_the_staff_story_names_diabetes_once(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        for n, text in enumerate(P3_STORY):
            state = await say(client, sid, text=text, done=n == len(P3_STORY) - 1)
        replies: dict[str, Reply] = {
            "heart_history": (["hypertension", "diabetes"], "tansiyon ile seker, onlari soyledim zaten"),
            "medicine_list": (
                "glifor, tansiyon hapı",
                "dedim ya kizim glifor bi de tansiyon hapi, kutusu evde",
            ),
        }
        state = await _confirm_all(client, sid, await answer_rest(client, sid, state, replies))
        state = await _confirm_all(client, sid, await answer_rest(client, sid, state, {}, tag="b"))
        text = (await staff(client, sid, staff_headers))["story_text_tr"].casefold()
        said = next(x for x in text.split(". ") if x.startswith("diyabet") or "diyabet (" in x)
        assert said.count("şeker hastalığı") == 1 and said.count("yüksek tansiyon") == 1, said


P4_STORY = [
    "merhaba, kucuklugumden beri astimim var. son zamanlarda cok kotu, geceleri hiriltiyla uyaniyorum "
    "haftada 3 gece falan oluyo",
    "ventolini cok kullaniyorum artik haftada 5 kere falan. turuncu olani biraktim bi ara, ilac olarak "
    "sadece ventolin var yani. yurtta oda arkadasimin kedisi var ondan da tetikleniyo bence",
    "bu sene acile bi kere gittim zaten, kortizon hap verdiler o zaman bi kac gun ictim",
]


async def test_m12_an_allergy_edit_reads_the_same_for_the_patient_and_staff(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
        for n, text in enumerate(P4_STORY):
            state = await say(client, sid, text=text, done=n == len(P4_STORY) - 1)
        told = {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}
        replies: dict[str, Reply] = {"allergies": ("yes", "ilaca yok. kedi dokunuyo sadece dedim ya")}
        state = await answer_rest(client, sid, state, replies)
        told |= {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}
        # M4: the story's asthma details wait as told facts
        for item, value in (
            ("night_waking_per_week", 3),
            ("controller_inhaler", "no"),
            ("oral_steroid_12m", "yes"),
        ):
            assert told.get(item) == value, (item, told)
        state = await _edit(client, sid, state, "allergy_list", "Kedi; ilaca alerjim yok")
        state = await _confirm_all(client, sid, await answer_rest(client, sid, state, {}, tag="b"))
        own = {
            i["item_id"]: i for sec in (await patient_summary(client, sid))["sections"] for i in sec["items"]
        }
        rows = {
            i["item_id"]: i
            for sec in (await staff(client, sid, staff_headers))["sections"]
            for i in sec["items"]
        }
        assert "ilaca alerjim yok" in own["allergy_list"]["value_tr"], own["allergy_list"]
        assert "ilaca alerjim yok" in rows["allergy_list"]["value_tr"], rows["allergy_list"]
