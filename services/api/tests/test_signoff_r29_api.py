"""Clinical sign-off revision 29 (owner decision 130, docs/review/signoff-r29.md S2) through the staff view: a
YELLOW raised by an unanswered red flag shows the signed staff line "Yanıtlanmadı: {yanitlar}", the slot
filled with the signed label of each red flag left unknown and "(bilinmiyor)". For every one of the eight
rules, in every department pack that has it, and for every red flag the rule reads. Staff only, Turkish;
the level is the triage engine's, unchanged. Real content/packs; no patient words."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from onvizit_protocols import PackRegistry
from onvizit_protocols.triage import evaluate

from onvizit_api.staff_view import staff_notes

ROOT = Path(__file__).resolve().parents[3]
RULES = (
    "y_child_red_flag_unknown",
    "y_red_flag_unknown",
    "y_allergy_reaction_unknown",
    "y_self_harm_unknown",
    "y_harm_to_others_unknown",
    "y_cp_ddx_red_flag_unknown",
    "y_ha_ddx_red_flag_unknown",
    "y_abd_ddx_red_flag_unknown",
)
_REPO = PackRegistry.load(ROOT / "content" / "packs")


def _leaves(p: Any) -> list[str]:
    if p.item is not None:
        return [p.item]
    return [i for child in p.all_ or p.any_ or () for i in _leaves(child)]


def _cases() -> list[tuple[str, str, str]]:
    out = []
    for dept in sorted(d.code for d in _REPO.departments()):
        for rule in _REPO.pack(dept).yellow_rules:
            if rule.id in RULES:
                out += [(dept, rule.id, item) for item in _leaves(rule.when)]
    return out


CASES = _cases()


def _label(dept: str, item: str) -> str:
    return str(_REPO.pack(dept).items[item].label_tr)


def _yellow_notes(dept: str, answers: dict[str, Any]) -> tuple[set[str], list[str]]:
    pack = _REPO.pack(dept)
    result = evaluate(pack, answers)
    notes = staff_notes(pack, {k: {"value": v} for k, v in answers.items()}, result.rules_fired, result.level)
    return set(result.rules_fired), [n["text_tr"] for n in notes if n["code"] == "yellow_note"]


def test_every_rule_is_covered() -> None:
    assert {rule for _, rule, _ in CASES} == set(RULES)
    assert {d for d, r, _ in CASES if r == "y_red_flag_unknown"} == {
        "beyin_cerrahisi",
        "dahiliye",
        "dermatoloji",
        "dis_hekimligi",
        "endokrinoloji",
        "enfeksiyon_hastaliklari",
        "gastroenteroloji",
        "genel_cerrahi",
        "gogus_hastaliklari",
        "goz_hastaliklari",
        "kadin_dogum",
        "kalp_damar_cerrahisi",
        "kardiyoloji",
        "kulak_burun_bogaz",
        "noroloji",
        "ortopedi",
        "tibbi_onkoloji",
        "uroloji",
        # Pack revision 31 (decision 134, N18) and pack revision 33 (decision 155, signed in decision 160):
        # the
        # departments that gained red flags (FTR in both).
        "fiziksel_tip_rehabilitasyon",
        "hematoloji",
        "nefroloji",
        "psikiyatri",
        "romatoloji",
    }
    assert {d for d, r, _ in CASES if r == "y_child_red_flag_unknown"} == {"pediatri"}
    assert {d for d, r, _ in CASES if r == "y_harm_to_others_unknown"} == {"psikiyatri"}


@pytest.mark.parametrize(("dept", "rule", "item"), CASES)
def test_the_unknown_red_flag_is_named_on_the_staff_line(dept: str, rule: str, item: str) -> None:
    fired, notes = _yellow_notes(dept, {item: "unknown"})
    assert rule in fired, (dept, rule, item, fired)
    assert f"Yanıtlanmadı: {_label(dept, item)} (bilinmiyor)" in notes, notes


@pytest.mark.parametrize(("dept", "rule", "item"), CASES)
def test_no_line_when_the_red_flag_is_answered(dept: str, rule: str, item: str) -> None:
    fired, notes = _yellow_notes(dept, {item: "no"})
    assert rule not in fired
    assert not [n for n in notes if n.startswith("Yanıtlanmadı:")], notes


def test_the_doc_examples_render_as_signed() -> None:
    """The examples of docs/review/signoff-r29.md S2, in the shorter wording the owner signed."""
    # Pack revision 31 (decision 134, L1): the signed label stays on the second half of the split question.
    _, notes = _yellow_notes("pediatri", {"child_dry_mouth": "unknown"})
    assert "Yanıtlanmadı: Sıvı kaybı belirtileri (bilinmiyor)" in notes
    _, notes = _yellow_notes("pediatri", {"child_dehydration": "unknown"})
    assert "Yanıtlanmadı: Az çiş yapma (bilinmiyor)" in notes
    _, notes = _yellow_notes("ortopedi", {"limb_cold_numb": "unknown"})
    assert "Yanıtlanmadı: Yaralı uzuvda soğukluk veya his kaybı (bilinmiyor)" in notes
    _, notes = _yellow_notes("psikiyatri", {"harm_to_others": "unknown"})
    assert "Yanıtlanmadı: Başkasına zarar verme düşüncesi (bilinmiyor)" in notes
    _, notes = _yellow_notes("genel", {"self_harm_thoughts": "unknown"})
    assert "Yanıtlanmadı: Kendine zarar verme düşüncesi (bilinmiyor)" in notes


def test_two_unknown_red_flags_are_named_in_rule_order() -> None:
    pack = _REPO.pack("noroloji")
    rule = next(r for r in pack.yellow_rules if r.id == "y_red_flag_unknown")
    first, second = _leaves(rule.when)[:2]
    fired, notes = _yellow_notes("noroloji", {first: "unknown", second: "unknown"})
    assert "y_red_flag_unknown" in fired
    want = (
        f"Yanıtlanmadı: {_label('noroloji', first)} (bilinmiyor), {_label('noroloji', second)} (bilinmiyor)"
    )
    assert want in notes, notes


def test_the_level_is_unchanged_yellow() -> None:
    """A staff line never triages: one unknown red flag alone is still YELLOW, never RED."""
    for dept, _, item in CASES:
        assert evaluate(_REPO.pack(dept), {item: "unknown"}).level == "YELLOW", (dept, item)
