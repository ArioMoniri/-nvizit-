"""Medicine clarification: a short, deterministic dig for a medicine the booth is not sure of.

Most patients say or type a medicine's name wrong or in part. So a name the signed lexicon does not
hit exactly and unambiguously is never taken as said:

1. **Options.** Up to :data:`MAX_OPTIONS` lexicon names that fit the patient's words (spelling, sound,
   Turkish endings, a partial name) are offered as chips with "Hiçbiri" and "Bilmiyorum".
2. **Verification.** A picked name (or an exact hit, when the booth asks) is checked against what the
   patient says about it: "Ne için kullanıyorsunuz?" is asked unless their words already say, and the
   use, the prescriber, the times a day and the form are compared with the signed checks
   (``content/lexicon/medicine_checks_tr.yaml``). A consistent pick is confirmed; a mismatch is not.
3. **Narrowing.** When nothing is picked or the pick does not fit, a few short questions follow (what
   it is for, who prescribed it, times a day, when and with food, dose, look, how long), skipping what
   is already known; the names are offered again, re-ranked, after an answer that narrows them.
4. **The end.** On a consistent pick, on "Bilmiyorum" to the names (or to two questions in a row), after
   :data:`MAX_TURNS` taps, or when nothing is left to ask. An unidentified medicine is kept with all the
   details for the doctor, unconfirmed, with a "doğrulayınız" note when a pick did not fit: never a
   confirmed medicine, never a drug class (P2).

Everything is computed from the patient's words, the list reader's entry, the patient's taps
(``history``), the medicine lexicon and the checks: no model, no generated text. Questions and options
are codes the booth words from its signed catalogue (patient-web ``medClarify``); the names are the
lexicon's. The same inputs always give the same step (P15); the stored entry keeps the result, so a
replay never re-matches. :func:`staff_checks` gives the staff-only "doktor dikkatine" lines (a medicine
against a drug allergy or a chronic condition). Nothing here logs.
"""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import yaml

from .medicines import (
    NEAR_SCORE,
    SIGNOFF_FIELDS,
    LexiconError,
    Lexicons,
    _candidate,
    _score,
    _stems,
    _tokens,
    default_lexicon_dir,
    denies_use,
    fold,
    frequency_tr,
    near_start_distance,
    phonetic,
)
from .understand import edit_distance, has_kin, reported_speech

__all__ = [
    "BLOOD_THINNER_CLASSES",
    "MEDCHECK_RULE_PREFIX",
    "allergy_group_clash",
    "APPEARANCE_COLOURS",
    "APPEARANCE_SHAPES",
    "DURATIONS",
    "FOODS",
    "INDICATION_CODES",
    "MAX_OPTIONS",
    "MAX_TURNS",
    "PRESCRIBER_CODES",
    "QUESTIONS",
    "TIMES",
    "WHENS",
    "Candidate",
    "Checks",
    "Step",
    "candidates",
    "clean_history",
    "described_entry",
    "details_tr",
    "staff_check_entries",
    "eligible",
    "known_answers",
    "load_checks",
    "mismatch_note_tr",
    "mismatches",
    "next_step",
    "result",
    "staff_checks",
    "unidentified_line_tr",
]

#: At most this many names on one options card.
MAX_OPTIONS = 4
#: At most this many patient taps per medicine (options cards and questions together).
MAX_TURNS = 5
#: Two "Bilmiyorum" answers in a row to the questions end the dig.
MAX_UNKNOWN_IN_A_ROW = 2
#: A name scores at least this against the patient's words to be offered on its own.
OFFER_MIN = 0.6
#: A typed answer (the dose) is kept to this many characters.
DOSE_MAX = 40

QuestionId = Literal["indication", "prescriber", "times", "timing", "dose", "appearance", "duration"]
#: The narrowing questions, in the order asked.
QUESTIONS: tuple[QuestionId, ...] = (
    "indication",
    "prescriber",
    "times",
    "timing",
    "dose",
    "appearance",
    "duration",
)
#: Owner request 2026-12-24: once a name stands (an exact hit, or a pick that fits its use), how often and
#: how much are asked too, unless the patient's words already say (signed questions ``times``, ``dose``).
AFTER_PICK: tuple[QuestionId, ...] = ("times", "dose")
#: A medicine without a name ("beyaz küçük hap", "tansiyon hapı, adını bilmiyorum"): its look comes right
#: after its use, before the turns run out (the dose question names the box).
NAMELESS_QUESTIONS: tuple[QuestionId, ...] = (
    "indication",
    "appearance",
    "times",
    "dose",
    "prescriber",
    "timing",
    "duration",
)
#: What the medicine is for / who prescribed it (codes; the checks file maps each to drug classes).
INDICATION_CODES = (
    "blood_pressure",
    "diabetes",
    "heart",
    "cholesterol",
    "stomach",
    "pain",
    "thyroid",
    "blood_thinner",
    "breathing",
    "mood_sleep",
    "other",
)
PRESCRIBER_CODES = (
    "family",
    "internal",
    "cardiology",
    "endocrinology",
    "psychiatry",
    "neurology",
    "chest",
    "other",
)
#: How many times a day ("4": four or more; "as_needed": only when needed).
TIMES = ("1", "2", "3", "4", "as_needed")
#: When it is taken (several may be tapped) and with food (one).
WHENS = ("morning", "noon", "evening", "bedtime")
FOODS = ("fasting", "before_meal", "after_meal", "with_food")
#: How it looks.
APPEARANCE_SHAPES = ("round", "oval", "capsule", "liquid", "injection", "inhaler", "other")
APPEARANCE_COLOURS = ("white", "yellow", "pink", "red", "blue", "other")
#: How long it has been used.
DURATIONS = ("under_month", "months", "years", "many_years")
#: The form a shape says (round, oval and capsule are all "oral": the lexicon cannot tell them apart).
SHAPE_FORM = {
    "round": "oral",
    "oval": "oral",
    "capsule": "oral",
    "liquid": "liquid",
    "injection": "injection",
    "inhaler": "inhaler",
}
FORMS = ("oral", "liquid", "injection", "inhaler")
_DEFAULT_FORMS = ("oral", "liquid")
_UNKNOWN = "unknown"


# --------------------------------------------------------------------------- the signed checks


@dataclass(frozen=True)
class _AllergyGroup:
    id: str
    label_tr: str
    classes: frozenset[str]
    #: The group's ingredients: the ``medicine:`` of each listed allergen of ``allergens_tr.yaml`` (the
    #: allergen lexicon is the one source of drug allergens) and the further medicines listed here.
    ingredients: frozenset[str]
    #: The allergen codes (``allergens_tr.yaml``) of the group: a told allergy read as one of them is in it.
    allergens: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _ConditionCheck:
    id: str
    classes: frozenset[str]
    conditions: frozenset[str]
    text_tr: str


