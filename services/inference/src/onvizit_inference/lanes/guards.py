"""Deterministic guards on extracted facts, after the answer-support and polarity checks.

The extraction model (and the reply-fact pass, which runs the same lane) invents facts from nearby
words: eight "no" facts from "Çok değil ama", dizziness "no" from "Şimdi bişeyim yok", palpitations
"yes" from "merdivende sıkışıyor", the father's diabetes for the patient, "burnu akmıyor" for "burnu
akiyo". Each guard here drops (or, for free text, replaces) such a fact; the patient is asked the item
later by the scripted questions. Precision first: a dropped fact costs one question.

* **Item term.** A "no" (or a multiple-choice "none") needs one of the item's own terms (label words
  in every language, or a listed synonym, ``onvizit_protocols.item_vocab``) in the same clause as
  the negation; an "unknown" likewise in the same clause as the uncertainty cue (round 2, R2-M2: one
  "bilmiyorum alerji" filled six items). A "yes" needs an item term somewhere in its quote.
* **One span, one "no".** Several "no" facts backed by the same quote span keep only the one whose
  term matches best; the same for "unknown" facts.
* **Red flags.** A red-flag item is never answered "no" or "unknown" from narrative or reply text; it
  is always asked.
* **Other people.** A fact whose clause has a kinship subject ("babam şeker hastası, insülin
  yapmak") is not the patient's. In pediatri the child ("oğlum", "kızım") is the patient.
* **Free text.** Turkish free-text values are the deterministic normalisation of the patient's quote
  unless the model's value is only the patient's own words (possibly re-spelt) with the same polarity.
* **"Bilmiyorum" options** (sim review round 3, M1). A choice option that only says "I do not know"
  (``blood_group`` ``bilmiyorum``) is an "unknown" for the term guard: "adini bilmeyrum dedim" (the
  medicine's name) never fills the blood group.
* **Height tail** (round 3, M1). "bir yetmiş beş" is a height (1.75 m): its "yetmiş beş" is never a
  second unit-bearing number (75 kg) unless a unit word follows it.
* **Medicines in every clause** (round 3, m3). A medicine list taken from one clause ("aspirin bi de
  ağrı kesici içiyorum") gets every other medicine clause of the text added ("şeker hastasıyım
  metformin kullanıyom"), normalised (``narrative_fill.merge_medicine_text``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from onvizit_protocols import answer_support as _support
from onvizit_protocols import item_vocab as _vocab
from onvizit_protocols.answer_support import fold
from onvizit_protocols.item_mentions import CLAUSE, UNKNOWN_CODES
from onvizit_protocols.item_vocab import ITEM_SYNONYMS
from onvizit_protocols.normalise_tr import normalise_tr

from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.polarity import has_negation, has_uncertainty

# The item-term vocabulary is shared with the API's reply reader (``onvizit_protocols.item_vocab``):
# one table decides whether a clause names an item, wherever it is asked.
SYNONYMS = ITEM_SYNONYMS

# Clause boundaries: sentence punctuation, commas and adversative conjunctions (tr/en/ru/ar).
_CLAUSE = CLAUSE
_SENTENCE = re.compile(r"[.;!?\n]+")

# Kinship words as whole folded tokens, bare or with possessive/case endings.
_KIN = re.compile(
    # "hala" (aunt) is left out: folded it is also "hâlâ" (still); "halam" is kept below.
    r"^(?:(?:baba|anne|anneanne|babaanne|abla|abi|dede|nine|teyze|amca|dayi)"
    r"(?:m(?:in|iz|da|de|dan|den|i|a|e|la|le)?|s(?:i(?:n(?:in|de|da|i|a|e)?)?)?|lar\w*)?"
    r"|(?:kardes|es|kiz|agabey)(?:im(?:in|iz|de|da|den|dan|i|e|a|le)?|i(?:n(?:in|de|da|i|a|e)?)?|ler\w*)?"
    r"|ogul|ogl(?:um|umu|umun|umuz|umda|umdan|uma|u|unun|una|unda|undan|lari\w*)"
    r"|halam\w*|cocug(?:um|umun|umuz|u|unun)|bebe(?:gim|gimin|gi|ginin))$"
)
_CHILD = re.compile(r"^(?:ogul|ogl|kiz|cocug|bebe)")
_PEDIATRIC = re.compile(r"pediatri|cocuk")
_FIRST_PERSON = frozenset("ben bende benim bana beni benden bence".split())
# Turkish first-person singular endings: verb (-yorum, -yom, -dım, -sam) or possessive (-ım, -em).
_FIRST_PERSON_END = re.compile(r"(?:[aeiu]m|[aeiu]m[iu]n|yom|sam|sem)$")
_VOCATIVE_BEFORE = frozenset("valla vallahi ya bak hey ah of yahu ey".split())

_NONE_CODES = frozenset({"none", "hicbiri"})


def tokens(text: str) -> list[str]:
    return _support._tokens(text)


def term_score(item: CatalogueItem, words: Sequence[str]) -> int:
    """How well ``words`` name the item: 0 when no term of it occurs."""
    return _vocab.term_score(item.item_id, [item.label_tr, *item.label_texts], words)


def clauses(text: str) -> list[str]:
    return [c for c in _CLAUSE.split(fold(text)) if c and c.strip()]


def has_terms(item: CatalogueItem, language: str) -> bool:
    """Can the item be named in ``language``? Turkish labels always; other languages need the
    localized labels the API sends (``label_texts``). Without them the term guards are skipped
    (the red-flag and other-person guards still apply)."""
    return language == "tr" or bool(item.label_texts)


def negated_term_score(item: CatalogueItem, quote: str, language: str) -> int:
    """Best item-term score over the quote's clauses that also hold a negation (or "hiçbiri")."""
    best = 0
    for clause in clauses(quote):
        words = tokens(clause)
        if not (has_negation(clause, language) or "hicbiri" in words):
            continue
        best = max(best, term_score(item, words))
    return best


