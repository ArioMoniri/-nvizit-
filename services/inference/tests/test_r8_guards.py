"""Sim review round 8 (2026-12-12): F5 and F6 in the extraction guards.

* F5 (P5): "ateş düşürücü şurup veriyorum düşüyo ama 4-5 saat sonra yine çıkıyo" became
  ``antipyretic_hours_ago=4`` (the real answer was 3) and ``current_medicines=yes``. A ``*_ago`` number
  needs "önce/oldu/verdim/içtim" near it and never sits next to "sonra" or "saatte bir"; as-needed use
  ("ateş çıkınca", "gerektikçe") is never regular use.
* F6 (P7): "uyku mafi. hep yorgun ben" became ``drowsy_confused=yes`` and closed the story as a red flag.
  A "yes" on it needs a real cue ("uykulu", "kafam karışık").
"""

from __future__ import annotations

import pytest
from onvizit_inference.lanes.catalogue import CatalogueItem, Unit
from onvizit_inference.lanes.extract import validate_output
from onvizit_inference.lanes.guards import ago_unanchored
from onvizit_inference.pii import scrub


def run(facts, catalogue, text, department="pediatri"):
    parsed = {
        "facts": [{"item_id": i, "value": v, "quote": q} for i, v, q in facts],
        "yellow_review_candidates": [],
    }
    return validate_output(parsed, catalogue, scrub(text), "tr", department=department)


def kept(v) -> dict[str, object]:
    return {f["item_id"]: f["value"] for f in v.facts}


HOURS_AGO = CatalogueItem(
    item_id="antipyretic_hours_ago",
    label_tr="Son ateş düşürücüden bu yana",
    kind="number",
    unit=Unit(code="saat", text_tr="saat"),
)
LMP = CatalogueItem(
    item_id="lmp_days_ago", label_tr="Son adet tarihi", kind="number", unit=Unit(code="gun", text_tr="gün")
)
MEDS = CatalogueItem(item_id="current_medicines", label_tr="Düzenli kullanılan ilaç", kind="yes_no")
DROWSY = CatalogueItem(
    item_id="drowsy_confused",
    label_tr="Aşırı uyku hâli ya da kafa karışıklığı",
    label_texts=["Very drowsy or muddled"],
    kind="yes_no",
    red_flag=True,
)
FATIGUE = CatalogueItem(item_id="fatigue", label_tr="Halsizlik", kind="yes_no")
P5 = "ateş düşürücü şurup veriyorum düşüyo ama 4-5 saat sonra yine çıkıyo"


# --------------------------------------------------------------------------- F5 hours ago


@pytest.mark.parametrize(
    ("text", "quote", "value"),
    [
        (P5, "4-5 saat sonra yine çıkıyo", 4),  # P5, live
        (P5, "4-5 saat", 4),
        (P5, "5 saat sonra", 5),
        ("4 saatte bir veriyorum", "4 saatte bir", 4),
        ("her 6 saatte bir şurup", "6 saatte bir", 6),
    ],
)
def test_f5_an_hours_ago_number_next_to_sonra_or_saatte_bir_is_dropped(text, quote, value):
    v = run([("antipyretic_hours_ago", value, quote)], [HOURS_AGO], text)
    assert v.facts == [] and v.dropped == {"ago_unanchored": 1}


@pytest.mark.parametrize(
    ("text", "quote", "value"),
    [
        ("şurup verdim düştü ama yine çıktı", "şurup verdim", 3),  # no number at all
        ("ateşi 4 derece", "4 derece", 4),  # a number with no anchor
    ],
)
def test_f5_an_hours_ago_number_with_no_anchor_is_dropped(text, quote, value):
    v = run([("antipyretic_hours_ago", value, quote)], [HOURS_AGO], text)
    assert v.facts == [] and sum(v.dropped.values()) == 1