@dataclass(frozen=True)
class _SymptomCheck:
    """Pack revision 16 (sign-off item 3): a yes to one of ``items`` (pack items, e.g. blood in vomit or
    stool) with a medicine of one of ``classes`` is a staff line."""

    id: str
    items: frozenset[str]
    classes: frozenset[str]
    text_tr: str


@dataclass(frozen=True)
class Checks:
    """``content/lexicon/medicine_checks_tr.yaml``, validated against the medicine and condition
    lexicons."""

    version: str
    status: str
    sha256: str
    indications: Mapping[str, frozenset[str]]
    prescribers: Mapping[str, frozenset[str]]
    forms: Mapping[str, tuple[str, ...]]
    ingredient_forms: Mapping[str, tuple[str, ...]]
    max_times_per_day: Mapping[str, int]
    allergy_groups: tuple[_AllergyGroup, ...]
    condition_checks: tuple[_ConditionCheck, ...]
    signoff: Mapping[str, Any] | None = field(default=None, hash=False)
    symptom_checks: tuple[_SymptomCheck, ...] = ()

    def forms_of(self, ingredient: str, cls: str) -> tuple[str, ...]:
        return self.ingredient_forms.get(ingredient) or self.forms.get(cls) or _DEFAULT_FORMS

    def indication_of(self, cls: str | None) -> str | None:
        """The indication a class word says ("tansiyon ilacı" → blood_pressure): the code listing the
        class with the fewest classes, the first such code on a tie. Revision 14: the most specific one
        ("kan sulandırıcı" → blood_thinner, "kolesterol ilacı" → cholesterol; was the first code, heart)."""
        if not cls:
            return None
        listing = [
            (len(classes), n, code)
            for n, (code, classes) in enumerate(self.indications.items())
            if cls in classes and code != "other"
        ]
        return min(listing)[2] if listing else None


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise LexiconError(f"medicine_checks_tr.yaml: {message}")


def _class_map(
    data: Any, codes: Sequence[str], classes: frozenset[str], what: str
) -> dict[str, frozenset[str]]:
    _require(isinstance(data, Mapping), f"{what}: a mapping")
    _require(list(data) == list(codes), f"{what}: the codes must be exactly {list(codes)}, in that order")
    out = {}
    for code, listed in data.items():
        _require(isinstance(listed, list) and set(listed) <= classes, f"{what}.{code}: lexicon classes")
        out[str(code)] = frozenset(listed)
    return out


@lru_cache(maxsize=8)
def _load_checks(path: str, lexicons: Lexicons) -> Checks:
    raw = Path(path).read_bytes()
    data = yaml.safe_load(raw)
    _require(isinstance(data, Mapping), "not a mapping")
    _require(data.get("schema") == "onvizit.lexicon.medicine_checks/1", "schema")
    version, status, signoff = data.get("version"), data.get("status"), data.get("signoff")
    _require(isinstance(version, str) and bool(version.strip()), "version")
    _require(status in ("draft", "signed"), "status")
    _require((status == "signed") == (signoff is not None), "signoff is required exactly when signed")
    if signoff is not None:
        _require(isinstance(signoff, Mapping), "signoff must be a mapping")
        for key in SIGNOFF_FIELDS:
            _require(isinstance(signoff.get(key), str) and bool(signoff[key].strip()), f"signoff.{key}")
    _require(data.get("language") == "tr", "language must be tr")
    classes = frozenset(lexicons.medicines.classes)
    ingredients = frozenset(lexicons.medicines.ingredients)
    conditions = frozenset(c.code for c in lexicons.conditions.conditions)

    def forms(d: Any, keys: frozenset[str], what: str) -> dict[str, tuple[str, ...]]:
        _require(isinstance(d or {}, Mapping), f"{what}: a mapping")
        out = {}
        for k, v in (d or {}).items():
            _require(k in keys, f"{what}.{k}: not in the lexicon")
            _require(
                isinstance(v, list) and bool(v) and set(v) <= set(FORMS), f"{what}.{k}: forms of {FORMS}"
            )
            out[str(k)] = tuple(v)
        return out

    max_times = data.get("max_times_per_day") or {}
    _require(isinstance(max_times, Mapping), "max_times_per_day: a mapping")
    for k, v in max_times.items():
        _require(k in classes and isinstance(v, int) and v >= 1, f"max_times_per_day.{k}")
    # Drug allergens come from the allergen lexicon (a drug class it lists with ``medicine:``), never
    # from a list of their own here.
    drug_allergens = {
        a.code: a.medicine
        for a in (lexicons.allergens.allergens if lexicons.allergens is not None else ())
        if a.category == "drug_class" and a.medicine
    }
    groups = []
    for g in data.get("allergy_groups") or []:
        _require(isinstance(g, Mapping) and isinstance(g.get("id"), str), "allergy_groups: id")
        gc, gi = frozenset(g.get("classes") or []), frozenset(g.get("ingredients") or [])
        ga = frozenset(g.get("allergens") or [])
        _require(
            ga <= set(drug_allergens),
            f"allergy_groups.{g['id']}: drug allergens of allergens_tr.yaml only",
        )
        _require(
            gc <= classes and gi <= ingredients and bool(gc or gi or ga),
            f"allergy_groups.{g['id']}: lexicon names",
        )
        _require(
            not gi & {drug_allergens[a] for a in ga},
            f"allergy_groups.{g['id']}: an ingredient the allergen lexicon already gives",
        )
        _require(
            isinstance(g.get("label_tr"), str) and bool(g["label_tr"].strip()),
            f"allergy_groups.{g['id']}: label_tr",
        )
        members = gi | {drug_allergens[a] for a in ga}
        groups.append(_AllergyGroup(g["id"], g["label_tr"], gc, frozenset(members), ga))
    checks = []
    for c in data.get("condition_checks") or []:
        _require(isinstance(c, Mapping) and isinstance(c.get("id"), str), "condition_checks: id")
        cc, cd = frozenset(c.get("classes") or []), frozenset(c.get("conditions") or [])
        _require(bool(cc) and cc <= classes, f"condition_checks.{c['id']}: classes")
        _require(bool(cd) and cd <= conditions, f"condition_checks.{c['id']}: conditions")
        _require(
            isinstance(c.get("text_tr"), str) and bool(c["text_tr"].strip()),
            f"condition_checks.{c['id']}: text_tr",
        )
        checks.append(_ConditionCheck(c["id"], cc, cd, c["text_tr"]))
    symptom_checks = []
    for c in data.get("symptom_checks") or []:
        _require(isinstance(c, Mapping) and isinstance(c.get("id"), str), "symptom_checks: id")
        sc, si = frozenset(c.get("classes") or []), c.get("items") or []
        _require(bool(sc) and sc <= classes, f"symptom_checks.{c['id']}: classes")
        _require(
            isinstance(si, list) and bool(si) and all(isinstance(i, str) and i.isidentifier() for i in si),
            f"symptom_checks.{c['id']}: items",
        )
        _require(
            isinstance(c.get("text_tr"), str) and bool(c["text_tr"].strip()),
            f"symptom_checks.{c['id']}: text_tr",
        )
        symptom_checks.append(_SymptomCheck(c["id"], frozenset(si), sc, c["text_tr"]))
    return Checks(
        str(version),
        str(status),
        hashlib.sha256(raw).hexdigest(),
        _class_map(data.get("indications"), INDICATION_CODES, classes, "indications"),
        _class_map(data.get("prescribers"), PRESCRIBER_CODES, classes, "prescribers"),
        forms(data.get("forms"), classes, "forms"),
        forms(data.get("ingredient_forms"), ingredients, "ingredient_forms"),
        {str(k): int(v) for k, v in max_times.items()},
        tuple(groups),
        tuple(checks),
        dict(signoff) if signoff is not None else None,
        tuple(symptom_checks),
    )


