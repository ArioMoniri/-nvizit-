"""The signed-template checks a wording typed in the admin panel must pass before it can be signed.

The same rules the signed packs are held to (``content/packs/README.md``, *Authoring rules*), as code the
service runs on a draft:

* :func:`~onvizit_protocols.overlay.text_problem`: one line, 1 to 600 characters, at most one question mark,
  no markup or placeholder;
* :func:`address_problem`: the form of address. Every Turkish patient line uses the polite plural "siz";
  only a paediatric line spoken to the child who answers uses the familiar "sen" (owner decision 75,
  ``content/overlays/answerer_wording_tr.yaml``), and that line must then not use "siz";
* :func:`diagnosis_problem`: no diagnosis or treatment language (the patient is asked, never told what they
  have or what to do medically).

Each check returns a closed code or None. Only Turkish is read for the form of address and the diagnosis
words: a translation keeps its own signed rules (``onvizit_protocols.i18n``).
"""

from __future__ import annotations

import re
from typing import Literal

from .overlay import text_problem

__all__ = ["ADDRESS_FORMS", "address_problem", "diagnosis_problem", "wording_problems"]

Address = Literal["siz", "sen"]
ADDRESS_FORMS: tuple[Address, ...] = ("siz", "sen")

_WORD = re.compile(r"[a-zçğıöşüâîû]+")
_FOLD = str.maketrans({"İ": "i", "I": "ı"})

#: The familiar "sen": the pronoun in every case, its question particles and the personal endings of a
#: verb that addresses one person familiarly. A polite line never has any of them.
_SEN_WORDS = frozenset(
    {
        "sen", "seni", "sana", "senin", "sende", "senden", "senle", "seninle", "sence", "kendin", "kendini",
        "kendine", "kendinde", "kendinden", "kendinle",
        "musun", "müsün", "misin", "mısın", "mıydın", "miydin", "muydun", "müydün",
    }
)  # fmt: skip
#: Reflexives spelled the same for "you" (familiar) and "he/she" ("kendine": to yourself / to himself).
_THIRD_PERSON_REFLEXIVES = frozenset({"kendine", "kendini", "kendinde", "kendinden"})
#: Verb endings of the familiar form: "-yorsun", "-mişsin", "-ebilirsin", "-eceksin" … A word ending so
#: that does not address anyone is listed in ``_SEN_EXCEPTIONS``. The past "-dın" is left out: it is
#: spelled like the genitive ("şikâyetin") and the polite imperative ("anlatın").
_SEN_ENDINGS = re.compile(
    r"(?:yorsun|ıyorsun|iyorsun|uyorsun|üyorsun|[ıiuü]rsın|[ıiuü]rsin|[ıiuü]rsun|[ıiuü]rsün|ebilirsin"
    r"|abilirsin|[mş][ıiuü][şs]s[ıiuü]n|acaksın|eceksin|malısın|melisin)$"
)
_SEN_EXCEPTIONS = frozenset({"evvelsin", "dirsin", "huzursun", "kemirsin"})
#: The familiar imperatives a booth line could use ("anlat", "söyle"); the polite line says "anlatın",
#: "söyleyin".
_SEN_IMPERATIVES = frozenset(
    {
        "anlat", "söyle", "seç", "dokun", "bas", "yaz", "göster", "bekle", "dinle", "tekrarla", "düşün",
        "cevapla", "yanıtla", "işaretle", "gel", "otur", "kalk", "dur", "bak", "al", "ver", "sor",
    }
)  # fmt: skip
#: The polite plural: the pronoun, its particles and the second person plural endings.
_SIZ_WORDS = frozenset(
    {
        "siz", "sizi", "size", "sizin", "sizde", "sizden", "sizinle", "sizce", "kendiniz", "kendinizi",
        "kendinize", "kendinizde", "kendinizden",
    }
)  # fmt: skip
#: "-ınız", "-iniz", "-unuz", "-ünüz" anywhere in a word ("ağrınız", "sözlerinizle", "musunuz") and the
#: polite imperative after a vowel ("söyleyin").
_SIZ_MARKS = re.compile(r"[ıiuü]n[ıiuü]z|[aeıioöuü]y[ıiuü]n$")
_SIZ_EXCEPTIONS = ("beyin", "boyun", "koyun", "oyun", "huyun", "kuyun")

#: Diagnosis and treatment language, as ``packages/protocols/tests/test_content_packs.py`` holds the packs.
_DIAGNOSIS = re.compile(
    r"\b(teşhis|tanı(nız|sı)?|tedavi|reçete|ilacınızı (alın|bırakın)"
    r"|hastalığınız var(dır)?\.|siz(de)? .* hastalığı var)\b",
    re.I,
)


def _words(text: str) -> list[str]:
    return _WORD.findall(text.translate(_FOLD).lower())


def _sen_word(word: str) -> bool:
    if word in _SEN_WORDS or word in _SEN_IMPERATIVES:
        return True
    return word not in _SEN_EXCEPTIONS and len(word) > 4 and bool(_SEN_ENDINGS.search(word))


def _siz_word(word: str) -> bool:
    if word in _SIZ_WORDS:
        return True
    return not word.startswith(_SIZ_EXCEPTIONS) and bool(_SIZ_MARKS.search(word))


def address_problem(text: str, form: Address = "siz") -> str | None:
    """``"sen_form"`` when a polite ("siz") line uses the familiar form; ``"siz_form"`` when a line spoken to
    the child ("sen") uses the polite one; else None. A line that addresses nobody (``Ağrı var mı?``)
    passes either way."""
    words = _words(text)
    if form == "siz":
        if any(w.startswith("hasta") for w in words):
            # A relative's line about the patient ("Hastanın … kendine zarar vermeyi …", pack revision 33):
            # the reflexive is the patient's own (third person), spelled like the familiar one.
            words = [w for w in words if w not in _THIRD_PERSON_REFLEXIVES]
        return "sen_form" if any(_sen_word(w) for w in words) else None
    return "siz_form" if any(_siz_word(w) for w in words) else None


def diagnosis_problem(text: str) -> str | None:
    """``"diagnosis_language"`` when the line diagnoses or prescribes, else None."""
    return "diagnosis_language" if _DIAGNOSIS.search(text) else None


def wording_problems(text: str, language: str, form: Address = "siz") -> list[str]:
    """Every closed code ``text`` fails, in a fixed order; empty when it may be signed. ``form``: the form
    of address the line must use (Turkish only)."""
    problems = [p for p in (text_problem(text),) if p is not None]
    if language == "tr" and not problems:
        problems += [p for p in (address_problem(text, form), diagnosis_problem(text)) if p is not None]
    return problems
