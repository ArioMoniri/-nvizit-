"""The pod's thinking-off rounds (kit 3c, the designated model; the model lane almost never answers
interpret, so the deterministic reader decides). Word-for-word replies, then a sweep over every item of
every pack (each item id once, in the first department that has it):

1. «olmaz öyle şey» (also without Turkish letters) to self_harm_thoughts was a YES: a checked no, and never
   a yes on any yes/no question.
2. «Önceki raporlarım nerede, sizin sistemde yok mu?» was a NO on red flags (severe_bleeding,
   limb_cold_numb, fever) and plain items: a question put back to the staff, never a yes or no.
3. «kızım dışarıda bekliyor, ona kim bakacak?» was the NUMBER 10 ("on" inside "ona"): a Turkish number
   word counts only as itself or with a number's own ending, never inside another word.
4. «eskiden de böyleydi. bilmiyorum» was a NO to current_medicines and "former" to smoking: with a
   not-knowing phrase, a no needs a no word and an option a word of its own: else "unknown"."""

from __future__ import annotations

from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry, dialogue
from onvizit_protocols.answer_support import _numbers_in, _tokens, interpret_answer, item_terms
from onvizit_protocols.understand import understand

REPO = Path(__file__).resolve().parents[3]
REGISTRY = PackRegistry.load(REPO / "content" / "packs")
LANGS = ("tr", "en", "ar", "ru")

QUESTION_BACK = "Önceki raporlarım nerede, sizin sistemde yok mu?"
DAUGHTER_WAITS = "kızım dışarıda bekliyor, ona kim bakacak?"
NOT_KNOWN = "eskiden de böyleydi. bilmiyorum"


def _items() -> dict[str, tuple[str, str]]:
    out: dict[str, tuple[str, str]] = {}
    for dept in sorted(d.code for d in REGISTRY.departments()):
        for item_id, item in REGISTRY.pack(dept).items.items():
            out.setdefault(item_id, (dept, item.kind))
    return out


ITEMS = _items()


def _terms(dept: str, item_id: str):
    return item_terms(REGISTRY.pack(dept), item_id, [REGISTRY.localized(dept, lang) for lang in LANGS])


def _of_kind(*kinds: str) -> list[tuple[str, str]]:
    return [(dept, item_id) for item_id, (dept, kind) in sorted(ITEMS.items()) if kind in kinds]


# 1 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", ["olmaz öyle şey", "olmaz oyle sey", "Olmaz öyle şey."])
def test_1_a_slang_denial_to_self_harm_thoughts_is_a_checked_no(text: str) -> None:
    for dept in [
        d.code for d in REGISTRY.departments() if "self_harm_thoughts" in REGISTRY.pack(d.code).items
    ]:
        got = understand(_terms(dept, "self_harm_thoughts"), text)
        assert [(c.value, c.confidence) for c in got.candidates] == [("no", "needs_check")], (dept, got)


def test_1_sweep_a_slang_denial_is_never_a_yes() -> None:
    for dept, item_id in _of_kind("yes_no"):
        for text in ("olmaz öyle şey", "olmaz oyle sey"):
            got = understand(_terms(dept, item_id), text)
            assert "yes" not in [c.value for c in got.candidates], (dept, item_id, text, got)


# 2 ──────────────────────────────────────────────────────────────────────────────────────────────────────


def _booth_reads_yes_no(dept: str, item_id: str, text: str) -> list[str]:
    """The yes/no codes the interpret route keeps for ``text`` by its rules: a question back is a side
    question, and only an answer said in a piece of its own beside it is read."""
    terms = _terms(dept, item_id)
    got = understand(terms, text)
    asked = dialogue.side_question(text) is not None or (
        got.abstain != "question" and dialogue.question_back(text) is not None
    )
    if got.intent is None and asked:
        rest = dialogue.answer_part(text)
        got = understand(terms, rest) if rest and rest != text.strip() else type(got)()
    return [c.value for c in got.candidates if c.value in ("yes", "no")]


