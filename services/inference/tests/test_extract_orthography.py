"""Turkish typed without Turkish letters: free-text values come back in proper orthography (shown on
the booth), quotes stay verbatim, and the value-vs-quote check is diacritic-insensitive."""

from __future__ import annotations

import pytest
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.extract import validate_output
from onvizit_inference.pii import scrub
from onvizit_inference.prompts import load_prompt

CAT = [
    CatalogueItem(item_id="main_complaint", label_tr="Ana şikâyet", kind="free_text"),
    CatalogueItem(item_id="current_medications", label_tr="Kullandığı ilaçlar", kind="free_text"),
    CatalogueItem(item_id="allergy_details", label_tr="Alerji ayrıntısı", kind="free_text"),
    CatalogueItem(item_id="fever", label_tr="Ateş", kind="yes_no"),
]
TEXT = "basim agriyo, ates var. tansiyon ilaci iciyorum, penisiline alerjim var"


@pytest.mark.parametrize(
    ("item_id", "value", "quote"),
    [
        ("main_complaint", "başım ağrıyor", "basim agriyo"),
        ("current_medications", "tansiyon ilacı", "tansiyon ilaci iciyorum"),
        ("allergy_details", "penisilin", "penisiline alerjim var"),
    ],
)
def test_normalised_free_text_value_is_kept_with_the_verbatim_quote(item_id, value, quote):
    parsed = {"facts": [{"item_id": item_id, "value": value, "quote": quote}], "yellow_review_candidates": []}
    v = validate_output(parsed, CAT, scrub(TEXT), "tr")
    assert v.dropped == {}
    (fact,) = v.facts
    assert fact["value"] == value and fact["value_tr"] == value
    span = fact["spans"][0]
    assert TEXT[span["start"] : span["end"]] == quote
    assert "value_machine_translated" not in fact


def test_yes_no_from_ascii_turkish_is_kept():
    parsed = {
        "facts": [{"item_id": "fever", "value": "yes", "quote": "ates var"}],
        "yellow_review_candidates": [],
    }
    assert [f["item_id"] for f in validate_output(parsed, CAT, scrub(TEXT), "tr").facts] == ["fever"]


def test_a_value_unrelated_to_the_quote_is_still_dropped():
    parsed = {
        "facts": [{"item_id": "main_complaint", "value": "öksürük", "quote": "basim agriyo"}],
        "yellow_review_candidates": [],
    }
    v = validate_output(parsed, CAT, scrub(TEXT), "tr")
    assert v.facts == [] and v.dropped == {"value_unsupported": 1}


def test_extraction_prompt_asks_for_proper_orthography_and_verbatim_quotes():
    text = load_prompt("extraction").text
    assert '"basim agriyo" → "başım ağrıyor"' in text
    assert '"quote" ise her zaman metindeki haliyle' in text
