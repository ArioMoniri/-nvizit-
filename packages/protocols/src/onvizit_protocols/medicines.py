"""Medicine and condition capture: a deterministic reader of the patient's list answers.

``parse_medicines(text)`` reads a medicine (or drug-allergy) list ("her gün aspirin bi de ağrı kesici
içiyorum, metformin 1000 günde 2") into entries: what was said, the lexicon name and active
ingredient, the dose, unit and frequency the patient stated, and how the name matched (``exact``,
``fuzzy``, ``unknown``) with a score. ``parse_conditions(text)`` does the same for a chronic-illness
list against the conditions lexicon ("şekerim var, bir de guatr" → diyabet, guatr).

The lexicons are data (``content/lexicon``), signed off by the pharmacist (``status: signed`` with a
``signoff`` record, content/packs/SIGNOFF.md revision 7), loaded and validated by :func:`load_lexicons`.
Matching tolerates spelling and speech-to-text errors: Turkish letters are folded (ı/i, ş/s, ğ/g, ç/c,
ö/o, ü/u), names get a phonetic key ("Coumadin" and "kumadin" are the same), Turkish endings are allowed
("metformini", "Glifor'u") and the rest is an edit distance with per-length limits. A fuzzy name below
:data:`OK_SCORE`, or one close to two different ingredients, is ``check``: the booth asks "Bunu doğru mu
duydum?" and never stores the guess silently. A class word instead of a name ("tansiyon hapı") or "adını
bilmiyorum" is an ``unknown`` entry with the class kept.

Never advice: nothing here suggests a drug or a dose or judges one; a dose is kept exactly as said.
Pure and deterministic (P15): the same text and lexicon give the same entries; the booth records the
lexicon version and the entries in the answer's event, so a replay never re-matches. Nothing here
logs.
"""

from __future__ import annotations

import hashlib
import os
import re
import sys
import unicodedata
from collections import defaultdict
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property, lru_cache
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import yaml

from .icd10 import condition_of, valid_code
from .understand import KIN, edit_distance, has_kin, reported_speech

__all__ = [
    "ability_only",
    "allergy_more_none",
    "new_allergies",
    "ALLERGEN_CATEGORIES",
    "AMBIGUOUS_TR",
    "CATEGORY_TR",
    "DIABETES_CLASSES",
    "DIAGNOSIS_ITEMS",
    "LIST_OPENERS",
    "LOW_STT",
    "AllergenLexicon",
    "NEAR_SCORE",
    "MIN_SCORE",
    "OK_SCORE",
    "SIGNOFF_FIELDS",
    "UNITS",
    "ConditionLexicon",
    "Entry",
    "LexiconError",
    "Lexicons",
    "ListReply",
    "MedicineLexicon",
    "allergen_display",
    "apply_stt",
    "default_lexicon_dir",
    "denies_use",
    "entry_line_tr",
    "fold",
    "frequency_tr",
    "list_denied",
    "list_kind",
    "list_opener",
    "list_reply",
    "load_lexicons",
    "low_words",
    "medicine_classes",
    "medicine_note_names",
    "model_entry",
    "near_start_distance",
    "nearest_names",
    "numbers_unsure",
    "parse_allergies",
    "parse_conditions",
    "parse_list",
    "unmatched_parts",
    "list_display_tr",
    "parse_medicines",
    "phonetic",
    "plausible_name",
    "strip_list_filler",
    "unknown_words",
]

Match = Literal["exact", "fuzzy", "unknown"]
Status = Literal["ok", "check", "unknown"]

#: A fuzzy name at or above this score is taken (still shown on its chip); below it, it is checked.
OK_SCORE = 0.92
#: Below this score a word is not a name at all.
MIN_SCORE = 0.72
#: A heard word whose speech-to-text probability is below this is "low confidence".
LOW_STT = 0.6
#: Dose units, as codes (patient-web and the staff view name them in each language).
UNITS = ("mg", "mcg", "g", "ml", "unit", "tablet", "capsule", "drop", "puff")

_SCHEMA_MED = "onvizit.lexicon.medicines/1"
_SCHEMA_COND = "onvizit.lexicon.conditions/1"
_SCHEMA_ALL = "onvizit.lexicon.allergens/1"
#: Allergen categories (``content/lexicon/allergens_tr.yaml``).
ALLERGEN_CATEGORIES = ("food", "environment", "contact", "drug_class", "other")
#: Their staff labels (Turkish, staff only, never patient-facing).
CATEGORY_TR = {
    "food": "besin",
    "environment": "çevresel",
    "contact": "temas / ev ürünü",
    "drug_class": "ilaç",
    "other": "diğer",
}
_STATUSES = ("draft", "signed")
#: Fields a ``signoff`` record must carry (``status: signed`` exactly when it is present).
SIGNOFF_FIELDS = ("role", "recorded_by", "at")


class LexiconError(ValueError):
    """A lexicon file does not match its schema."""


# --------------------------------------------------------------------------- folding


_TR_LOWER = str.maketrans({"I": "ı", "İ": "i"})
_FOLD = str.maketrans("ıişğçöüâîû", "iisgcouaiu")


def fold(text: str) -> str:
    """Lower case with Turkish letters folded ("Şeker İlacı" → "seker ilaci"), marks dropped."""
    low = text.translate(_TR_LOWER).lower().translate(_FOLD)
    return "".join(c for c in unicodedata.normalize("NFKD", low) if not unicodedata.combining(c))


_PHONETIC = (
    ("ph", "f"),
    ("th", "t"),
    ("rh", "r"),
    ("kh", "k"),
    ("qu", "k"),
    ("ck", "k"),
    ("x", "ks"),
    ("w", "v"),
    ("q", "k"),
    ("ou", "u"),
    ("ae", "e"),
    ("oe", "o"),
)


@lru_cache(maxsize=1 << 16)
def phonetic(word: str) -> str:
    """A name as it sounds to a Turkish ear ("Coumadin" → "kumadin", "Cymbalta" → "simbalta",
    "Xanax" → "ksanaks"): the key fuzzy matching compares. Cached (revision 14: the same names are
    compared for every word; pure, so the cache changes nothing but the time)."""
    w = fold(word).replace(" ", "").replace("-", "")
    for a, b in _PHONETIC:
        w = w.replace(a, b)
    w = re.sub(r"y(?![aeiou])", "i", w)
    w = re.sub(r"c(?=[ei])", "s", w).replace("c", "k")
    # Turkish final devoicing, as speech-to-text writes it ("metoklopramit", "Glucophage" → "glukofaj").
    w = re.sub(r"g$", "k", re.sub(r"d$", "t", re.sub(r"b$", "p", w)))
    return re.sub(r"(.)\1+", r"\1", w)


# --------------------------------------------------------------------------- lexicons


@dataclass(frozen=True)
class _Name:
    display: str
    ingredient: str
    cls: str
    words: tuple[str, ...]  # folded
    key: str  # phonetic key of the whole name
    #: Revision 14: a brand or ingredient of the generated TİTCK list (``medicines_titck_tr.yaml``), never
    #: one of the hand-written lexicon (which stays authoritative and is always read first).
    titck: bool = False
    #: Revision 14: a brand (never the ingredient or one of its aliases): what an option card shows.
    brand: bool = False


#: Revision 14: a TİTCK name is read exactly (or with a Turkish ending) from this many letters, and heard a
#: little differently only from :data:`TITCK_FUZZY_MIN` letters of its sound key with the same first sound.
TITCK_EXACT_MIN = 5
TITCK_FUZZY_MIN = 7
#: The WHO ATC code by form: a full code ("A10BA02") or one of its groups ("J01CE", "B03A", "D").
ATC_FORM = re.compile(r"^[A-Z](?:\d{2}(?:[A-Z](?:[A-Z](?:\d{2})?)?)?)?$")


@dataclass(frozen=True)
class _Hint:
    words: tuple[str, ...]
    cls: str
    cue: bool


@dataclass(frozen=True)
class MedicineLexicon:
    version: str
    status: str
    sha256: str
    classes: tuple[str, ...]
    # Revision 14: thousands of names with the TİTCK list; the hash is the files' sha256, never the names.
    names: tuple[_Name, ...] = field(hash=False)
    hints: tuple[_Hint, ...] = field(hash=False)
    ingredients: tuple[str, ...] = field(hash=False)
    #: The sign-off record (``role``, ``recorded_by``, ``at``, ...) of a signed lexicon; None for a draft.
    signoff: Mapping[str, Any] | None = field(default=None, hash=False)
    #: Revision 14: ingredient → its WHO ATC code (staff only), ingredient → the number of TİTCK licensed
    #: products (ranking only), class → its ATC groups, and the TİTCK list's version and sha256.
    atc: Mapping[str, str] = field(default_factory=dict, hash=False, compare=False)
    products: Mapping[str, int] = field(default_factory=dict, hash=False, compare=False)
    class_atc: Mapping[str, tuple[str, ...]] = field(default_factory=dict, hash=False, compare=False)
    titck_version: str | None = None
    titck_sha256: str | None = None
    titck_signoff: Mapping[str, Any] | None = field(default=None, hash=False, compare=False)
    #: Frequent everyday words a TİTCK name would read ("benzeri" ~ Benseri): never a TİTCK name.
    titck_stop: frozenset[str] = field(default=frozenset(), hash=False, compare=False)

    @property
    def size(self) -> int:
        return len(self.ingredients)

    @cached_property
    def _by_words(self) -> dict[str, _Name]:
        return {" ".join(n.words): n for n in reversed(self.names)}

    @cached_property
    def _by_ingredient(self) -> dict[str, tuple[_Name, ...]]:
        out: dict[str, list[_Name]] = defaultdict(list)
        for n in self.names:
            out[n.ingredient].append(n)
        return {k: tuple(v) for k, v in out.items()}

    @cached_property
    def _by_first_word(self) -> dict[str, tuple[_Name, ...]]:
        """Every name by its first folded word (the exact step reads a name from its first word)."""
        out: dict[str, list[_Name]] = defaultdict(list)
        for n in self.names:
            out[n.words[0]].append(n)
        return {k: tuple(v) for k, v in out.items()}

    @cached_property
    def _titck_sounds(self) -> dict[tuple[str, int], tuple[tuple[str, str, _Name], ...]]:
        """The one-word TİTCK names of at least :data:`TITCK_FUZZY_MIN` sound letters by (first sound,
        length): ``(folded, sound key, name)``. The fuzzy step only compares a word with the names of its
        own first sound and of a length within the edit limit."""
        out: dict[tuple[str, int], list[tuple[str, str, _Name]]] = defaultdict(list)
        for n in self.names:
            if n.titck and len(n.words) == 1 and len(n.key) >= TITCK_FUZZY_MIN:
                out[(n.key[0], len(n.key))].append((n.words[0], n.key, n))
        return {k: tuple(v) for k, v in out.items()}

    @cached_property
    def _titck_by_start(self) -> dict[str, tuple[_Name, ...]]:
        """The one-word TİTCK names by the first two letters of their sound key (the clarification's
        partial and looser spellings all keep them)."""
        out: dict[str, list[_Name]] = defaultdict(list)
        for n in self.names:
            if n.titck and len(n.words) == 1:
                out[n.key[:2]].append(n)
        return {k: tuple(v) for k, v in out.items()}

    @cached_property
    def _hand_singles(self) -> tuple[tuple[str, str, str, str], ...]:
        return tuple(
            (" ".join(n.words), n.display, n.ingredient, n.cls)
            for n in self.names
            if len(n.words) == 1 and not n.titck
        )

    def ingredient_of(self, name: str) -> str | None:
        """The active ingredient of a lexicon name (brand, alias or ingredient), or None."""
        n = self._by_words.get(fold(name).strip())
        return n.ingredient if n is not None else None

    def names_of(self, ingredient: str) -> tuple[_Name, ...]:
        """The names of an ingredient: the ingredient, its aliases and brands, hand-written first."""
        return self._by_ingredient.get(ingredient, ())

    def class_of(self, ingredient: str) -> str | None:
        names = self._by_ingredient.get(ingredient)
        return names[0].cls if names else None

    def atc_of(self, ingredient: str | None) -> str | None:
        """The WHO ATC code of an ingredient (staff only, never shown to the patient), or None."""
        return self.atc.get(ingredient) if ingredient else None

    def is_titck(self, ingredient: str) -> bool:
        """An ingredient only the TİTCK list has (not one of the hand-written lexicon)."""
        names = self._by_ingredient.get(ingredient)
        return bool(names) and all(n.titck for n in names)

    def titck_near(self, word: str) -> tuple[_Name, ...]:
        """The one-word TİTCK names whose sound key starts like ``word``'s (the clarification compares
        only these, never all of them)."""
        return self._titck_by_start.get(phonetic(word)[:2], ())


@dataclass(frozen=True)
class _Condition:
    code: str
    display: str
    words: tuple[tuple[str, ...], ...]  # each synonym, folded words
    #: Revision 14: the WHO ICD-10 categories of the condition ("E10-E14", "K21"), staff only.
    icd10: tuple[str, ...] = ()
    #: Revision 14: a vague word ("kalp", "tiroit"): the specific conditions the booth offers ("Hangisi?").
    specific: tuple[str, ...] = ()


@dataclass(frozen=True)
class ConditionLexicon:
    version: str
    status: str
    sha256: str
    conditions: tuple[_Condition, ...]
    #: The sign-off record of a signed lexicon; None for a draft.
    signoff: Mapping[str, Any] | None = field(default=None, hash=False)

    @property
    def size(self) -> int:
        return len(self.conditions)

    def code_of(self, name: str) -> str | None:
        key = fold(name).strip()
        for c in self.conditions:
            if fold(c.display) == key or any(" ".join(s) == key for s in c.words):
                return c.code
        return None

    def by_code(self, code: str | None) -> _Condition | None:
        return next((c for c in self.conditions if c.code == code), None) if code else None

    def icd10_of(self, code: str | None) -> str | None:
        """The ICD-10 categories of a condition code for staff ("E10–E14"), or None. Never shown to the
        patient."""
        c = self.by_code(code)
        return ", ".join(x.replace("-", "–") for x in c.icd10) if c is not None and c.icd10 else None


@dataclass(frozen=True)
class _Allergen:
    code: str
    display: str
    category: str
    #: The medicine lexicon's ingredient for a drug class it already reads (never matched here).
    medicine: str | None
    words: tuple[tuple[str, ...], ...]  # the name and each alias, folded words (empty when aligned)


@dataclass(frozen=True)
class AllergenLexicon:
    version: str
    status: str
    sha256: str
    categories: tuple[str, ...]
    allergens: tuple[_Allergen, ...]
    #: The sign-off record of a signed lexicon; None for a draft.
    signoff: Mapping[str, Any] | None = field(default=None, hash=False)

    @property
    def size(self) -> int:
        return len(self.allergens)

    def code_of(self, name: str) -> str | None:
        """The allergen code of a lexicon name or alias ("pamador" → tomato), or None."""
        key = fold(name).strip()
        for a in self.allergens:
            if a.medicine is None and (fold(a.display) == key or any(" ".join(w) == key for w in a.words)):
                return a.code
        return None

    def category_of(self, code: str | None) -> str | None:
        return next((a.category for a in self.allergens if a.code == code), None)


@dataclass(frozen=True)
class Lexicons:
    medicines: MedicineLexicon
    conditions: ConditionLexicon
    #: The allergen lexicon, when ``allergens_tr.yaml`` is there (drug allergies are read without it).
    allergens: AllergenLexicon | None = None

    @property
    def version(self) -> str:
        """``medicines_tr@<v>[+medicines_titck_tr@<v>]+conditions_tr@<v>[+allergens_tr@<v>]``: what an
        answer's event records (P15)."""
        out = f"medicines_tr@{self.medicines.version}"
        if self.medicines.titck_version is not None:
            out += f"+medicines_titck_tr@{self.medicines.titck_version}"
        out += f"+conditions_tr@{self.conditions.version}"
        return out + (f"+allergens_tr@{self.allergens.version}" if self.allergens is not None else "")


