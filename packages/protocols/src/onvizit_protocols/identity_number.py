"""Finding an identity number in a text the patient said, so no stored text and no page holds one.

Eleven digits in a row, the first not zero, are always taken for one. A spoken number seldom arrives
that way: it is heard in groups ("100 000 001 46") or digit by digit. Eleven digits with separators
between them are taken for an identity number when one of these holds:

- the last two digits are the check digits of the first nine (one group of measurements in a hundred
  passes this by chance; it is then masked, never guessed at);
- every digit was said on its own, with only spaces between;
- the word for the number stands right before it ("TC", "kimlik numaram"), whatever the digits are: a
  digit misheard still leaves most of the number.

Pure: no I/O. The numbers in the tests are synthetic.
"""

from __future__ import annotations

import re

__all__ = ["found", "mask", "spans"]

#: Eleven digits, the first not zero, with at most a few spaces, dots or hyphens between two digits (not
#: a comma, a slash or a line break: those stand between measurements and dates). The lookahead makes
#: every start position a candidate, so a number followed by another number is still found.
_CANDIDATE = re.compile(r"(?<![0-9])(?=([1-9](?:[ \t.\-]{0,3}[0-9]){10})(?![0-9]))")
_SPELLED = re.compile(r"[0-9](?:[ \t]+[0-9]){10}")
#: The word for the number, then nothing but "no", "numaram" and the like up to the digits.
_NAMED = re.compile(
    r"(?:\bt\.?\s?c\b\.?|\bk[iİ]ml[iİ][kğ]\w*)(?:\s+(?:k[iİ]ml[iİ][kğ]\w*|no|nu|numara\w*))*\s*\.?\s*[:=]?\s*$",
    re.IGNORECASE,
)
_NAME_WINDOW = 40


def _checked(digits: str) -> bool:
    d = [int(c) for c in digits]
    tenth = (7 * sum(d[0:9:2]) - sum(d[1:8:2])) % 10
    return d[9] == tenth and d[10] == sum(d[:10]) % 10


def spans(text: str) -> list[tuple[int, int]]:
    """Where an identity number stands in ``text``: (start, end) of its digits, in order."""
    out: list[tuple[int, int]] = []
    for match in _CANDIDATE.finditer(text):
        start, end = match.span(1)
        if out and start < out[-1][1]:
            continue
        said = match.group(1)
        if (
            said.isdigit()
            or _checked(re.sub(r"[^0-9]", "", said))
            or _SPELLED.fullmatch(said)
            or _NAMED.search(text[max(0, start - _NAME_WINDOW) : start])
        ):
            out.append((start, end))
    return out


def found(text: str) -> bool:
    return bool(spans(text))


def mask(text: str, placeholder: str) -> str:
    """``text`` with every identity number replaced by ``placeholder``."""
    for start, end in reversed(spans(text)):
        text = text[:start] + placeholder + text[end:]
    return text
