"""End-check edits in the patient's own words (live simulation round 2, 2026-12-11: R2-M1).

A multi-choice edit adds to what the fact already held unless the patient says to remove something
("değil", "yok", "çıkar", "hariç"); words the reader cannot map are reported, never silently lost. A
yes/no edit is read by ``understand`` only (never the keyword "no"); a typed abstention
(``Understanding.abstain``) needs clarification; with no reading at all, an item term in the words is
a "yes" with the words kept as a note, else the fact needs clarification.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.edit_reading import edit_residue, read_choice_edit, read_yes_no_edit


@pytest.fixture(scope="module")
def registry() -> PackRegistry:
    return PackRegistry.load(Path(REPO_PACKS))


def terms(registry: PackRegistry, dept: str, item_id: str) -> ItemTerms:
    return item_terms(registry.pack(dept), item_id)


def test_sites_edit_keeps_what_the_fact_held_and_reports_the_unmapped_words(registry: PackRegistry) -> None:
    sites = terms(registry, "genel", "pain_sites")
    edit = read_choice_edit(sites, ["gogus"], "bel, sag bacak, sol el, kulak")
    # The foot has an option since revision 8, the hand by side since revision 12; the ear has none.
    assert edit.codes == ["gogus", "bel", "sag_bacak", "sol_el"]
    assert edit.unmatched == ("kulak",)


def test_migraine_edit_never_loses_throbbing(registry: PackRegistry) -> None:
    features = terms(registry, "noroloji", "headache_features")
    edit = read_choice_edit(features, ["throbbing", "nausea"], "zonkluyo, midem bulaniyo, isiga bakamiyorum")
    assert edit.codes is not None and {"throbbing", "nausea"} <= set(edit.codes)
    # Revision 9 (C3, B21): the signed option alias "ışığa bakamıyorum" now maps to `light`.
    assert "light" in edit.codes and edit.unmatched == ()


def test_an_unmapped_part_is_reported_and_the_rest_added(registry: PackRegistry) -> None:
    sites = terms(registry, "genel", "pain_sites")
    edit = read_choice_edit(sites, ["gogus"], "dizim, bazen sol kol da")
    assert edit.codes == ["gogus", "sol_kol"]
    assert edit.unmatched == ("dizim",)
    # Revision 9 (C3): "bağrım/boğrum" is a signed alias of `gogus`, no longer unmatched.
    edit = read_choice_edit(sites, ["gogus"], "bogrum, bazen sol kol da")
    assert edit.codes == ["gogus", "sol_kol"] and edit.unmatched == ()


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("bel değil, sol kol", ["gogus", "sol_kol"]),
        ("beli çıkar", ["gogus"]),
        ("bel hariç", ["gogus"]),
        ("bel yok, sağ bacak var", ["gogus", "sag_bacak"]),
    ],
)
def test_a_removal_word_takes_options_out(registry: PackRegistry, text: str, codes: list[str]) -> None:
    sites = terms(registry, "genel", "pain_sites")
    assert read_choice_edit(sites, ["gogus", "bel"], text).codes == codes


def test_none_replaces_and_a_real_option_drops_none(registry: PackRegistry) -> None:
    features = terms(registry, "noroloji", "headache_features")
    assert read_choice_edit(features, ["nausea"], "hiçbiri").codes == ["none"]
    assert read_choice_edit(features, ["none"], "midem bulanıyor").codes == ["nausea"]


def test_nothing_mapped_or_everything_removed_is_unreadable(registry: PackRegistry) -> None:
    sites = terms(registry, "genel", "pain_sites")
    edit = read_choice_edit(sites, ["bel"], "mavi bulut")
    assert edit.codes is None and edit.unmatched == ("mavi bulut",)
    assert read_choice_edit(sites, ["bel"], "bel değil").codes is None


@pytest.mark.parametrize(
    ("dept", "item_id", "text", "value", "noted"),
    [
        # Karadeniz: "no pain now, it comes on the stairs" is never the keyword "no". ``understand``
        # abstains (episodic), so the edit needs clarification: no term "yes" over an abstention.
        ("genel", "pain_present", "su an yok, merdiven cikinca oluyi", None, False),
        ("genel", "pain_present", "su an yok, merdiven cikinca agriyo", None, False),
        ("genel", "pain_present", "bazen oluyor ama şimdi yok", None, False),
        ("genel", "pain_present", "merdivende ağrıyor dedim ya", None, False),
        ("genel", "current_medicines", "Hayır, düzenli ilaç yok", "no", False),
        # Migraine aura: no yes/no word, but the item's own term ("göz").
        ("noroloji", "vision_change", "agridan 20 dk once gozumde zigzag simsekler", "yes", True),
        ("noroloji", "vision_change", "agridan 20 dk once zigzag simsekler", None, False),
        ("noroloji", "vision_change", "gözüm bulanık görüyor bazen", "yes", False),
    ],
)
def test_yes_no_edit(
    registry: PackRegistry, dept: str, item_id: str, text: str, value: str | None, noted: bool
) -> None:
    edit = read_yes_no_edit(terms(registry, dept, item_id), text)
    assert (edit.value, edit.noted) == (value, noted)


# ------------------------------------------------------------------ round 3 (M3): detail beyond the code


@pytest.mark.parametrize(
    ("dept", "item_id", "value", "text", "numbers_used", "residue"),
    [
        ("kardiyoloji", "smoking", "current", "evet kirk senedur iciyrum", False, ("kirk", "senedur")),
        ("kardiyoloji", "smoking", "current", "evet içiyorum", False, ()),
        ("noroloji", "headache_frequency", "weekly", "haftada 3", False, ("3",)),
        ("noroloji", "vision_change", "yes", "evet zikzak ışıklar", False, ("zikzak", "isiklar")),
        ("noroloji", "vision_change", "yes", "evet", False, ()),
        ("genel", "onset", "months", "2 ay önce", True, ()),  # the amount went to onset_amount
        ("genel", "current_medicines", "no", "Hayır, düzenli ilaç yok", False, ()),
    ],
)
def test_edit_residue(
    registry: PackRegistry, dept: str, item_id: str, value: str, text: str, numbers_used: bool, residue: tuple
) -> None:
    assert edit_residue(terms(registry, dept, item_id), value, text, numbers_used) == residue


def test_detail_without_a_yes_stays_unreadable(registry: PackRegistry) -> None:
    """Words with no yes/no reading and no item term never confirm a told "yes" (P2): "zikzak ışıklar"
    alone reads like "mavi bulut"; with "evet" it is a yes whose words are kept (``edit_residue``)."""
    vision = terms(registry, "noroloji", "vision_change")
    assert read_yes_no_edit(vision, "zikzak ışıklar").value is None
    assert read_yes_no_edit(vision, "mavi bulut").value is None
    assert read_yes_no_edit(vision, "evet zikzak ışıklar").value == "yes"
