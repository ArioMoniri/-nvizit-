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
import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from functools import lru_cache
from importlib import resources
from pathlib import Path
from typing import Any, Literal

import yaml

from .understand import KIN, edit_distance, reported_speech

__all__ = [
    "LOW_STT",
    "MIN_SCORE",
    "OK_SCORE",
    "SIGNOFF_FIELDS",
    "UNITS",
    "ConditionLexicon",
    "Entry",
    "LexiconError",
    "Lexicons",
    "MedicineLexicon",
    "apply_stt",
    "default_lexicon_dir",
    "denies_use",
    "entry_line_tr",
    "fold",
    "frequency_tr",
    "list_kind",
    "load_lexicons",
    "low_words",
    "numbers_unsure",
    "parse_conditions",
    "parse_list",
    "parse_medicines",
    "phonetic",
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


def phonetic(word: str) -> str:
    """A name as it sounds to a Turkish ear ("Coumadin" → "kumadin", "Cymbalta" → "simbalta",
    "Xanax" → "ksanaks"): the key fuzzy matching compares."""
    w = fold(word).replace(" ", "").replace("-", "")
    for a, b in _PHONETIC:
        w = w.replace(a, b)
    w = re.sub(r"y(?![aeiou])", "i", w)
    w = re.sub(r"c(?=[ei])", "s", w).replace("c", "k")
    return re.sub(r"(.)\1+", r"\1", w)


# --------------------------------------------------------------------------- lexicons


@dataclass(frozen=True)
class _Name:
    display: str
    ingredient: str
    cls: str
    words: tuple[str, ...]  # folded
    key: str  # phonetic key of the whole name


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
    names: tuple[_Name, ...]
    hints: tuple[_Hint, ...]
    ingredients: tuple[str, ...]
    #: The sign-off record (``role``, ``recorded_by``, ``at``, ...) of a signed lexicon; None for a draft.
    signoff: Mapping[str, Any] | None = field(default=None, hash=False)

    @property
    def size(self) -> int:
        return len(self.ingredients)

    def ingredient_of(self, name: str) -> str | None:
        """The active ingredient of a lexicon name (brand, alias or ingredient), or None."""
        key = fold(name).strip()
        for n in self.names:
            if " ".join(n.words) == key:
                return n.ingredient
        return None


@dataclass(frozen=True)
class _Condition:
    code: str
    display: str
    words: tuple[tuple[str, ...], ...]  # each synonym, folded words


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


@dataclass(frozen=True)
class Lexicons:
    medicines: MedicineLexicon
    conditions: ConditionLexicon

    @property
    def version(self) -> str:
        """``medicines_tr@<v>+conditions_tr@<v>``: what an answer's event records (P15)."""
        return f"medicines_tr@{self.medicines.version}+conditions_tr@{self.conditions.version}"


def default_lexicon_dir() -> Path:
    """``content/lexicon`` of this checkout (tests, evals and the dev server)."""
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "content" / "lexicon").is_dir():
            return parent / "content" / "lexicon"
    return Path("content/lexicon")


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
    names: list[_Name] = []
    seen: dict[tuple[str, ...], str] = {}
    ingredients: list[str] = []
    for i, ing in enumerate(data.get("ingredients") or []):
        _require(isinstance(ing, Mapping), f"ingredients[{i}]: a mapping")
        name, cls = ing.get("name"), ing.get("class")
        _require(isinstance(name, str) and bool(name.strip()), f"ingredients[{i}]: name")
        _require(cls in classes, f"ingredients[{i}] {name}: class {cls!r} not in classes")
        _require(name not in ingredients, f"ingredients: {name} twice")
        ingredients.append(name)
        for kind in ("aliases", "brands"):
            _require(isinstance(ing.get(kind, []), list), f"{name}: {kind} must be a list")
        for display in [name, *ing.get("aliases", []), *ing.get("brands", [])]:
            _require(isinstance(display, str) and bool(display.strip()), f"{name}: empty name")
            words = _words(display)
            if words in seen and seen[words] != name:
                raise LexiconError(f"{display}: maps to both {seen[words]} and {name}")
            seen[words] = name
            names.append(_Name(display, name, str(cls), words, phonetic(display)))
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
        out.append(_Condition(code, name, words))
    _require(bool(out), "conditions: empty")
    return ConditionLexicon(version, status, hashlib.sha256(raw).hexdigest(), tuple(out), signoff)