def _checkout_lexicon_dir() -> Path | None:
    """The lexicon folder found from where this file is installed, or None: ``content/lexicon`` of the
    checkout it sits in (tests, evals, the dev server), or ``knowledge/content/lexicon`` of the pod release
    whose ``venv`` it is installed in (``<release>/venv/lib/…/onvizit_protocols`` beside
    ``<release>/knowledge``)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        for candidate in (parent / "content" / "lexicon", parent / "knowledge" / "content" / "lexicon"):
            if candidate.is_dir():
                return candidate
    return None


def _release_lexicon_dir() -> Path:
    """Where the pod release keeps the lexicons, from the interpreter's environment (``<release>/venv``):
    a fixed place whatever the working directory, reported as missing when it is not there."""
    return Path(sys.prefix).resolve().parent / "knowledge" / "content" / "lexicon"


def default_lexicon_dir() -> Path:
    """The lexicon folder, never relative to the working directory.

    ``ONVIZIT_LEXICON_DIR`` when set; else ``content/lexicon`` beside ``ONVIZIT_PACKS_DIR`` (the image
    sets ``/app/content/packs`` and copies the lexicons beside it; onvizitctl sets both for every process
    on the pod); else the checkout's or the installed release's lexicon folder, found from this file; else
    the release folder of the running interpreter (``<release>/knowledge/content/lexicon``)."""
    explicit = os.environ.get("ONVIZIT_LEXICON_DIR", "").strip()
    if explicit:
        return Path(explicit).resolve()
    packs = os.environ.get("ONVIZIT_PACKS_DIR", "").strip()
    if packs:
        beside = Path(packs).resolve().parent / "lexicon"
        if beside.is_dir():
            return beside
    found = _checkout_lexicon_dir()
    if found is not None:
        return found
    return _release_lexicon_dir()


def _words(text: str) -> tuple[str, ...]:
    return tuple(t for t in re.split(r"[\s\-+/]+", fold(text)) if t)


def _require(cond: bool, message: str) -> None:
    if not cond:
        raise LexiconError(message)


def _header(data: Any, schema: str, path: Path) -> tuple[str, str, Mapping[str, Any] | None]:
    _require(isinstance(data, Mapping), f"{path.name}: not a mapping")
    _require(data.get("schema") == schema, f"{path.name}: schema must be {schema}")
    version = data.get("version")
    _require(isinstance(version, str) and bool(version.strip()), f"{path.name}: version is required")
    status = data.get("status")
    _require(status in _STATUSES, f"{path.name}: status must be one of {_STATUSES}")
    signoff = data.get("signoff")
    _require(
        (status == "signed") == (signoff is not None), f"{path.name}: signoff is required exactly when signed"
    )
    if signoff is not None:
        _require(isinstance(signoff, Mapping), f"{path.name}: signoff must be a mapping")
        for key in SIGNOFF_FIELDS:
            value = signoff.get(key)
            _require(
                isinstance(value, str) and bool(value.strip()), f"{path.name}: signoff.{key} is required"
            )
    _require(data.get("language") == "tr", f"{path.name}: language must be tr")
    return str(version), str(status), (dict(signoff) if signoff is not None else None)


def _medicines(path: Path) -> MedicineLexicon:
    raw = path.read_bytes()
    data = yaml.safe_load(raw)
    version, status, signoff = _header(data, _SCHEMA_MED, path)
    classes = data.get("classes")
    _require(isinstance(classes, list) and all(isinstance(c, str) for c in classes), "classes: a list")
    # Revision 14: the ATC groups of each class (``class_atc``) and each ingredient's ATC code (``atc``).
    class_atc_raw = data.get("class_atc") or {}
    _require(isinstance(class_atc_raw, Mapping), "class_atc: a mapping")
    class_atc: dict[str, tuple[str, ...]] = {}
    for cls_name, groups in class_atc_raw.items():
        _require(cls_name in classes, f"class_atc: {cls_name!r} not in classes")
        _require(
            isinstance(groups, list) and all(isinstance(g, str) and ATC_FORM.match(g) for g in groups),
            f"class_atc.{cls_name}: ATC groups",
        )
        class_atc[str(cls_name)] = tuple(groups)
    names: list[_Name] = []
    seen: dict[tuple[str, ...], str] = {}
    ingredients: list[str] = []
    atc: dict[str, str] = {}
    for i, ing in enumerate(data.get("ingredients") or []):
        _require(isinstance(ing, Mapping), f"ingredients[{i}]: a mapping")
        name, cls = ing.get("name"), ing.get("class")
        _require(isinstance(name, str) and bool(name.strip()), f"ingredients[{i}]: name")
        _require(cls in classes, f"ingredients[{i}] {name}: class {cls!r} not in classes")
        _require(name not in ingredients, f"ingredients: {name} twice")
        code = ing.get("atc")
        _require(code is None or (isinstance(code, str) and bool(ATC_FORM.match(code))), f"{name}: atc")
        if code is not None:
            atc[str(name)] = str(code)
        ingredients.append(name)
        for kind in ("aliases", "brands"):
            _require(isinstance(ing.get(kind, []), list), f"{name}: {kind} must be a list")
        # Revision 13 (sim review r12 M5): ``brand_aliases`` maps a brand to the ways patients say it
        # ("glukofen" → Glucophage): read like the brand and shown as the brand, never as the alias.
        brand_aliases = ing.get("brand_aliases", {})
        _require(isinstance(brand_aliases, Mapping), f"{name}: brand_aliases must be a mapping")
        said: list[tuple[str, str]] = []
        for brand, spoken in brand_aliases.items():
            _require(
                brand in ing.get("brands", []), f"{name}: brand_aliases names an unknown brand {brand!r}"
            )
            _require(isinstance(spoken, list), f"{name}: brand_aliases of {brand} must be a list")
            said += [(str(brand), s) for s in spoken]
        displays = [name, *ing.get("aliases", []), *ing.get("brands", [])]
        brands = set(ing.get("brands", []))
        for display, form in [*((d, d) for d in displays), *said]:
            _require(isinstance(form, str) and bool(form.strip()), f"{name}: empty name")
            words = _words(form)
            if words in seen and seen[words] != name:
                raise LexiconError(f"{form}: maps to both {seen[words]} and {name}")
            seen[words] = name
            names.append(_Name(display, name, str(cls), words, phonetic(form), brand=display in brands))
    _require(bool(ingredients), "ingredients: empty")
    hints = []
    for h in data.get("class_hints") or []:
        _require(isinstance(h, Mapping) and h.get("class") in classes, f"class_hints: {h!r}")
        hints.append(_Hint(_words(str(h.get("phrase") or "")), str(h["class"]), bool(h.get("cue", False))))
    return MedicineLexicon(
        version,
        status,
        hashlib.sha256(raw).hexdigest(),
        tuple(classes),
        tuple(names),
        tuple(hints),
        tuple(ingredients),
        signoff,
        atc=atc,
        class_atc=class_atc,
    )


_SCHEMA_TITCK = "onvizit.lexicon.medicines_titck/1"


def _yaml(raw: bytes) -> Any:
    """YAML with the C loader when there is one (the TİTCK list is large)."""
    loader = getattr(yaml, "CSafeLoader", yaml.SafeLoader)
    return yaml.load(raw, Loader=loader)  # noqa: S506 - a safe loader


def atc_class(code: str, class_atc: Mapping[str, Sequence[str]]) -> str | None:
    """The class of an ATC code: the class of the longest ATC group it starts with, or None."""
    best: tuple[int, str] | None = None
    for cls, groups in class_atc.items():
        for g in groups:
            if code.startswith(g) and (best is None or len(g) > best[0]):
                best = (len(g), cls)
    return best[1] if best else None


def _medicines_titck(path: Path, base: MedicineLexicon) -> MedicineLexicon:
    """``base`` with the brands and ingredients of the generated TİTCK list (revision 14). The hand
    lexicon stays authoritative: a TİTCK name it already reads is left out (``base`` keeps its own), a
    TİTCK ingredient is classed by its ATC code with ``class_atc``, and every TİTCK name is read only by
    the stricter rules of :func:`_medicine_anchors` (``titck``)."""
    raw = path.read_bytes()
    data = _yaml(raw)
    version, _status, signoff = _header(data, _SCHEMA_TITCK, path)
    names = list(base.names)
    ingredients = list(base.ingredients)
    atc = dict(base.atc)
    products: dict[str, int] = {}
    seen: dict[tuple[str, ...], str] = {n.words: n.ingredient for n in base.names}
    seen.update({h.words: "(class word)" for h in base.hints})

    def add(ingredient: str, cls: str, forms: Iterable[Any], brand: bool) -> None:
        for form in forms:
            _require(isinstance(form, str) and bool(form.strip()), f"{path.name}: {ingredient}: empty name")
            words = _words(form)
            if words in seen:
                continue  # the hand lexicon (or an earlier TİTCK entry) reads it already
            seen[words] = ingredient
            names.append(_Name(form, ingredient, cls, words, phonetic(form), titck=True, brand=brand))

    for i, e in enumerate(data.get("extends") or []):
        _require(isinstance(e, Mapping), f"{path.name}: extends[{i}]: a mapping")
        ing = e.get("ingredient")
        _require(ing in base.ingredients, f"{path.name}: extends {ing!r}: not in medicines_tr")
        _require(isinstance(e.get("brands", []), list), f"{path.name}: {ing}: brands must be a list")
        cls = base.class_of(str(ing)) or ""
        products[str(ing)] = int(e.get("products") or 0)
        add(str(ing), cls, e.get("brands") or [], brand=True)
    for i, e in enumerate(data.get("ingredients") or []):
        _require(isinstance(e, Mapping), f"{path.name}: ingredients[{i}]: a mapping")
        name, cls, code = e.get("name"), e.get("class"), e.get("atc")
        _require(isinstance(name, str) and bool(name.strip()), f"{path.name}: ingredients[{i}]: name")
        _require(name not in ingredients, f"{path.name}: ingredient {name} twice")
        _require(isinstance(code, str) and bool(ATC_FORM.match(code)), f"{path.name}: {name}: atc")
        _require(cls in base.classes, f"{path.name}: {name}: class {cls!r} not in classes")
        _require(
            atc_class(str(code), base.class_atc) == cls,
            f"{path.name}: {name}: class {cls} is not that of {code}",
        )
        for kind in ("aliases", "brands"):
            _require(isinstance(e.get(kind, []), list), f"{path.name}: {name}: {kind} must be a list")
        before = len(names)
        add(str(name), str(cls), [name, *(e.get("aliases") or [])], brand=False)
        add(str(name), str(cls), e.get("brands") or [], brand=True)
        if len(names) == before:
            continue  # every name of it is read already: nothing to add
        ingredients.append(str(name))
        atc[str(name)] = str(code)
        products[str(name)] = int(e.get("products") or 0)
    return replace(
        base,
        names=tuple(names),
        ingredients=tuple(ingredients),
        atc=atc,
        products=products,
        titck_stop=frozenset(fold(str(w)) for w in (data.get("not_names") or [])),
        titck_version=version,
        titck_sha256=hashlib.sha256(raw).hexdigest(),
        titck_signoff=signoff,
    )


def _conditions(path: Path) -> ConditionLexicon:
    raw = path.read_bytes()
    data = yaml.safe_load(raw)
    version, status, signoff = _header(data, _SCHEMA_COND, path)
    out: list[_Condition] = []
    codes: set[str] = set()
    for i, c in enumerate(data.get("conditions") or []):
        _require(isinstance(c, Mapping), f"conditions[{i}]: a mapping")
        code, name, syn = c.get("code"), c.get("name"), c.get("synonyms")
        _require(isinstance(code, str) and bool(code), f"conditions[{i}]: code")
        _require(code not in codes, f"conditions: {code} twice")
        _require(isinstance(name, str) and bool(name.strip()), f"{code}: name")
        _require(isinstance(syn, list) and bool(syn), f"{code}: synonyms")
        codes.add(code)
        words = tuple(dict.fromkeys(_words(str(s)) for s in [name, *syn] if str(s).strip()))
        # Revision 14: ICD-10 categories (staff only) and, for a vague word, its specific conditions.
        icd = c.get("icd10", [])
        _require(
            isinstance(icd, list) and all(isinstance(x, str) and _ICD_FORM.match(x) for x in icd),
            f"{code}: icd10 must be a list of ICD-10 categories or ranges",
        )
        specific = c.get("specific", [])
        _require(
            isinstance(specific, list) and all(isinstance(x, str) for x in specific), f"{code}: specific"
        )
        out.append(_Condition(code, name, words, tuple(icd), tuple(specific)))
    _require(bool(out), "conditions: empty")
    known = {c.code for c in out}
    for c in out:
        _require(
            set(c.specific) <= known - {c.code}
            and not any(by.specific for by in out if by.code in c.specific),
            f"{c.code}: specific names an unknown or a vague condition",
        )
    return ConditionLexicon(version, status, hashlib.sha256(raw).hexdigest(), tuple(out), signoff)


#: An ICD-10 category ("E11") or a range of categories ("E10-E14").
_ICD_FORM = re.compile(r"^[A-TV-Z]\d{2}(?:-[A-TV-Z]\d{2})?$")

_ALLERGEN_KEYS = frozenset({"code", "name", "category", "aliases", "medicine"})


def _allergens(path: Path, medicines: MedicineLexicon) -> AllergenLexicon:
    raw = path.read_bytes()
    data = yaml.safe_load(raw)
    version, status, signoff = _header(data, _SCHEMA_ALL, path)
    categories = data.get("categories")
    _require(
        isinstance(categories, list) and bool(categories) and set(categories) <= set(ALLERGEN_CATEGORIES),
        f"categories: a list of {ALLERGEN_CATEGORIES}",
    )
    # What the medicine lexicon already reads (names and class phrases): never an allergen alias too.
    medicine_words = {n.words for n in medicines.names} | {h.words for h in medicines.hints}
    out: list[_Allergen] = []
    seen: dict[tuple[str, ...], str] = {}
    for i, a in enumerate(data.get("allergens") or []):
        _require(isinstance(a, Mapping), f"allergens[{i}]: a mapping")
        # An unquoted name with a comma in a flow mapping ("Kozmetik (krem, makyaj)") splits into a
        # cut name and a stray key: refused, never loaded half.
        _require(set(a) <= _ALLERGEN_KEYS, f"allergens[{i}]: unknown key (quote a name with a comma)")
        code, name, cat = a.get("code"), a.get("name"), a.get("category")
        _require(isinstance(code, str) and bool(code), f"allergens[{i}]: code")
        _require(all(x.code != code for x in out), f"allergens: {code} twice")
        _require(isinstance(name, str) and bool(name.strip()), f"{code}: name")
        _require(cat in categories, f"{code}: category {cat!r} not in categories")
        aliases = a.get("aliases", [])
        _require(isinstance(aliases, list), f"{code}: aliases must be a list")
        medicine = a.get("medicine")
        if medicine is not None:
            _require(cat == "drug_class" and not aliases, f"{code}: an aligned drug class has no aliases")
            _require(medicine in medicines.ingredients, f"{code}: medicine {medicine!r} not in medicines_tr")
            out.append(_Allergen(code, name, str(cat), str(medicine), ()))
            continue
        words: list[tuple[str, ...]] = []
        for alias in [name, *aliases]:
            _require(isinstance(alias, str) and bool(alias.strip()), f"{code}: empty alias")
            w = _words(re.sub(r"[(),]", " ", alias))
            if w in words:
                continue
            _require(w not in medicine_words, f"{alias}: the medicine lexicon already reads it")
            if w in seen and seen[w] != code:
                raise LexiconError(f"{alias}: maps to both {seen[w]} and {code}")
            seen[w] = code
            words.append(w)
        out.append(_Allergen(code, name, str(cat), None, tuple(words)))
    _require(bool(out), "allergens: empty")
    return AllergenLexicon(
        version, status, hashlib.sha256(raw).hexdigest(), tuple(categories), tuple(out), signoff
    )


@lru_cache(maxsize=8)
def _load(directory: str) -> Lexicons:
    root = Path(directory)
    medicines = _medicines(root / "medicines_tr.yaml")
    titck = root / "medicines_titck_tr.yaml"
    if titck.is_file():  # revision 14: the generated TİTCK list, when it is there
        medicines = _medicines_titck(titck, medicines)
    allergens = root / "allergens_tr.yaml"
    return Lexicons(
        medicines,
        _conditions(root / "conditions_tr.yaml"),
        _allergens(allergens, medicines) if allergens.is_file() else None,
    )


def load_lexicons(directory: str | Path | None = None) -> Lexicons:
    """The lexicons of ``directory`` (default :func:`default_lexicon_dir`; the allergen lexicon only
    when its file is there), validated, cached."""
    return _load(str(Path(directory) if directory is not None else default_lexicon_dir()))


# --------------------------------------------------------------------------- tokens


_WORD = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+(?:['’`][^\W\d_]+)?")
_BREAK = re.compile(r"[,;.!?\n]")


@dataclass(frozen=True)
class _Tok:
    start: int
    end: int
    key: str  # folded, apostrophe ending dropped ("Glifor'u" → "glifor")
    brk: bool  # a clause break (punctuation, "ama") right before it


def _tokens(text: str) -> list[_Tok]:
    out: list[_Tok] = []
    prev = 0
    for m in _WORD.finditer(text):
        word = re.split(r"['’`]", m.group())[0]
        key = fold(word)
        brk = bool(_BREAK.search(text[prev : m.start()])) or key in {"ama", "fakat", "ancak"}
        out.append(_Tok(m.start(), m.end(), key, brk or not out))
        prev = m.end()
    return out


# Turkish endings after a name ("metformini", "aspirinim", "Lantus'u" is split by the apostrophe).
_SUFFIXES = tuple(
    sorted(
        set(
            "i u a e yi yu ya ye de da te ta den dan ten tan le la yle yla im um imi umu imin umun ler "
            "lar leri lari in un nin nun si su ini unu ine una im imde umda ina ine lik luk li lu"
            " dir dur tir tur".split()
        ),
        key=len,
        reverse=True,
    )
)


def _with_suffix(word: str, known: str) -> bool:
    """``word`` is ``known`` or ``known`` plus a Turkish ending ("aspirini", "tansiyonum")."""
    if word == known:
        return True
    if len(known) < 4 or not word.startswith(known):
        return False
    rest = word[len(known) :]
    return rest in _SUFFIXES or (len(rest) <= 5 and rest[:1] in "iuae" and rest.isalpha())


def _stems(word: str) -> list[str]:
    """``word`` and ``word`` without one Turkish ending (each at least 4 letters)."""
    out = [word]
    for s in _SUFFIXES:
        if word.endswith(s) and len(word) - len(s) >= 4:
            out.append(word[: -len(s)])
    return out


# --------------------------------------------------------------------------- numbers, doses, frequency

_ONES = {
    "sifir": 0,
    "bir": 1,
    "bi": 1,
    "iki": 2,
    "uc": 3,
    "dort": 4,
    "bes": 5,
    "alti": 6,
    "yedi": 7,
    "sekiz": 8,
    "dokuz": 9,
}
_TENS = {
    "on": 10,
    "yirmi": 20,
    "otuz": 30,
    "kirk": 40,
    "elli": 50,
    "altmis": 60,
    "yetmis": 70,
    "seksen": 80,
    "doksan": 90,
}
_FRACTIONS = {"yarim": 0.5, "ceyrek": 0.25}
_DISTRIBUTIVE = {"birer": 1, "ikiser": 2, "ucer": 3, "dorder": 4, "beser": 5, "altiser": 6}


def _num(v: float) -> int | float:
    return int(v) if float(v).is_integer() else round(v, 3)


def _number(keys: Sequence[str], i: int) -> tuple[float, int] | None:
    """(value, next index) of the number at ``keys[i]``: digits ("1000", "0,5", "1.000"), Turkish
    words ("bin", "iki yüz elli", "bir buçuk", "yarım"), or None. "bi de"/"bir de" is no number."""
    k = keys[i]
    if re.fullmatch(r"\d+(?:[.,]\d+)?", k):
        if re.fullmatch(r"\d{1,3}\.\d{3}", k):
            value = float(k.replace(".", ""))  # "1.000 mg": thousands
        else:
            value = float(k.replace(",", "."))
        j = i + 1
    elif k in _FRACTIONS:
        return _FRACTIONS[k], i + 1
    elif k in _DISTRIBUTIVE:
        return float(_DISTRIBUTIVE[k]), i + 1
    else:
        if k in {"bir", "bi"} and i + 1 < len(keys) and keys[i + 1] in {"de", "da"}:
            return None
        total, cur, j = 0.0, 0.0, i
        while j < len(keys):
            w = keys[j]
            if w in _ONES:
                if w in {"bir", "bi"} and j + 1 < len(keys) and keys[j + 1] in {"de", "da"}:
                    break
                cur += _ONES[w]
            elif w in _TENS:
                cur += _TENS[w]
            elif w == "yuz":
                cur = (cur or 1) * 100
            elif w == "bin":
                total += (cur or 1) * 1000
                cur = 0
            else:
                break
            j += 1
        if j == i:
            return None
        value = total + cur
    if j < len(keys) and keys[j] == "bucuk":
        return value + 0.5, j + 1
    return value, j


_UNIT_WORDS: dict[str, str] = {}
for _code, _ws in (
    ("mg", "mg mgr miligram milligram miligramlik mglik"),
    ("mcg", "mcg mikrogram ug µg"),
    ("g", "g gr gram"),
    ("ml", "ml cc mililitre mililitrelik"),
    ("unit", "unite iu u birim unitesi uniteyi"),
    ("tablet", "tablet tb tab hap tane adet draje"),
    ("capsule", "kapsul"),
    ("drop", "damla"),
    ("puff", "puf puff fis sikim"),
):
    for _w in _ws.split():
        _UNIT_WORDS[_w] = _code
_UNIT_STEMS = (
    ("miligram", "mg"),
    ("milligram", "mg"),
    ("mikrogram", "mcg"),
    ("mililitre", "ml"),
    ("unite", "unit"),
    ("tablet", "tablet"),
    ("kapsul", "capsule"),
    ("damla", "drop"),
    ("hap", "tablet"),
    ("tane", "tablet"),
)


def _unit(word: str) -> str | None:
    if word in _UNIT_WORDS:
        return _UNIT_WORDS[word]
    for stem, code in _UNIT_STEMS:
        if word.startswith(stem):
            return code
    return None


_TIMES_WORDS = {"kez", "defa", "kere", "sefer", "kerre", "kes"}
_WHEN = (
    ("sabah", "morning"),
    ("ogle", "noon"),
    ("aksam", "evening"),
    ("gece", "bedtime"),
    ("yatarken", "bedtime"),
    ("yatmadan", "bedtime"),
)
_NOW_AND_THEN = frozenset({"arada", "arasira", "bazen", "nadiren"})
_AS_NEEDED = ("gerektig", "gerekince", "ihtiyac", "agriyinca", "agridiginda", "agridikca", "lazim olunca")


def _frequency(keys: Sequence[str], idx: Sequence[int], used: set[int]) -> dict[str, Any] | None:
    """The frequency the words state ("günde 2", "sabah akşam", "aç karnına", "gerektiğinde")."""
    times: int | None = None
    per: str | None = None
    when: list[str] = []
    food: str | None = None
    as_needed = every_other = False
    pos = list(idx)
    for n, i in enumerate(pos):
        k = keys[i]
        nxt = keys[pos[n + 1]] if n + 1 < len(pos) else ""
        if k in {"gunde", "haftada", "ayda", "gunluk"}:
            per = {"gunde": "day", "gunluk": "day", "haftada": "week", "ayda": "month"}[k]
            used.add(i)
            if n + 1 < len(pos):
                got = _number(keys, pos[n + 1])
                if got is not None and float(got[0]).is_integer():
                    times = int(got[0])
                    used.update(range(pos[n + 1], got[1]))
        elif k == "her" and nxt.startswith("gun"):
            per = per or "day"
            used.update({i, pos[n + 1]})
        elif k == "hergun":  # written as one word (sim review r6, R6-M6: "neredeyse hergun")
            per = per or "day"
            used.add(i)
        elif k.startswith("gunasir") or (k == "gun" and nxt.startswith("asir")):
            every_other = True
            used.add(i)
        elif k in _TIMES_WORDS and n > 0:
            got = _number(keys, pos[n - 1])
            if got is not None and float(got[0]).is_integer() and times is None:
                times = int(got[0])
                used.update({pos[n - 1], i})
        elif k == "x" and 0 < n < len(pos) - 1:
            # "2x1": twice a day, one each (the "1" is left for the dose)
            got = _number(keys, pos[n - 1])
            if got is not None and times is None:
                times, per = int(got[0]), per or "day"
                used.update({pos[n - 1], i})
        elif k in {"ac", "tok"} and nxt.startswith("karn"):
            food = "fasting" if k == "ac" else "with_food"
            used.update({i, pos[n + 1]})
        elif k.startswith("yemek") and nxt in {"once", "sonra"}:
            food = "before_meal" if nxt == "once" else "after_meal"
            used.update({i, pos[n + 1]})
        elif k.startswith("yemekle"):
            food = "with_food"
            used.add(i)
        elif k in {"ara", "arada"} and nxt in {"sira", "bir"} and not (n > 0 and keys[pos[n - 1]] == "bu"):
            # C-SIM verify-5 finding 15: "ara sıra" is one frequency word, both words used (never
            # "(ara; sıra)"); in "arada bir tane" the "bir" stays free for the dose; "bu arada": by the way.
            as_needed = True
            used.update({i, pos[n + 1]} if nxt == "sira" else {i})
        elif k.startswith(_AS_NEEDED):
            as_needed = True
            used.add(i)
        elif k in _NOW_AND_THEN and not (k == "arada" and n > 0 and keys[pos[n - 1]] == "bu"):
            # "ağrı kesici içiyom arada", "bazen parol" (sim review r6, R6-M4); not "bu arada" (by the way)
            as_needed = True
            used.add(i)
        else:
            for stem, code in _WHEN:
                # Sim review r17 C1: "geçen hafta" (last week), "geçerken" fold to a "gece" start.
                if k.startswith(stem) and not (stem == "gece" and k.startswith(("gecen", "gecer"))):
                    if code not in when:
                        when.append(code)
                    used.add(i)
                    break
    if times is None and len(when) >= 2:
        times, per = len(when), per or "day"
    if not (times or per or when or food or as_needed or every_other):
        return None
    return {
        "times": times,
        "per": per,
        "when": when,
        "food": food,
        "as_needed": as_needed,
        "every_other_day": every_other,
    }


def _dose(keys: Sequence[str], idx: Sequence[int], used: set[int]) -> tuple[int | float | None, str | None]:
    pos = [i for i in idx if i not in used]
    for i in pos:
        got = _number(keys, i)
        if got is None:
            continue
        value, j = got
        unit = _unit(keys[j]) if j < len(keys) and j in pos else None
        if unit is None and j < len(keys) and keys[j] in _TIMES_WORDS:
            continue
        if unit is None and j < len(keys) and _TIME_UNIT.match(keys[j]):
            used.update(range(i, j + 1))  # sim review r18 m2: "2 gündür" says how long, never a dose
            continue
        used.update(range(i, j + (1 if unit else 0)))
        return _num(value), unit
    return None, None


# --------------------------------------------------------------------------- entries


@dataclass(frozen=True)
class Entry:
    """One medicine or condition the patient named (or tried to)."""

    said: str
    name: str | None
    ingredient: str | None = None
    code: str | None = None
    dose: int | float | None = None
    unit: str | None = None
    frequency: dict[str, Any] | None = None
    match: Match = "unknown"
    score: float = 0.0
    status: Status = "unknown"
    # fuzzy | ambiguous | stt | class_only | no_name | not_in_lexicon | relative | icd | icd_unmapped
    # | model | unverified | vague (revision 14: a condition word the booth asks "Hangisi?" about)
    reason: str | None = None
    drug_class: str | None = None
    suggestions: tuple[str, ...] = ()
    start: int = 0
    end: int = 0
    heard: str = ""  # the words of the name itself ("metformil", "tansiyon hapı")
    tokens: tuple[str, ...] = field(default=(), repr=False)
    icd: str | None = None  # an ICD-10 code the patient typed or said ("E11"), conditions only
    #: Allergy list only: the allergen category (``food``, ``environment``, ``contact``, ``drug_class``,
    #: ``other``); a drug read by the medicine lexicon is ``drug_class``.
    category: str | None = None
    #: Allergy list only: the lexicon name with the patient's own word when it differs ("Domates
    #: (pamador)"), what the booth, the panel and staff show.
    display: str | None = None
    #: Sim review r14 M8: the patient hedged the name ("belok galiba", "sanırım Beloc"): kept as said,
    #: flagged for staff (never stripped into a certain entry).
    uncertain: bool = False

    def as_dict(self) -> dict[str, Any]:
        extra = {"uncertain": True} if self.uncertain else {}
        return extra | {
            "said": self.said,
            "heard": self.heard,
            "name": self.name,
            "ingredient": self.ingredient,
            "code": self.code,
            "dose": self.dose,
            "unit": self.unit,
            "frequency": self.frequency,
            "match": self.match,
            "score": round(self.score, 3),
            "status": self.status,
            "reason": self.reason,
            "drug_class": self.drug_class,
            "suggestions": list(self.suggestions),
            "start": self.start,
            "end": self.end,
            "icd": self.icd,
            "category": self.category,
            "display": self.display,
        }


@dataclass
class _Anchor:
    i: int  # first token
    j: int  # end token (exclusive)
    name: str | None
    ingredient: str | None
    cls: str | None
    match: Match
    score: float
    reason: str | None = None
    suggestions: tuple[str, ...] = ()
    code: str | None = None
    icd: str | None = None
    category: str | None = None


# Words never taken for a name (folded word starts): verbs, fillers, medicine words, frequency words.
_NOT_NAME = tuple(
    (
        "kullan icer iciy icme icti alir aliy almak aldi ilac hap tablet kapsul doktor recete sabah "
        "aksam ogle gece gunde haftada bazen bilmiy bilmem hatirla hasta igne kesici simdi suan yemek "
        "karni karin surekli devaml duzenli baska sadece galiba sanirim herhalde tane kutu uzer yaziyor "
        "yazar adini ismini isim biliyor unuttum aklim mide tansiyon seker kalp agri bunlar onlar hepsi "
        "ayrica olarak yani evet hayir miligram gram unite damla sprey surup krem gerek ihtiyac yatar "
        "yatma karn gunasir kez defa kere"
    ).split()
)


@lru_cache(maxsize=1)
def _common_words() -> frozenset[str]:
    """Ordinary Turkish words of the booth's own wording (never a drug name)."""
    text = resources.files("onvizit_protocols").joinpath("normalise_tr_lexicon.txt").read_text("utf-8")
    return frozenset(fold(w) for w in text.split())


