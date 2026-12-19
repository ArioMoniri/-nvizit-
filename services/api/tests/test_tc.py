"""TC number validation: shape and check digits, with nothing of the number in the error."""

from __future__ import annotations

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import tc as tc_module
from onvizit_api.tc import InvalidTc, is_valid, validate


def _numbers(count: int = 50) -> list[str]:
    generator = IdentityGenerator(seed=1708)
    return [generator.tc() for _ in range(count)]


def test_generated_numbers_are_valid_and_returned_unchanged():
    for number in _numbers():
        assert is_valid(number)
        assert validate(number) == number


def _wrong_last_digit(number: str) -> str:
    return number[:10] + str((int(number[10]) + 1) % 10)


def _wrong_tenth_digit(number: str) -> str:
    return number[:9] + str((int(number[9]) + 1) % 10) + number[10]


@pytest.mark.parametrize(
    "change",
    [
        _wrong_last_digit,
        _wrong_tenth_digit,
        lambda n: n[:10],
        lambda n: n + "0",
        lambda n: "0" + n[1:],
        lambda n: " " + n,
        lambda n: n + "\n",
        lambda n: n[:5] + "a" + n[6:],
        lambda n: n[:5] + "٣" + n[6:],  # a digit, but not an ASCII one
        lambda n: "",
        lambda n: "0" * 11,
        lambda n: "' OR '1'='1",
    ],
)
def test_an_invalid_number_is_refused_without_repeating_it(change):
    bad = change(_numbers(1)[0])
    assert not is_valid(bad)
    with pytest.raises(InvalidTc) as caught:
        validate(bad)
    text = f"{caught.value} {caught.value!r} {caught.value.args}"
    assert not bad or bad not in text
    assert not any(ch.isdigit() for ch in text)


@pytest.mark.parametrize("value", [None, 12345678901, 1.0, b"12345678901", ["1"]])
def test_a_value_that_is_not_text_is_refused(value):
    assert not is_valid(value)
    with pytest.raises(InvalidTc):
        validate(value)


def test_invalid_is_a_value_error_and_logs_nothing(caplog):
    caplog.set_level("DEBUG")
    number = _numbers(1)[0]
    bad = _wrong_last_digit(number)
    with pytest.raises(ValueError):
        validate(bad)
    validate(number)
    assert caplog.text == ""


def test_the_module_reads_no_database():
    """Validation is pure, so a caller can run it before it opens a connection."""
    source = tc_module.__loader__.get_source(tc_module.__name__)
    for word in ("sqlalchemy", "asyncpg", "import logging"):
        assert word not in source
