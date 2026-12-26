"""Simulation round 17 (rules only) over the API with the real engine and content/packs: the record.
Each case replays the quoted replies of the round-17 transcripts.

- C1: "aile hekimi largopen verdi onu içiyorum hala": the family doctor ("aile hekimi") is not a
  relative. Largopen is kept, whether it is said in the story, to the list question or in an end-check
  edit, and the staff view carries the signed "Doktor dikkatine" penicillin group line. "fısfıs" is the
  form of the inhaler beside it, never an entry of its own.
- M7: the staff row of an episodic severity reads "Şu an 0/10, en kötü 7/10"; m3: "4 5 ay" is read back
  "4-5 ay önce"; M9: the read-back names the told complaint before a mild belly pain asked about, and
  the complaint is written out ("taş gibi oturuyor") without a lone "kalkınca".
- M3: a nameless pill said beside a named medicine ("tansiyonum var, hap iciyrum adini bilmiyrum", then
  "ator") is a told medicine to clarify: the booth asks for its name during the questions.

The extraction stub reads nothing: what reaches the views is the rules'.
"""

from __future__ import annotations

from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.flows import patient_summary
from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_capture import events
from tests.test_medicine_clarify_api import staff
from tests.test_r12_told import Reply, answer_rest

pytestmark = pytest.mark.integration
make_app = redflag.make_app

STORY = [
    "merhaba, kucuklukten beri astimim var. son zamanlar cok sıkıştırıyo ozellikle geceleri, nefesim "
    "daralıyo hırıltı oluyo uyanıyorum",
    "mavi fısfısı kullanıyom ventalin, eskiden ayda bir iki kere lazım olurdu simdi haftada 4 5 kere "
    "sıkıyorum. bi de babaannemin pisiği var ona gidince hemen tıkanıyorum, ev tozu da yapıyo",
]
STORY_LARGOPEN = "bi de geçen hafta boğazım ağrıyodu aile hekimi largopen verdi onu içiyorum hala"
ALLERGY_REPLY = "penisiline var, kurdeşen döktürüyo. bi de parfüm yumuşatıcı kokusu öksürtüyo beni"
LIST_REPLY = (
    "ventalin fısfıs. bi de geçen hafta boğazım ağrıyodu aile hekimi largopen verdi onu içiyorum hala"
)
EDIT_REPLY = "ventalin mavi fısfıs, bi de largopen (aile hekimi boğaz için verdi, hala içiyorum)"


