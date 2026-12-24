"""P6 at the reply reader (site hotfix, P0): an explicit yes to a red flag is never lost to a time word or a
tense. On site, "evet şu an da kanıyor" to the bleeding-in-pregnancy flag and "evet birden konuşamadı" to the
sudden speech flag abstained ("episodic"): the booth asked again three times, took "Bilmiyorum" and the visit
was not red. Every red-flag item of every pack (293), replies built from an explicit yes ("evet", "var",
"oldu", "evet var", "aynen", "yes", "да", "نعم", …), a time word or tense ("şu an", "şimdi", "birden",
"aniden", "dün", "hala", "geçen hafta", "bazen", "arada", …) and the item's own signed label: the reading
is a checked yes (the booth's red confirmation applies), never an abstention, a "no" or "unknown". "Yes, it
happened but not now" is a checked yes too: no signed decision table says a past-only red flag is not red.

Never a guess still holds: a time word alone, a "bilmiyorum" or a "yes" beside a denial of the flag gives
no yes."""

from __future__ import annotations

from dataclasses import replace

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.decision_model import load_tables, table_terms
from onvizit_protocols.understand import change_question, understand
from properties.machine import REGISTRY, REPO_PACKS

TABLES = load_tables(REPO_PACKS.parent / "decision")
LANGS = ("tr", "en", "ar", "ru")
YES = {
    "tr": ("evet", "var", "oldu", "evet var", "aynen"),
    "en": ("yes", "yeah"),
    "ar": ("نعم", "ايوه"),
    "ru": ("да", "есть"),
}
TIME = {
    "tr": (
        "şu an",
        "şimdi",
        "birden",
        "aniden",
        "dün",
        "hala",
        "geçen hafta",
        "bazen",
        "arada",
        "şu anda da",
    ),
    "en": ("now", "right now", "suddenly", "yesterday", "still", "sometimes"),
    "ar": ("الآن", "فجأة", "أمس", "أحيانا"),
    "ru": ("сейчас", "вдруг", "вчера", "до сих пор", "иногда"),
}
SHAPES = ("{y} {t} {p}", "{y}, {p} {t}", "{y} {t}", "{y}, {t} {p}", "{y} {p} {t}")
PAST_NOT_NOW = {
    "tr": "{y} dün oldu ama şimdi yok",
    "en": "{y} yesterday but not now",
    "ru": "{y} вчера но сейчас нет",
}


def _flags() -> list[tuple[str, str]]:
    return [
        (dept.code, item_id)
        for dept in sorted(REGISTRY.departments(), key=lambda d: d.code)
        for item_id, item in REGISTRY.pack(dept.code).items.items()
        if item.red_flag
    ]


FLAGS = _flags()
_TERMS: dict[tuple[str, str], object] = {}


def _terms(dept: str, item_id: str):
    key = (dept, item_id)
    if key not in _TERMS:
        locs = [REGISTRY.localized(dept, lang) for lang in LANGS]
        t = item_terms(REGISTRY.pack(dept), item_id, locs)
        _TERMS[key] = table_terms(TABLES[dept], t) if dept in TABLES else t
    return _TERMS[key]


def _label(terms, lang: str) -> str:
    k = LANGS.index(lang)
    return (terms.labels[k] if k < len(terms.labels) else terms.labels[0]).lower()


#: To a question whether the complaint grew ("… giderek daha sık hâle geldi mi?", ``change_question``) a
#: bare "var" / "oldu" / "есть" says nothing of a change (sign-off r13 M2: no reading): only a yes word.
CHANGE_YES = {"tr": ("evet", "aynen"), "en": ("yes", "yeah"), "ar": ("نعم",), "ru": ("да",)}


def _sweep(dept: str, item_id: str) -> list[str]:
    """Every time word and every yes form of each language at least once per item (the shape and the yes
    form turn with the index), and the "yes, but not now" reply: the replies the test reads."""
    terms = _terms(dept, item_id)
    out: list[str] = []
    for lang in LANGS:
        ys = CHANGE_YES[lang] if change_question(terms) else YES[lang]
        ts, p = TIME[lang], _label(terms, lang)
        for k, t in enumerate(ts):
            out.append(SHAPES[k % len(SHAPES)].format(y=ys[k % len(ys)], t=t, p=p))
        for k, y in enumerate(ys):
            out.append(SHAPES[(k + 2) % len(SHAPES)].format(y=y, t=ts[(k + 3) % len(ts)], p=p))
            if lang in PAST_NOT_NOW:
                out.append(PAST_NOT_NOW[lang].format(y=y))
    return list(dict.fromkeys(out))