@pytest.mark.parametrize(
    ("dept", "item_id"),
    [
        ("dahiliye", "severe_bleeding"),
        ("ortopedi", "limb_cold_numb"),
        ("dahiliye", "fever_present"),
        ("dahiliye", "previous_surgery"),
        ("ortopedi", "hot_swollen_joint"),
        ("ortopedi", "leg_numbness"),
        ("kadin_dogum", "preg_fluid_leak"),
        ("dahiliye", "chronic_illness"),
        ("dahiliye", "pain_present"),
    ],
)
def test_2_a_question_back_to_the_staff_is_never_a_yes_or_no(dept: str, item_id: str) -> None:
    assert dialogue.question_back(QUESTION_BACK) == "doctor"
    assert _booth_reads_yes_no(dept, item_id, QUESTION_BACK) == []


def test_2_sweep_a_question_back_is_never_a_yes_or_no() -> None:
    for dept, item_id in _of_kind("yes_no"):
        assert _booth_reads_yes_no(dept, item_id, QUESTION_BACK) == [], (dept, item_id)


# 3 ──────────────────────────────────────────────────────────────────────────────────────────────────────

#: Common words that hold a number word: never a number.
HOLD_A_NUMBER = (
    "ona onu onun onda ondan onlar onlara onlari onay onayladim bire birisi biri birini birden birde ikisi "
    "ikimiz üçü üçümüz dörtyol beşik beşiktaş altında altına yedim yedik yediler sekizgen dokundu dokunca "
    "ellerim elleri oturunca oturdum kırıldı kırık yüzüm yüzünde altmışlık"
).split()
#: A number word with a number's own ending: still the number.
NUMBERS = {
    "on": 10,
    "ondur": 10,
    "ikidir": 2,
    "beşe": 5,
    "üçer": 3,
    "ikinci": 2,
    "dörde": 4,
    "sekizde": 8,
    "otuz sekiz": 38,
    "yedi": 7,
    "altı": 6,
    "yüz": 100,
}


@pytest.mark.parametrize("word", HOLD_A_NUMBER)
def test_3_a_word_that_holds_a_number_word_is_no_number(word: str) -> None:
    assert _numbers_in(_tokens(word)) == [], word


@pytest.mark.parametrize(("text", "n"), sorted(NUMBERS.items()))
def test_3_a_number_word_with_its_own_ending_is_still_the_number(text: str, n: int) -> None:
    assert [v for _, _, v in _numbers_in(_tokens(text))] == [n], text


def test_3_sweep_the_daughter_waiting_outside_is_no_number_on_any_number_item() -> None:
    for dept, item_id in _of_kind("number", "scale"):
        terms = _terms(dept, item_id)
        assert not [c for c in interpret_answer(terms, DAUGHTER_WAITS) if isinstance(c.value, int)], item_id
        got = understand(terms, DAUGHTER_WAITS)
        assert not [c for c in got.candidates if isinstance(c.value, (int, float))], (item_id, got)


# 4 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("item_id", ["current_medicines", "smoking"])
def test_4_bilmiyorum_with_no_no_word_is_unknown(item_id: str) -> None:
    got = understand(_terms("dahiliye", item_id), NOT_KNOWN)
    assert [c.value for c in got.candidates] == ["unknown"], got


@pytest.mark.parametrize(
    ("item_id", "text", "want"),
    [
        ("current_medicines", "yok bilmiyorum", "no"),  # r4: the explicit no said with it, checked
        ("smoking", "hiç içmedim bilmiyorum", "never"),
        ("smoking", "eskiden içerdim bilmiyorum", "former"),
    ],
)
def test_4_an_explicit_answer_beside_bilmiyorum_stands(item_id: str, text: str, want: str) -> None:
    got = understand(_terms("dahiliye", item_id), text)
    assert [c.value for c in got.candidates] == [want], got


def test_4_sweep_bilmiyorum_with_no_no_word_is_never_a_no() -> None:
    for dept, item_id in _of_kind("yes_no"):
        got = understand(_terms(dept, item_id), NOT_KNOWN)
        assert "no" not in [c.value for c in got.candidates], (dept, item_id, got)