async def _p6(client, staff_headers, path: str) -> tuple[str, dict[str, Any]]:
    sid, _ = await at_narrative(client, staff_headers, "gogus_hastaliklari")
    turns = STORY + ([STORY_LARGOPEN] if path == "story" else [])
    for n, text in enumerate(turns):
        state = await say(client, sid, text=text, done=n == len(turns) - 1)
    listed = "ventalin fısfıs" if path == "edit" else LIST_REPLY
    replies: dict[str, Reply] = {
        "allergies": ("yes", ALLERGY_REPLY),
        "medicine_list": (listed, listed),
    }
    if path != "story":
        replies["current_medicines"] = ("yes", "ventalin kullanıyorum")
    state = await answer_rest(client, sid, state, replies)
    if state["screen"] == "confirm":
        decisions = [
            {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": EDIT_REPLY}}
            if path == "edit" and f["item_id"] == "medicine_list"
            else {"fact_id": f["fact_id"], "decision": "confirm"}
            for f in state["pending_confirmations"]
        ]
        if path == "edit":
            assert any(f["item_id"] == "medicine_list" for f in state["pending_confirmations"]), state[
                "pending_confirmations"
            ]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        state = r.json()
        # Pack revision 16 (item 13): a list confirmed at the end check sets the allergy-clash marker there,
        # which asks the current-reaction questions (pack revision 15 item 1) before the summary.
        state = await answer_rest(client, sid, state, {}, tag="x")
    return sid, state


@pytest.mark.parametrize("path", ["story", "list", "edit"])
async def test_c1_family_doctor_largopen_reaches_the_staff_view(make_app, staff_headers, inference, path):
    app = make_app()
    async with client_for(app) as client:
        sid, state = await _p6(client, staff_headers, path)
        assert state["screen"] == "summary", state["screen"]
        body = await staff(client, sid, staff_headers)
        handoff = body["handoff"]
        lists = {x["item_id"]: x for x in handoff["lists"]}
        entries = (lists.get("medicine_list") or {}).get("entries") or []
        names = [e.get("name") for e in entries]
        assert "Largopen" in names, lists
        said = [(e.get("said") or "").casefold() for e in entries]
        assert not any(s.strip() in ("fısfıs", "fisfis") for s in said), entries
        checks = [p["text_tr"] for p in handoff["prompts"] if p["code"] == "medicine_check"]
        assert any(
            "Largopen" in t and t.startswith("Doktor dikkatine") and "penisilin" in t.casefold()
            for t in checks
        ), handoff["prompts"]


# ------------------------------------------------------------------ M3 a nameless pill beside a named one

P1_STORY = [
    "merhaba. birkac aydur merdiven cikarken bogrum sikisiyi, tas gibi oturiyi. durunca geciyi. "
    "kardiyolojiye gel dediler geldum",
    "tansiyonum var, hap iciyrum adini bilmiyrum. 40 senedir sigara iciyrum. "
    "nefesum da biraz daraliyi yokusta",
    "bi de kolestrol ilaci ator veriler onu da iciyrum",
]


async def test_m3_the_nameless_pill_beside_ator_is_asked_about(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        for n, text in enumerate(P1_STORY):
            state = await say(client, sid, text=text, done=n == len(P1_STORY) - 1)
        assert state["screen"] == "question"
        asked = [state["question"]["item_id"]]
        k = 0
        while state["screen"] == "question" and asked[-1] != "medicine_list":
            k += 1
            assert k < 80
            q = state["question"]
            body = {
                "item_id": q["item_id"],
                "value": redflag.safe_value(q),
                "mode": "typed",
                "client_ts": f"m{k}",
            }
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
            if state["screen"] == "question":
                asked.append(state["question"]["item_id"])
        assert "medicine_list" in asked, asked
        requested = [
            e.payload
            for e in await events(app, sid)
            if e.type == "told_check_requested" and e.payload.get("item_id") == "medicine_list"
        ]
        assert requested and requested[0].get("reason") == "medicine_clarify", requested


# ------------------------------------------------------------------ M6 every told condition in the list


async def test_m6_the_told_illness_list_keeps_hypertension_and_cholesterol(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        for n, text in enumerate(P1_STORY):
            state = await say(client, sid, text=text, done=n == len(P1_STORY) - 1)
        shown = [
            (f["item_id"], f.get("value_tr"), f.get("origin"))
            for f in state["pending_confirmations"]
            if f["item_id"] in ("chronic_illness_list", "hypertension", "high_cholesterol", "chronic_illness")
        ]
        listed = " ".join(str(v) for i, v, _ in shown if i == "chronic_illness_list").casefold()
        assert "tansiyon" in listed and "kolesterol" in listed, shown


async def _confirm_all(client, sid: str, state: dict[str, Any]) -> dict[str, Any]:
    if state["screen"] == "confirm":
        decisions = [{"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]]
        r = await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        assert r.status_code == 200, r.text
        state = r.json()
    return state


# ------------------------------------------------------------------ M7, m3 severity and onset as said


@pytest.mark.parametrize(
    ("dept", "story", "reply", "shown"),
    [
        (
            "kardiyoloji",
            "merhaba. birkac aydur merdiven cikarken bogrum sikisiyi, durunca geciyi",
            (0, "simdi yok ama merdivende 6 7 olur"),
            "Şu an 0/10, en kötü 7/10",
        ),
        (
            "gogus_hastaliklari",
            STORY[0],
            (3, "şu an 3 ama gece olunca 7 8 oluyo"),
            "Şu an 3/10, en kötü 8/10",
        ),
    ],
)
async def test_m7_staff_read_the_severity_now_and_at_worst(
    make_app, staff_headers, inference, dept, story, reply, shown
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        state = await say(client, sid, text=story, done=True)
        state = await _confirm_all(client, sid, await answer_rest(client, sid, state, {"severity": reply}))
        body = await staff(client, sid, staff_headers)
        rows = {i["item_id"]: i for sec in body["sections"] for i in sec["items"]}
        assert rows["severity"]["value_tr"].startswith(shown), rows["severity"]
        # the patient's own rows keep the signed wording
        patient = await patient_summary(client, sid)
        own = {i["item_id"]: i for sec in patient["sections"] for i in sec["items"]}
        assert "en kötü" not in own["severity"]["value_tr"], own["severity"]


@pytest.mark.parametrize(
    "story,replies",
    [
        # Kit 3f.2e: onset is one question; a range told in the story is the onset (signed bucket) ...
        ("merhaba. 4 5 aydir merdiven cikarken bogrum sikisiyi, durunca geciyi", {}),
        # ... and so is a range said to the onset question (the words kept as its note).
        ("merhaba. merdiven cikarken bogrum sikisiyi, durunca geciyi", {"onset": ("months", "4 5 ay oldi")}),
    ],
)
async def test_m3_minor_the_onset_range_is_read_back(make_app, staff_headers, inference, story, replies):
    """C-TRAIN (v1.0.0 hotfix): the range told reads back as told, never the bucket's words; the stored
    onset stays the signed bucket."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text=story, done=True)
        state = await answer_rest(client, sid, state, replies)
        await _confirm_all(client, sid, state)
        summary = await patient_summary(client, sid)
        readback = summary["readback_text_tr"]
        assert "Şikâyetiniz 4-5 ay önce başladı" in readback, readback
        assert "birkaç ay önce ya da daha da önce" not in readback, readback
        onset = [
            i for sec in summary["sections"] for i in sec.get("items") or [] if i.get("item_id") == "onset"
        ]
        assert [o["value_tr"].split(" (")[0] for o in onset] == ["Birkaç ay önce ya da daha da önce"]


# ------------------------------------------------------------------ M9 read-back order and the complaint

P8_STORY = [
    "merhaba doktor. ben su cok icmek, yani iki ay. cok su icmek, hep susamak",
    "tuvalet cok gitmek, gece de kalkmak. iki uc defa. cok yorgun olmak, mafi guc",
    "kilo vermek, alti kilo yani. pantolon bol olmak. biraz agri da var",
    "babam da seker hastasi. sukran",
]


async def test_m9_the_read_back_names_the_told_complaint_before_the_belly_pain(
    make_app, staff_headers, inference
):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "dahiliye")
        for n, text in enumerate(P8_STORY):
            state = await say(client, sid, text=text, done=n == len(P8_STORY) - 1)
        replies: dict[str, Reply] = {
            "pain_sites": (["karin"], "karin, biraz"),
            "polyuria": ("yes", "evet"),
            "polydipsia": ("yes", "evet"),
            "abdominal_pain": ("yes", "biraz"),
        }
        await _confirm_all(client, sid, await answer_rest(client, sid, state, replies))
        readback = (await patient_summary(client, sid))["readback_text_tr"]
        first = readback.split(".")[0].casefold()
        assert "su içme" in first and "idrar" in first, readback
        if "karın ağrısı" in first:
            assert first.index("karın ağrısı") > first.index("su içme"), readback


async def test_m9_the_complaint_is_written_out_without_a_fragment(make_app, staff_headers, inference):
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        state = await say(client, sid, text=P1_STORY[0], done=True)
        complaint = next(
            f["value_tr"] for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"
        )
        assert "taş gibi oturuyor" in complaint, complaint
        sid, _ = await at_narrative(client, staff_headers, "beyin_cerrahisi")
        turns = ["basim catliyo 5 gundur", "sabahlari daha kotu oluyo, kalkinca"]
        for n, text in enumerate(turns):
            state = await say(client, sid, text=text, done=n == len(turns) - 1)
        complaint = next(
            f["value_tr"] for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"
        )
        # the fragment never stands alone: it stays with its clause ("sabahları daha kötü oluyor, kalkınca")
        assert "gündür, kalkınca" not in complaint and "kalkinca" not in complaint, complaint
        assert "sabahları daha kötü oluyor, kalkınca" in complaint, complaint
