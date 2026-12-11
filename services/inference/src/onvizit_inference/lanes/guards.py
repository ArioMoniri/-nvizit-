"""Deterministic guards on extracted facts, after the answer-support and polarity checks.

The extraction model (and the reply-fact pass, which runs the same lane) invents facts from nearby
words: eight "no" facts from "Çok değil ama", dizziness "no" from "Şimdi bişeyim yok", palpitations
"yes" from "merdivende sıkışıyor", the father's diabetes for the patient, "burnu akmıyor" for "burnu
akiyo". Each guard here drops (or, for free text, replaces) such a fact; the patient is asked the item
later by the scripted questions. Precision first: a dropped fact costs one question.

* **Item term.** A "no" (or a multiple-choice "none") needs one of the item's own terms (label words
  in every language, or a listed synonym) in the same clause as the negation. A "yes" needs an item
  term somewhere in its quote.
* **One span, one "no".** Several "no" facts backed by the same quote span keep only the one whose
  term matches best.
* **Red flags.** A red-flag item is never answered "no" from narrative or reply text; it is always
  asked.
* **Other people.** A fact whose clause has a kinship subject ("babam şeker hastası, insülin
  yapmak") is not the patient's. In pediatri the child ("oğlum", "kızım") is the patient.
* **Free text.** Turkish free-text values are the deterministic normalisation of the patient's quote
  unless the model's value is only the patient's own words (possibly re-spelt) with the same polarity.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from onvizit_protocols import answer_support as _support
from onvizit_protocols.answer_support import fold
from onvizit_protocols.normalise_tr import normalise_tr

from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.polarity import has_negation

# Label words too generic to identify an item alone ("ağrı" is every pain, "ani" every sudden thing).
# A whole label still matches: "Ağrı" for pain_present, "Baş ağrısı" for "başım ağrıyor".
_GENERIC = frozenset(
    (
        "agri agrisi agrinin agrilar ani cok siddetli degisiklik degisikligi sorun sorunu bilinen uzun "
        "sureli hastalik hastaligi hastaliklar hastaliklari belirti belirtileri gecirilmis duzenli riski "
        "sikayet sikayeti sikayetleri istemeden istemsiz tarafta taraf tek son yeri yer niteligi "
        "ozellikleri suresi sikligi puani zorluk zorlugu guclugu olasiligi kaybi durumlari onceki "
        "pain sudden change difficulty history known problem severe new"
    ).split()
)

# Extra word stems (folded, matched as word starts) that name an item, keyed by item id (booth packs
# and the eval catalogues). All stems of one entry must occur.
SYNONYMS: dict[str, tuple[tuple[str, ...], ...]] = {
    "dizziness": (("donu",), ("donme",), ("donuy",), ("sersem",), ("dizzy",)),
    "headache_present": (("bas", "agri"), ("bas", "catl"), ("migren",)),
    "headache": (("bas", "agri"), ("bas", "catl"), ("migren",)),
    "headache_sudden_onset": (("bas", "agri"), ("bas", "catl")),
    "worst_headache": (("bas", "agri"), ("bas", "catl")),
    "chest_pain_exertional": (("merdiven",), ("yuru",), ("efor",), ("yokus",), ("kos",), ("hareket",)),
    "hemoptysis": (("kan", "balgam"), ("kan", "tukur"), ("kanli",)),
    "trauma_history": (("dus",), ("darbe",), ("carp",), ("burk",), ("ters",), ("kaza",), ("incin",)),
    "movement_limitation": (("kaldir",), ("hareket",), ("oynat",), ("bukem",), ("donemiy",), ("acam",)),
    "chest_pain_present": (("gogs",), ("bagr",), ("bogr",), ("sikis",)),
    "chest_pain": (("gogs",), ("bagr",), ("bogr",), ("sikis",)),
    "palpitations": (("carp",), ("kalbim", "hizli"), ("kalbim", "atiy"), ("kalp", "atis")),
    "diabetes": (("seker",), ("diyabet",), ("insulin",)),
    "diabetes_known": (("seker",), ("diyabet",), ("insulin",)),
    "hypertension": (("tansiyon",),),
    "chronic_disease": (
        ("tansiyon",),
        ("seker",),
        ("diyabet",),
        ("astim",),
        ("koah",),
        ("kalp",),
        ("bobrek",),
        ("tiroid",),
        ("hastal",),
        ("hastasi",),
        ("hastayim",),
    ),
    "chronic_illness": (
        ("tansiyon",),
        ("seker",),
        ("diyabet",),
        ("astim",),
        ("koah",),
        ("kalp",),
        ("bobrek",),
        ("tiroid",),
        ("guatr",),
        ("romatizma",),
        ("kanser",),
        ("hastal",),
        ("hastasi",),
        ("hastayim",),
    ),
    "current_medicines": (("ilac",), ("hap",), ("kullan",), ("insulin",), ("igne",)),
    "sudden_speech_difficulty": (("konus",), ("pelte",), ("dil", "dolas"), ("kelime",)),
    "speech_difficulty": (("konus",), ("pelte",), ("dil", "dolas")),
    "sudden_one_side_weakness": (("gucsuz",), ("uyus",), ("tutmad",), ("tutamad",), ("kuvvet",)),
    "syncope": (("bayil",), ("bayg",), ("kendimden", "gec")),
    "fever_present": (("ates",),),
    "child_fever": (("ates",),),
    "fever": (("ates",),),
    "fatigue": (("yorgun",), ("halsiz",), ("bitkin",), ("halim",), ("dermanim",)),
    "allergies": (("alerj",),),
    "previous_surgery": (("ameliyat",),),
    "pregnancy": (("hamile",), ("gebe",)),
    "exertional_dyspnea": (("nefes",),),
    "dyspnea": (("nefes",),),
    "vision_change": (("gor",), ("goz",), ("bulanik",)),
    "vision_problem": (("gor",), ("goz",), ("bulanik",)),
    "memory_change": (("unut",), ("hafiza",)),
    "weight_loss": (("kilo",),),
    "urination_change": (("idrar",), ("tuvalet",), ("cis",)),
    "child_lethargy": (("uyku",), ("uyan",), ("gevsek",)),
    "child_breathing_difficulty": (("nefes",),),
}

# Clause boundaries: sentence punctuation, commas and adversative conjunctions (tr/en/ru/ar).
_CLAUSE = re.compile(r"[.;!?,\n:]+|\b(?:ama|fakat|ancak|lakin|yalniz|but|however|но|однако)\b|لكن")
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


# Turkish verbal-noun and abstract-noun endings: "Kusma" is said "kustum", "Şişlik" "şişti".
_DERIVATION = re.compile(r"(?:masi|mesi|ma|me|lik|luk)$")


def _stem(token: str) -> str | None:
    stem = _DERIVATION.sub("", token)
    return stem if stem != token and len(stem) >= 3 else None


def tokens(text: str) -> list[str]:
    return _support._tokens(text)


def _term_lists(item: CatalogueItem) -> list[tuple[list[str], int, bool]]:
    """(tokens, weight, prefix) per way of naming the item. ``prefix``: synonym stems."""
    out: list[tuple[list[str], int, bool]] = []
    for label in [item.label_tr, *item.label_texts]:
        toks = [t for t in _support._content(label) if len(t) >= 3]
        if toks:
            out.append((toks, 10 + len(toks), False))
        if len(toks) > 2:  # a phrase inside a long label: "baş ağrısı" of "Ani … baş ağrısı"
            out += [(list(pair), 2, False) for pair in zip(toks, toks[1:], strict=False)]
        distinct = [t for t in toks if len(t) >= 4 and t not in _GENERIC]
        out += [([t], 1, False) for t in distinct]
        out += [([stem], 1, True) for t in distinct if (stem := _stem(t))]
    out += [(list(s), 1 + len(s), True) for s in SYNONYMS.get(item.item_id, ())]
    return out


def _stem_in(stem: str, words: Sequence[str]) -> bool:
    return any(w.startswith(stem) for w in words)


def term_score(item: CatalogueItem, words: Sequence[str]) -> int:
    """How well ``words`` name the item: 0 when no term of it occurs."""
    best = 0
    for toks, weight, prefix in _term_lists(item):
        hit = all(_stem_in(t, words) for t in toks) if prefix else _support._has(toks, words)
        if hit:
            best = max(best, weight)
    return best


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
