"""C-SIM finding 7 (kit 3f.2b, #271 8023214132) under C-MED 8023921031: chatter before a topic shift
(«neyse») is cut from the chief complaint and the onset only on positive evidence that it carries no
medical content (no symptom or body site, no illness verb, no term of any pack item); when in doubt it is
kept. Story reader only (P2: every told fact is still the patient's check at the end); no triage input
changes."""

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


KEPT_FIRST = [
    # C-MED 8023921031: real symptoms before «neyse» stay, with their onset.
    ("Dün bayıldım, neyse kolumda kaşıntı var", "Dün bayıldım", "yesterday"),
    ("Başım dönüyor, neyse kolumda kaşıntı var", "Başım dönüyor", None),
    ("Kalbim çarpıyor, neyse öksürüyorum", "Kalbim çarpıyor", None),
    (
        "Bir haftadır nefesim daralıyor, neyse dün akşam ateşim çıktı",
        "Bir haftadır nefesim daralıyor",
        "weeks",
    ),
    ("Göğsüm sıkışıyor, neyse öksürüyorum", "Göğsüm sıkışıyor", None),
    ("Kan kustum, neyse öksürüyorum", "Kan kustum", None),
    ("Sol kolum uyuşuyor, neyse öksürüyorum", "Sol kolum uyuşuyor", None),
    # The base gap C-MED listed: these were cut before this change too.
    ("Nefes alamıyorum, neyse öksürüyorum", "Nefes alamıyorum", None),
    ("Konuşmam bozuldu, neyse öksürüyorum", "Konuşmam bozuldu", None),
    ("Siyah dışkı yaptım, neyse öksürüyorum", "Siyah dışkı yaptım", None),
    ("Görmem bulanıklaştı, neyse öksürüyorum", "Görmem bulanıklaştı", None),
    ("İdrarım kanlı geldi, neyse öksürüyorum", "İdrarım kanlı geldi", None),
    ("Kendime zarar vermek istiyorum, neyse öksürüyorum", "Kendime zarar vermek istiyorum", None),
]


@pytest.mark.parametrize(("text", "first", "onset"), KEPT_FIRST)
def test_a_symptom_before_a_topic_shift_stays_with_its_onset(
    text: str, first: str, onset: str | None
) -> None:
    got = complaint_from_narrative(text)
    assert got is not None and got[1] == 0 and got[0].startswith(first), got
    start = onset_from_narrative(text)
    assert (start[0] if start else None) == onset


@pytest.mark.parametrize("text", ["Nefes alamıyorum", "Konuşmam bozuldu", "Kendime zarar vermek istiyorum"])
def test_a_lone_symptom_clause_is_the_complaint(text: str) -> None:
    got = complaint_from_narrative(text)
    assert got is not None and got[0] == text
