"""RB-22 over the API: the follow prompts in order (owner decision 111: the story, prompt 1, the complaint's
red-flag questions, then prompt 2 in the story opened again), skipped when the story already told their
covers, logged with the turn that answers them. The shipped file is signed and on; ``follow_prompts_on`` lets
PackRegistry.load read it (tests/conftest.py keeps it off for the other API tests)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.conftest import client_for, make_settings
from tests.pod import PodInference, case
from tests.stubs import network
from tests.test_narrative_first import at_narrative, fact, safe_value, say
from tests.test_previsit_flow import gen

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = [pytest.mark.integration, pytest.mark.follow_prompts_on]
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
OVERLAYS = PACKS.parent / "overlays"


async def _app(db_url, tmp_path, issuer, inference):
    from onvizit_api.app import create_app

    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    app = create_app(
        make_settings(db_url, tmp_path, packs_dir=str(PACKS), decision_model=False),
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    return app, net


@pytest.fixture
async def shipped_app(db_url, tmp_path, issuer, inference):
    app, net = await _app(db_url, tmp_path, issuer, inference)
    yield app
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def _answer_until_story(client, sid: str, state: dict, registry) -> tuple[dict, list[str]]:
    """Answer each question "no" or its first option until the story opens again (or the questions end)."""
    asked: list[str] = []
    while state["screen"] == "question":
        assert len(asked) < 80
        q = state["question"]
        asked.append(q["item_id"])
        body = {
            "item_id": q["item_id"],
            "value": safe_value(q),
            "mode": "typed",
            "client_ts": f"f{len(asked)}",
        }
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    return state, asked


async def test_story_prompt_one_red_flags_then_prompt_two(shipped_app, staff_headers, inference):
    registry = shipped_app.state.services.registry
    pack = registry.pack("dahiliye")
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik")]
        n = (await say(client, sid, text="Halsizlik.")).json()["narrative"]
        assert n["open"] and n["follow_prompt"]["n"] == 1
        assert n["follow_prompt"]["text_tr"].startswith("Şikâyetiniz başladığından beri")
        inference.extract_facts = []
        n = (await say(client, sid, text="Bilmiyorum.")).json()["narrative"]
        assert n["follow_prompt"] is None  # prompt 2 waits for the red flags
        state = (await say(client, sid, done=True)).json()
        state, asked = await _answer_until_story(client, sid, state, registry)
        assert state["screen"] == "narrative" and state["narrative"]["follow_prompt"]["n"] == 2
        red = [i for i in asked if pack.items[i].red_flag]
        assert red  # the complaint's red-flag questions came before prompt 2
        assert state["narrative"]["follow_prompt"]["text_tr"].startswith("Bilinen bir hastalığınız")
        n = (await say(client, sid, text="Yok.")).json()["narrative"]
        assert n["follow_prompt"] is None


async def test_a_story_that_told_the_course_skips_prompt_one(shipped_app, staff_headers, inference):
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik"), fact("severity", 6)]
        state = (await say(client, sid, text="Üç gündür halsizim, çok kötü, ona altı veririm.")).json()
        assert state["narrative"]["follow_prompt"] is None  # prompt 1 told; prompt 2 after the red flags


async def test_the_shipped_signed_prompts_ask_prompt_1_when_the_story_leaves_it_untold(
    shipped_app, staff_headers, inference
):
    """Owner decision 111: the shipped follow prompts are signed and on; prompt 1 follows a bare story."""
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = [fact("chief_complaint", "Halsizlik")]
        n = (await say(client, sid, text="Halsizlik.")).json()["narrative"]
        assert n["open"] and n["follow_prompt"] is not None
        assert n["follow_prompt"]["text_tr"].startswith("Şikâyetiniz başladığından beri")


async def test_a_pod_session_with_the_shipped_prompts_ends_in_a_complete_record(pod_factory):
    """Shipped config end to end: story, prompt 1, the red flags, prompt 2, the questions, the story check,
    and the hospital's row written, filled, with the complaint the story gave."""
    one = case(gen(), "dahiliye", age=58, sex="M")
    double = PodInference(texts="lane")
    pod = pod_factory(one, inference=double)
    pack = pod.app.state.services.registry.pack("dahiliye")
    sid, state = await pod.begin(one.person.tc)
    assert state["screen"] == "narrative"
    double.extract_facts = [fact("chief_complaint", "Halsizlik")]
    n = (await say(pod.client, sid, text="Halsizlik.")).json()["narrative"]
    assert n["follow_prompt"]["n"] == 1
    double.extract_facts = []
    state = (await say(pod.client, sid, text="Bilmiyorum.", done=True)).json()
    state = await pod.drive(sid, state)
    assert state["screen"] == "narrative" and state["narrative"]["follow_prompt"]["n"] == 2
    assert any(pack.items[i].red_flag for i in pod.asked)  # the red flags came before prompt 2
    asked_before = len(pod.asked)
    state = await pod.drive(sid, (await say(pod.client, sid, text="Yok.", done=True)).json())
    assert len(pod.asked) > asked_before  # the normal questions continued after prompt 2
    assert state["screen"] == "story"
    story = (await pod.story(sid)).json()
    r = await pod.decide(sid, story["story_sha256"])
    assert r.status_code == 200 and r.json()["screen"] == "done"
    await pod.settle()
    row = await pod.row(one.person.tc)
    assert (row["status"], row["department_code"]) == ("filled", "dahiliye")
    assert "Halsizlik" in json.dumps(json.loads(row["content_json"]), ensure_ascii=False)


