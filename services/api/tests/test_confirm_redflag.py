"""Live-simulation regressions (sim review 2026-12-11) over the API with the real engine and
content/packs: the end check over several story facts for one item (C1, M1), edits in the
patient's own words (C2), red flags told in the story (C5) and the narrative block (m3, m4)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for, make_settings
from tests.flows import give_consent, start
from tests.stubs import network

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


@pytest.fixture
async def make_app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    created = []

    def factory(**overrides: Any):
        registry = protocols.PackRegistry.load(PACKS)
        net = network(issuer, inference)
        settings = {"packs_dir": str(PACKS), "decision_model": False, **overrides}
        app = create_app(
            make_settings(db_url, tmp_path, **settings),
            engine=protocols.SessionEngine(registry),
            registry=registry,
            http_client=net,
            telemetry=False,
        )
        created.append((app, net))
        return app

    yield factory
    for app, net in created:
        await app.state.services.rank_plans.close()
        await app.state.services.db_engine.dispose()
        await net.aclose()


def fact(item_id: str, value: Any) -> dict[str, Any]:
    return {"item_id": item_id, "value": value, "spans": [{"start": 0, "end": 5}], "label_tr": "x"}


async def at_narrative(client, staff_headers, dept: str = "genel") -> tuple[str, dict[str, Any]]:
    sid = await start(client, staff_headers, booked_department=dept)
    await give_consent(client, sid)
    r = await client.post(f"/api/v1/sessions/{sid}/department", json={"code": dept})
    assert r.status_code == 200, r.text
    assert r.json()["screen"] == "narrative"
    return sid, r.json()


async def say(client, sid: str, **body: Any) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/narrative", json={"source": "typed", **body})
    assert r.status_code == 200, r.text
    return r.json()


def safe_value(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][0]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") if q.get("min") is not None else 1
    return "Ek bilgim yok."


async def answer_all(client, sid: str, state: dict[str, Any], tag: str) -> dict[str, Any]:
    n = 0
    while state["screen"] == "question":
        n += 1
        assert n < 80
        q = state["question"]
        body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"{tag}{n}"}
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state


async def confirm(client, sid: str, decisions: list[dict[str, Any]]) -> Any:
    return await client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})


def confirm_all(state: dict[str, Any], **edits: dict[str, Any]) -> list[dict[str, Any]]:
    """What the patient UI sends: a decision for every listed fact (``edits`` by item id)."""
    out = []
    for f in state["pending_confirmations"]:
        if f["item_id"] in edits:
            out.append({"fact_id": f["fact_id"], "decision": "edit", "value": edits[f["item_id"]]})
        else:
            out.append({"fact_id": f["fact_id"], "decision": "confirm"})
    return out


async def summary_items(client, sid: str) -> dict[str, dict[str, Any]]:
    summary = (await client.get(f"/api/v1/sessions/{sid}/summary")).json()
    return {i["item_id"]: i for s in summary["sections"] for i in s["items"]}


async def three_turn_story(client, sid: str, inference) -> dict[str, Any]:
    """The live Karadeniz/grumpy pattern: three complaint fragments, pain yes, yes, then "no"."""
    inference.extract_facts = [fact("chief_complaint", "belim ağrıyor"), fact("pain_present", "yes")]
    await say(client, sid, text="belim agriyo")
    inference.extract_facts = [fact("chief_complaint", "sağ bacağa vuruyor"), fact("pain_present", "yes")]
    await say(client, sid, text="sag bacaa vuruyo")
    inference.extract_facts = [fact("chief_complaint", "ayak uyuşuyor"), fact("pain_present", "no")]
    await say(client, sid, text="simdi agri yok ama ayak uyusuyo")
    return await say(client, sid, done=True)


# ------------------------------------------------------------------ C1 / M1


async def test_confirm_all_over_several_story_facts_per_item_succeeds(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        state = await three_turn_story(client, sid, inference)
        state = await answer_all(client, sid, state, "a")
        assert state["screen"] == "confirm"
        items = [f["item_id"] for f in state["pending_confirmations"]]
        assert items.count("chief_complaint") == 1 and items.count("pain_present") == 1
        by_item = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert by_item["chief_complaint"]["value_tr"] == "belim ağrıyor, sağ bacağa vuruyor, ayak uyuşuyor"
        assert by_item["pain_present"]["value"] == "yes" and by_item["pain_present"]["conflict"] is True
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        state = await answer_all(client, sid, r.json(), "b")
        assert state["screen"] == "summary" and state["pending_confirmations"] == []
        items_ = await summary_items(client, sid)
        assert items_["chief_complaint"]["value_tr"] == "belim ağrıyor, sağ bacağa vuruyor, ayak uyuşuyor"
        assert items_["pain_present"]["value_tr"] == "Evet"


async def test_confirm_all_after_a_failed_call_succeeds(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        state = await three_turn_story(client, sid, inference)
        state = await answer_all(client, sid, state, "a")
        listed = state["pending_confirmations"]
        # A stale fact id: refused before anything is written.
        r = await confirm(client, sid, [*confirm_all(state), {"fact_id": "nope", "decision": "confirm"}])
        assert r.status_code == 409 and r.json()["error"]["code"] == "unknown_fact"
        # A typed value that does not fit: only that fact is named, nothing is written.
        bad = confirm_all(state, pain_present={"value": "belki"})
        r = await confirm(client, sid, bad)
        assert r.status_code == 422, r.text
        error = r.json()["error"]
        assert error["code"] == "edit_not_understood"
        assert error["fact_id"] == next(f["fact_id"] for f in listed if f["item_id"] == "pain_present")
        state = (await client.get(f"/api/v1/sessions/{sid}/state")).json()
        assert state["screen"] == "confirm" and state["pending_confirmations"] == listed
        # Words the booth cannot read hold only their own fact (round 2, R2-M1); the rest is recorded.
        complaint_id = next(f["fact_id"] for f in listed if f["item_id"] == "chief_complaint")
        r = await confirm(client, sid, confirm_all(state, chief_complaint={"text": "  "}))
        assert r.status_code == 200, r.text
        [res] = r.json()["edit_results"]
        assert res["fact_id"] == complaint_id and res["status"] == "needs_clarification"
        assert [f["fact_id"] for f in r.json()["pending_confirmations"]] == [complaint_id]
        r = await confirm(client, sid, confirm_all(r.json()))
        assert r.status_code == 200, r.text


async def test_a_vaulted_complaint_and_a_later_fragment_read_as_one(make_app, staff_headers, inference):
    """The complaint filled from the first turn's own words (vaulted) and a fragment the model found
    in a later turn: one fact, shown and summarised as the patient's words in order."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = []
        await say(client, sid, text="basim catliyo")
        inference.extract_facts = [fact("chief_complaint", "gözüm kararıyor")]
        state = await say(client, sid, text="gozum kariyo", done=True)
        [pending] = [f for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"]
        # the filled turn is shown in standard written form (sim review r2 m4); never a vault reference
        assert pending["value_tr"] == "başım çatlıyor, gözüm kararıyor"
        assert pending["value"] == "başım çatlıyor, gözüm kararıyor"
        state = await answer_all(client, sid, state, "a")
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        await answer_all(client, sid, r.json(), "b")
        items = await summary_items(client, sid)
        assert items["chief_complaint"]["value_tr"] == "başım çatlıyor, gözüm kararıyor"


# ------------------------------------------------------------------ C2


async def test_edits_in_the_patients_own_words_are_read_like_answers(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = [
            fact("chief_complaint", "göğsüm ağrıyor"),
            fact("onset", "few_days"),
            fact("pain_sites", ["bel"]),
            fact("current_medicines", "yes"),
        ]
        state = await say(client, sid, text="gogsum agriyo", done=True)
        state = await answer_all(client, sid, state, "a")
        assert state["screen"] == "confirm"
        # A multi-choice edit adds to what the fact held (round 2, R2-M1).
        edits = {
            "onset": {"text": "2 ay önce"},
            "pain_sites": {"text": "gogus ve sol kol"},
            "current_medicines": {"text": "Hayır, düzenli ilaç yok"},
        }
        r = await confirm(client, sid, confirm_all(state, **edits))
        assert r.status_code == 200, r.text
        state = await answer_all(client, sid, r.json(), "b")
        assert state["screen"] == "summary"
        items = await summary_items(client, sid)
        # The onset reads back the amount its edit stated (sim review r3 M3; display only).
        assert items["onset"]["value_tr"] == "2 ay önce"
        # The derived unit and amount follow the same rule as an answer's words.
        assert items["onset_unit"]["value_tr"] == "Ay"
        assert str(items["onset_amount"]["value_tr"]).startswith("2")
        assert items["pain_sites"]["value_tr"] == "Bel, Göğüs, Sol kol"
        assert items["current_medicines"]["value_tr"] == "Hayır"


async def test_an_unreadable_edit_holds_only_its_fact(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chief_complaint", "göğsüm ağrıyor"), fact("onset", "few_days")]
        state = await say(client, sid, text="gogsum agriyo", done=True)
        state = await answer_all(client, sid, state, "a")
        onset_id = next(f["fact_id"] for f in state["pending_confirmations"] if f["item_id"] == "onset")
        r = await confirm(client, sid, confirm_all(state, onset={"text": "mavi bulut"}))
        assert r.status_code == 200, r.text
        [res] = r.json()["edit_results"]
        assert res["status"] == "needs_clarification"
        assert res["fact_id"] == onset_id and res["item_id"] == "onset"
        assert res["unmatched"] == []
        state = r.json()
        r = await confirm(client, sid, confirm_all(state, onset={"text": "dünden beri"}))
        assert r.status_code == 200, r.text
        # "few_days" as told, but the words also state the amount (1 day), which the summary then reads
        # ("1 gün önce"): the result says so, ``applied`` (sim review r8 F16; was ``noted``, r7 R7-M6).
        [res] = r.json()["edit_results"]
        assert res["status"] == "applied" and res["value"] == "few_days"
        assert res["value_tr"] == "1 gün önce"


# ------------------------------------------------------------------ C5


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        ("gastroenteroloji", "dışkım kömür gibi kapkaraydı, aspirin içiyorum", "blood_vomit_stool"),
        ("dahiliye", "iki gündür kara dışkı yapıyorum", "blood_vomit_stool"),
        ("noroloji", "sabah sağ elim tutmadı bardağı düşürdüm ama geçti", "sudden_one_side_weakness"),
        ("noroloji", "dilim ağırlaştı peltek konuşuyordum", "sudden_speech_difficulty"),
    ],
)
async def test_a_red_flag_told_in_any_story_turn_ends_the_story(
    make_app, staff_headers, inference, dept, text, item
):
    """Without any AI wait: the alert match runs on every turn, and the red flag comes next."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, _ = await at_narrative(client, staff_headers, dept)
        inference.extract_facts = [fact("chief_complaint", "halsizim")]
        state = await say(client, sid, text="halsizim")
        assert state["screen"] == "narrative"
        inference.extract_facts = []
        state = await say(client, sid, text=text)
        assert state["narrative"]["closed_reason"] == "red_flag"
        assert state["screen"] == "question" and state["question"]["item_id"] == item


async def test_an_extracted_red_flag_yes_ends_the_story(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = [fact("sudden_one_side_weakness", "yes")]
        state = await say(client, sid, text="sol tarafim bir garip oldu")
        assert state["narrative"]["closed_reason"] == "red_flag"
        assert state["screen"] == "question"
        assert state["question"]["item_id"] == "sudden_one_side_weakness"
        # m4: told in the story, still asked directly.
        covered = {c["item_id"]: c["status"] for c in state["narrative"]["covered"]}
        assert covered["sudden_one_side_weakness"] == "will_ask"


async def test_an_extracted_red_flag_no_does_not_end_the_story(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, "noroloji")
        inference.extract_facts = [fact("sudden_one_side_weakness", "no")]
        state = await say(client, sid, text="basim agriyo, kolum bacagim normal")
        assert state["screen"] == "narrative" and state["narrative"]["closed_reason"] is None


# ------------------------------------------------------------------ m3


async def test_signed_limits_are_shown_before_the_first_turn(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        _, state = await at_narrative(client, staff_headers)
        assert state["narrative"]["turns"] == 0
        assert state["narrative"]["max_turns"] == 4
        assert state["narrative"]["time_left_s"] == 180


# ------------------------------------------------------------------ sim review r2: M4, m4


async def test_story_cues_fill_gating_items_the_model_missed(make_app, staff_headers, inference):
    """R2-M4: "boğrum sıkışıyı" and "40 yıldur sigara içerum" with a cold model: pending facts for
    the patient's check (P2), written in the turn's ``facts_extracted`` event (P15)."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="kardiyoloji")
        inference.extract_facts = []
        text = "merdiven cikarken bogrum sikisiyi. 40 yildur sigara icerum"
        state = await say(client, sid, text=text, done=True)
        pending = {f["item_id"]: f for f in state["pending_confirmations"]}
        assert pending["smoking"]["value"] == "current"
        assert pending["smoking"]["confidence"] == "needs_check"
        # chest pain gates a red-flag module: asked directly first, its story fact still pending
        assert "chest_pain_present" in pending
        assert state["question"]["item_id"] == "chest_pain_present"
        state = await answer_all(client, sid, state, "a")
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
        await answer_all(client, sid, r.json(), "b")
        items = await summary_items(client, sid)
        assert items["smoking"]["value_tr"] == "Evet, içiyorum"


async def test_a_cue_never_overrides_what_the_model_extracted(make_app, staff_headers, inference):
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers, dept="kardiyoloji")
        inference.extract_facts = [fact("smoking", "former")]
        state = await say(client, sid, text="40 yildur sigara icerum", done=True)
        smoking = [f for f in state["pending_confirmations"] if f["item_id"] == "smoking"]
        assert [f["value"] for f in smoking] == ["former"]


