"""Turkish numbers as words and as digits, both ways, for comparing what was said with what was heard.

BLUF: ``words_to_digits("sıfır ile on arasında yedi")`` → ``"0 ile 10 arasında 7"``;
``digits_to_words("39 derece")`` → ``"otuz dokuz derece"``; ``canonical_numbers`` gives one form of
either, so ``"otuz dokuz"`` and ``"39"`` compare equal. The speech-to-text endpoint writes numbers as
digits, the booth's own lines spell them out (TTS reads them so); the speech round trip scored every
such pair as a miss (on-site report, "Speech round trip": "sıfır ile on" / "0 ile 10", "yedi" / "7",
"otuz dokuz" / "39"). The answer parsers and the transcript score read numbers through here.

Rules, conservative by design (a word that is not surely a number is left as it is):

- A run of number words is one number when it is written the Turkish way, largest part first:
  "iki yüz otuz dokuz" is 239, "bin dokuz yüz seksen" 1980. A unit after a unit, or a tens word after a
  unit or tens word, starts the next number ("bir yetmiş beş" is 1 and 75, the height "1.75").
- A lone "bir" is the article ("bir hafta", "bir şey") and stays a word; as digits a lone "1" is read
  back as "bir" by :func:`canonical_numbers`, so both sides meet.
- "buçuk" after a number and "virgül" between two are the decimal: "otuz yedi buçuk" is "37,5".
- Words with a suffix ("yedide", "onda") are left as they are: "onda" is also "in it".

No model, no dependency; the spelling of digits is :func:`onvizit_protocols.spoken.int_to_words_tr`.
"""

from __future__ import annotations

import re

from .spoken import read_digit_string_tr

__all__ = ["canonical_numbers", "digits_to_words", "number_tokens", "words_to_digits"]

_UNITS = {
    "sıfır": 0,
    "bir": 1,
    "iki": 2,
    "üç": 3,
    "dört": 4,
    "beş": 5,
    "altı": 6,
    "yedi": 7,
    "sekiz": 8,
    "dokuz": 9,
}
_TENS = {
    "on": 10,
    "yirmi": 20,
    "otuz": 30,
    "kırk": 40,
    "elli": 50,
    "altmış": 60,
    "yetmiş": 70,
    "seksen": 80,
    "doksan": 90,
}
_SCALES = {"bin": 1_000, "milyon": 1_000_000, "milyar": 1_000_000_000}
_TRAIL = ".,;:!?…\"')"
_NUMERAL = re.compile(r"\d+(?:,\d+)?")
_DIGITS = re.compile(r"(?<![\w,'’])(\d+)(?:,(\d+))?(?![\w'’]|,\d)")


def _lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def _is_number_word(word: str) -> bool:
    return word in _UNITS or word in _TENS or word == "yüz" or word in _SCALES


class _Run:
    """One number read word by word, largest part first."""

    def __init__(self) -> None:
        self.total = 0
        self.group = 0  # the part below the last scale word
        self.last: str | None = None  # unit | ten | hundred | scale
        self.lead = False  # the unit began its group (it may multiply "yüz": "iki yüz")
        self.scale: int | None = None
        self.words: list[str] = []

    def take(self, word: str) -> bool:
        """Add ``word`` if it continues this number; False when it starts the next one."""
        if word in _UNITS:
            if self.last == "unit":
                return False
            self.lead = self.last in (None, "scale")
            self.group += _UNITS[word]
            self.last = "unit"
        elif word in _TENS:
            if self.last in ("unit", "ten"):
                return False
            self.group += _TENS[word]
            self.last = "ten"
        elif word == "yüz":
            if self.last in ("ten", "hundred") or (self.last == "unit" and not self.lead):
                return False
            self.group = self.group * 100 if self.last == "unit" else self.group + 100
            self.last = "hundred"
        else:
            scale = _SCALES[word]
            if self.scale is not None and scale >= self.scale:
                return False
            self.total += (self.group or 1) * scale
            self.group, self.last, self.scale = 0, "scale", scale
        self.words.append(word)
        return True

    @property
    def value(self) -> int:
        return self.total + self.group


