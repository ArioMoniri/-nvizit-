from __future__ import annotations

import json

import httpx
import pytest
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.extract import locate, normalise_value, validate_output
from onvizit_inference.pii import scrub

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, load_fixture, medlog_bodies, sent_schema

TEXT = (
    "Merhaba, ben Ayşe Demir. İki gündür göğsümde baskı şeklinde bir ağrı var, "
    "nefes darlığım yok. Ağrıya 7 veririm. Telefonum 0532 111 22 33."
)


def extract_body(**kw):
    body = {
        "session_id": "s-1",
        "text": TEXT,
        "department": "kardiyoloji",
        "catalogue": load_fixture("catalogue_kardiyoloji.json"),
        "identifiers": ["Ayşe Demir", "P-778899"],
        "ai_processing_cross_border": True,
    }
    body.update(kw)
    return body


def model_output(**kw):
    out = {
        "facts": [
            {"item_id": "chest_pain", "value": "yes", "quote": "göğsümde baskı şeklinde bir ağrı var"},
            {"item_id": "chest_pain_duration_days", "value": 2, "quote": "İki gündür"},
            {"item_id": "dyspnea", "value": "no", "quote": "nefes darlığım yok"},
            {"item_id": "pain_severity", "value": "7", "quote": "Ağrıya 7 veririm"},
            {"item_id": "pain_character", "value": "pressing", "quote": "baskı şeklinde"},
        ],
        "yellow_review_candidates": [],
    }
    out.update(kw)
    return json.dumps(out, ensure_ascii=False)


def test_extract_returns_validated_facts_with_original_spans(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(model_output()))
    resp = client.post("/internal/extract", json=extract_body(), headers=AUTH)
    assert resp.status_code == 200
    facts = {f["item_id"]: f for f in resp.json()["facts"]}
    assert set(facts) == {
        "chest_pain",
        "chest_pain_duration_days",
        "pain_severity",
        "pain_character",
    }
    for f in facts.values():
        span = f["spans"][0]
        assert TEXT[span["start"] : span["end"]]
    # dyspnea is a red flag: never answered "no" from text, always asked (lanes.guards)
    assert "dyspnea" not in facts
    assert facts["chest_pain_duration_days"]["value_tr"] == "2 gün"
    assert facts["pain_severity"]["value"] == 7
    assert facts["pain_character"]["value_tr"] == "Baskı şeklinde"
    assert facts["chest_pain"]["label_tr"] == "Göğüs ağrısı"


def test_extract_never_sends_identifiers_to_llm(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(model_output()))
    client.post("/internal/extract", json=extract_body(), headers=AUTH)
    sent = json.dumps(llm_bodies(router)[0], ensure_ascii=False)
    assert "Ayşe" not in sent and "Demir" not in sent and "0532" not in sent
    assert "[KİŞİSEL BİLGİ]" in sent and "[TELEFON]" in sent
    record = json.dumps(medlog_bodies(router)[0], ensure_ascii=False)
    assert "Ayşe" not in record and "göğsüm" not in record


def test_extract_drops_hallucinated_invalid_and_pii_facts(client, router):
    bad = model_output(
        facts=[
            {"item_id": "chest_pain", "value": "yes", "quote": "sol kolumda uyuşma"},
            {"item_id": "dyspnea", "value": "maybe", "quote": "nefes darlığım yok"},
            {"item_id": "other_complaints", "value": "telefon", "quote": "Telefonum [TELEFON]"},
            {"item_id": "not_in_catalogue", "value": "yes", "quote": "ağrı"},
            {"item_id": "pain_character", "value": "pressing", "quote": "baskı şeklinde"},
            {"item_id": "pain_character", "value": "stabbing", "quote": "baskı şeklinde"},
        ]
    )
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(bad))
    resp = client.post("/internal/extract", json=extract_body(), headers=AUTH)
    assert [f["item_id"] for f in resp.json()["facts"]] == ["pain_character"]
    assert medlog_bodies(router)[0]["schema_valid"] is False
    metrics = client.get("/metrics").text
    for reason in ("span_not_found", "value_invalid", "span_pii", "unknown_item", "duplicate"):
        assert f'onvizit_inference_extraction_dropped_total{{reason="{reason}"}}' in metrics


def test_extract_only_emits_yellow_review_never_red(client, router):
    out = model_output(
        facts=[],
        yellow_review_candidates=[{"quote": "göğsümde baskı", "item_id": "chest_pain", "level": "RED"}],
    )
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(out))
    body = client.post("/internal/extract", json=extract_body(), headers=AUTH).json()
    assert body["yellow_review_candidates"][0]["level"] == "YELLOW_REVIEW"
    assert "RED" not in json.dumps(body)
    assert "triage" not in body


def test_extract_garbage_and_errors_degrade_to_empty(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response("RED! acil!"))
    body = client.post("/internal/extract", json=extract_body(), headers=AUTH).json()
    assert body["facts"] == [] and body["yellow_review_candidates"] == []
    router.post(f"{LLM}/chat/completions").mock(side_effect=httpx.ConnectError("down"))
    body = client.post("/internal/extract", json=extract_body(), headers=AUTH).json()
    assert body["facts"] == [] and body["degraded"] is True