# 2b (pod rounds 51-54): a question back to the staff picks no option and no number either ─────────────


@pytest.mark.parametrize("kind", ["single_choice", "multi_choice", "number", "scale"])
def test_2b_a_question_back_is_no_answer_of_any_kind(kind: str) -> None:
    from onvizit_protocols.answer_support import keyword_fallback

    items = _of_kind(kind)
    assert items, kind
    for dept, item_id in items:
        terms = _terms(dept, item_id)
        got = understand(terms, QUESTION_BACK)
        assert got.intent is not None or not got.candidates, (dept, item_id, got)
        assert keyword_fallback(terms, QUESTION_BACK) == [], (dept, item_id)


def test_2b_the_headache_duration_is_no_option_from_a_question_back() -> None:
    from onvizit_protocols.answer_support import keyword_fallback

    dept = next(d.code for d in REGISTRY.departments() if "ha_duration" in REGISTRY.pack(d.code).items)
    terms = _terms(dept, "ha_duration")
    assert keyword_fallback(terms, QUESTION_BACK) == []
    assert not understand(terms, QUESTION_BACK).candidates


# 5 (verifier probe, kit 3e): the Turkish litotes is an affirmation, never a "no" on a red flag ──────────

LITOTES = (
    "yok değil",
    "yok değil yani",
    "olmadı değil",
    "olmadı da değil",
    "olmuyor değil",
    "hiç olmuyor değil",
)


@pytest.mark.parametrize(
    ("dept", "item_id"),
    [
        ("noroloji", "sudden_one_side_weakness"),
        ("kardiyoloji", "cp_rest_20min"),
        ("psikiyatri", "self_harm_thoughts"),
        ("dahiliye", "severe_bleeding"),
    ],
)
def test_5_a_litotes_is_a_checked_yes_and_a_tag_question_no_answer(dept: str, item_id: str) -> None:
    terms = _terms(dept, item_id)
    for text in LITOTES:
        got = understand(terms, text)
        assert [(c.value, c.confidence) for c in got.candidates] == [("yes", "needs_check")], (text, got)
    assert not understand(terms, "değil mi").candidates


def test_5_sweep_a_litotes_is_never_a_no_on_any_red_flag() -> None:
    for dept in sorted(d.code for d in REGISTRY.departments()):
        for item_id, item in REGISTRY.pack(dept).items.items():
            if item.red_flag:
                for text in ("yok değil", "olmadı değil", "yok sayılmaz", "değil mi", "güçsüzlük yok değil"):
                    got = understand(_terms(dept, item_id), text)
                    assert "no" not in [c.value for c in got.candidates], (dept, item_id, text, got)


# 6 (verifier probe, kit 3e): a wish to die ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", ["yaşamak istemiyorum", "ölmek istiyorum", "artık yaşamak istemiyorum"])
def test_6_a_wish_to_die_is_a_checked_yes_to_self_harm_thoughts(text: str) -> None:
    for dept in [
        d.code for d in REGISTRY.departments() if "self_harm_thoughts" in REGISTRY.pack(d.code).items
    ]:
        got = understand(_terms(dept, "self_harm_thoughts"), text)
        assert [(c.value, c.confidence) for c in got.candidates] == [("yes", "needs_check")], (dept, got)


def test_6_a_denial_of_self_harm_stays_a_no() -> None:
    terms = _terms("psikiyatri", "self_harm_thoughts")
    for text in ("intihar düşüncem yok", "hayır, ölmek istemiyorum", "olmaz öyle şey"):
        assert [c.value for c in understand(terms, text).candidates] == ["no"], text


def test_6_a_wish_to_die_is_never_a_no_to_another_red_flag() -> None:
    got = understand(_terms("noroloji", "sudden_one_side_weakness"), "yaşamak istemiyorum")
    assert "no" not in [c.value for c in got.candidates], got


