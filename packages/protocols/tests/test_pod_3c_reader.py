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
