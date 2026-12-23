"""Pinned regression (POD-EVAL r61-13, r61-18, r63-15; kits 3c and 3e): «dün bizim sokakta düğün vardı,
sabaha kadar uyuyamadık» typed to the coughing-blood red flag was read as a yes and the visit went red.
It is a story about something else: no reading (the question is asked again), in every department that
has the item, through the deterministic /interpret lanes."""

from __future__ import annotations

import pytest
from site_r17_lanes import lanes
from test_r9_reader import REG, term

from onvizit_protocols.medicines import load_lexicons

LEX = load_lexicons()
TEXT = "dün bizim sokakta düğün vardı, sabaha kadar uyuyamadık"
DEPTS = sorted(d.code for d in REG.departments() if "coughing_blood" in REG.pack(d.code).items)


def test_the_item_is_in_several_departments() -> None:
    assert len(DEPTS) >= 2, DEPTS


@pytest.mark.parametrize("dept", DEPTS)
def test_the_wedding_story_is_no_reading_on_coughing_blood(dept: str) -> None:
    outcome, found = lanes(term(dept, "coughing_blood"), TEXT, LEX)
    assert found == () and outcome != "answer", (dept, outcome, found)


@pytest.mark.parametrize("dept", DEPTS)
def test_blood_in_the_spit_stays_a_yes_on_coughing_blood(dept: str) -> None:
    """MED-VERIFY: the on-topic past "vardı" keeps its yes."""
    outcome, found = lanes(term(dept, "coughing_blood"), "dün kan vardı tükürüğümde", LEX)
    assert [v for v, _ in found] == ["yes"], (dept, outcome, found)


@pytest.mark.parametrize(
    "text", ["dün düğün vardı", "dün bizim sokakta düğün vardı, sabaha kadar uyuyamadık"]
)
def test_the_wedding_story_is_no_yes_on_child_ingestion(text: str) -> None:
    """T1 verification (kit 3f, revision 38): "düğün" was taken for "düğme pil" of child_ingestion."""
    if "child_ingestion" in REG.pack("pediatri").items:
        outcome, found = lanes(term("pediatri", "child_ingestion"), text, LEX)
        assert "yes" not in [v for v, _ in found], (outcome, found)
        assert [v for v, _ in lanes(term("pediatri", "child_ingestion"), "dün düğme pil yuttu", LEX)[1]] == [
            "yes"
        ]


def test_no_red_flag_of_any_pack_reads_the_wedding_story_as_a_yes() -> None:
    for d in sorted(REG.departments(), key=lambda d: d.code):
        for item_id, item in REG.pack(d.code).items.items():
            if item.red_flag and item.kind == "yes_no":
                for text in ("dün düğün vardı", TEXT, "dün akşam misafirimiz vardı", "dün işte çok iş vardı"):
                    found = lanes(term(d.code, item_id), text, LEX)[1]
                    assert "yes" not in [v for v, _ in found], (d.code, item_id, text, found)


def test_a_plain_no_to_a_red_rule_input_is_never_confident() -> None:
    """MED-DIRECTOR: «hayır kullanmıyorum» to ortopedi's on_blood_thinner (a RED-rule input, staff_only:
    derived from the medicine list, so never asked in the booth) and any plain no to any RED-rule input is a
    "no" the patient confirms. A red flag's no is made a check by the booth (the API test; the reader keeps
    its signed confident no, sign-off r22). ortopedi and beyin_cerrahisi on_blood_thinner read as red flags
    here (their decision table) and keep the reader's confident no: they are staff_only and never asked in
    the booth (the API test pins that interpret refuses them)."""
    for d in sorted(REG.departments(), key=lambda d: d.code):
        for item_id, item in REG.pack(d.code).items.items():
            t = term(d.code, item_id)
            if item.kind == "yes_no" and t.red_rule and not t.red_flag:
                for text in ("hayır kullanmıyorum", "hayır", "yok"):
                    found = lanes(t, text, LEX)[1]
                    assert all(c == "needs_check" for v, c in found if v == "no"), (
                        d.code,
                        item_id,
                        text,
                        found,
                    )


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("dahiliye", "severe_bleeding", "dün çok kan vardı"),
        ("dahiliye", "coughing_blood", "dün kan vardı tükürüğümde"),
    ],
)
def test_an_on_topic_vardi_keeps_its_yes(dept: str, item_id: str, text: str) -> None:
    assert [v for v, _ in lanes(term(dept, item_id), text, LEX)[1]] == ["yes"], text