@lru_cache(maxsize=8)
def _load(directory: str) -> Lexicons:
    root = Path(directory)
    return Lexicons(_medicines(root / "medicines_tr.yaml"), _conditions(root / "conditions_tr.yaml"))


def load_lexicons(directory: str | Path | None = None) -> Lexicons:
    """Both lexicons of ``directory`` (default :func:`default_lexicon_dir`), validated, cached."""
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
        elif k.startswith(_AS_NEEDED) or (k in {"ara", "arada"} and nxt in {"sira", "bir"}):
            as_needed = True
            used.add(i)
        elif k in _NOW_AND_THEN and not (k == "arada" and n > 0 and keys[pos[n - 1]] == "bu"):
            # "ağrı kesici içiyom arada", "bazen parol" (sim review r6, R6-M4); not "bu arada" (by the way)
            as_needed = True
            used.add(i)
        else:
            for stem, code in _WHEN:
                if k.startswith(stem):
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
    reason: str | None = None  # fuzzy | ambiguous | stt | class_only | no_name | not_in_lexicon | relative
    drug_class: str | None = None
    suggestions: tuple[str, ...] = ()
    start: int = 0
    end: int = 0
    heard: str = ""  # the words of the name itself ("metformil", "tansiyon hapı")
    tokens: tuple[str, ...] = field(default=(), repr=False)

    def as_dict(self) -> dict[str, Any]:
        return {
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


def _candidate(key: str) -> bool:
    """Could ``key`` be a name the lexicon does not spell the same way?"""
    if len(key) < 4 or key.isdigit() or key in _SHORT_STOP or _unit(key) is not None:
        return False
    if key in _ONES or key in _TENS or key in {"yuz", "bin", "bucuk", "yarim", "ceyrek"}:
        return False
    if key.startswith(_NOT_NAME) or KIN.match(key):
        return False
    return key not in _common_words()


def _limit(n: int) -> int:
    return 0 if n <= 4 else 1 if n <= 6 else 2


def _score(word: str, name: str) -> float:
    """1 for the same folded word, 0.95 for the same sound, else 1 - distance/length; 0 past the
    per-length limit."""
    if word == name:
        return 1.0
    a, b = phonetic(word), phonetic(name)
    if a == b:
        return 0.95
    d = edit_distance(a, b)
    if d > _limit(len(b)) or abs(len(a) - len(b)) > _limit(len(b)):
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


_DONT_KNOW_NAME = re.compile(
    r"\b(?:adini|adi|ismini|ismi|isim)\b(?:\s+\w+){0,2}?\s+"
    r"(?:bilmiyo\w*|bilmem|hatirlamiyo\w*|hatirlamam|aklimda\s+degil|unuttum)"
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
        if a.reason == "relative":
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
        out[same] = replace(
            better,
            dose=o.dose if o.dose is not None else e.dose,
            unit=o.unit if o.dose is not None else e.unit,
            frequency=o.frequency or e.frequency,
            said=f"{o.said} {e.said}".strip() if o.end < e.start else o.said,
            start=min(o.start, e.start),
            end=max(o.end, e.end),
            tokens=o.tokens + e.tokens,
        )
    return out


def parse_medicines(text: str, lexicon: Lexicons | None = None) -> list[Entry]:
    """The medicines (or drug allergies) of ``text``, in the order said. See the module docstring."""
    lex = (lexicon or load_lexicons()).medicines
    toks = _tokens(text)
    keys = [t.key for t in toks]
    anchors: list[_Anchor] = []
    used: set[int] = set()
    # 1. Lexicon names said exactly (longest first; the last word may carry a Turkish ending).
    for i in range(len(toks)):
        if i in used:
            continue
        best: _Name | None = None
        for nm in lex.names:
            m = len(nm.words)
            if i + m > len(toks) or any(k in used for k in range(i, i + m)):
                continue
            if all(keys[i + q] == nm.words[q] for q in range(m - 1)) and _with_suffix(
                keys[i + m - 1], nm.words[-1]
            ):
                if best is None or m > len(best.words):
                    best = nm
        if best is not None:
            m = len(best.words)
            anchors.append(_Anchor(i, i + m, best.display, best.ingredient, best.cls, "exact", 1.0))
            used.update(range(i, i + m))
    # 2. Class words instead of a name ("tansiyon hapı", "ağrı kesici", "insülin").
    for h in sorted(lex.hints, key=lambda h: -len(h.words)):
        m = len(h.words)
        for i in range(len(toks) - m + 1):
            if any(k in used for k in range(i, i + m)):
                continue
            if not all(_with_suffix(keys[i + q], h.words[q]) for q in range(m)):
                continue
            j = i + m
            if h.cue:
                if j >= len(toks) or not keys[j].startswith(("ilac", "hap", "igne", "tablet", "sprey")):
                    continue
                j += 1
            elif j < len(toks) and keys[j].startswith(("ilac", "hap", "igne")):
                j += 1
            anchors.append(_Anchor(i, j, None, None, h.cls, "unknown", 0.0, "class_only"))
            used.update(range(i, j))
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
    # A class word right next to a name of that class says what the name is ("Yasmin doğum kontrol
    # hapı"), never a second medicine.
    named = [a for a in anchors if a.name is not None]
    anchors = [
        a
        for a in anchors
        if a.name is not None
        or not any(
            n.cls == a.cls
            and (n.j <= a.i <= n.j + 1 or a.j <= n.i <= a.j + 1)
            and not any(toks[k].brk for k in range(min(n.j, a.j), max(n.i, a.i) + 1) if k < len(toks))
            for n in named
        )
    ]
    # 3. A name heard or spelled a little differently ("metformil", "kumadin").
    singles = [(" ".join(n.words), n.display, n.ingredient, n.cls) for n in lex.names if len(n.words) == 1]
    cls_of = {n.ingredient: n.cls for n in lex.names}
    for i, k in enumerate(keys):
        if i in used or not _candidate(k):
            continue
        score, close = _fuzzy(k, singles)
        if not close:
            continue
        ingredients = list(dict.fromkeys(c[2] for c in close))
        top = close[0]
        reason = "ambiguous" if len(ingredients) > 1 else None if score >= OK_SCORE else "fuzzy"
        suggestions = tuple(dict.fromkeys(c[1] for c in close))[:4]
        anchors.append(
            _Anchor(
                i,
                i + 1,
                top[1],
                top[2],
                cls_of.get(top[2] or ""),
                "fuzzy",
                score,
                reason,
                suggestions if reason else (),
            )
        )
        used.add(i)
    # 4. "Adını bilmiyorum" in a clause with no medicine: an entry without a name.
    for c0, c1 in _clauses(toks):
        if any(c0 <= a.i < c1 for a in anchors) or not _DONT_KNOW_NAME.search(" ".join(keys[c0:c1])):
            continue
        before = [a for a in anchors if a.j <= c0]
        if before and max(before, key=lambda a: a.j).name is None:
            continue  # "tansiyon hapı, ama adını bilmiyorum": about the nameless entry just said
        c0 = _lead(keys, c0, c1)
        anchors.append(_Anchor(c0, c1, None, None, None, "unknown", 0.0, "no_name"))
        used.update(range(c0, c1))
    # 5. A word the lexicon does not know, said with a dose ("Xyzol 20 mg"): kept as said.
    for i, k in enumerate(keys):
        if i in used or not _candidate(k) or i + 1 >= len(keys):
            continue
        got = _number(keys, i + 1)
        if got is not None and got[1] <= len(keys):
            anchors.append(_Anchor(i, i + 1, None, None, None, "unknown", 0.0, "not_in_lexicon"))
            used.add(i)
    kept = _not_denied_after(keys, toks, _not_someone_elses(keys, toks, anchors))
    return _entries_from(text, toks, kept, with_dose=True)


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
    if not any(KIN.match(w) for w in words) and not reported_speech(words):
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
        if a.match != "unknown" and any(w in _NEGATED for w in after):
            continue
        kept.append(a)
    return _entries_from(text, toks, _not_someone_elses(keys, toks, kept), with_dose=False)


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
    """Medicines and drug allergies against the medicine lexicon, conditions against theirs."""
    return parse_conditions(text, lexicon) if kind == "conditions" else parse_medicines(text, lexicon)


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


def entry_line_tr(entry: Mapping[str, Any]) -> str:
    """ "Glifor (metformin) 1000 mg · günde 2 kez" for staff; the patient's words when nameless."""
    name = entry.get("name") or entry.get("said") or ""
    ing = entry.get("ingredient")
    text = f"{name} ({ing})" if ing and fold(str(ing)) != fold(str(name)) else str(name)
    dose = entry.get("dose")
    if isinstance(dose, int | float) and not isinstance(dose, bool):
        unit = UNIT_TR.get(str(entry.get("unit")), "") if entry.get("unit") else ""
        text += f" {_num_tr(dose)}{' ' + unit if unit else ''}"
    freq = frequency_tr(entry.get("frequency"))
    return f"{text} · {freq}" if freq else text