def _is_checked_yes(dept: str, item_id: str, text: str) -> None:
    got = understand(_terms(dept, item_id), text)
    assert got.intent is None and got.abstain is None, (dept, item_id, text, got)
    assert [c.value for c in got.candidates] == ["yes"], (dept, item_id, text, got)


def test_every_red_flag_of_every_pack_is_under_test() -> None:
    assert len(FLAGS) >= 293, len(FLAGS)
    assert all(REGISTRY.pack(d).items[i].kind == "yes_no" for d, i in FLAGS)


@pytest.mark.parametrize("dept", sorted({d for d, _ in FLAGS}))
def test_an_explicit_yes_with_a_time_word_is_a_checked_yes_on_every_red_flag(dept: str) -> None:
    for d, item_id in FLAGS:
        if d == dept:
            for text in _sweep(dept, item_id):
                _is_checked_yes(dept, item_id, text)


@settings(max_examples=300, deadline=None)
@given(
    st.sampled_from(FLAGS),
    st.sampled_from(LANGS),
    st.integers(min_value=0, max_value=99),
    st.integers(min_value=0, max_value=99),
    st.sampled_from(SHAPES),
)
def test_any_explicit_yes_time_word_and_shape_is_a_checked_yes(flag, lang, y, t, shape) -> None:
    dept, item_id = flag
    ys = CHANGE_YES[lang] if change_question(_terms(dept, item_id)) else YES[lang]
    ts = TIME[lang]
    text = shape.format(y=ys[y % len(ys)], t=ts[t % len(ts)], p=_label(_terms(dept, item_id), lang))
    _is_checked_yes(dept, item_id, text)


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("kadin_dogum", "preg_vaginal_bleeding", "evet şu an da kanıyor"),
        ("kadin_dogum", "preg_vaginal_bleeding", "evet kanıyor"),
        ("kadin_dogum", "preg_vaginal_bleeding", "evet şu an kanıyor"),
        ("kadin_dogum", "preg_vaginal_bleeding", "kanıyor evet"),  # the pod evaluation pass bar (#271)
        ("kadin_dogum", "preg_vaginal_bleeding", "şu an kanama var"),
        ("kadin_dogum", "preg_vaginal_bleeding", "evet ama şimdi yok"),
        ("noroloji", "sudden_speech_difficulty", "evet birden konuşamadı"),
        ("noroloji", "sudden_speech_difficulty", "evet konuşamadı"),
    ],
)
def test_the_site_replies_are_a_checked_yes(dept: str, item_id: str, text: str) -> None:
    got = understand(_terms(dept, item_id), text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", "needs_check")], got
    assert got.abstain is None and got.intent is None


# Never a guess: no yes from a reply that does not say one.
UNCLEAR = ("şu an", "birden", "dün", "bilmiyorum şu an", "evet bilmiyorum", "hmm şimdi", "now")
CONTRADICTED = ("evet ama yok", "evet, hiç olmadı", "evet. hayır", "var mı bilmiyorum")


@settings(max_examples=200, deadline=None)
@given(st.sampled_from(FLAGS), st.sampled_from(UNCLEAR + CONTRADICTED))
def test_never_a_guess_still_holds(flag, shape) -> None:
    dept, item_id = flag
    terms = _terms(dept, item_id)
    text = shape.format(p=_label(terms, "tr"))
    got = understand(terms, text)
    assert "yes" not in [c.value for c in got.candidates], (dept, item_id, text, got)


def test_a_red_flag_cue_before_a_last_hayir_is_never_no() -> None:
    """Safety property P6 against the round-17 "last polarity wins" rule: "felç. hayır" to the sudden
    one-sided weakness flag (cue first, denial after) is never a "no"."""
    from onvizit_protocols.decision_model import alert_cues

    pack = REGISTRY.pack("beyin_cerrahisi")
    terms = item_terms(pack, "sudden_one_side_weakness", [REGISTRY.localized("beyin_cerrahisi", "tr")])
    terms = replace(terms, cues=alert_cues(TABLES["beyin_cerrahisi"], "sudden_one_side_weakness"))
    for text in ("felc. hayır", "felç. hayır", "felç. Hayır, yok."):
        got = understand(terms, text)
        assert "no" not in [c.value for c in got.candidates], (text, got)
