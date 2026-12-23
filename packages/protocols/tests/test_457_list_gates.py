"""#457 (T1 verification leftover, MED-DIRECTOR and MED-VERIFY follow-ups): the yes/no questions that open
a list (current_medicines, allergies, chronic_illness) get the kit 3e.1 off-item and off-topic rules: an
unrelated negation ("sabah kahvaltı yapmadım daha", "yemek yemedim") and a question put back give no
reading, never a "no" that skips the list; an off-topic "vardı" story is no yes. A dose not taken
("ilacımı almadım", "bugün içmedim") says a medicine is there: a checked yes to the medicine questions.
"fark etmedim" / "hatırlayamadım" are unknown on every yes/no item. On-topic replies read as before."""

from __future__ import annotations

import pytest
from site_r17_lanes import lanes
from test_r9_reader import REG, term

from onvizit_protocols.medicines import load_lexicons

LEX = load_lexicons()
GATES = ("current_medicines", "allergies", "chronic_illness")


def _gates() -> list[tuple[str, str]]:
    return [
        (d.code, i)
        for d in sorted(REG.departments(), key=lambda d: d.code)
        for i in GATES
        if i in REG.pack(d.code).items and REG.pack(d.code).items[i].kind == "yes_no"
    ]


def _values(dept: str, item_id: str, text: str) -> tuple[str, list[object]]:
    outcome, found = lanes(term(dept, item_id), text, LEX)
    return outcome, [v for v, _ in found]


def test_every_pack_has_the_list_gates() -> None:
    assert len(_gates()) >= 3 * 25


@pytest.mark.parametrize(
    "text",
    [
        "sabah kahvaltı yapmadım daha",
        "yemek yemedim",
        "kahvaltı yok",
        "neden hep aynı şeyi soruyorsunuz, kayıtta yok mu?",
        "hatırlayamadım",
        "fark etmedim",
    ],
)
def test_an_unrelated_negation_or_a_question_back_is_never_a_no_on_a_list_gate(text: str) -> None:
    for dept, item_id in _gates():
        assert "no" not in _values(dept, item_id, text)[1], (dept, item_id, text)


@pytest.mark.parametrize(
    "text", ["dün akşam misafirimiz vardı", "dün bizim sokakta düğün vardı, sabaha kadar uyuyamadık"]
)
def test_an_off_topic_story_is_no_yes_on_a_list_gate(text: str) -> None:
    for dept, item_id in _gates():
        assert "yes" not in _values(dept, item_id, text)[1], (dept, item_id, text)


@pytest.mark.parametrize(
    "text",
    ["ilacımı almadım", "bugün içmedim", "ilaçlarımı almadım bugün", "sabah almadım", "ilacımı içmedim daha"],
)
@pytest.mark.parametrize("item_id", ["current_medicines", "on_blood_thinner"])
def test_a_dose_not_taken_is_a_checked_yes_to_the_medicine_questions(text: str, item_id: str) -> None:
    for dept in ("beyin_cerrahisi", "noroloji", "dahiliye"):
        if item_id in REG.pack(dept).items:
            got = lanes(term(dept, item_id), text, LEX)
            assert got == ("answer", (("yes", "needs_check"),)), (dept, item_id, text, got)


@pytest.mark.parametrize(
    ("item_id", "text", "meant"),
    [
        ("current_medicines", "yok", "no"),
        ("current_medicines", "hayır", "no"),
        ("current_medicines", "ilaç kullanmıyorum", "no"),
        ("current_medicines", "hiç ilaç kullanmıyorum", "no"),
        ("current_medicines", "içmiyorum", "no"),
        ("current_medicines", "coraspin kullanmıyorum", "no"),
        ("current_medicines", "hayır ilacımı almadım", "unknown"),  # MED-VERIFY: a missed dose beside a no
        ("current_medicines", "tansiyon ilacı içiyorum", "yes"),
        ("current_medicines", "ilacımı içmeyi unuttum", "yes"),
        ("current_medicines", "ilacımı kullanmıyorum", "unknown"),
        ("allergies", "alerjim yok", "no"),
        ("allergies", "penisiline alerjim yok", "no"),
        ("chronic_illness", "tansiyonum yok", "no"),
        ("chronic_illness", "hiçbir hastalığım yok", "no"),
        ("chronic_illness", "şekerim yok", "no"),
    ],
)
def test_on_topic_replies_read_as_said(item_id: str, text: str, meant: str) -> None:
    assert _values("beyin_cerrahisi", item_id, text)[1] == [meant], text