def load_checks(lexicons: Lexicons, directory: str | Path | None = None) -> Checks:
    """The signed medicine checks of ``directory`` (default the lexicon directory), validated against
    ``lexicons``, cached. Raises :class:`LexiconError` (or ``OSError``) when missing or invalid."""
    root = Path(directory) if directory is not None else default_lexicon_dir()
    return _load_checks(str(root / "medicine_checks_tr.yaml"), lexicons)


# --------------------------------------------------------------------------- what the words already say

_PRESCRIBER_WORDS = (
    ("kardiyolo", "cardiology"),
    ("kalp doktor", "cardiology"),
    ("dahiliy", "internal"),
    ("ic hastalik", "internal"),
    ("aile hekim", "family"),
    ("aile doktor", "family"),
    ("endokrin", "endocrinology"),
    ("psikiyatr", "psychiatry"),
    ("noroloj", "neurology"),
    ("norolog", "neurology"),
    ("gogus", "chest"),
)
_DURATION = re.compile(r"\b(\d+|bir|iki|uc|dort|bes|on|birkac)\s+(yil|sene|ay|hafta|gun)\w*")
_DURATION_NUMBERS = {"bir": 1, "iki": 2, "uc": 3, "dort": 4, "bes": 5, "on": 10, "birkac": 2}


def _duration_of(words: str) -> str | None:
    m = _DURATION.search(words)
    if m is None:
        return None
    n = int(m.group(1)) if m.group(1).isdigit() else _DURATION_NUMBERS[m.group(1)]
    unit = m.group(2)
    if unit == "gun" or (unit == "hafta" and n < 4):
        return "under_month"
    if unit in ("hafta", "ay"):
        return "months" if unit == "hafta" or n < 12 else "years"
    return "many_years" if n > 5 else "years"


def known_answers(entry: Mapping[str, Any], checks: Checks) -> dict[str, Any]:
    """What the patient's own words for the medicine already answer (never asked again): the use from
    a class word ("tansiyon ilacı"), how often, when and with food, the dose, the prescriber and how
    long ("5 yıldır"), as the answers the questions would take."""
    out: dict[str, Any] = {}
    said = fold(str(entry.get("said") or ""))
    if entry.get("reason") == "class_only":
        indication = checks.indication_of(
            entry.get("drug_class") if isinstance(entry.get("drug_class"), str) else None
        )
        if indication:
            out["indication"] = indication
    freq = entry.get("frequency") if isinstance(entry.get("frequency"), Mapping) else None
    if freq:
        times, per = freq.get("times"), freq.get("per")
        if freq.get("as_needed"):
            out["times"] = "as_needed"
        elif isinstance(times, int) and not isinstance(times, bool) and times > 0 and per in (None, "day"):
            out["times"] = str(min(times, 4))
        when = [w for w in freq.get("when") or [] if w in WHENS]
        food = freq.get("food") if freq.get("food") in FOODS else None
        if when or food:
            out["timing"] = {"when": when, "food": food}
    dose = entry.get("dose")
    if isinstance(dose, int | float) and not isinstance(dose, bool):
        out["dose"] = {"said": True}
    for stem, code in _PRESCRIBER_WORDS:
        if stem in said:
            out["prescriber"] = code
            break
    duration = _duration_of(said)
    if duration is not None:
        out["duration"] = duration
    return out


# --------------------------------------------------------------------------- which entries are dug

#: Medicine words that make a described medicine ("beyaz küçük hap") one to clarify.
_MED_WORDS = ("ilac", "hap", "tablet", "kapsul", "igne", "surup", "damla", "sprey")
_NEGATION = frozenset("yok yoktur degil hicbir hic".split())
#: An unparsed reply of at most this many words may be a name the lexicon does not know ("glif").
_SHORT_REPLY = 3
#: Exact hits get the "what is it for?" check only in a list of at most this many medicines (cheap).
VERIFY_MAX_ENTRIES = 3


def eligible(entry: Mapping[str, Any]) -> Literal["dig", "verify"] | None:
    """How an entry of a medicine list is clarified: ``dig`` for anything but an exact, unambiguous
    lexicon hit (fuzzy, phonetic, partial, ambiguous, heard unsure, a class word, no name, the model
    lane's words); ``verify`` for an exact hit (the "what is it for?" check); None otherwise."""
    status = entry.get("status")
    if status in ("check", "unknown"):
        return "dig"
    if status == "ok" and entry.get("match") == "exact" and isinstance(entry.get("ingredient"), str):
        return "verify"
    if status == "ok":
        return "dig"  # a fuzzy name above the take score is still verified with the patient
    return None


def clarify_modes(entries: Sequence[Mapping[str, Any]]) -> list[str | None]:
    """Per entry of a medicine list: ``dig``, ``verify`` (exact hits, only while the list is short) or
    None."""
    modes = [eligible(e) for e in entries]
    if len(entries) > VERIFY_MAX_ENTRIES:
        modes = [None if m == "verify" else m for m in modes]
    return modes


