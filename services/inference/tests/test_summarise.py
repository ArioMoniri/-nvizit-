from __future__ import annotations

import json

import httpx
import pytest

from onvizit_inference.lanes.summarise import SummaryFact, template_summary, validate_sentences
from tests.conftest import AUTH, LLM, chat_response, llm_bodies

FACTS = [
    {"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "value_tr": "Var, 2 gündür"},
    {"item_id": "dyspnea", "label_tr": "Nefes darlığı", "value_tr": "Hayır"},
    {"item_id": "pain_severity", "label_tr": "Ağrının şiddeti", "value_tr": "7/10"},
]


def body(**kw):
    b = {"session_id": "s-1", "facts": FACTS, "ai_processing_cross_border": True}
    b.update(kw)
    return b


def facts():
    return [SummaryFact(**f) for f in FACTS]


GOOD = {
    "sentences": [
        {"item_ids": ["chest_pain"], "text": "Göğüs ağrınız var ve 2 gündür sürüyor."},
        {"item_ids": ["dyspnea"], "text": "Nefes darlığınız olmadığını söylediniz."},
        {"item_ids": ["pain_severity"], "text": "Ağrınızın şiddetine 7/10 dediniz."},
    ]
}


def test_summary_uses_llm_when_validator_passes(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(json.dumps(GOOD, ensure_ascii=False))
    )
    resp = client.post("/internal/summarise", json=body(), headers=AUTH).json()
    assert resp["source"] == "llm"
    assert resp["readback_text_tr"].startswith("Göğüs ağrınız var")
    enum = llm_bodies(router)[0]["structured_outputs"]["json"]["properties"]["sentences"]["items"][
        "properties"
    ]
    assert enum["item_ids"]["items"]["enum"] == ["chest_pain", "dyspnea", "pain_severity"]


@pytest.mark.parametrize(
    ("sentence", "violation"),
    [
        ({"item_ids": ["chest_pain"], "text": "Kalp krizi geçiriyor olabilirsiniz."}, "forbidden_wording"),
        (
            {"item_ids": ["chest_pain"], "text": "Göğüs ağrınız için ilaç almanızı öneririz."},
            "forbidden_wording",
        ),
        ({"item_ids": ["chest_pain"], "text": "Göğüs ağrınız 2 gündür var."}, None),
        ({"item_ids": ["chest_pain"], "text": "Senin göğüs ağrın 2 gündür var."}, "informal_address"),
        ({"item_ids": ["chest_pain"], "text": "Göğüs ağrınız 5 gündür var."}, "ungrounded_number"),
        ({"item_ids": ["chest_pain"], "text": "Göğüs ağrınız üç gündür var."}, "ungrounded_number"),
        ({"item_ids": ["dyspnea"], "text": "Ateşiniz olmadığını söylediniz."}, "ungrounded_term"),
        ({"item_ids": ["unknown"], "text": "Bir şey."}, "unknown_fact"),
        ({"item_ids": [], "text": "Bir şey."}, "unknown_fact"),
        ({"item_ids": ["dyspnea"], "text": ""}, "bad_text"),
        ("not a dict", "bad_sentence"),
    ],
)
def test_validator_rules(sentence, violation):
    result = validate_sentences([sentence], facts())
    if violation is None:
        assert result == []
    else:
        assert violation in result


def test_validator_requires_sentences():
    assert validate_sentences([], facts()) == ["no_sentences"]
    assert validate_sentences(None, facts()) == ["no_sentences"]


def test_invalid_llm_output_falls_back_to_template(client, router):
    bad = {"sentences": [{"item_ids": ["chest_pain"], "text": "Muhtemelen kalp krizi."}]}
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(json.dumps(bad, ensure_ascii=False))
    )
    resp = client.post("/internal/summarise", json=body(), headers=AUTH).json()
    assert resp["source"] == "template"
    assert resp["readback_text_tr"] == template_summary(facts())
    assert "kriz" not in resp["readback_text_tr"]


def test_template_on_cold_paths(client, router):
    resp = client.post(
        "/internal/summarise", json=body(ai_processing_cross_border=False), headers=AUTH
    ).json()
    assert resp["source"] == "template" and resp["degraded"] is True
    router.post(f"{LLM}/chat/completions").mock(side_effect=httpx.ReadTimeout("x"))
    resp = client.post("/internal/summarise", json=body(), headers=AUTH).json()
    assert resp["source"] == "template" and resp["degraded"] is True
    resp = client.post("/internal/summarise", json=body(facts=[]), headers=AUTH).json()
    assert resp["readback_text_tr"] == "Henüz onayladığınız bir bilgi yok."


def test_template_summary_is_built_only_from_facts():
    text = template_summary(facts())
    assert "Göğüs ağrısı: Var, 2 gündür." in text
    assert "Nefes darlığı: Hayır." in text
    assert (
        validate_sentences([{"item_ids": ["chest_pain"], "text": "Göğüs ağrısı: Var, 2 gündür."}], facts())
        == []
    )