def uncertain_term_score(item: CatalogueItem, quote: str, language: str) -> int:
    """Best item-term score over the quote's clauses that also hold an uncertainty cue."""
    best = 0
    for clause in clauses(quote):
        if has_uncertainty(clause, language):
            best = max(best, term_score(item, tokens(clause)))
    return best


_UNKNOWN_TEXTS = frozenset({"bilmiyorum", "bilinmiyor", "emin degilim"})


def is_unknown(item: CatalogueItem, value: object) -> bool:
    """ "unknown", or a single-choice option that only says "Bilmiyorum"."""
    if item.kind == "free_text":
        return False
    if value == "unknown":
        return True
    if item.kind != "single_choice" or not isinstance(value, str):
        return False
    texts = [fold(o.text_tr) for o in item.options if o.code == value]
    return value in UNKNOWN_CODES or any(t in _UNKNOWN_TEXTS for t in texts)


# "bir yetmiş beş", "1 75": the metre of a height before its centimetres.
_METRE = frozenset({"bir", "bi", "1"})
_UNIT_AFTER = (
    "kilo", "kg", "gun", "hafta", "ay", "yil", "sene", "saat", "dakika", "derece", "cm", "santim",
    "metre", "adet", "tane", "kez", "defa", "kere", "puan", "doz", "mg",
)  # fmt: skip


def height_tail(item: CatalogueItem, value: object, text: str, start: int, end: int) -> bool:
    """Is the number at ``text[start:end]`` the centimetres of a height said "bir yetmiş beş" (a
    metre word right before it, no unit word right after), offered for another number item?"""
    if item.kind != "number" or item.unit is None or item.unit.code in {"cm", "m"}:
        return False
    if isinstance(value, bool) or not isinstance(value, int | float) or not 40 <= value <= 99:
        return False
    before = tokens(text[:start])[-1:]
    after = tokens(text[end:])[:1]
    return bool(before) and before[0] in _METRE and not (after and after[0].startswith(_UNIT_AFTER))


