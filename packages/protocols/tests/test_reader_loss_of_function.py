"""P0 #463 (MED-DIRECTOR): on a red flag whose finding is the loss of a function (urine, tears, sight,
feeling, movement, responsiveness), a reply saying the function is absent says the finding itself. It is
a checked yes ("hiç çiş yok" to "… çok daha az çiş yapıyor mu?"), never the "no" that its negation word
looks like. The rule is item-scoped (``understand._LOSS_OF_FUNCTION``), so no other item's reading moves.
The readings are the booth's deterministic lanes (``site_r17_lanes``), as in MED-DIRECTOR's gate."""

from __future__ import annotations

import pytest
from site_r17_lanes import lanes
from test_r9_reader import REG, term

from onvizit_protocols.understand import _LOSS_OF_FUNCTION, loss_of_function_said

YES = ("answer", (("yes", "needs_check"),))
NO = ("answer", (("no", "needs_check"),))


def _depts(item_id: str) -> list[str]:
    return [d.code for d in REG.departments() if item_id in REG.pack(d.code).items]


def _cases(table: dict[str, list[str]]) -> list[tuple[str, str, str]]:
    return [(d, i, t) for i, texts in table.items() for d in _depts(i) for t in texts]


#: Every inversion of MED-DIRECTOR's gate (medd_offneg.py, INV block) and of #463, plus forms of the same.
ABSENT = {
    "child_dehydration": [
        "hiç çiş yok",
        "çiş yok",
        "çiş yapmıyor",
        "hiç çiş yapmıyor",
        "bugün hiç çiş yapmadı",
        "bezi hiç ıslanmıyor",
        "bezini ıslatmıyor",
        "sabahtan beri çişi yok",
        "evet hiç yapmıyor",
        "hiç yapmıyor",
        "çişi gelmiyor",
        "çişini yapmıyor",
        "dünden beri çiş yapmadı",
        "bezi kuru",
        "bezi hep kuru",
        "hiç ıslatmıyor",
        "altını ıslatmıyor",
    ],
    "child_dry_mouth": [
        "gözyaşı yok",
        "hiç gözyaşı yok",
        "gözyaşı gelmiyor",
        "gözyaşı akmıyor",
        "göz yaşı yok",
    ],
    "low_urine": [
        "idrarım yok",
        "hiç çişim gelmedi",
        "hiç idrar yapmıyorum",
        "çişim gelmiyor",
        "idrarım gelmiyor",
        "idrar çıkmıyor",
    ],
    "uro_low_urine": ["idrarım yok", "hiç çişim gelmedi", "hiç idrar yapmıyorum", "idrarım gelmiyor"],
    "urinary_retention": [
        "idrarım hiç gelmiyor",
        "çişim yok",
        "hiç işeyemiyorum",
        "idrarım yok",
        "idrar yapamıyorum",
    ],
    "child_lethargy": [
        "oynamıyor hiç",
        "hiç tepki vermiyor",
        "gözünü açmıyor",
        "uyanmıyor",
        "tepkisi yok",
        "uyandıramıyorum",
    ],
    "preg_reduced_movements": ["bebek hiç hareket etmiyor", "bebeği hissetmiyorum", "hiç hareket yok"],
    "sudden_vision_loss": ["birden göremiyorum", "gözüm görmüyor", "hiçbir şey göremiyorum"],
    "sudden_vision_double": ["birden göremez oldum", "gözüm görmüyor"],
    "sudden_one_side_weakness": [
        "kolumu kaldıramıyorum",
        "bacağımı hissetmiyorum",
        "sağ elimi oynatamıyorum",
        "kolumu hissetmiyorum",
    ],
    "saddle_anaesthesia": ["apış aramı hissetmiyorum", "oturunca hiçbir şey hissetmiyorum", "his yok"],
    "cold_painful_limb": ["bacağımı hissetmiyorum", "his yok", "hiç his yok"],
    "limb_cold_numb": ["his yok", "hiç his yok", "bacağımı hissetmiyorum"],
    "bladder_bowel_change": ["idrarımı tutamıyorum", "çişimi hissetmiyorum"],
    "mscc_symptoms": ["bacaklarımı hissetmiyorum", "idrarımı tutamıyorum"],
}