def _read(words: list[str]) -> list[str | int | float]:
    """Lower-case words (no punctuation) with every number read as a number; other words kept."""
    out: list[str | int | float] = []
    i = 0
    while i < len(words):
        w = words[i]
        if _NUMERAL.fullmatch(w):
            out.append(float(w.replace(",", ".")) if "," in w else int(w))
            i += 1
            continue
        if not _is_number_word(w):
            out.append(w)
            i += 1
            continue
        run = _Run()
        j = i
        while j < len(words) and _is_number_word(words[j]) and run.take(words[j]):
            j += 1
        value: int | float = run.value
        if j < len(words) and words[j] == "buçuk":
            value, j = value + 0.5, j + 1
        elif j + 1 < len(words) and words[j] == "virgül" and words[j + 1] in _UNITS:
            k = j + 1
            while k < len(words) and words[k] in _UNITS:
                k += 1
            value, j = float(f"{run.value}." + "".join(str(_UNITS[x]) for x in words[j + 1 : k])), k
        # A lone "bir" is the article ("bir hafta"), not the number.
        out.append("bir" if run.words == ["bir"] and isinstance(value, int) else value)
        i = j
    return out


def number_tokens(text: str) -> list[str | int | float]:
    """The words of ``text`` (lower case, punctuation dropped) with every number read as a number."""
    return _read(re.findall(r"\d+(?:,\d+)?|[^\W\d_]+", _lower(text)))


def _digits(value: str | int | float) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, float):
        whole, _, frac = f"{value:.6f}".rstrip("0").partition(".")
        return f"{whole},{frac}" if frac else whole
    return str(value)


def words_to_digits(text: str) -> str:
    """``text`` with every spelled number written in digits (decimal comma); every other word is left as
    it is, in its case and with its punctuation."""
    pieces = re.split(r"(\s+)", text)
    out: list[str] = []
    i = 0
    while i < len(pieces):
        core = _lower(pieces[i].rstrip(_TRAIL))
        if not _is_number_word(core):
            out.append(pieces[i])
            i += 1
            continue
        # The run of number words from here (with a decimal word), to the first punctuation mark.
        cores: list[str] = []
        j, end, tail = i, i, ""
        while j < len(pieces):
            word = _lower(pieces[j].rstrip(_TRAIL))
            if not (_is_number_word(word) or (cores and word in ("buçuk", "virgül"))):
                break
            cores.append(word)
            end, tail = j, pieces[j][len(pieces[j].rstrip(_TRAIL)) :]
            if tail or j + 2 >= len(pieces):
                break
            j += 2  # over the whitespace between
        if cores[-1] == "virgül":
            cores.pop()
            end -= 2
            tail = ""
        out.append(" ".join(_digits(t) for t in _read(cores)) + tail)
        i = end + 1
    return "".join(out)


def digits_to_words(text: str) -> str:
    """``text`` with every whole number and decimal-comma number spelled out ("37,5" → "otuz yedi virgül
    beş"); digits glued to letters ("3'ten", "B12") are left as they are."""

    def spell(m: re.Match[str]) -> str:
        whole, frac = m.group(1), m.group(2)
        said = read_digit_string_tr(whole)
        return f"{said} virgül {read_digit_string_tr(frac)}" if frac else said

    return _DIGITS.sub(spell, text)


def canonical_numbers(text: str) -> str:
    """One form of ``text`` for comparing: lower case, punctuation dropped, numbers in digits, and a lone
    "1" read as the article "bir" (so "bir hafta" and "1 hafta" meet)."""
    return " ".join("bir" if t == 1 and type(t) is int else _digits(t) for t in number_tokens(text))