def is_none_answer(item: CatalogueItem, value: object) -> bool:
    if item.kind != "multi_choice" or not isinstance(value, list):
        return False
    none_codes = {o.code for o in item.options if o.code in _NONE_CODES or fold(o.text_tr) == "hicbiri"}
    return any(code in none_codes for code in value)


def is_negative(item: CatalogueItem, value: object) -> bool:
    return (item.kind == "yes_no" and value == "no") or is_none_answer(item, value)


def is_pediatric(department: str | None) -> bool:
    return bool(department) and bool(_PEDIATRIC.search(fold(department or "")))


def _subject(words: Sequence[str], pediatric: bool) -> str | None:
    """ "patient", "other" or None (no explicit subject: the previous clause's carries over)."""
    if any(w in _FIRST_PERSON for w in words):
        return "patient"
    kin = [
        i
        for i, w in enumerate(words)
        if _KIN.match(w)
        and i != len(words) - 1  # "… yaşındayım kızım": a form of address, not a subject
        and not (i > 0 and words[i - 1] in _VOCATIVE_BEFORE)
    ]
    if any(_FIRST_PERSON_END.search(w) and not _KIN.match(w) and len(w) >= 4 for w in words):
        return "patient"
    if kin:
        return "patient" if pediatric and all(_CHILD.match(words[i]) for i in kin) else "other"
    return None


def other_person(text: str, start: int, end: int, pediatric: bool) -> bool:
    """Does the quote at ``text[start:end]`` sit only in clauses about someone else?

    The subject of a clause carries over to the next clauses of its sentence until a new one is
    named: in "babam şeker hastası, insülin yapmak" the insulin is the father's too.
    """
    sentence_start = 0
    for m in _SENTENCE.finditer(text):
        if m.end() <= start:
            sentence_start = m.end()
    nxt = _SENTENCE.search(text, end)
    sentence_end = nxt.start() if nxt else len(text)
    folded = fold(text[sentence_start:sentence_end])
    if len(folded) != sentence_end - sentence_start:  # folding changed lengths: whole-sentence view
        return _subject(tokens(folded), pediatric) == "other"
    subject = "patient"
    overlapping: list[str] = []
    pos = 0
    pieces = [*_CLAUSE.finditer(folded), None]
    for sep in pieces:
        c_end = sep.start() if sep else len(folded)
        clause = folded[pos:c_end]
        if clause.strip():
            subject = _subject(tokens(clause), pediatric) or subject
            a, b = sentence_start + pos, sentence_start + c_end
            if a < end and start < b:
                overlapping.append(subject)
        if sep is not None:
            pos = sep.end()
    return bool(overlapping) and all(s == "other" for s in overlapping)


@dataclass(frozen=True)
class FreeText:
    value: str
    replaced: bool


def _cap(text: str, limit: int = 200) -> str:
    text = text.strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0]
    return cut or text[:limit]


def _is_patients_words(value: str, normalised_quote: str) -> bool:
    """Every word of ``value`` is a word of the quote or its start ("penisilin" of "penisiline")."""
    v_words, q_words = tokens(value), tokens(normalised_quote)
    if not v_words:
        return False
    return all(any(q == v or (len(v) >= 3 and q.startswith(v)) for q in q_words) for v in v_words)


def turkish_free_text(value: str, quote: str) -> FreeText:
    """The stored value for a Turkish free-text fact: the model's value only when it is the patient's
    own words with the same polarity, else ``normalise_tr`` of the quote."""
    normalised = normalise_tr(quote)
    same_polarity = has_negation(value, "tr") == has_negation(quote, "tr")
    if same_polarity and _is_patients_words(value, normalised):
        return FreeText(value, False)
    return FreeText(_cap(normalised), True)