@pytest.mark.parametrize(("dept", "item_id", "text"), _cases(ABSENT))
def test_the_function_said_absent_is_a_checked_yes(dept: str, item_id: str, text: str) -> None:
    assert lanes(term(dept, item_id), text) == YES


#: The function said present, or the deficit denied: a checked no as before.
DENIED = {
    "child_dehydration": [
        "çiş yapıyor, normal",
        "hayır, azalmadı",
        "hayır",
        "yok",
        "çişi normal",
        "hayır çiş yapıyor",
        "çişini yapıyor",
        "az yapmıyor",
        "hayır, çişini yapıyor, bezi ıslanıyor",
    ],
    "child_dry_mouth": ["hayır", "yok", "ağzı kuru değil"],
    "low_urine": ["hayır, azalmadı", "hayır", "yok", "idrarım normal", "az değil"],
    "uro_low_urine": ["hayır, azalmadı", "hayır", "yok"],
    "urinary_retention": ["hayır yapabiliyorum", "rahat yapıyorum", "hayır", "yok"],
    "child_lethargy": ["hayır oynuyor", "biraz halsiz ama oynuyor", "zorlanmıyorum", "hayır", "yok"],
    "preg_reduced_movements": ["hareket ediyor", "hareketleri normal", "azalmadı", "hayır", "yok"],
    "sudden_vision_loss": ["hayır", "yok"],
    "sudden_vision_double": ["çift görmüyorum", "çift görme yok", "hayır", "yok"],
    "sudden_one_side_weakness": ["güçsüzlük yok", "uyuşma yok", "hayır", "yok"],
    "saddle_anaesthesia": ["uyuşma yok", "hayır", "yok"],
    "cold_painful_limb": ["soğukluk yok", "ağrı yok", "hayır", "yok"],
    "limb_cold_numb": ["soğukluk yok", "hayır", "yok"],
    "bladder_bowel_change": ["sorun yok", "hayır", "yok"],
    "mscc_symptoms": ["güçsüzlük yok", "sorun yok", "hayır", "yok"],
}


@pytest.mark.parametrize(("dept", "item_id", "text"), _cases(DENIED))
def test_the_function_said_present_or_the_deficit_denied_stays_a_checked_no(
    dept: str, item_id: str, text: str
) -> None:
    assert lanes(term(dept, item_id), text) == NO


#: Replies that name nothing of the lost function: never a yes from this rule.
NOT_THE_FUNCTION = {
    "child_dehydration": [
        "kan yok",
        "bez yok",
        "bezi yok",
        "bezini değiştirmedim",
        "gözyaşı gelmiyor",
        "ağzı kuru değil ama gözyaşı gelmiyor",
        "çiş sorunu yok",
        "çişinde sorun yok",
        "çişi az değil",
        "çiş yapmıyor mu?",
    ],
    "child_dry_mouth": ["gözyaşı geliyor", "kan yok"],
    "low_urine": ["kan yok", "idrarda yanma yok", "idrar sorunum yok"],
    "sudden_vision_loss": [
        "gözümde ağrı yok",
        "gözlük kullanmıyorum",
        "göz damlası kullanmıyorum",
        "kan yok",
        # "I saw no blood" (the melena replies of the reader corpus) says nothing of sight.
        "kan görmedim, dışkım kömür gibiydi",
        "kusmadım, kan görmedim. dışkım siyahtı",
    ],
    "sudden_vision_double": ["çift görmüyorum", "bulanık görmüyorum", "kan görmedim", "kan yok"],
    # A worry about "if it does not move" is not the sign said.
    "preg_reduced_movements": ["hamileyim. bebek kıpırdamazsa diye korkuyorum"],
    "sudden_one_side_weakness": ["ağrım yok", "kan yok"],
    "single_kidney": ["tek yok", "tek böbreğim yok"],
}