async def test_each_story_turn_joins_the_complaint_without_small_talk(make_app, staff_headers, inference):
    """R2-m4: the greeting and identity are left out; a turn the model kept no complaint for is
    still part of the complaint, in standard written form."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = [fact("chief_complaint", "belim ağrıyor")]
        await say(client, sid, text="merhaba. belim agriyo")
        inference.extract_facts = []
        await say(client, sid, text="sag bacagima vuruyo, oturunca kotu")
        state = await say(client, sid, text="merhaba. torunum getirdi", done=True)
        [pending] = [f for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"]
        assert pending["value_tr"] == "belim ağrıyor, sağ bacağıma vuruyor, oturunca kötü"
        assert "txt_" not in str(pending["value"])


async def test_r10_m10_a_vocative_is_never_the_complaint_and_a_later_turn_appends(
    make_app, staff_headers, inference
):
    """Sim review r10 M10: "kızım" addresses the listener in an adult department: never the
    complaint; a later turn with a new site appends to the first turn, never replaces it."""
    async with client_for(make_app()) as client:
        sid, _ = await at_narrative(client, staff_headers)
        inference.extract_facts = []
        await say(client, sid, text="kızım, yemekten sonra yanma oluyor")
        state = await say(client, sid, text="kızım, burda kaburgaların altı da ağrıyor", done=True)
        [pending] = [f for f in state["pending_confirmations"] if f["item_id"] == "chief_complaint"]
        assert pending["value_tr"].startswith("yemekten sonra yanma oluyor")
        assert "kaburgaların altı" in pending["value_tr"]
        assert "kızım" not in pending["value_tr"].casefold()
