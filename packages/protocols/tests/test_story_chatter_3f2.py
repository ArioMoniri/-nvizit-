"""C-SIM finding 7 (kit 3f.2b, #271 8023214132): chatter kept as the chief complaint, the onset read from
it, and a first symptom clause dropped. Story reader only (P2: every told fact is still the patient's
check at the end); no triage input changes."""

from __future__ import annotations

import pytest

from onvizit_protocols.narrative_fill import complaint_from_narrative, onset_from_narrative

CHATTER = (
    "Otoparkta yer bulamadım yarım saat döndüm, hava da çok soğuk bugün, "
    "neyse kolumda kaşıntılı kızarıklık var"
)


@pytest.mark.parametrize("pivot", ["neyse", "her neyse"])
def test_chatter_before_a_topic_shift_is_not_the_complaint(pivot: str) -> None:
    got = complaint_from_narrative(CHATTER.replace("neyse", pivot))
    assert got is not None and got[0] == "kolumda kaşıntılı kızarıklık var"


def test_chatter_before_a_topic_shift_says_no_start() -> None:
    """«yarım saat döndüm» (circling the car park) is not the rash's start: no «Bugün»."""
    assert onset_from_narrative(CHATTER) is None
    assert onset_from_narrative("üç gündür var, gittikçe yayılıyor") == ("few_days", 0, 13)


def test_a_clause_before_the_shift_that_names_a_symptom_stays() -> None:
    text = "başım ağrıyor, otoparkta yer bulamadım, neyse 3 gündür böyle"
    got = complaint_from_narrative(text)
    assert got is not None and got[0].startswith("başım ağrıyor")


@pytest.mark.parametrize(
    "text", ["Midem bulanıyor. Başım dönüyor, iki gündür böyle", "midem bulaniyor, basim donuyor"]
)
def test_a_first_nausea_clause_is_kept(text: str) -> None:
    got = complaint_from_narrative(text)
    assert got is not None and got[1] == 0 and got[0] == text
