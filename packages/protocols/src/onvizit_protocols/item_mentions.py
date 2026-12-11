"""Which words name an item: label words and listed synonym stems (deterministic, folded text).

Shared by the extraction guards (``services/inference`` ``lanes.guards``: a "no" or an "unknown"
needs the item's own term in its clause) and the API's reply facts (an item the narrative already
told positively is never filled "no"/"unknown" from a later reply, sim review round 2, R2-M2).
"""

from __future__ import annotations

import re
from collections.abc import Sequence

from . import answer_support as _support
from .answer_support import ItemTerms, fold

__all__ = ["CLAUSE", "SYNONYMS", "clauses", "term_score", "told_positive", "tokens"]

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
CLAUSE = re.compile(r"[.;!?,\n:]+|\b(?:ama|fakat|ancak|lakin|yalniz|but|however|но|однако)\b|لكن")

# Turkish verbal-noun and abstract-noun endings: "Kusma" is said "kustum", "Şişlik" "şişti".
_DERIVATION = re.compile(r"(?:masi|mesi|ma|me|lik|luk)$")


def _stem(token: str) -> str | None:
    stem = _DERIVATION.sub("", token)
    return stem if stem != token and len(stem) >= 3 else None


def tokens(text: str) -> list[str]:
    """Folded word tokens (``answer_support`` tokenisation)."""
    return _support._tokens(text)


def _term_lists(item: ItemTerms) -> list[tuple[list[str], int, bool]]:
    """(tokens, weight, prefix) per way of naming the item. ``prefix``: synonym stems."""
    out: list[tuple[list[str], int, bool]] = []
    for label in item.labels:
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


def term_score(item: ItemTerms, words: Sequence[str]) -> int:
    """How well ``words`` name the item: 0 when no term of it occurs."""
    best = 0
    for toks, weight, prefix in _term_lists(item):
        hit = all(_stem_in(t, words) for t in toks) if prefix else _support._has(toks, words)
        if hit:
            best = max(best, weight)
    return best


def clauses(text: str) -> list[str]:
    """Folded clauses: split at sentence punctuation, commas and adversative conjunctions."""
    return [c for c in CLAUSE.split(fold(text)) if c and c.strip()]


def told_positive(item: ItemTerms, text: str) -> bool:
    """Does some clause of ``text`` name the item with neither a negation nor an uncertainty cue
    ("bir de tuvalet çok gitmek" for urination_change)? Turkish-first token cues
    (``answer_support``); precision first: a hedged or negated clause never counts."""
    for clause in clauses(text):
        words = tokens(clause)
        if term_score(item, words) == 0:
            continue
        if any(_support._NEGATION.match(w) or _support._UNCERTAIN.match(w) for w in words):
            continue
        return True
    return False