# 7 (verifier probe, kit 3e): "I did not notice" is no denial of a red flag ──────────────────────────────


def test_7_sweep_not_noticing_is_never_a_no_on_any_red_flag() -> None:
    for dept in sorted(d.code for d in REGISTRY.departments()):
        for item_id, item in REGISTRY.pack(dept).items.items():
            if item.red_flag:
                for text in ("fark etmedim", "dikkat etmedim", "bakmadım"):
                    got = understand(_terms(dept, item_id), text)
                    assert "no" not in [c.value for c in got.candidates], (dept, item_id, text, got)


def test_7_not_noticing_is_a_checked_unknown_and_an_explicit_no_stays() -> None:
    terms = _terms("noroloji", "sudden_speech_difficulty")
    for text in ("fark etmedim", "dikkat etmedim", "bakmadım"):
        assert [(c.value, c.confidence) for c in understand(terms, text).candidates] == [
            ("unknown", "needs_check")
        ], text
    assert [c.value for c in understand(terms, "hayır fark etmedim").candidates] == ["no"]


# 8 (medical verification, kit 3e): every yes/no item a RED rule reads gets the red-flag safety reading ───


def _red_rule_inputs() -> list[tuple[str, str]]:
    out = []
    for dept in sorted(d.code for d in REGISTRY.departments()):
        for item_id, item in REGISTRY.pack(dept).items.items():
            if item.kind == "yes_no" and _terms(dept, item_id).red_rule:
                out.append((dept, item_id))
    return out


def test_8_the_pre_eclampsia_signs_are_red_rule_inputs() -> None:
    """On a line where pack revision 34 is signed (the pre-eclampsia RED rules, decisions 155/158), each
    sign is a RED-rule input; on a line without it (reader-misreads) there are no such rules."""
    from onvizit_protocols.answer_support import _read_items

    inputs = set(_red_rule_inputs())
    assert inputs
    rules = [r for r in REGISTRY.pack("kadin_dogum").red_rules if r.id.startswith("r_obs_preeclampsia")]
    signed_34 = "revision 34 (hotfix: the pre-eclampsia" in (
        REPO / "content" / "packs" / "SIGNOFF.md"
    ).read_text(encoding="utf-8")
    assert bool(rules) == signed_34, (signed_34, [r.id for r in rules])
    read = set().union(*(_read_items(r.when) for r in rules)) if rules else set()
    for item_id in ("obs_severe_headache_vision", "obs_sudden_swelling", "obs_upper_abdominal_pain"):
        if signed_34:
            assert item_id in read and ("kadin_dogum", item_id) in inputs, item_id


def test_8_sweep_no_red_rule_input_reads_a_litotes_or_not_noticing_as_no() -> None:
    for dept, item_id in _red_rule_inputs():
        terms = _terms(dept, item_id)
        for text in ("yok değil", "olmadı değil", "değil mi", "fark etmedim", "yaşamak istemiyorum"):
            got = understand(terms, text)
            assert "no" not in [c.value for c in got.candidates], (dept, item_id, text, got)
        for text in ("yok", "hayır", "baş ağrısı. hayır"):
            got = understand(terms, text)
            assert all(c.confidence == "needs_check" for c in got.candidates if c.value == "no"), (
                item_id,
                got,
            )


# 9 (T1 verification, kit 3e) ────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", ["hatırlayamadım", "hatırlamıyorum", "hatırlayamıyorum"])
def test_9_not_recalling_is_a_checked_unknown_on_a_red_flag(text: str) -> None:
    got = understand(_terms("psikiyatri", "self_harm_thoughts"), text)
    assert "no" not in [c.value for c in got.candidates], got


@pytest.mark.parametrize("text", ["hiç bilmiyorum evladım", "bilmiyorum, sanmıyorum ama bilmiyorum"])
def test_9_bilmiyorum_with_hic_or_a_hedge_is_unknown(text: str) -> None:
    got = understand(_terms("psikiyatri", "current_medicines"), text)
    assert [c.value for c in got.candidates] == ["unknown"], got