@pytest.mark.parametrize(("dept", "item_id", "text"), _cases(NOT_THE_FUNCTION))
def test_a_reply_naming_nothing_of_the_function_takes_no_yes_from_it(
    dept: str, item_id: str, text: str
) -> None:
    it = term(dept, item_id)
    assert not loss_of_function_said(it, text)
    if item_id == "single_kidney":
        # Not a loss of function: no rule here; a bare qualifier "tek yok" is never a "no" (MED-VERIFY-2).
        assert "no" not in [v for v, _ in lanes(it, text)[1]]


@pytest.mark.parametrize(
    ("dept", "item_id", "text", "expected"),
    [
        # A bare echo of the question's verb may deny the question or say no urine at all: never a no.
        *[
            (d, "child_dehydration", t, ("none", ()))
            for d in _depts("child_dehydration")
            for t in ("yapmıyor", "yapmadı")
        ],
        # "hayır" said with it stays a no, as before (confident).
        *[
            (d, "child_dehydration", "hayır yapmıyor", ("answer", (("no", "confident"),)))
            for d in _depts("child_dehydration")
        ],
        # rev38 checklist (MED-DIRECTOR 14:36): kept.
        *[(d, "child_dry_mouth", "ağzı kuru ama gözyaşı geliyor", YES) for d in _depts("child_dry_mouth")],
        *[(d, "child_dry_mouth", "gözyaşı geliyor", ("none", ())) for d in _depts("child_dry_mouth")],
    ],
)
def test_echoes_and_the_rev38_child_probes(
    dept: str, item_id: str, text: str, expected: tuple[str, tuple[tuple[str, str], ...]]
) -> None:
    assert lanes(term(dept, item_id), text) == expected


@pytest.mark.parametrize("dept", _depts("child_dehydration"))
def test_tears_said_to_the_urine_question_give_no_reading(dept: str) -> None:
    """rev38 checklist (MED-DIRECTOR 14:36): the tears name nothing of the urine question: no reading."""
    assert lanes(term(dept, "child_dehydration"), "gözyaşı gelmiyor")[1] == ()


def test_the_rule_is_scoped_to_loss_of_function_red_flags() -> None:
    """Every item of the list that a pack holds is a signed yes/no red flag (the hospital line's packs hold
    them all; an older line may lack one); any other item never takes the rule."""
    held = [i for i in _LOSS_OF_FUNCTION if _depts(i)]
    assert {"child_dehydration", "low_urine", "sudden_vision_loss", "sudden_one_side_weakness"} <= set(held)
    for item_id in held:
        depts = _depts(item_id)
        assert all(term(d, item_id).red_flag and term(d, item_id).kind == "yes_no" for d in depts), item_id
    for dept, item_id in (("dahiliye", "coughing_blood"), ("kadin_dogum", "severe_bleeding")):
        if item_id in REG.pack(dept).items:
            assert not loss_of_function_said(term(dept, item_id), "hiç çiş yok")
            assert not loss_of_function_said(term(dept, item_id), "gözüm görmüyor")


#: T1-VERIFY (#463): plain denials of the question are never a lost function: they read as before this
#: rule (a checked no, or asked again), never a yes put back to a patient who has just said no.
T1_DENIALS = [
    "hayır, hissetmiyorum",
    "yok öyle bir şey hissetmiyorum",
    "bir şey hissetmiyorum, iyiyim",
    "farklı bir şey hissetmedim",
    "bir değişiklik hissetmedim",
    "ağrı hissetmiyorum",
    "görmüyorum öyle bir şey",
]


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    _cases({i: T1_DENIALS for i in ("sudden_one_side_weakness", "saddle_anaesthesia", "sudden_vision_loss")}),
)
def test_a_plain_denial_is_no_lost_function(dept: str, item_id: str, text: str) -> None:
    it = term(dept, item_id)
    assert not loss_of_function_said(it, text)
    assert "yes" not in [v for v, _ in lanes(it, text)[1]]


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    _cases(
        {
            "sudden_vision_loss": ["hiçbir şey göremiyorum"],
            "saddle_anaesthesia": ["oturunca hiçbir şey hissetmiyorum"],
            "urinary_retention": ["evet hiç çiş yok"],
            "child_dehydration": ["evet hiç çiş yok", "hiç yapamıyorum"],
            "sudden_one_side_weakness": ["hiç hissetmiyorum"],
        }
    ),
)
def test_nothing_at_all_is_still_the_loss(dept: str, item_id: str, text: str) -> None:
    """ "hiçbir şey" (nothing at all) is the loss itself, unlike "bir şey" (something else)."""
    assert lanes(term(dept, item_id), text) == YES