def described_entry(text: str) -> dict[str, Any] | None:
    """A medicine list reply the list reader found nothing in that still names a medicine to ask about:
    a described one ("beyaz küçük hap kullanıyorum") or a short reply of words the lexicon does not know
    ("glif"). Never a denial ("ilaç kullanmıyorum", "yok"), never someone else's ("annem kullanıyor").
    The entry is the patient's words, status ``unknown`` (reason ``no_name``)."""
    keys = [t.key for t in _tokens(text)]
    if not keys or any(k in _NEGATION for k in keys) or denies_use(keys):
        return None
    if has_kin(keys) or reported_speech(keys):
        return None  # someone else's medicine ("annem kullanıyor"), as the list reader leaves it out
    described = any(k.startswith(_MED_WORDS) for k in keys)
    short = len(keys) <= _SHORT_REPLY and any(_candidate(k) for k in keys)
    if not (described or short):
        return None
    said = text.strip()[:200]
    return {
        "said": said,
        "heard": said,
        "name": None,
        "ingredient": None,
        "code": None,
        "dose": None,
        "unit": None,
        "frequency": None,
        "match": "unknown",
        "score": 0.0,
        "status": "unknown",
        "reason": "no_name",
        "drug_class": None,
        "suggestions": [],
        "icd": None,
    }


# --------------------------------------------------------------------------- consistency


Mismatch = Literal["indication", "prescriber", "times", "form"]


def mismatches(ingredient: str, cls: str, answers: Mapping[str, Any], checks: Checks) -> list[Mismatch]:
    """What the patient said that does not fit the lexicon medicine: the use ("tansiyon için" for an
    antidiabetic), the prescriber, more times a day than the class is taken, or the form (an injection
    said of a tablet). A "Bilmiyorum" or "Başka" answer never mismatches."""
    out: list[Mismatch] = []
    indication = checks.indications.get(str(answers.get("indication")))
    if indication and cls not in indication:
        out.append("indication")
    prescriber = checks.prescribers.get(str(answers.get("prescriber")))
    if prescriber and cls not in prescriber:
        out.append("prescriber")
    times = answers.get("times")
    most = checks.max_times_per_day.get(cls)
    if most is not None and isinstance(times, str) and times.isdigit() and int(times) > most:
        out.append("times")
    look = answers.get("appearance") if isinstance(answers.get("appearance"), Mapping) else {}
    form = SHAPE_FORM.get(str(look.get("shape")))
    if form is not None and form not in checks.forms_of(ingredient, cls):
        out.append("form")
    return out


# --------------------------------------------------------------------------- candidates


@dataclass(frozen=True)
class Candidate:
    """A lexicon medicine offered as a chip: the name shown (the brand the patient's words matched,
    else the first brand, else the ingredient) and its active ingredient."""

    name: str
    ingredient: str
    drug_class: str
    score: float

    def as_dict(self) -> dict[str, Any]:
        return {"name": self.name, "ingredient": self.ingredient}


def _name_words(text: str, lexicon: Lexicons | None = None) -> list[str]:
    """Folded words of the patient's text that could be (part of) a name. Revision 14: never a word of a
    class phrase ("kalp" of "kalp ilacı" is not the start of a brand)."""
    hint_words = {w for h in lexicon.medicines.hints for w in h.words} if lexicon is not None else set()
    return [
        t.key
        for t in _tokens(text)
        if len(t.key) >= 3
        and t.key.isalpha()
        and not t.key.startswith(_MED_WORDS)
        and not any(t.key == w or (len(w) >= 4 and t.key.startswith(w)) for w in hint_words)
    ]


def _similarity(word: str, name_word: str) -> float:
    """How well a word of the patient's matches a word of a lexicon name: the list reader's own score
    (spelling, sound, Turkish endings), a long name misspelt past its limit, a partial name ("glif" →
    Glifor), or a looser spelling with the same first sounds."""
    best = max(_score(w, name_word) for w in _stems(word))
    if best >= 0.95:
        return best
    if near_start_distance(word, name_word) is not None:
        best = max(best, NEAR_SCORE)
    a, b = phonetic(word), phonetic(name_word)
    if 3 <= len(a) < len(b) and b.startswith(a):
        best = max(best, 0.6 + 0.3 * len(a) / len(b))
    if len(a) >= 4 and len(b) >= 4 and a[:2] == b[:2]:
        d = edit_distance(a, b)
        if d <= 0.34 * max(len(a), len(b)):
            best = max(best, 1.0 - d / max(len(a), len(b)) - 0.05)
    return best


def candidates(
    said: str,
    answers: Mapping[str, Any],
    lexicon: Lexicons,
    checks: Checks,
    rejected: Iterable[str] = (),
    drug_class: str | None = None,
) -> list[Candidate]:
    """The lexicon medicines the patient may mean, best first: names matching their words that fit
    everything they said (:func:`mismatches`) and a class word they used; with no name in their words,
    every fitting medicine of the classes their answers name (:func:`_by_class`). Rejected ingredients
    are left out. Deterministic: ties go to lexicon order. Revision 14: of the TİTCK list, only the names
    that start with the same sounds as a word of the patient's are compared."""
    lex = lexicon.medicines
    gone = set(rejected)
    order = {ing: i for i, ing in enumerate(lex.ingredients)}
    words = _name_words(said, lexicon)

    def fits(ingredient: str, cls: str) -> bool:
        if drug_class and cls != drug_class and not answers.get("indication"):
            return False
        return not mismatches(ingredient, cls, answers, checks)

    best: dict[str, Candidate] = {}
    pool = [n for n in lex.names if not n.titck]
    for w in dict.fromkeys(words):
        pool += lex.titck_near(w)
    for n in pool:
        if n.ingredient in gone or not fits(n.ingredient, n.cls):
            continue
        score = max((_similarity(w, nw) for w in words for nw in n.words), default=0.0)
        if score < OFFER_MIN:
            continue
        held = best.get(n.ingredient)
        if held is None or score > held.score:
            best[n.ingredient] = Candidate(n.display, n.ingredient, n.cls, round(score, 3))
    found = sorted(best.values(), key=lambda c: (-c.score, order[c.ingredient]))
    narrowed: set[str] = set()
    for key, table in (("indication", checks.indications), ("prescriber", checks.prescribers)):
        narrowed |= set(table.get(str(answers.get(key)), ()))
    if drug_class and not answers.get("indication"):
        narrowed.add(drug_class)
    if found or not narrowed:
        return found
    return _by_class(lexicon, narrowed, drug_class, gone, fits)


