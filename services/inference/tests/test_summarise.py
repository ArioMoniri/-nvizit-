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


# Live eval 2026-12-10: two correct LLM readbacks that the validator rejected (template shown instead).
SUM_01 = [
    SummaryFact(item_id="chest_pain", label_tr="Göğüs ağrısı", value_tr="Var"),
    SummaryFact(item_id="chest_pain_duration_days", label_tr="Göğüs ağrısının süresi", value_tr="2 gün"),
    SummaryFact(item_id="dyspnea", label_tr="Nefes darlığı", value_tr="Hayır"),
]
SUM_07 = [
    SummaryFact(item_id="main_complaint", label_tr="Ana şikâyet", value_tr="boğaz ağrısı"),
    SummaryFact(item_id="complaint_duration_days", label_tr="Şikâyetin süresi", value_tr="3 gün"),
    SummaryFact(item_id="fever", label_tr="Ateş", value_tr="Bilmiyorum"),
]
COUGH_21 = [SummaryFact(item_id="c", label_tr="Öksürüğün süresi", value_tr="21 gün")]


def test_number_words_ground_against_digits_sum_01():
    out = [
        {
            "item_ids": ["chest_pain", "chest_pain_duration_days"],
            "text": "Göğüs ağrınız var ve bu ağrı iki gündür devam ediyor.",
        },
        {"item_ids": ["dyspnea"], "text": "Nefes darlığınız olmadığını söylediniz."},
    ]
    assert validate_sentences(out, SUM_01) == []


def test_term_stems_ground_against_the_whole_summary_sum_07():
    out = [
        {"item_ids": ["main_complaint"], "text": "Boğaz ağrınız var."},
        {"item_ids": ["complaint_duration_days"], "text": "Ağrınız 3 gündür."},
        {"item_ids": ["fever"], "text": "Ateşiniz olduğunu bilmiyorsunuz."},
    ]
    assert validate_sentences(out, SUM_07) == []


@pytest.mark.parametrize(
    ("facts_", "sentence", "ok"),
    [
        # digits in the facts, words in the sentence, and the reverse
        (SUM_01, {"item_ids": ["chest_pain_duration_days"], "text": "Ağrınız iki gündür sürüyor."}, True),
        (
            [SummaryFact(item_id="d", label_tr="Süre", value_tr="iki gün")],
            {"item_ids": ["d"], "text": "2 gündür."},
            True,
        ),
        (
            [SummaryFact(item_id="t", label_tr="En yüksek ateş", value_tr="38,5 derece")],
            {"item_ids": ["t"], "text": "Ateşiniz en çok otuz sekiz buçuk derece olmuş."},
            True,
        ),
        (COUGH_21, {"item_ids": ["c"], "text": "Öksürüğünüz yirmi bir gündür var."}, True),
        # strict: a different number, part of a compound, or a number only in another fact
        (SUM_01, {"item_ids": ["chest_pain_duration_days"], "text": "Ağrınız üç gündür sürüyor."}, False),
        (SUM_01, {"item_ids": ["chest_pain_duration_days"], "text": "Ağrınız 3 gündür sürüyor."}, False),
        (COUGH_21, {"item_ids": ["c"], "text": "Öksürüğünüz yirmi gündür var."}, False),
        (SUM_07, {"item_ids": ["main_complaint"], "text": "Boğaz ağrınız üç gündür var."}, False),
        (SUM_07, {"item_ids": ["main_complaint"], "text": "Boğaz ağrınız 3 gündür var."}, False),
    ],
)
def test_number_grounding_is_value_based_and_per_sentence(facts_, sentence, ok):
    violations = validate_sentences([sentence], facts_)
    assert (violations == []) is ok, violations
    if not ok:
        assert set(violations) == {"ungrounded_number"}


def test_term_stems_still_need_some_fact_of_the_summary():
    out = [{"item_ids": ["fever"], "text": "Öksürüğünüz olup olmadığını bilmiyorsunuz."}]
    assert validate_sentences(out, SUM_07) == ["ungrounded_term"]
