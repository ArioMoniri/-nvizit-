"""TC identity number: shape and check digits.

Pure and silent on purpose: nothing here logs, opens a connection or repeats the number in an error, so a
caller validates first and only then builds a query. The database repeats the shape check (11 digits) on
``previsit_record.tc``; the check digits are verified here only.
"""

from __future__ import annotations

from typing import Any

__all__ = ["InvalidTc", "is_valid", "validate"]

_LENGTH = 11


class InvalidTc(ValueError):
    """The value is not a TC number. The message never carries the value."""

    def __init__(self) -> None:
        super().__init__("not a valid TC number")


def is_valid(value: Any) -> bool:
    """True when ``value`` is text of eleven ASCII digits, does not start with zero, and both check
    digits agree with the first nine."""
    if not isinstance(value, str) or len(value) != _LENGTH or not value.isascii() or not value.isdigit():
        return False
    if value[0] == "0":
        return False
    digits = [int(ch) for ch in value]
    odd, even = sum(digits[0:9:2]), sum(digits[1:8:2])
    tenth = (odd * 7 - even) % 10
    eleventh = (sum(digits[:9]) + tenth) % 10
    return (digits[9], digits[10]) == (tenth, eleventh)


def validate(value: Any) -> str:
    """Return ``value`` unchanged when it is a TC number; raise :class:`InvalidTc` otherwise.

    Nothing is trimmed or repaired: what goes into a query is exactly what was checked."""
    if not is_valid(value):
        raise InvalidTc
    return value