@pytest.mark.parametrize(
    ("text", "quote", "value"),
    [
        ("3 saat önce verdim", "3 saat önce", 3),
        ("en son üç saat önce şurup verdim", "üç saat önce", 3),
        ("şurubu vereli 2 saat oldu", "2 saat oldu", 2),
        ("şurubu 4 saat önce içirdim, 4-5 saat sonra yine çıkıyor", "4 saat önce", 4),
        ("1 saat önce verdim", "1 saat önce", 1),
        ("ilacı verdim 2 saat önce", "2 saat önce", 2),
    ],
)
def test_f5_an_anchored_hours_ago_number_is_kept(text, quote, value):
    v = run([("antipyretic_hours_ago", value, quote)], [HOURS_AGO], text)
    assert kept(v) == {"antipyretic_hours_ago": value}


def test_f5_days_ago_said_in_weeks_is_kept():
    text = "son adetim 2 hafta önce"
    v = run([("lmp_days_ago", 14, "2 hafta önce")], [LMP], text, "kadin_dogum")
    assert kept(v) == {"lmp_days_ago": 14}


def test_f5_the_guard_reads_only_ago_items():
    assert not ago_unanchored(MEDS, "yes", "4 saat sonra", 0, 12)
    assert ago_unanchored(HOURS_AGO, 4, "4 saat sonra", 0, 12)


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("ateş çıkınca şurup veriyorum", "ateş çıkınca şurup veriyorum"),
        ("gerektikçe ağrı kesici içiyorum", "gerektikçe ağrı kesici içiyorum"),
        ("ağrıyınca ilaç alıyorum", "ağrıyınca ilaç alıyorum"),
    ],
)
def test_f5_as_needed_medicine_is_never_regular_use(text, quote):
    text = f"karnım ağrıyor. {text}"
    v = run([("current_medicines", "yes", quote)], [MEDS], text, "dahiliye")
    assert v.facts == [] and v.dropped == {"as_needed_not_regular": 1}


def test_f5_regular_medicine_is_kept():
    quote = "her gün tansiyon ilacı içiyorum"
    v = run([("current_medicines", "yes", quote)], [MEDS], f"karnım ağrıyor. {quote}", "dahiliye")
    assert kept(v) == {"current_medicines": "yes"}


# --------------------------------------------------------------------------- F6 drowsy needs a cue


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("uyku mafi. hep yorgun ben", "uyku mafi"),  # P7, live
        ("uyku mafi. hep yorgun ben", "hep yorgun ben"),
        ("gece uyuyamıyorum, çok yorgunum", "gece uyuyamıyorum"),
        ("uykusuzum", "uykusuzum"),
        ("uyku yok bende, kafa yorgun", "uyku yok bende, kafa yorgun"),
    ],
)
def test_f6_drowsy_yes_from_sleeplessness_or_fatigue_is_dropped(text, quote):
    text = f"karnım ağrıyor. {text}"
    v = run([("drowsy_confused", "yes", quote)], [DROWSY, FATIGUE], text, "dahiliye")
    assert v.facts == [] and v.dropped == {"cue_missing": 1}


@pytest.mark.parametrize(
    ("text", "quote"),
    [
        ("dünden beri çok uykulu, kafası karışık", "çok uykulu"),
        ("kafam karışık, ne yaptığımı bilmiyorum", "kafam karışık"),
    ],
)
def test_f6_drowsy_yes_with_a_real_cue_is_kept(text, quote):
    text = f"karnım ağrıyor. {text}"
    v = run([("drowsy_confused", "yes", quote)], [DROWSY], text, "dahiliye")
    assert kept(v) == {"drowsy_confused": "yes"}


def test_f6_fatigue_is_still_read_from_yorgun():
    text = "uyku mafi. hep yorgun ben"
    v = run([("fatigue", "yes", "hep yorgun ben")], [DROWSY, FATIGUE], text, "dahiliye")
    assert kept(v) == {"fatigue": "yes"}