def _by_class(
    lexicon: Lexicons,
    narrowed: set[str],
    drug_class: str | None,
    gone: set[str],
    fits: Any,
) -> list[Candidate]:
    """No name in the words (revision 14, "kalp ilacı", "tiroit ilacı"): the fitting medicines of the
    classes the answers name, shown by brand: the first two of the class word's own class, then taking
    turns across the classes (the class word's own first, then the lexicon's class order) so the first
    options span them. Within a class the signed hand-written medicines come first, then the TİTCK ones;
    each by its number of licensed TİTCK products (its ATC code's market), then lexicon order."""
    lex = lexicon.medicines
    classes = sorted(
        narrowed, key=lambda c: (c != drug_class, lex.classes.index(c) if c in lex.classes else 99)
    )
    per_class: dict[str, list[tuple[tuple[bool, int, int], Candidate]]] = {c: [] for c in classes}
    for i, ing in enumerate(lex.ingredients):
        names = lex.names_of(ing)
        if ing in gone or not names or names[0].cls not in per_class or not fits(ing, names[0].cls):
            continue
        brand = next(
            (n.display for n in names if n.brand),
            next((n.display for n in names if fold(n.display) != fold(ing)), ing),
        )
        rank = (lex.is_titck(ing), -lex.products.get(ing, 0), i)
        per_class[names[0].cls].append((rank, Candidate(brand, ing, names[0].cls, 0.0)))
    queues = [[c for _, c in sorted(per_class[cls], key=lambda rc: rc[0])] for cls in classes]
    out: list[Candidate] = []
    if drug_class in per_class and len(classes) > 1:
        out += queues[0][:2]
        del queues[0][:2]
    while any(queues):
        for q in queues:
            if q:
                out.append(q.pop(0))
    return out


# --------------------------------------------------------------------------- the patient's taps


def _code(value: Any, allowed: Sequence[str]) -> str | None:
    return value if isinstance(value, str) and (value in allowed or value == _UNKNOWN) else None


def _clean_answer(qid: str, answer: Any) -> Any:
    """A question's answer reduced to its codes; None when unusable."""
    if answer == _UNKNOWN:
        return _UNKNOWN
    if qid == "indication":
        return _code(answer, INDICATION_CODES)
    if qid == "prescriber":
        return _code(answer, PRESCRIBER_CODES)
    if qid == "times":
        return _code(answer, TIMES)
    if qid == "duration":
        return _code(answer, DURATIONS)
    if not isinstance(answer, Mapping):
        return None
    if qid == "timing":
        when = [w for w in dict.fromkeys(answer.get("when") or []) if w in WHENS]
        food = answer.get("food") if answer.get("food") in FOODS else None
        return {"when": when, "food": food} if when or food else None
    if qid == "dose":
        text = answer.get("text")
        text = " ".join(text.split())[:DOSE_MAX] if isinstance(text, str) else ""
        return {"text": text} if text else None
    if qid == "appearance":
        shape = answer.get("shape") if answer.get("shape") in APPEARANCE_SHAPES else None
        colour = answer.get("colour") if answer.get("colour") in APPEARANCE_COLOURS else None
        return {"shape": shape, "colour": colour} if shape or colour else None
    return None


def clean_history(history: Iterable[Any], lexicon: Lexicons | None = None) -> list[dict[str, Any]]:
    """The patient's taps, checked: options cards (the names offered, by ingredient, and the answer: an
    ingredient picked, "none" or "unknown") and questions (a known id and its answer's codes). Anything
    malformed is dropped; at most :data:`MAX_TURNS` taps are kept."""
    known = set(lexicon.medicines.ingredients) if lexicon is not None else None
    out: list[dict[str, Any]] = []
    for h in history if isinstance(history, Iterable) else ():
        if not isinstance(h, Mapping) or len(out) >= MAX_TURNS:
            continue
        if h.get("step") == "options":
            offered = [
                o for o in h.get("offered") or [] if isinstance(o, str) and (known is None or o in known)
            ]
            offered = list(dict.fromkeys(offered))[:MAX_OPTIONS]
            answer = h.get("answer")
            if answer not in ("none", _UNKNOWN) and answer not in offered:
                continue
            out.append({"step": "options", "offered": offered, "answer": answer})
        elif h.get("step") == "question" and h.get("id") in QUESTIONS:
            answer = _clean_answer(str(h["id"]), h.get("answer"))
            if answer is not None:
                out.append({"step": "question", "id": h["id"], "answer": answer})
    return out


# --------------------------------------------------------------------------- the next step


@dataclass(frozen=True)
class Step:
    """What the booth shows next: an options card (``options``; ``confirm`` when it is the one name the
    words matched: "Bunu mu kastettiniz?"), a question (``question`` and its option codes per row) or the
    end (``done`` with its ``outcome``: ``picked``, ``dont_know``, ``mismatch``, ``cap`` or
    ``exhausted``)."""

    kind: Literal["options", "question", "done"]
    options: tuple[Candidate, ...] = ()
    question: QuestionId | None = None
    choices: Mapping[str, tuple[str, ...]] | None = None
    outcome: Literal["picked", "dont_know", "mismatch", "cap", "exhausted"] | None = None
    picked: str | None = None
    turn: int = 0

    def as_dict(self) -> dict[str, Any]:
        return {
            "kind": self.kind,
            "options": [o.as_dict() for o in self.options],
            "question": self.question,
            "choices": {k: list(v) for k, v in (self.choices or {}).items()},
            "outcome": self.outcome,
            "picked": self.picked,
            "turn": self.turn,
            "max_turns": MAX_TURNS,
        }


_CHOICES: dict[str, dict[str, tuple[str, ...]]] = {
    "indication": {"answer": INDICATION_CODES},
    "prescriber": {"answer": PRESCRIBER_CODES},
    "times": {"answer": TIMES},
    "timing": {"when": WHENS, "food": FOODS},
    "dose": {"text": ()},
    "appearance": {"shape": APPEARANCE_SHAPES, "colour": APPEARANCE_COLOURS},
    "duration": {"answer": DURATIONS},
}
#: Answers that change which names fit: after one of these, the names are offered again.
_NARROWING = frozenset({"indication", "prescriber", "times", "appearance"})


@dataclass
class _Walk:
    """The dig replayed over the taps: answers so far, names rejected or not fitting, the pick waiting
    for its check, and every pick that did not fit."""

    answers: dict[str, Any]
    rejected: list[str]
    pick: str | None = None
    conflicts: list[dict[str, Any]] = field(default_factory=list)
    last_offer: int = -1
    narrowed: bool = False
    unknown_run: int = 0
    ended: str | None = None
    stood: bool = False


def _class_of(lexicon: Lexicons, ingredient: str) -> str | None:
    return lexicon.medicines.class_of(ingredient)


def _check_pick(walk: _Walk, lexicon: Lexicons, checks: Checks) -> None:
    """A pick whose use is known (or "Bilmiyorum") is checked: fitting, it stands; else it is a
    conflict, rejected, and the names are offered again."""
    if walk.pick is None or "indication" not in walk.answers or walk.stood:
        return
    cls = _class_of(lexicon, walk.pick) or ""
    found = mismatches(walk.pick, cls, walk.answers, checks)
    if not found:
        walk.stood = True  # how often and how much, asked after, are kept, not checked against the name
        return
    walk.conflicts.append({"ingredient": walk.pick, "kinds": list(found)})
    walk.rejected.append(walk.pick)
    walk.pick = None
    walk.narrowed = True