async def test_prompt_two_never_opens_before_the_told_movement_check_sim_r26_n1(
    shipped_app, staff_headers, inference
):
    """Sim review r26 N1 (P8, rules-only reading): "bebek kıpırdamıyo" at 34 weeks is pre-alerted at the
    story turn; prompt 2 never opens the story before the movement check, and RED comes first."""
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="kadin_dogum")
        inference.extract_facts = []
        text = "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo çok korkuyorum"
        state = (await say(client, sid, text=text)).json()
        assert (state["narrative"].get("follow_prompt") or {}).get("n") != 2
        assert state["screen"] == "question"  # the story closed on the red flag and stays closed
        replies = {"pregnancy": "evet 34 haftalık", "preg_reduced_movements": "azalmak değil hiç kıpırdamıyo"}
        asked: list[str] = []
        while state["screen"] == "question":
            assert len(asked) < 10, asked
            item = state["question"]["item_id"]
            asked.append(item)
            body = {"item_id": item, "value": "yes", "mode": "typed", "client_ts": f"t{len(asked)}"}
            body["text"] = replies.get(item, "evet")
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        assert "preg_reduced_movements" in asked and state["screen"] in {"red_core", "red"}, (
            asked,
            state["screen"],
        )


async def test_the_follow_answers_are_read_for_their_covers_sim_r26_n3(shipped_app, staff_headers, inference):
    """Sim review r26 N3 (rules-only, the round's real answers): prompt 1's "orta şiddette" is the told
    verbal severity; prompt 2's "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım" tells no illness, no
    medicine and no operation, so none is asked again cold, and none of it joins the complaint."""
    registry = shipped_app.state.services.registry
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="dahiliye")
        inference.extract_facts = []
        n = (await say(client, sid, text="son zamanlarda çok halsizim, yorgunum")).json()["narrative"]
        assert n["follow_prompt"]["n"] == 1
        state = (
            await say(client, sid, text="iki haftadır böyle, giderek arttı, orta şiddette", done=True)
        ).json()
        told = {p["item_id"]: p.get("value") for p in state["pending_confirmations"]}
        assert told.get("severity_verbal") == "orta", told
        state, asked = await _answer_until_story(client, sid, state, registry)
        assert state["narrative"]["follow_prompt"]["n"] == 2
        text = "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım"
        state = (await say(client, sid, text=text, done=True)).json()
        told = {p["item_id"]: p.get("value") for p in state["pending_confirmations"]}
        background = {"chronic_illness", "current_medicines", "previous_surgery"} - set(asked)
        assert "previous_surgery" in background, asked
        assert {i: told.get(i) for i in background} == dict.fromkeys(background, "no"), told
        complaint = next(p for p in state["pending_confirmations"] if p["item_id"] == "chief_complaint")
        assert "hastalığım" not in complaint["value_tr"], complaint
        state, later = await _answer_until_story(client, sid, state, registry)
        assert not background & set(later), later


@pytest.mark.parametrize(
    ("dept", "story", "first", "second"),
    [
        (
            "kardiyoloji",
            "son zamanlarda çarpıntım oluyor",
            "bir aydır, haftada birkaç kere oluyor, hafif",
            "tiroidim var, levotiron içiyorum, ameliyat olmadım",
        ),
        (
            "dermatoloji",
            "kollarımda kaşıntılı kızarıklık var",
            "bir haftadır, kaşıntı orta şiddette",
            "astımım var, ventolin kullanıyorum, ameliyat olmadım",
        ),
    ],
    ids=["cardiac", "skin"],
)
async def test_an_illness_clause_never_tells_an_operation_sim_r27_n10(
    shipped_app, staff_headers, inference, dept, story, first, second
):
    """Sim review r27 N10 (P20, P23, the round's real answers): the cue fill reads "tiroidim var" as the
    illness; its "var" is never an operation, so "ameliyat olmadım" is the told "no" operation."""
    registry = shipped_app.state.services.registry
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept=dept)
        inference.extract_facts = []
        n = (await say(client, sid, text=story)).json()["narrative"]
        # Owner final on the 218 side effects (CI 51944787337 finding 6): prompt 1 covers the onset, a
        # RED-rule input in kardiyoloji since decision 218, so the signed exclusion keeps it out there; the
        # onset is asked by tap. The patient's next words are then more of the story.
        assert (n["follow_prompt"] or {}).get("n") == (None if dept == "kardiyoloji" else 1)
        state = (await say(client, sid, text=first, done=True)).json()
        state, asked = await _answer_until_story(client, sid, state, registry)
        assert state["narrative"]["follow_prompt"]["n"] == 2
        state = (await say(client, sid, text=second, done=True)).json()
        told = {p["item_id"]: p.get("value") for p in state["pending_confirmations"]}
        assert told.get("previous_surgery") == "no", told
        state, later = await _answer_until_story(client, sid, state, registry)
        assert "previous_surgery" not in later and "surgery_list" not in later, later