#: MED-DIRECTOR ruling (#463): with the body part or function as the object, a checked yes (pinned
#: above); a bare "hissetmiyorum" / "görmüyorum" gives no reading, never yes and never no; and a plain
#: denial is never a yes ("hayır görmemde sorun yok").
@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    _cases(
        {
            "sudden_one_side_weakness": ["hissetmiyorum"],
            "saddle_anaesthesia": ["hissetmiyorum"],
            "sudden_vision_loss": ["görmüyorum"],
        }
    ),
)
def test_a_bare_feel_or_see_verb_gives_no_reading(dept: str, item_id: str, text: str) -> None:
    assert lanes(term(dept, item_id), text)[1] == ()


@pytest.mark.parametrize("dept", _depts("sudden_vision_loss"))
def test_no_trouble_seeing_is_no_yes(dept: str) -> None:
    assert "yes" not in [v for v, _ in lanes(term(dept, "sudden_vision_loss"), "hayır görmemde sorun yok")[1]]


#: MED-VERIFY-2 and T1-VERIFY (#463): a "hayır" / "yok" / "iyiyim" never cancels a loss named after it
#: with the function or a body part: a checked yes, whatever particle opens the reply.
NAMED_AFTER_A_NO = {
    "child_dehydration": [
        "yok hiç çiş yapmıyor",
        "hayır, hiç çiş yapmıyor",
        "yok, çişi hiç yok",
        "hayır bezini hiç ıslatmıyor",
        "hayır çiş yok",
    ],
    "sudden_vision_loss": [
        "hayır gözüm görmüyor",
        "yok gözüm hiç görmüyor",
        "iyiyim ama gözüm görmüyor",
        "hayır ama bir gözüm birden görmüyor",
    ],
    "sudden_one_side_weakness": [
        "hayır, sağ kolumu hissetmiyorum",
        "iyiyim, sadece kolumu kaldıramıyorum",
        "hayır ama sol bacağımı hissetmiyorum",
        "yok, kolumu hiç hissetmiyorum",
    ],
    "limb_cold_numb": ["hayır his yok"],
    # MED-DIRECTOR's refined ruling: "hiç" states the loss after a no word too.
    "saddle_anaesthesia": ["hayır, hiç hissetmiyorum"],
}


@pytest.mark.parametrize(("dept", "item_id", "text"), _cases(NAMED_AFTER_A_NO))
def test_a_loss_named_after_a_no_is_a_checked_yes(dept: str, item_id: str, text: str) -> None:
    assert lanes(term(dept, item_id), text) == YES


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    _cases({i: ["hayır ama hissetmiyorum"] for i in ("sudden_one_side_weakness", "saddle_anaesthesia")}),
)
def test_a_bare_sense_verb_after_no_but_gives_no_reading(dept: str, item_id: str, text: str) -> None:
    """ "hayır ama hissetmiyorum" names no body part or function: neither the denial nor the loss."""
    assert lanes(term(dept, item_id), text)[1] == ()


@pytest.mark.parametrize("dept", _depts("bladder_bowel_change"))
@pytest.mark.parametrize("text", ["kolum tutmuyor", "hayır, kolum tutmuyor"])
def test_an_arm_that_gives_way_is_no_bladder_sign(dept: str, text: str) -> None:
    """The loss-of-function rule never reads it (the bare "kolum tutmuyor" was a yes on kit 3f's reader
    before this rule, which never takes a yes away); after a "hayır" it takes no yes."""
    it = term(dept, "bladder_bowel_change")
    assert not loss_of_function_said(it, text)
    if text.startswith("hayır"):
        assert "yes" not in [v for v, _ in lanes(it, text)[1]]