def _pool(answers: Mapping[str, Any], lexicon: Lexicons, checks: Checks) -> frozenset[str]:
    """The lexicon medicines that fit every answer so far (:func:`mismatches`)."""
    lex = lexicon.medicines
    return frozenset(
        ing for ing in lex.ingredients if not mismatches(ing, lex.class_of(ing) or "", answers, checks)
    )


def _walk(
    entry: Mapping[str, Any], taps: Sequence[Mapping[str, Any]], mode: str, lexicon: Lexicons, checks: Checks
) -> _Walk:
    walk = _Walk(known_answers(entry, checks), [])
    if mode == "verify" and isinstance(entry.get("ingredient"), str):
        walk.pick = str(entry["ingredient"])
        _check_pick(walk, lexicon, checks)
    for i, h in enumerate(taps):
        if h["step"] == "options":
            walk.last_offer, walk.narrowed, walk.unknown_run = i, False, 0
            if h["answer"] == _UNKNOWN:
                walk.ended = "dont_know"
                break
            if h["answer"] == "none":
                walk.rejected += h["offered"]
                continue
            walk.pick, walk.stood = str(h["answer"]), False  # a new pick is checked again
            walk.rejected += [o for o in h["offered"] if o != h["answer"]]
        else:
            qid, answer = str(h["id"]), h["answer"]
            before = _pool(walk.answers, lexicon, checks) if qid in _NARROWING else None
            walk.answers[qid] = answer
            walk.unknown_run = walk.unknown_run + 1 if answer == _UNKNOWN else 0
            # Offered again only when the answer changes which medicines fit (never as paging).
            if before is not None and answer != _UNKNOWN and _pool(walk.answers, lexicon, checks) != before:
                walk.narrowed = True
            if walk.unknown_run >= MAX_UNKNOWN_IN_A_ROW and walk.pick is None:
                walk.ended = "dont_know"
                break
        _check_pick(walk, lexicon, checks)
    if walk.pick is not None and "indication" in walk.answers:
        _check_pick(walk, lexicon, checks)
    return walk


def next_step(
    entry: Mapping[str, Any], history: Iterable[Any], lexicon: Lexicons, checks: Checks, mode: str = "dig"
) -> Step:
    """The next step of the clarification of ``entry`` (the list reader's entry: ``said``, ``status``,
    ``reason``, ``ingredient``, ``drug_class``, ``frequency``, ``dose``) after the patient's taps
    ``history`` (:func:`clean_history`). ``mode`` ``verify``: an exact hit, checked for its use; once a
    name stands, how often and how much are asked (``AFTER_PICK``), kept, never checked against it.

    A pick waits for "Ne için kullanıyorsunuz?" (unless known) and stands when it fits; a pick that does
    not fit is rejected and the names are offered again, re-ranked. Without a pick: an options card at
    the start and after an answer that narrows the names; else the next question not yet answered."""
    taps = clean_history(history, lexicon)
    turn = len(taps)
    walk = _walk(entry, taps, mode, lexicon, checks)
    if walk.ended == "dont_know":
        return Step("done", outcome="mismatch" if walk.conflicts else "dont_know", turn=turn)
    if walk.pick is not None:
        if "indication" not in walk.answers and turn < MAX_TURNS:
            return Step("question", question="indication", choices=_CHOICES["indication"], turn=turn)
        for qid in AFTER_PICK:
            if walk.stood and qid not in walk.answers and turn < MAX_TURNS:
                return Step("question", question=qid, choices=_CHOICES[qid], turn=turn)
        return Step("done", outcome="picked", picked=walk.pick, turn=turn)
    if mode == "verify" and not walk.conflicts:
        return Step("done", outcome="picked", picked=str(entry.get("ingredient")), turn=turn)
    if turn >= MAX_TURNS:
        return Step("done", outcome="mismatch" if walk.conflicts else "cap", turn=turn)
    drug_class = entry.get("drug_class") if entry.get("reason") == "class_only" else None
    if walk.last_offer < 0 or walk.narrowed:
        found = candidates(
            str(entry.get("heard") or entry.get("said") or ""),
            walk.answers,
            lexicon,
            checks,
            walk.rejected,
            drug_class if isinstance(drug_class, str) else None,
        )[:MAX_OPTIONS]
        if found:
            return Step("options", options=tuple(found), turn=turn)
    # no name: a described pill, or a class word only ("tansiyon hapı, adını bilmiyorum")
    nameless = entry.get("reason") in ("no_name", "class_only") or not (
        entry.get("name") or entry.get("heard")
    )
    for qid in NAMELESS_QUESTIONS if nameless else QUESTIONS:
        if qid not in walk.answers:
            return Step("question", question=qid, choices=_CHOICES[qid], turn=turn)
    return Step("done", outcome="mismatch" if walk.conflicts else "exhausted", turn=turn)


# --------------------------------------------------------------------------- the result kept


def _display(lexicon: Lexicons, ingredient: str, offered_name: str | None = None) -> str:
    names = [n.display for n in lexicon.medicines.names_of(ingredient)]
    if offered_name and offered_name in names:
        return offered_name
    return next((n for n in names if fold(n) != fold(ingredient)), ingredient)


def result(
    entry: Mapping[str, Any],
    history: Iterable[Any],
    lexicon: Lexicons,
    checks: Checks,
    mode: str = "dig",
    name: str | None = None,
) -> dict[str, Any]:
    """What the clarification leaves, recomputed from the taps (never trusted from the booth): the
    ``outcome``; for a fitting pick the lexicon ``name`` (``name`` when it is one of the ingredient's
    names) and ``ingredient``; the ``details`` gathered (the patient's own words count as answered;
    codes only, the dose as typed); the ``conflicts`` (each pick that did not fit, by ingredient and
    lexicon name, and what did not fit); and the number of ``turns``."""
    taps = clean_history(history, lexicon)
    step = next_step(entry, taps, lexicon, checks, mode)
    walk = _walk(entry, taps, mode, lexicon, checks)
    outcome = step.outcome if step.kind == "done" else ("mismatch" if walk.conflicts else "dont_know")
    details = {
        k: v for k, v in walk.answers.items() if v != _UNKNOWN and not (k == "dose" and "text" not in v)
    }
    out: dict[str, Any] = {
        "outcome": outcome,
        "name": None,
        "ingredient": None,
        "details": details,
        "conflicts": [
            {"ingredient": c["ingredient"], "name": _display(lexicon, c["ingredient"]), "kinds": c["kinds"]}
            for c in walk.conflicts
        ],
        "turns": len(taps),
        "offered": sum(len(h["offered"]) for h in taps if h["step"] == "options"),
    }
    if outcome == "picked" and step.picked:
        out["name"] = _display(lexicon, step.picked, name)
        out["ingredient"] = step.picked
    return out


