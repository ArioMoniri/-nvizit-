"""The full outpatient department list: gating and red flags on the real packs."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.summary import build_patient_summary


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def replay(engine: SessionEngine, dept: str, answers: list[tuple[str, Any]]) -> Any:
    log = Log().start(dept)
    for item_id, value in answers:
        assert item_id in engine.replay(log.events).active_items, (dept, item_id)
        log.answer(item_id, value)
    return engine.replay(log.events)


ADULT_WOMAN = [("sex", "kadin"), ("age_years", 30)]

# (department, answers that open the item, red-flag item)
RED_FLAGS = [
    ("kadin_dogum", [*ADULT_WOMAN, ("pregnancy", "yes")], "preg_vaginal_bleeding"),
    ("kadin_dogum", [*ADULT_WOMAN, ("pregnancy", "yes")], "preg_severe_abdominal_pain"),
    ("kadin_dogum", [*ADULT_WOMAN, ("pregnancy", "yes")], "preg_reduced_movements"),
    ("kadin_dogum", [*ADULT_WOMAN, ("pregnancy", "yes")], "preg_fluid_leak"),
    ("genel_cerrahi", [], "severe_pain_rigid_abdomen"),
    ("genel_cerrahi", [], "vomiting_blood"),
    ("uroloji", [], "urinary_retention"),
    ("uroloji", [("sex", "erkek")], "sudden_testicular_pain"),
    ("kulak_burun_bogaz", [], "breathing_difficulty_noisy"),
    ("kulak_burun_bogaz", [], "cannot_swallow_saliva"),
    ("goz_hastaliklari", [], "sudden_vision_loss"),
    ("goz_hastaliklari", [], "painful_red_eye_vision"),
    ("goz_hastaliklari", [], "chemical_eye_injury"),
    ("beyin_cerrahisi", [], "sudden_one_side_weakness"),
    # Revision 11 (owner decision "only with back pain"): opened by a back or leg pain.
    ("beyin_cerrahisi", [("pain_present", "yes"), ("pain_sites", ["bel"])], "bladder_bowel_change"),
    ("kalp_damar_cerrahisi", [], "cold_painful_limb"),
    ("kalp_damar_cerrahisi", [], "tearing_chest_back_pain"),
    ("dermatoloji", [], "rash_with_mouth_eye_sores"),
    ("dermatoloji", [], "sudden_face_swelling"),
    ("gastroenteroloji", [], "blood_vomit_stool"),
    ("gastroenteroloji", [], "abd_sudden_severe"),
    ("enfeksiyon_hastaliklari", [("fever_present", "yes")], "fever_stiff_neck"),
    ("enfeksiyon_hastaliklari", [("fever_present", "yes")], "fever_non_fading_rash"),
    ("tibbi_onkoloji", [("recent_chemotherapy", "yes")], "fever_after_chemo"),
    ("dis_hekimligi", [], "face_neck_swelling_airway"),
    ("psikiyatri", [], "harm_to_others"),
    ("psikiyatri", [], "self_harm_thoughts"),
    ("pediatri", [], "child_lethargy"),
    ("pediatri", [], "child_breathing_difficulty"),
    ("pediatri", [], "child_dehydration"),
    ("pediatri", [], "child_seizure"),
    ("hematoloji", [], "self_harm_thoughts"),
]


@pytest.mark.parametrize(("dept", "before", "flag"), RED_FLAGS)
def test_department_red_flag_goes_red(engine: SessionEngine, dept: str, before: list[Any], flag: str) -> None:
    state = replay(engine, dept, [*before, (flag, "yes")])
    assert state.screen == "red", (dept, flag)
    assert state.triage["level"] == "RED"


@pytest.mark.parametrize(("dept", "before", "flag"), RED_FLAGS)
def test_department_red_flag_answered_no_stays_out_of_red(
    engine: SessionEngine, dept: str, before: list[Any], flag: str
) -> None:
    assert replay(engine, dept, [*before, (flag, "no")]).screen != "red"


def test_pregnancy_red_flags_wait_for_a_pregnancy(engine: SessionEngine) -> None:
    state = replay(engine, "kadin_dogum", [*ADULT_WOMAN, ("pregnancy", "no")])
    assert "preg_fluid_leak" not in state.active_items
    # The obstetric history is asked in the obstetrics pack, and elsewhere only in a pregnancy.
    assert "gravida" in state.active_items
    other = replay(engine, "dahiliye", [*ADULT_WOMAN, ("pregnancy", "no")])
    assert "gravida" not in other.active_items and "father_blood_group" not in other.active_items
    pregnant = replay(engine, "dahiliye", [*ADULT_WOMAN, ("pregnancy", "yes")])
    assert {"lmp_days_ago", "gravida"} <= set(pregnant.active_items)
    # Revision 11, shorten the core: the partner's blood group is filled at the visit, never asked.
    assert "father_blood_group" not in pregnant.active_items


def test_testicular_question_only_for_men(engine: SessionEngine) -> None:
    assert "sudden_testicular_pain" not in replay(engine, "uroloji", [("sex", "kadin")]).active_items


def test_infant_fever_is_red_only_under_three_months(engine: SessionEngine) -> None:
    baby = replay(
        engine, "pediatri", [("age_years", 0), ("infant_under_3_months", "yes"), ("child_fever", "yes")]
    )
    assert baby.screen == "red" and "r_infant_fever" in baby.triage["rules_fired"]
    older_baby = replay(
        engine, "pediatri", [("age_years", 0), ("infant_under_3_months", "no"), ("child_fever", "yes")]
    )
    assert older_baby.screen != "red"
    child = replay(engine, "pediatri", [("age_years", 6), ("child_fever", "yes")])
    assert "infant_under_3_months" not in child.active_items and child.screen != "red"


def test_children_are_asked_about_as_your_child(repo: PackRegistry) -> None:
    pack = repo.pack("pediatri")
    for item_id in ("chief_complaint", "allergies", "current_medicines", "severe_bleeding", "child_fever"):
        assert "çocuğunuz" in pack.items[item_id].text_tr.lower(), item_id
    assert "pain_present" not in pack.items  # adult core questions are not in the child core


def test_child_pregnancy_question_only_from_twelve(engine: SessionEngine) -> None:
    assert "pregnancy" not in replay(engine, "pediatri", [("sex", "kadin"), ("age_years", 8)]).active_items
    assert "pregnancy" in replay(engine, "pediatri", [("sex", "kadin"), ("age_years", 14)]).active_items


def test_new_common_questions_open_their_details(engine: SessionEngine) -> None:
    state = replay(
        engine, "genel", [("onset", "few_days"), ("pain_present", "yes"), ("chronic_illness", "yes")]
    )
    assert {"pain_score", "pain_sites", "pain_qualities"} <= set(state.active_items)
    # Onset amount and unit are never asked (derived from the onset answer's own words).
    assert not {"onset_unit", "onset_amount"} & set(state.active_items)
    assert "chronic_illness_list" in state.active_items
    today = replay(engine, "genel", [("onset", "today"), ("pain_present", "no")])
    assert "pain_score" not in today.active_items


def _summary_values(
    repo: PackRegistry, dept: str, answers: dict[str, Any], lang: str = "tr"
) -> dict[str, str]:
    pack = repo.pack(dept)
    stored = {k: {"value": v, "evidence": []} for k, v in answers.items()}
    localized = repo.localized(dept, lang) if lang != "tr" else None
    out = build_patient_summary(pack, list(answers), stored, set(), set(), "GREEN", localized)
    return {i["item_id"]: i["value_tr"] for s in out["sections"] for i in s["items"]}


def test_summary_reads_onset_lmp_and_bmi_together(repo: PackRegistry) -> None:
    values = _summary_values(
        repo,
        "kadin_dogum",
        {"onset_unit": "gun", "onset_amount": 3, "lmp_days_ago": 44, "height_cm": 170, "weight_kg": 70},
    )
    assert values["onset_amount"] == "3 gün önce"
    assert values["lmp_days_ago"] == "6 hafta, 2 gün önce"
    assert values["weight_kg"] == "70 kilogram (VKİ 24,2, beyan)"
    en = _summary_values(repo, "kadin_dogum", {"onset_unit": "hafta", "onset_amount": 2}, "en")
    assert en["onset_amount"] == "2 weeks ago"


def test_pain_options_match_the_exam_form_codes(repo: PackRegistry) -> None:
    items = repo.pack("genel").items
    assert [o.code for o in items["pain_sites"].options] == [
        "bas",
        "boyun",
        "bogaz",
        "sirt",
        "gogus",
        "bel",
        # Pack revision 17 (sign-off item 8): the flank by side.
        "sag_yan",
        "sol_yan",
        "karin",
        "alt_karin",
        "kasik_sag",
        "kasik_sol",
        "sag_omuz",
        "sol_omuz",
        "sag_kol",
        "sol_kol",
        "sag_el",
        "sol_el",
        "sag_kalca",
        "sol_kalca",
        "sag_diz",
        "sol_diz",
        "sag_bacak",
        "sol_bacak",
        "sag_ayak",
        "sol_ayak",
        "tum_vucut",
        "ameliyat_yeri",
        "diger",
    ]  # sag_ayak, sol_ayak: SIGNOFF.md revision 8 (round-4 C4); shoulder, hand, hip, knee: revision 12;
    # bogaz, alt_karin, kasik_sag, kasik_sol: revision 16 (item 16)
    assert [o.code for o in items["pain_qualities"].options] == [
        "kunt",
        "yanici",
        "batici",
        "derin",
        "keskin",
        "yayilan",
        "hassasiyet",
        "dolgunluk",
        "zonklayici",
        "saplanici",
        "sikistirici",
        "sizlayici",
        "diger",
    ]  # fmt: skip  (sizlayici: revision 16, item 6)
    assert [o.code for o in items["pain_frequency"].options] == ["aralikli", "surekli"]
    assert {o.code for o in items["blood_group"].options} >= {
        "a_rh_pozitif",
        "sifir_rh_negatif",
        "bilmiyorum",
    }


def test_patient_summary_order_puts_complaint_pain_history_and_medicines_first(repo: PackRegistry) -> None:
    sections = [s.id for s in repo.pack("genel").sections]
    assert sections[:4] == ["complaint", "pain", "history", "medications"]