@pytest.mark.parametrize("signed", [True, False], ids=["signed-on", "unsigned"])
async def test_a_told_verbal_severity_is_read_back_with_the_number_question_sim_r27_n12(
    db_url, tmp_path, issuer, inference, staff_headers, signed
):
    """Sim review r27 N12 (owner decision 2026-12-21, option b): after "orta şiddette" told to prompt 1,
    the 0-10 question is asked with the read-back line (signed and switched on), never cold; the number
    answers it and the told verbal severity stays recorded. Unsigned: the signed question as before."""
    from onvizit_protocols import compiler as protocols_compiler

    from onvizit_api import severity_readback as sr
    from onvizit_api.app import create_app
    from tests.test_severity_readback import _signed, _unsigned

    path = _signed(tmp_path) if signed else _unsigned(tmp_path)
    registry = protocols.PackRegistry.load(PACKS)
    net = network(issuer, inference)
    settings = make_settings(
        db_url,
        tmp_path,
        packs_dir=str(PACKS),
        decision_model=False,
        severity_readback=True,
        severity_readback_path=str(path),
    )
    app = create_app(
        settings,
        engine=protocols.SessionEngine(registry),
        registry=registry,
        http_client=net,
        telemetry=False,
    )
    try:
        async with client_for(app) as client:
            sid = await at_narrative(client, staff_headers, dept="dahiliye")
            inference.extract_facts = []
            await say(client, sid, text="son zamanlarda çok halsizim, yorgunum")
            state = (
                await say(client, sid, text="iki haftadır böyle, giderek arttı, orta şiddette", done=True)
            ).json()
            told = {p["item_id"]: p.get("value") for p in state["pending_confirmations"]}
            assert told.get("severity_verbal") == "orta", told
            n = 0
            while state["screen"] == "question" and state["question"]["item_id"] != "severity":
                n += 1
                assert n < 60, state["question"]["item_id"]
                q = state["question"]
                body = {
                    "item_id": q["item_id"],
                    "value": safe_value(q),
                    "mode": "typed",
                    "client_ts": f"s{n}",
                }
                state = (await client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
            q = state["question"]
            assert q["item_id"] == "severity"
            if signed:
                assert q["text_tr"].startswith(
                    "Şikâyetinizin sizi orta derecede rahatsız ettiğini söylemiştiniz."
                )
                assert q["readback"] == "severity_verbal"
                # Owner decisions 103, 120: the filled line is a signed text with Viva's clip (the test
                # stack ships every Turkish clip), keyed by its text hash.
                sha = protocols_compiler.clip_sha256(protocols_compiler.normalise_clip_text(q["text_tr"]))
                assert q["clip_url"] == f"/api/v1/clips/{sha}.mp3" and q["speaker"] == "viva"
                assert q["clip_sha256"] == sha
            else:
                assert q["text_tr"] == registry.pack("dahiliye").items["severity"].text_tr
                assert "readback" not in q
            body = {"item_id": "severity", "value": 6, "mode": "typed", "client_ts": "sev"}
            state = (await client.post(f"/api/v1/sessions/{sid}/answers", json=body)).json()
            r = await client.get(f"/api/v1/sessions/{sid}/state")
            state = r.json()
            told = {p["item_id"]: p.get("value") for p in state["pending_confirmations"]}
            assert told.get("severity_verbal") == "orta", told  # still recorded, checked at the end
            assert sr.SEVERITY_ITEM not in told
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()


async def test_kardiyoloji_asks_the_onset_and_severity_by_their_own_questions_without_prompt_1(
    shipped_app, staff_headers, inference
):
    """Owner final (CI 51944787337 finding 6): with prompt 1 excluded in kardiyoloji (decision 218 made the
    onset a RED-rule input), nothing covers the onset or the severity in the story, so each is asked by its
    own question (never told, never skipped)."""
    registry = shipped_app.state.services.registry
    async with client_for(shipped_app) as client:
        sid = await at_narrative(client, staff_headers, dept="kardiyoloji")
        inference.extract_facts = []
        n = (await say(client, sid, text="son zamanlarda çarpıntım oluyor")).json()["narrative"]
        assert n["follow_prompt"] is None
        state = (await say(client, sid, text="Başka yok.", done=True)).json()
        questions: dict[str, dict] = {}
        for _ in range(3):
            state, asked = await _answer_until_story(client, sid, state, registry)
            questions |= {i: {} for i in asked}
            if state["screen"] != "narrative":
                break
            state = (await say(client, sid, text="Başka yok.", done=True)).json()
        assert {"onset", "severity"} <= set(questions), sorted(questions)