def test_extract_without_consent_is_degraded_and_skips_llm(client, router):
    body = client.post(
        "/internal/extract", json=extract_body(ai_processing_cross_border=False), headers=AUTH
    ).json()
    assert body["degraded"] is True and body["facts"] == []
    assert llm_bodies(router) == []


def test_extract_schema_constrains_item_ids(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(model_output()))
    client.post("/internal/extract", json=extract_body(), headers=AUTH)
    schema = sent_schema(llm_bodies(router)[0])
    enum = schema["properties"]["facts"]["items"]["properties"]["item_id"]["enum"]
    assert "chest_pain" in enum and len(enum) == 7
    assert "level" not in json.dumps(schema)


def test_locate_is_case_and_whitespace_tolerant():
    assert locate("Başım  ÇOK ağrıyor", "başım çok ağrıyor") == (0, 18)
    assert locate("İnce bir sızı", "ince bir") == (0, 8)
    assert locate("abc", "  ") is None
    assert locate("abc", "xyz") is None


def test_normalise_value_by_kind():
    items = {c["item_id"]: CatalogueItem(**c) for c in load_fixture("catalogue_kardiyoloji.json")}
    assert normalise_value(items["risk_factors"], "smoking, diabetes") == (
        ["smoking", "diabetes"],
        "Sigara, Şeker hastalığı",
    )
    assert normalise_value(items["risk_factors"], "") is None
    assert normalise_value(items["risk_factors"], "smoking,alcohol") is None
    assert normalise_value(items["chest_pain_duration_days"], "38,5") == (38.5, "38,5 gün")
    assert normalise_value(items["chest_pain_duration_days"], "iki") is None
    assert normalise_value(items["chest_pain_duration_days"], True) is None
    assert normalise_value(items["chest_pain_duration_days"], -1) is None
    assert normalise_value(items["pain_severity"], 11) is None
    assert normalise_value(items["pain_severity"], 3.5) is None
    assert normalise_value(items["pain_character"], "unknown") is None
    assert normalise_value(items["other_complaints"], "  baş dönmesi ") == ("baş dönmesi", "baş dönmesi")
    assert normalise_value(items["other_complaints"], "") is None


def test_validate_output_handles_malformed_shapes():
    cat = [CatalogueItem(**c) for c in load_fixture("catalogue_kardiyoloji.json")]
    s = scrub("göğsüm ağrıyor")
    assert validate_output(None, cat, s).schema_valid is False
    v = validate_output({"facts": ["x"], "yellow_review_candidates": "x"}, cat, s)
    assert v.schema_valid is False and v.facts == []
    v = validate_output(
        {"facts": [], "yellow_review_candidates": ["x", {"quote": 3}, {"quote": "yok"}]}, cat, s
    )
    assert v.review == [] and v.schema_valid is False
    v = validate_output({"facts": [{"item_id": "chest_pain", "value": "yes", "quote": 5}]}, cat, s)
    assert v.dropped == {"bad_quote": 1}


# Regression: a value the patient did not say is never proposed (found live: "basim agriyo" came back
# with onset "Bugün" and severity 5/10, quoting the whole narrative).
INTAKE_CATALOGUE = [
    {"item_id": "chief_complaint", "label_tr": "Ana şikâyet", "kind": "free_text"},
    {
        "item_id": "onset",
        "label_tr": "Başlangıç zamanı",
        "label_texts": ["When it started", "وقت البدء", "Когда началось"],
        "kind": "single_choice",
        "options": [
            {"code": "today", "text_tr": "Bugün", "texts": ["Today", "اليوم", "Сегодня"]},
            {"code": "few_days", "text_tr": "Birkaç gün önce", "texts": ["A few days ago"]},
            {"code": "weeks", "text_tr": "Birkaç hafta önce", "texts": ["A few weeks ago"]},
        ],
    },
    {"item_id": "severity", "label_tr": "Şikâyetin şiddeti", "kind": "scale"},
    {"item_id": "headache", "label_tr": "Baş ağrısı", "label_texts": ["Headache"], "kind": "yes_no"},
]


def invented(narrative: str) -> str:
    return json.dumps(
        {
            "facts": [
                {"item_id": "chief_complaint", "value": narrative, "quote": narrative},
                {"item_id": "onset", "value": "today", "quote": narrative},
                {"item_id": "severity", "value": 5, "quote": narrative},
            ],
            "yellow_review_candidates": [],
        },
        ensure_ascii=False,
    )