# --------------------------------------------------------------------------- what the doctor sees

#: Staff wording (Turkish, staff only, never patient-facing) of the gathered details.
INDICATION_TR = {
    "blood_pressure": "tansiyon",
    "diabetes": "şeker",
    "heart": "kalp",
    "cholesterol": "kolesterol",
    "stomach": "mide",
    "pain": "ağrı",
    "thyroid": "tiroit",
    "blood_thinner": "kan sulandırmak",
    "breathing": "nefes",
    "mood_sleep": "sinir, uyku ya da ruh hali",
    "other": "başka bir şey",
}
PRESCRIBER_TR = {
    "family": "aile hekimi",
    "internal": "dahiliye",
    "cardiology": "kardiyoloji",
    "endocrinology": "endokrinoloji",
    "psychiatry": "psikiyatri",
    "neurology": "nöroloji",
    "chest": "göğüs hastalıkları",
    "other": "başka bir bölüm",
}
SHAPE_TR = {
    "round": "yuvarlak",
    "oval": "oval",
    "capsule": "kapsül",
    "liquid": "şurup ya da sıvı",
    "injection": "iğne",
    "inhaler": "sprey ya da inhaler",
    "other": "başka şekil",
}
COLOUR_TR = {
    "white": "beyaz",
    "yellow": "sarı",
    "pink": "pembe",
    "red": "kırmızı",
    "blue": "mavi",
    "other": "başka renk",
}
DURATION_TR = {
    "under_month": "1 aydan kısa süredir",
    "months": "birkaç aydır",
    "years": "1–5 yıldır",
    "many_years": "5 yıldan uzun süredir",
}
TIMES_TR = {
    "1": "günde 1 kez",
    "2": "günde 2 kez",
    "3": "günde 3 kez",
    "4": "günde 4 kez ya da daha sık",
    "as_needed": "gerektiğinde",
}
_MISMATCH_TR = {
    "indication": "kullanım amacı",
    "prescriber": "bölüm",
    "times": "kullanım sıklığı",
    "form": "ilaç şekli",
}


def _frequency_tr(d: Mapping[str, Any]) -> str | None:
    timing = d.get("timing") if isinstance(d.get("timing"), Mapping) else {}
    parts = []
    if d.get("times") in TIMES_TR:
        parts.append(TIMES_TR[d["times"]])
    rest = frequency_tr({"when": list(timing.get("when") or []), "food": timing.get("food")})
    if rest:
        parts.append(rest)
    return " · ".join(parts) or None


def details_tr(d: Mapping[str, Any]) -> list[str]:
    """The gathered details as short Turkish staff phrases: "tansiyon için", "günde 1 kez · sabah ·
    aç karnına", "doz: 50", "beyaz, yuvarlak", "kardiyoloji yazmış", "5 yıldan uzun süredir
    kullanıyor"."""
    parts: list[str] = []
    if d.get("indication") in INDICATION_TR:
        parts.append(f"{INDICATION_TR[d['indication']]} için")
    freq = _frequency_tr(d)
    if freq:
        parts.append(freq)
    dose = d.get("dose") if isinstance(d.get("dose"), Mapping) else {}
    if dose.get("text"):
        parts.append(f"doz: {dose['text']}")
    look = d.get("appearance") if isinstance(d.get("appearance"), Mapping) else {}
    seen = [COLOUR_TR.get(str(look.get("colour")), ""), SHAPE_TR.get(str(look.get("shape")), "")]
    if any(seen):
        parts.append(", ".join(s for s in seen if s))
    if d.get("prescriber") in PRESCRIBER_TR:
        parts.append(f"{PRESCRIBER_TR[d['prescriber']]} yazmış")
    if d.get("duration") in DURATION_TR:
        parts.append(f"{DURATION_TR[d['duration']]} kullanıyor")
    return parts


def unidentified_line_tr(said: str, d: Mapping[str, Any]) -> str:
    """ "Tanımlanamayan ilaç: “beyaz küçük hap” — tansiyon için, günde 1 kez · sabah · aç karnına,
    kardiyoloji yazmış" (staff view): never a confirmed medicine."""
    parts = details_tr(d)
    head = f"Tanımlanamayan ilaç: “{said.strip()}”"
    return f"{head} — {', '.join(parts)}" if parts else head


def _stated_tr(kind: str, d: Mapping[str, Any]) -> str:
    if kind == "indication":
        return INDICATION_TR.get(str(d.get("indication")), "")
    if kind == "prescriber":
        return PRESCRIBER_TR.get(str(d.get("prescriber")), "")
    if kind == "times":
        return TIMES_TR.get(str(d.get("times")), "")
    look = d.get("appearance") if isinstance(d.get("appearance"), Mapping) else {}
    return SHAPE_TR.get(str(look.get("shape")), "")


def mismatch_note_tr(conflict: Mapping[str, Any], d: Mapping[str, Any]) -> str:
    """ "Belirtilen kullanım amacı (tansiyon) ile seçilen ilaç (Glifor, metformin) uyuşmuyor —
    doğrulayınız" (staff only)."""
    kinds = [k for k in conflict.get("kinds") or [] if k in _MISMATCH_TR]
    stated = ", ".join(f"{_MISMATCH_TR[k]} ({_stated_tr(k, d)})" for k in kinds) or "bilgi"
    name, ing = str(conflict.get("name") or ""), str(conflict.get("ingredient") or "")
    drug = f"{name}, {ing}" if ing and fold(ing) != fold(name) else name or ing
    return f"Belirtilen {stated} ile seçilen ilaç ({drug}) uyuşmuyor — doğrulayınız"


# --------------------------------------------------------------------------- staff-only checks

CHECK_PREFIX_TR = "Doktor dikkatine"
UNCONFIRMED_TR = "doğrulanmadı"


@dataclass(frozen=True)
class Named:
    """A medicine, drug allergy or condition the patient confirmed or told: its lexicon key
    (ingredient, allergen code or condition code), its name as shown and whether it is confirmed."""

    key: str
    name: str
    confirmed: bool
    #: The pack item it was read from (``allergy_list``, ``medicine_list``, a symptom item), for the row's
    #: ``item_ids``; empty when not known.
    item: str = ""