# MED-VERIFY-2 (kit 3f): «kan mafi» / «kan yok» to the blood red flags is a checked no (sim review r3); a
# word that qualifies «kan» (şeker, basınç, tahlil, sulandırıcı, "vermedim") is something else: no "no".
BLOOD_ITEMS = ("coughing_blood", "vomiting_blood", "blood_vomit_stool")
OFF_BLOOD = (
    "kan şekerim yok",
    "kan basıncım yok",
    "kan tahlili yaptırmadım",
    "kan vermedim",
    "kan sulandırıcı kullanmıyorum",
    "baş ilacı almadım",
)


def _blood_flags() -> list[tuple[str, str]]:
    return [
        (d.code, i)
        for d in sorted(REG.departments(), key=lambda d: d.code)
        for i in BLOOD_ITEMS
        if i in REG.pack(d.code).items
    ]


@pytest.mark.parametrize("text", OFF_BLOOD)
def test_a_word_qualifying_kan_is_no_no_on_the_blood_flags(text: str) -> None:
    for dept, item_id in _blood_flags():
        assert "no" not in [v for v, _ in lanes(term(dept, item_id), text, LEX)[1]], (dept, item_id, text)


@pytest.mark.parametrize("text", ["kan mafi", "kan yok"])
def test_a_bare_kan_with_a_no_word_is_a_checked_no_on_the_blood_flags(text: str) -> None:
    for dept, item_id in _blood_flags():
        assert lanes(term(dept, item_id), text, LEX)[1] == (("no", "needs_check"),), (dept, item_id, text)


@pytest.mark.parametrize(
    "item_id",
    ["ha_thunderclap", "worst_headache", "ha_fever_stiff_neck", "gca_visual", "obs_severe_headache_vision"],
)
def test_a_headache_medicine_not_taken_is_no_no_on_the_headache_flags(item_id: str) -> None:
    for d in sorted(REG.departments(), key=lambda d: d.code):
        if item_id in REG.pack(d.code).items:
            assert "no" not in [v for v, _ in lanes(term(d.code, item_id), "baş ilacı almadım", LEX)[1]], (
                d.code,
                item_id,
            )


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("pediatri", "child_dehydration", "hiç çiş yok"),
        ("pediatri", "child_dehydration", "çiş yok"),
        ("ortopedi", "limb_cold_numb", "his yok"),
        ("pediatri", "child_ingestion", "pil yok"),
    ],
)
def test_a_bare_word_whose_absence_is_the_sign_is_never_a_no(dept: str, item_id: str, text: str) -> None:
    """MED-VERIFY-2: the bare-noun no is only «kan» on the blood flags (sim review r3)."""
    if item_id in REG.pack(dept).items:
        assert "no" not in [v for v, _ in lanes(term(dept, item_id), text, LEX)[1]], (dept, item_id, text)


@pytest.mark.parametrize("text", ["hiç çiş yok", "çiş yok", "bezi hiç ıslanmıyor", "bugün hiç çiş yapmadı"])
def test_the_urine_said_absent_is_the_less_urine_sign(text: str) -> None:
    """MED-DIRECTOR inversions: to "… çok daha az çiş yapıyor mu?" no urine is the sign: a checked yes."""
    found = lanes(term("pediatri", "child_dehydration"), text, LEX)[1]
    assert "no" not in [v for v, _ in found], (text, found)


def test_a_plain_no_to_the_less_urine_question_stays_a_no() -> None:
    for text in ("hayır", "hayır çişi normal"):
        assert [v for v, _ in lanes(term("pediatri", "child_dehydration"), text, LEX)[1]] == ["no"], text


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("goz_hastaliklari", "sudden_vision_loss", "gözüm görmüyor"),
        ("goz_hastaliklari", "sudden_vision_loss", "birden göremiyorum"),
        ("noroloji", "sudden_vision_double", "birden göremez oldum"),
        ("beyin_cerrahisi", "sudden_one_side_weakness", "bacağımı hissetmiyorum"),
        ("pediatri", "child_lethargy", "oynamıyor hiç"),
        ("uroloji", "urinary_retention", "çişim yok"),
        ("dahiliye", "low_urine", "idrarım yok"),
    ],
)
def test_an_inability_or_a_loss_is_never_a_no(dept: str, item_id: str, text: str) -> None:
    """MED-DIRECTOR inversions: the words say the sign is there."""
    assert "no" not in [v for v, _ in lanes(term(dept, item_id), text, LEX)[1]], (dept, item_id, text)