_SHORT_STOP = frozenset(
    "ve ile de da bi bir bu su o ben benim bende icin gibi kadar her hem ya ki mi mu ne var yok"
    " cok az biraz bazen once sonra gun gunde hafta ay yil kez defa kere sey seyi seyler".split()
)


#: Sim review r18 m2: a time unit after a number ("2 gündür", "3 haftadır", "bir aydır"), folded.
_TIME_UNIT = re.compile(
    r"^(?:gun|hafta|ay|yil|sene|saat|dakika)(?:dur|dir|tir|tur|dan|den|tan|ten|luk|lik)?$"
)


def _candidate(key: str) -> bool:
    """Could ``key`` be a name the lexicon does not spell the same way?"""
    if len(key) < 4 or key.isdigit() or key in _SHORT_STOP or _unit(key) is not None:
        return False
    if key in _ONES or key in _TENS or key in {"yuz", "bin", "bucuk", "yarim", "ceyrek"}:
        return False
    if key.startswith(_NOT_NAME) or KIN.match(key) or key in _FUZZY_STOP:
        return False
    return key not in _common_words()


# Everyday words that sit within the edit limit of a lexicon name ("demirci" ~ demir, "kayseri" ~
# kanser, "fıstık" ~ fıtık, "merhem" ~ verem): never read as a name, nor offered as one.
_FUZZY_STOP = frozenset(
    (
        "bahce bahcede bahceden bahceye bahcem demirci demirciler kayseri merhem merhemi fistik fistigi "
        "fistiga kalemlik kalorifer parmak "
        "parmagim paragraf parazit parapet parasut metotlar metodik lavanta lavabo leblebi levrek lahana "
        "lokanta lokum losyon melisa menekse mercan mermer asistan aspirator metropol paranoya "
        "parlamento televizyon telefon bilgisayar otobus minibus merdiven asansor"
    ).split()
)


def _limit(n: int) -> int:
    return 0 if n <= 4 else 1 if n <= 6 else 2


def _voiced_alike(key: str) -> str:
    """Sim review r13 M5: a phonetic key with "z" read as "s" ("majesik" and "majezik", the same name to
    the ear and to speech-to-text). Only a whole-key equality: the edit distance of other pairs is
    measured on the keys as they are, so no other word comes closer to a name."""
    return key.replace("z", "s")


def _score(word: str, name: str) -> float:
    """1 for the same folded word, 0.95 for the same sound, else 1 - distance/length; 0 past the
    per-length limit."""
    if word == name:
        return 1.0
    a, b = phonetic(word), phonetic(name)
    if a == b or _voiced_alike(a) == _voiced_alike(b):
        return 0.95
    limit = _limit(len(b))
    if abs(len(a) - len(b)) > limit:  # revision 14: checked before the distance (the same result, faster)
        return 0.0
    d = edit_distance(a, b)
    if d > limit:
        return 0.0
    return 1.0 - d / max(len(a), len(b))


def _fuzzy(
    key: str, names: Iterable[tuple[str, str, str | None, str | None]]
) -> tuple[float, list[tuple[str, str, str | None, str | None]]]:
    """Best score of ``key`` (and its stems) over ``names`` ``(folded, display, ingredient, code)``,
    and every name within 0.02 of it."""
    best = 0.0
    hits: list[tuple[float, tuple[str, str, str | None, str | None]]] = []
    stems = _stems(key)
    for n in names:
        s = max(_score(w, n[0]) for w in stems)
        if s >= MIN_SCORE:
            hits.append((s, n))
            best = max(best, s)
    close = [n for s, n in sorted(hits, key=lambda h: (-h[0], h[1][1])) if s >= best - 0.02]
    return best, close


#: The second, suggestion-only lane: a word and a name of at least this many letters (phonetic key)
#: that start with the same :data:`NEAR_START` letters may be further apart than the edit limit.
NEAR_MIN_LEN = 8
NEAR_START = 5
#: Its score: always below :data:`OK_SCORE` (the patient picks the name, it is never taken).
NEAR_SCORE = 0.75


def _common_start(a: str, b: str) -> int:
    n = 0
    for x, y in zip(a, b, strict=False):
        if x != y:
            break
        n += 1
    return n


def near_start_distance(word: str, name: str) -> int | None:
    """The edit distance of a long word to a long name that starts the same way ("metoklioprit" and
    "metoklopramid": 3 with final devoicing, the same first 6 letters), or None when the pair is not
    that close: both at least :data:`NEAR_MIN_LEN` letters, the first :data:`NEAR_START` the same, the
    lengths at most 3 apart and at most 40% of the name's letters different."""
    a, b = phonetic(word), phonetic(name)
    if len(a) < NEAR_MIN_LEN or len(b) < NEAR_MIN_LEN or abs(len(a) - len(b)) > 3:
        return None
    if _common_start(a, b) < NEAR_START:
        return None
    d = edit_distance(a, b)
    return d if d <= int(0.4 * len(b)) else None


def _near_start(
    key: str, names: Iterable[tuple[str, str, str | None, str | None]]
) -> tuple[float, list[tuple[str, str, str | None, str | None]]]:
    """Names a long misspelled word may be (``near_start_distance``), closest first: a suggestion with
    score :data:`NEAR_SCORE` (always ``check``), never a silent correction."""
    if key in _FUZZY_STOP:
        return 0.0, []
    hits: list[tuple[int, tuple[str, str, str | None, str | None]]] = []
    stems = _stems(key)
    for n in names:
        d = min((near_start_distance(w, n[0]) for w in stems), key=lambda x: 99 if x is None else x)
        if d is not None:
            hits.append((d, n))
    if not hits:
        return 0.0, []
    best = min(d for d, _ in hits)
    return NEAR_SCORE, [n for d, n in sorted(hits, key=lambda h: (h[0], h[1][1])) if d <= best + 1]


