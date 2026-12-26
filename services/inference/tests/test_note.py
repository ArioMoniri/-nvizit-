"""RB-27 doctor-note lane: Yakınma and Öykü from confirmed facts, grounded sentence by sentence."""

from __future__ import annotations

import hashlib
import json

import httpx
import pytest

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies, sent_choices, sent_schema
from tests.test_grounding import FACTS, IDENTIFIERS, TEMPLATES

URL = f"{LLM}/chat/completions"
GOOD = {
    "yakinma": {"text": "Zonklayıcı baş şikâyeti", "fact_ids": ["chief_complaint"]},
    "sentences": [
        {"text": "Hasta başının zonkladığını söylüyor.", "fact_ids": ["chief_complaint"]},
        {"text": "Hasta baş dönmesi ve bulantı tarif ediyor.", "fact_ids": ["dizziness", "nausea"]},
        {"text": "Ağrısı sürekli.", "fact_ids": ["pain_frequency"]},
        {"text": "Şeker hastalığı olduğunu belirtiyor.", "fact_ids": ["chronic"]},
    ],
}


def body(**kw):
    b = {
        "session_id": "s-1",
        "facts": FACTS,
        "templates": TEMPLATES,
        "identifiers": IDENTIFIERS,
        "ai_processing_cross_border": True,
        "judge_votes": 0,
    }
    b.update(kw)
    return b


def answers(router, note: dict, judge: str = "evet"):
    """The model double: the note call gets ``note``, every judge call gets ``judge``."""

    def reply(request: httpx.Request) -> httpx.Response:
        sent = json.loads(request.content)
        if sent_choices(sent) is not None:
            return chat_response(judge)
        return chat_response(json.dumps(note, ensure_ascii=False))

    router.post(URL).mock(side_effect=reply)


def test_note_keeps_grounded_model_sentences_and_templates_the_rest(client, router):
    answers(router, GOOD)
    resp = client.post("/internal/note", json=body(), headers=AUTH)
    assert resp.status_code == 200
    out = resp.json()
    assert out["mode"] == "mixed" and out["prompt"] == "note.v2"
    assert out["note"] == {"mode": "mixed", "prompt": "note.v2", "run_id": out["run_id"]}
    assert out["yakinma"]["text"] == "Zonklayıcı baş şikâyeti" and out["yakinma"]["origin"] == "model"
    texts = [s["text"] for s in out["sentences"]]
    assert "Hasta baş dönmesi ve bulantı tarif ediyor." in texts
    # template-only classes come from the signed templates, whatever the model wrote
    for signed in (
        "Ateş olmadığını belirtiyor.",
        "Şu konularda bilmediğini söylüyor: kusma.",
        "Şikâyeti 3 gün önce başlamış.",
        "Düzenli olarak şu ilaçları kullanıyor: metformin 1000 mg.",
        "Şunlara alerjisi olduğunu söylüyor: penisilin.",
        "Hayatının en şiddetli baş ağrısı olduğunu belirtiyor.",
    ):
        assert signed in texts
    # every sentence cites facts; every confirmed fact is stated once
    assert all(s["fact_ids"] and s["origin"] in ("model", "template") for s in out["sentences"])
    assert sorted(i for s in out["sentences"] for i in s["fact_ids"]) == sorted(f["id"] for f in FACTS)
    for s in out["sentences"]:
        assert s["text_sha256"] == hashlib.sha256(s["text"].encode()).hexdigest()
    # the story field: fixed sub-headings in the form's order
    lines = out["oyku"].split("\n")
    assert [line.split(":")[0] for line in lines] == [
        "Şikâyet ve seyir",
        "Eşlik eden belirtiler",
        "Özgeçmiş",
        "İlaçlar",
        "Alerjiler",
    ]
    assert out["oyku_sha256"] == hashlib.sha256(out["oyku"].encode()).hexdigest()
    assert 0 < out["template_share"] < 1
    assert ["fever_present", "no"] in out["fact_polarity"]


