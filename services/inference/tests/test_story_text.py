"""RB-27 patient-story lane: the first-person story the patient approves and may read aloud."""

from __future__ import annotations

import hashlib
import json

import httpx

from tests.conftest import AUTH, LLM, chat_response, llm_bodies
from tests.test_grounding import FACTS, IDENTIFIERS

URL = f"{LLM}/chat/completions"
# The patient-voice templates (second person, signed): the fallback until first-person ones are signed.
TEMPLATES = [
    {
        "fact_ids": ["chief_complaint"],
        "step": "complaint",
        "text": "Şikâyetinizi kendi sözlerinizle şöyle anlattınız: başım zonkluyor.",
    },
    {"fact_ids": ["onset"], "step": "complaint", "text": "Şikâyetiniz 3 gün önce başladı."},
    {"fact_ids": ["pain_frequency"], "step": "complaint", "text": "Ağrınız sürekli."},
    {
        "fact_ids": ["worst_headache"],
        "step": "symptoms",
        "text": "Hayatının en şiddetli baş ağrısı olduğunu belirttiniz.",
    },
    {"fact_ids": ["dizziness"], "step": "symptoms", "text": "Baş dönmesi olduğunu belirttiniz."},
    {"fact_ids": ["nausea"], "step": "symptoms", "text": "Bulantı olduğunu belirttiniz."},
    {"fact_ids": ["fever_present"], "step": "negatives", "text": "Ateş olmadığını belirttiniz."},
    {"fact_ids": ["vomiting"], "step": "unknown", "text": "Şu konularda bilmediğinizi söylediniz: kusma."},
    {
        "fact_ids": ["chronic"],
        "step": "past",
        "text": "Uzun süreli hastalık olarak şunları belirttiniz: şeker hastalığı.",
    },
    {
        "fact_ids": ["medicine_list"],
        "step": "medicines",
        "text": "Düzenli olarak şu ilaçları kullanıyorsunuz: metformin 1000 mg.",
    },
    {
        "fact_ids": ["allergy_list"],
        "step": "allergies",
        "text": "Şunlara alerjiniz olduğunu söylediniz: penisilin.",
    },
]
GOOD = {
    "sentences": [
        {"text": "Başım zonkluyor.", "fact_ids": ["chief_complaint"]},
        {"text": "Başım dönüyor ve bulantım var.", "fact_ids": ["dizziness", "nausea"]},
        {"text": "Ağrım sürekli.", "fact_ids": ["pain_frequency"]},
    ]
}
#: 12-24 demo review (C-FORM v1.0.1): the same story spoken to the patient, as the signed templates are.
GOOD_YOU = {
    "sentences": [
        {"text": "Başınız zonkluyor.", "fact_ids": ["chief_complaint"]},
        {"text": "Başınız dönüyor ve bulantınız var.", "fact_ids": ["dizziness", "nausea"]},
        {"text": "Ağrınız sürekli.", "fact_ids": ["pain_frequency"]},
    ]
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


def test_a_first_person_story_beside_the_templates_is_the_template_text(client, router):
    """12-24 demo review (C-FORM v1.0.1): the model's first person beside the signed templates' second
    person ("Başım zonkluyor. … Ateş olmadığını belirttiniz.") mixed the voices: one voice, the templates."""
    router.post(URL).mock(return_value=chat_response(json.dumps(GOOD, ensure_ascii=False)))
    out = client.post("/internal/story", json=body(), headers=AUTH).json()
    assert out["mode"] == "template"
    assert {s["origin"] for s in out["sentences"]} == {"template"}


def test_story_sentences_are_numbered_chunks_with_hash_origin_and_facts(client, router):
    router.post(URL).mock(return_value=chat_response(json.dumps(GOOD_YOU, ensure_ascii=False)))
    resp = client.post("/internal/story", json=body(), headers=AUTH)
    assert resp.status_code == 200
    out = resp.json()
    assert out["mode"] == "mixed" and out["prompt"] == "patient_story.v1"
    assert [s["n"] for s in out["sentences"]] == list(range(1, len(out["sentences"]) + 1))
    for s in out["sentences"]:
        assert set(s) >= {"n", "text", "text_sha256", "origin", "fact_ids", "recordable"}
        assert s["text_sha256"] == hashlib.sha256(s["text"].encode()).hexdigest()
        assert s["fact_ids"]
    assert out["text"] == " ".join(s["text"] for s in out["sentences"])
    assert out["story_sha256"] == hashlib.sha256(out["text"].encode()).hexdigest()
    by_text = {s["text"]: s for s in out["sentences"]}
    assert by_text["Başınız dönüyor ve bulantınız var."]["origin"] == "model"
    assert by_text["Ateş olmadığını belirttiniz."]["origin"] == "template"
    assert out["sentences"][0]["text"] == "Başınız zonkluyor."
    assert sorted(i for s in out["sentences"] for i in s["fact_ids"]) == sorted(f["id"] for f in FACTS)


def test_the_patient_word_list_is_the_stricter_one(client, router):
    bad = {
        "sentences": [
            {"text": "Başım dönüyor ama merak etmeyin.", "fact_ids": ["dizziness"]},
            {"text": "Senin bulantın var.", "fact_ids": ["nausea"]},
            {"text": "Başım zonkluyor, bu migren.", "fact_ids": ["chief_complaint"]},
        ]
    }
    router.post(URL).mock(return_value=chat_response(json.dumps(bad, ensure_ascii=False)))
    out = client.post("/internal/story", json=body(), headers=AUTH).json()
    assert out["mode"] == "template"
    # every one of them also adds words the cited facts do not hold
    assert out["rejected"] == {"forbidden_wording": 2, "diagnosis_word": 1, "term_not_in_facts": 3}
    assert [s["text"] for s in out["sentences"]] == [t["text"] for t in TEMPLATES]


def test_model_down_gives_the_template_story_with_a_200(client, router):
    router.post(URL).mock(side_effect=httpx.ConnectError("down"))
    resp = client.post("/internal/story", json=body(), headers=AUTH)
    assert resp.status_code == 200
    out = resp.json()
    assert out["mode"] == "template" and out["degraded"] is True
    assert out["text"].startswith("Şikâyetinizi kendi sözlerinizle şöyle anlattınız: başım zonkluyor.")


def test_a_sentence_with_an_identifier_is_shown_but_never_recordable(client, router):
    router.post(URL).mock(side_effect=httpx.ConnectError("down"))
    facts = [
        {"id": "note", "label_tr": "Not", "value_tr": "Deneme Hasta-001 ile geldim", "polarity": "value"}
    ]
    lines = [{"fact_ids": ["note"], "step": "other", "text": "Not: Deneme Hasta-001 ile geldim."}]
    out = client.post("/internal/story", json=body(facts=facts, templates=lines), headers=AUTH).json()
    assert [s["recordable"] for s in out["sentences"]] == [False]


def test_note_and_story_state_the_same_fact_polarity_set(client, router):
    router.post(URL).mock(return_value=chat_response(json.dumps(GOOD, ensure_ascii=False)))
    story = client.post("/internal/story", json=body(), headers=AUTH).json()
    router.post(URL).mock(side_effect=httpx.ConnectError("down"))
    note = client.post("/internal/note", json=body(), headers=AUTH).json()
    assert story["fact_polarity"] == note["fact_polarity"]


def test_the_story_and_the_note_use_their_own_prompts(client, router):
    router.post(URL).mock(return_value=chat_response(json.dumps(GOOD, ensure_ascii=False)))
    client.post("/internal/story", json=body(), headers=AUTH)
    client.post("/internal/note", json=body(), headers=AUTH)
    story_prompt, note_prompt = (b["messages"][0]["content"] for b in llm_bodies(router)[:2])
    assert story_prompt != note_prompt
    assert "birinci" in story_prompt.lower() and "üçüncü" in note_prompt.lower()
