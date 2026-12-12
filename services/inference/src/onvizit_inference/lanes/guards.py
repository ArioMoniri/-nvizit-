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
* **Weight change** (round 5, R5-M4). "altı kilo vermek", "6 kilo verdim", "zayıfladım 8 kilo", "5 kilo
  gitti" is an amount lost (or gained), never the body weight (``weight_kg``, whose BMI staff read).
* **Dizziness** (round 5, R5-m12). "başım dönüyo" is dizziness, never the head as a pain site
  (``narrative_fill.dizziness_not_head_pain``, one definition with the story cue fill).
* **Hours ago** (round 8, F5). A ``*_ago`` number ("En son kaç saat önce verdiniz?") needs "önce",
  "oldu", "verdim", "içtim" near it and is never one next to "sonra" or "saatte bir": "4-5 saat sonra
  yine çıkıyo" (the fever comes back) is no last dose (``ago_unanchored``).
* **As needed** (round 8, F5). "ateş çıkınca şurup veriyorum", "gerektikçe" is never regular use
  (``current_medicines`` "yes"; ``understand.occasional_use``, one definition with the reply reader).
* **A cue for a yes** (round 8, F6). ``drowsy_confused`` "yes" needs a real cue ("uykulu", "kafam
  karışık"); "uyku mafi", "uykusuz", "yorgun" are none (``item_vocab.yes_cue_missing``).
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
from onvizit_protocols.item_vocab import yes_cue_missing as yes_cue_missing
from onvizit_protocols.narrative_fill import HEAD_WORDS, dizziness_not_head_pain
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.understand import number_spans, occasional_use
from onvizit_protocols.understand import tokens as reader_tokens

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


# A weight change (sim review r5, R5-M4): a verb of losing anywhere in the clause, or "ver-", "git-",
# "al-" right after the "kilo" of the amount ("altı kilo vermek", "5 kilo gitti", "3 kilo aldım").
_LOSS = (
    "zayifla",
    "kaybet",
    "kaybed",
    "kaybim",
    "eridim",
    "eridi",
    "eriyo",
    "dustu",
    "dusmus",
    "dusuyo",
    "azald",
)
_AFTER_KILO = ("ver", "git", "gid", "aldim", "aldi", "almis", "almak", "artti")
_KILO = ("kilo", "kg")
_CHANGE_LABEL = ("kayb", "degis", "artis", "azal")


def _clause_text(text: str, start: int, end: int) -> str:
    """The folded clause(s) of ``text`` around ``text[start:end]`` (the quote's own folded words when
    folding changes lengths)."""
    folded = fold(text)
    if len(folded) != len(text):
        return fold(text[start:end])
    a, b = 0, len(folded)
    for m in _CLAUSE.finditer(folded):
        if m.end() <= start:
            a = m.end()
        elif m.start() >= end:
            b = m.start()
            break
    return folded[a:b]


def _clause_words(text: str, start: int, end: int) -> list[str]:
    """Folded words of the clause(s) of ``text`` around ``text[start:end]``."""
    return tokens(_clause_text(text, start, end))


# Round 8, F5: what makes a number a time since ("3 saat önce verdim", "vereli 2 saat oldu"), and what
# makes it none ("4-5 saat sonra yine çıkıyo": after; "4 saatte bir": every). Folded word starts.
_AGO_ANCHORS = (
    "once", "oldu", "olmus", "verd", "veril", "vereli", "ict", "iceli", "icird", "aldi", "alali", "gecti",
)  # fmt: skip
_AGO_BLOCKERS = ("sonra", "arayla", "aralikla")
_AGO_AFTER = 4  # words after the number an anchor may be
_AGO_BEFORE = 3
_AGO_BLOCK_REACH = 3


def ago_unanchored(item: CatalogueItem, value: object, text: str, start: int, end: int) -> bool:
    """Is a ``*_ago`` number (``antipyretic_hours_ago``, ``lmp_days_ago``) at ``text[start:end]`` said
    with no time-since anchor near it in its clause ("önce", "oldu", "verdim", "içtim" up to four words
    after or three before), or next to "sonra" or "saatte bir" (up to three words after)? A number
    equal to the value is looked at first, else any number of the clause ("2 hafta önce" for 14 days);
    no number at all is unanchored too."""
    if item.kind != "number" or not item.item_id.endswith("_ago"):
        return False
    toks = [t for t in reader_tokens(_clause_text(text, start, end)) if t != "?"]
    nums = number_spans(toks)
    same = [n for n in nums if isinstance(value, int | float) and n[0] == value] or nums
    for _v, a, b in same:
        after = toks[b : b + _AGO_AFTER]
        near = after[:_AGO_BLOCK_REACH]
        if any(w.startswith(_AGO_BLOCKERS) for w in near) or any(
            w == "saatte" and near[i + 1 : i + 2] == ["bir"] for i, w in enumerate(near)
        ):
            continue
        if any(w.startswith(_AGO_ANCHORS) for w in [*toks[max(0, a - _AGO_BEFORE) : a], *after]):
            return False
    return True


# Items that ask about regular use (``understand._REGULAR_USE_ITEMS``): as-needed use is never a "yes".
_REGULAR_USE_ITEMS = frozenset({"current_medicines"})


def as_needed_not_regular(item: CatalogueItem, value: object, text: str, start: int, end: int) -> bool:
    """Is a regular-use "yes" said with occasional or as-needed use in its clause ("ateş çıkınca şurup
    veriyorum", "gerektikçe", "ara sıra"; round 8, F5)?"""
    if item.item_id not in _REGULAR_USE_ITEMS or value != "yes":
        return False
    clause = _clause_text(text, start, end)
    return occasional_use(clause) or occasional_use(fold(text[start:end]))


def weight_change(item: CatalogueItem, value: object, text: str, start: int, end: int) -> bool:
    """Is the number at ``text[start:end]`` an amount of weight lost or gained, offered as the body
    weight (a ``kg`` item whose label is not itself a change: "Kaybedilen kilo" keeps it)?"""
    if item.kind != "number" or item.unit is None or item.unit.code != "kg":
        return False
    if isinstance(value, bool) or not isinstance(value, int | float):
        return False
    if any(w in fold(item.label_tr) for w in _CHANGE_LABEL):
        return False
    words = _clause_words(text, start, end)
    if any(w.startswith(_LOSS) for w in words):
        return True
    return any(
        w.startswith(_KILO) and any(n.startswith(_AFTER_KILO) for n in words[i + 1 : i + 3])
        for i, w in enumerate(words)
    )


_HEAD = "bas"


def head_is_dizziness(item: CatalogueItem, value: object, text: str, start: int, end: int) -> bool:
    """Is the head (``bas``) of a pain-site value said only as dizziness in the quote's clauses
    ("başım dönüyo")? Only a pain-site item: a choice item with a ``bas`` option whose label is a pain."""
    if item.kind not in {"multi_choice", "single_choice"} or "agri" not in fold(item.label_tr):
        return False
    codes = value if isinstance(value, list) else [value]
    if _HEAD not in codes:
        return False
    folded = fold(text)
    if len(folded) != len(text):
        pieces = [tokens(c) for c in _CLAUSE.split(fold(text[start:end])) if c.strip()]
    else:
        pieces, pos = [], 0
        for sep in [*_CLAUSE.finditer(folded), None]:
            c_end = sep.start() if sep else len(folded)
            if pos < end and start < c_end and folded[pos:c_end].strip():
                pieces.append(tokens(folded[pos:c_end]))
            pos = sep.end() if sep else c_end
    named = [w for w in pieces if HEAD_WORDS.intersection(w)]
    return bool(named) and all(dizziness_not_head_pain(w) for w in named)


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