def test_the_model_sees_only_the_facts_it_may_word_and_no_identifier(client, router):
    """Sim review r31 F3: the fixed facts (a "no", a "don't know", a red flag, a medicine, an allergy, a
    number) are not sent at all, so the model cannot write a sentence the guards replace by its template;
    the wire schema lets it cite only the facts it was sent."""
    answers(router, GOOD)
    facts = [
        *FACTS,
        {"id": "note", "label_tr": "Not", "value_tr": "Deneme Hasta-001 ile geldim", "polarity": "value"},
    ]
    client.post("/internal/note", json=body(facts=facts), headers=AUTH)
    sent = llm_bodies(router)[0]
    user = json.loads(sent["messages"][1]["content"])
    fixed = {"fever_present", "vomiting", "onset", "medicine_list", "allergy_list", "worst_headache", "note"}
    wordable = [f["id"] for f in facts if f["id"] not in fixed]
    assert [f["id"] for f in user["bilgiler"]] == wordable
    assert all(set(f) == {"id", "baslik", "deger", "durum"} for f in user["bilgiler"])
    assert "Deneme" not in json.dumps(sent, ensure_ascii=False)
    enum = sent_schema(sent)["properties"]["sentences"]["items"]["properties"]["fact_ids"]
    assert enum["items"]["enum"] == wordable


@pytest.mark.parametrize(
    "failure",
    [
        httpx.Response(503),
        httpx.ConnectError("down"),
        httpx.ReadTimeout("slow"),
        chat_response("not json at all"),
        chat_response(json.dumps({"sentences": "nope"})),
    ],
)
def test_model_down_or_invalid_gives_the_template_with_a_200(client, router, failure):
    if isinstance(failure, Exception):
        router.post(URL).mock(side_effect=failure)
    else:
        router.post(URL).mock(return_value=failure)
    resp = client.post("/internal/note", json=body(), headers=AUTH)
    assert resp.status_code == 200
    out = resp.json()
    assert out["mode"] == "template" and out["template_share"] == 1.0 and out["degraded"] is True
    assert [s["text"] for s in out["sentences"]] == [t["text"] for t in TEMPLATES]
    # the complaint falls back to the patient's own words
    assert out["yakinma"] == {
        "text": "başım zonkluyor",
        "text_sha256": hashlib.sha256("başım zonkluyor".encode()).hexdigest(),
        "origin": "template",
        "fact_ids": ["chief_complaint"],
    }


@pytest.mark.parametrize("kw", [{"ai_processing_cross_border": False}, {"force_template": True}])
def test_no_consent_or_a_forced_template_never_calls_the_model(client, router, kw):
    route = router.post(URL).mock(return_value=chat_response(json.dumps(GOOD)))
    out = client.post("/internal/note", json=body(**kw), headers=AUTH).json()
    assert out["mode"] == "template" and not route.called


def test_nothing_writable_means_no_model_call(client, router):
    route = router.post(URL).mock(return_value=chat_response(json.dumps(GOOD)))
    fixed = [f for f in FACTS if f["id"] in ("fever_present", "onset")]
    lines = [t for t in TEMPLATES if t["fact_ids"][0] in ("fever_present", "onset")]
    out = client.post("/internal/note", json=body(facts=fixed, templates=lines), headers=AUTH).json()
    assert out["mode"] == "template" and not route.called and out["yakinma"]["text"] == ""


def test_an_ungrounded_complaint_line_falls_back_to_the_patients_words(client, router):
    bad = {**GOOD, "yakinma": {"text": "Migren atağı", "fact_ids": ["chief_complaint"]}}
    answers(router, bad)
    out = client.post("/internal/note", json=body(), headers=AUTH).json()
    assert out["yakinma"]["text"] == "başım zonkluyor" and out["yakinma"]["origin"] == "template"
    assert out["rejected"]["diagnosis_word"] == 1