@pytest.mark.parametrize("dept", ["noroloji", "beyin_cerrahisi", "dahiliye"])
@pytest.mark.parametrize("text", ["fark etmedim", "hatırlayamadım", "hatırlamıyorum", "dikkat etmedim"])
def test_not_noticing_or_recalling_is_unknown_on_the_blood_thinner_question(dept: str, text: str) -> None:
    assert _values(dept, "on_blood_thinner", text)[1] == ["unknown"], (dept, text)


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("noroloji", "sudden_speech_difficulty", "dün bir ara konuşamadım, vardı öyle bir şey"),
        ("kardiyoloji", "syncope", "dün bayılmam vardı"),
    ],
)
def test_the_flags_own_word_with_vardi_is_a_checked_yes(dept: str, item_id: str, text: str) -> None:
    assert lanes(term(dept, item_id), text, LEX) == ("answer", (("yes", "needs_check"),))


def test_a_childs_var_and_vardi_read_alike() -> None:
    assert (
        _values("psikiyatri", "self_harm_thoughts", "oğlumda vardı")[1]
        == _values("psikiyatri", "self_harm_thoughts", "oğlumda var")[1]
    )


# T1 verification (kit 3f P0): "hayır, ama <the item itself>" is never a "no" that closes a gate ──────────

T1_GATE_REPLY = "hayır, ama dün gece dinlenirken yarım saat geçmeyen ezici bir göğüs ağrısı oldu"


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("kardiyoloji", "chest_pain_present", T1_GATE_REPLY),
        ("beyin_cerrahisi", "chest_pain_present", T1_GATE_REPLY),
        ("kardiyoloji", "chest_pain_present", "yok, fakat dün göğüs ağrım oldu"),
        ("noroloji", "sudden_one_side_weakness", "hayır, ama sol tarafımda güçsüzlük oldu"),
        ("noroloji", "sudden_one_side_weakness", "hayır ama dün kolum tutmadı"),
        ("kardiyoloji", "cp_rest_20min", "hayır ama dün gece göğsüm sıkıştı"),  # MED-VERIFY
    ],
)
def test_no_but_the_item_itself_is_a_checked_yes(dept: str, item_id: str, text: str) -> None:
    assert lanes(term(dept, item_id), text, LEX) == ("answer", (("yes", "needs_check"),)), text


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("kardiyoloji", "syncope", "hayır, ama göğüs ağrısı oldu"),
        ("kardiyoloji", "chest_pain_present", "hayır ama göğüs ağrım yok"),
        ("noroloji", "vision_change", "hayır kusmadım ama midem bulanıyor, bir kere kustum"),
        ("goz_hastaliklari", "painful_red_eye_vision", "yok ancak merdivende göğsüm ağrıyor"),
        ("kardiyoloji", "chest_pain_present", "hayır ama başım ağrıdı"),  # MED-DIRECTOR: the head's pain
        ("kardiyoloji", "chest_pain_present", "yok ama sırtım ağrıyor"),
    ],
)
def test_no_but_something_else_or_a_denial_is_no_yes(dept: str, item_id: str, text: str) -> None:
    assert "yes" not in _values(dept, item_id, text)[1], text


def test_no_but_the_label_is_never_a_no_on_any_yes_no_item() -> None:
    for d in sorted(REG.departments(), key=lambda d: d.code):
        for item_id, item in REG.pack(d.code).items.items():
            if item.kind == "yes_no":
                t = term(d.code, item_id)
                text = f"hayır, ama {(t.labels[0] if t.labels else item_id).lower()} oldu"
                assert "no" not in _values(d.code, item_id, text)[1], (d.code, item_id, text)


@pytest.mark.parametrize("dept", ["ortopedi", "noroloji", "dahiliye"])
def test_a_missed_dose_beside_a_no_is_unknown_on_the_blood_thinner_question(dept: str) -> None:
    if "on_blood_thinner" in REG.pack(dept).items:
        assert _values(dept, "on_blood_thinner", "hayır, bugün ilacımı almadım")[1] == ["unknown"], dept