#: Sim review r14 m7: a truncated name ("glif", "glifo" for Glifor) has at least this many letters and
#: lacks at most :data:`PREFIX_MAX_CUT` of the name's; its score is a check, never ``ok``.
PREFIX_MIN = 4
PREFIX_MAX_CUT = 3
PREFIX_SCORE = 0.8


def _prefix(
    key: str, names: Iterable[tuple[str, str, str | None, str | None]], lex: MedicineLexicon
) -> tuple[float, list[tuple[str, str, str | None, str | None]]]:
    """Sim review r14 m7: the one hand-lexicon name ``key`` starts, cut short by at most
    :data:`PREFIX_MAX_CUT` letters ("glif" → Glifor), only when that name is the only one it may be: one
    ingredient among the hand names and no one-word TİTCK name of another ingredient that starts with
    it too. A check (:data:`PREFIX_SCORE`): the patient confirms it, never a silent correction."""
    if len(key) < PREFIX_MIN or key in _FUZZY_STOP:
        return 0.0, []
    hits = [n for n in names if n[0].startswith(key) and 0 < len(n[0]) - len(key) <= PREFIX_MAX_CUT]
    ingredients = {n[2] for n in hits}
    if len(ingredients) != 1:
        return 0.0, []
    for n in lex.titck_near(key):
        if len(n.words) == 1 and n.words[0].startswith(key) and n.ingredient not in ingredients:
            return 0.0, []
    return PREFIX_SCORE, sorted(hits, key=lambda n: n[1])[:1]


# Sim review r17 M3: a dialect or typed form ("bilmiyrum", "bilmeyrum", "hatırlamıyrum") too.
_DONT_KNOW_NAME = re.compile(
    r"\b(?:adini|adi|ismini|ismi|isim)\b(?:\s+\w+){0,2}?\s+"
    r"(?:bilm[iey]+y\w*|bilmem|hatirlam[iey]+y\w*|hatirlamam|aklimda\s+degil|unuttum"
    # C-SIM verify-5 finding 15: the participle too ("adını bilmediğim(iz) bir ilaç", "hatırlamadığım").
    r"|bilmedi(?:g|k)\w*|hatirlamadi\w*|unuttug\w*)"
    # ... and without "adını": "bilmediğim 20 mg bir ilaç", "unuttuğum 1 ilaç".
    r"|\b(?:bilmedi(?:g|k)\w*|hatirlamadi\w*|unuttug\w*)(?:\s+\w+){0,3}?\s+(?:ilac|hap)\w*"
)


#: C-SIM verify-5 finding 15: a word saying the name is not known, as a verb or a participle ("bilmiyorum",
#: "adını bilmediğim bir antibiyotik", "hatırlamadığım"): never a medicine said with a dose.
_DONT_KNOW_WORD = re.compile(
    r"^(?:bilm[iey]+y\w*|bilmedi(?:g|k)\w*|bilmem\w*|hatirlam[iey]+y\w*|hatirlamadi\w*|hatirlamam\w*"
    r"|unuttu(?:m|k|n|nuz|g\w*)?)$"
)


#: Sim review r23 m4: the words of a clause that says only that the name is not known.
_DONT_KNOW_ONLY = re.compile(
    r"^(?:adini|adi|adlarini|ismini|ismi|isim|isimlerini|bilm\w*|hatirlam\w*|aklimda|degil|unuttum"
    r"|ama|fakat|ancak|hic|tam|simdi|onun|onlarin|bunun|bunlarin|valla)$"
)

_LEAD = frozenset("ama fakat ancak ve bir bi de da ayrica".split())


def _lead(keys: Sequence[str], c0: int, c1: int) -> int:
    """The first word of a clause after its joining words ("ama", "bir de")."""
    while c0 < c1 - 1 and keys[c0] in _LEAD:
        c0 += 1
    return c0


def _clauses(toks: Sequence[_Tok]) -> list[tuple[int, int]]:
    out, start = [], 0
    for n, t in enumerate(toks):
        if t.brk and n > start:
            out.append((start, n))
            start = n
    if toks:
        out.append((start, len(toks)))
    return out


def _entries_from(text: str, toks: Sequence[_Tok], anchors: list[_Anchor], with_dose: bool) -> list[Entry]:
    keys = [t.key for t in toks]
    clauses = _clauses(toks)

    def clause_of(i: int) -> tuple[int, int]:
        return next(c for c in clauses if c[0] <= i < c[1])

    anchors.sort(key=lambda a: a.i)
    used: set[int] = {k for a in anchors for k in range(a.i, a.j)}
    out: list[Entry] = []
    taken: set[int] = set()
    for n, a in enumerate(anchors):
        c0, c1 = clause_of(a.i)
        nxt = anchors[n + 1].i if n + 1 < len(anchors) else len(toks)
        after = [k for k in range(a.j, min(nxt, c1)) if k not in used]
        prev_end = anchors[n - 1].j if n else 0
        before = [k for k in range(max(prev_end, c0), a.i) if k not in used and k not in taken]
        dose: int | float | None = None
        unit: str | None = None
        freq = None
        span = set(range(a.i, a.j))
        if with_dose:
            mark: set[int] = set()
            freq = _frequency(keys, before + after, mark)
            dose, unit = _dose(keys, after, mark)
            if dose is None:
                dose, unit = _dose(keys, before, mark)
            span |= mark
            taken |= mark
        lo, hi = min(span), max(span)
        start, end = toks[lo].start, toks[hi].end
        if a.reason in ("relative", "icd", "icd_unmapped", "vague"):
            status: Status = "check"
        elif a.match == "exact" or (a.match == "fuzzy" and a.score >= OK_SCORE and a.reason is None):
            status = "ok"
        elif a.match == "fuzzy":
            status = "check"
        else:
            status = "unknown"
        out.append(
            Entry(
                said=text[start:end],
                heard=text[toks[a.i].start : toks[a.j - 1].end],
                name=a.name,
                ingredient=a.ingredient,
                code=a.code,
                dose=dose,
                unit=unit,
                frequency=freq,
                match=a.match,
                score=a.score,
                status=status,
                reason=a.reason,
                drug_class=a.cls,
                suggestions=a.suggestions,
                start=start,
                end=end,
                tokens=tuple(keys[k] for k in sorted(span)),
                icd=a.icd,
                category=a.category,
            )
        )
    return _merge(out)


def _merge(entries: list[Entry]) -> list[Entry]:
    """One entry per ingredient (condition): "Glifor yani metformin 1000" is one medicine."""
    out: list[Entry] = []
    for e in entries:
        key = e.ingredient or e.code
        same = next((k for k, o in enumerate(out) if key and (o.ingredient or o.code) == key), None)
        if same is None:
            out.append(e)
            continue
        o = out[same]
        better = e if o.status != "ok" and e.status == "ok" else o
        # One allergen named by two of its words ("omo ve ariel"): both words stay with it, so the
        # entry reads "Çamaşır deterjanı (omo, ariel)", never one of them dropped.
        heard = better.heard
        if o.code and o.category and o.heard and e.heard and fold(o.heard) != fold(e.heard):
            heard = f"{o.heard}, {e.heard}"
        out[same] = replace(
            better,
            heard=heard,
            dose=o.dose if o.dose is not None else e.dose,
            unit=o.unit if o.dose is not None else e.unit,
            frequency=o.frequency or e.frequency,
            said=f"{o.said} {e.said}".strip() if o.end < e.start else o.said,
            start=min(o.start, e.start),
            end=max(o.end, e.end),
            tokens=o.tokens + e.tokens,
            icd=o.icd or e.icd,
        )
    return out


def parse_medicines(text: str, lexicon: Lexicons | None = None) -> list[Entry]:
    """The medicines (or drug allergies) of ``text``, in the order said. See the module docstring."""
    lex = (lexicon or load_lexicons()).medicines
    toks = _tokens(text)
    keys = [t.key for t in toks]
    anchors = _nameless_with_its_words(keys, _medicine_anchors(toks, keys, lex, set()))
    kept = _not_denied_after(keys, toks, _not_someone_elses(keys, toks, anchors))
    kept = [a for a in kept if not _name_denied(keys, a.j)]
    return _hedged(toks, _entries_from(text, toks, kept, with_dose=True))


_NAMELESS_LEAD = frozenset({"adini", "adi", "ismini", "ismi", "bir", "bi"})


def _nameless_with_its_words(keys: Sequence[str], anchors: list[_Anchor]) -> list[_Anchor]:
    """C-SIM verify-5 finding 15: a nameless entry ("antibiyotik") takes the words before it that say its
    name is not known ("adını bilmediğim bir antibiyotik"), so they are never the words of the medicine
    said before it ("Coraspin (ve adını bilmediğim bir)")."""
    starts = sorted(a.i for a in anchors)
    out = []
    for a in anchors:
        k, said = a.i, False
        floor = max((s for s in starts if s < a.i), default=-1)
        while k - 1 > floor and (keys[k - 1] in _NAMELESS_LEAD or _DONT_KNOW_WORD.match(keys[k - 1])):
            k -= 1
            said = said or bool(_DONT_KNOW_WORD.match(keys[k]))
        out.append(replace(a, i=k) if a.name is None and said else a)
    return out


#: Sim review r18 C2: "<name> değil (o başka)" denies that name: "değil" and its spoken and Azerbaijani
#: forms (folded), said right after it ("de/da" between: "coraspin de değil").
_NOT_THIS = re.compile(r"^(?:degil|deyil|degel)(?:di|dir|im|em|lerdi|ler)?$")


def _name_denied(keys: Sequence[str], j: int) -> bool:
    """Sim review r18 C2: is the name ending before ``keys[j]`` denied right after it ("coraspin değil o
    başka", "aspirin değil, tansiyon hapı")?"""
    if j < len(keys) and keys[j] in {"de", "da"}:
        j += 1
    return j < len(keys) and bool(_NOT_THIS.match(keys[j]))


#: Sim review r14 M8: words that hedge a name ("belok galiba", "sanırım Beloc"), folded; "emin değilim"
#: too.
_HEDGES = frozenset("galiba sanirim herhalde belki galibe".split())


def _hedged(toks: Sequence[_Tok], entries: list[Entry]) -> list[Entry]:
    """Sim review r14 M8: each hedge word marks the named entry it follows in its clause (else the
    first one after it) ``uncertain``; the entry keeps its name and status. Sim review r22: a class-only
    entry ("tansiyon hapı") too."""
    if not entries:
        return entries
    clauses = _clauses(toks)
    marks: set[int] = set()
    for h, t in enumerate(toks):
        hedge = t.key in _HEDGES or (
            t.key == "emin" and h + 1 < len(toks) and toks[h + 1].key.startswith("degil")
        )
        if not hedge:
            continue
        c0, c1 = next(c for c in clauses if c[0] <= h < c[1])
        lo, hi = toks[c0].start, toks[c1 - 1].end
        # Sim review r22 minor: a class-only entry ("tansiyon hapı var galiba") keeps the hedge too.
        inside = [
            n for n, e in enumerate(entries) if lo <= e.start < hi and (e.name or e.reason == "class_only")
        ]
        before = [n for n in inside if entries[n].end <= t.start]
        after = [n for n in inside if entries[n].start >= t.end]
        if before:
            marks.add(before[-1])
        elif after:
            marks.add(after[0])
    return [replace(e, uncertain=True) if n in marks else e for n, e in enumerate(entries)]


#: A rival reading of a word for the fuzzy step: ``(score, anchor)`` or None (the allergen lexicon).
_Rival = Callable[[int, str], "tuple[float, _Anchor] | None"]


def _compound_head(toks: Sequence[_Tok], keys: Sequence[str], i: int, used: set[int]) -> bool:
    """Sim review r23 m4: the class word at ``i`` is the head of a noun compound with the word before it
    ("hamilelik vitamin-i", "çocuk vitamin-i"): it carries the compound ending, and the word before is in
    its clause, not taken, and could be a name (no joiner, verb, time or filler word)."""
    if i == 0 or toks[i].brk or i - 1 in used or not keys[i].endswith(("i", "u")):
        return False
    before = keys[i - 1]
    return _candidate(before) and before not in _LIST_JOINERS and before not in _LEAD


def _class_phrases(
    keys: Sequence[str], lex: MedicineLexicon, used: set[int]
) -> list[tuple[int, int, str, bool]]:
    """(first token, end token, class, suffixed) of each class phrase of the signed lexicon said in
    ``keys`` ("tansiyon hapı", "ağrı kesici", "insülin"), longest phrase first; its tokens are added to
    ``used``. ``suffixed``: a one-word class name said alone with an ending ("vitamini")."""
    out: list[tuple[int, int, str, bool]] = []
    for h in sorted(lex.hints, key=lambda h: -len(h.words)):
        m = len(h.words)
        for i in range(len(keys) - m + 1):
            if any(k in used for k in range(i, i + m)):
                continue
            if not all(_with_suffix(keys[i + q], h.words[q]) for q in range(m)):
                continue
            j = i + m
            if h.cue:
                if j >= len(keys) or not keys[j].startswith(("ilac", "hap", "igne", "tablet", "sprey")):
                    continue
                j += 1
            elif j < len(keys) and keys[j].startswith(("ilac", "hap", "igne")):
                j += 1
            out.append((i, j, h.cls, m == 1 and not h.cue and j == i + 1 and keys[i] != h.words[0]))
            used.update(range(i, j))
    return out


def _medicine_anchors(
    toks: Sequence[_Tok],
    keys: Sequence[str],
    lex: MedicineLexicon,
    used: set[int],
    rival: _Rival | None = None,
) -> list[_Anchor]:
    """The medicine names, class words and nameless medicines of ``toks`` (tokens in ``used`` are
    taken already). ``rival``: another lexicon's fuzzy reading of a word; the higher score wins."""
    anchors: list[_Anchor] = []
    # 1. Lexicon names said exactly (longest first; the last word may carry a Turkish ending). Revision 14:
    # only the names that start with the word (or, for a one-word name, a stem of it) are compared.
    for i in range(len(toks)):
        if i in used:
            continue
        best: _Name | None = None
        for nm in _starting_at(lex, keys[i]):
            m = len(nm.words)
            if i + m > len(toks) or any(k in used for k in range(i, i + m)):
                continue
            last = keys[i + m - 1]
            if nm.titck:
                said = last == nm.words[-1] or last not in lex.titck_stop
                fits = said and _titck_fits(last, nm.words[-1])
            else:
                fits = _with_suffix(last, nm.words[-1])
            if all(keys[i + q] == nm.words[q] for q in range(m - 1)) and fits:
                if (
                    best is None
                    or m > len(best.words)
                    or (m == len(best.words) and best.titck and not nm.titck)
                ):
                    best = nm
        if best is not None:
            m = len(best.words)
            anchors.append(_Anchor(i, i + m, best.display, best.ingredient, best.cls, "exact", 1.0))
            used.update(range(i, i + m))
    # 2. Class words instead of a name ("tansiyon hapı", "ağrı kesici", "insülin").
    for i, j, cls, suffixed in _class_phrases(keys, lex, used):
        if suffixed and _compound_head(toks, keys, i, used):
            i -= 1  # sim review r23 m4: "hamilelik vitamini" is one phrase, the patient's own
            used.add(i)
        anchors.append(_Anchor(i, j, None, None, cls, "unknown", 0.0, "class_only"))
    # A long one-word class name heard a little differently ("ensülin" for insülin).
    for h in lex.hints:
        if len(h.words) != 1 or h.cue or len(h.words[0]) < 6:
            continue
        for i in range(len(toks)):
            if i not in used and _candidate(keys[i]) and _score(keys[i], h.words[0]) >= 0.85:
                anchors.append(_Anchor(i, i + 1, None, None, h.cls, "unknown", 0.0, "class_only"))
                used.add(i)
    # A class phrase typed as one word ("agrikesici", "kansulandırıcı"; sim review r6, R6-M4).
    for h in lex.hints:
        if len(h.words) < 2 or h.cue:
            continue
        glued = "".join(h.words)
        for i in range(len(toks)):
            if i not in used and _with_suffix(keys[i], glued):
                j = i + 1 + (i + 1 < len(toks) and keys[i + 1].startswith(("ilac", "hap", "igne")))
                anchors.append(_Anchor(i, j, None, None, h.cls, "unknown", 0.0, "class_only"))
                used.update(range(i, j))
    anchors = _class_beside_name(toks, anchors)
    # 3. A name heard or spelled a little differently ("metformil", "kumadin"): the hand lexicon first;
    # revision 14, only when it has none, a long TİTCK name with the same first sound (always checked).
    singles = _hand_singles(lex)
    for i, k in enumerate(keys):
        if i in used or not _candidate(k):
            continue
        score, close = _fuzzy(k, singles)
        titck = False
        if not close:
            score, close = _titck_fuzzy(k, lex)
            titck = bool(close)
        if not close:
            # A long name misspelled past the edit limit ("metoklioprit"): offered, never taken.
            score, close = _near_start(k, singles)
        if not close:
            # Sim review r14 m7: a name cut short ("glif" for Glifor): checked, never taken.
            score, close = _prefix(k, singles, lex)
        other = rival(i, k) if rival is not None else None
        if other is not None and (not close or other[0] > score):
            anchors.append(other[1])
            used.add(i)
            continue
        if not close:
            continue
        ingredients = list(dict.fromkeys(c[2] for c in close))
        top = close[0]
        reason = "ambiguous" if len(ingredients) > 1 else None if score >= OK_SCORE and not titck else "fuzzy"
        suggestions = tuple(dict.fromkeys(c[1] for c in close))[:4]
        anchors.append(
            _Anchor(
                i,
                i + 1,
                top[1],
                top[2],
                lex.class_of(top[2] or ""),
                "fuzzy",
                score,
                reason,
                suggestions if reason else (),
            )
        )
        used.add(i)
    # Sim review r17 C1: the same for a name read fuzzily ("ventalin fısfıs", "mavi fısfıs ventalin"):
    # the inhaler word is the form of the drug beside it.
    anchors = _class_beside_name(toks, anchors, only="inhaler")
    # 4. "Adını bilmiyorum" in a clause with no medicine: an entry without a name.
    for c0, c1 in _clauses(toks):
        if any(c0 <= a.i < c1 for a in anchors) or not _DONT_KNOW_NAME.search(" ".join(keys[c0:c1])):
            continue
        before = [a for a in anchors if a.j <= c0]
        if before and max(before, key=lambda a: a.j).name is None:
            continue  # "tansiyon hapı, ama adını bilmiyorum": about the nameless entry just said
        if before and all(_DONT_KNOW_ONLY.match(k) for k in keys[c0:c1]):
            # Sim review r23 m4: "hamilelik vitamini ve demir hapı. adını bilmiyorum": the clause says
            # nothing but that, about the medicines just listed; never a medicine of its own.
            continue
        c0 = _lead(keys, c0, c1)
        # Sim review r17 M3: "tansiyonum var, hap içiyorum adını bilmiyorum": the pill is of the condition
        # the patient just named (a cue class word of the signed lexicon), class-only.
        prev = [c for c in _clauses(toks) if c[1] <= c0]
        cls = condition_class(keys[c0:c1], lex) or (
            condition_class(keys[slice(*prev[-1])], lex) if prev else None
        )
        reason = "class_only" if cls else "no_name"
        anchors.append(_Anchor(c0, c1, None, None, cls, "unknown", 0.0, reason))
        used.update(range(c0, c1))
    # 5. A word the lexicon does not know, said with a dose ("Xyzol 20 mg"): kept as said.
    for i, k in enumerate(keys):
        if (
            i in used
            or not _candidate(k)
            or i + 1 >= len(keys)
            or _DONT_KNOW_WORD.match(k)
            or k in _NOTE_TIME
        ):
            continue
        got = _number(keys, i + 1)
        if got is not None and got[1] < len(keys) and _TIME_UNIT.match(keys[got[1]]):
            continue  # sim review r18 m2: "verdi 2 gündür": a number of days is a duration, never a dose
        if got is not None and got[1] <= len(keys):
            anchors.append(_Anchor(i, i + 1, None, None, None, "unknown", 0.0, "not_in_lexicon"))
            used.add(i)
    return anchors


