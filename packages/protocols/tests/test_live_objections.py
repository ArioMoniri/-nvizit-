"""Live booth, 2026-12-12: objections and refusals are a why-question, never "not understood"."""

import pytest

from onvizit_protocols.understand import detect_intent


@pytest.mark.parametrize(
    "text",
    [
        "basim agriyo diyom karin agrimi soruyon kardes ya",
        "başım ağrıyor diyorum, karın ağrımı soruyorsunuz",
        "kadina yasi sorulmaz",
        "söylemem",
        "söylemek istemiyorum",
        "sizi ilgilendirmez",
        "sana ne",
    ],
)
def test_objection_is_why_asked(text: str) -> None:
    assert detect_intent(text) == "why_asked"


@pytest.mark.parametrize("text", ["evet", "hayır", "45", "başım ağrıyor"])
def test_plain_replies_are_not_objections(text: str) -> None:
    assert detect_intent(text) != "why_asked"