#: Kit 3e.1 (MED-VERIFY / MED-DIRECTOR ruling A): the prefix of a medicine check's own ``rule_id`` in the
#: row's ``_onvizit.staff_lines``.
MEDCHECK_RULE_PREFIX = "medcheck_"

_FOLD = str.maketrans("çğıöşüâîûÇĞİIÖŞÜÂÎÛ", "cgiosuaiuCGIIOSUAIU")


def _rule_part(key: str) -> str:
    """A lexicon key as a part of a rule id: ASCII, lower case, ``[a-z0-9_]`` ("amoksisilin + klavulanik
    asit" → ``amoksisilin_klavulanik_asit``)."""
    return re.sub(r"[^a-z0-9]+", "_", key.translate(_FOLD).lower()).strip("_") or "x"


def staff_checks(
    medicines: Iterable[Named],
    allergies: Iterable[Named],
    conditions: Iterable[Named],
    lexicon: Lexicons,
    checks: Checks,
    symptoms: Iterable[Named] = (),
) -> list[str]:
    """ "Doktor dikkatine" lines (Turkish, staff only): a medicine of a group the patient is allergic to
    (an allergy and a medicine of the same signed allergy group: penicillin and amoxicillin), a
    medicine of a class with a signed condition check (an NSAID and a told ulcer), and (pack revision
    16, sign-off item 3) a yes to a symptom item of a signed symptom check with medicines of its classes
    (blood in vomit or stool and an antiplatelet, an NSAID or an anticoagulant): ``symptoms`` are the
    item ids answered (or told) yes, named by their label. Each line says "doğrulanmadı" when a side
    was only told. Never shown to the patient, never triage, never advice; deterministic, in the order
    given, each line once."""
    return [
        e["text_tr"] for e in staff_check_entries(medicines, allergies, conditions, lexicon, checks, symptoms)
    ]


def staff_check_entries(
    medicines: Iterable[Named],
    allergies: Iterable[Named],
    conditions: Iterable[Named],
    lexicon: Lexicons,
    checks: Checks,
    symptoms: Iterable[Named] = (),
) -> list[dict[str, Any]]:
    """The lines of :func:`staff_checks`, in the same order and each once (by its text), as the row's
    ``_onvizit.staff_lines`` entries (kit 3e.1): ``{"rule_id", "item_ids", "text_tr"}``. ``rule_id`` is
    ``medcheck_<check id>_<side>_<side>`` (the signed check of ``medicine_checks_tr.yaml``, then the
    allergy, condition or symptom key and, for an allergy or a condition, the medicine's), so each line has
    its own; ``item_ids`` the items the two sides were read from; ``text_tr`` the signed line exactly as
    the staff summary shows it. Never a level."""
    cls_of = {ing: lexicon.medicines.class_of(ing) for ing in lexicon.medicines.ingredients}
    cond_name = {c.code: c.display for c in lexicon.conditions.conditions}
    meds = list(medicines)
    out: list[dict[str, Any]] = []

    def add(rule: Sequence[str], items: Iterable[str], text: str) -> None:
        ids = list(dict.fromkeys(i for i in items if i))
        rule_id = MEDCHECK_RULE_PREFIX + "_".join(_rule_part(k) for k in rule)
        out.append({"rule_id": rule_id, "item_ids": ids or ["medicine_list"], "text_tr": text})

    def mark(*sides: Named) -> str:
        return "" if all(s.confirmed for s in sides) else f" ({UNCONFIRMED_TR})"

    def in_group(g: _AllergyGroup, key: str) -> bool:
        # an ingredient (medicine lexicon) or, for an allergy, an allergen code (allergen lexicon)
        return key in g.ingredients or key in g.allergens or cls_of.get(key) in g.classes

    for a in allergies:
        for g in checks.allergy_groups:
            if not in_group(g, a.key):
                continue
            for m in meds:
                if in_group(g, m.key):
                    add(
                        (g.id, a.key, m.key),
                        (a.item, m.item),
                        f"{CHECK_PREFIX_TR}: {g.label_tr} alerjisi bildirildi ({a.name}); "
                        f"kullandığı ilaç aynı grupta: {m.name}{mark(a, m)}",
                    )
    conds = list(conditions)
    for c in checks.condition_checks:
        for cond in conds:
            if cond.key not in c.conditions:
                continue
            for m in meds:
                if cls_of.get(m.key) in c.classes:
                    shown = cond_name.get(cond.key, cond.name)
                    add(
                        (c.id, cond.key, m.key),
                        (cond.item, m.item),
                        f"{CHECK_PREFIX_TR}: {c.text_tr}: {m.name} / {shown}{mark(cond, m)}",
                    )
    said = list(symptoms)
    for sc in checks.symptom_checks:
        hit = [m for m in meds if cls_of.get(m.key) in sc.classes]
        if not hit:
            continue
        for sym in said:
            if sym.key in sc.items:
                names = ", ".join(dict.fromkeys(m.name for m in hit))
                add(
                    (sc.id, sym.key),
                    (sym.item or sym.key, *(m.item for m in hit)),
                    f"{CHECK_PREFIX_TR}: {sc.text_tr}: {names} / {sym.name}{mark(sym, *hit)}",
                )
    lines: list[dict[str, Any]] = []
    for e in out:
        if any(x["text_tr"] == e["text_tr"] for x in lines):
            continue
        # one id per line: the same sides named twice in other words get a number
        base, n = e["rule_id"], 2
        while any(x["rule_id"] == e["rule_id"] for x in lines):
            e["rule_id"], n = f"{base}_{n}", n + 1
        lines.append(e)
    return lines


#: Pack revision 15 (sign-off item 4): the medicine classes that open the bleeding question
#: (``on_blood_thinner``): anticoagulants and antiplatelets only (an NSAID alone does not).
BLOOD_THINNER_CLASSES = frozenset({"antiplatelet", "anticoagulant"})


def allergy_group_clash(
    medicines: Iterable[str], allergies: Iterable[str], lexicon: Lexicons, checks: Checks
) -> bool:
    """Pack revision 15 (sign-off item 1): is a medicine (ingredient key) in the same signed allergy
    group as an allergy (ingredient or allergen code key)? The pharmacist's groups of
    ``staff_checks``; the marker ``allergy_group_clash`` opens the current-reaction red flags.
    Deterministic; never triage by itself (the pack's rules read the marker)."""
    cls_of = {ing: lexicon.medicines.class_of(ing) for ing in lexicon.medicines.ingredients}
    meds, alls = list(medicines), list(allergies)

    def in_group(g: _AllergyGroup, key: str) -> bool:
        return key in g.ingredients or key in g.allergens or cls_of.get(key) in g.classes

    return any(in_group(g, a) and in_group(g, m) for g in checks.allergy_groups for a in alls for m in meds)