#: A condition said as the patient's own: "var" or a "hasta-" word ("tansiyonum var", "şeker hastasıyım").
_OWN_CONDITION = re.compile(r"^(?:var|vardi|hasta\w*)$")


def condition_class(keys: Sequence[str], lex: MedicineLexicon) -> str | None:
    """Sim review r17 M3: the medicine class of a condition the folded words ``keys`` name as the
    patient's own ("tansiyonum var" → antihypertensive, "şeker hastasıyım" → antidiabetic): a one-word
    cue class word of the signed lexicon (``class_hints`` with ``cue``) with "var" or "hasta-". None for a
    relative's, a denied one, or none."""
    if (
        not keys
        or has_kin(keys)
        or any(k in _NEGATED for k in keys)
        or not any(_OWN_CONDITION.match(k) for k in keys)
    ):
        return None
    found = {
        h.cls for h in lex.hints if h.cue and len(h.words) == 1 for k in keys if _with_suffix(k, h.words[0])
    }
    return found.pop() if len(found) == 1 else None


#: Sim review r23 m4: a word that joins two entries of a list ("vitamin ve demir"), folded.
_LIST_JOINERS = frozenset("ve ile veya yada ayrica".split())


#: Sim review r23 m4: words that say a class phrase is one more medicine, right after it in its clause.
_MORE_WORDS = frozenset("de da daha ayrica".split())


def _one_more(toks: Sequence[_Tok], a: _Anchor) -> bool:
    """Is the class phrase of ``a`` said as a medicine of its own: an injection ("kan sulandırıcı iğne")
    or an "also" in the rest of its clause ("… de var", "… bir ilaç daha var")?"""
    if any(
        toks[k].key.startswith("igne")
        for k in range(a.i, min(a.j + 1, len(toks)))
        if k < a.j or not toks[k].brk
    ):
        return True
    for k in range(a.j, min(a.j + 4, len(toks))):
        if toks[k].brk:
            break
        if toks[k].key in _MORE_WORDS:
            return True
    return False


def _class_beside_name(
    toks: Sequence[_Tok], anchors: list[_Anchor], only: str | None = None
) -> list[_Anchor]:
    """A class word right next to a name of that class (one word between at most) says what the name is
    ("Yasmin doğum kontrol hapı", "ventalin mavi fısfıs", "Ventolin sprey"), never a second medicine: the
    class-only anchor is dropped. ``only``: that class alone (the inhaler's form word beside a name read
    fuzzily; "tansiyon hapının adı belok" stays the class word the display links to Beloc)."""
    named = [a for a in anchors if a.name is not None]
    nameless = [a for a in anchors if a.name is None]

    def beside(n: _Anchor, a: _Anchor) -> bool:
        if n.cls != a.cls:
            return False
        if n.j == a.i or a.j == n.i:
            # Sim review r23 m4: said right after one another, across a comma or a full stop too
            # ("coumadin, kan sulandirici", "ventolin. mavi fısfıs"): what the named drug is. Never
            # across a break when the phrase is said as one more medicine: an injection ("kan
            # sulandırıcı iğne"), an "also" ("… da var", "… bir ilaç daha"), or one of a list of
            # described medicines ("beloc, tansiyon hapı, şeker hapı").
            if not toks[max(n.i, a.i)].brk:
                return True
            return not (_one_more(toks, a) or any(o is not a and a.j == o.i for o in nameless))
        if not (n.j <= a.i <= n.j + 1 or a.j <= n.i <= a.j + 1):
            return False
        between = range(min(n.j, a.j), max(n.i, a.i))
        if any(toks[k].key in _LIST_JOINERS for k in between):
            return False  # r23 m4: "hamilelik vitamini ve demir hapı" are two medicines of one class
        if a.cls == "inhaler" and all(toks[k].key in _RELIEVER_COLOUR for k in between):
            # r23 m4: "ventolin, mavi fısfıs": the named inhaler described; "… de var" is one more
            return not (toks[max(n.i, a.i)].brk or any(toks[k].brk for k in between)) or not _one_more(
                toks, a
            )
        return not any(toks[k].brk for k in range(min(n.j, a.j), max(n.i, a.i) + 1) if k < len(toks))

    return [
        a
        for a in anchors
        if a.name is not None or (only is not None and a.cls != only) or not any(beside(n, a) for n in named)
    ]


def _starting_at(lex: MedicineLexicon, key: str) -> list[_Name]:
    """The names a word may start: every name whose first word is the word, and the one-word names that
    are the word without a Turkish ending ("metformini" → metformin)."""
    index = lex._by_first_word
    out = list(index.get(key, ()))
    for cut in range(1, min(6, len(key) - 3)):
        out += [n for n in index.get(key[:-cut], ()) if len(n.words) == 1]
    return out


def _titck_fits(word: str, known: str) -> bool:
    """Revision 14: a TİTCK name said exactly, or with a common Turkish ending ("Dolveni"); never a word
    that only starts like it (a short brand inside a longer everyday word)."""
    if len(known) < TITCK_EXACT_MIN or not word.startswith(known):
        return False
    return word == known or word[len(known) :] in _SUFFIXES


def _hand_singles(lex: MedicineLexicon) -> tuple[tuple[str, str, str, str], ...]:
    """The one-word names of the hand-written lexicon ``(folded, display, ingredient, class)``."""
    return lex._hand_singles


def _titck_fuzzy(
    key: str, lex: MedicineLexicon
) -> tuple[float, list[tuple[str, str, str | None, str | None]]]:
    """Revision 14: the long one-word TİTCK names ``key`` may be, heard a little differently: the whole
    word (never a stem: "diğerinin" is not "Differin"), at least :data:`TITCK_FUZZY_MIN` sound letters,
    the same first two sounds and at most one letter different (or the same sound). Only the names of
    the same first sound and a near length are compared (a sound-key index), so the thousands of names
    cost no more than the hand lexicon. Never a word with a verb ending."""
    if (
        not lex.titck_version
        or len(key) < TITCK_FUZZY_MIN
        or key in _FUZZY_STOP
        or key in lex.titck_stop
        or _VERB_FORM.search(key)
    ):
        return 0.0, []
    a = phonetic(key)
    if len(a) < TITCK_FUZZY_MIN:
        return 0.0, []
    best = 0.0
    hits: list[tuple[float, tuple[str, str, str | None, str | None]]] = []
    for length in range(len(a) - 1, len(a) + 2):
        for folded, sound, n in lex._titck_sounds.get((a[0], length), ()):
            if sound[:2] != a[:2]:
                continue
            same = sound == a or _voiced_alike(sound) == _voiced_alike(a)
            d = 0 if same else edit_distance(a, sound)
            if d > 1:
                continue
            s = 0.95 if same else 1.0 - d / max(len(a), len(sound))
            if s >= MIN_SCORE:
                hits.append((s, (folded, n.display, n.ingredient, n.cls)))
                best = max(best, s)
    close = [n for s, n in sorted(hits, key=lambda h: (-h[0], h[1][1])) if s >= best - 0.02]
    return best, list(dict.fromkeys(close))


# A use verb in a negative form ("içmiyorum", "içmem", "kullanmadım", "almıyorum"), and words that make a
# denial about other medicines, not the one just named ("başka bir şey içmiyorum", "hiçbir şey").
_USE_DENIAL = re.compile(r"^(?:kullan|ic|al)m(?:iyo|iyr|eyr|ad|ed|am|em|az|ez)\w*$")
_OTHERS = frozenset(
    "baska baskasini baskasi diger hicbir hicbirini hicbirsey bunun bunlarin onun disinda".split()
)


def denies_use(words: Sequence[str]) -> bool:
    """A clause (folded words) that only denies using what was just named: a negated use verb, nothing
    about other medicines ("içmiyorum ki", not "başka bir şey içmiyorum")."""
    return not any(w in _OTHERS for w in words) and any(_USE_DENIAL.match(w) for w in words)


#: Sim review r21 C7: "kullanabiliyorum" (I can use it: the arm, the leg) is an ability, never medicine use.
_ABILITY_USE = re.compile(r"^kullan(?:[ae]bil|[ae]m[ae]?[iyz])\w*$")
#: Words that name a medicine (or its form) in a told list; folded starts.
_MEDICINE_NOUNS = ("ilac", "hap", "insulin", "igne", "surup", "damla", "krem", "sprey", "tablet", "kapsul")


def ability_only(text: str, lexicon: Lexicons | None = None) -> bool:
    """Sim review r21 C7: a told medicine list whose only medicine cue is an ability verb ("Evet,
    kullanabiliyorum ama zor" said of a wrist): no medicine word, no name the signed lexicon reads.
    Such words are never a medicine list."""
    words = [w for w in (fold(t) for t in re.findall(r"\w+", text)) if w]
    if not any(_ABILITY_USE.match(w) for w in words):
        return False
    if any(w.startswith("kullan") and not _ABILITY_USE.match(w) for w in words):
        return False
    if any(w.startswith(_MEDICINE_NOUNS) for w in words):
        return False
    return not parse_medicines(text, lexicon)


def _not_denied_after(keys: Sequence[str], toks: Sequence[_Tok], anchors: list[_Anchor]) -> list[_Anchor]:
    """``anchors`` without the medicines of a clause the very next clause denies (sim review r6, R6-M4:
    "… o da demir hapı mı içiyon dedi, içmiyorum ki"): that clause names no medicine of its own, has a
    negated use verb and is not about other medicines ("aspirin içiyorum, başka bir şey içmiyorum")."""
    clauses = _clauses(toks)
    denied: set[int] = set()
    for n in range(1, len(clauses)):
        c0, c1 = clauses[n]
        words = keys[c0:c1]
        if not any(c0 <= a.i < c1 for a in anchors) and denies_use(words):
            denied.add(n - 1)
    if not denied:
        return anchors
    clause_of = {k: n for n, (c0, c1) in enumerate(clauses) for k in range(c0, c1)}
    return [a for a in anchors if clause_of[a.i] not in denied]


_NEGATED = frozenset("yok yoktur degil degilim olmadi olmamis".split())
# A relative's history or medicine (sim review r5, R5-C2): a relative word (``understand.KIN``, the one
# list the reply reader and the story cue fill use) anywhere in the clause, before or after the name
# ("annemde şeker var", "şeker babam var"), makes the entry someone else's: it is left out. A first-person
# marker in the same clause ("babam gibi bende de şeker var") keeps it as the patient's own, ``check``
# with reason ``relative``: the patient confirms it with a tap, never by default.
_SELF = frozenset("bende benim bendede benimde".split())


def _about_someone_else(keys: Sequence[str], c0: int, c1: int) -> Literal["no", "other", "both"]:
    """Does the clause ``keys[c0:c1]`` name a relative or a neighbour, or quote someone else's words
    (``understand.reported_speech``, sim review r6 R6-M4: "o da demir hapı mı içiyon dedi"), and does it
    also name the patient?"""
    words = keys[c0:c1]
    if not has_kin(words) and not reported_speech(words):
        return "no"
    self_marker = any(w in _SELF for w in words) or any(
        a == "ben" and b in ("de", "da") for a, b in zip(words, words[1:], strict=False)
    )
    return "both" if self_marker else "other"


def _not_someone_elses(keys: Sequence[str], toks: Sequence[_Tok], anchors: list[_Anchor]) -> list[_Anchor]:
    """``anchors`` without a relative's entries; an entry of a clause about the patient and a relative
    is kept for the patient to check (reason ``relative``)."""
    clauses = _clauses(toks)
    kept = []
    for a in anchors:
        c0, c1 = next(c for c in clauses if c[0] <= a.i < c[1])
        whose = _about_someone_else(keys, c0, c1)
        if whose == "other":
            continue
        if whose == "both" and a.match != "unknown":
            a.reason = "relative"
            a.suggestions = a.suggestions or ((a.name,) if a.name else ())
        kept.append(a)
    return kept


_DISEASE_WORDS = ("hastalig", "hastalik", "sendrom", "yetmezlig")


def parse_conditions(text: str, lexicon: Lexicons | None = None) -> list[Entry]:
    """The chronic conditions of ``text`` against the conditions lexicon ("şekerim var" → Diyabet).
    A condition denied ("şekerim yok") or about someone else ("annemde şeker var", "şeker babam var") is
    left out; one said of the patient and a relative ("babam gibi bende de şeker var") is ``check``."""
    lex = (lexicon or load_lexicons()).conditions
    toks = _tokens(text)
    keys = [t.key for t in toks]
    anchors: list[_Anchor] = []
    used: set[int] = set()
    synonyms = sorted(
        ((s, c) for c in lex.conditions for s in c.words), key=lambda sc: (-len(sc[0]), -len(" ".join(sc[0])))
    )

    def fits(word: str, known: str) -> bool:
        return word == known if len(known) < 4 else _with_suffix(word, known)

    for syn, cond in synonyms:
        m = len(syn)
        for i in range(len(toks) - m + 1):
            if any(k in used for k in range(i, i + m)):
                continue
            if all(fits(keys[i + q], syn[q]) for q in range(m)):
                anchors.append(_Anchor(i, i + m, cond.display, None, None, "exact", 1.0, code=cond.code))
                used.update(range(i, i + m))
    # ICD-10 codes ("E11", "e on bir", "ı on"): mapped to a lexicon condition, or kept as said.
    by_code = {c.code: c for c in lex.conditions}
    for i, j, icd in _icd_codes(toks):
        if any(k in used for k in range(i, j)):
            continue
        cond = by_code.get(condition_of(icd) or "")
        if cond is not None:
            anchors.append(
                _Anchor(i, j, cond.display, None, None, "exact", 1.0, "icd", code=cond.code, icd=icd)
            )
        else:
            anchors.append(_Anchor(i, j, None, None, None, "unknown", 0.0, "icd_unmapped", icd=icd))
        used.update(range(i, j))
    singles = [(s[0], c.display, None, c.code) for c in lex.conditions for s in c.words if len(s) == 1]
    for i, k in enumerate(keys):
        if i in used or len(k) < 6 or not _candidate(k):
            continue
        score, close = _fuzzy(k, singles)
        if not close:
            continue
        codes = list(dict.fromkeys(c[3] for c in close))
        reason = "ambiguous" if len(codes) > 1 else None if score >= OK_SCORE else "fuzzy"
        anchors.append(
            _Anchor(
                i,
                i + 1,
                close[0][1],
                None,
                None,
                "fuzzy",
                score,
                reason,
                tuple(dict.fromkeys(c[1] for c in close))[:4] if reason else (),
                code=close[0][3],
            )
        )
        used.add(i)
    for c0, c1 in _clauses(toks):
        if any(c0 <= a.i < c1 for a in anchors):
            continue
        clause = " ".join(keys[c0:c1])
        if _DONT_KNOW_NAME.search(clause):
            anchors.append(_Anchor(_lead(keys, c0, c1), c1, None, None, None, "unknown", 0.0, "no_name"))
            continue
        for i in range(c0, c1 - 1):
            # "Wilson hastalığı": a named disease the lexicon does not know, kept as said.
            if _candidate(keys[i]) and keys[i + 1].startswith(_DISEASE_WORDS):
                anchors.append(_Anchor(i, i + 2, None, None, None, "unknown", 0.0, "not_in_lexicon"))
                break
    clauses = _clauses(toks)
    kept = []
    for a in anchors:
        c0, c1 = next(c for c in clauses if c[0] <= a.i < c[1])
        after = keys[a.j : min(a.j + 2, c1)]
        if (a.match != "unknown" or a.icd) and any(w in _NEGATED for w in after):
            continue
        kept.append(a)
    return _entries_from(text, toks, _not_someone_elses(keys, toks, _vague(kept, lex)), with_dose=False)