@pytest.mark.parametrize(
    ("narrative", "language"),
    [
        ("basim agriyo", "tr"),
        ("Başım ağrıyor", "tr"),
        ("my head hurts", "en"),
        ("رأسي يؤلمني", "ar"),
        ("болит голова", "ru"),
    ],
)
def test_invented_onset_and_severity_are_dropped(client, router, narrative, language):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(invented(narrative)))
    body = extract_body(text=narrative, catalogue=INTAKE_CATALOGUE, identifiers=[], language=language)
    resp = client.post("/internal/extract", json=body, headers=AUTH)
    assert resp.status_code == 200
    facts = resp.json()["facts"]
    assert [f["item_id"] for f in facts] == ["chief_complaint"]
    assert facts[0]["value"] == narrative
    metrics = client.get("/metrics").text
    assert 'onvizit_inference_extraction_dropped_total{reason="value_unsupported"} 2.0' in metrics


def test_stated_values_survive_and_whole_narrative_yes_needs_explicit_confirmation(client, router):
    text = "bugün başladı, ağrım 6"
    out = {
        "facts": [
            {"item_id": "onset", "value": "today", "quote": "bugün başladı"},
            {"item_id": "severity", "value": 6, "quote": "ağrım 6"},
            {"item_id": "headache", "value": "yes", "quote": "başım ağrıyor"},
        ],
        "yellow_review_candidates": [],
    }
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(json.dumps(out, ensure_ascii=False))
    )
    body = extract_body(text=text, catalogue=INTAKE_CATALOGUE, identifiers=[])
    facts = {
        f["item_id"]: f for f in client.post("/internal/extract", json=body, headers=AUTH).json()["facts"]
    }
    assert facts["onset"]["value"] == "today" and facts["severity"]["value"] == 6
    assert "headache" not in facts  # quote not in the text
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(
            json.dumps(
                {
                    "facts": [{"item_id": "headache", "value": "yes", "quote": "başım ağrıyor"}],
                    "yellow_review_candidates": [],
                },
                ensure_ascii=False,
            )
        )
    )
    body = extract_body(text="başım ağrıyor", catalogue=INTAKE_CATALOGUE, identifiers=[])
    (fact,) = client.post("/internal/extract", json=body, headers=AUTH).json()["facts"]
    assert fact["item_id"] == "headache" and fact["confirm_explicitly"] is True


def test_non_turkish_free_text_carries_turkish_machine_translation(client, router):
    out = {
        "facts": [
            {
                "item_id": "chief_complaint",
                "value": "my head hurts",
                "quote": "my head hurts",
                "value_tr": "Başım ağrıyor",
            }
        ],
        "yellow_review_candidates": [],
    }
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(json.dumps(out)))
    body = extract_body(text="my head hurts", catalogue=INTAKE_CATALOGUE, identifiers=[], language="en")
    resp = client.post("/internal/extract", json=body, headers=AUTH)
    (fact,) = resp.json()["facts"]
    assert fact["value_tr"] == "Başım ağrıyor" and fact["value_original"] == "my head hurts"
    assert fact["value_machine_translated"] is True and fact["original_language"] == "en"
    sent = json.loads(llm_bodies(router)[0]["messages"][1]["content"])
    assert sent["dil"] == "en"
    assert "Hastanın söylemediği bir değeri asla" in llm_bodies(router)[0]["messages"][0]["content"]


def test_untranslated_free_text_is_shown_but_not_marked_translated():
    from onvizit_inference.lanes.extract import machine_translated

    assert machine_translated("болит", None, "ru") == {
        "value_tr": "болит",
        "value_original": "болит",
        "original_language": "ru",
        "value_machine_translated": False,
    }


def test_an_unreadable_lexicon_is_logged_at_start_and_a_500_names_its_class_and_site(
    make_client, router, tmp_path, monkeypatch, caplog
):
    """The pod's speech service had no lexicon folder in its environment: extraction answered 500 with
    the reason only in a traceback. Now the start self-check names the file, and any unhandled error is
    one ERROR line with its class and where it was raised (never its message), plus the safe traceback."""
    import logging

    from onvizit_inference.app import content_self_check

    empty = tmp_path / "lexicon"
    empty.mkdir()
    monkeypatch.setenv("ONVIZIT_LEXICON_DIR", str(empty))
    caplog.set_level(logging.INFO, logger="onvizit.inference")
    problems = content_self_check()
    assert {p.file for p in problems} >= {"lexicon/body_sites_tr.yaml", "lexicon/medicines_tr.yaml"}
    started = [r for r in caplog.records if r.getMessage() == "content_unreadable"]
    assert started and all(r.levelno == logging.ERROR and r.lane == "startup" for r in started)
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(model_output()))
    from fastapi.testclient import TestClient

    # A test client re-raises server errors unless told not to; the pod's client gets the 500.
    with TestClient(make_client().app, raise_server_exceptions=False) as quiet:
        resp = quiet.post("/internal/extract", json=extract_body(), headers=AUTH)
    assert resp.status_code == 500 and resp.json() == {"error": {"code": "internal", "retryable": True}}
    (line,) = [r for r in caplog.records if r.getMessage() == "unhandled_exception"]
    assert line.levelno == logging.ERROR and line.path == "/internal/extract"
    assert line.exception in {"FileNotFoundError", "LexiconError", "OSError"} and ".py:" in line.file
    assert "Ayşe" not in json.dumps([r.getMessage() for r in caplog.records])
