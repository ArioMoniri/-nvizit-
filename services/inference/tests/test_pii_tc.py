"""TC identity numbers never survive the scrub, however they were said or typed (RB-23).

Every number here comes from the seeded synthetic-identity generator (tools/devtools); none belongs
to a person.
"""

from __future__ import annotations

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_inference.pii import scrub, scrub_tc, tc_checksum_ok

_WORDS = ["sıfır", "bir", "iki", "üç", "dört", "beş", "altı", "yedi", "sekiz", "dokuz"]


def _tc(seed: int = 23) -> str:
    return IdentityGenerator(seed).tc()


def _digits(text: str) -> str:
    return "".join(ch for ch in text if ch.isdigit())


def test_checksum():
    tc = _tc()
    assert tc_checksum_ok(tc)
    wrong = tc[:-1] + str((int(tc[-1]) + 1) % 10)
    assert not tc_checksum_ok(wrong)
    assert not tc_checksum_ok("0" + tc[1:]) and not tc_checksum_ok(tc[:10]) and not tc_checksum_ok("x" * 11)


@pytest.mark.parametrize(
    "shape",
    [
        "{a} {b} {c} {d}",  # read out in groups, as speech-to-text writes it
        "{a}-{b}-{c}-{d}",
        "{a}.{b}.{c}.{d}",
        "{a}{b} {c}{d}",
        "{spaced}",  # digit by digit
    ],
)
def test_grouped_tc_is_scrubbed(shape):
    tc = _tc()
    said = shape.format(a=tc[:3], b=tc[3:6], c=tc[6:9], d=tc[9:], spaced=" ".join(tc))
    text = f"Kimlik numaram {said} ve başım ağrıyor."
    result = scrub(text)
    assert "[KİMLİK NO]" in result.text
    assert tc[:6] not in _digits(result.text)
    assert result.text.endswith("ve başım ağrıyor.")
    start = result.text.index("başım")
    a, b = result.to_original(start, start + len("başım ağrıyor"))
    assert text[a:b] == "başım ağrıyor"
    tag = result.text.index("[KİMLİK NO]")
    assert result.span_touches_redaction(tag, tag + 3)


def test_tc_spoken_as_digit_words_is_scrubbed():
    tc = _tc(7)
    said = " ".join(_WORDS[int(d)] for d in tc)
    text = f"tc numaram {said}, üç gündür öksürüyorum"
    result = scrub(text)
    assert "[KİMLİK NO]" in result.text
    assert said not in result.text
    assert result.text.endswith("üç gündür öksürüyorum")


def test_lookup_tc_is_scrubbed_as_an_identifier_even_when_split_or_mistyped_checksum():
    # The identifiers of the lookup travel with the request: the exact number is removed in any
    # grouping, also a number whose check digits are wrong (a typo at the kiosk is still an identifier).
    tc = _tc(11)
    wrong = tc[:-1] + str((int(tc[-1]) + 1) % 10)
    for number in (tc, wrong):
        text = f"numaram {number[:5]} {number[5:]} idi, {number[:2]} {number[2:]}"
        result = scrub(text, [number])
        assert number[:5] not in _digits(result.text), result.text
        assert result.redaction_count == 2


@pytest.mark.parametrize(
    "text",
    [
        "Tansiyonum 140 90, nabzım 80, şekerim 110 çıktı.",
        "Günde 2 1 2 tablet, 500 mg 1000 mg 850 mg kullanıyorum.",
        "bir iki gündür ağrım var, günde bir iki kez oluyor",
        "Boyum 1.75, kilom 82, ateşim 38,5.",
        "3-4 gündür 2-3 kez kustum.",
    ],
)
def test_clinical_numbers_are_kept(text):
    result = scrub(text)
    assert result.text == text and result.redaction_count == 0


def test_eleven_grouped_digits_without_the_check_digits_are_not_called_a_tc():
    tc = _tc(3)
    wrong = tc[:-1] + str((int(tc[-1]) + 1) % 10)
    text = f"değerler {wrong[:3]} {wrong[3:6]} {wrong[6:9]} {wrong[9:]}"
    assert "[KİMLİK NO]" not in scrub(text).text


def test_scrub_tc_is_a_last_line_guard_on_any_text():
    tc = _tc(5)
    payload = f'{{"metin": "numara {tc} ve {tc[:3]} {tc[3:6]} {tc[6:9]} {tc[9:]}", "madde": "x"}}'
    out, count = scrub_tc(payload)
    assert count == 2 and tc[:6] not in _digits(out)
    assert out.startswith('{"metin": "numara [KİMLİK NO] ve [KİMLİK NO]"')
    same, zero = scrub_tc('{"metin": "ateşim 38,5 tansiyon 140 90"}')
    assert zero == 0 and same == '{"metin": "ateşim 38,5 tansiyon 140 90"}'