def _vague(anchors: list[_Anchor], lex: ConditionLexicon) -> list[_Anchor]:
    """Revision 14: a vague condition word ("kalp", "tiroit", "böbrek") is ``check`` with reason ``vague``
    and the names of its specific conditions as suggestions (the booth asks "Hangisi?"); left out when one
    of those specific conditions is said in the same answer ("kalp ritim bozukluğu")."""
    said = {a.code for a in anchors}
    out = []
    for a in anchors:
        cond = lex.by_code(a.code)
        if cond is None or not cond.specific or a.reason in ("icd", "icd_unmapped"):
            out.append(a)
            continue
        if said & set(cond.specific):
            continue
        a.reason = "vague"
        a.suggestions = tuple(c.display for code in cond.specific if (c := lex.by_code(code)) is not None)
        out.append(a)
    return out


# --------------------------------------------------------------------------- allergens

# Endings after a 3-letter allergen ("süte", "tozu", "arıya", "kediler" is long enough already): a short
# list, so that "sütun", "arıyorum" or "balık" are never "süt", "arı" or "bal".
_SHORT_SUFFIXES = frozenset("a e i u ya ye yi yu lar ler lara lere dan den tan ten da de ta te".split())
# Final consonant softening before a vowel ending ("fıstık" → "fıstığa", "köpek" → "köpeğe").
_SOFTEN = {"k": "g", "t": "d", "p": "b"}
#: An allergen word heard a little differently is a candidate only from this many letters.
ALLERGEN_FUZZY_MIN = 5


def _allergen_fits(word: str, known: str) -> bool:
    """``word`` is the allergen word ``known`` with or without a Turkish ending."""
    if len(known) < 4:
        return word == known or (word.startswith(known) and word[len(known) :] in _SHORT_SUFFIXES)
    if _with_suffix(word, known):
        return True
    soft = known[:-1] + _SOFTEN.get(known[-1], known[-1])
    return (
        soft != known
        and word.startswith(soft)
        and word[len(soft) :][:1] in "iuae"
        and _with_suffix(word, soft)
    )


def allergen_display(name: str, said: str | None) -> str:
    """The allergen's lexicon name with the patient's own words when they are another word ("Domates
    (pamador)", "Yer fıstığı (fistik)"); the name alone when the words are the name or a part of it
    ("domatese", "arı" for "Arı sokması", "gluten" for "Buğday (gluten)")."""
    words = (said or "").strip()
    heard = [w for w in _words(re.sub(r"[^\w\s]", " ", words)) if w]
    names = [w for w in _words(re.sub(r"[^\w\s]", " ", name)) if w]
    if not heard or any(
        h.startswith(n) or n.startswith(h) for h in heard for n in names if min(len(h), len(n)) >= 3
    ):
        return name
    return f"{name} ({words})"


# Sim review r17 m1: the words of a "no other allergy" reply to "Başka alerjiniz var mı?" ("yok başka yok").
_MORE_NONE_WORDS = frozenset(
    "yok yoktur yoo hayir baska degil hic bir bi sey de da ki ya yani dedim demistim zaten onun bunun disinda"
    " haricinde bu kadar o".split()
)


def allergy_more_none(text: str) -> bool:
    """Sim review r17 m1: a reply to the other-allergies question that says only "none" ("yok başka yok",
    "hayır, başka yok"): no-words, "başka" and glue, with at least one no-word. Never a not-knowing
    ("bilmiyorum") nor a named allergen."""
    words = [w for w in (t.key for t in _tokens(text)) if w]
    return (
        bool(words)
        and any(w in {"yok", "yoktur", "yoo", "hayir"} for w in words)
        and all(w in _MORE_NONE_WORDS for w in words)
    )


def new_allergies(text: str, listed: str, lexicon: Lexicons | None = None) -> list[Entry]:
    """Sim review r17 m1: the allergies a reply to the other-allergies question names that the told list
    ``listed`` does not hold already ("pisik ve toz dedim ya, başka yok" after "kedi, toz": none). Only
    entries the lexicons name (a code or an ingredient)."""
    have = {e.code or e.ingredient or (e.name or "").casefold() for e in parse_allergies(listed, lexicon)}
    out: list[Entry] = []
    for e in parse_allergies(text, lexicon):
        key = e.code or e.ingredient or (e.name or "").casefold()
        if key and key not in have:
            have.add(key)
            out.append(e)
    return out


def parse_allergies(text: str, lexicon: Lexicons | None = None) -> list[Entry]:
    """The allergies of ``text``: allergens against the allergen lexicon ("pamador" → Domates, "kedi tüyü
    ve toz", "arı sokunca şişiyorum"), drug allergies against the medicine lexicon as before
    ("penisilin", "Augmentin", "ağrı kesici"), in the order said. An allergen said exactly is read first
    (so a food is never a drug's fuzzy guess); a word heard a little differently goes to the lexicon
    whose name is closer, with the medicines' safeguards (``check`` below :data:`OK_SCORE`, never a
    common word). Denied ("domatese alerjim yok") or someone else's ("annemin çilek alerjisi var") is
    left out. A word neither lexicon knows gives no entry: the answer keeps the patient's text."""
    lexs = lexicon or load_lexicons()
    lex = lexs.allergens
    if lex is None:
        return [
            replace(e, category="drug_class") if e.ingredient or e.drug_class else e
            for e in parse_medicines(text, lexs)
        ]
    toks = _tokens(text)
    keys = [t.key for t in toks]
    used: set[int] = set()
    own: list[_Anchor] = []
    phrases = sorted(
        ((w, a) for a in lex.allergens for w in a.words), key=lambda wa: (-len(wa[0]), -len(" ".join(wa[0])))
    )
    for i in range(len(toks)):
        if i in used:
            continue
        for words, a in phrases:
            m = len(words)
            if i + m > len(toks) or any(k in used for k in range(i, i + m)):
                continue
            if all(keys[i + q] == words[q] for q in range(m - 1)) and _allergen_fits(
                keys[i + m - 1], words[-1]
            ):
                own.append(
                    _Anchor(i, i + m, a.display, None, None, "exact", 1.0, code=a.code, category=a.category)
                )
                used.update(range(i, i + m))
                break
    singles = [
        (w[0], a.display, a.category, a.code)
        for a in lex.allergens
        for w in a.words
        if len(w) == 1 and len(w[0]) >= ALLERGEN_FUZZY_MIN
    ]

    def rival(i: int, k: str) -> tuple[float, _Anchor] | None:
        if len(k) < ALLERGEN_FUZZY_MIN or not _candidate(k):
            return None
        score, close = _fuzzy(k, singles)
        if not close:
            return None
        codes = list(dict.fromkeys(c[3] for c in close))
        reason = "ambiguous" if len(codes) > 1 else None if score >= OK_SCORE else "fuzzy"
        top = close[0]
        suggestions = tuple(dict.fromkeys(c[1] for c in close))[:4] if reason else ()
        return score, _Anchor(
            i, i + 1, top[1], None, None, "fuzzy", score, reason, suggestions, top[3], category=top[2]
        )

    meds = _medicine_anchors(toks, keys, lexs.medicines, used, rival)
    for a in meds:
        if a.code is None and (a.ingredient or a.cls):
            a.category = "drug_class"
    clauses = _clauses(toks)
    kept = []
    for a in own + meds:
        if a.code is not None:
            c1 = next(c for c in clauses if c[0] <= a.i < c[1])[1]
            if any(w in _NEGATED for w in keys[a.j : min(a.j + 2, c1)]):
                continue  # "domatese alerjim yok"
        kept.append(a)
    kept = _not_denied_after(keys, toks, _not_someone_elses(keys, toks, kept))
    return [
        replace(e, display=allergen_display(e.name, e.heard)) if e.code is not None and e.name else e
        for e in _entries_from(text, toks, kept, with_dose=True)
    ]


#: Words that join two names in a list answer ("omo ve ariel", "kedi ile köpek"): each side is its own part.
_JOINERS = frozenset("ve ile veya yada hem ayrica sonra".split())


#: Word starts that say how or how long, never what ("iğnesine", "10 yıldır", "kullanıyom"): a part left
#: with only these beside an entry adds nothing for staff.
_MINOR_STARTS = ("igne", "surup", "damla", "yil", "sene", "hafta", "aydir", "kullan", "kez", "defa", "kere")
#: Sim review r17 C1: an inhaler's form word ("ventalin fısfıs", "Ventolin sprey", "pompa") says how the
#: named drug is taken, never a part of its own.
_FORM_STARTS = ("fisfis", "sprey", "pompa", "inhaler")


#: Sim review r12 M8: how the patient talks, never a list entry: an address ("kızım", "evladım") and a
#: said-word with the "ya" after it ("dedim ya", "saydım ya", "şimdi saydım"). Folded.
_ADDRESS_WORDS = frozenset("kizim evladim oglum yavrum canim kardesim".split())
_SAID_FILLER = frozenset(
    "dedim dedimya demistim soyledim soylemistim saydim saymistim yazdim yazmistim anlattim".split()
)


#: Sim review r13 M5: an interjection or a hedge said around the list ("hah … belok galiba"), folded.
_HEDGE_FILLER = frozenset("hah haa hee galiba".split())


def _said_filler(keys: Sequence[str], k: int) -> bool:
    key = keys[k]
    if key in _ADDRESS_WORDS or key in _SAID_FILLER or key in _HEDGE_FILLER:
        return True
    if key == "ya" and k > 0 and keys[k - 1] in _SAID_FILLER:
        return True
    return key == "simdi" and k + 1 < len(keys) and keys[k + 1] in _SAID_FILLER


def strip_list_filler(text: str) -> str:
    """A list answer without the patient's said filler (``_said_filler``: "penisilin kızım, başka yok" →
    "penisilin, başka yok"; "şimdi saydım ya evladım. aspirin" → "aspirin"), sim review r12 M8. A
    relative's word ("kızımın") is never filler. ``text`` unchanged when no other word would be left."""
    toks = _tokens(text)
    keys = [t.key for t in toks]
    drop = [t for k, t in enumerate(toks) if _said_filler(keys, k)]
    if not drop or len(drop) == len(toks):
        return text
    out, pos = [], 0
    for t in drop:
        out.append(text[pos : t.start])
        pos = t.end
    out.append(text[pos:])
    kept = " ".join("".join(out).split())
    kept = re.sub(r"\s+([,.;:!?])", r"\1", kept)
    kept = re.sub(r"([,.;:])(?:\s*[,.;:])+", r"\1", kept)
    return kept.lstrip(" .,;:").rstrip(" ,;:")


#: Sim review r23 m4: the reliever's colour ("mavi sprey", "mavi fısfıs") and the reliever it describes.
_RELIEVER_COLOUR = frozenset({"mavi"})
_RELIEVER_INGREDIENT = "salbutamol"


def _described_words(text: str, entries: Sequence[Mapping[str, Any]]) -> set[tuple[int, int]]:
    """Sim review r23 m4: the (start, end) of the words of ``text`` that only describe a medicine the
    entries name: a class phrase of the signed lexicon whose class is a named entry's ("coumadin … kan
    sulandirici"), and the blue of a spray beside the one reliever named ("ventolin. mavi sprey"). Empty
    when the entries name no medicine of the lexicon (an allergy or condition list) or it cannot load."""
    named = [e for e in entries if e.get("name") and e.get("ingredient")]
    if not named:
        return set()
    try:
        lex = load_lexicons().medicines
    except LexiconError:
        return set()
    classes = {str(e.get("drug_class") or lex.class_of(str(e["ingredient"])) or "") for e in named} - {""}
    toks = _tokens(text)
    keys = [t.key for t in toks]
    out: set[tuple[int, int]] = set()
    for i, j, cls, _ in _class_phrases(keys, lex, set()):
        if cls in classes:
            out.update((toks[k].start, toks[k].end) for k in range(i, j))
    relievers = [e for e in named if e.get("ingredient") == _RELIEVER_INGREDIENT]
    inhalers = [e for e in named if (e.get("drug_class") or lex.class_of(str(e["ingredient"]))) == "inhaler"]
    if len(relievers) == 1 and len(inhalers) == 1:
        for k, key in enumerate(keys):
            nxt = keys[k + 1] if k + 1 < len(keys) and not toks[k + 1].brk else ""
            if key in _RELIEVER_COLOUR and nxt.startswith(_FORM_STARTS):
                rest = keys[k + 2 : k + 5]
                stop = next((q for q in range(k + 2, min(k + 5, len(toks))) if toks[q].brk), k + 5)
                if any(w in _MORE_WORDS for w in rest[: stop - k - 2]):
                    continue  # "mavi sprey de var": one more spray, the patient's words stay
                out.add((toks[k].start, toks[k].end))
    return out


def unmatched_parts(text: str, entries: Iterable[Mapping[str, Any]], describing: bool = False) -> list[str]:
    """The parts of a list answer no entry names, exactly as the patient typed them ("yumos ve
    zırtapoz" with Yumuşatıcı read → ["zırtapoz"]): staff see them as said, never dropped because the
    lexicon has no match. A part is a clause (punctuation, "ama") or a side of "ve", "ile". A part is left
    out when every word of it is an entry's (its words, name or ingredient) or filler ("alerjim var",
    "günde 2"), when it is denied ("yumoşa alerjim yok"), when it says the patient does not know, and
    when it is about someone else ("annemin çilek alerjisi var"). Deterministic, display only (P2:
    nothing is filled from it).

    Sim review r23 m4: words that only describe a medicine the entries name (``_described_words``: its
    class phrase, the reliever's blue spray) make no part of their own, so staff never read one medicine
    as two. ``describing``: keep them (the list's display shows them beside the name: "Coumadin (kan
    sulandırıcı)")."""
    from .understand import says_not_known

    entries = list(entries)
    covered: set[str] = set()
    for e in entries:
        for field_ in ("said", "heard", "name", "ingredient", "display"):
            covered.update(t.key for t in _tokens(str(e.get(field_) or "")))
    described = set() if describing else _described_words(text, entries)
    parts: list[list[_Tok]] = []
    for t in _tokens(text):
        if t.key in _JOINERS:
            parts.append([])
            continue
        if t.brk or not parts:
            parts.append([])
        parts[-1].append(t)
    out: list[str] = []
    for part in parts:
        if not part:
            continue
        keys = [t.key for t in part]
        # Sim review r12 M8: said filler ("dedim ya", "kızım") at a part's edges is not the patient's
        # list, and never makes a part of its own.
        said = [_said_filler(keys, i) for i in range(len(keys))]
        if all(said):
            continue
        first = said.index(False)
        last = len(said) - 1 - said[::-1].index(False)
        words = text[part[first].start : part[last].end]
        if any(k in _NEGATED for k in keys) or _about_someone_else(keys, 0, len(keys)) != "no":
            continue
        rest = [
            k
            for i, k in enumerate(keys)
            if not said[i]
            and k not in covered
            and (part[i].start, part[i].end) not in described
            and len(k) > 1
            and not _filler(k)
            and k not in _SHORT_STOP
            and _unit(k) is None
            and k not in _ONES
            and k not in _TENS
            and not k.startswith(_MINOR_STARTS)
            and not (k.startswith(_FORM_STARTS) and covered)
            and not any(_with_suffix(k, c) for c in covered if len(c) >= 3)
        ]
        if not rest or says_not_known(words):
            continue
        out.append(words)
    return list(dict.fromkeys(out))


#: Sim review r15 M3: discourse fillers around a told list ("dur aklıma geldi", "işte"), folded word runs.
_DISPLAY_FILLER = (("dur", "aklima", "geldi"), ("aklima", "geldi"), ("iste",), ("hani",))
#: Words never at the edge of a note: glue, "ben", "var", "adı" ("tansiyon hapının adı belok").
_NOTE_EDGE = frozenset(
    "ve ile veya yada hem ayrica sonra de da bi bir bide birde ben benim ya yani ki var onu onun onlari bunu "
    "sunu".split()
)
#: A note of these words alone says nothing ("tansiyon hapının adı belok" without the names: "adı").
_NAME_WORDS = frozenset("adi adini ismi ismini".split())
#: "içtim", "kullandım", "aldım": took it, nothing of its own in a note.
_TOOK = re.compile(r"^(?:ict|kulland|ald)\w*$")
_JOINER_EDGE = frozenset("de da ve ile ya ki".split())
#: When and how often, kept in a note though the entry reader treats them as filler ("ara sıra").
_NOTE_TIME = ("ara", "sira", "sabah", "aksam", "gece", "ogle", "gunde", "haftada", "ayda", "bazen", "her")
_CLAUSE_SPAN = re.compile(r"[^.,;!?\n]+")