def test_the_complaint_line_must_cite_the_complaint(client, router):
    bad = {**GOOD, "yakinma": {"text": "Baş dönmesi", "fact_ids": ["dizziness"]}}
    answers(router, bad)
    out = client.post("/internal/note", json=body(), headers=AUTH).json()
    assert out["yakinma"]["origin"] == "template"


def test_too_many_rejections_fall_back_to_the_whole_template(client, router):
    bad = {
        "yakinma": GOOD["yakinma"],
        "sentences": [
            {"text": "Hasta baş dönmesi ve çarpıntı tarif ediyor.", "fact_ids": ["dizziness"]},
            {"text": "Bulantısı için aspirin kullanıyor.", "fact_ids": ["nausea"]},
            {"text": "Ağrısı sürekli.", "fact_ids": ["pain_frequency"]},
        ],
    }
    answers(router, bad)
    out = client.post("/internal/note", json=body(), headers=AUTH).json()
    assert out["mode"] == "mixed"  # the complaint line survived; no story sentence did
    assert all(s["origin"] == "template" for s in out["sentences"])
    assert out["rejected"] == {"term_not_in_facts": 2}


def test_the_judge_can_only_delete(client, router):
    answers(router, GOOD, judge="hayir")
    out = client.post("/internal/note", json=body(judge_votes=1), headers=AUTH).json()
    assert out["mode"] == "template"
    assert out["yakinma"]["origin"] == "template"
    assert out["rejected"]["judge"] == 5  # four sentences and the complaint line
    assert [s["text"] for s in out["sentences"]] == [t["text"] for t in TEMPLATES]
    judge_calls = [b for b in llm_bodies(router) if sent_choices(b) is not None]
    assert len(judge_calls) == 5
    assert all(sent_choices(b) == ["evet", "hayir"] for b in judge_calls)


def test_a_judge_that_agrees_changes_nothing_and_a_failing_judge_deletes(client, router):
    answers(router, GOOD, judge="evet")
    kept = client.post("/internal/note", json=body(judge_votes=3), headers=AUTH).json()
    assert kept["mode"] == "mixed" and "judge" not in kept["rejected"]
    assert len([b for b in llm_bodies(router) if sent_choices(b) is not None]) == 15
    answers(router, GOOD, judge="belki")
    dropped = client.post("/internal/note", json=body(judge_votes=1), headers=AUTH).json()
    assert dropped["mode"] == "template"


def test_bad_requests_are_refused(client, router):
    two = [
        {"fact_ids": ["fever_present", "dizziness"], "step": "negatives", "text": "Ateş ve baş dönmesi yok."}
    ]
    assert client.post("/internal/note", json=body(templates=two), headers=AUTH).status_code == 422
    twice = [*FACTS, FACTS[0]]
    assert client.post("/internal/note", json=body(facts=twice), headers=AUTH).status_code == 422
    unknown = [{"fact_ids": ["nope"], "step": "other", "text": "X."}]
    assert client.post("/internal/note", json=body(templates=unknown), headers=AUTH).status_code == 422
    assert client.post("/internal/note", json=body()).status_code in (401, 403)


def test_medlog_holds_hashes_and_never_text(client, router):
    answers(router, GOOD)
    client.post("/internal/note", json=body(), headers=AUTH)
    records = [r for r in medlog_bodies(router) if r["lane"] == "summary"]
    assert len(records) == 1
    dumped = json.dumps(records, ensure_ascii=False)
    assert "zonkl" not in dumped and "metformin" not in dumped and "Deneme" not in dumped
    assert records[0]["outcome"] == "ok" and "prompt:note.v2" in records[0]["model_version"]


