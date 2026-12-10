"""Deterministic polarity post-validation in the extraction lane (precision first).

A "no" is kept only when its quote says no; an "unknown" only when its quote hedges. Found live
(2026-12-10): unmentioned items came back as "no"/"unknown", e.g. syncope "no" quoting a sentence
about chest pain on stairs.
"""

from __future__ import annotations

import json

import pytest
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.extract import validate_output
from onvizit_inference.lanes.polarity import polarity_drop_reason
from onvizit_inference.pii import scrub

from tests.conftest import AUTH, LLM, chat_response


@pytest.mark.parametrize(
    ("language", "quote"),
    [
        ("tr", "Göğüs ağrım yok"),
        ("tr", "şeker hastası değilim"),
        ("tr", "Hayır, olmadı"),
        ("tr", "Nefes darlığım olmadı"),
        ("tr", "Gece ağrım olmuyor"),
        ("tr", "Hiç bayılmadım"),
        ("tr", "sigara kullanmıyorum"),
        ("tr", "Kan tükürmedim hiç"),
        ("tr", "kusmadım"),
        ("tr", "sigara içmez"),
        ("tr", "başım ağrımıyo"),
        ("en", "No numbness"),
        ("en", "I have not fainted"),
        ("en", "never had a seizure"),
        ("en", "breathing is fine without effort"),
        ("en", "I don't smoke"),
        ("en", "I dont smoke"),
        ("ar", "لا يوجد ألم"),
        ("ar", "ليس عندي حرارة"),
        ("ar", "لم أفقد الوعي"),
        ("ar", "ما عندي سعال"),
        ("ar", "بدون ألم"),
        ("ar", "ولا أدخن"),
        ("ru", "Онемения нет"),
        ("ru", "не курю"),
        ("ru", "без температуры"),
        ("ru", "никогда не терял сознание"),
    ],
)
def test_no_is_kept_with_a_negation_cue(language, quote):
    assert polarity_drop_reason("no", quote, language) is None


@pytest.mark.parametrize(
    ("language", "quote"),
    [
        ("tr", "Merdiven çıkınca göğsüm ağrıyor, ağrı sol koluma vuruyor. Oturunca geçiyor."),
        ("tr", "Sigarayı beş yıl önce bıraktım"),
        ("tr", "görmem de normal"),
        ("tr", "madde"),  # not a negative verb form
        ("en", "my head hurts"),
        ("en", "I want to know"),  # "-nt" is not "n't"
        ("en", "nothing else"),
        ("ar", "رأسي يؤلمني"),
        ("ru", "болит голова неделю"),  # "неделю" is not "не"
        ("ru", "нормально"),
        # The cue must be in the session language.
        ("en", "ağrım yok"),
    ],
)
def test_no_without_a_negation_cue_is_dropped(language, quote):
    assert polarity_drop_reason("no", quote, language) == "no_without_negation"


@pytest.mark.parametrize(
    ("language", "quote"),
    [
        ("tr", "Ateşim var mı bilmiyorum"),
        ("tr", "Bayıldım mı emin değilim"),
        ("tr", "hatırlamıyorum"),
        ("tr", "Ateşim olabilir, ölçmedim"),
        ("tr", "Hamile olabilirim"),
        ("tr", "belki biraz"),
        ("en", "I'm not sure"),
        ("en", "I don't know if I had a fever"),
        ("en", "maybe a little"),
        ("ar", "لا أعرف"),
        ("ar", "لست متأكدة"),
        ("ar", "ربما"),
        ("ru", "не знаю"),
        ("ru", "Не уверена"),
        ("ru", "может быть"),
    ],
)
def test_unknown_is_kept_with_an_uncertainty_cue(language, quote):
    assert polarity_drop_reason("unknown", quote, language) is None


@pytest.mark.parametrize(
    ("language", "quote"),
    [
        ("tr", "Belimde 10 yıldır fıtık var dediler"),
        ("tr", "Balgamın rengine dikkat etmedim"),
        ("tr", "İki dizim de kütür kütür ses yapıyor"),
        ("en", "no numbness"),
        ("ar", "عندي حرارة"),
        ("ru", "болит горло"),
        ("ru", "bilmiyorum"),
    ],
)
def test_unknown_without_an_uncertainty_cue_is_dropped(language, quote):
    assert polarity_drop_reason("unknown", quote, language) == "unknown_without_uncertainty"


@pytest.mark.parametrize("value", ["yes", 7, "pressing", ["a"], "Göğüs ağrısı", None])
def test_other_values_are_not_checked(value):
    assert polarity_drop_reason(value, "Göğsüm ağrıyor", "tr") is None


CAT = [
    CatalogueItem(item_id="chest_pain", label_tr="Göğüs ağrısı", kind="yes_no"),
    CatalogueItem(item_id="syncope", label_tr="Bayılma", kind="yes_no"),
    CatalogueItem(item_id="leg_swelling", label_tr="Bacaklarda şişlik", kind="yes_no"),
    CatalogueItem(item_id="dyspnea", label_tr="Nefes darlığı", kind="yes_no"),
    CatalogueItem(item_id="current_medications", label_tr="Kullandığı ilaçlar", kind="free_text"),
]
KAR_03 = "Merdiven çıkınca göğsüm ağrıyor, ağrı sol koluma vuruyor. Oturunca geçiyor. İlaç yok."


def test_validate_output_drops_unsupported_polarity_and_counts_reasons():
    parsed = {
        "facts": [
            {"item_id": "chest_pain", "value": "yes", "quote": "göğsüm ağrıyor"},
            {
                "item_id": "syncope",
                "value": "no",
                "quote": "Merdiven çıkınca göğsüm ağrıyor, ağrı sol koluma vuruyor",
            },
            {"item_id": "leg_swelling", "value": "unknown", "quote": "Oturunca geçiyor"},
            # free text "yok" is a value, not a yes/no polarity: unaffected
            {"item_id": "current_medications", "value": "yok", "quote": "İlaç yok"},
        ],
        "yellow_review_candidates": [],
    }
    v = validate_output(parsed, CAT, scrub(KAR_03), "tr")
    assert [f["item_id"] for f in v.facts] == ["chest_pain", "current_medications"]
    assert v.schema_valid is True
    assert v.dropped == {"no_without_negation": 1, "unknown_without_uncertainty": 1}


def test_lane_reports_polarity_drops_in_metrics_without_text(client, router):
    out = {
        "facts": [
            {"item_id": "syncope", "value": "no", "quote": "Merdiven çıkınca göğsüm ağrıyor"},
            {"item_id": "dyspnea", "value": "no", "quote": "Oturunca geçiyor"},
            {"item_id": "leg_swelling", "value": "unknown", "quote": "sol koluma vuruyor"},
        ],
        "yellow_review_candidates": [],
    }
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(json.dumps(out, ensure_ascii=False))
    )
    body = {
        "session_id": "s-1",
        "text": KAR_03,
        "department": "kardiyoloji",
        "catalogue": [c.model_dump() for c in CAT],
        "ai_processing_cross_border": True,
    }
    resp = client.post("/internal/extract", json=body, headers=AUTH)
    assert resp.status_code == 200 and resp.json()["facts"] == []
    metrics = client.get("/metrics").text
    assert 'onvizit_inference_extraction_dropped_total{reason="no_without_negation"} 2.0' in metrics
    assert 'onvizit_inference_extraction_dropped_total{reason="unknown_without_uncertainty"} 1.0' in metrics
    assert "Merdiven" not in metrics and "göğsüm" not in metrics