#: Sim review r23 m4: "bi de", "bir de" between two entries of a list.
_ALSO_WORDS = frozenset("bi bir de da bide birde".split())
#: Sim review r23 m4: a medicine word said right after a name ("demir hapı", "Beloc tableti").
_AFTER_NAME = ("hap", "ilac", "tablet", "kapsul")


def _taken(e: Entry) -> bool:
    """The reader takes the lexicon name: said exactly or as the lexicon's own sound (``ok``)."""
    return bool(e.name) and e.status == "ok" and e.reason != "ambiguous"


def _entry_shown(kind: ListKind, e: Entry, text: str) -> str:
    """An entry as the patient's list shows it: the lexicon name when the reader takes it, an allergen
    or condition with the patient's word beside it ("Domates (pamador)", "Diyabet (şeker)", also when the
    stored text already says it so: "Yumuşatıcı (yumos)"), else the patient's own words as said."""
    span = text[e.start : e.end]
    if not _taken(e) or e.name is None:
        return span.strip(" .,;:") or e.said or e.heard or ""
    if kind == "medicines":
        return e.name
    said = re.search(r"\(([^()]*)$", span)
    if said and text[e.end : e.end + 1] == ")" and said.group(1).strip():
        return f"{e.name} ({said.group(1).strip()})"
    return allergen_display(e.name, e.said)


def _list_notes_at(text: str, entries: Sequence[Entry]) -> list[tuple[int, int, str]]:
    """The words of each clause that no entry names, said filler and glue at the edges left out, with
    the span of the clause in ``text`` (sim review r16 M6); a clause that adds nothing (only filler,
    denied, someone else's, "bilmiyorum") gives none."""
    from .understand import says_not_known

    spans = [(e.start, e.end) for e in entries]
    dicts = [e.as_dict() for e in entries]
    out: list[tuple[int, int, str]] = []
    for m in _CLAUSE_SPAN.finditer(text):
        toks = [t for t in _tokens(m.group()) if not any(a <= m.start() + t.start < b for a, b in spans)]
        keys = [t.key for t in toks]
        drop = {k for k in range(len(keys)) if _said_filler(keys, k)}
        for k, t in enumerate(toks):
            # Sim review r23 m4: "demir hapı": the medicine word right after a name is its form.
            at = m.start() + t.start
            if t.key.startswith(_AFTER_NAME) and any(0 <= at - b <= 1 for _, b in spans):
                drop.add(k)
        for k in range(len(keys)):
            for run in _DISPLAY_FILLER:
                if tuple(keys[k : k + len(run)]) == run:
                    drop.update(range(k, k + len(run)))
        kept = [t for k, t in enumerate(toks) if k not in drop]

        def edge(t: _Tok) -> bool:
            return t.key in _NOTE_EDGE

        while kept and edge(kept[0]):
            kept.pop(0)
        while kept and edge(kept[-1]):
            kept.pop()
        kept = _without_gave_tail(kept)
        if not kept or all(t.key in _NAME_WORDS for t in kept):
            continue
        note = " ".join(m.group()[t.start : t.end] for t in kept)
        timed = any(t.key.startswith(_NOTE_TIME) for t in kept)
        content = any(
            not _filler(t.key) and t.key not in _SHORT_STOP and not _TOOK.match(t.key) for t in kept
        )
        # "adını bilmem" stays: staff read that the patient does not know the name.
        if (content and (unmatched_parts(note, dicts, describing=True) or says_not_known(note))) or timed:
            out.append((m.start(), m.end(), note))
    return out


#: Sim review r17 M3: "verdi", "veriler", "veriyorlar" (gave); the take verbs and glue that may follow it.
_GAVE = re.compile(r"^ver(?:d|i|iy|ey|mis)\w*$")
_TAKE_TAIL = re.compile(r"^(?:ic(?:iy|ey|er|ti|mis)|al(?:iy|ey|ir|di)|kullan)\w*$")
_TAIL_GLUE = frozenset("onu onlari bunu bunlari sunu de da ben".split())
#: Who gave it ("kalp doktoru verdi", "aile hekimi verdi"): kept with the verb.
_GIVER = ("doktor", "hekim", "kardiyolog", "dahiliye", "uzman", "hoca", "eczaci", "hastane", "asm")


def _without_gave_tail(kept: list[_Tok]) -> list[_Tok]:
    """Sim review r17 M3: a note ending in a "gave … I take it" clause with no one named ("kolesterol
    ilacı veriler onu da içiyorum") keeps only what it says of the medicine ("kolesterol ilacı"); "kalp
    doktoru verdi" keeps who gave it, and anything else after the verb ("hâlâ içiyorum") keeps it all."""
    keys = [t.key for t in kept]
    at = next((v for v in range(len(keys) - 1, -1, -1) if _GAVE.match(keys[v])), None)
    if at is None or at == len(keys) - 1 or at == 0:
        return kept
    if not all(k in _TAIL_GLUE or _TAKE_TAIL.match(k) for k in keys[at + 1 :]):
        return kept
    return kept[: at + 1] if keys[at - 1].startswith(_GIVER) else kept[:at]


def list_display_tr(kind: ListKind | None, text: str, lexicon: Lexicons | None = None) -> str:
    """Sim review r15 M3: a told or answered list as the patient checks and signs it: the entries the
    lexicon reader takes (its names, a class-only word such as "ağrı kesici" as said), then, after "; ",
    the words no entry names as the patient's own note, said filler ("dedim ya", "dur aklıma geldi",
    "işte") left out. A class-only word in the same reply as exactly one named medicine of its class is
    that medicine ("tansiyon hapı … adı belok" → "Beloc (tansiyon hapı)"). Display only (P2): the stored
    words stay the evidence and triage never reads this. ``text`` unchanged when no entry is read."""
    if kind is None or not text.strip():
        return text
    try:
        entries = parse_list(kind, text, lexicon)
    except LexiconError:
        return text
    if not entries:
        return text
    named: dict[str, list[Entry]] = {}
    for e in entries:
        if e.drug_class and e.reason != "class_only" and _taken(e):
            named.setdefault(e.drug_class, []).append(e)

    def linked(e: Entry) -> Entry | None:
        found = named.get(e.drug_class or "", [])
        if e.reason != "class_only" or len(found) != 1:
            return None
        m = found[0]
        between = [t.key for t in _tokens(text[min(e.end, m.end) : max(e.start, m.start)])]
        if between and all(k in _LIST_JOINERS or k in _ALSO_WORDS for k in between):
            return None  # sim review r23 m4: "hamilelik vitamini ve demir hapı": two medicines
        return m

    def extra(e: Entry) -> str:
        """The dose and frequency words said with the name ("ara sıra parol" → "ara sıra")."""
        span = text[e.start : e.end]
        at = span.find(e.heard) if e.heard else -1
        rest = span[:at] + " " + span[at + len(e.heard) :] if at >= 0 else ""
        toks = _tokens(rest)
        while toks and toks[-1].key in _JOINER_EDGE:
            toks.pop()
        while toks and toks[0].key in _JOINER_EDGE:
            toks.pop(0)
        return " ".join(rest[t.start : t.end] for t in toks)

    said_as: dict[int, str] = {}
    for e in entries:
        if (m := linked(e)) is not None:
            said_as.setdefault(id(m), e.said or e.heard)
    shown: list[str] = []
    index_of: dict[int, int] = {}
    for e in entries:
        target = linked(e) or e
        if id(target) in index_of:
            continue
        name = _entry_shown(kind, target, text)
        said = [x for x in (said_as.get(id(target)), extra(target) if _taken(target) else "") if x]
        if said and kind == "medicines" and fold(" ".join(said)) != fold(name):
            name = f"{name} ({', '.join(said)})"
        same = next((k for k, x in enumerate(shown) if fold(name).startswith(fold(x))), None)
        if same is not None:
            shown[same] = name  # the same name again with the patient's word: the fuller one
            index_of[id(target)] = same
        elif name and not any(fold(x).startswith(fold(name)) for x in shown):
            shown.append(name)
            index_of[id(target)] = len(shown) - 1
        else:
            index_of[id(target)] = next(k for k, x in enumerate(shown) if fold(x).startswith(fold(name)))
    if not shown:
        return text
    #: Sim review r16 M6: where each parsed entry starts in ``text`` and the shown entry it is.
    shown_at = sorted(
        (e.start, index_of[id(linked(e) or e)]) for e in entries if id(linked(e) or e) in index_of
    )
    notes: list[str] = []
    attached: dict[int, list[str]] = {}
    for c0, c1, note in _list_notes_at(text, entries):
        # Sim review r16 M6: a medicine's own words ("akşamları", "kalp doktoru verdi") go with the entry
        # of their clause, else the nearest one said before them, so its attributes never read as another
        # medicine's; words said before any entry stay the list's note.
        inside = [k for a, k in shown_at if c0 <= a < c1]
        before = [k for a, k in shown_at if a < c0]
        target_index = inside[0] if inside else before[-1] if before else None
        if kind == "medicines" and target_index is not None:
            said = attached.setdefault(target_index, [])
            if note not in said:
                said.append(note)
        elif note not in notes:
            notes.append(note)
    for k, said in attached.items():
        name = shown[k]
        if name.endswith(")"):
            shown[k] = f"{name[:-1]}; {'; '.join(said)})"
        else:
            shown[k] = f"{name} ({'; '.join(said)})"
    return "; ".join([", ".join(shown), *notes])


# --------------------------------------------------------------------------- ICD-10 codes

# Letter names as said in Turkish ("je kırk beş", "ne on sekiz"); a single letter is itself.
_LETTER_NAMES = {
    "be": "B", "ce": "C", "de": "D", "fe": "F", "ge": "G", "he": "H", "je": "J", "ke": "K", "le": "L",
    "me": "M", "ne": "N", "pe": "P", "re": "R", "se": "S", "te": "T", "ve": "V", "ye": "Y", "ze": "Z",
}  # fmt: skip
# Words before a code that say it is one ("kodu E11", "tanım I10", "ICD J45").
_CODE_WORDS = frozenset("kod kodu kodum tani tanim tanisi teshis teshisim icd".split())
# A number followed by one of these is a time or an amount ("e 10 yıldır"), never a code.
_NOT_CODE_AFTER = (
    "yil",
    "sene",
    "gun",
    "ay",
    "hafta",
    "saat",
    "dakika",
    "kere",
    "kez",
    "defa",
    "tane",
    "yas",
)


def _letter(key: str) -> str | None:
    if len(key) == 1 and key.isalpha() and key.isascii() and key != "u":
        return key.upper()
    return _LETTER_NAMES.get(key)


def _icd_codes(toks: Sequence[_Tok]) -> list[tuple[int, int, str]]:
    """ICD-10 codes in ``toks`` as (first token, end token, "E11.9"). Typed ("E11", "e11.9", "I10"):
    any code of valid form. Said ("e on bir", "ı on", "je kırk beş", "E 11"): only a code the table maps
    (``icd10.condition_of``), at the start of a clause or after "kodu"/"tanı", and never a number
    followed by a time or amount word ("e 10 yıldır")."""
    keys = [t.key for t in toks]
    out: list[tuple[int, int, str]] = []
    i = 0
    while i < len(toks) - 1:
        letter = _letter(keys[i])
        nxt = toks[i + 1]
        if letter is None:
            i += 1
            continue
        glued = len(keys[i]) == 1 and toks[i].end == nxt.start and nxt.key[:1].isdigit()
        if glued:
            m = re.fullmatch(r"(\d{2})(?:[.,](\d{1,2}))?", nxt.key)
            if m:
                code = f"{letter}{m.group(1)}" + (f".{m.group(2)}" if m.group(2) else "")
                if valid_code(code):
                    out.append((i, i + 2, code))
                    i += 2
                    continue
            i += 1
            continue
        placed = toks[i].brk or (i and keys[i - 1] in _CODE_WORDS) or bool(out and out[-1][1] == i)
        got = _number(keys, i + 1) if placed else None
        if got is None or got[0] != int(got[0]) or not 0 <= got[0] <= 99:
            i += 1
            continue
        j = got[1]
        code = f"{letter}{int(got[0]):02d}"
        if j + 1 < len(keys) and keys[j] == "nokta" and keys[j + 1] in _ONES:
            code += f".{_ONES[keys[j + 1]]}"
            j += 2
        if j < len(keys) and keys[j].startswith(_NOT_CODE_AFTER):
            i += 1
            continue
        if condition_of(code) is not None:
            out.append((i, j, code))
            i = j
            continue
        i += 1
    return out


ListKind = Literal["medicines", "allergies", "conditions"]
_LIST_ITEMS: dict[str, ListKind] = {
    "medicine_list": "medicines",
    "current_medications": "medicines",
    "allergy_list": "allergies",
    "chronic_illness_list": "conditions",
}


def list_kind(item_id: str) -> ListKind | None:
    """Which list an item is (``medicine_list`` → medicines), or None for any other item."""
    return _LIST_ITEMS.get(item_id)


def parse_list(kind: ListKind, text: str, lexicon: Lexicons | None = None) -> list[Entry]:
    """Medicines against the medicine lexicon, allergies against the allergen and medicine lexicons,
    conditions against theirs."""
    if kind == "conditions":
        return parse_conditions(text, lexicon)
    return parse_allergies(text, lexicon) if kind == "allergies" else parse_medicines(text, lexicon)


#: Sim review r16 M4: folded words that deny having anything to list ("benim hastalığım yok ki",
#: "hiçbiri", "alerjim yoktur").
_LIST_DENIALS = frozenset("yok yoktur yoktu yokki hicbiri hicbirisi hicbiriyok".split())


def list_denied(kind: ListKind, text: str, lexicon: Lexicons | None = None) -> bool:
    """Sim review r16 M4: a reply to a list question that denies having anything to list ("ne
    hastalığı? benim hastalığım yok ki, sadece bu ellerdeki"): a no word ("yok", "hiçbiri") or a denied
    use ("kullanmıyorum"), and no entry the lexicon reads. The booth then records the list's parent
    as "no" and stores no list; never the denial as the list itself."""
    if not text.strip() or parse_list(kind, text, lexicon):
        return False
    words = [fold(w) for w in re.findall(r"[^\W\d_]+", text)]
    return any(w in _LIST_DENIALS for w in words) or denies_use(words)


# --------------------------------------------------------------------------- a name as the yes/no reply

#: The yes/no items that open a list when answered "yes" (the packs' triggers and precedence:
#: ``allergies`` → ``allergy_list``, ``current_medicines`` → ``medicine_list``, ``chronic_illness`` →
#: ``chronic_illness_list``; ``packages/protocols/tests/test_list_reply.py`` checks them against the packs).
LIST_OPENERS: dict[str, str] = {
    "allergies": "allergy_list",
    "current_medicines": "medicine_list",
    "chronic_illness": "chronic_illness_list",
}
#: Single-diagnosis yes/no items ("Size daha önce şeker hastalığı olduğu söylendi mi?") and the lexicon
#: condition each asks about: "diyabet", "E11", "e on bir" as the reply is yes plus that condition.
DIAGNOSIS_ITEMS: dict[str, str] = {"diabetes": "diabetes", "hypertension": "hypertension"}
#: A reply longer than this (words) is a sentence, never a bare name.
REPLY_MAX_WORDS = 14
#: Model-lane words: at most this many unknown words in an otherwise bare reply.
UNKNOWN_MAX_WORDS = 2

# Words a bare name may come with ("evet metformin", "parol kullanıyorum", "şekerim var", "penisilin
# alerjim var"): folded; a word starting with one of _FILLER_STARTS counts too.
_FILLER = frozenset(
    (
        "sey seyi seyy hani yani iste efendim valla vallahi abi abla hocam ee eee ii hmm "
        "evet var vardi bir bi de da ve ile bide birde bunu sunu sadece tek her gun hergun gunluk duzenli "
        "surekli devamli sabah aksam ogle gece sabahlari aksamlari geceleri ilac ilaci ilacim ilaclar "
        "ilaclarim hap hapi hapim tablet olarak icin yani su o bu ben benim bende hastaligi hastaligim "
        "hastasiyim hastayim rahatsizligi rahatsizligim kullaniyorum iciyorum aliyorum"
    ).split()
)
_FILLER_STARTS = ("ilac", "hap", "alerj", "hastalig", "hastasi")
#: Sim review r18 m2: who gave the medicine, folded ("aile hekimi … verdi", "doktor yazdı").
_PRESCRIBED = frozenset(
    "aile hekim hekimi hekimim doktor doktorum doktoru verdi verdiler yazdi yazdilar".split()
)


@dataclass(frozen=True)
class ListReply:
    """A yes/no reply that is only list entries ("metoklioprit" to "Düzenli kullandığınız bir ilaç var
    mı?"): the list item it opens, its kind and the entries read. Offered to the patient as "yes plus
    these"; nothing counts until they confirm (P2)."""

    item_id: str
    #: The list item the "yes" opens; None for a single-diagnosis item (``diabetes``: the reply names it).
    list_item_id: str | None
    kind: ListKind
    entries: tuple[Entry, ...]


def list_opener(item_id: str) -> tuple[str, ListKind] | None:
    """The list item a yes/no item opens and its kind (``current_medicines`` → ``medicine_list``,
    medicines), or None."""
    target = LIST_OPENERS.get(item_id)
    kind = list_kind(target) if target else None
    return (target, kind) if target and kind else None