def test_a_lane_switched_off_or_a_cold_managed_model_gives_the_template(client, make_client, router):
    route = router.post(URL).mock(return_value=chat_response(json.dumps(GOOD)))
    router.get("http://api.internal:8000/internal/models").mock(
        return_value=httpx.Response(200, json={"summary": {"enabled": False}})
    )
    off = client.post("/internal/note", json=body(), headers=AUTH)
    assert off.status_code == 200 and off.json()["mode"] == "template" and off.json()["degraded"] is True
    router.get("https://cloud.lambdalabs.com/api/v1/instances").mock(
        return_value=httpx.Response(200, json={"data": []})
    )
    router.get("http://api.internal:8000/internal/models").mock(return_value=httpx.Response(503))
    cold = make_client(lambda_api_key="lk").post("/internal/story", json=body(), headers=AUTH)
    assert cold.status_code == 200 and cold.json()["mode"] == "template" and cold.json()["degraded"] is True
    assert not route.called


def test_a_judge_that_cannot_be_reached_deletes(client, router):
    def reply(request: httpx.Request) -> httpx.Response:
        if sent_choices(json.loads(request.content)) is not None:
            raise httpx.ConnectError("down")
        return chat_response(json.dumps(GOOD, ensure_ascii=False))

    router.post(URL).mock(side_effect=reply)
    out = client.post("/internal/note", json=body(judge_votes=1), headers=AUTH).json()
    assert out["mode"] == "template" and out["rejected"]["judge"] == 5


def test_a_fully_model_worded_story_with_a_template_complaint_is_mixed(client, router):
    facts = [f for f in FACTS if f["id"] in ("chief_complaint", "dizziness")]
    lines = [t for t in TEMPLATES if t["fact_ids"][0] in ("chief_complaint", "dizziness")]
    model = {
        "yakinma": {"text": "Migren", "fact_ids": ["chief_complaint"]},
        "sentences": [
            {"text": "Hasta başının zonkladığını söylüyor.", "fact_ids": ["chief_complaint"]},
            {"text": "Hasta baş dönmesi tarif ediyor.", "fact_ids": ["dizziness"]},
        ],
    }
    answers(router, model)
    out = client.post("/internal/note", json=body(facts=facts, templates=lines), headers=AUTH).json()
    assert all(s["origin"] == "model" for s in out["sentences"]) and out["template_share"] == 0.0
    assert out["yakinma"]["origin"] == "template" and out["mode"] == "mixed"
    good = {**model, "yakinma": {"text": "Zonklayıcı baş şikâyeti", "fact_ids": ["chief_complaint"]}}
    answers(router, good)
    out = client.post("/internal/note", json=body(facts=facts, templates=lines), headers=AUTH).json()
    assert out["mode"] == "model" and out["note"]["mode"] == "model"


def test_the_judge_is_asked_only_about_sentences_that_passed_the_checks(client, router):
    mixed = {
        "yakinma": {"text": "Migren atağı", "fact_ids": ["chief_complaint"]},
        "sentences": [
            {"text": "Hasta baş dönmesi tarif ediyor.", "fact_ids": ["dizziness"]},
            {"text": "Bulantısı mevcut.", "fact_ids": ["nausea"]},
            {"text": "Ağrısı sürekli.", "fact_ids": ["pain_frequency"]},
            {"text": "Ateşi olmamış.", "fact_ids": ["fever_present"]},
        ],
    }
    answers(router, mixed, judge="evet")
    out = client.post("/internal/note", json=body(judge_votes=1), headers=AUTH).json()
    assert out["mode"] == "mixed"
    judged = [
        json.loads(b["messages"][1]["content"]) for b in llm_bodies(router) if sent_choices(b) is not None
    ]
    assert [j["cumle"] for j in judged] == [
        "Hasta baş dönmesi tarif ediyor.",
        "Bulantısı mevcut.",
        "Ağrısı sürekli.",
    ]
    # the judge sees one sentence and its own cited facts, nothing else
    assert judged[0]["bilgiler"] == [{"baslik": "Baş dönmesi", "deger": "Evet", "durum": "evet"}]
