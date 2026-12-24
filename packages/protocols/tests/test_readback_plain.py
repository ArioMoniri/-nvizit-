"""Owner request 2026-12-24: the patient's read-back states each fact plainly (no «… belirttiniz» on every
line) and closes once with «Bunları belirttiniz. Doğru mu?»; tr, en, ar and ru alike. The staff voice is
unchanged."""

from __future__ import annotations

import pytest

from onvizit_protocols import story as S

LANGS = ("tr", "en", "ar", "ru")
#: The repeated "you stated" of each language, gone from every patient line.
STATED = {
    "tr": ("belirttiniz", "olduğunu söylediniz"),
    "en": ("You mentioned", "You also mentioned", "You said you do not have"),
    "ar": ("ذكرتم:", "وذكرتم أيضًا", "ذكرتم عدم وجود"),
    "ru": ("Вы отметили", "Вы также отметили", "Вы указали, что отсутствуют"),
}


@pytest.mark.parametrize("lang", LANGS)
def test_yes_and_no_lines_state_the_fact_plainly(lang: str) -> None:
    t = S.TEMPLATES["patient"][lang]
    for key in ("yes", "yes_also", "no", "chronic_list", "surgery_list", "family", "sex", "allergies"):
        assert not any(w in t[key] for w in STATED[lang]), (lang, key, t[key])
    child = S.CHILD_TEMPLATES["patient"][lang]
    for key in ("chronic_list", "surgery_list", "sex", "allergies"):
        assert not any(w in child[key] for w in STATED[lang]), (lang, key, child[key])


def test_turkish_lines_are_noun_phrases() -> None:
    t = S.TEMPLATES["patient"]["tr"]
    assert t["yes"].format(value="Birden başlayan, yırtılır gibi göğüs ya da sırt ağrısı") == (
        "Birden başlayan, yırtılır gibi göğüs ya da sırt ağrısı var."
    )
    assert t["no"].format(value="Ateş") == "Ateş yok."
    assert t["yes_also"].format(value="bulantı") == "Ayrıca bulantı var."


@pytest.mark.parametrize("lang", LANGS)
def test_the_read_back_says_it_once_at_the_end(lang: str) -> None:
    closing = S.readback_closing(lang)
    assert closing == S.READBACK_CLOSING[lang]
    assert closing.endswith("?") or closing.endswith("؟")
    assert S.readback_closing("xx") == S.READBACK_CLOSING["tr"] == "Bunları belirttiniz. Doğru mu?"
    assert S.readback_closing(lang, relative=True) == S.READBACK_CLOSING_RELATIVE[lang]
    assert S.readback_closing("tr", relative=True) == "Hasta için bunları belirttiniz. Doğru mu?"


def test_the_staff_voice_is_unchanged() -> None:
    staff = S.TEMPLATES["staff"]["tr"]
    assert staff["yes_also"] == "Ayrıca {value} tarif ediyor."