# Stopped or used to ("bıraktım", "eskiden", "kestiler"): not a current medicine, never this path.
_STOPPED = ("birak", "eskiden", "kestim", "kestil", "kesti", "artik")


def _guarded(text: str, names: frozenset[str] = frozenset()) -> bool:
    """Words that keep the reply out of this path whatever names it holds: a negation ("yok",
    "kullanmıyorum", "değil"), occasional use ("ara sıra", "bazen", "lazım olunca": a no to the
    regular-use question, R7-m5), not knowing or a hedge ("bilmiyorum", "galiba"), someone else's
    medicine ("annem"), reported speech, or a question ("metformin mi?")."""
    from .understand import (
        _HEDGE_PHRASES,
        _NEG_HEDGES,
        _UNKNOWN_PHRASES,
        _find_phrase,
        _negations,
        _occasional,
        _other_voice,
        says_not_known,
        tokens,
    )

    if "?" in text:
        return True
    toks = [t for t in tokens(text) if t != "?"]
    if not toks or _occasional(toks) or _other_voice(toks) or says_not_known(text):
        return True
    # A name is never a negated verb ("kumadin" reads like "-madı"): the names' own words are skipped.
    if _negations([w for w in toks if w not in names]):
        return True
    if any(w in _NEG_HEDGES or _USE_DENIAL.match(w) or w.startswith(_STOPPED) for w in toks):
        return True
    return any(_find_phrase(toks, p) for p in (*_UNKNOWN_PHRASES, *_HEDGE_PHRASES))


def _filler(key: str) -> bool:
    from .understand import _USE_VERB

    return (
        key in _FILLER
        or key in _CODE_WORDS
        or key.startswith(_FILLER_STARTS)
        or bool(_USE_VERB.match(key))
        or key.isdigit()
    )


def list_reply(
    item_id: str, text: str, lexicon: Lexicons | None = None, language: str = "tr"
) -> ListReply | None:
    """``text`` as the reply to a list-opening yes/no item (:data:`LIST_OPENERS`) when it is only list
    entries, optionally with a dose, a frequency or a use verb ("metoklioprit", "parol 500 günde 2",
    "aspirin ve metformin kullanıyorum", "şekerim var"), else None.

    Never for a reply with a negation, occasional use, not knowing, a hedge, a relative, reported speech
    or a question (``_guarded``): "ilaç yok", "hiç kullanmıyorum", "ara sıra ağrı kesici" keep their
    reading. Every word must belong to an entry or be one a bare name comes with (``_FILLER``), and at
    least one entry must carry a lexicon name. Conditions are read in Turkish sessions only."""
    opener: tuple[str | None, ListKind] | None = list_opener(item_id)
    if opener is None and item_id in DIAGNOSIS_ITEMS:
        opener = (None, "conditions")
    if opener is None or not text.strip():
        return None
    list_item_id, kind = opener
    if kind == "conditions" and language != "tr":
        return None
    toks = _tokens(text)
    if not toks or len(toks) > REPLY_MAX_WORDS:
        return None
    entries = parse_list(kind, text, lexicon)
    if list_item_id is None and any(e.code != DIAGNOSIS_ITEMS[item_id] for e in entries):
        return None  # "E11" to the blood-pressure question names another condition: not this path
    names = frozenset(fold(w) for e in entries if e.name for w in e.heard.split())
    if _guarded(text, names):
        return None
    # A short name alone ("Yaz", "Etol") is too easily an everyday word: at least one name of 4+ letters.
    # A medicine class said as a phrase ("tansiyon hapı", "şeker ilacı", "kan sulandırıcı", sim review r8
    # F4) is a medicine too: an entry with no name, to confirm, correct or name.
    if not any(
        e.icd
        or e.drug_class == "insulin"
        or (kind == "medicines" and e.reason == "class_only" and e.drug_class)
        or (e.name and len(fold(e.heard).replace(" ", "")) >= 4)
        for e in entries
    ):
        return None
    if any(e.reason == "relative" for e in entries):
        return None
    keys = [t.key for t in toks]
    for k, t in enumerate(toks):
        inside = any(e.start <= t.start and t.end <= e.end for e in entries)
        # Sim review r18 C1: "kumadin dedim ya kalp için": the said filler ("dedim ya") and what the
        # medicine is for (one word before "için") come with a name; they are no other content.
        purpose = k + 1 < len(keys) and keys[k + 1] == "icin"
        # Sim review r18 m2: "aile hekimi augmentin verdi 2 gündür içiyorum": who prescribed it and for how
        # long come with a name the patient says they take.
        context = (
            t.key in _PRESCRIBED
            or _TIME_UNIT.match(t.key)
            or (t.key.isdigit() and k + 1 < len(keys) and _TIME_UNIT.match(keys[k + 1]))
        )
        if not inside and not _filler(t.key) and not _said_filler(keys, k) and not purpose and not context:
            return None
    return ListReply(item_id, list_item_id, kind, tuple(entries))


# A Turkish verb form (folded): "geldim", "gidiyorum", "çalışıyom", "bekliyorum" is never a name.
_VERB_FORM = re.compile(r"(?:[iu]yo|[iu]yor|yorum|[dt][iu]m|[dt][iu]k|m[iu]s|[ae]cak|[ae]cek|m[ae]k)\w{0,4}$")


def unknown_words(
    item_id: str, text: str, lexicon: Lexicons | None = None, language: str = "tr"
) -> list[str]:
    """The words of a bare reply to a list-opening yes/no item that the lexicon does not know
    ("xyzolex", "dolorex"): what the model lane may try to name, at most :data:`UNKNOWN_MAX_WORDS`.
    Empty when the reply is guarded (``_guarded``), names something already, has any other word than
    fillers (a sentence is never sent), or has a verb form. Conditions in Turkish sessions only."""
    opener = list_opener(item_id)
    if opener is None or (opener[1] == "conditions" and language != "tr"):
        return []
    toks = _tokens(text)
    if not toks or len(toks) > REPLY_MAX_WORDS or _guarded(text):
        return []
    if parse_list(opener[1], text, lexicon):
        return []
    words: list[str] = []
    for t in toks:
        if _filler(t.key):
            continue
        if len(t.key) < 5 or not _candidate(t.key) or _VERB_FORM.search(t.key):
            return []
        words.append(text[t.start : t.end])
    return words if 0 < len(words) <= UNKNOWN_MAX_WORDS else []


def _choices(kind: ListKind, lexicon: Lexicons | None, word: str = "") -> dict[str, list[str]]:
    """Display name → the phonetic keys it may be heard as (medicine: the name; condition: its
    one-word synonyms and its name). Revision 14: of the TİTCK list, only the names whose sound starts
    like ``word``'s."""
    lex = lexicon or load_lexicons()
    if kind == "conditions":
        return {
            c.display: [phonetic(c.display)] + [phonetic(" ".join(w)) for w in c.words]
            for c in lex.conditions.conditions
        }
    out: dict[str, list[str]] = {}
    names = [n for n in lex.medicines.names if not n.titck]
    for n in [*names, *lex.medicines.titck_near(word)]:
        if len(n.words) == 1:  # a brand alias adds its sound to the brand (revision 13)
            out.setdefault(n.display, []).append(phonetic(" ".join(n.words)))
    return out


def nearest_names(
    word: str, lexicon: Lexicons | None = None, limit: int = 20, kind: ListKind = "medicines"
) -> list[str]:
    """The lexicon's names closest to ``word`` (phonetic edit distance, then the name): the only names
    the model lane may choose from."""
    key = phonetic(word)
    ranked = sorted(
        _choices(kind, lexicon, word).items(),
        key=lambda kv: (min(edit_distance(key, k) for k in kv[1]), kv[0]),
    )
    return [display for display, _ in ranked[:limit]]


def plausible_name(word: str, name: str) -> bool:
    """Could ``name`` be how the patient meant ``word``? The same first two sounds and at most 45% of
    the letters different (the model lane's guard: "metoklioprit" is never offered as "metformin")."""
    a, b = phonetic(word), phonetic(name)
    if len(a) < 2 or len(b) < 2 or a[:2] != b[:2]:
        return False
    return edit_distance(a, b) <= 0.45 * max(len(a), len(b))


def model_entry(
    word: str, name: str | None, lexicon: Lexicons | None = None, kind: ListKind = "medicines"
) -> Entry:
    """The entry of words the model lane named: the lexicon's name when ``name`` is one and
    ``plausible_name`` for it (or, for a condition, one of its synonyms) — ``check``, reason ``model``;
    else the patient's own words, unverified (``check``, reason ``unverified``, no name): the model
    never adds a name of its own."""
    lex = lexicon or load_lexicons()
    base = Entry(
        said=word,
        heard=word,
        name=None,
        match="unknown",
        status="check",
        reason="unverified",
        end=len(word),
        tokens=tuple(fold(w) for w in word.split()),
    )
    if not name:
        return base
    if kind == "conditions":
        code = lex.conditions.code_of(name)
        cond = next((c for c in lex.conditions.conditions if c.code == code), None)
        if cond is None:
            return base
        heard_as = [cond.display, *(" ".join(w) for w in cond.words)]
        if not any(plausible_name(word, h) for h in heard_as):
            return base
        return replace(
            base,
            name=cond.display,
            code=cond.code,
            match="fuzzy",
            score=NEAR_SCORE,
            reason="model",
            suggestions=(cond.display,),
        )
    ingredient = lex.medicines.ingredient_of(name)
    if not ingredient or not plausible_name(word, name):
        return base
    display = next(n.display for n in lex.medicines.names if " ".join(n.words) == fold(name).strip())
    return replace(
        base,
        name=display,
        ingredient=ingredient,
        match="fuzzy",
        score=NEAR_SCORE,
        reason="model",
        suggestions=(display,),
    )


# --------------------------------------------------------------------------- speech confidence


def low_words(words: Iterable[Mapping[str, Any]], threshold: float = LOW_STT) -> frozenset[str]:
    """Folded heard words whose speech-to-text probability ``p`` is below ``threshold``."""
    out = set()
    for w in words:
        p = w.get("p")
        if isinstance(p, int | float) and not isinstance(p, bool) and p < threshold:
            for t in _tokens(str(w.get("w") or "")):
                out.add(t.key)
    return frozenset(out)


def apply_stt(entries: Sequence[Entry], low: Iterable[str]) -> list[Entry]:
    """A name heard with low speech-to-text confidence is checked, even when it matched exactly."""
    low_set = set(low)
    out = []
    for e in entries:
        if e.status == "ok" and low_set.intersection(e.tokens):
            e = replace(
                e, status="check", reason="stt", suggestions=e.suggestions or ((e.name,) if e.name else ())
            )
        out.append(e)
    return out


def numbers_unsure(text: str, low: Iterable[str]) -> bool:
    """Was a number of ``text`` heard with low speech-to-text confidence ("yüz yetmiş" for a height)?"""
    low_set = set(low)
    keys = [t.key for t in _tokens(text)]
    for i in range(len(keys)):
        got = _number(keys, i)
        if got is not None and low_set.intersection(keys[i : got[1]]):
            return True
    return False


# --------------------------------------------------------------------------- staff wording (Turkish)

#: Turkish unit names for the staff view (staff read Turkish; not patient-facing).
UNIT_TR = {
    "mg": "mg",
    "mcg": "mcg",
    "g": "g",
    "ml": "ml",
    "unit": "ünite",
    "tablet": "tablet",
    "capsule": "kapsül",
    "drop": "damla",
    "puff": "puf",
}
_WHEN_TR = {"morning": "sabah", "noon": "öğle", "evening": "akşam", "bedtime": "yatarken"}
_FOOD_TR = {
    "fasting": "aç karnına",
    "with_food": "tok karnına",
    "before_meal": "yemekten önce",
    "after_meal": "yemekten sonra",
}
_PER_TR = {"day": "günde", "week": "haftada", "month": "ayda"}


def _num_tr(v: int | float) -> str:
    return str(_num(float(v))).replace(".", ",")


def frequency_tr(freq: Mapping[str, Any] | None) -> str | None:
    """ "günde 2 kez · sabah, akşam · aç karnına" (staff view)."""
    if not freq:
        return None
    parts = []
    times, per = freq.get("times"), freq.get("per")
    if per and times:
        parts.append(f"{_PER_TR.get(per, per)} {times} kez")
    elif per == "day":
        parts.append("her gün")
    elif per:
        parts.append(_PER_TR.get(per, per))
    elif times:
        parts.append(f"{times} kez")
    if freq.get("every_other_day"):
        parts.append("gün aşırı")
    when = [_WHEN_TR.get(w, w) for w in freq.get("when") or []]
    if when:
        parts.append(", ".join(when))
    if freq.get("food"):
        parts.append(_FOOD_TR.get(freq["food"], freq["food"]))
    if freq.get("as_needed"):
        parts.append("gerektiğinde")
    return " · ".join(parts) or None


#: Staff only (sim review r12 M5): after the names of an ambiguous fuzzy medicine match.
AMBIGUOUS_TR = "(doğrulayınız)"


def lexicon_named_text(text: str, lexicon: Lexicons | None = None) -> str:
    """Sim review r14 m7: a medicine list's text with each name the reader takes as the lexicon writes it
    ("tansiyon hapı bir de ator" → "tansiyon hapı bir de Ator", "majesik" → "Majezik"): a name said
    exactly (only its spelling or letter case differs, never a Turkish ending cut off) or heard as the
    lexicon's own sound (``ok``). A name only close to one (``check``: "ventalin") or ambiguous stays as
    the patient said it. Every other word unchanged."""
    if not text.strip():
        return text
    shown: list[str] = []
    pos = 0
    for e in parse_medicines(text, lexicon):
        if not e.name or e.reason == "ambiguous" or e.start < pos or not e.heard:
            continue
        if e.match == "exact":
            if fold(e.heard) != fold(e.name) or e.heard == e.name:
                continue
        elif not (e.match == "fuzzy" and e.status == "ok"):
            continue
        at = text.find(e.heard, e.start, e.end)
        if at < 0:
            continue
        shown += [text[pos:at], e.name]
        pos = at + len(e.heard)
    return "".join([*shown, text[pos:]])


def entry_line_tr(entry: Mapping[str, Any]) -> str:
    """ "Glifor (metformin) 1000 mg · günde 2 kez" for staff; the patient's words when nameless. An
    allergy carries its category ("Domates (pamador) · besin"). A fuzzy name as close to two or more
    lexicon names that nobody confirmed names them all for staff to check ("Glucobay / Glucophage?
    (doğrulayınız)", sim review r12 M5), never only the first."""
    name = entry.get("name") or entry.get("said") or ""
    ing = entry.get("ingredient")
    suggestions = [str(s) for s in entry.get("suggestions") or () if s]
    if (
        entry.get("match") == "fuzzy"
        and len(suggestions) > 1
        and entry.get("decision") in (None, "unconfirmed")
    ):
        name, ing = f"{' / '.join(dict.fromkeys(suggestions))}? {AMBIGUOUS_TR}", None
    if entry.get("code") and entry.get("category") and entry.get("name"):
        name = allergen_display(str(name), entry.get("said"))
    text = f"{name} ({ing})" if ing and fold(str(ing)) != fold(str(name)) else str(name)
    dose = entry.get("dose")
    if isinstance(dose, int | float) and not isinstance(dose, bool):
        unit = UNIT_TR.get(str(entry.get("unit")), "") if entry.get("unit") else ""
        text += f" {_num_tr(dose)}{' ' + unit if unit else ''}"
    if entry.get("icd"):
        text += f" (ICD-10 {entry['icd']})"
    if entry.get("uncertain") and AMBIGUOUS_TR not in text:
        # Sim review r14 M8: a hedged name ("belok galiba") is checked by staff, with the list's own note.
        text = f"{text} {AMBIGUOUS_TR}"
    freq = frequency_tr(entry.get("frequency"))
    text = f"{text} · {freq}" if freq else text
    category = CATEGORY_TR.get(str(entry.get("category")))
    return f"{text} · {category}" if category else text


# --------------------------------------------------------------------------- told derivations (r9)

#: Drug classes of the signed lexicon that are treatment for diabetes (sim review r9 M10: "şekerim var
#: … metformin" left diabetes "Sorulmadı"). A told medicine of these classes tells diabetes "yes",
#: pending like every told fact (P2), checked by the patient at the end.
DIABETES_CLASSES = frozenset({"antidiabetic", "insulin"})


def _named_entries(text: str, lexicon: Lexicons | None) -> list[Entry]:
    """The entries of ``text`` named for sure: a lexicon name said exactly or a class phrase ("tansiyon
    hapı", "ağrı kesici"); never a fuzzy guess or an unknown word."""
    return [e for e in parse_medicines(text, lexicon) if e.match == "exact" or e.reason == "class_only"]


def medicine_classes(text: str, lexicon: Lexicons | None = None) -> frozenset[str]:
    """The drug classes of the medicines ``text`` names for sure (``_named_entries``)."""
    return frozenset(e.drug_class for e in _named_entries(text, lexicon) if e.drug_class)


def medicine_note_names(text: str, lexicon: Lexicons | None = None) -> list[str]:
    """What ``text`` names, for a staff note ("Ara sıra: ağrı kesici", sim review r9 M7): the lexicon
    name of an exact match, the words of a class phrase as said; in the order said, once each."""
    out: list[str] = []
    for e in _named_entries(text, lexicon):
        name = e.name if e.match == "exact" and e.name else (e.heard or e.said).strip()
        if name and name.casefold() not in {n.casefold() for n in out}:
            out.append(name)
    return out
