"""Deterministic understanding of a short typed or spoken answer, before any model. tr first; en/ar/ru basics.

BLUF: ``understand(item, text)`` reads one reply to one scripted question and returns either a meta
intent ("why are you asking?", "I did not understand", "repeat", "stop") or candidate
values with a ``confidence``. It never records anything: the booth shows or applies a candidate only
through ``POST /answers``, so triage still runs on confirmed answers only (safety property P2). When it
returns nothing the caller may ask the model lane; when that is unavailable the booth asks again.

Rules, all on case- and diacritic-folded text (Turkish İ/ı aware: "GÜNDÜR", "gundur" and "gündür" are
the same word):

* Typos: a word matches a known word (unit, number word, option label word, intent word) at edit
  distance ≤ 1 when the known word has ≥ 4 letters and ≤ 2 when it has ≥ 8; shorter words must match
  exactly (or as stem + a known Turkish suffix). A typo-corrected match is ``needs_check``.
* Durations: a number (digits or words, "yarım", "bir buçuk", "birkaç") before a unit (saat, gün,
  hafta, ay, yıl/sene, with -dür/-dir/-den beri/önce …), or a relative word (bugün, bu sabah, dün,
  evvelsi gün, geçen hafta/ay/yıl). Onset buckets (``ONSET_RULE``): under one day → ``today``;
  one day ("dün", "1 gündür"; pack revision 17, sign-off item 10) → ``yesterday``; 2–6 days →
  ``few_days``; 7–27 days → ``weeks``; 28 days or more, any months or years → ``months``.
  Exactly 7 or 28 days, 24 hours or more, and explicit ranges ("1-2 hafta") are ``needs_check``; a
  range that spans two buckets returns both for the patient to choose.
* Yes/no/unknown, colloquial and ASCII ("evt", "hı hı", "yoq", "bilmiyom", "ağrım yok" → no). A negated
  verb that is the symptom ("nefes alamadım") is never a no; a described event with "şimdi/şu an/artık …
  yok" or "geçti" is no answer; "şimdi yok" to a past-event question ("… oldu mu?") without an explicit
  past denial ("hiç olmadı") is no answer. Those are typed abstentions (``Understanding.abstain``): the
  caller asks again and never lets the model lane or the keyword reader answer instead. An item term
  (``item_vocab``: label words and stems, shared with the inference guards) in an affirmative verb form
  whose only negation is a "şu an … yok" is a checked yes ("merdivende sıkışıyor, şu an yok"), and so is a
  leading dialect "he" with more words and no negation. "dedim ya/söyledim" with more content, frequency
  ("bazen", "arada bir") and hearsay ("diyorlar") are ``needs_check``. Polarity safety (sim-review r3):
  "mafi/ma fi/yoktur" are a no; an explicit yes with "geçti/bu sabah/düzeldi" to a past-event or red-flag
  question is a checked yes; a no then "sadece/ama …" with the item affirmed is a checked yes (only a
  verb: abstain), never a no; clauses are split at ". , ? ama ancak" and, when the whole reply gives no
  reading, the clause naming the item (else the first) decides if the others are about something else;
  hedges ("herhalde", "sanmıyorum") make a stated yes/no ``needs_check``. A reply restating an item
  answered before is ``Understanding.corrects_item``, never an answer to this one: only the item's own
  term, a polarity word and "dedim" in that order ("ateş yok dedim"), never a time clause ("ateşi
  düşünce oynuyo dedim ya", sim-review r5 R5-M2).
* Red flags (sim-review r5, R5-C1): a clause that says one of the flag's own cues (``ItemTerms.cues``,
  the department decision table's alert cues, and ``item_vocab.RED_FLAG_CUES``: melena is "kömür gibi",
  "katran", "kapkara", "dışkım siyahtı") with no negation after it is a checked yes, whatever another
  clause denies ("kan görmedim, dışkım kömür gibiydi"). A red flag with no cue never takes a "no" from a
  denial beside other content ("ateşim yok, ama boynum kaskatı"): it abstains (``episodic``).
* Numbers and scales: one number is ``confident``; a range ("8-9 arası") returns both, upper end first
  (what a signed ``gte`` rule reads, sim review r11b C1), ``needs_check``; several numbers on a scale
  ("şimdi 0, merdivende 5-6") return the highest first, ``needs_check``; a "0" only inferred from "şimdi
  yok" comes after any number said (r11b m2). A days/weeks item takes the number said with its own unit
  word; another unit is converted (2 ay → 8 hafta) or dropped, never read as the item's unit (r11b C1).
* Polarity (sim review r11b): a reply that starts with an explicit yes is never a "no" (C2); a "farklı mı /
  yeni mi" question takes "hiç olmamıştı / ilk defa" as yes; a leading explicit no followed only by other
  content is a checked no, the episodic abstention kept when the item is affirmed for another time (M5).
* Choices: the folded option text said in full is ``confident``; said with a typo, ``needs_check``; a
  multi-choice option named only by a word no other option has ("tansiyon"), ``needs_check``.
* Someone else's or a negated history (sim-review r4, R4-C1) is never the patient's own: a multi-choice
  reply's clause with a relative (``KIN``: "babam şeker var", "annemde tansiyon var") or a "never told"
  verb ("bana söylenmedi"), and an option negated after it in its clause ("şeker hastalığı yok"), are set
  aside; what is left is read, ``needs_check``, and nothing left is an abstention (``other_person``,
  ``negated_option``). A yes/no reply's relative clause is set aside the same way; "söylenmedi" makes a
  reading ``needs_check``. The patient's own words win (r5, R5-M3): in a clause that also names a
  relative, the words from a self marker ("bende", "benim", "ben de") to the next relative word are
  kept and read, ``needs_check`` ("babam gibi bende de şeker var" is the patient's diabetes).
  "yok … bilmiyorum" is a checked no, never a confident unknown (R4-m1). A neighbour ("komşu …") is
  someone else too, and so is reported speech (r6, R6-M4: "o da demir hapı mı içiyon dedi", a
  "dedi/diyor/demiş/sordu" with a second-person verb or a "mı" question): set aside like a relative.
* Regular use (``current_medicines``, r6 R6-M3): a medicine named with a use verb in the patient's own,
  non-negated clause is a checked yes ("dedim ya tansiyon hapı içiyorum"), never an abstention.
* Intents: one-word phrases need the exact word (+ suffix); a clear yes/no with "why are you asking?"
  returns the answer (``needs_check``) and the intent together.

* Sim review r23 (``_r23``, over every reading above): a red flag said with a negated verb that is the
  symptom ("hiç kıpırdamıyo": ``item_vocab.NEGATED_SYMPTOM_CUES``) is a checked yes; a "no" against the
  story's own alert cue (``ItemTerms.story_alert``) is read only from a bare no word; a yes to a told
  number check is the told value; "bilmiyorum" with content after it is checked; "birden değil" to a
  "birden …?" question is a checked no (never on a red flag); "ilk hamileliğim" is 1, "hiç" to "kaç kez
  …?" is 0; in a proxy session (``ItemTerms.proxy``) the relative written for is the patient.

* On-site round 17 (``_s17``, yes/no items, over every reading above): a colloquial denial ("olmaz öyle
  şey", "yok öyle bir şey", "katiyen", "ne gezer") is a checked no, and beside a yes it is no reading
  (``mixed_parts``); a narrative about something else with a stray "vardı" / "yoktu" / "doğru"
  (``off_topic_narrative``: no item, symptom, body or first-person word) and a change said of something
  else ("gözlük numaram değişti") are no answer; the last sentence opened by an explicit "Hayır" /
  "Evet" wins over stray words before it. A question put back to the staff is the caller's
  (``dialogue.question_back``).

Red-flag items are never ``confident``: the patient always confirms them explicitly.
"""

from __future__ import annotations

import itertools
import math
import re
from collections.abc import Sequence
from dataclasses import dataclass, field, replace
from typing import Any, Literal

from . import item_vocab
from .answer_support import (
    CONTRAST_WORDS,
    PHRASE_ALIAS_ITEMS,
    TR_AFFIRM_VERB,
    ItemTerms,
    count_follows,
    cue_stands,
    denial_of_another,
    fold,
    leads_with_yes,
    mirror_codes,
    posture_codes,
    posture_sides,
    posture_time_spans,
    side_filter,
    time_window_question,
    tr_negative_verb,
)
from .item_vocab import (
    ALARM_STEMS,
    ITEM_SYNONYMS,
    NEGATED_SYMPTOM_CUES,
    NEGATED_SYMPTOM_PHRASES,
    OTHER_TOPIC_STEMS,
    OTHER_TOPIC_WORDS,
    REASSURE_CUES,
    RED_FLAG_CUES,
    RED_FLAG_GUARDS,
    RELIEF_CONTEXT_STEMS,
    RELIEF_NO_ITEMS,
    REPLY_SYMPTOM_CUES,
    REPLY_UNSURE,
    YES_CUES,
    fever_simile_spans,
    yes_cue_missing,
)
from .item_vocab import term_score as _term_score
from .item_vocab import term_word as _term_word
from .normalise_tr import FIRST_PERSON_VERB, collapse_repeats, respell_folded, stem_said

__all__ = [
    "fall_only_denied",
    "injury_denied",
    "partial_options",
    "ANSWER_WITH_INTENT",
    "INTENTS",
    "Abstain",
    "ONSET_RULE",
    "PREMISE_DENIED",
    "Premise",
    "Duration",
    "Understanding",
    "Understood",
    "bounded_number",
    "flank_word_spans",
    "bare_flank_said",
    "low_urine_named",
    "low_urine_said",
    "loss_of_function_said",
    "negated_symptom_said",
    "off_topic_narrative",
    "slang_denial",
    "symptom_clause_said",
    "number_words_kept",
    "detect_intent",
    "edit_distance",
    "onset_buckets",
    "duration_groups",
    "first_duration",
    "parse_duration",
    "premise_label",
    "presupposition",
    "proxied_relative",
    "reported_speech",
    "says_not_known",
    "strip_said_words",
    "symptom_negative",
    "threshold_words_kept",
    "tokens",
    "understand",
    "yes_no_reply",
]

Confidence = Literal["confident", "needs_check"]
INTENTS = ("why_asked", "not_understood", "repeat", "stop")
# The patient corrects the booth: the question's premise is denied or an earlier complaint restated
# ("basim agriyo dedim belim degil" to "Bel ağrınızla birlikte …"). Read by the rules only (never the
# model lane); ``Understanding.premise`` says what (``_premise``).
PREMISE_DENIED = "premise_denied"
ONSET_RULE = (
    "today: < 1 day; yesterday: 1 day; few_days: 2-6 days; weeks: 7-27 days; "
    + "months: >= 28 days, months, years"
)

_TOK = re.compile(r"\d+(?:[.,]\d+)?|[^\W\d_]+|\?")
_APOSTROPHE = re.compile(r"(?<=[^\W\d_])['`](?=[^\W\d_])")


def tokens(text: str) -> list[str]:
    """Folded words and numbers ("6'dır" → ["6", "dir"], "1,5" → ["1.5"]); a "?" is kept as a token.
    Stretched letters are shortened ("evettt" → "evet", sim review r8 F4: ``collapse_repeats``)."""
    folded = collapse_repeats(_APOSTROPHE.sub("", fold(text)))  # "don't" → "dont"; "6'dır" keeps its split
    # r11b M2: a misspelt medical stem ("kolestrol") reads as the standard one everywhere.
    return [respell_folded(t.replace(",", ".")) for t in _TOK.findall(folded)]


def edit_distance(a: str, b: str) -> int:
    """Optimal string alignment distance (insert, delete, substitute, swap two neighbours)."""
    prev2: list[int] = []
    prev = list(range(len(b) + 1))
    for i in range(1, len(a) + 1):
        cur = [i] + [0] * len(b)
        for j in range(1, len(b) + 1):
            cost = 0 if a[i - 1] == b[j - 1] else 1
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + cost)
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                cur[j] = min(cur[j], prev2[j - 2] + 1)
        prev2, prev = prev, cur
    return prev[len(b)]


def _limit(known: str) -> int:
    return 2 if len(known) >= 8 else 1 if len(known) >= 4 else 0


def _close(word: str, known: str) -> int | None:
    """0 for the same word, the distance for a tolerated typo, None otherwise."""
    if word == known:
        return 0
    limit = _limit(known)
    if not limit or abs(len(word) - len(known)) > limit or word.isdigit():
        return None
    d = edit_distance(word, known)
    return d if d <= limit else None


# Turkish endings on a unit or number word, folded ("gün-dür", "hafta-dan", "ay-lar-dır", "iki-den").
_NUM_SUFFIXES = frozenset("dir dur tir tur den dan ten tan de da te ta".split())
_TR_SUFFIXES = (
    _NUM_SUFFIXES
    | frozenset(
        "lerdir lardir ler lar lerce larca luk luktur lik liktir dur e a i u si su ye ya yi yu".split()
    )
    | {""}
)

# --------------------------------------------------------------------------- numbers

_UNITS_W: dict[str, int] = {}
_TEENS_W: dict[str, int] = {}
_TENS_W: dict[str, int] = {}
for _words, _vals, _table in (
    ("sifir bir iki uc dort bes alti yedi sekiz dokuz", range(10), _UNITS_W),
    ("zero one two three four five six seven eight nine", range(10), _UNITS_W),
    ("ноль один два три четыре пять шесть семь восемь девять", range(10), _UNITS_W),
    ("_ одна две трех четырех пяти шести семи восьми девяти", range(10), _UNITS_W),
    ("_ одну двух", range(3), _UNITS_W),
    ("_ одного", range(2), _UNITS_W),
    ("صفر واحد اثنين ثلاثه اربعه خمسه سته سبعه ثمانيه تسعه", range(10), _UNITS_W),
    ("_ واحده اثنان ثلاث اربع خمس ست سبع ثماني تسع", range(10), _UNITS_W),
    (
        "ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen",
        range(10, 20),
        _TEENS_W,
    ),
    (
        "десять одиннадцать двенадцать тринадцать четырнадцать пятнадцать шестнадцать семнадцать "
        "восемнадцать девятнадцать",
        range(10, 20),
        _TEENS_W,
    ),
    ("عشره", range(10, 11), _TEENS_W),
    ("_ عشر", range(9, 11), _TEENS_W),
    ("on yirmi otuz kirk elli altmis yetmis seksen doksan", range(10, 100, 10), _TENS_W),
    ("_ twenty thirty forty fifty sixty seventy eighty ninety", range(10, 100, 10), _TENS_W),
    (
        "_ двадцать тридцать сорок пятьдесят шестьдесят семьдесят восемьдесят девяносто",
        range(10, 100, 10),
        _TENS_W,
    ),
    ("_ عشرين ثلاثين اربعين خمسين ستين سبعين ثمانين تسعين", range(10, 100, 10), _TENS_W),
):
    for _w, _v in zip(_words.split(), _vals, strict=False):
        if _w != "_":
            _table[_w] = _v
_HUNDRED = {"yuz", "hundred", "сто", "مئه", "مايه"}
_HALF_WORDS = {"yarim": 0.5, "half": 0.5, "полчаса": 0.5, "пол": 0.5, "نصف": 0.5}
_ONE_AND_HALF = {"полтора", "полторы"}
_PLUS_HALF = {"bucuk", "half", "половиной", "ونصف", "نصف"}
_AND = {"and", "и", "و"}
_FEW = {"birkac", "kac", "few", "several", "несколько", "нескольких", "بضع", "بضعه", "عده"}
_COUPLE = {"couple", "пару", "пара"}
# "bir/bi" before "şey" is the article of "a thing" (sim review r9, M3).
_A_THING = frozenset({"bir", "bi"})
# Words that only say "a/one" before a unit: "a week", "an hour".
_ARTICLE_ONE = {"a", "an"}


@dataclass(frozen=True)
class _Num:
    value: float
    start: int
    end: int  # exclusive token index
    typo: bool = False


def _word_value(word: str, typo_ok: bool) -> tuple[int, str, bool, bool] | None:
    """(value, class, typo, suffixed) of one number word; a Turkish case ending is allowed ("ikiden",
    "ondan") but ends the number: "ondan yedi" is 10 then 7, not 17."""
    for table, cls in ((_UNITS_W, "unit"), (_TEENS_W, "teen"), (_TENS_W, "tens")):
        if word in table:
            return table[word], cls, False, False
    if word in _HUNDRED:
        return 100, "hundred", False, False
    for table, cls in ((_UNITS_W, "unit"), (_TENS_W, "tens")):
        for known, v in table.items():
            if known.isascii() and word.startswith(known) and word[len(known) :] in _NUM_SUFFIXES:
                return v, cls, False, True
    if typo_ok and len(word) >= 4:
        for table, cls in ((_UNITS_W, "unit"), (_TEENS_W, "teen"), (_TENS_W, "tens")):
            for known, v in table.items():
                if len(known) >= 4 and _close(word, known):
                    return v, cls, True, False
    return None


def _number_at(toks: Sequence[str], i: int, typo_ok: bool = False) -> _Num | None:
    """The number said at token ``i`` ("38", "otuz sekiz", "one hundred and seventy", "bir buçuk")."""
    t = toks[i]
    typo = False
    if t in _A_THING and i + 1 < len(toks) and toks[i + 1].startswith("sey"):
        return None  # "bir şey yok", "bi şey" (sim review r9, M3): "a thing", never the number 1
    if re.fullmatch(r"\d+(?:\.\d+)?", t):
        value, j = float(t), i + 1
    elif t in _ONE_AND_HALF:
        return _Num(1.5, i, i + 1)
    elif t in _HALF_WORDS and not (i > 0 and _number_at(toks, i - 1) is not None):
        j = i + 1
        if j < len(toks) and toks[j] in _ARTICLE_ONE:
            j += 1  # "half an hour"
        return _Num(_HALF_WORDS[t], i, j)
    else:
        if _word_value(t, typo_ok) is None:
            return None
        value, j = 0.0, i
        stage = 0  # 0: start, 1: after hundreds, 2: after tens, 3: done
        while j < len(toks):
            w = _word_value(toks[j], typo_ok)
            if w is None and toks[j] in _AND and stage in (1, 2) and j + 1 < len(toks):
                if _word_value(toks[j + 1], typo_ok) is not None:
                    j += 1
                    continue
            if w is None:
                break
            v, cls, fuzzy, suffixed = w
            if cls == "hundred" and stage == 0:
                value = (value or 1) * 100
                stage = 1
            elif cls == "unit" and stage == 0 and j + 1 < len(toks) and toks[j + 1] in _HUNDRED:
                value = float(v)
            elif cls == "tens" and stage <= 1:
                value += v
                stage = 2
            elif cls in ("unit", "teen") and stage <= 2:
                value += v
                stage = 3
            else:
                break
            typo = typo or fuzzy
            j += 1
            if stage == 3 or suffixed:
                break
        if j == i:
            return None
    # "bir buçuk", "two and a half", "три с половиной"
    rest = list(toks[j : j + 3])
    if rest[:1] and rest[0] in _PLUS_HALF and rest[0] != "half":
        return _Num(value + 0.5, i, j + 1, typo)
    if rest == ["and", "a", "half"]:
        return _Num(value + 0.5, i, j + 3, typo)
    if rest[:2] == ["с", "половинои"]:  # folded "с половиной"
        return _Num(value + 0.5, i, j + 2, typo)
    if rest[:1] and rest[0] in _ARTICLE_ONE and len(rest) > 1 and rest[1] in _UNIT_WORDS:
        j += 1
    return _Num(value, i, j, typo)


def number_spans(toks: Sequence[str]) -> list[tuple[float, int, int]]:
    """(value, start, end) of each number said in ``toks`` (folded tokens, ``tokens``): "4", "üç",
    "yarım", "bir buçuk". Shared with the extraction guards (sim review r8, F5)."""
    return [(n.value, n.start, n.end) for n in _numbers(toks)]


def _numbers(toks: Sequence[str], typo_ok: bool = False) -> list[_Num]:
    out: list[_Num] = []
    i = 0
    while i < len(toks):
        n = _number_at(toks, i, typo_ok)
        if n is None:
            i += 1
            continue
        out.append(n)
        i = n.end
    return out


# --------------------------------------------------------------------------- durations

_DAYS = {"hour": 1 / 24, "day": 1.0, "week": 7.0, "month": 30.0, "year": 365.0}
#: Unit codes of an item that counts minutes (kardiyoloji ``cp_duration``, revision 8).
_MINUTE_UNITS = frozenset({"dakika", "minute", "minutes"})
#: Weeks in a month or a year as a patient counts them (r10, m7).
_WEEKS_IN = {"month": 4.0, "year": 52.0}
_UNIT_CODE = {"day": "gun", "week": "hafta", "month": "ay", "year": "yil"}
# Exact (folded) unit words; Arabic duals carry their own number ("يومين" = two days).
_UNIT_WORDS: dict[str, tuple[str, int | None]] = {}
for _unit, _ws in (
    ("hour", "hour hours hr hrs h saat час часа часов ساعه ساعات"),
    ("day", "day days d gun день дня дней сутки суток يوم ايام"),
    ("week", "week weeks wk hafta неделя неделю недели недель неделе اسبوع اسابيع"),
    ("month", "month months ay месяц месяца месяцев месяце شهر اشهر شهور"),
    ("year", "year years yr yil sene год года лет году سنه سنوات سنين عام اعوام"),
):
    for _w in _ws.split():
        _UNIT_WORDS[_w] = (_unit, None)
for _w, _unit in (
    ("ساعتين", "hour"),
    ("يومين", "day"),
    ("اسبوعين", "week"),
    ("شهرين", "month"),
    ("سنتين", "year"),
):
    _UNIT_WORDS[_w] = (_unit, 2)
_SINCE = ("dir", "dur", "tir", "tur")
_EVERY = {"her", "every", "each", "каждый", "каждые", "каждую", "كل"}
_TR_STEMS = {"saat": "hour", "gun": "day", "hafta": "week", "ay": "month", "yil": "year", "sene": "year"}
# Full Turkish forms a typo is measured against ("gundr" → "gundur", "haftdir" → "haftadir").
_TR_FORMS = {
    stem + suf: unit
    for stem, unit in _TR_STEMS.items()
    for suf in ("dir", "dur", "tir", "tur", "den", "dan", "ten", "tan", "lerdir", "lardir", "luk", "lik")
}


@dataclass(frozen=True)
class _UnitHit:
    unit: str
    implied: int | None
    typo: bool
    plural: bool  # "günlerdir", "haftalardır", "days": several, no number said
    since: bool = False  # "-dır/-dür" ("haftadır": for a week)


def _unit_of(word: str, after_number: bool) -> _UnitHit | None:
    if word in _UNIT_WORDS:
        unit, implied = _UNIT_WORDS[word]
        return _UnitHit(unit, implied, False, word in {"days", "weeks", "months", "years", "hours"})
    for stem, unit in _TR_STEMS.items():
        if word.startswith(stem) and word[len(stem) :] in _TR_SUFFIXES:
            rest = word[len(stem) :]
            return _UnitHit(unit, None, False, rest.startswith(("ler", "lar")), rest in _SINCE)
    for form, unit in _TR_FORMS.items():
        if len(word) >= 4 and _close(word, form):
            return _UnitHit(unit, None, True, "ler" in form or "lar" in form, form.endswith(_SINCE))
    if after_number:
        # "6 gunderu": a unit stem right after a number, with an ending mistyped beyond recognition.
        for stem, unit in _TR_STEMS.items():
            rest = word[len(stem) :]
            if len(stem) >= 3 and word.startswith(stem) and 0 < len(rest) <= 5 and rest.isalpha():
                return _UnitHit(unit, None, True, False)
        for known, (unit, implied) in _UNIT_WORDS.items():
            if len(known) >= 4 and _close(word, known):
                return _UnitHit(unit, implied, True, False)
    return None


@dataclass(frozen=True)
class Duration:
    """How long ago something started, as said: ``amount`` of ``unit`` (``amount_high`` for a range)."""

    unit: str  # hour | day | week | month | year
    amount: float | None  # None: "a few"/"for days" (no number said)
    amount_high: float | None = None
    low_days: float = 0.0
    high_days: float = 0.0
    typo: bool = False
    relative: bool = False  # "dün", "geçen hafta"
    quote: str = ""

    @property
    def is_range(self) -> bool:
        return self.amount_high is not None and self.amount_high != self.amount


# (phrase tokens, unit, amount, low_days, high_days), most specific first.
_RELATIVE: list[tuple[tuple[str, ...], str, float, float, float]] = []
for _phrases, _unit, _amount, _low, _high in (
    ("evvelsi gun|evvelki gun|onceki gun|day before yesterday|позавчера|اول امس", "day", 2, 2, 2),
    (
        "gecen hafta|gectigimiz hafta|last week|прошлой неделе|الاسبوع الماضي|اسبوع الماضي",
        "week",
        1,
        7,
        13,
    ),
    ("gecen ay|gectigimiz ay|last month|прошлом месяце|الشهر الماضي|شهر الماضي", "month", 1, 30, 59),
    (
        "gecen yil|gecen sene|gectigimiz yil|last year|прошлом году|العام الماضي|السنه الماضيه",
        "year",
        1,
        365,
        729,
    ),
    ("dun|dunku|yesterday|last night|вчера|امس|البارحه", "day", 1, 1, 1),
    (
        "bugun|bu sabah|bu aksam|bu gece|bu ogle|az once|demin|sabahtan|ogleden|today|this morning|"
        "this evening|this afternoon|tonight|сегодня|утром|с утра|اليوم|هذا الصباح|الصباح",
        "hour",
        0,
        0,
        0.5,
    ),
):
    for _p in _phrases.split("|"):
        _RELATIVE.append((tuple(_p.split()), _unit, float(_amount), float(_low), float(_high)))


def _word_is(word: str, known: str) -> int | None:
    """``word`` is ``known`` (0), ``known`` + a Turkish suffix (0), or a tolerated typo of it (> 0)."""
    if word == known:
        return 0
    if known.isascii() and word.startswith(known) and word[len(known) :] in _TR_SUFFIXES:
        return 0
    return _close(word, known)


def _find_phrase(
    toks: Sequence[str], phrase: Sequence[str], same_start: bool = False
) -> tuple[int, int, bool] | None:
    """(start, end, typo) of ``phrase`` in ``toks``, word by word with suffixes and typos tolerated.
    ``same_start``: a typo must keep the word's first letter ("bilmeyrum", never "içmiyorum" or
    "gelmiyorum" for "bilmiyorum", sim review r6 R6-M4)."""
    n = len(phrase)
    for i in range(len(toks) - n + 1):
        ds = [_word_is(toks[i + k], phrase[k]) for k in range(n)]
        if same_start and any(d and toks[i + k][:1] != phrase[k][:1] for k, d in enumerate(ds)):
            continue
        if all(d is not None for d in ds):
            return i, i + n, any(d for d in ds)
    return None


_RANGE_JOIN = {"ile", "veya", "ya", "yada", "da", "or", "to", "или", "до", "-", "او", "الى"}


def parse_duration(text: str, first: bool = False) -> Duration | None:
    """The duration or start time said in ``text``; None when there is none or it is contradictory.
    ``first`` (sim review r10 m5): several starts that do not add up give the first one, checked."""
    toks = tokens(text)
    relative = _relative(text, toks)
    groups, spans = _duration_groups(text, toks, relative)
    if groups:
        if len(groups) == 1:
            return groups[0]
        # "1 hafta 2 gün": a composite from larger to smaller units adds up, said together (sim review
        # r10 m5: "bi aydır …, 2 gündür" is two starts, never 32 days); anything else is unclear.
        order = list(_DAYS)
        units = [order.index(g.unit) for g in groups]
        together = all(a[1] == b[0] for a, b in zip(spans, spans[1:], strict=False)) and not any(
            _since_word(toks[e - 1]) for _, e in spans[:-1]
        )
        if (
            together
            and all(a > b for a, b in zip(units, units[1:], strict=False))
            and all(g.amount is not None and not g.is_range for g in groups)
        ):
            total = sum(g.low_days for g in groups)
            return Duration(
                unit="day",
                amount=total,
                low_days=total,
                high_days=total,
                typo=any(g.typo for g in groups),
                quote=text.strip(),
            )
        if first:
            return replace(groups[0], typo=True)
        return None
    return relative


def duration_groups(text: str) -> list[Duration]:
    """Every duration said in ``text``, each with its own unit ("bi iki aydır dedim ya, 6 7 hafta" → 1–2
    months, 6–7 weeks), never added up or dropped (sim review r11b, C1: a number belongs to the unit
    word said with it)."""
    toks = tokens(text)
    return _duration_groups(text, toks, _relative(text, toks))[0]


def _duration_groups(
    text: str, toks: Sequence[str], relative: Duration | None
) -> tuple[list[Duration], list[tuple[int, int]]]:
    """(durations, token spans) of each number + unit said in ``toks`` (``parse_duration``)."""
    groups: list[Duration] = []
    spans: list[tuple[int, int]] = []  # token positions of each group (r10 m5)
    i = 0
    while i < len(toks):
        num = _number_at(toks, i, typo_ok=True)
        amount: float | None = None
        high: float | None = None
        typo = False
        j = i
        if num is not None:
            amount, typo, j = num.value, num.typo, num.end
            # "1-2 hafta", "iki üç gün", "3 ile 5 gün", "two or three weeks"
            k = j
            while k < len(toks) and toks[k] in _RANGE_JOIN:
                k += 1
            other = _number_at(toks, k, typo_ok=True) if k < len(toks) and k - j <= 2 else None
            if other is not None and other.value > amount and k < len(toks):
                if other.end < len(toks) and _unit_of(toks[other.end], True):
                    high, typo, j = other.value, typo or other.typo, other.end
        elif toks[i] in _FEW or (toks[i] == "bir" and i + 1 < len(toks) and toks[i + 1] == "kac"):
            j = i + (2 if toks[i] == "bir" else 1)
            amount = None
            if j < len(toks) and toks[j] == "of":
                j += 1
        elif toks[i] in _COUPLE or (toks[i] == "a" and i + 1 < len(toks) and toks[i + 1] == "couple"):
            j = i + (2 if toks[i] == "a" else 1)
            if j < len(toks) and toks[j] == "of":
                j += 1
            amount = 2.0
        elif toks[i] in _ARTICLE_ONE and i + 1 < len(toks) and _unit_of(toks[i + 1], False):
            amount, j = 1.0, i + 1
        if j >= len(toks):
            break
        said_count = j > i
        hit = _unit_of(toks[j], after_number=said_count)
        if hit is None:
            i = j if j > i else i + 1
            continue
        if hit.implied is not None and amount is None and not said_count:
            amount = float(hit.implied)
        if not said_count and hit.implied is None and relative is not None:
            i = j + 1  # "geçen ay", "dünden": the unit word belongs to the relative phrase
            continue
        before = toks[i - 1] if i > 0 else ""
        if before in _EVERY or (not said_count and hit.implied is None and not (hit.plural or hit.since)):
            i = j + 1  # "her gün", "haftada bir", "günlük": how often, not since when
            continue
        few = said_count and amount is None
        if not said_count and amount is None:
            if hit.plural:
                few = True  # "günlerdir", "for days"
            else:
                amount = 1.0  # "haftadır" (for a week)
                typo = True
        end = j + 1
        if amount is not None and not few and end < len(toks) and toks[end] == "bucuk":
            # Sim review r20 (minor): "bi ay buçuk" (a month and a half), the half said after the unit.
            amount += 0.5
            high = None if high is None else high + 0.5
            end += 1
        per = _DAYS[hit.unit]
        if few:
            low_d, high_d = 2 * per, (6 if hit.unit == "day" else 3) * per
            if hit.unit == "hour":
                low_d, high_d = 2 * per, 6 * per
        else:
            assert amount is not None
            low_d = amount * per
            high_d = (high if high is not None else amount) * per
        groups.append(
            Duration(
                unit=hit.unit,
                amount=None if few else amount,
                amount_high=high,
                low_days=low_d,
                high_days=high_d,
                typo=typo or hit.typo,
                quote=text.strip(),
            )
        )
        spans.append((i, end))
        i = end
    return groups, spans


def _since_word(word: str) -> bool:
    """A unit word with the "since" ending ("aydır", "gündür", "haftadir"): a start of its own."""
    return word.endswith(_SINCE) and len(word) > 3


def first_duration(text: str) -> Duration | None:
    """Sim review r10 m5: the first duration said in ``text`` ("bi aydır öksürük, 2 gündür kızarıklık"
    → 1 month), never their sum; ``parse_duration`` of the first clause that says one, else of the
    whole text. For an end-check edit of the start, where the patient names the complaint's start first."""
    for clause in _CLAUSE_BREAK.split(text):
        if clause.strip():
            d = parse_duration(clause, first=True)
            if d is not None:
                return d
    return parse_duration(text, first=True)


def _relative(text: str, toks: Sequence[str]) -> Duration | None:
    for exact_only in (True, False):
        for phrase, unit, amount, low, high in _RELATIVE:
            found = _find_phrase(toks, phrase)
            if found is not None and not (exact_only and found[2]):
                return Duration(
                    unit=unit,
                    amount=amount if unit != "hour" else None,
                    low_days=low,
                    high_days=high,
                    typo=found[2],
                    relative=True,
                    quote=text.strip(),
                )
    return None


def _bucket(days: float) -> str:
    if days < 1:
        return "today"
    if days < 2:
        return "yesterday"  # pack revision 17 (sign-off item 10): "dün" is its own option
    if days < 7:
        return "few_days"
    if days < 28:
        return "weeks"
    return "months"


def onset_buckets(d: Duration) -> tuple[list[str], bool]:
    """Onset option codes for ``d`` (``ONSET_RULE``) and whether the reading is a boundary case."""
    if d.unit in {"month", "year"} and (d.amount is None or d.amount >= 1):
        return ["months"], d.is_range
    codes = list(dict.fromkeys([_bucket(d.low_days), _bucket(d.high_days)]))
    if d.relative or d.amount is None:
        return codes[:1], len(codes) > 1
    boundary = d.is_range or d.low_days in {7.0, 28.0} or (d.unit == "hour" and d.low_days >= 1)
    return codes, boundary


# --------------------------------------------------------------------------- intents

_INTENT_PHRASES: dict[str, tuple[str, ...]] = {
    "why_asked": (
        "ne alakasi var",
        "ne alaka",
        "alakasi yok",
        "alakasiz",
        "ne ilgisi var",
        "ilgisi yok",
        "ne ilgisi",
        "neden soruyorsunuz",
        "neden soruyorsun",
        # "başım ağrıyor diyorum, karın ağrımı soruyorsun" (live booth, 2026-12-12): the patient
        # objects that the question does not fit what they said; spoken forms included.
        "soruyorsun",
        "soruyorsunuz",
        "soruyosun",
        "soruyosunuz",
        "soruyon",
        "niye soruyon",
        # Declining or objecting ("kadına yaşı sorulmaz", "söylemem", "sizi ilgilendirmez"): the
        # booth says why it asks and offers the question again (never an answer).
        "sorulmaz",
        "soylemem",
        "soylemiyorum",
        "soylemek istemiyorum",
        "soylemek istemem",
        "seni ilgilendirmez",
        "sizi ilgilendirmez",
        "seni ne ilgilendirir",
        "sana ne",
        "size ne",
        "niye soruyorsunuz",
        "niye soruyorsun",
        "neden sordunuz",
        "niye sordunuz",
        "bunu neden",
        "bunu niye",
        "why are you asking",
        "why do you ask",
        "why ask",
        "what does that have to do",
        "what has that got to do",
        "not relevant",
        "irrelevant",
        "зачем вы спрашиваете",
        "зачем спрашиваете",
        "почему вы спрашиваете",
        "при чем тут",
        "причем тут",
        "при чем здесь",
        "какое это имеет отношение",
        "لماذا تسال",
        "لماذا هذا السوال",
        "ما علاقه",
        "ما دخل",
    ),
    "not_understood": (
        # Owner test 3f.2e: «ne soruyorsun?» asks what the question is (checked before "why", below).
        "ne soruyorsun",
        "ne soruyorsunuz",
        "ne soruyosun",
        "neyi soruyorsun",
        "neyi soruyorsunuz",
        "ne sordunuz",
        "what are you asking",
        "what is the question",
        "что вы спрашиваете",
        "ماذا تسال",
        "anlamadim",
        "anlayamadim",
        "anlamiyorum",
        "ne demek",
        "ne demek istiyorsunuz",
        "nasil yani",
        "hangisi ne",
        "ne diyorsunuz",
        "i dont understand",
        "i do not understand",
        "dont understand",
        "didnt understand",
        "what do you mean",
        "what does that mean",
        "не понимаю",
        "не понял",
        "не поняла",
        "что это значит",
        "что значит",
        "لم افهم",
        "لا افهم",
        "ماذا تقصد",
        "ما معنى",
        "ما المقصود",
    ),
    "repeat": (
        "tekrar eder misiniz",
        "tekrar eder misin",
        "tekrarlar misiniz",
        "tekrar soyler misiniz",
        "tekrar soyle",
        "bir daha soyler misiniz",
        "bir daha soyle",
        "bir daha sorar misiniz",
        "ne dediniz",
        "duyamadim",
        "duymadim",
        "say that again",
        "say it again",
        "repeat",
        "pardon",
        "повторите",
        "повтори",
        "еще раз",
        "не расслышал",
        "اعد",
        "كرر",
        "مره اخرى",
    ),
    "stop": (
        "yoruldum",
        "bitirmek istiyorum",
        "devam etmek istemiyorum",
        "birakmak istiyorum",
        "yeter artik",
        "i want to stop",
        "i am tired",
        "im tired",
        "stop",
        "хватит",
        "я устал",
        "я устала",
        "хочу закончить",
        "تعبت",
        "اريد التوقف",
        "كفى",
    ),
}
# Intents checked in this order: "anlamadım, tekrar eder misiniz" is not understood.
_INTENT_ORDER = ("why_asked", "not_understood", "repeat", "stop")
# A "stop" word may be the answer itself ("Yorgunluk var mı?" → "yoruldum").
_INTENT_TOPICS = {
    "stop": ("yorgun", "halsiz", "yorul", "bitkin", "fatigue", "tired", "устал", "слабост", "تعب", "ارهاق"),
}


# Short generic words that are an intent only as (nearly) the whole reply: "it doesn't stop" is not "stop".
_WHOLE_REPLY_ONLY = frozenset({"stop", "repeat", "pardon", "irrelevant", "كفى", "хватит", "اعد", "كرر"})


# One-word intent phrases that still tolerate one typo ("anlamdim"): long, and with no answer word one
# edit away. Every other one-word phrase needs the exact word (+ a suffix): "kusmadım" is two edits from
# "duymadım" and "durmadım" one, and both are answers (sim-review 2026-12-11, C6).
_ONE_WORD_TYPO_OK = frozenset({"anlamadim", "anlayamadim", "anlamiyorum"})


def _intent_span(toks: Sequence[str], phrase: str) -> tuple[int, int] | None:
    if phrase in _WHOLE_REPLY_ONLY and len(toks) > 3:
        return None
    words = tuple(tokens(phrase))
    if len(words) == 1 and words[0] not in _ONE_WORD_TYPO_OK:
        known = words[0]
        for i, w in enumerate(toks):
            rest = w[len(known) :] if w.startswith(known) else None
            if rest is not None and (
                rest in _TR_SUFFIXES or (not known.isascii() and len(known) >= 5 and len(rest) <= 3)
            ):
                return i, i + 1  # the word, a Turkish suffix, or a Russian/Arabic ending ("медсестру")
        return None
    if len(words) == 1:
        for i, w in enumerate(toks):
            d = _word_is(w, words[0])
            if d is not None and d <= 1 and w[:2] == words[0][:2]:
                return i, i + 1
        return None
    found = _find_phrase(toks, words)
    return None if found is None else (found[0], found[1])


# "ne soruyorsun" holds the "why" phrase "soruyorsun" ("karın ağrımı soruyorsun"); with no "neden"/"niye"
# it asks what the question is (owner test 3f.2e), so these not_understood phrases win over "why".
# Words that carry nothing beside a clarify phrase ("anlamadım ya", "pardon ne demek acaba").
_CLARIFY_REST_FILLER = frozenset(
    "istiyorsunuz istiyorsun istiyosun istiyosunuz "
    "ama ve de da ki ya yani acaba pardon efendim hocam abla abi soru soruyu sorunuzu bu bunu su sunu o onu "
    "tam biraz bir bi ben beni sizi seni hic tekrar daha lutfen sey seyi but and sorry please the question "
    "this that но и простите вопрос".split()
)
_WHAT_ASKED = ("ne soruyorsun", "ne soruyorsunuz", "ne soruyosun", "neyi soruyorsun", "neyi soruyorsunuz")
_WHY_WORDS = frozenset({"neden", "niye", "nicin"})


def _intent_at(toks: Sequence[str], labels: Sequence[str]) -> tuple[str, int, int] | None:
    folded_labels = " ".join(fold(label) for label in labels)
    if not _WHY_WORDS.intersection(toks):
        for phrase in _WHAT_ASKED:
            span = _intent_span(toks, phrase)
            if span is not None:
                return "not_understood", span[0], span[1]
    for intent in _INTENT_ORDER:
        if any(t in folded_labels for t in _INTENT_TOPICS.get(intent, ())):
            continue
        for phrase in _INTENT_PHRASES[intent]:
            span = _intent_span(toks, phrase)
            if span is not None:
                return intent, span[0], span[1]
    return None


def detect_intent(text: str, labels: Sequence[str] = ()) -> str | None:
    """A meta reply that is never an answer: ``why_asked``, ``not_understood``, ``repeat`` or
    ``stop``. A lone "?" is ``not_understood``."""
    toks = [t for t in tokens(text) if t != "?"]
    if not toks:
        return "not_understood" if "?" in text else None
    found = _intent_at(toks, labels)
    return None if found is None else found[0]


# --------------------------------------------------------------------------- yes / no / unknown

_YES = (
    "evet evt eet ewet eveet eveett hihi hihii aynen tamam tamamdir tmm tabii tabi tabiki elbette olur dogru "
    "oyle var vardi "
    "oldu oluyor yes yeah yep yup sure correct да есть бывает конечно угу نعم اجل بلى ايوه ايه يوجد"
).split()
_YES_PHRASES = (("hi", "hi"), ("ha", "ha"), ("of", "course"))
_NO = (
    "hayir hayr hayi yok yoq yook yo yoo yoktur mafi mafis degil olmadi olmuyor olmuyo olmayi olmayu "
    "olmuyi hic asla no nope not never "
    "none dont didnt doesnt havent hasnt isnt нет не ни никогда لا ليس ليست لم لن "
    "yox yoxdu yoxdur yoxdi degilem"
).split()
# Sim review r18 M5: Azerbaijani and dialect no words ("yox", "yoxdu", "değilem"): a no, always checked.
_DIALECT_NO = frozenset("yox yoxdu yoxdur yoxdi degilem".split())
# "olmayi/olmayu/olmuyi": the Karadeniz "olmuyor" (sim review r9, M8: "otururken olmayi").
# "ma fi" (Arabic "there is none", as Syrian patients write it, sim-review r3 C1).
_NO_PHRASES = (("ma", "fi"),)
# Not knowing: the answer is "unknown", whatever else the reply says.
_UNKNOWN_PHRASES = tuple(
    tuple(p.split())
    for p in (
        "bilmiyorum|bilmiyom|bilmiyorm|bilmem|bilemiyorum|bilemedim|emin degilim|emin degil|"
        "hatirlamiyorum|hatirlamiyom|fikrim yok|dont know|do not know|not sure|"
        "unsure|no idea|не знаю|не уверен|не уверена|"
        "не помню|لا اعرف|لا ادري|مش عارف|غير متاكد|"
        "bilmemek|bilmiyor|bilmez|bilmeyrum"
    ).split("|")
)
# Not knowing in limited Turkish (sim review r7, R7-M1: "bilmemek", "ben bilmemek"): an unknown the patient
# checks, never a confident one, and never the "-me-" denial it looks like.
_UNKNOWN_LOOSE = frozenset({("bilmemek",), ("bilmiyor",), ("bilmez",), ("bilmeyrum",)})
# Never tested (R7-M1): to a diagnosis question ("Şeker hastalığınız var mı?") "hiç test olmamak", "hiç
# tahlil yaptırmadım", "hiç doktora gitmedim" say the patient does not know, not that there is none.
# Sim review r12 (M3): high cholesterol too ("yok bilmiyorum hiç baktırmadım" was a "no").
_DIAGNOSIS_ITEMS = frozenset({"diabetes", "hypertension", "high_cholesterol"})
_TEST_WORDS = ("test", "tahlil", "tetkik", "kontrol", "doktor", "hekim", "hastane", "olcum", "olctur")
_UNTESTED_VERB = re.compile(r"^(?:ol|git|yaptir|yap|baktir|gor|gorun|olc|olctur)m[aeiu]\w*$")
_UNTESTED_REACH = 3
# A test verb negated on its own, no test word needed: "hiç baktırmadım", "ölçtürmedim" (r12, M3).
_UNTESTED_ALONE = re.compile(r"^(?:baktir|olctur|olctir)m[aeiu]\w*$")
# Not noticed (sim review r12, C3): "dikkat etmedim", "fark etmedim", "farketmedim", "dikkat edemedim".
# After a "bilmiyorum" the patient says they never looked, not that there is none: "unknown".
_NOTICE_NOUNS = ("dikkat", "fark")
_NEG_ET = re.compile(r"^(?:et|ed)(?:em)?m[eiu]\w*$")
_NEG_NOTICED = re.compile(r"^(?:dikkat|fark)(?:et|ed)(?:em)?m[eiu]\w*$")
# Sim review r21 C17: nobody ever said so ("söyleyen olmadı", "kimse söylemedi", "demediler"): after a
# "bilmiyorum" to a diagnosis question, the patient was never told, not told there is none: "unknown".
_TOLD_BY = re.compile(r"^(?:soyleyen|diyen|soylenen)\w*$")
_NOT_TOLD = re.compile(r"^(?:soyle|de)m[ae](?:di|mis|z)\w*$")
_NONE_HERE = frozenset({"olmadi", "yok", "olmamis"})


def _nobody_told(words: Sequence[str]) -> bool:
    for k, w in enumerate(words):
        if _TOLD_BY.match(w) and any(x in _NONE_HERE for x in words[k + 1 : k + 3]):
            return True
        if _NOT_TOLD.match(w) and (k > 0 and words[k - 1] in {"kimse", "hicbiri", "doktor", "doktorlar"}):
            return True
        if w in {"demediler", "soylemediler"}:
            return True
    return False


# Sim review r21 C8: "kaç kilo bilmiyom", "ne kadar bilmiyom": the unknown is about an amount.
_QUANTITY_ASK = ("kac", "kadar")


def _quantity_unknown(toks: Sequence[str], at: int) -> bool:
    """The "bilmiyorum" at ``at`` follows "kaç …" or "ne kadar" within two words."""
    before = toks[max(0, at - 2) : at]
    return any(w in _QUANTITY_ASK for w in before)


# Never measured (sim review r8, F4): "bilmiyorum. hiç ölçmek yok", "bilmiyorum hiç ölçmedim", "bilmem
# ölçtürmedim". After a "bilmiyorum" the patient does not know; the negation is no "no".
_NEVER_MEASURED = re.compile(r"^olc(?:tur|tir)?m[aeiu]\w*$")
# Hedges (sim-review r3, M8): they lower the confidence of a stated yes/no ("biraz öyle … herhalde" is a
# checked yes); alone they are "unknown". The negative hedges ("sanmıyorum": I don't think so) are a
# checked no on their own.
_HEDGE_PHRASES = tuple(
    tuple(p.split())
    for p in (
        "olabilir|belki|galiba|sanirim|herhalde|maybe|perhaps|probably|может быть|наверное|возможно|ربما|"
        # Sim review r20 (minor): "yok bildigim kadariyla" (as far as I know) is a hedged no, checked.
        "bildigim kadariyla|bildigim kadari|bildigim kadar|as far as i know"
    ).split("|")
)
_NEG_HEDGES = frozenset("sanmiyorum sanmiyom sanmam sanmazdim zannetmem zannetmiyorum zannetmiyom".split())
# Turkish negative verb forms: ağrı-mı-yor, bayıl-ma-dım, gel-me-di, ol-mu-yo (``tr_negative_verb``). Sim
# review r10 C1: real verb endings only ("kırmızı kan" was a "no" to the blood red flag: kır-mı-z…), and
# never a lexicon name ("pamador").
_TR_NEG_VERB = tr_negative_verb


# Spoken "yes" sounds that are a yes only as the start of a short reply: "he" mid-sentence is not one.
_YES_SOUNDS = frozenset({"he", "hee", "heee", "heeee", "hii", "hiii"})
_DOTLESS_HI = re.compile(r"^\s*(?:h[ıI]+\s*)+[.!]*\s*$")


# Negated verbs that ARE the symptom (sim-review 2026-12-11, C4): "elim tutmadı" (my hand did not grip)
# means the weakness happened, "nefes alamadım" that the breathlessness did. Folded word starts; each is
# listed under its verb stem. Such a word is never a "no", unless the item itself is that verb's noun
# ("Baş dönmesi" + "dönmedi": the plain no to the question).
_SYMPTOM_NEG: dict[str, tuple[str, ...]] = {
    "tut": ("tutmad", "tutmuyo", "tutamad", "tutamiyo"),
    "kalk": ("kalkmad", "kalkmiyo", "kalkamad", "kalkamiyo"),
    "don": ("donmed", "donmuyo"),
    "gec": ("gecmiyo", "gecmed"),
    "dur": ("duramad", "duramiyo", "durmuyo", "durmad"),
    "kesil": ("kesilmiyo", "kesilmed"),
    "al": ("alamad", "alamiyo"),  # nefes alamadım
    "gor": ("goremed", "goremiyo"),
    "konus": ("konusamad", "konusamiyo"),
    "yut": ("yutamad", "yutamiyo"),
    "yuru": ("yuruyemed", "yuruyemiyo"),
    "kaldir": ("kaldiramad", "kaldiramiyo"),
    "hisset": ("hissedemed", "hissedemiyo"),
    "uyu": ("uyuyamad", "uyuyamiyo"),
    "oynat": ("oynatamad", "oynatamiyo"),
    "kipirdat": ("kipirdatamad", "kipirdatamiyo"),
    # Sim review r23 M5: "kimseyi tanımıyo" (recognises no one) is the confusion itself (it read "no").
    "tani": ("tanimiyo", "tanimad", "taniyamad", "taniyamiyo"),
}
_NOUN_ENDINGS = ("me", "ma", "mesi", "masi", "mek", "mak")
# "şimdi/şu an/artık … yok", "geçti": now, not ever. With a described event it is no answer at all.
_NOW_WORDS = frozenset(
    {"simdi", "suan", "artik", "gecti", "gecmis", "gecmisti", "duzeldi", "duzelmis", "iyiyim", "iyi"}
)
_NOW_PHRASES = (("su", "an"), ("su", "anda"), ("su", "sira"), ("bu", "ara"))
# The item said to be fine (sim review r8, F4): "kafa iyi", "nefes normal", "nefesim rahat", "kafam
# yerinde" right after an item word is a checked no ("hayır. kafa iyi"); with "değil" after it, no reading.
# Sim review r12 (C1): "kafa tamam" (P8, to the drowsy/confused flag) was "head = yes" and a false RED:
# "tamam" right after an item word says the item is fine, never the yes word it is alone.
_FINE_WORDS = frozenset("normal normaldi normaldir iyi iyidir rahat yerinde sorunsuz tamam tamamdir".split())
_FINE_BETWEEN = frozenset("gayet cok hic de da".split())
_NOT_FINE = frozenset("degil degildi degilim deyil".split())
# "iyi/iyiyim" are a state, not a time ("şimdi", "şu an"): an explicit "hayır" with them alone denies a
# past event ("hayır iyiyim" to "… oldu mu?"); "hayır, şimdi yok" still does not (R2-M6).
_STATE_WORDS = frozenset({"iyi", "iyiyim"})
# "dedim ya", "söyledim", "yazmıştım": said before; with more content, the reply is checked.
_SAID_WORDS = frozenset(
    "dedim demistim dedimya soyledim soylemistim yazdim yazmistim anlattim anlatmistim".split()
)
# Frequency ("bazen", "arada bir") and hearsay ("diyorlar"): a yes, checked with the patient.
# As-needed use (sim review r8, F5: "ateş çıkınca", "gerektikçe", "ihtiyaç halinde") is occasional too:
# never regular use.
_SOMETIMES_WORDS = frozenset("bazen arada arasira nadiren gerektikce gerekince gerekirse".split())
_SOMETIMES_PHRASES = (
    ("ara", "sira"),
    ("ara", "ara"),
    ("zaman", "zaman"),
    ("ihtiyac", "olunca"),
    ("lazim", "olunca"),  # sim review r7, R7-m5
    ("lazim", "oldukca"),
    ("ihtiyac", "halinde"),  # sim review r8, F5
    ("ihtiyac", "oldugunda"),
    ("gerek", "olunca"),
    ("gerek", "oldugunda"),
    ("ates", "cikinca"),
    ("atesi", "cikinca"),
)
_HEARSAY = re.compile(
    r"^(di(yor|yo)(lar|lardi)?|dediler|demisler|soyle(diler|yorlar|yolar|mislerdi|misler)|soyluyo(r)?lar)$"
)
# "öyle bir şey" (such a thing) beside an answer is glue, not the yes word "öyle" (sim review r6, R6-M6:
# "yok bilmeyrum oyle bisey" is a checked no). Folded; "bişey" folds to "bisey".
_GLUE_PHRASES = (
    ("oyle", "bir", "sey"),
    ("oyle", "bi", "sey"),
    ("oyle", "bisey"),
    ("oyle", "birsey"),
    ("oyle", "bisi"),
    ("boyle", "bir", "sey"),
    ("boyle", "bisey"),
    # "aynı soru" (the same question again, sim review r7 R7-M4): a complaint about the asking.
    ("ayni", "soru"),
    ("ayni", "soruyu"),
    # On-site round 17: "doğru dürüst" (properly: "o zaman da çalışmıyordu doğru dürüst"), never "doğru".
    ("dogru", "durust"),
)
# Sim review r13 M3: "öyle değil" (it is not like that) denies the asked description itself; beside a
# leading no it is a "such" denial, like "öyle bir şey yok" (``_clear_no``).
_NOT_SO_PHRASES = (("oyle", "degil"), ("oyle", "degildi"), ("oyle", "degilki"), ("oyle", "deyil"))
# Words that carry no content of their own beside an answer.
_GLUE = frozenset(
    "ya yani ama ve ki de da sadece zaten iste hic su an anda bu bir abi abla kizim oglum hocam "
    "efendim valla vallahi hani bunu bunlari onu daha once onceden size sana".split()
)


# Someone else's history (sim review r4, R4-C1): "babam şeker var", "annemde tansiyon var", "ailemde
# çok". Folded whole words, bare or inflected. Not "abi/abla/kızım/oğlum" alone, which address the
# listener ("dedim ya kızım"), nor "hala" (also "hâlâ": still); a child is the patient in pediatrics.
# A neighbour ("komşu", "komşuya", "komşum hanım", sim review r6 R6-M4) is someone else too. Shared with
# the story cue fill (``narrative_fill``) and the list reader (``medicines``).
KIN = re.compile(
    r"^(?:(?:baba|anne|anneanne|babaanne|dede|teyze|amca|dayi)\w*"
    r"|(?:abla|abi|nine)(?:m|s)\w*|halam\w*|agabey\w*|kardes\w*|esim\w*|esi(?:n|nin|nde|nden)?"
    r"|kocam\w*|karim\w*|aile\w*|akraba\w*|komsu\w*|arkadasim\w*|torunum\w*"
    r"|mother\w*|father\w*|mom|mum|dad|brother\w*|sister\w*|wife|husband|family|parents?|relatives?)$"
)
# Not told (R4-C1): "bana söylenmedi", "denmedi", "tanı konmadı". The patient was never told of it.
TOLD_NEG = re.compile(
    r"^(?:soylenme|soylenmiyo|soylemed|soylemiyo|denmed|denmemis|demediler|konmad|konmamis|konulmad|"
    r"konulmamis)\w*$"
)


# The family doctor is not a relative (sim review r17, C1): "aile hekimi largopen verdi", "aile doktorum",
# "aile sağlığı merkezi", "family doctor". "aile" before a practice word is the doctor's title; "ailemde
# şeker var", "aile tarafımda var" stay a relative's.
_FAMILY_PRACTICE = re.compile(r"^(?:hek|hk|dok|dkt|doc|dr|sagl|asm|physic|practi|gp)\w*$")


def kin_at(words: Sequence[str], k: int) -> bool:
    """Is ``words[k]`` (folded) a relative word in its place: ``KIN``, except "aile"/"family" naming the
    family doctor ("aile hekimi", "aile sağlığı")?"""
    w = words[k]
    if not KIN.match(w):
        return False
    return not (w in ("aile", "family") and k + 1 < len(words) and _FAMILY_PRACTICE.match(words[k + 1]))


def has_kin(words: Sequence[str]) -> bool:
    """Does the clause (folded words) name a relative (``kin_at``)? The one test every reader uses."""
    return any(kin_at(words, k) for k in range(len(words)))


def without_kin(words: Sequence[str]) -> list[str]:
    """``words`` with the relative words (``kin_at``) left out."""
    return [w for k, w in enumerate(words) if not kin_at(words, k)]


def _has_kin(words: Sequence[str]) -> bool:
    return has_kin(words)


# Reported speech (sim review r6, R6-M4): someone else's words quoted by the patient, "o da demir hapı mı
# içiyon dedi", "demir içiyor musun diye sordu". A reporting verb (not the patient's own "dedim/diyorum",
# nor "diyorlar/dediler" alone: ``_HEARSAY``, the patient's diagnosis as told) with a second-person
# present verb ("içiyon", "kullanıyor musun") or a question particle ("mı"). "doktor şekerin var dedi"
# (a possessive, the patient's own diagnosis) is not reported speech.
_REPORTING = frozenset(
    "dedi dediler demis demisti demisler diyor diyo diyorlar diyolar diyordu der derdi sordu sordular "
    "soruyor soruyo".split()
)
_SECOND_PERSON = re.compile(r"^\w{2,}[iu]yo(?:n|sun|rsun|nuz|sunuz|rsunuz)$")
_QUESTION_PARTICLES = frozenset("mi mu misin musun misiniz musunuz".split())


def reported_speech(words: Sequence[str]) -> bool:
    """Does the clause (folded words) quote someone else's question or words to the patient?"""
    return any(w in _REPORTING for w in words) and any(
        w in _QUESTION_PARTICLES or _SECOND_PERSON.match(w) for w in words
    )


def _other_voice(words: Sequence[str]) -> bool:
    """A clause about a relative or a neighbour, or someone else's words (``reported_speech``)."""
    return _has_kin(words) or reported_speech(words)


def _told_neg(words: Sequence[str]) -> bool:
    return any(TOLD_NEG.match(w) for w in words)


# The patient speaking of themself (sim review r5, R5-M3): "bende (de)", "benim (de)", "ben de".
_SELF_WORDS = frozenset("bende benim bendede benimde bendeki".split())


def _own_part(clause: Sequence[str]) -> list[str]:
    """The patient's own words in a clause that also names a relative (R5-M3): from the self marker
    ("babam gibi *bende de şeker var*", "annem gibi *benim de tansiyonum var*") up to the next relative
    word ("*bende yok* babamda var"), relative words left out. Empty when there is no self marker or
    only the marker is left ("benim babamda şeker var": "benim" is the father's)."""
    for k, w in enumerate(clause):
        joined = w == "ben" and k + 1 < len(clause) and clause[k + 1] in {"de", "da"}
        if w in _SELF_WORDS or joined:
            out: list[str] = []
            for j in range(k, len(clause)):
                if kin_at(clause, j):
                    break
                out.append(clause[j])
            content = [v for v in out if v not in _SELF_WORDS and v not in {"ben", "de", "da"}]
            return out if content else []
    return []


# Sim review r9 (C1): "tuttamadı" (a doubled consonant), "tuamadı" (a dropped letter) are the same "could
# not" form. A doubled consonant is collapsed for every form; one typo is tolerated only on an ability form
# ("-amad/-amiyo/-emed/-emiyo") of seven letters or more with the same first two letters, never on a plain
# negative ("gelmedi", "dinmedi" stay denials).
_DOUBLE_CONSONANT = re.compile(r"([^aeiou])\1")
_ABILITY_FORM = re.compile(r"(?:am|em|ay|ey)(?:ad|ed|iyo)$")
_ABILITY_WORD = re.compile(r"[aeiou]m(?:[ae]d|[iu]y)")


def _symptom_stem(word: str) -> str | None:
    """The verb stem of ``_SYMPTOM_NEG`` whose negative form ``word`` is, typos tolerated (C1)."""
    for stem, forms in _SYMPTOM_NEG.items():
        if word.startswith(forms):
            return stem
    if not word.isascii():
        return None
    single = _DOUBLE_CONSONANT.sub(r"\1", word)
    for stem, forms in _SYMPTOM_NEG.items():
        if single != word and single.startswith(forms):
            return stem
    if not _ABILITY_WORD.search(word):
        return None
    for stem, forms in _SYMPTOM_NEG.items():
        for form in forms:
            if len(form) < 7 or not _ABILITY_FORM.search(form) or word[:2] != form[:2]:
                continue
            for n in (len(form) - 1, len(form), len(form) + 1):
                if len(word) >= n and edit_distance(word[:n], form) <= 1:
                    return stem
    return None


def symptom_negative(word: str) -> bool:
    """Is the folded ``word`` a negated verb that is the symptom itself ("tutamadı", "tuttamadı",
    "kaldıramadım": could not hold, could not lift), typos tolerated? Never a denial (sim review r9, C1);
    shared with the story cue fill (``narrative_fill``)."""
    return _symptom_stem(word) is not None


def _symptom_negation(word: str, labels: Sequence[str]) -> bool:
    stem = _symptom_stem(word)
    if stem is None:
        return False
    nouns = {stem + e for e in _NOUN_ENDINGS}
    return not any(t in nouns for label in labels for t in tokens(label))


def _label_word(word: str, labels: Sequence[str]) -> bool:
    """``word`` names the asked item ("ağrım" for "Karın ağrısı"): not new content."""
    return len(word) >= 4 and any(
        len(t) >= 4 and t[:4] == word[:4] for label in labels for t in tokens(label)
    )


def _phrase_spans(toks: Sequence[str], phrases: Sequence[Sequence[str]]) -> set[int]:
    out: set[int] = set()
    for p in phrases:
        for i in range(len(toks) - len(p) + 1):
            if tuple(toks[i : i + len(p)]) == tuple(p):
                out.update(range(i, i + len(p)))
    return out


# Why the reader gives no answer on purpose (``Understanding.abstain``). The booth then asks again or
# offers the explicit choices; it never asks the model lane or the keyword reader instead, which would
# read a bare "yok" in the reply as an absolute no (sim-review r2, R2-C1).
# "question" (sim review r7, R7-C1): the reply only asks whether it is the flag ("felç mi bu?").
# "conflicting_options" (sim review r14 M1): the reply supports two options that exclude each other
# ("yatınca artıyor, ayağa kalkınca da artıyor"): the patient chooses. "mixed_parts" (sim review r14
# M7): a red flag whose label joins two parts with "ya da" ("Aşırı uyku hâli ya da kafa karışıklığı"),
# one part affirmed and the other denied ("uykulu biraz evet … kafa karışmak yok"): asked again.
# "premise_correction" (sim review r14 M2): the only negation corrects the question's time frame
# ("haftalardır değil") and nothing else in the reply answers it.
Abstain = Literal[
    "symptom_negation",
    "episodic",
    "said_before",
    "past_event",
    "other_person",
    "negated_option",
    "question",
    "partial_option",
    "conflicting_options",
    "mixed_parts",
    "premise_correction",
]

# Affirmative Turkish verb forms (``answer_support.TR_AFFIRM_VERB``, shared with the keyword reader); a
# negative form (``_TR_NEG_VERB``) is checked first.
_TR_AFFIRM_VERB = TR_AFFIRM_VERB
# An explicit past denial ("hiç olmadı", "yaşamadım"): a "no" to a past-event question even beside
# "şimdi"; "şimdi yok" alone is not one.
_PAST_DENIAL = frozenset("olmadi olmamisti olmamis yasamadim gecirmedim never".split())
_PAST_DENIAL_LOOSE = frozenset("hic hicbir asla".split())  # unless they qualify the "now"
_TR_NEG_PAST = re.compile(r"^\w{2,}m[ae]d[iu]\w*$")
# A leading "he" followed by English is the pronoun ("he is in pain"), not the dialect yes.
_EN_AFTER_HE = frozenset("is was has had does did said says will can and would should".split())
_OVER_WORDS = frozenset({"gecti", "gecmis", "gecmisti", "duzeldi", "duzelmis"})
# How far (in words) a "şimdi/şu an" reaches: "şu an yok", "yok şu an", "şimdi de yok".
_NOW_REACH = 3


@dataclass(frozen=True)
class _YesNo:
    value: str | None = None  # "yes" | "no" | "unknown"; None: no answer
    check: bool = False
    abstain: Abstain | None = None
    hedged: bool = False  # said with "galiba/herhalde/bilmiyorum" (r11b m5)


# A clause break inside one reply: sentence ends, commas (not a decimal comma), "?" (sim-review r3, M7).
_CLAUSE_BREAK = re.compile(r"[;:!?\n]+|[.,](?!\d)")
_MARK = "|"  # a clause break among the tokens
# Words that open a new clause ("… ama geçti"); "sadece/yalnız" open one only after a no (C4).
_CLAUSE_WORDS = frozenset("ama ancak fakat lakin".split())


def _marked(toks: Sequence[str], text: str) -> list[str]:
    """``toks`` with ``_MARK`` at each clause break of ``text``; ``toks`` unmarked when ``text`` does not
    give the same words (the intent path reads a reply with the intent phrase cut out)."""
    if not text:
        return list(toks)
    out: list[str] = []
    for part in _CLAUSE_BREAK.split(text):
        words = [t for t in tokens(part) if t != "?"]
        if words:
            if out:
                out.append(_MARK)
            out += words
    return out if [w for w in out if w != _MARK] == list(toks) else list(toks)


def _clauses(marked: Sequence[str]) -> list[list[str]]:
    """The clauses of a marked reply: split at each mark and before "ama/ancak/fakat/lakin"."""
    out: list[list[str]] = [[]]
    for w in marked:
        if w == _MARK or (w in _CLAUSE_WORDS and out[-1]):
            out.append([])
        if w != _MARK:
            out[-1].append(w)
    return [c for c in out if c]


def _phrase_hits(toks: Sequence[str], phrases: Sequence[Sequence[str]]) -> list[tuple[int, int, bool]]:
    """Every (start, end, typo) of each phrase, words matched with suffixes and typos tolerated."""
    out: list[tuple[int, int, bool]] = []
    for p in phrases:
        n = len(p)
        for i in range(len(toks) - n + 1):
            ds = [_word_is(toks[i + k], p[k]) for k in range(n)]
            if all(d is not None for d in ds):
                out.append((i, i + n, any(ds)))
    return out


def _is_negation(w: str, labels: Sequence[str] = ()) -> bool:
    """A "no" word or a negated Turkish verb (not one that is the symptom, ``_SYMPTOM_NEG``)."""
    if _symptom_negation(w, labels):
        return False
    return w in _NO_WORDS or (w.isascii() and bool(_TR_NEG_VERB(w)) and len(w) >= 6)


def _negations(toks: Sequence[str], labels: Sequence[str] = ()) -> set[int]:
    out = {k for k, w in enumerate(toks) if _is_negation(w, labels)}
    return out | _phrase_spans(toks, _NO_PHRASES)


def _names_item(w: str, item_id: str, labels: Sequence[str]) -> bool:
    return bool(item_id and _term_word(item_id, labels, w)) or _label_word(w, labels)


def _affirmative_verb(word: str) -> bool:
    if word in _YES_WORDS:
        return True
    if not word.isascii() or len(word) < 5 or _TR_NEG_VERB(word):
        return False
    return bool(_TR_AFFIRM_VERB.search(word))


def _affirmed_term(
    toks: Sequence[str], item_id: str, labels: Sequence[str], negated: set[int], symptom: set[int]
) -> bool:
    """An item term said in an affirmative verb form: the term word is the verb ("sıkışıyor",
    "uyuşuyor", "elim tutmadı" for weakness) or a verb follows it within three words with no negation
    between ("nefesim daralıyor", "sıkışma oldu")."""
    if not labels and not item_id:
        return False
    for i, w in enumerate(toks):
        # "tuttamadı" (sim review r9, C1): the symptom verb with a doubled letter is still the item's term.
        single = _DOUBLE_CONSONANT.sub(r"\1", w) if i in symptom else w
        if i in negated or not (_term_word(item_id, labels, w) or _term_word(item_id, labels, single)):
            continue
        if i in symptom or _affirmative_verb(w):
            return True
        for j in range(i + 1, min(len(toks), i + 4)):
            if j in negated or toks[j] in _FINE_WORDS:
                break  # "kafa tamam" (sim review r12, C1): the item said to be fine, never affirmed
            if _affirmative_verb(toks[j]) or j in symptom:
                return True
    return False


def _fine_spans(toks: Sequence[str], item_id: str, labels: Sequence[str]) -> tuple[set[int], bool]:
    """(indexes, not_fine) of each "item word (gayet/çok/hiç) fine word" phrase (``_FINE_WORDS``):
    "kafa iyi", "nefesim gayet normal". ``not_fine``: a fine word negated right after ("nefes normal
    değil"), which is never a no."""
    out: set[int] = set()
    not_fine = False
    for k, w in enumerate(toks):
        if not (labels or item_id) or not _names_item(w, item_id, labels):
            continue
        j = k + 1
        if j < len(toks) and toks[j] in _FINE_BETWEEN:
            j += 1
        if j < len(toks) and toks[j] in _FINE_WORDS:
            if j + 1 < len(toks) and _affirmative_verb(toks[j + 1]):
                continue  # "başım iyi ağrıyor": "iyi" says how much, not that it is fine
            if j + 1 < len(toks) and toks[j + 1] in _NOT_FINE:
                not_fine = True
            else:
                out.update(range(k, j + 1))
    return out, not_fine


# Sim review r15 C1: the unambiguous negative verb endings (progressive -mıyo(r), past -madı, reported
# -mamış, future -mayacak). Any other ending the negative-verb pattern takes (dialect -mıyı(m), aorist
# -maz/-mam) can also be a noun with a copula ("hanımıyım"): a no read only from it is checked.
_CLEAR_NEG_ENDING = re.compile(r"m[iu]yo|m[ae]d[iu]|m[ae]m[iu]s|m[ae]y[ae]c[ae]k")


def _ambiguous_neg(word: str) -> bool:
    return not _CLEAR_NEG_ENDING.search(word)


# Sim review r17 C2: verb stems of symptoms ("kus-", "bulan-", "ağrı-"); an affirmed one is a said symptom.
_SYMPTOM_VERB_STEMS = ("agri", "sizla", "zonkla", "sancila", "kasin", "oksur", "kus", "bulan")


def _foreign_negated_verb(word: str, item_id: str, labels: Sequence[str]) -> bool:
    """Sim review r17 C2: a negated verb ("kusmadım") that is no bare no word and names nothing of the
    item (another symptom's stem): it denies that symptom, never the item."""
    return (
        word not in _NO
        and word not in _NOT_FINE
        and word.isascii()
        and bool(_TR_NEG_VERB(word))
        and not _names_item(word, item_id, labels)
    )


def _affirmed_symptom_verb(toks: Sequence[str], negated: set[int]) -> bool:
    """Sim review r17 C2: a symptom verb in an affirmative form ("bulanıyo", "ağrıyor") is in the reply."""
    return any(
        k not in negated
        and w.startswith(_SYMPTOM_VERB_STEMS)
        and not w.startswith(("bulanik", "bulanti"))  # nouns: blurred, nausea ("-tı" is no past tense)
        and _affirmative_verb(w)
        for k, w in enumerate(toks)
    )


def _item_with_frequency(toks: Sequence[str], labels: Sequence[str], item_id: str, negated: set[int]) -> bool:
    """Sim review r17 M4: the item's own word (label or term) and a number or count word ("kere", "defa")."""
    named = any(
        k not in negated and (_label_word(w, labels) or bool(item_id and _term_word(item_id, labels, w)))
        for k, w in enumerate(toks)
    )
    return named and (bool(_numbers(toks)) or any(w in _ASKING_COUNT for w in toks))


def _read_whole(
    toks: Sequence[str],
    text: str = "",
    labels: Sequence[str] = (),
    item_id: str = "",
    past_event: bool = False,
    red_flag: bool = False,
) -> _YesNo:
    """The yes/no/unknown reading of a reply, or why there is none. ``check`` is True when the patient
    must confirm the reading (typo, hedge, temporal qualifier, said before with more content, a dialect
    "he" with more content, an item term read as a yes). A lone "hı" (dotless, as typed or transcribed;
    ASCII "hi" is a greeting) is a yes.

    Never a "no" from a negated verb that is the symptom ("elim tutmadı"), from "şimdi/şu an … yok"
    beside a described event, or from "şimdi yok" to a past-event question; those abstain (typed). An
    item term in an affirmative verb form whose only negation is a "şu an … yok" is a checked yes
    ("merdivende sıkışıyor, şu an yok" to the chest pain question). An explicit yes with past or
    resolution words ("geçti", "bu sabah", "düzeldi") to a past-event or red-flag question is a checked
    yes: it happened (sim-review r3, C3). One clause or the whole reply, as ``_read_yes_no`` decides."""
    yes = no = False
    typo = lead_sound = False
    used: set[int] = set()
    negated: set[int] = set()
    symptom: set[int] = set()
    now = _phrase_spans(toks, _NOW_PHRASES)
    sometimes = _phrase_spans(toks, _SOMETIMES_PHRASES)
    glue = _phrase_spans(toks, _GLUE_PHRASES)
    hearsay = just_said = False
    inferred_no = said_no = False
    leading_hi = text.lstrip().lower().startswith(("hı ", "hı,", "hı."))
    fine, not_fine = _fine_spans(toks, item_id, labels)
    if not_fine:
        return _YesNo()  # "nefes normal değil": not fine, never a no (sim review r8, F4)
    if fine:
        no = True  # "nefes normal", "hayır. kafa iyi": the item is fine, a checked no (r8, F4)
        used |= fine
    for k, w in enumerate(toks):
        if k in fine:
            continue
        if k in glue:
            used.add(k)  # "öyle bir şey", "aynı soru": no yes word, no content (R6-M6, R7-M4)
        elif w in {"oyle", "boyle"} and any(v in _NOT_FINE for v in toks[k + 1 : k + 4]):
            used.add(k)  # "öyle bir ağrı değil" (r11b m5): a described "not so", never the yes "öyle"
        elif w in _NOW_WORDS and k + 1 < len(toks) and toks[k + 1] in _SAID_WORDS:
            used.add(k)  # "şimdi söyledim": just said, no time cue (R7-M4); checked, like "dedim ya"
            just_said = True
        elif w in _NOW_WORDS:
            now.add(k)
        elif w in _SOMETIMES_WORDS:
            sometimes.add(k)
        elif _HEARSAY.match(w):
            hearsay = True
            used.add(k)
        elif _symptom_negation(w, labels):
            symptom.add(k)
            used.add(k)
        elif w in _NO or (w.isascii() and _TR_NEG_VERB(w) and len(w) >= 6):
            no = True
            negated.add(k)
            used.add(k)
            if w not in _NO and _ambiguous_neg(w) and not _label_word(w, labels):
                inferred_no = True  # Sim review r15 C1: a no read only from an ambiguous verb ending
            elif w in _NO:
                said_no = True
        elif w in _YES or (k == 0 and len(toks) <= 3 and w in _YES_SOUNDS):
            yes = True
            used.add(k)
        elif k == 0 and (w in _YES_SOUNDS or (w == "hi" and leading_hi)):
            # "he biraz nefesim daralıyor": the dialect yes leading a longer reply (sim-review r2, m1)
            if len(toks) < 2 or toks[1] not in _EN_AFTER_HE:
                yes = lead_sound = True
                used.add(k)
        else:
            for known in ("evet", "hayir"):
                if _close(w, known):
                    yes, no = (True, no) if known == "evet" else (yes, True)
                    if known == "hayir":
                        negated.add(k)
                    typo = True
                    used.add(k)
    for p in _YES_PHRASES:
        found = _find_phrase(toks, p)
        if found:
            yes = True
            used.update(range(found[0], found[1]))
    pairs = _phrase_spans(toks, _NO_PHRASES)  # "ma fi"
    if pairs:
        no = True
        negated |= pairs
        used |= pairs
    said = {k for k, w in enumerate(toks) if w in _SAID_WORDS}
    content = [
        w
        for k, w in enumerate(toks)
        if k not in used | now | sometimes | said
        and w not in _GLUE
        and not w.isdigit()
        and not _label_word(w, labels)
    ]
    check = typo or just_said or bool(said and content) or bool(lead_sound and content) or bool(fine)
    check = check or any(w in _DIALECT_NO for w in toks)  # sim review r18 M5
    # The words that describe an event: not the item itself ("göğsüm ağrımıyor şu an" describes none).
    described = [w for w in content if not (item_id and _term_word(item_id, labels, w))]

    def near_now(k: int) -> bool:
        return any(abs(k - j) <= _NOW_REACH for j in now)

    free_negations = {k for k in negated if not near_now(k)}
    affirmed_own = _affirmed_term(toks, item_id, labels, negated, symptom)
    if not free_negations and affirmed_own:
        # R2-C1, m2: "dedim ya merdiven çıkınca sıkışıyor. şu an yok", "sağ ayak uyuşuyor dedim ya"
        return _YesNo("yes", True)
    if (
        affirmed_own
        and free_negations
        and all(_foreign_negated_verb(toks[k], item_id, labels) for k in negated)
    ):
        # Sim review r17 C2: "biraz bulanıyo sabahları, kusmadım" to the nausea item: the only negation is
        # another symptom's verb (kus- is not bulan-), the item's own verb is affirmed: a checked yes.
        return _YesNo("yes", True)
    if (
        red_flag
        and (
            (yes and toks and toks[0] in _EXPLICIT_YES)
            or any(k not in negated and _names_item(w, item_id, labels) for k, w in enumerate(toks))
        )
        and negated
        and not sometimes
        and not any(near_now(k) for k in negated)
        and all(_foreign_negated_verb(toks[k], item_id, labels) for k in negated)
    ):
        # Sim review r21 C4: "evet en başta yazdım ya, kafası karışık beni tanımadı" (or "dünden beri kafası
        # karışık, beni tanımadı") to the confusion red flag: a reply that opens with "evet" or names the
        # flag, and whose only negation is a verb describing what happened ("tanımadı": did not
        # recognise), affirms the flag: a checked yes, never "episodic" and never a "no".
        return _YesNo("yes", True)
    if now and yes and not free_negations and (past_event or red_flag):
        # "evet dedim ya, sağ elim bu sabah. ama geçti" to "… oldu mu?" (sim-review r3, C3): it happened.
        # On a red flag asked about now, only with past or resolution words, never a bare "şimdi".
        resolved = any(w in _OVER_WORDS for w in toks) or _relative("", toks) is not None
        if past_event or resolved:
            return _YesNo("yes", True)
    if symptom:
        # The symptom happened (or happens): a yes said with it is a checked yes, anything else open.
        return _YesNo("yes", True) if yes and not no else _YesNo(abstain="symptom_negation")
    if sometimes or hearsay:
        if no:
            return _YesNo(abstain="episodic")  # "bazen oluyor ama şimdi yok"
        return _YesNo("yes", True)
    if yes and no:
        return _YesNo()
    if now:
        denied = any(
            w in _PAST_DENIAL
            or (w in _PAST_DENIAL_LOOSE and not any(abs(k - j) <= 1 for j in now))
            or (k in negated and _TR_NEG_PAST.match(w) and w.isascii())
            for k, w in enumerate(toks)
        )
        if all(toks[j] in _STATE_WORDS for j in now) and "hayir" in toks:
            denied = True  # "hayır iyiyim" (sim review r8, F4); "hayır, şimdi yok" stays open (R2-M6)
        now_over = any(w in _OVER_WORDS for w in toks)  # "geçti": it was there
        if past_event and not yes and not denied:
            return _YesNo(abstain="past_event")  # "hayır, şimdi yok" to "… oldu mu?" (R2-M6)
        if (no or yes) and described or not (no or yes) and (described or now_over):
            return _YesNo(abstain="episodic")  # "merdivende oluyor, şu an yok": not an absolute no
        if not (no or yes):
            return _YesNo()
        return _YesNo("no" if no else "yes", True)
    if (
        no
        and not fine
        and negated
        and all(
            _foreign_negated_verb(toks[k], item_id, labels) and toks[k].startswith(_SYMPTOM_VERB_STEMS)
            for k in negated
        )
    ):
        return _YesNo()  # Sim review r17 C2: "kusmadım" to the nausea item denies vomiting, not nausea
    if no:
        # Sim review r15 C1: a no whose only negation is a verb ending that is not the item's own term
        # ("hanımıyım" read as a negated verb) is never confident; the patient confirms it.
        # Sim review r17 C2: never a confident no beside an affirmed symptom verb ("…, midem bulanıyor").
        return _YesNo(
            "no", check or _affirmed_symptom_verb(toks, negated) or (inferred_no and not said_no and not fine)
        )
    if yes:
        return _YesNo("yes", check)
    if said and content and _item_with_frequency(toks, labels, item_id, negated):
        # Sim review r17 M4: "dedim ya, gece iki üç defa kalkmak" to the nocturia item: the item's own words
        # with a number or frequency said again: a checked yes, never a "said before" abstention.
        return _YesNo("yes", True)
    if said and content:
        return _YesNo(abstain="said_before")  # "merdivende oluyor dedim ya": for a clarify
    return _YesNo()


def _read_yes_no(
    toks: Sequence[str],
    text: str = "",
    labels: Sequence[str] = (),
    item_id: str = "",
    past_event: bool = False,
    red_flag: bool = False,
    item: ItemTerms | None = None,
) -> _YesNo:
    """The yes/no/unknown reading of a reply, or why there is none (``_read_whole`` reads one clause).

    * Not knowing ("bilmiyorum") is "unknown". A hedge ("herhalde", "galiba") lowers a stated yes/no to
      checked; alone it is "unknown", and a negative hedge ("sanmıyorum") alone a checked no (r3, M8).
    * A no, then "sadece/ama/ancak/yalnız" and the item affirmed is a checked yes ("yok, sadece merdivende
      sıkışıyor"); with only an affirmative verb and no item term it abstains (r3, C4). Never a no.
    * When the whole reply gives no reading, the clause that names the item (else the first clause)
      decides, if every other clause agrees or is about something else ("kan mafi. ama gözüm bazen
      bulanık"), always checked; "bazen" about the item itself still abstains (r3, M7)."""
    if _DOTLESS_HI.match(text):
        return _YesNo("yes")
    unknown = [
        (f[0], f[1], f[2] or p in _UNKNOWN_LOOSE)
        for p in _UNKNOWN_PHRASES
        if (f := _find_phrase(toks, p, True)) is not None
    ]
    untested = _untested(toks) if _diagnosis_item(item_id) else []
    if untested:
        # Never tested (R7-M1), never seen a doctor (sim review r12, M3: "bilmiyorum, doktor gitmedim
        # hic", "yok bilmiyorum hiç baktırmadım"): unknown, checked, whatever bare "yok"/"hiç" is said
        # with it. Only the item itself denied ("hiç test olmadım ama şekerim yok") stays a checked no.
        said = {k for a, b, _ in (*unknown, *untested) for k in range(a, b)}
        rest = [w for k, w in enumerate(toks) if k not in said]
        if not (
            any(_names_item(w, item_id, labels) for w in rest)
            and _read_marked(rest, "", labels, item_id, past_event, red_flag, item).value == "no"
        ):
            return _YesNo("unknown", True)
        unknown += untested
    if unknown:
        # "alerji yok bilmiyorum, hiç olmadı" (sim review r4, R4-m1): the explicit no the rest of the
        # reply says, checked; never a confident unknown. A yes, an abstention or nothing: unknown.
        said = {k for a, b, _ in unknown for k in range(a, b)}
        rest = [w for k, w in enumerate(toks) if k not in said]
        if any(_NEVER_MEASURED.match(w) for w in rest):
            return _YesNo("unknown", True)  # "bilmiyorum. hiç ölçmek yok" (r8, F4)
        if _not_noticed(rest):
            return _YesNo("unknown", True)  # "bilmiyorum dikkat etmedim" (r12, C3): never looked
        if _diagnosis_item(item_id) and _nobody_told(rest):
            return _YesNo("unknown", True)  # r21 C17: "bilmiyom, söyleyen olmadı": never told, not a no
        if all(_quantity_unknown(toks, a) for a, _, _ in unknown):
            amount = _read_marked(rest, "", labels, item_id, past_event, red_flag, item)
            if amount.value == "yes":
                # Sim review r21 C8: "kilo aldım …, kaç kilo bilmiyom": the patient does not know how
                # much, never whether: the affirmed item is a checked yes, never "unknown".
                return _YesNo("yes", True)
        if rest and _read_marked(rest, "", labels, item_id, past_event, red_flag, item).value == "no":
            return _YesNo("no", True, hedged=True)
        return _YesNo("unknown", all(f[2] for f in unknown))
    marked = _marked(toks, text)
    hedges = _phrase_hits(marked, _HEDGE_PHRASES)
    cause = _cause_hedges(marked, hedges)
    if cause:
        # "biraz daralıyor merdivende. sigaradandır herhalde" (sim review r9, M2): the hedge is about the
        # cause the patient guesses, not the symptom; it lowers nothing and is no content.
        rest_marked = [w for k, w in enumerate(marked) if k not in cause]
        said = " ".join("." if w == _MARK else w for w in rest_marked)
        r = _read_yes_no(
            [w for w in rest_marked if w != _MARK], said, labels, item_id, past_event, red_flag, item
        )
        if r.value is None:
            return r
        return _YesNo(r.value, True, r.abstain, r.hedged)  # words were set aside: always checked
    hedged = {k for a, b, _ in hedges for k in range(a, b)}
    neg_hedge = {k for k, w in enumerate(marked) if w in _NEG_HEDGES}
    if not hedged and not neg_hedge:
        return _read_marked(marked, text, labels, item_id, past_event, red_flag, item)
    rest = [w for k, w in enumerate(marked) if k not in hedged | neg_hedge]
    r = _read_marked(rest, "", labels, item_id, past_event, red_flag, item)
    if r.value in {"yes", "no"}:
        return _YesNo(r.value, True, hedged=True)
    if r.abstain is not None:
        return r
    if neg_hedge:
        return _YesNo("no", True, hedged=True)  # "sanmıyorum": I don't think so
    return _YesNo("unknown", all(t for _, _, t in hedges))


# A cause the patient guesses (sim review r9, M2): an ablative said with "-dır" ("sigaradandır") or right
# before the hedge ("yaşlılıktan herhalde"). Time ablatives ("sabahtan", "dünden") are no cause.
_CAUSE_DIR = re.compile(r"^\w{3,}[dt][ae]nd[iu]r$")
_CAUSE_ABL = re.compile(r"^\w{3,}[dt][ae]n$")
_TIME_ABL = ("sabah", "aksam", "gece", "dun", "gecen", "once", "hafta", "gun", "ay", "yil", "sene", "saat")


def _cause_hedges(marked: Sequence[str], hedges: Sequence[tuple[int, int, bool]]) -> set[int]:
    """Indexes of each hedge said in a clause that names a guessed cause (``_CAUSE_DIR``, or an ablative
    right before the hedge): "sigaradandur herhal"; such a hedge never lowers the symptom said in
    another clause."""
    out: set[int] = set()
    for a, b, _ in hedges:
        start = max((k + 1 for k in range(a) if marked[k] == _MARK), default=0)
        end = next((k for k in range(b, len(marked)) if marked[k] == _MARK), len(marked))
        clause = [k for k in range(start, end) if not a <= k < b]
        before = marked[a - 1] if a - 1 in clause else ""
        if any(_CAUSE_DIR.match(marked[k]) for k in clause) or (
            _CAUSE_ABL.match(before) and not before.startswith(_TIME_ABL)
        ):
            others = [w for k, w in enumerate(marked) if w != _MARK and not start <= k < end]
            # The whole cause clause goes when another clause is left to answer; else the hedge only.
            out.update(range(start, end) if others else range(a, b))
    return out


def _read_marked(
    marked: Sequence[str],
    text: str,
    labels: Sequence[str],
    item_id: str,
    past_event: bool,
    red_flag: bool,
    item: ItemTerms | None = None,
) -> _YesNo:
    flat = [w for w in marked if w != _MARK]
    negs = _negations(flat, labels)
    contrast = _no_then_contrast(flat, negs, labels, item_id, item)
    if contrast is not None:
        return contrast
    whole = _read_whole(flat, text, labels, item_id, past_event, red_flag)
    clauses = _clauses(marked)
    if whole.value is not None or whole.abstain not in (None, "episodic") or len(clauses) < 2:
        return whole
    return _clause_reading(clauses, labels, item_id, past_event, red_flag) or whole


def _no_then_contrast(
    flat: Sequence[str], negs: set[int], labels: Sequence[str], item_id: str, item: ItemTerms | None = None
) -> _YesNo | None:
    """A no word, then "sadece/ama/ancak/yalnız …" with no negation after it (sim-review r3, C4): the item
    named there is a checked yes ("yok, sadece merdivende sıkışıyor"); only an affirmative verb
    ("yok ama yokuşta ağırlaşıyor") is an abstention. None when neither.

    Sim review r9: reassurance there ("yok ama uyanıyor", "yok sadece normal görüyorum", C2) is a checked
    no, never a yes. On a red flag a reply that starts with a no word is never a yes from the item named
    after it without one of the flag's cues: it abstains (C2). An affirmative verb about plainly another
    topic ("hayır. ama ağız çok kurumak", M8) is a checked no."""
    if not negs:
        return None
    cues = _flag_cues(item) if item is not None else []
    question = item.question if item is not None else ""
    red_flag = item is not None and item.red_flag
    leading_no = bool(flat) and (flat[0] in _NO_WORDS or 0 in _phrase_spans(flat, _NO_PHRASES))
    for c in range(min(negs) + 1, len(flat)):
        if flat[c] not in CONTRAST_WORDS:
            continue
        end = next((k for k in range(c + 1, len(flat)) if flat[k] in CONTRAST_WORDS), len(flat))
        seg = range(c + 1, end)
        if not seg or any(k in negs for k in seg):
            continue
        words = [flat[k] for k in seg]
        if item is not None and leading_no and _only_reliever(words, item):
            return _YesNo("no", True)  # "yok sadece mavi olan var" (sim review r17, M4)
        cued = any(_cue_spans(words, stems, ordered) for stems, ordered in cues)
        if not cued and _reassures(words, item_id, labels, question):
            return _YesNo("no", True)
        if (
            item is not None
            and not red_flag
            and leading_no
            and flat[c] in _ONLY_WORDS
            and _other_symptom(words, item)
        ):
            # Sim review r10 M6: "hayır, sadece başım ağrıyor" to the fatigue question: only another
            # symptom, a checked no. Never on a red flag (a "now" denial there still abstains, R2-M6).
            return _YesNo("no", True)
        if any(_names_item(w, item_id, labels) for w in words):
            if red_flag and leading_no and not cued:
                return _YesNo(abstain="episodic")
            return _YesNo("yes", True)
        if any(w not in _NOW_WORDS and _affirmative_verb(w) for w in words):
            if not cued and item is not None and _other_topic(words, item):
                return _YesNo("no", True)
            return _YesNo(abstain="episodic")
    return None


# Sim review r17 M4: to the daily controller-inhaler question, the blue reliever named after a no ("yok
# sadece mavi olan var") restates the no; folded word starts and the words that may go with them.
_RELIEVER_ONLY_ITEMS = frozenset({"controller_inhaler"})
_RELIEVER_STEMS = ("mavi", "kurtarici", "ventolin", "ventalin", "salbutamol", "airomir")
_RELIEVER_GLUE = frozenset(
    "var vardi olan o bu bir bi sey sprey spreyi ilac ilaci fisfis pompa de da ki".split()
)


def _only_reliever(words: Sequence[str], item: ItemTerms) -> bool:
    if item.item_id not in _RELIEVER_ONLY_ITEMS:
        return False
    return any(w.startswith(_RELIEVER_STEMS) for w in words) and all(
        w.startswith(_RELIEVER_STEMS) or w in _RELIEVER_GLUE or w in _GLUE for w in words
    )


# A question about difficulty ("uyandırmakta zorlanıyor musunuz?", "… -amıyor mu?"): the item's verb said
# in an affirmative form answers it as fine ("uyanıyor").
_DIFFICULTY_QUESTION = re.compile(r"zorlan|\w[ae]m[iu]yor m[iu]\b")


def _reassures(words: Sequence[str], item_id: str, labels: Sequence[str], question: str) -> bool:
    """The words say the item is fine (sim review r9, C2): the item's reassurance cues
    (``item_vocab.REASSURE_CUES``), a fine word before or after an item word ("normal görüyorum",
    "nefesim rahat"), or the item's verb said affirmatively to a question about difficulty."""
    if any(_cue_spans(words, stems, True) for stems in REASSURE_CUES.get(item_id, ())):
        return True
    if _fine_spans(words, item_id, labels)[0]:
        return True
    for k, w in enumerate(words):
        if w in _FINE_WORDS and k + 1 < len(words) and _names_item(words[k + 1], item_id, labels):
            return True
    if question and _DIFFICULTY_QUESTION.search(fold(question)):
        return any(_names_item(w, item_id, labels) and _affirmative_verb(w) for w in words)
    return False


def _other_topic(words: Sequence[str], item: ItemTerms) -> bool:
    """The words name plainly another complaint (``item_vocab.OTHER_TOPIC_STEMS``, sim review r9 M8) and
    nothing of the item: no item word, and no word sharing its first three letters with the item's
    labels, question or alert cues ("ağzım" stays the weakness flag's "ağzım kaydı")."""
    related = {t[:3] for text in (*item.labels, item.question) for t in tokens(text) if len(t) >= 3}
    related |= {stem[:3] for stems, _ in _flag_cues(item) for stem in stems if len(stem) >= 3}
    if _blurred_eye(words) and not related & {"goz", "gor"}:
        # Sim review r15 M5: "göz biraz bulanık" is the eyes' blur (another item), never the "bulanık" of a
        # clouded mind; no other alarm word may be said with it.
        rest = [w for w in words if not w.startswith(("goz", "bulan"))]
        return not any(_names_item(w, item.item_id, item.labels) or w.startswith(ALARM_STEMS) for w in rest)
    if any(_names_item(w, item.item_id, item.labels) or w.startswith(ALARM_STEMS) for w in words):
        return False  # "hayır ama ağzım kaydı": an alarm word is never another topic
    for w in words:
        if (w in OTHER_TOPIC_WORDS or w.startswith(OTHER_TOPIC_STEMS)) and w[:3] not in related:
            return True
    return False


def _blurred_eye(words: Sequence[str]) -> bool:
    """Sim review r15 M5: an eye word and "bulanık" in one clause ("göz biraz bulanık")."""
    return any(w.startswith("goz") for w in words) and any(w.startswith("bulan") for w in words)


def _other_item_symptom(word: str, item_id: str) -> bool:
    """A word that names another item's symptom (``item_vocab.ITEM_SYNONYMS``, one-stem entries of 4+
    letters), a pain or another complaint (``OTHER_TOPIC_*``), or an alarm."""
    if word in OTHER_TOPIC_WORDS or word.startswith(OTHER_TOPIC_STEMS) or word.startswith(_PAIN_F):
        return True
    if word.startswith(ALARM_STEMS) and len(word) >= 4:
        return True
    if word.startswith(_EXERTION_STEMS) or word.startswith("hareket"):
        return False  # when it comes ("merdivende"), not what
    return any(
        len(entry) == 1 and len(entry[0]) >= 4 and word.startswith(entry[0])
        for other, entries in ITEM_SYNONYMS.items()
        if other != item_id
        for entry in entries
    )


def _other_symptom(words: Sequence[str], item: ItemTerms) -> bool:
    """The words after "sadece" name another symptom and nothing of the item (sim review r10 M6): no item
    word, no word sharing its first three letters with the item's labels or question; "çok su içmek"
    (thirst) counts."""
    if any(_names_item(w, item.item_id, item.labels) for w in words):
        return False
    related = {t[:3] for text in (*item.labels, item.question) for t in tokens(text) if len(t) >= 3}
    glue = _GLUE | _YES_WORDS | _CHOICE_FILLER
    if any(w[:3] in related for w in words if len(w) >= 3 and w not in glue):
        return False
    water = any(
        w == "su" and k + 1 < len(words) and words[k + 1].startswith("ic") for k, w in enumerate(words)
    )
    return water or any(_other_item_symptom(w, item.item_id) for w in words)


def _other_content(words: Sequence[str], labels: Sequence[str], item_id: str) -> bool:
    """The clause names something other than the item: a word that is no answer, time, frequency,
    "dedim", glue or item word ("gözüm biraz bulanık", "bacak … karıncalanmak")."""
    for w in words:
        if (
            len(w) < 3
            or w.isdigit()
            or w in _GLUE
            or w in _NOW_WORDS
            or w in _SOMETIMES_WORDS
            or w in _SAID_WORDS
            or w in _YES_WORDS
            or w in _FINE_WORDS
            or w in CONTRAST_WORDS
            or _is_negation(w, labels)
            or _HEARSAY.match(w)
            or _names_item(w, item_id, labels)
        ):
            continue
        return True
    return False


def _clause_reading(
    clauses: Sequence[Sequence[str]],
    labels: Sequence[str],
    item_id: str,
    past_event: bool,
    red_flag: bool,
) -> _YesNo | None:
    """The reading of the clause that names the item, else of the first clause, when no other clause
    stands against it; always checked (words were set aside). None when the clauses disagree."""
    named = [c for c in clauses if any(_names_item(w, item_id, labels) for w in c)]
    if len(named) > 1:
        return None
    target = named[0] if named else clauses[0]
    sub = _read_whole(target, "", labels, item_id, past_event, red_flag)
    if sub.value not in {"yes", "no"}:
        return None
    for other in clauses:
        if other is target:
            continue
        r = _read_whole(other, "", labels, item_id, past_event, red_flag)
        if r.value == sub.value:
            continue
        affirmed = any(
            w not in _NOW_WORDS and not _is_negation(w, labels) and _affirmative_verb(w) for w in other
        )
        if sub.value == "no" and affirmed:
            return None  # "şu an yok, merdiven çıkınca oluyı": a clause that affirms never yields to a no
        if _other_content(other, labels, item_id):
            continue  # about something else ("gözüm biraz bulanık olmak bazen")
        qualified = any(w in _NOW_WORDS or w in _SOMETIMES_WORDS for w in other) or bool(
            _phrase_spans(other, _NOW_PHRASES) or _phrase_spans(other, _SOMETIMES_PHRASES)
        )
        if (
            sub.value == "yes"
            and named
            and not qualified
            and all(w in _GLUE or w in CONTRAST_WORDS or _is_negation(w, labels) for w in other)
        ):
            continue  # "yok. merdivende bazen göğsüm sıkışıyor": the bare "yok" yields to the item
        if r.value is None and r.abstain is None and not qualified:
            continue  # says nothing either way
        return None
    return _YesNo(sub.value, True)


# "Never saw a doctor" (sim review r6, R6-M5): "hiç doktora gitmedim", "doktora gitmedim", "doktor yok".
_DOCTOR = ("doktor", "hekim", "hastane")
_NO_VISIT = frozenset(
    "gitmedim gitmedik gitmemistim gitmemisim gitmiyorum gitmem gormedim gorunmedim yok yoktu olmadi".split()
)


def _diagnosis_item(item_id: str) -> bool:
    return item_id in _DIAGNOSIS_ITEMS or item_id.startswith("chronic_")


def _untested(toks: Sequence[str]) -> list[tuple[int, int, bool]]:
    """(start, end, True) of each "never tested" phrase (R7-M1): a test or doctor word, then within three
    words a negated "ol-/git-/yaptır-/bak-/gör-/ölç-" ("hiç test olmamak", "tahlil olmadı", "doktora hiç
    gitmedim"), with a "hiç" just before it. Always checked."""
    out: list[tuple[int, int, bool]] = []
    for k, w in enumerate(toks):
        if _UNTESTED_ALONE.match(w):
            out.append((k, k + 1, True))  # "hiç baktırmadım" (sim review r12, M3)
            continue
        if not w.startswith(_TEST_WORDS):
            continue
        for j in range(k + 1, min(len(toks), k + 1 + _UNTESTED_REACH)):
            if _UNTESTED_VERB.match(toks[j]):
                start = k - 1 if k and toks[k - 1] in _PAST_DENIAL_LOOSE else k
                out.append((start, j + 1, True))
                break
    return out


def _not_noticed_said(toks: Sequence[str]) -> bool:
    """Only "fark etmedim" / "dikkat etmedim" (no test verb, no "doktora gitmedim"): every yes/no item."""
    return any(
        _NEG_NOTICED.match(w) or (w in _NOTICE_NOUNS and k + 1 < len(toks) and _NEG_ET.match(toks[k + 1]))
        for k, w in enumerate(toks)
    )


def _not_noticed(toks: Sequence[str]) -> bool:
    """A negated notice verb ("dikkat etmedim", "fark etmedim", "farketmedim") or test verb said alone
    ("baktırmadım", ``_UNTESTED_ALONE``), or "doktora gitmedim" (sim review r12, C3/M3)."""
    for k, w in enumerate(toks):
        if _NEG_NOTICED.match(w) or _UNTESTED_ALONE.match(w):
            return True
        if w in _NOTICE_NOUNS and k + 1 < len(toks) and _NEG_ET.match(toks[k + 1]):
            return True
        if w.startswith(_DOCTOR) and any(v in _NO_VISIT for v in toks[k + 1 : k + 3]):
            return True
    return False


_OTHER_CODES = frozenset({"diger", "other"})


def _describes_after_unknown(words: Sequence[str]) -> bool:
    """Sim review r15 M6: a pain word or an affirmative verb after the first not-knowing word."""
    at = next((k for k, w in enumerate(words) if w.startswith(("bilm", "bilem"))), None)
    if at is None:
        return False
    return any(w.startswith(_PAIN_F) or _affirmative_verb(w) for w in words[at + 1 :])


def says_not_known(text: str) -> bool:
    """Do the words say the patient does not know ("bilmiyorum", ``_UNKNOWN_PHRASES``), never saw a
    doctor ("hiç doktor yok", "doktora gitmedim") or was never tested ("hiç test olmamak", R7-M1)? A
    "Hiçbiri" said so is no evidence of a negative: the engine implies no "no" from it
    (``AnswerRecorded.unsure``, sim review r6 R6-M5)."""
    toks = [t for t in tokens(text) if t != "?"]
    if any(_find_phrase(toks, p, True) is not None for p in _UNKNOWN_PHRASES) or _untested(toks):
        return True
    return any(
        w.startswith(_DOCTOR) and any(v in _NO_VISIT for v in toks[k + 1 : k + 3]) for k, w in enumerate(toks)
    )


_WORD_SPAN = re.compile(r"[^\W\d_]+")
_GAP_BEFORE_MARK = re.compile(r"\s+([.,;:!?])")


# Sim review r10 m4: words that go with a said-word ("az önce söyledim ya", "demin dedim") and complaints
# about the asking ("kaç kere diyeceğim", "kaç kez söyleyeceğim"), never part of a free-text value.
#: Sim review r20 (minor): "şimdi dedim ya" (I just said): "şimdi" goes with the said-word, never an entry.
_SAID_BEFORE_LEAD = (("az", "once"), ("daha", "once"), ("demin",), ("basta",), ("zaten",), ("simdi",))
#: Sim review r18 m7: in a list value, a said-word of the present ("ikidir söylüyorum") and hearsay
#: ("ritim bozukluğu dediler", "şeker diyorlar") carry no entry of their own; "ikidir", "kaç kere" and
#: "bin kere" before them go too. Only here: the reply reader keeps its own said-word rules.
_LIST_SAID_WORDS = frozenset(
    "soyluyorum soyluyom diyorum diyom dediler demisler demislerdi diyorlar diyolar diyorlardi".split()
)
_LIST_SAID_LEAD = (("ikidir",), ("kac", "kere"), ("bin", "kere"), ("kac", "defa"), ("hep",))
_ASKING_COUNT = frozenset({"kere", "kez", "defa", "sefer"})
_ASKING_VERB = re.compile(
    r"^\w+(?:[ae]c[ae]g[iu]m|[ae]c[ae]ks[iu]n\w*|[iu]yors[iu]n\w*|[iu]yon|[iu]yos[iu]n)$"
)


def strip_said_words(text: str) -> str:
    """A free-text value without the patient's said-words (sim review r7, R7-m6): "ağrı kesici dedim.
    adını bilmem" → "ağrı kesici. adını bilmem"; "dedim ya aspirin" → "aspirin". A "ya" right after the
    said-word goes with it. Sim review r10 m4: so do "az önce", "demin", "zaten" before it ("az önce
    söyledim ya penisilin" → "penisilin") and a complaint about the asking with the "ya" before it
    ("astım ya, kaç kere diyeceğim" → "astım"). ``text`` unchanged when no other word would be left."""
    words = list(_WORD_SPAN.finditer(text))
    keys = [fold(m.group()) for m in words]
    drop: set[int] = set()
    for k, key in enumerate(keys):
        if key in _LIST_SAID_WORDS:
            drop.add(k)
            for lead in _LIST_SAID_LEAD:
                a = k - len(lead)
                if a >= 0 and tuple(keys[a:k]) == lead:
                    drop.update(range(a, k))
        elif key in _SAID_WORDS:
            drop.add(k)
            if (
                k + 1 < len(words)
                and keys[k + 1] == "ya"
                and not text[words[k].end() : words[k + 1].start()].strip()
            ):
                drop.add(k + 1)
            for lead in _SAID_BEFORE_LEAD:
                a = k - len(lead)
                if a >= 0 and tuple(keys[a:k]) == lead:
                    drop.update(range(a, k))
        elif key == "kac" and k + 1 < len(keys) and keys[k + 1] in _ASKING_COUNT:
            stop = k + 2
            if stop < len(keys) and _ASKING_VERB.match(keys[stop]):
                stop += 1
            drop.update(range(k, stop))
            if k > 0 and keys[k - 1] == "ya":
                drop.add(k - 1)
    if not drop:
        return text
    out: list[str] = []
    pos = 0
    for k, m in enumerate(words):
        if k in drop:
            out.append(text[pos : m.start()])
            pos = m.end()
    out.append(text[pos:])
    kept = _GAP_BEFORE_MARK.sub(r"\1", " ".join("".join(out).split()))
    kept = _LONE_MARKS.sub(lambda g: g.group()[0], kept).lstrip(" .,;:").rstrip(" ,;:")
    if kept.endswith(".") and not text.rstrip().endswith("."):
        kept = kept.rstrip(" .")  # sim review r18 m7: "egzama. ikidir söylüyorum" → "egzama"
    return kept if _WORD_SPAN.search(kept) else text


_LONE_MARKS = re.compile(r"[.,;:](?:\s*[.,;:])+")


def _yes_no(toks: Sequence[str], text: str = "", labels: Sequence[str] = ()) -> tuple[str, bool] | None:
    """("yes"|"no"|"unknown", check), or None when there is no clear answer (``_read_yes_no``)."""
    r = _read_yes_no(toks, text, labels)
    return None if r.value is None else (r.value, r.check)


_FILLERS = frozenset({"ya", "yani", "abi", "abla", "hocam", "efendim", "valla", "vallahi"})


def yes_no_reply(text: str) -> str | None:
    """``"yes"``/``"no"``/``"unknown"`` when the whole reply is only that ("he", "hıhı", "aynen",
    "tamam", "evet doğru", "yoo", "hayır değil", "bilmiyorum"); None for anything with other content:
    a sentence that merely contains "he" or "yok" is an answer, never a confirmation."""
    toks = [t for t in tokens(text) if t != "?"]
    if toks and len(toks) <= 5 and slang_denial(text):
        return "no"  # on-site round 17: "olmaz öyle şey", "yok öyle bir şey"
    if not toks or len(toks) > 3 or detect_intent(text) is not None:
        return None
    yn = _yes_no(toks, text)
    if yn is None:
        return None
    if yn[0] == "unknown" or _DOTLESS_HI.match(text):
        return yn[0]
    known = _YES_WORDS | _NO_WORDS | _YES_SOUNDS | _FILLERS
    return yn[0] if all(t in known or any(_close(t, k) for k in ("evet", "hayir")) for t in toks) else None


# --------------------------------------------------------------------------- results


@dataclass(frozen=True)
class Understood:
    value: Any
    quote: str
    confidence: Confidence
    # Values of related items the same words state, still only candidates: (item_id, value).
    related: tuple[tuple[str, Any], ...] = ()
    #: The patient hedged the reading ("bilmiyorum. yok galiba", "4 5 ay olur herhalde", sim review
    #: r11b m5): always ``needs_check``; the caller may keep the qualifier next to the confirmed value.
    hedged: bool = False
    #: Sim review r14 (M2, M8): the reading waits in the end check even once confirmed inline: a hedged
    #: yes/no ("öksürünce artıyo galiba", "yok galiba") or a yes read past a premise correction
    #: ("haftalardır değil. bu 5 günde biraz arttı gibi").
    end_check: bool = False


@dataclass(frozen=True)
class Premise:
    """A correction of the booth (``PREMISE_DENIED``): the reply denies what the question presupposes
    and/or restates what the patient said before ("basim agriyo dedim belim degil")."""

    #: The presupposed body part the reply denies (``presupposition``: "bel", "gogus", …; "agri" for
    #: pain itself); None when the reply only restates another complaint ("başım ağrıyor dedim").
    denied: str | None
    #: The restated or other complaint, folded words ("basim agriyo"); "" when none. The caller reads
    #: it again with the story rules (told facts, P2); never shown or spoken.
    said: str = ""


@dataclass(frozen=True)
class Understanding:
    candidates: tuple[Understood, ...] = ()
    intent: str | None = None
    duration: Duration | None = None
    # Set when the reader deliberately gives no answer (``Abstain``): final, the caller asks again or
    # offers the explicit choices, never the model lane or the keyword reader.
    abstain: Abstain | None = None
    # The reply restates an answer to another item answered before ("ateş yok dedim" while asked about
    # cough): (item_id, "yes"|"no"). Surfaced only, never applied; the reply then answers nothing else.
    corrects_item: tuple[str, str] | None = None
    # With ``intent == PREMISE_DENIED``: what the correction denies and restates (no candidates).
    premise: Premise | None = None
    #: Sim review r23 C4: the reply reads "no" on an item the story's own alert cue named
    #: (``ItemTerms.story_alert``). The no is kept only from a bare no word (checked, end check), else the
    #: reader abstains; the caller may tell the staff of the contradiction.
    story_conflict: bool = False

    @property
    def empty(self) -> bool:
        return (
            not self.candidates
            and self.intent is None
            and self.abstain is None
            and self.corrects_item is None
            and self.premise is None
        )


@dataclass(frozen=True)
class _Ctx:
    item: ItemTerms
    text: str
    toks: list[str] = field(default_factory=list)


def _conf(typo: bool, boundary: bool = False) -> Confidence:
    return "needs_check" if typo or boundary else "confident"


_ONSET_CODES = {"today", "few_days", "weeks", "months"}
#: Pack revision 17 (sign-off item 10): the onset option "Dün" and the bucket it was read as before.
YESTERDAY_CODE = "yesterday"
FEW_DAYS_CODE = "few_days"
_UNIT_ITEM_CODES = {"gun", "hafta", "ay", "yil"}


def _related_onset(d: Duration) -> tuple[tuple[str, Any], ...]:
    code = _UNIT_CODE.get(d.unit)
    if code is None or d.is_range:
        return ()
    if d.amount is None:
        return (("onset_unit", code),)
    if d.amount == int(d.amount) and 1 <= d.amount <= 100:
        return (("onset_unit", code), ("onset_amount", int(d.amount)))
    return (("onset_unit", code),)


def _in_range(item: ItemTerms, v: float) -> bool:
    return (item.min is None or v >= item.min) and (item.max is None or v <= item.max)


def _num(v: float) -> int | float:
    return int(v) if v == int(v) else v


# Round 3 (sim review r3 M5): an option word said inflected with its last vowel dropped ("göğüs" →
# "göğsüm", "boğrum" via ``normalise_tr``) or a verb said for an option's derived noun ("sıkışıyı" →
# "Sıkıştırıcı", "zonkluyor" → "Zonklayıcı"). Stem hits are always checked.
_VOWELS_F = frozenset("aeiou")
_DROP_SUFFIXES = frozenset(
    "um im u i e a de da den dan un in umu imi umda imde umdan imden umun imin".split()
)
_PROGRESSIVE_F = re.compile(r"(?:[iu]yor\w*|[iu]yo[mnz]?|[iu]yi|[iu]yu|[iu]yrum|[ae]rum)$")
# Words of a multi-choice reply that carry no option of their own (folded): joiners, discourse words,
# pain words. Any other word left over means the reading may have dropped something (needs_check).
_CHOICE_FILLER = frozenset(
    (
        "ile ve veya ya da de bir bi bide hem sadece biraz cok az dedim diyorum dedi evet var yok ama "
        "simdi su an ki mi mu yani iste hep bazen tarafi taraf tarafta tarafim yerim yerimde ben bende "
        "benim and or also both"
    ).split()
)
_NOUN_LIK = frozenset({"lik", "luk"})  # folded -lık/-lik/-luk/-lük
_PAST_ENDINGS = frozenset("di du ti tu dim dum tim tum".split())  # folded -dı/-di/-du/-dü (+ "I")
# Options of two alternatives ("Kuru ya da çatlak"): either one names the option (sim review r12, M7).
_OR_SPLIT = re.compile(r"\s+(?:ya da|yada|veya|or|или)\s+")
_PAIN_F = ("agri", "agriy", "sizl", "sanci", "zonk", "aciy", "acit", "yaniy", "batiy", "pain", "hurt")


def _stem_hit(word: str, known: str) -> bool:
    """``word`` names the option word ``known`` by a stem: a dropped last vowel before a vowel suffix
    ("gogsum" for "gogus") or a verb whose stem starts ``known`` ("sikisiyor" for "sikistirici")."""
    if not known.isascii() or len(known) < 4:
        return False
    if (
        len(known) >= 5
        and known[-2] in _VOWELS_F
        and known[-1] not in _VOWELS_F
        and known[-3] not in _VOWELS_F
    ):
        dropped = known[:-2] + known[-1]
        if word.startswith(dropped) and word[len(dropped) :] in _DROP_SUFFIXES:
            return True
    if len(word) >= 5 and known.startswith(word) and known[len(word) :] in _NOUN_LIK:
        return True  # sim review r10 M9: "dolgun gibi" for "Dolgunluk"
    # Sim review r12 (M7): the past tense of the option's verb ("kurudu" for "Kuru", "çatladı" for
    # "çatlak": the noun's "-k" dropped).
    for base in (known, known[:-1] if known.endswith("k") and known[-2:-1] in _VOWELS_F else ""):
        if len(base) >= 4 and word.startswith(base) and word[len(base) :] in _PAST_ENDINGS:
            return True
    m = _PROGRESSIVE_F.search(word)
    if m is not None:
        stem = word[: m.start()]
        if len(stem) >= 4 and known.startswith(stem) and len(known) > len(stem):
            return True
    # Sim review r15 M6: "tırda oturunca" for "Oturmak": a "when/while" converb of the option's verb.
    conv = _CONVERB_END.search(word)
    if conv is not None and known[-3:] in ("mak", "mek"):
        stem = word[: conv.start()]
        if len(stem) >= 4 and known[:-3] in (stem, stem[:-1]):
            return True
    # Sim review r21 C17: "bi sey kaldıramıyom" for "Bir şey kaldırmak": the option's verb in its "cannot"
    # form names the activity the patient finds hard (the options are activities, "-mak/-mek").
    unable = _UNABLE.match(word)
    if unable is not None and known[-3:] in ("mak", "mek") and len(known) >= 7:
        return unable.group(1) == known[:-3]
    return _agentive_hit(word, known)


_UNABLE = re.compile(r"^(\w{4,}?)y?[ae]m(?:[iu]yo|[iu]yr|[ae]d[iu]|[ae]z|[ae]y[iu]p)\w*$")


# Sim review r15 M6: an option that is the agentive noun of a short verb ("Batıcı" = bat-ıcı, "Yanıcı" =
# yan-ıcı) said as that verb ("batıyo", "batıyor", "batar", "yanıyor"): the 3-letter stem is too short for
# the general stem rule, so only the verb's own tense endings count.
_AGENTIVE = re.compile(r"^(\w{3})(?:[iu]c[iu])$")
_SHORT_VERB_END = re.compile(r"^(?:[iu]yo\w*|[iu]yi|[iu]yu|ar|er|ardi|iyordu|di|ti|ti[mk]|di[mk])$")


def _agentive_hit(word: str, known: str) -> bool:
    m = _AGENTIVE.match(known)
    return bool(m) and word.startswith(m.group(1)) and bool(_SHORT_VERB_END.match(word[3:]))


def _normalised_tokens(text: str) -> list[str]:
    """The reply's words after the dialect normaliser ("bogrum" → "göğsüm", "sikisiyi" → "sıkışıyor")."""
    from .normalise_tr import normalise_tr  # local: normalise_tr is display-only and loads its lexicon lazily

    return [t for t in tokens(normalise_tr(text)) if t != "?"]


def _leftover(c: _Ctx, used: set[int]) -> list[str]:
    """Content words of the reply that no matched option explains."""
    out = []
    for k, w in enumerate(c.toks):
        if k in used or len(w) < 3 or w.isdigit() or w in _CHOICE_FILLER or w.startswith(_PAIN_F):
            continue
        if _term_word(c.item.item_id, c.item.labels, w):
            continue
        out.append(w)
    return out


# Converb endings (sim review r9, M4): "oturu-rken" and "yürü-rken" share "-rken", so the distance is
# taken between the stems ("oturu" / "yürü": too far), never the whole words.
_CONVERB_END = re.compile(r"(?:rken|yken|ken|yince|yinca|yunca|yunce|ince|inca|unca|unce)$")


def _symptom_word(word: str) -> bool:
    """A generic symptom word ("ağrım", "sızlıyor", "şişlik", "uyuşma"; ``body_sites``): it says what,
    never where, so it never names an option by a typo or a stem ("agrim" is never "bagrim", the chest;
    live bug 2026-12-12)."""
    from .body_sites import load_body_sites

    return bool(load_body_sites().symptoms_in([word]))


def _option_word_is(word: str, known: str) -> int | None:
    """``_word_is`` for option words, a typo judged on the stems when both end in the same converb."""
    d = _word_is(word, known)
    if not d:
        return d
    if _symptom_word(word) and not _symptom_word(known):
        return None
    a, b = _CONVERB_END.search(word), _CONVERB_END.search(known)
    if a and b and a.group() == b.group():
        sw, sk = word[: a.start()], known[: b.start()]
        if sw != sk and (not _limit(sk) or edit_distance(sw, sk) > _limit(sk)):
            return None
    return d


def _option_match(c: _Ctx) -> list[Understood]:
    """Option texts said in full after folding (confident) or with small typos or by a stem
    (needs_check). A multi choice is the union of every option named; it is confident only when every
    option was said in full and no other content word is left over (sim review r3 M5: "bogrum ile sol
    kol" must not be a confident ``[sol_kol]``)."""
    exact: dict[str, int] = {}
    fuzzy: dict[str, int] = {}
    used: set[int] = set()
    alt = _normalised_tokens(c.text)
    # Sim review r9 (M4): a word said exactly as one option ("otururken") never also names another by a
    # typo ("yürürken"): the exact words are found first and block every fuzzy match on them.
    exact_at: set[int] = set()
    phrases = [
        (code, [w for w in tokens(t) if w != "?"]) for code, texts in c.item.options.items() for t in texts
    ]
    # "Kuru ya da çatlak": each alternative is a phrase of its own (sim review r12, M7).
    phrases += [
        (code, [w for w in tokens(part) if w != "?"])
        for code, texts in c.item.options.items()
        for t in texts
        if len(parts := _OR_SPLIT.split(fold(t))) > 1
        for part in parts
    ]
    for _code, phrase in phrases:
        n = len(phrase)
        for i in range(len(c.toks) - n + 1) if n else ():
            if all(_word_is(w, p) == 0 for w, p in zip(c.toks[i : i + n], phrase, strict=True)):
                exact_at.update(range(i, i + n))
    for code, phrase in phrases:
        if not phrase:
            continue
        n = len(phrase)
        for i in range(len(c.toks) - n + 1):
            ds = [_option_word_is(w, p) for w, p in zip(c.toks[i : i + n], phrase, strict=True)]
            if all(d is not None for d in ds):
                if any(ds) and exact_at & set(range(i, i + n)):
                    continue
                into = fuzzy if any(ds) else exact
                into[code] = max(into.get(code, 0), n)
                used.update(range(i, i + n))
        if n == 1:
            for k, w in enumerate(c.toks):
                if (
                    k not in exact_at
                    and _stem_hit(w, phrase[0])
                    and (
                        _agentive_hit(w, phrase[0]) or not (_symptom_word(w) and not _symptom_word(phrase[0]))
                    )
                ):
                    fuzzy[code] = max(fuzzy.get(code, 0), 1)
                    used.add(k)
            plain = {w for k, w in enumerate(c.toks) if k in exact_at}
            if any(
                w not in plain
                and (_word_is(w, phrase[0]) == 0 or (_stem_hit(w, phrase[0]) and not _symptom_word(w)))
                for w in alt
            ):
                fuzzy[code] = max(fuzzy.get(code, 0), 1)
                used.update(k for k, w in enumerate(c.toks) if w not in alt)
    if c.item.kind == "multi_choice":
        hits = {**fuzzy, **exact}
        if not hits:
            return []
        clean = not (set(fuzzy) - set(exact)) and not _leftover(c, used)
        conf: Confidence = "confident" if exact and clean else "needs_check"
        return [Understood(code, c.text.strip(), conf) for code in c.item.options if code in hits]
    hits = exact or fuzzy
    if not hits:
        return []
    if len(hits) > 1:
        longest = max(hits.values())
        # "Birkaç hafta önce" said in full also contains no other option; ties are ambiguous.
        hits = {k: v for k, v in hits.items() if v == longest}
    conf = "confident" if exact and len(hits) == 1 else "needs_check"
    return [Understood(code, c.text.strip(), conf) for code in hits]


def _option_after_unknown(c: _Ctx) -> list[Understood]:
    """Sim review r14 m9: "bilmiyom ilaç içiyom hemen, birkaç saat sürüyo" to "… ne kadar sürüyor?": a
    clause without the not-knowing words that names an option (the deterministic match, else the keyword
    reading) beats the leading "bilmiyom"; each option checked. Empty when no such clause names one."""
    from .answer_support import interpret_answer  # local: the keyword reader, as the booth's fallback

    codes: list[str] = []
    for clause in _clauses(_marked(c.toks, c.text)):
        if _yes_no(clause) is not None or _other_voice(clause):
            continue
        text = " ".join(clause)
        sub = _option_match(_Ctx(c.item, text, clause)) or interpret_answer(c.item, text)
        codes += [str(u.value) for u in sub if u.value not in codes]
    return [Understood(code, c.text.strip(), "needs_check") for code in codes]


def _posture_reading(c: _Ctx) -> tuple[list[Understood], Abstain | None]:
    """Sim review r14 M1: a reply to the posture question (``answer_support.posture_codes``). The time
    phrases ("sabah kalkınca", "uyanınca") are set aside; each clause says which posture is worse
    (``posture_sides``: "yatınca daha kötü" lying, "ayağa kalkınca artıyor, uzanınca azalıyor"
    standing). One posture: its option, checked (the option text said exactly stays as it reads). Both:
    ``conflicting_options``, never one of them. None: the options read as usual, without the time words."""
    codes = posture_codes(c.item)
    when = posture_time_spans(c.toks)
    kept = [w for k, w in enumerate(c.toks) if k not in when]
    plain = _option_match(_Ctx(c.item, " ".join(kept), kept)) if kept else []
    plain = [replace(u, quote=c.text.strip()) for u in plain]
    marked = _marked(c.toks, c.text)
    sides: set[str] = set()
    k = 0
    for clause in _clauses(marked):
        own = [w for j, w in enumerate(clause) if k + j not in when]
        k += len(clause)
        sides |= posture_sides(own)
    if len(sides) > 1:
        return [], "conflicting_options"
    if not sides:
        return plain, None
    code = codes[next(iter(sides))]
    if [u.value for u in plain] == [code]:
        return plain, None
    return [Understood(code, c.text.strip(), "needs_check", hedged=_hedged(c.toks))], None


def _understand_onset(c: _Ctx, d: Duration) -> list[Understood]:
    codes, boundary = onset_buckets(d)
    if YESTERDAY_CODE not in c.item.options:
        # Pack revision 17 (sign-off item 10): an onset item without "Dün" keeps "Birkaç gün önce".
        codes = list(dict.fromkeys(FEW_DAYS_CODE if k == YESTERDAY_CODE else k for k in codes))
    codes = [k for k in codes if k in c.item.options]
    conf = _conf(d.typo, boundary or len(codes) > 1)
    related = _related_onset(d) if len(codes) == 1 else ()
    return [Understood(code, c.text.strip(), conf, related) for code in codes]


def _understand_number(c: _Ctx) -> list[Understood]:
    item = c.item
    toks = c.toks
    unit = (item.unit or "").lower()
    conf: Confidence
    if unit in {"gun", "day", "days", "hafta", "week"} or item.item_id == "onset_amount":
        d = parse_duration(c.text)
        if d is None and item.item_id != "onset_amount":
            groups = [g for g in duration_groups(c.text) if g.amount is not None]
            if groups:
                return _unit_bound(c, groups)
        if d is not None and d.amount is not None and d.unit == "hour" and item.item_id != "onset_amount":
            return _unit_bound(c, [d])  # "36 saattir" to a days item is 1.5 days, never 36
        if d is not None and d.amount is None and not d.relative and _few_said(toks):
            return _few_range(c, d)  # sim review r18 M10: "bi kaç aydır" is a range, never the "bi" as 1
        if (
            d is not None
            and d.relative
            and d.unit == "hour"
            and unit in {"gun", "day", "days"}
            and item.item_id != "onset_amount"
            and any(w in ("gundur", "suruyor") for w in fold(item.question).split())
            and _in_range(item, 0)
        ):
            # Sim review r18 m9: "bugün sabahtan beri" to "kaç gündür?" is less than a day: 0, checked.
            return [Understood(0, c.text.strip(), "needs_check")]
        if d is not None and d.amount is not None and d.unit != "hour":
            if item.item_id == "onset_amount":
                # The unit was asked separately: "3 hafta" after "Gün" must be checked.
                values = [d.amount_high, d.amount] if d.is_range and d.amount_high else [d.amount]
                conf = "needs_check"
            elif unit in {"hafta", "week"} and d.unit in _WEEKS_IN:
                # r10, m7: "bi ay oldu galiba" to a weeks item is 4 hafta (a year 52), checked;
                # 30/7 is no whole number, and the bare "1" is a month, never one week.
                per_unit = _WEEKS_IN[d.unit]
                values = [d.amount * per_unit] + (
                    [d.amount_high * per_unit] if d.is_range and d.amount_high else []
                )
                conf = "needs_check"
            elif unit in {"hafta", "week"} and d.unit == "week" and _under_bound(toks):
                # Sim review r22 C5: "bir haftadan az" is under a week: never the bound itself.
                values = [max(0.0, d.amount - 1)]
                conf = "needs_check"
            elif unit in {"hafta", "week"} and d.unit == "day":
                # Sim review r22 C5: "3 gündür" to "kaç haftadır?" is 0 (under a week), 10 days 1 week.
                values = [_days_as_weeks(d.low_days)] + ([_days_as_weeks(d.high_days)] if d.is_range else [])
                conf = "needs_check"
            else:
                per = 7.0 if unit in {"hafta", "week"} else 1.0
                values = [d.low_days / per] + ([d.high_days / per] if d.is_range else [])
                conf = _conf(d.typo, d.is_range or _DAYS[d.unit] != per)
            if d.is_range:
                # Sim review r11b C1: "6 7 hafta" is never its lower end; the upper end first, the one a
                # signed "gte" rule reads (``cough_weeks`` ≥ 3), both offered and checked.
                values = sorted(values, reverse=True)
                conf = "needs_check"
            return [
                Understood(_num(v), c.text.strip(), conf)
                for v in values
                if v == round(v, 1) and _in_range(item, v)
            ]
    if unit in _MINUTE_UNITS:
        # Revision 8 (B2 cp_duration): "yarım saat" is 30 minutes, never 0.5; checked. A duration in
        # days is outside a minutes item's bounds: nothing, never "2" minutes. "bu sabah" says when.
        d = parse_duration(c.text)
        if d is not None and d.amount is not None and not d.relative:
            per = 60.0 if d.unit == "hour" else _DAYS[d.unit] * 1440.0
            values = [d.amount * per] + ([d.amount_high * per] if d.is_range and d.amount_high else [])
            return [Understood(_num(v), c.text.strip(), "needs_check") for v in values if _in_range(item, v)]
    nums = _numbers(toks)
    if item.kind == "scale":
        nums = _scale_numbers(c.text, toks, nums)
    zero = item.kind == "scale" and asks_now(item) and _in_range(item, 0) and _now_none(c.text)
    if not nums:
        # "şimdi bir şey yok" to "Şu anda ne kadar?" (sim review r9, M3): 0, checked
        return [Understood(0, c.text.strip(), "needs_check")] if zero else []
    values = list(dict.fromkeys(n.value for n in nums))
    if zero and 0 not in values:
        values.append(0.0)
    conf = "confident"
    if item.kind == "scale" and len(values) > 1 and (zero or not _one_range(toks, nums)):
        # "şimdi sıfır, merdivende beş altı": the peak first, all checked (sim-review M3); a
        # question about now offers the number said for now first (sim-review r2 M3)
        values = sorted(values, reverse=True)
        if asks_now(item):
            values = _now_first(c.text, values)
        if zero and 0 not in [n.value for n in nums]:
            # Sim review r12 (M12, reverses r11b m2): "şimdi yok bişey otururken. merdivende altı yedi" to
            # "Şikâyetiniz şu anda …" was recorded 7 beside "Şu anda ağrı: Hayır". The question asks about
            # now and the patient said there is none now: the 0 comes first, the episode's numbers after
            # it, all checked. The peak said is kept with a confirmed 0 (``narrative_fill.peak_from_reply``
            # → ``severity_peak``).
            values = [0.0] + [v for v in values if v != 0]
    if unit != "cm" and len(values) == 2 and not zero and _one_range(toks, nums):
        # Sim review r11b C1: a spoken range ("8-9 arası", "6 7") offers its upper end first, the value a
        # signed "gte" rule reads; the patient confirms which.
        values = sorted(values, reverse=True)
    if unit == "cm":
        values, conf = _height(toks, nums)
    elif len(values) > 1 or zero:
        conf = "needs_check"  # "8-9 arası", "yedi sekiz": ask which
    if any(n.typo for n in nums):
        conf = "needs_check"
    out = [Understood(_num(v), c.text.strip(), conf) for v in values if _in_range(item, v)]
    return out[:3]


def _few_said(toks: Sequence[str]) -> bool:
    """Sim review r18 M10: "birkaç", "bir kaç" or "bi kaç" said (folded words)."""
    return "birkac" in toks or any(a in _A_THING and b == "kac" for a, b in zip(toks, toks[1:], strict=False))


def _few_range(c: _Ctx, d: Duration) -> list[Understood]:
    """Sim review r18 M10: "bi kaç aydır" to a days or weeks item: the duration's own few range (a few
    months: 2 to 3) in the item's unit, the upper end first (what a signed "gte" rule reads), both checked;
    nothing when neither end is a whole tenth in range. Never the "bi" as 1."""
    unit = (c.item.unit or "").lower()
    per = _DAYS[d.unit]
    ends = [_in_item_unit(unit, d, d.high_days / per), _in_item_unit(unit, d, d.low_days / per)]
    keep = [v for v in dict.fromkeys(ends) if v == round(v, 1) and _in_range(c.item, v)]
    return [Understood(_num(v), c.text.strip(), "needs_check") for v in keep]


def _in_item_unit(unit: str, d: Duration, amount: float) -> float:
    """``amount`` of ``d.unit`` in the item's unit (days or weeks): a month is 4 weeks and a year 52 (the
    r10 m7 convention), else 30 / 365 days; an hour 1/24 day."""
    if unit in {"hafta", "week"}:
        if d.unit == "day":
            return _days_as_weeks(amount)  # sim review r22 C5
        return amount * _WEEKS_IN[d.unit] if d.unit in _WEEKS_IN else amount * _DAYS[d.unit] / 7.0
    return amount * _DAYS[d.unit]


def _days_as_weeks(days: float) -> float:
    """Sim review r22 C5: days in whole weeks for a weeks item: under 7 days is 0 (under a week), else the
    nearest whole week (10 days 1, 20 days 3; half up)."""
    return 0.0 if days < 7 else float(math.floor(days / 7 + 0.5))


_UNDER_WORDS = frozenset({"az", "kisa", "less", "under", "меньше", "أقل"})


def _under_bound(toks: Sequence[str]) -> bool:
    """Sim review r22 C5: "bir haftadan az", "1 haftadan daha kısa": an amount said as an upper bound."""
    for k, w in enumerate(toks):
        if w not in _UNDER_WORDS or k == 0:
            continue
        before = toks[k - 1] if toks[k - 1] != "daha" or k < 2 else toks[k - 2]
        if before.endswith(_ABLATIVE) or before == "than":
            return True
    return False


def _unit_bound(c: _Ctx, groups: Sequence[Duration]) -> list[Understood]:
    """Sim review r11b C1: a days/weeks item answered with numbers bound to unit words ("bi iki aydır
    dedim ya, 6 7 hafta" to "Kaç haftadır?"). A number belongs to the unit said with it, never to the
    item's unit: the durations said in the item's own unit are taken; when none is, each duration is
    converted into the item's unit (2 ay → 8 hafta). A range gives its upper end first (what a signed
    "gte" rule reads). Always checked; a converted value that is no whole tenth is dropped."""
    item = c.item
    unit = (item.unit or "").lower()
    own_unit = "week" if unit in {"hafta", "week"} else "day"
    own = [g for g in groups if g.unit == own_unit]
    values: list[float] = []
    for g in own or groups:
        assert g.amount is not None
        said = [g.amount] + ([g.amount_high] if g.is_range and g.amount_high else [])
        values += [_in_item_unit(unit, g, a) for a in said]
    keep = [v for v in dict.fromkeys(sorted(values, reverse=True)) if v == round(v, 1) and _in_range(item, v)]
    return [Understood(_num(v), c.text.strip(), "needs_check") for v in keep][:3]


#: Scale items whose signed question asks about the present ("Şu anda ne kadar şiddetli?"), besides
#: any item whose question text says "şu an(da)" / "şimdi".
NOW_ITEMS = frozenset({"severity"})
_NOW_QUESTION = re.compile(r"\b(?:su anda|su an|simdi|right now|currently)\b")
# Clause breaks for binding a number to its time: sentence ends, commas (not decimal), adversatives.
_TIME_CLAUSE = re.compile(r"[;:!?\n]+|[.,](?!\d)|\b(?:ama|fakat|ancak|lakin|but)\b")
_NOW_CUE_WORDS = frozenset({"simdi", "suan", "artik", "now", "currently"})
_NOW_CUE_PHRASES = (("su", "an"), ("su", "anda"), ("bu", "an"), ("bu", "anda"), ("right", "now"))
# A peak or a situation: "merdivende olunca", "ağrı tutunca", "en kötü", "atak", "yürüyünce".
_PEAK_CUE_WORDS = frozenset({"worst", "attack", "olunca", "tutunca", "oldugunda", "tuttugunda"}) | frozenset(
    # Sim review r14 M6: "geceleri 7 8 oluyor" is the night's number, never the one for now.
    {"gece", "geceleri", "gecede", "geceler", "gecelerde", "night", "nights", "atakta", "kriz", "krizde"}
    # Sim review r19 m1: "6 diyim, sabahlari 8 oluyo": the habitual mornings and evenings name a time of
    # the complaint, never now ("bu sabah" stays no cue).
    | {"sabahlari", "sabahlar", "sabahlarda", "sabahleyin", "aksamlari", "aksamlar", "aksamlarda", "mornings"}
)
_PEAK_CUE_STEMS = ("merdiven", "atak", "kriz", "nobet")
_PEAK_CUE_PHRASES = (("en", "kotu"), ("en", "kotusu"), ("en", "kotu", "oldugunda"), ("en", "fazla"))
_WHEN_CONVERB = re.compile(r"^\w{2,}(?:unca|ince|unce|inca)$")  # -ince: "when …" (kalk-ınca, yürü-yünce)
# "-dığı zaman" (sim review r9, M3): "ağrı tuttuğu zaman", "kötü olduğu zaman" is a peak.
_WHEN_PARTICIPLE = re.compile(r"^\w{2,}[dt][iu]g[iu]$")
# Sim review r15 M1: "çıkarken olsa 6 7 olur": a "while …" converb (-arken/-erken, never "erken") or a
# conditional ("olsa", "olursa", "çıkarsa") names the episode, never now.
_WHILE_CONVERB = re.compile(r"^(?!otur|yat|dur|uzan|dinlen)\w{3,}rken$")  # "otururken" is at rest: now
_IF_CONDITIONAL = re.compile(r"^(?:ol(?:ur)?s[ae]|\w{2,}[aeiu]rs[ae])$")
_CONTRAST_SPLIT = re.compile(r"\b(?:ama|fakat|ancak|lakin|but)\b")


def asks_now(item: ItemTerms) -> bool:
    """Does the item's question ask about the present ("Şu anda ne kadar şiddetli?")?"""
    return item.item_id in NOW_ITEMS or bool(_NOW_QUESTION.search(fold(item.question)))


def _time_cue(toks: Sequence[str]) -> str | None:
    """ "now", "peak" or None for one clause's words; a peak cue wins ("şimdi merdivende olunca")."""
    if (
        any(
            w in _PEAK_CUE_WORDS
            or w.startswith(_PEAK_CUE_STEMS)
            or _WHEN_CONVERB.match(w)
            or _WHILE_CONVERB.match(w)
            or _IF_CONDITIONAL.match(w)
            for w in toks
        )
        or _phrase_spans(toks, _PEAK_CUE_PHRASES)
        or any(_WHEN_PARTICIPLE.match(w) and v == "zaman" for w, v in zip(toks, toks[1:], strict=False))
    ):
        return "peak"
    if any(w in _NOW_CUE_WORDS for w in toks) or _phrase_spans(toks, _NOW_CUE_PHRASES):
        return "now"
    return None


def _now_first(text: str, values: list[float]) -> list[float]:
    """``values`` (highest first) reordered for a question about now: the numbers said in a clause
    about now first, then those said with no time, then the peak. A clause without a time word takes
    the last one named before it ("şimdi yok ki. 0. merdivende olunca 5 6"). No time word at all:
    unchanged."""
    group: dict[float, int] = {}
    cue: str | None = None
    for clause, after_contrast in _time_clauses(text):
        toks = [t for t in tokens(clause) if t != "?"]
        if after_contrast and cue == "now":
            cue = None  # "şu an 4 ama …" (sim review r9, M3): "now" never carries across a contrast
        cue = _time_cue(toks) or cue
        rank = {"now": 0, None: 1, "peak": 2}[cue]
        for n in _numbers(toks):
            group[n.value] = min(group.get(n.value, rank), rank)
        if cue == "now" and _says_none(toks):
            group[0.0] = 0
    if not any(r != 1 for r in group.values()):
        return values
    return sorted(values, key=lambda v: group.get(v, 1))  # stable: highest first inside a group


def _time_clauses(text: str) -> list[tuple[str, bool]]:
    """(clause, after_contrast) for each clause of ``text`` (``_TIME_CLAUSE``): ``after_contrast`` when
    the clause opens with "ama/fakat/ancak/lakin/but"."""
    out: list[tuple[str, bool]] = []
    folded = fold(text)
    pos = 0
    contrast = False
    for m in [*_TIME_CLAUSE.finditer(folded), None]:
        end = m.start() if m else len(folded)
        piece = folded[pos:end]
        if piece.strip():
            out.append((piece, contrast))
        if m is not None:
            contrast = bool(_CONTRAST_SPLIT.fullmatch(m.group().strip()))
            pos = m.end()
    return out


def _says_none(toks: Sequence[str]) -> bool:
    """A clause with no number that says there is none ("şimdi bir şey yok", "şu an hiç yok")."""
    return not _numbers(toks) and any(w in {"yok", "yoktur", "yoq", "hic", "mafi"} for w in toks)


def _now_none(text: str) -> bool:
    """A clause about now that says there is none and gives no number (sim review r9, M3): 0."""
    return any(
        _time_cue(toks) == "now" and _says_none(toks)
        for clause, _ in _time_clauses(text)
        if (toks := [t for t in tokens(clause) if t != "?"])
    )


def _one_range(toks: Sequence[str], nums: list[_Num]) -> bool:
    """Two numbers said as one range: "8-9", "yedi sekiz", "5 ile 6"."""
    if len(nums) != 2:
        return False
    return all(t in _RANGE_JOIN for t in toks[nums[0].end : nums[1].start])


_SLASH_TEN = re.compile(r"(?<![\d.])(\d{1,2})\s*/\s*10(?![\d.])")


def _scale_numbers(text: str, toks: Sequence[str], nums: list[_Num]) -> list[_Num]:
    """ "8/10", "7 out of 10", "10 üzerinden 7", "ondan yedi", "7 из 10": the ten is the scale."""
    slash = _SLASH_TEN.search(fold(text))
    if slash:
        return [n for n in nums if n.value == float(slash.group(1))][:1]
    if len(nums) == 2:
        a, b = nums
        between = list(toks[a.end : b.start])
        if b.value == 10 and a.value < 10 and between in (["out", "of"], ["из"], ["من"]):
            return [a]
        if a.value == 10 and b.value < 10 and (between == ["uzerinden"] or toks[a.start] == "ondan"):
            return [b]
    # Sim review r10 M11: "5 gündür ağrı var" counts days, "3 kere kustum" times: never a score.
    return [n for n in nums if not count_follows(toks, n.end)]


def _height(toks: Sequence[str], nums: list[_Num]) -> tuple[list[float], Confidence]:
    """Height in cm: "170", "1.70", "1,70 m", "1 metre 70", "bir yetmiş"."""
    vals = [n.value for n in nums]
    if len(vals) == 1:
        v = vals[0]
        if 0.5 <= v < 3 and v != int(v):
            return [round(v * 100)], "needs_check"
        return [v], "confident"
    if len(vals) == 2 and vals[0] in (1, 2) and 0 <= vals[1] < 100:
        return [vals[0] * 100 + vals[1]], "needs_check"
    return list(dict.fromkeys(vals)), "needs_check"


# The intents that a clear yes/no in the same reply still answers ("yok. ne alakası var"): the caller
# keeps the candidates next to the intent. A choice item too (sim review r8, F4: "ne alakası var. bilmem,
# yok" to the family-history question): ``understand``.
ANSWER_WITH_INTENT = frozenset({"why_asked"})


# Sim review r8 F17: words that make a number a bound ("20 günden fazla", "en az 20", "20 günü aşkın",
# "20'nin üzerinde"); folded word starts. An estimate ("on beş dakika kadar", signed revision 8 B2) is not
# a bound and stays as it is read.
_BOUND_STARTS = ("fazla", "askin", "more", "least")
# Exact words: "10 üzerinden 7" (7 out of 10) is a score, never a bound.
_BOUND_WORDS = frozenset({"asan", "uzeri", "uzerinde", "uzerine", "ustu", "ustunde", "ustune", "over"})
_BOUND_RU_AR = ("больше", "более", "أكثر")
# "az" / "çok" bound a number only after an ablative ("20den az", "20 günden çok") or "en" ("en az 20").
_ABLATIVE = ("den", "dan", "ten", "tan")


def _bounded(toks: Sequence[str]) -> bool:
    if not _numbers(toks):
        return False
    starts = _BOUND_STARTS + tuple(_f(w) for w in _BOUND_RU_AR)
    for n, w in enumerate(toks):
        if w.startswith(starts) or w in _BOUND_WORDS:
            return True
        before = toks[n - 1] if n else ""
        if w in {"az", "cok", "fazla"} and (before == "en" or before.endswith(_ABLATIVE)):
            return True
    return False


def bounded_number(text: str) -> bool:
    """The reply states a number as a bound or an estimate ("20 günden fazla, neredeyse her gün"): the
    number read from it is checked with the patient and their words are kept (sim review r8 F17)."""
    return _bounded(tokens(text))


def number_words_kept(text: str) -> bool:
    """Sim review r15 (M1, m4): the reply's words go with a confirmed number as a note: a bound or an
    estimate (``bounded_number``), a spoken range ("üç dört ay", "6 7"), or numbers said for different
    times ("şimdi bir şey yok, çıkarken olsa 6 7 olur", "şu an 3 ama gece olunca 7 8"). The value stays
    as the patient confirmed it; the staff read the words beside it."""
    toks = [t for t in tokens(text) if t != "?"]
    said = _numbers(toks)
    nums = [n for n in said if not count_follows(toks, n.end)]
    if bounded_number(text) or _one_range(toks, said):
        return True
    if not nums:
        return False
    cues = {
        _time_cue(clause_toks)
        for clause, _ in _time_clauses(text)
        if (clause_toks := [t for t in tokens(clause) if t != "?"])
    }
    return "peak" in cues and ("now" in cues or len({n.value for n in nums}) > 1)


def _hedged(toks: Sequence[str]) -> bool:
    """A number said with "belki/galiba/sanırım" or beside a "yok" ("ağrı yok ki … belki 7")."""
    if any(_find_phrase(toks, p) for p in (*_UNKNOWN_PHRASES, *_HEDGE_PHRASES)):
        return True
    if any(w in _NEG_HEDGES for w in toks):
        return True
    return any(w in _NO_WORDS for w in toks) and any(n.value > 0 for n in _numbers(toks))


# Option words that name no option on their own: modifiers and generic heads.
_GENERIC_OPTION_WORDS = frozenset(
    "yuksek dusuk hastaligi hastalik sorunu sorun agrisi agri diger baska hicbiri yok var high low "
    "disease problem pain other none".split()
)
_NEGATED_AFTER = frozenset({"yok", "degil", "yoktur", "no", "not", "olmuyor", "olmuyo", "olmadi", "olmaz"})


def _head_noun_match(c: _Ctx) -> list[Understood]:
    """An option named by a word only it has ("tansiyon" → "Yüksek tansiyon"), not negated right after
    ("tansiyon yok"); always checked. "başka yok" ends the list and is not "none"."""
    owners: dict[str, set[str]] = {}
    asked = _question_words(c.item)
    phrase_only = c.item.item_id in PHRASE_ALIAS_ITEMS  # pack revision 23
    for code, texts in c.item.options.items():
        for n, t in enumerate(texts):
            if phrase_only and n and len(tokens(t)) > 1:
                continue
            for w in tokens(t):
                if len(w) >= 4 and w not in _GENERIC_OPTION_WORDS and w != "?" and w not in asked:
                    owners.setdefault(w, set()).add(code)
    distinct = {w: next(iter(codes)) for w, codes in owners.items() if len(codes) == 1}
    hits: list[str] = []
    for k, w in enumerate(c.toks):
        nxt = c.toks[k + 1 : k + 3]
        if nxt[:1] and nxt[0] in _NEGATED_AFTER or nxt[:2] in (["de", "yok"], ["da", "yok"]):
            continue
        for known, code in distinct.items():
            if (_word_is(w, known) == 0 or _stem_hit(w, known) or _possessed(w, known)) and code not in hits:
                hits.append(code)
    return [Understood(code, c.text.strip(), "needs_check") for code in hits]


def _question_words(item: ItemTerms) -> frozenset[str]:
    """Sim review r20 C6: the words of the question itself ("artıyor" of "Ağrınız hangi durumlarda
    artıyor?"): every answer says them, so they never name one option by themselves."""
    return frozenset(w for w in tokens(item.question) if w != "?")


#: Sim review r20 (major): "tansiyonum var": the option word with a first-person possessive ending.
_POSSESSIVE_ENDS = frozenset("um im m umuz imiz umdur imdir".split())


def _possessed(word: str, known: str) -> bool:
    return len(known) >= 5 and word.startswith(known) and word[len(known) :] in _POSSESSIVE_ENDS


def _part_head_match(c: _Ctx) -> list[Understood]:
    """Sim review r17 M2: a multi-choice option named by its head word ("merdiven" for "Merdiven çıkarken
    ya da inerken"): the first content word of six or more letters of each "ya da" part of an option, when
    no other option holds it, said and not negated right after. Always checked."""
    heads: dict[str, set[str]] = {}
    asked = _question_words(c.item)
    for code, texts in c.item.options.items():
        for t in texts[:1]:
            for part in _OR_SPLIT.split(fold(t)):
                head = next(
                    (
                        w
                        for w in tokens(part)
                        if len(w) >= 6 and w not in _GENERIC_OPTION_WORDS and w != "?" and w not in asked
                    ),
                    None,
                )
                if head is not None:
                    heads.setdefault(head, set()).add(code)
    others = {code: {w for t in texts for w in tokens(t)} for code, texts in c.item.options.items()}
    distinct = {
        h: next(iter(codes))
        for h, codes in heads.items()
        if len(codes) == 1 and not any(h in words for code, words in others.items() if code not in codes)
    }
    hits: list[str] = []
    for k, w in enumerate(c.toks):
        nxt = c.toks[k + 1 : k + 3]
        if nxt[:1] and nxt[0] in _NEGATED_AFTER or nxt[:2] in (["de", "yok"], ["da", "yok"]):
            continue
        for head, code in distinct.items():
            if (_word_is(w, head) == 0 or _stem_hit(w, head)) and code not in hits:
                hits.append(code)
    return [Understood(code, c.text.strip(), "needs_check") for code in hits]


# Sim review r13 M4: an option that is the area "around" a body landmark ("Göbeğin çevresi") is what the
# bare landmark means ("göbek", "göbeğimde"): the other options naming it add a direction ("Göbeğin
# üstü", "Göbeğin altı, …") the reply did not say.
_AROUND_WORDS = frozenset({"cevresi", "cevresinde", "etrafi", "etrafinda"})
_GENITIVE_END = re.compile(r"(?:nin|nun|in|un)$")
# A direction said with the landmark ("göbeğin altı", "göbeğimin üstünde", "sağ yanı") names another
# option: no "around" reading then. Folded word starts.
_DIRECTION_STARTS = ("alt", "ust", "sag", "sol", "yan")


def _landmark_stem(word: str) -> str:
    """A landmark's stem for a prefix match: the genitive dropped, a final "k" softened ("göbeğin" →
    "gobeg", "göbek" → "gobeg")."""
    stem = _GENITIVE_END.sub("", word) if len(word) > 5 else word
    return stem[:-1] + "g" if stem.endswith("k") else stem


def _around_match(c: _Ctx) -> list[Understood]:
    """The "around the landmark" option when the reply names only the landmark (sim review r13 M4: "burada,
    orta yani. göbek" is ``gobek_cevresi``, never the lower belly or the flank); always checked. None
    when no option has that form, a direction is said ("göbeğin altı") or the landmark is negated after it."""
    if any(w.startswith(_DIRECTION_STARTS) and w not in _CHOICE_FILLER for w in c.toks):
        return []
    for code, texts in c.item.options.items():
        words = [w for w in tokens(texts[0]) if w != "?"] if texts else []
        if len(words) != 2 or words[1] not in _AROUND_WORDS or len(words[0]) < 4:
            continue
        stem = _landmark_stem(words[0])
        for k, w in enumerate(c.toks):
            said = _landmark_stem(w)
            if len(said) < 4 or not (said.startswith(stem) or stem.startswith(said)):
                continue
            if c.toks[k + 1 : k + 2] and c.toks[k + 1] in _NEGATED_AFTER:
                continue
            return [Understood(code, c.text.strip(), "needs_check")]
    return []


# R4-C1: a negation after an option word in its clause ("şeker hastalığı yok", "tansiyon değil",
# "kalp krizi geçirmedim"). Only these words: a negated verb is often the option itself ("merdiven
# çıkamıyorum" is the stairs limit). A yes, a verb or "başka/diğer" before it ends the option's reach
# ("tansiyon var başka yok").
_OPTION_NEGATIONS = frozenset(
    "yok yoktur yoktu degil degilim degildi olmadi olmamis olmamisti gecirmedim gecirmedi yasamadim "
    "hayir no not never "
    # Sim review r9 (M4): "uyuşma olmuyor/olmuyo/olmaz" (and the Karadeniz "olmayi/olmuyi") deny it.
    "olmuyor olmuyo olmayi olmayu olmuyi olmaz olmazdi olmamisti".split()
)
# Sim review r9 (M4): an option word the patient says was asked ("kusma şimdi sordun ya") quotes the
# question, never an answer: "sordun/sordunuz/soruyorsun/dedin/dediniz" at most two words after it.
_ASKED_BACK = re.compile(
    r"^(?:sordu(?:n|nuz|nuzya|nya)?|soruyo(?:r)?(?:sun|sunuz|n|nuz)|dedi(?:n|niz)|demistin\w*)$"
)
_ASKED_REACH = 3
_OPTION_REACH_END = frozenset("baska diger".split()) | CONTRAST_WORDS
_NONE_OPTION_CODES = frozenset({"none", "hicbiri"})
_CHOICE_KINDS = frozenset({"single_choice", "multi_choice"})
_VAR_MI = re.compile(r"\bvar m[iu]\s*\?")
# Words a bare no to a "var mı?" choice may come with: hedges and not knowing ("yok galiba", "bilmem, yok").
_BARE_NO_EXTRA = frozenset("galiba herhalde sanirim belki bilmem bilmiyorum emin degilim".split())


def _about_kin(item: ItemTerms) -> bool:
    """The item itself asks about a relative ("Bebeğin babasının kan grubu"): no kin guard."""
    return any(_has_kin(tokens(t)) for t in (*item.labels, item.question))


def _option_words(item: ItemTerms, codes: Sequence[str] | None = None) -> set[str]:
    return {
        w
        for code, texts in item.options.items()
        if codes is None or code in codes
        for t in texts
        for w in tokens(t)
        if len(w) >= 3 and w != "?"
    }


def _names_word(w: str, words: set[str]) -> bool:
    return any(_word_is(w, o) is not None or _stem_hit(w, o) for o in words)


def _choice_guard(c: _Ctx) -> tuple[_Ctx, Abstain | None]:
    """The reply without the words that cannot name the patient's own option (R4-C1), and why some were
    set aside: a clause about a relative ("babam şeker var": ``other_person``), a clause that says it
    was never told ("bana söylenmedi") or an option word negated after it in its clause ("şeker
    hastalığı yok"): ``negated_option``. "Hiçbiri" is never set aside for a negation ("hiçbiri yok")."""
    clauses = _clauses(_marked(c.toks, c.text))
    none_words = _option_words(c.item, [k for k in c.item.options if k in _NONE_OPTION_CODES])
    all_words = _option_words(c.item)
    real_words = all_words - none_words
    specific = {w for w in real_words if w not in _GENERIC_OPTION_WORDS}
    kin_ok = not _about_kin(c.item)
    kept: list[list[str]] = []
    reason: Abstain | None = None
    for clause in clauses:
        clause = _before_exclusive(clause, kept, real_words)
        if not clause:
            continue
        if kin_ok and _other_voice(clause):
            reason = "other_person"
            clause = _own_part(clause)  # "babam gibi bende de şeker var" (R5-M3): read, checked
            if not clause:
                continue
        if _told_neg(clause):
            reason = reason or "negated_option"
            kept.append([w for w in clause if _names_word(w, none_words) and not _names_word(w, real_words)])
            continue
        out: list[str] = []
        for k, w in enumerate(clause):
            if _names_word(w, real_words) and _negated_after(clause, k, all_words):
                if _names_word(w, specific):
                    reason = reason or "negated_option"
                continue
            if _names_word(w, real_words) and any(
                _ASKED_BACK.match(v) for v in clause[k + 1 : k + 1 + _ASKED_REACH]
            ):
                reason = reason or "negated_option"  # "kusma şimdi sordun ya": the question quoted
                continue
            out.append(w)
        kept.append(out)
    if reason is None:
        return c, None
    kept = [cl for cl in kept if cl]
    text = ", ".join(" ".join(cl) for cl in kept)
    return _Ctx(c.item, text, [w for cl in kept for w in cl]), reason


# Sim review r14 M10: "başka yer yok", "başka bir şey yok", "başka yerde yok" after a named option.
_EXCLUSIVE_LEAD = frozenset({"baska", "diger"})
_EXCLUSIVE_REST = frozenset(
    "yer yere yerde yerim yerimde yeri bir bi sey seyim hic de da yok yoktur degil olmuyor olmuyo".split()
)


def _names_site(words: Sequence[str]) -> bool:
    """A body site the site table reads in ``words`` ("başım"), for a site item's options."""
    from .body_sites import load_body_sites

    return bool(words) and bool(load_body_sites().sites_in(list(words)))


def _before_exclusive(clause: list[str], kept: Sequence[Sequence[str]], option_words: set[str]) -> list[str]:
    """Sim review r14 M10: "başım, başka yer yok" names "Baş" only: "başka (yer|bir şey) yok" after an
    option named before it (in its clause or an earlier one) is an exclusivity marker, never an option
    negated (``negated_option``). The clause up to that marker; the clause unchanged otherwise."""
    for b, w in enumerate(clause):
        rest = clause[b + 1 :]
        if w not in _EXCLUSIVE_LEAD or not rest or not all(v in _EXCLUSIVE_REST for v in rest):
            continue
        if not any(v in _OPTION_NEGATIONS for v in rest):
            continue
        before = [v for cl in (*kept, clause[:b]) for v in cl]
        if any(_names_word(v, option_words) for v in before) or _names_site(before):
            return clause[:b]
    return clause


def _negated_after(clause: Sequence[str], k: int, option_words: set[str]) -> bool:
    for j in range(k + 1, len(clause)):
        w = clause[j]
        if w in _OPTION_NEGATIONS or tuple(clause[j : j + 2]) in _NO_PHRASES:
            return True
        if w in _YES_WORDS or w in _OPTION_REACH_END:
            return False
        if w not in option_words and _affirmative_verb(w):
            return False
    return False


# Sim review r15 M6: words of the same attribute as an option word ("kızarık", "kızarıklık" for "kırmızı"):
# they name that attribute only, so they make a two-attribute option partial (sent to the end check),
# never an answer on their own.
_ATTR_KIN: dict[str, tuple[str, ...]] = {"kirmizi": ("kizar",)}


#: Items whose two-attribute option was split in pack revision 15 (sign-off item 20).
_SPLIT_OPTION_ITEMS: frozenset[str] = frozenset({"skin_appearance"})


def _partial_options(c: _Ctx) -> list[str]:
    """Options of two attributes ("Kırmızı ve kabarık") the reply names only in part ("kırmızı"): sim
    review r12 (M7). The option's Turkish text joins its attributes with "ve"; a reply that names one
    of them and not the other never picks it."""
    out: list[str] = []
    for code, texts in c.item.options.items():
        words = [w for w in tokens(texts[0]) if w != "?"] if texts else []
        if "ve" not in words:
            continue
        attrs = [w for w in words if w != "ve" and len(w) >= 4 and w not in _GENERIC_OPTION_WORDS]
        named = [
            a
            for a in attrs
            if any(
                _word_is(w, a) is not None or _stem_hit(w, a) or w.startswith(_ATTR_KIN.get(a, ("\0",)))
                for w in c.toks
            )
        ]
        if named and len(named) < len(attrs):
            out.append(code)
    return out


def _guarded_choices(c: _Ctx) -> tuple[list[Understood], Abstain | None]:
    """Multi-choice options named by the patient's own words; with words set aside (``_choice_guard``)
    every option found is checked, and none found is an abstention: never the model lane or the keyword
    reader, which would read "babam şeker var" as the patient's diabetes.

    Sim review r12 (M7): a one-word partial hit on a two-attribute option ("kırmızı" for "Kırmızı ve
    kabarık") is never taken, nor confirmed: nothing is read and the patient chooses from the options
    (``partial_option``)."""
    partial = _partial_options(c)
    if partial:
        # Sim review r13 M3: an option named in full beside the partial one ("kırmızı, biraz da kuru çatlak
        # gibi oldu": "Kuru ya da çatlak") is kept, checked; the partial one is dropped (never guessed).
        # With nothing else named, the patient chooses (``partial_option``).
        kept_ctx, reason = _choice_guard(c)
        # Sim review r14 m4: the full option may be named by its head word only ("kirmizi, bi de kuruyup
        # catliyo": "Kuru ya da çatlak"), read as everywhere else; the partial option goes to the end
        # check (``partial_options``), never the whole reply abstained.
        matched = (
            (_option_match(kept_ctx) or _head_noun_match(kept_ctx) or _around_match(kept_ctx))
            if kept_ctx.toks
            else []
        )
        whole = [u for u in matched if u.value not in partial]
        if whole and reason is None:
            return [replace(u, quote=c.text.strip(), confidence="needs_check") for u in whole], None
        return [], "partial_option"
    kept, reason = _choice_guard(c)
    if reason is None:
        found = _option_match(c) or _head_noun_match(c) or _around_match(c)
        if found and c.item.item_id in _SPLIT_OPTION_ITEMS:
            # Pack revision 15 (2026-12-14, item 20): "Kırmızı ve kabarık" was split, so "kırmızı" is a
            # full option now; an option named by its head word beside it ("kirmizi, bi de kuruyup
            # catliyo": "Kuru ya da çatlak") is still read, checked, as when "kırmızı" was partial.
            seen = {u.value for u in found}
            extra = [u for u in _head_noun_match(c) if u.value not in seen]
            if extra:
                found = [replace(u, quote=c.text.strip(), confidence="needs_check") for u in (*found, *extra)]
        if found and c.item.kind == "multi_choice" and not _negations(c.toks, c.item.labels):
            # Sim review r17 M2: "merdiven dedim ya. yururken de": the option named by its head word is
            # read beside the one said in full, checked (never lost to the full hit).
            seen = {u.value for u in found}
            extra = [u for u in _part_head_match(c) if u.value not in seen]
            if extra:
                found = [replace(u, quote=c.text.strip(), confidence="needs_check") for u in (*found, *extra)]
    else:
        found = (_option_match(kept) or _head_noun_match(kept) or _around_match(kept)) if kept.toks else []
        if not found:
            return [], reason
        found = [replace(u, quote=c.text.strip(), confidence="needs_check") for u in found]
    if any(u.value in _NONE_OPTION_CODES for u in found) and any(
        u.value not in _NONE_OPTION_CODES for u in found
    ):
        # Sim review r9 (M4): "Hiçbiri" beside another option is never offered (nor valid): the options
        # named stay, each checked with the patient.
        found = [
            replace(u, quote=c.text.strip(), confidence="needs_check")
            for u in found
            if u.value not in _NONE_OPTION_CODES
        ]
    return found, None


def _guarded_yes_no_core(c: _Ctx) -> tuple[list[Understood], Abstain | None]:
    """The yes/no reading of the patient's own clauses (R4-C1): a clause about a relative ("annemde
    tansiyon var") is set aside unless it holds the patient's own words ("babam gibi bende de şeker
    var", R5-M3: only those are kept); the rest is read, always checked, and nothing left is an
    abstention. "söylenmedi" (never told) makes any reading checked.

    A red flag (R5-C1): a clause that says one of the flag's own cues, not denied after it, is a
    checked yes whatever another clause denies ("kan görmedim, dışkım kömür gibiydi"). An item with no
    cue at all never takes a "no" from a denial beside other content: it abstains (``_red_flag_mixed``)."""
    item = c.item
    toks, text, kin = c.toks, c.text, False
    clauses = _clauses(_marked(c.toks, c.text))
    if not _about_kin(item):
        own = [cl if not _other_voice(cl) else _own_part(cl) for cl in clauses]
        own = [cl for cl in own if cl]
        if any(_other_voice(cl) for cl in clauses):
            kin = True
            clauses = own
            text = ". ".join(" ".join(cl) for cl in own)
            toks = [w for cl in own for w in cl]
    if kin and not toks:
        return [], "other_person"
    cues = _flag_cues(item)
    if cues:
        asked_segments = _question_segments(c.text)
        readings = [_cue_reading(cl, cues, item.labels, _ends_asked(cl, asked_segments)) for cl in clauses]
        if any(affirmed for affirmed, _ in readings):
            return [Understood("yes", c.text.strip(), "needs_check")], None
        if any(asked is not None for _, asked in readings):
            # R7-C1: "hayır yok. bu felç mi?": the question is no affirmation; what else is said decides,
            # a "no" only, checked; anything else is an abstention, never a yes.
            rest = [
                cl[:asked] if asked is not None else cl
                for cl, (_, asked) in zip(clauses, readings, strict=True)
            ]
            rest = [cl for cl in rest if cl]
            flat = [w for cl in rest for w in cl]
            said = ". ".join(" ".join(cl) for cl in rest)
            read = _read_yes_no(flat, said, item.labels, item.item_id, item.past_event, item.red_flag, item)
            if flat and read.value == "no":
                return [Understood("no", c.text.strip(), "needs_check")], None
            return [], "question"
    if item.red_flag and item.deny_cues:
        # Pack revision 16 (sign-off item 18, sim review r18 M6): "yok dedim ya, yavaş yavaş oldu": the
        # "oldu" of a deny cue's own clause says how it came on, never a yes to the flag.
        kept = [_drop_cue_verb(cl, item) for cl in clauses]
        if kept != list(clauses):
            toks = [w for cl in kept for w in cl]
            text = ". ".join(" ".join(cl) for cl in kept)
    read = _read_yes_no(toks, text, item.labels, item.item_id, item.past_event, item.red_flag, item)
    if read.value == "no" and item.red_flag and not cues and _red_flag_mixed(clauses, item):
        if (
            not _deny_supported(clauses, item)
            and not _own_denial_beside_no_cue(clauses, item)
            and not _only_then_own_denial(clauses, item)
        ):
            return [], "episodic"
        return [Understood("no", c.text.strip(), "needs_check")], None
    if item.item_id in _REGULAR_USE_ITEMS and read.value != "unknown":
        regular = _regular_use(toks, text, item.labels)
        if regular is not None and regular.value != read.value:
            read = regular  # R4-M1: a regular-use reading, never an abstention
        elif read.value is None and _medicine_use(clauses, item.labels):
            read = _YesNo("yes", True)  # R6-M3: "dedim ya tansiyon hapı içiyorum"
        elif read.value is None and not kin and _bare_medicine(item.item_id, toks, c.text):
            read = _YesNo("yes", True)  # r8, F4: "tansiyon hapi": yes plus the entry, both confirmed
    if read.value is None:
        return [], read.abstain or ("other_person" if kin else None)
    check = read.check or kin or _told_neg(c.toks)
    return [Understood(read.value, c.text.strip(), _conf(check), hedged=read.hedged)], read.abstain


# Sim review r9 (M6): not knowing a name ("adını bilmiyorum", "ismini bilmem", "hangisi olduğunu
# bilmiyorum") is about an object, never the answer to the question: those words are set aside.
_NAME_WORDS = re.compile(
    r"^(?:ad|adi|adini|adlari|adlarini|isim|ismi|ismini|isimleri|isimlerini|hangisi|hangisini|hangi"
    r"|markasi|markasini|turu|turunu|cesidi|cesidini)$"
)
_NAME_GLUE = frozenset({"oldugunu", "oldugu", "tam", "pek", "de", "da"})
# Explicit no words (sim review r9, C1): a red flag the story told "yes" is read "no" only from one of
# these, never from a negated verb alone ("uyuşmadı", "tuttamadı").
_EXPLICIT_NO = frozenset(
    "hayir hayr hayi yok yoq yook yo yoo yoktur yoktu mafi mafis olmadi olmamis olmamisti olmuyor olmuyo "
    "olmayi olmayu olmuyi degil degildi no nope never нет لا".split()
)


def _name_unknown_spans(words: Sequence[str]) -> list[tuple[int, int]]:
    """(start, end) of each "<name word> (oldugunu) bilmiyorum" phrase (M6)."""
    out: list[tuple[int, int]] = []
    for p in _UNKNOWN_PHRASES:
        for i in range(len(words) - len(p) + 1):
            ds = [_word_is(words[i + k], p[k]) for k in range(len(p))]
            if not all(d is not None for d in ds) or any(
                d and words[i + k][:1] != p[k][:1] for k, d in enumerate(ds)
            ):
                continue
            j = i - 1
            while j >= 0 and words[j] in _NAME_GLUE:
                j -= 1
            if j >= 0 and _NAME_WORDS.match(words[j]):
                out.append((j, i + len(p)))
    return out


# Relief words said with rest (``item_vocab.RELIEF_NO_ITEMS``): "geçiyor", "geçiyi", "geçti", "azalıyor",
# "düzeliyor", "rahatlıyorum"; a negated form ("geçmiyor", "geçmedi", "geçmez") is none.
_RELIEF = re.compile(r"^(?:gec|azal|duzel|hafifl|rahatl)\w*$")
_RELIEF_NEG = re.compile(
    r"^(?:gec|azal|duzel|hafifl|rahatl)\w*?m(?:[ae]d|[iu]yo|[ae]z|[ae]y)\w*$|^gecmis\w*$"
)
_LONG_WORDS = frozenset("uzun uzuyor uzun suruyor saat saatlerce yarim surdu suruyor devam".split())


def _relief_no(c: _Ctx) -> Understood | None:
    """A checked no to an item asked as "… did not go with rest?" (sim review r9, M2/M8): relief said
    ("yok, durunca geçiyor", "dinlenince geçiyor", "bir iki dakkada geciyi") with no yes word, no failed
    relief, none of the flag's findings, no long time and no number of 20 or more."""
    item, toks = c.item, c.toks
    if item.item_id not in RELIEF_NO_ITEMS or not toks:
        return None
    relief = [w for w in toks if _RELIEF.match(w)]
    if not relief or any(_RELIEF_NEG.match(w) for w in relief):
        return None
    if not any(w.startswith(RELIEF_CONTEXT_STEMS) for w in toks):
        return None  # a bare "geçti" says nothing of rest
    if any(w in _YES_WORDS or w in _LONG_WORDS for w in toks) or _other_voice(toks):
        return None
    if any(n.value >= 20 for n in _numbers(toks)):
        return None
    if any(_cue_spans(toks, stems, True) for stems in item.deny_findings):
        return None
    if any(_cue_spans(toks, stems, ordered) for stems, ordered in _flag_cues(item)):
        return None
    return Understood("no", c.text.strip(), "needs_check")


#: Sim review r10 M6: items asked about rest ("Göğüs ağrınız dinlenirken başladı …?") that a "no" plus
#: "only on exertion" answers ("yok şimdi yok, merdivende oluyor sadece"): the pain comes on exertion,
#: not at rest. A code guard, item-scoped; the decision tables are not changed.
_EXERTION_ONLY_ITEMS = frozenset({"cp_rest_20min"})
_EXERTION_STEMS = (
    "merdiven",
    "yokus",
    "yuru",
    "kosar",
    "kosun",
    "kosunca",
    "efor",
    "egzersiz",
    "spor",
    "tasi",
)
_AT_REST_STEMS = (
    "dinlenirken", "dururken", "otururken", "yatarken", "istirahat", "uyurken", "uykuda", "otururk", "yatar",
)  # fmt: skip
_ONLY_WORDS = frozenset({"sadece", "yalniz", "yalnizca", "ancak", "sade"})
_EXPLICIT_YES = frozenset({"evet", "evt", "aynen", "tabi", "tabii", "elbette", "yes"})


def _exertion_only_no(c: _Ctx) -> Understood | None:
    """A checked no to a rest item (``_EXERTION_ONLY_ITEMS``) when the reply says a no word and that the
    pain comes only on exertion ("yok şimdi yok, merdivende oluyor sadece", "hayır, sadece yürüyünce"):
    it answers the rest premise. Never with a yes word, a rest word, a long time, a number of 20 or more,
    one of the flag's findings or alert cues, or someone else's words."""
    item, toks = c.item, c.toks
    if item.item_id not in _EXERTION_ONLY_ITEMS or not toks:
        return None
    if not any(w in _NO_WORDS for w in toks) or not any(w in _ONLY_WORDS for w in toks):
        return None
    if not any(w.startswith(_EXERTION_STEMS) for w in toks):
        return None
    if any(w.startswith(_AT_REST_STEMS) or w in _EXPLICIT_YES or w in _LONG_WORDS for w in toks):
        return None
    if _other_voice(toks) or any(n.value >= 20 for n in _numbers(toks)):
        return None
    if any(_cue_spans(toks, stems, True) for stems in item.deny_findings):
        return None
    if any(_cue_spans(toks, stems, ordered) for stems, ordered in _flag_cues(item)):
        return None
    return Understood("no", c.text.strip(), "needs_check")


def _stopped_medicine(c: _Ctx) -> bool:
    """The regular-use question answered with a medicine the patient stopped (round-8 open bug): "tansiyon
    hapı içiyordum eskiden ama bıraktım", "eskiden kullanıyordum, kestim". A use verb in the past or a
    stop verb, no use verb in the present."""
    toks = c.toks
    if any(_USE_VERB.match(w) and not _PAST_USE.search(w) for w in toks):
        return False  # a use verb in the present: still taken
    return any(_STOPPED.match(w) or w in _FORMERLY for w in toks)


# Sim review r11b C2: a question that asks whether this is new or different ("… daha önce bildiğiniz baş
# ağrılarınızdan farklı mı?", "yeni mi", "ilk kez mi"): its signed help says "Daha önce hiç baş ağrınız
# olmadıysa Evet diyebilirsiniz", so "never like this before" answers it "yes". Read from the wording.
_NOVELTY_QUESTION = re.compile(r"\b(?:farkli|yeni|degisik|ilk (?:kez|defa|sefer))\s+m[iu]\b")
# "ilk defa", "ilk kez", "daha önce hiç": the first time; a pluperfect denial ("olmamıştı", "ağrımamıştı")
# or "hiç" before a past denial ("hiç böyle olmadı") says it never was so before.
_NOVELTY_PHRASES = (
    ("ilk", "defa"), ("ilk", "kez"), ("ilk", "sefer"), ("ilk", "olarak"), ("daha", "once", "hic"),
)  # fmt: skip
# The same as always ("hep böyle", "her zaman böyle", "eskisi gibi", "aynı"): a "no" to a novelty question.
_SAME_WORDS = frozenset({"hep", "ayni", "aynisi", "eskisi"})
_SAME_PHRASES = (("her", "zaman"), ("her", "seferinde"), ("hep", "boyle"))
_PLUPERFECT_NEG = re.compile(r"^\w{2,}m[ae]m[iu]st[iu]\w*$")
# Sim review r12 (C3): "evet böyle olmazdı" (would not be so), "olmuyordu" (was not so): the negative
# aorist or progressive in the past also says it was never like this before.
_PAST_HABIT_NEG = re.compile(r"^\w{2,}(?:m[ae]zd[iu]|m[iu]yo(?:r)?d[iu])\w*$")


def novelty_question(item: ItemTerms) -> bool:
    """Does the item ask whether the complaint is new or different (``_NOVELTY_QUESTION``)?"""
    return item.kind == "yes_no" and bool(_NOVELTY_QUESTION.search(fold(item.question)))


def _says_novel(toks: Sequence[str]) -> bool:
    """The reply says "never like this before" (``_NOVELTY_PHRASES``, a pluperfect denial, a negative
    aorist or progressive in the past: "olmazdı", "olmuyordu", "hiç" right before a past denial or
    "değildi"); "ilk defa değil" (not the first time) is no novelty."""
    for _a, b in _phrase_spans_ranges(toks, _NOVELTY_PHRASES):
        if not any(w in _NOT_FINE for w in toks[b : b + 2]):
            return True
    for k, w in enumerate(toks):
        if w.isascii() and (_PLUPERFECT_NEG.match(w) or _PAST_HABIT_NEG.match(w)):
            return True
        if w == "hic" and any(
            v in _PAST_DENIAL or v.startswith("degild") or (v.isascii() and _TR_NEG_PAST.match(v))
            for v in toks[k + 1 : k + 3]
        ):
            return True  # "hiç böyle olmadı", "hiç böyle değildi" (r12)
    return False


def _phrase_spans_ranges(toks: Sequence[str], phrases: Sequence[Sequence[str]]) -> list[tuple[int, int]]:
    """(start, end) of each exact occurrence of a phrase in ``toks``."""
    out: list[tuple[int, int]] = []
    for p in phrases:
        n = len(p)
        out += [(i, i + n) for i in range(len(toks) - n + 1) if tuple(toks[i : i + n]) == tuple(p)]
    return out


def _novelty_reading(c: _Ctx) -> tuple[list[Understood], Abstain | None] | None:
    """r11b C2: a novelty question answered "never like this before": a checked yes; with a leading
    explicit no ("hayır, hiç böyle olmamıştı") it is contradictory and abstains. None otherwise."""
    if not novelty_question(c.item) or not c.toks or _other_voice(c.toks):
        return None
    if not _says_novel(c.toks):
        same = any(w in _SAME_WORDS for w in c.toks) or _phrase_spans_ranges(c.toks, _SAME_PHRASES)
        if same and not any(w in _NOT_FINE or w in _YES_WORDS - {"olur", "oluyor"} for w in c.toks):
            return [Understood("no", c.text.strip(), "needs_check")], None  # "hayır hep böyle olur"
        return None
    if c.toks[0] in {"hayir", "hayr", "yok", "yoo", "no"}:
        return [], "episodic"
    return [Understood("yes", c.text.strip(), "needs_check")], None


# Sim review r13 M2: a question about change over time ("… son haftalarda giderek daha sık ya da daha
# şiddetli hâle geldi mi?", "… eskisinden daha sık … gelmeye başladı mı?"). Read from the folded wording;
# "artıyor mu" (with coughing, with a breath) asks about a trigger, not a change, so only "arttı/artmış/
# artmaya" count.
_CHANGE_QUESTION = re.compile(r"\b(?:giderek|daha sik|daha siddetli|eskisinden|art(?:ti|mis|maya))")
# The same as before: "aynı", "hep aynı", "her gün aynı gibi", "eskisi gibi", "hep böyle", "sabit", and a
# negated change verb ("değişmedi", "değişmiyor", "artmadı"). Never "hep" alone ("hep artıyor").
_SAME_CHANGE_WORDS = frozenset({"ayni", "aynisi", "sabit"})
_SAME_CHANGE_PHRASES = (("eskisi", "gibi"), ("hep", "boyle"), ("hep", "oyle"), ("farki", "yok"))
_CHANGE_VERB = re.compile(r"^(?:degis|art(?!ik)|cogal|sikla|siklas|kotules|siddetlen|fazlalas|agirlas)\w*$")
_GROWTH_WORDS = frozenset({"giderek", "gittikce", "gitgide", "beter"})
_MORE_STEMS = ("sik", "siddet", "fazla", "cok", "kotu")  # "daha sık", "daha şiddetli", "daha kötü"
# An explicit yes word ("evet", "aynen", "he"): what a red flag's or a guard's confident yes needs.
_YES_SAID = frozenset({"evet", "evt", "aynen", "tabi", "tabii", "elbette", "yes"}) | frozenset(
    {"he", "hee", "heee", "heeee", "hii", "hiii"}
)


def change_question(item: ItemTerms) -> bool:
    """Does the yes/no item ask whether the complaint changed over time (``_CHANGE_QUESTION``)?"""
    return item.kind == "yes_no" and bool(_CHANGE_QUESTION.search(fold(item.question)))


def _said_yes_word(toks: Sequence[str]) -> bool:
    """The reply says an explicit yes word (``_YES_SAID``) or leads with a yes (``leads_with_yes``)."""
    return leads_with_yes(toks) or any(w in _YES_SAID for w in toks)


def _says_growth(toks: Sequence[str]) -> bool:
    """A change said affirmatively: "artıyor", "gittikçe", "daha sık", "kötüleşti" ("artmadı" is none;
    "artık", now, is none)."""
    for k, w in enumerate(toks):
        if w in _GROWTH_WORDS:
            return True
        if _CHANGE_VERB.match(w) and not w.startswith("degis") and not (w.isascii() and _TR_NEG_VERB(w)):
            return True
        if w == "daha" and k + 1 < len(toks) and toks[k + 1].startswith(_MORE_STEMS):
            return True
    return False


def _says_same(toks: Sequence[str]) -> bool:
    """The reply says it stays the same (``_SAME_CHANGE_WORDS``, ``_SAME_CHANGE_PHRASES``, a negated change
    verb), never "aynı değil"."""
    for k, w in enumerate(toks):
        nxt = toks[k + 1] if k + 1 < len(toks) else ""
        if w in _SAME_CHANGE_WORDS and nxt not in _NOT_FINE:
            return True
        if w.isascii() and _CHANGE_VERB.match(w) and _TR_NEG_VERB(w):
            return True
    return bool(_phrase_spans_ranges(toks, _SAME_CHANGE_PHRASES))


_BARE_THERE = frozenset("var vardi varmis vardir olur oluyor oluyo oluyu oldu".split())


def _bare_there(c: _Ctx) -> bool:
    """r13 M2: the reply's only yes is a bare existence word ("var", "oluyor"): no item word, no change
    said, no other yes word or affirmative verb ("merdivende nefesim daralıyor" is more)."""
    labels = list(c.item.labels)
    if _said_yes_word(c.toks) or _says_growth(c.toks):
        return False
    if any(_names_item(w, c.item.item_id, labels) for w in c.toks):
        return False
    return all(w in _BARE_THERE for w in c.toks if w in _YES_WORDS or _affirmative_verb(w))


def _change_reading(c: _Ctx) -> tuple[list[Understood], Abstain | None] | None:
    """Sim review r13 M2: a change question answered "the same" ("5 gündür var, her gün aynı gibi", "yok,
    hep aynı, ikinci kata çıkınca geliyor"): a checked no; with an explicit yes word it is contradictory
    and abstains. None when the reply says no sameness, or says a change too."""
    if not change_question(c.item) or not c.toks or _other_voice(c.toks):
        return None
    if not _says_same(c.toks) or _says_growth(c.toks):
        return None
    if _said_yes_word(c.toks):
        return [], "episodic"
    return [Understood("no", c.text.strip(), "needs_check")], None


def _red_flag_cue_said(c: _Ctx) -> bool:
    """Does a clause of the patient's own say one of the red flag's cues (the decision table's alerts,
    ``RED_FLAG_CUES``, ``YES_CUES``), not denied (``_cue_reading``)? With no cue at all for the item, the
    item's own term said in an affirmative form in a clause with no free negation counts."""
    item = c.item
    cues = _flag_cues(item) + [(stems, True) for stems in YES_CUES.get(item.item_id, ())]
    clauses = [cl for cl in _clauses(_marked(c.toks, c.text)) if not _other_voice(cl)]
    if cues:
        return any(_cue_reading(cl, cues, item.labels)[0] for cl in clauses)
    labels = list(item.labels)
    for cl in clauses:
        negs = _negations(cl, labels)
        symptom = {k for k, w in enumerate(cl) if _symptom_negation(w, labels)}
        if _affirmed_term(cl, item.item_id, labels, negs, symptom):
            return True
    return False


# Sim review r14 M2: a negation whose scope is a time word ("haftalardır değil", "aylardır değil",
# "yıllardır değildi") corrects the question's premise (how long), it does not answer it.
_TIME_SCOPE_WORD = re.compile(r"^(?:gun|hafta|ay|yil|sene)(?:lar|ler)?(?:d[iu]r|t[iu]r|ca|ce)$")


def _time_premise_spans(toks: Sequence[str]) -> list[tuple[int, int]]:
    """r14 M2: the (start, end) spans of "<time word> değil" in ``toks``, a said-word between allowed
    ("haftalardır dedim mi, değil")."""
    out: list[tuple[int, int]] = []
    for k, w in enumerate(toks):
        if not _TIME_SCOPE_WORD.match(w):
            continue
        j = k + 1
        while j < len(toks) and toks[j] in _SAID_WORDS:
            j += 1
        if j < len(toks) and toks[j] in _NOT_FINE:
            out.append((k, j + 1))
    return out


def _time_premise_reading(c: _Ctx) -> tuple[list[Understood], Abstain | None] | None:
    """Sim review r14 M2: "5 gündür var dedim, haftalardır değil. bu 5 günde biraz arttı gibi" to "…
    son haftalarda giderek daha sık … hâle geldi mi?". The "değil" is a premise correction, never the
    answer: the reply is read again without it. A yes there is checked and also waits in the end check;
    nothing left to read abstains (``premise_correction``), so no reader takes the "değil" for a no."""
    if c.item.kind != "yes_no" or _other_voice(c.toks):
        return None
    spans = _time_premise_spans(c.toks)
    if not spans:
        return None
    words, text = list(c.toks), c.text
    for a, b in reversed(spans):
        words, text = _without_span(words, text, a, b)
    if not words:
        return [], "premise_correction"
    found, abstain = _guarded_yes_no(_Ctx(c.item, text, words))
    if not found:
        return [], abstain or "premise_correction"
    return [
        replace(u, quote=c.text.strip(), confidence="needs_check", end_check=True) for u in found
    ], abstain


# Sim review r14 M7: words of a label part that name nothing on their own ("Aşırı uyku hâli").
_PART_GENERIC = frozenset({"asiri", "hali", "cok", "siddetli", "ani", "yeni", "olan", "gibi", "veya", "olma"})


def _label_parts(item: ItemTerms) -> list[list[str]]:
    """r14 M7: the stems of each part of a red flag's Turkish label joined with "ya da" ("Aşırı uyku hâli
    ya da kafa karışıklığı" → [["uyku"], ["kafa", "karis"]]); empty for any other item."""
    if not item.red_flag or item.kind != "yes_no" or not item.labels:
        return []
    parts = re.split(r"\s+ya da\s+", fold(item.labels[0]))
    if len(parts) != 2:
        return []
    out = [{w[:5] for w in tokens(part) if len(w) >= 4 and w not in _PART_GENERIC} for part in parts]
    # A stem both parts share ("bayıl" in "bayılma ya da bayılacak gibi olma") or a pain word names
    # neither part on its own.
    shared = out[0] & out[1]
    out = [{st for st in stems if st not in shared and not st.startswith("agri")} for stems in out]
    return [sorted(stems) for stems in out] if all(out) else []


def _mixed_parts(c: _Ctx) -> bool:
    """Sim review r14 M7: a two-part red flag (``_label_parts``) answered by affirming one part in a
    clause of its own and denying the other ("uykulu biraz evet, yorgun olduğu için. kafa karışmak
    yok"): neither a yes nor a no. The flow and the end-check edit both read through ``understand``, so
    the same words give the same abstention (they gave "Hayır" and then "Evet", and a RED)."""
    parts = _label_parts(c.item)
    if not parts or _other_voice(c.toks) or "?" in c.text:
        return False
    if _flag_cues(c.item) and _red_flag_cue_said(c):
        return False  # a signed cue of the flag said and not denied: the cue reading decides (R5-C1)
    said: list[set[bool]] = [set(), set()]
    labels = list(c.item.labels)
    for clause in _clauses(_marked(c.toks, c.text)):
        # "kafa tamam", "kafam yerinde": a part said to be fine is denied, like "yok".
        denied = bool(_negations(clause, labels)) or any(
            w in _NOT_FINE or w in _FINE_WORDS or w in _STATE_WORDS for w in clause
        )
        for k, stems in enumerate(parts):
            if any(w.startswith(st) for w in clause for st in stems):
                said[k].add(not denied)
    return (said[0] == {True} and said[1] == {False}) or (said[0] == {False} and said[1] == {True})


# Sim review r15 C2: a question's listed alternatives ("ağrı, baskı ya da sıkışma"): the words before
# "ya da"/"veya" and the comma-separated words before them, in the first sentence of the question.
_ALT_SPLIT = re.compile(r"\s*,\s*|\s+(?:ya da|veya|yahut)\s+")


def _question_alternatives(item: ItemTerms) -> list[str]:
    """Sim review r15 C2: the five-letter stems of the alternatives a yes/no question lists ("Göğsünüzde
    ağrı, baskı ya da sıkışma oluyor mu?" → ["agri", "baski", "sikis"]); empty when it lists fewer than
    two. Only a list closed by "ya da"/"veya" counts, and each alternative is its last word."""
    first = re.split(r"[?.!]", fold(item.question), maxsplit=1)[0]
    if not re.search(r"\s(?:ya da|veya|yahut)\s", first):
        return []
    parts = _ALT_SPLIT.split(first)
    if len(parts) < 2:
        return []
    out: list[str] = []
    for k, part in enumerate(parts):
        words = tokens(part)
        if not words:
            return []
        # The first part ends with the list's first word ("göğsünüzde ağrı"), the last part starts with
        # its last word ("sıkışma oluyor mu").
        word = words[0] if k == len(parts) - 1 else words[-1]
        word = re.sub(r"(?:[iu]?n[iu]z)$", "", word)  # "kafanız" → "kafa": the possessive is no stem
        if len(word) < 4:
            return []
        out.append(word[:5])
    return out


#: C-MED reader P0 (#271 8016861716 §3): the "pain now" items a pressure or tightness in the chest answers
#: as well (kardiyoloji's ``pain_present`` is the "pain now" input of the signed ``r_cp_breathless``).
_PRESSURE_PAIN_ITEMS = frozenset({"pain_present"})
_PRESSURE_STEMS = ("agri", "baski", "basin", "sikis")


def _alternative_yes(c: _Ctx) -> Understood | None:
    """Sim review r15 C2: a reply that denies one of the question's own alternatives and names another
    in a clause with no negation ("ağrı yok aslında, sıkışma gibi", "ağrı değil, baskı var") is a yes,
    checked: the question asked about any of them. Never on a relative's or hearsay reply.

    C-MED reader P0 (#271 8016861716 §3): a bare denial ("yok", "hayır") followed by a clause that names
    one of them with no negation ("yok, sadece baskı hissi", "hayır, baskı gibi bir şey var") is the same
    checked yes, never a "no" that shuts the chest-pain red flags. ``pain_present`` counts a pressure or a
    tightness as its alternatives ("ağrı değil, baskı")."""
    pressure = c.item.item_id in _PRESSURE_PAIN_ITEMS
    alts = list(_PRESSURE_STEMS) if pressure else _question_alternatives(c.item)
    if len(alts) < 2 or _other_voice(c.toks) or "?" in c.text:
        return None
    labels = list(c.item.labels)
    denied: set[int] = set()
    affirmed: set[int] = set()
    bare_denial = False
    # pain_present also cuts at "ama"/"sadece" ("göğsümde sıkışma var ama ağrı yok"); elsewhere a clause is
    # read whole ("hayır kusmadım ama midem bulanıyor" denies the question's "bulanıklık" too).
    for clause in _segments(c) if pressure else _clauses(_marked(c.toks, c.text)):
        negative = bool(_negations(clause, labels)) or any(w in _NOT_FINE or w in _FINE_WORDS for w in clause)
        named = {k for k, stem in enumerate(alts) if any(w.startswith(stem) for w in clause)}
        (denied if negative else affirmed).update(named)
        # A bare "yok"/"hayır" only ("hayır kusmadım" denies something else, never the question).
        bare_denial = bare_denial or (
            bool(clause) and all(w in _LEAD_NO or w in {"yoktur", "hic"} for w in clause)
        )
    if (denied or bare_denial) and affirmed - denied:
        return Understood("yes", c.text.strip(), "needs_check")
    return None


#: C-MED reader P0 (#271 8017017400): a question that asks about any time ("… oluyor mu? Şu anda olmasa
#: bile."): a "not now" there denies only the present.
_ANY_TIME_QUESTION = re.compile(r"\bolmasa bile\b")
_P0_NOW_WORDS = frozenset({"simdi", "simdilik", "artik"})
_NOW_FIRST = frozenset({"su"})
_NOW_SECOND = frozenset({"an", "anda", "anlik"})
_THERE_VERBS = frozenset(
    "var vardi vardir varmis oluyor oluyo oluyordu oluyodu olur oluyu oldu olmustu olmus olabiliyor".split()
)
#: C-MED reader P0: a no said, then taken back ("yok, hayır, aslında evet").
_CORRECTION_WORDS = frozenset({"aslinda", "pardon", "yanlis", "yani"})


def _now_denial_spans(toks: Sequence[str]) -> list[tuple[int, int]]:
    """The (start, end) spans of "şimdi yok", "şu an(da) yok", "artık yok" in ``toks``."""
    out: list[tuple[int, int]] = []
    for k, w in enumerate(toks):
        j = (
            k + 1
            if w in _P0_NOW_WORDS
            else k + 2
            if w in _NOW_FIRST and k + 1 < len(toks) and toks[k + 1] in _NOW_SECOND
            else 0
        )
        if j and j < len(toks) and (toks[j] in {"yok", "yoktur", "degil"} or _is_negation(toks[j])):
            out.append((k, j + 1))
    return out


def _any_time_yes(c: _Ctx) -> Understood | None:
    """C-MED reader P0 (#271 8016861716 §3, 8017017400), to a question asked for any time ("Şu anda olmasa
    bile."): a "not now" beside a clause that says it happens or happened ("şu an yok, merdivende oluyor",
    "şimdi yok ama dün vardı", "eskiden vardı şimdi yok") is a yes, checked. And a no taken back with an
    explicit yes ("yok, hayır, aslında evet") is a checked yes on any yes/no question. Never on a
    relative's or hearsay reply or a question back."""
    toks = c.toks
    if c.item.kind != "yes_no" or not toks or "?" in c.text or _other_voice(toks) or reported_speech(toks):
        return None
    quote = c.text.strip()
    for k, w in enumerate(toks):
        if (
            w == "evet"
            and k > 0
            and toks[k - 1] in _CORRECTION_WORDS
            and any(x in _LEAD_NO for x in toks[: k - 1])
        ):
            if not any(_is_negation(x) or x in _LEAD_NO for x in toks[k + 1 :]):
                return Understood("yes", quote, "needs_check")
    if not _ANY_TIME_QUESTION.search(fold(c.item.question)):
        return None
    spans = _now_denial_spans(toks)
    if not spans:
        return None
    words, text = list(toks), c.text
    for a, b in reversed(spans):
        words, text = _without_span(words, text, a, b)
    if any(_is_negation(w, list(c.item.labels)) or w in _LEAD_NO for w in words):
        return None
    if any(w in _THERE_VERBS for w in words):
        return Understood("yes", quote, "needs_check")
    return None


_NEG_ABILITY_QUESTION = re.compile(r"\w[ae]m[iu]yor\s+m[iu]s[iu]n[iu]z\b")


def _negative_question_denial(c: _Ctx) -> bool:
    """Sim review r15 (C1, calibration): a question put in the negative ("hiç dışkılayamıyor musunuz?")
    answered with a negated verb and no no-word ("tuvalete çıkamıyorum") or with "normal değil": the
    negation agrees with the question, never a "no". The reader abstains, so the patient is asked again."""
    if c.item.kind != "yes_no" or not _NEG_ABILITY_QUESTION.search(fold(c.item.question)):
        return False
    if _flag_cues(c.item) and _red_flag_cue_said(c):
        return False  # a red flag's own cue said ("idrar yapamıyorum"): the cue reading decides (R5-C1)
    words = c.toks
    if _TOILET_QUESTION.search(fold(c.item.question)) and any(
        w in _FINE_WORDS and k + 1 < len(words) and words[k + 1] in _NOT_FINE for k, w in enumerate(words)
    ):
        return True  # "tuvalet normal değil"
    if any(w in _EXPLICIT_NO or w in {"yok", "yoktur"} for w in words):
        return False
    return any(w.isascii() and _TR_NEG_VERB(w) and len(w) >= 6 for w in words)


def _repeats_negative_question_verb(c: _Ctx) -> bool:
    """r15: the reply's negated verb is the negative question's own verb ("gaz çıkaramıyorum" to "… gaz
    çıkaramıyor musunuz?"): it says yes in the question's words; checked."""
    asked = [w[:6] for w in tokens(c.item.question) if len(w) >= 8 and re.search(r"[ae]m[iu]yor$", w)]
    if not asked:
        return False
    return any(w.isascii() and _TR_NEG_VERB(w) and w.startswith(tuple(asked)) for w in c.toks)


# Sim review r16 M2: place words before "geçmedi" make it "did not spread" ("başka yere geçmedi").
_PLACE_STARTS = ("yer", "taraf", "baska", "diger", "vucud", "kol", "bacak", "yuz")
_SPREAD_AFFIRM = ("yayil", "buyu", "gec", "sic", "dagil")


def _spread_denied(c: _Ctx) -> Understood | None:
    """Sim review r16 M2: to a question about spreading ("… başka yerlerine yayılıyor mu?"), a negated
    "geç-" right after a place word ("yok başka yere geçmedi, ellerde sadece") denies the spread: a
    checked no, never the symptom negation "did not go away". None when the reply also affirms a spread
    or growth verb, or is about someone else."""
    if "yayil" not in fold(c.item.question) or _other_voice(c.toks):
        return None
    toks = c.toks
    denied = any(
        w.startswith("gecm") and any(toks[j].startswith(_PLACE_STARTS) for j in range(max(0, k - 2), k))
        for k, w in enumerate(toks)
    )
    if not denied:
        return None
    if any(w.startswith(_SPREAD_AFFIRM) and not _is_negation(w) and _affirmative_verb(w) for w in toks):
        return None
    return Understood("no", c.text.strip(), "needs_check")


def _guarded_yes_no(c: _Ctx) -> tuple[list[Understood], Abstain | None]:
    if (premise := _time_premise_reading(c)) is not None:
        return premise
    if (spread := _spread_denied(c)) is not None:
        return [spread], None
    if (alternative := _alternative_yes(c)) is not None:
        return [alternative], None
    if (any_time := _any_time_yes(c)) is not None:
        return [any_time], None
    if _negative_question_denial(c):
        if _repeats_negative_question_verb(c):
            return [Understood("yes", c.text.strip(), "needs_check")], None  # "gaz çıkaramıyorum"
        return [], "symptom_negation"
    if (
        c.item.item_id in _REGULAR_USE_ITEMS
        and c.toks
        and not _other_voice(c.toks)
        and occasional_use(c.text)
        and not _stopped_medicine(c)
        and (regular := _regular_use(c.toks, c.text, c.item.labels)) is not None
        and regular.value == "yes"
    ):
        # Pack revision 15 (sign-off item 24, reverses R7-m5): "düzenli yok, ağrı kesici içiyom arada"
        # is a checked yes, with the as-needed note on the medicine entry (never a "no" from "yok").
        return [Understood("yes", c.text.strip(), "needs_check")], None
    if (clear := _clear_r14(c)) is not None:
        return [clear], None
    return _guarded_yes_no_plain(c)


# Sim review r14 M10: clear answers the reader abstained on ("episodic").
_LEAD_NO = frozenset({"yok", "hayir", "hayr", "yoo", "yo", "no"})
_MILD_OR_SLOW = frozenset("biraz az azcik azicik hafif hafiften yavas yavastan yavasca azar".split())


def _question_word(word: str, item: ItemTerms) -> bool:
    return len(word) >= 4 and any(q[:4] == word[:4] for q in tokens(item.question) if len(q) >= 4)


def _clear_r14(c: _Ctx) -> Understood | None:
    """Sim review r14 M10, each a checked reading (never with a relative's words or a question back):

    * a leading no with a reassurance and no affirmative verb ("yok gözüm iyi"): no;
    * a leading no whose other words only deny the question's own words or say it was slow or mild
      ("yok, birden değil. yavaş yavaş. çok değil, biraz" to "… birden başladı ve çok mu şiddetli?"): no;
    * not a red flag: every clause that names the item denies it, every other clause names another
      symptom ("kusmak yok. bazen mide bulantı biraz, ama kusmak yok"): no; "bazen" is about the nausea;
    * a leading explicit yes whose first clause names the item in the question's words, undenied
      ("evet dedim ya sıkışma oluyo, ağrı değil tam" to "… ağrı, baskı ya da sıkışma oluyor mu?"): yes.
    None otherwise: the usual reading decides."""
    item, toks = c.item, c.toks
    if not toks or "?" in c.text or _other_voice(toks) or reported_speech(toks):
        return None
    labels = list(item.labels)
    quote = c.text.strip()
    no = Understood("no", quote, "needs_check")
    clauses = _clauses(_marked(toks, c.text))
    cue_said = bool(_flag_cues(item)) and _red_flag_cue_said(c)
    if toks[0] in _LEAD_NO and not cue_said and not leads_with_yes(toks):
        rest = toks[1:]
        calm = not any(w in _SOMETIMES_WORDS or w in CONTRAST_WORDS for w in rest)
        verbs = [
            w for w in rest if _affirmative_verb(w) and not _is_negation(w, labels) and w not in _FINE_WORDS
        ]
        fine = [k for k, w in enumerate(rest) if w in _FINE_WORDS or w in _STATE_WORDS]
        if calm and fine and not verbs and not any(v in _NOT_FINE for k in fine for v in rest[k + 1 : k + 2]):
            return no
        # "biraz" is a filler only to a severity question ("çok değil, biraz"); "yok, biraz" to any other
        # question may mean "a little", never read here.
        severity = bool(_SEVERE_QUESTION.search(fold(item.question)))
        only_denied, denied_word = True, False
        for k, w in enumerate(rest):
            nxt = rest[k + 1] if k + 1 < len(rest) else ""
            if w in _GRADUAL:
                denied_word = True
                continue
            if w in _NO_WORDS or w in _NOT_FINE or w in _GLUE or (severity and w in _MILD_OR_SLOW):
                continue
            if nxt in _NOT_FINE and (_question_word(w, item) or w in {"cok", "oyle", "boyle"}):
                denied_word = denied_word or _question_word(w, item)
                continue
            only_denied = False
            break
        if calm and only_denied and denied_word:
            return no
    # Never on a red flag: there another clause may be the flag itself ("ateşim yok, ama boynum kaskatı").
    if not item.red_flag and not leads_with_yes(toks) and not any(w in _YES_SAID for w in toks):
        named = [cl for cl in clauses if any(_names_item(w, item.item_id, labels) for w in cl)]
        others = [cl for cl in clauses if cl not in named]
        if (
            named
            and all(_negations(cl, labels) for cl in named)
            and not any(
                _affirmative_verb(w) and _names_item(w, item.item_id, labels) for cl in named for w in cl
            )
            and others
            and all(any(_other_item_symptom(w, item.item_id) for w in cl) for cl in others)
        ):
            return no
    if leads_with_yes(toks) or toks[0] in _YES_SAID:
        first = clauses[0]
        if not _negations(first, labels) and any(
            _question_word(w, item) and not _is_negation(w, labels) for w in first[1:]
        ):
            return Understood("yes", quote, "needs_check")
    return None


#: Sim review r19 M2: findings with no item of their own in the reader's vocabulary, named beside a "no"
#: ("morluk var sadece büyüyo"): a bruise, a swelling (folded word starts).
_OTHER_FINDING_STEMS = ("morluk", "morar", "morard", "curuk", "sislik", "sisme", "sisti", "sisiy", "sisik")
#: Alarm stems (``ALARM_STEMS``) that may be the other finding beside a "no" to an item that is no red flag
#: and guards none: breathlessness ("nefesim daralıyo"), blurred sight ("gözüm bulanıklaşıyo").
_SOFT_ALARMS = ("nefes", "bulan")
_ASIDE_WORDS = frozenset({"var", "vardi", "oluyo", "oluyor", "bi", "bir", "biraz", "az", "de", "da"})


def _segments(c: _Ctx) -> list[list[str]]:
    """The clauses of the reply, also cut at every contrast word ("ama", "sadece"), which is dropped."""
    out: list[list[str]] = [[]]
    for w in _marked(c.toks, c.text):
        if w == _MARK or w in CONTRAST_WORDS:
            out.append([])
        else:
            out[-1].append(w)
    return [s for s in out if s]


def _no_beside_other_finding(c: _Ctx) -> Understood | None:
    """Sim review r19 M2: the reader abstained ("episodic") on a no said beside other content ("zikzak
    yok ama arada gözüm bulanıklaşıyo", "kanama yok. morluk var sadece büyüyo", "yok ama nefesim
    daralıyo"). When every clause with a negation is a whole denial (``_denial_prefix``) and every other
    clause names a finding of another item and nothing of this one, the no is kept, checked, and waits in
    the end check; the booth keeps the other clause through the reply facts. On a red flag or an item
    that guards one, the denial must name the item's own subject (its words or the question's), and the
    other clause may share no word start with the item's label, question or cues and say no alarm word.
    None otherwise: the abstention stands (a yes or an unsure is never turned into a no)."""
    item, toks = c.item, c.toks
    if not toks or "?" in c.text or _other_voice(toks) or reported_speech(toks) or _said_yes_word(toks):
        return None
    labels = list(item.labels)
    strict = item.red_flag or item.item_id in RED_FLAG_GUARDS
    segments = _segments(c)
    denials = [s for s in segments if _negations(s, labels)]
    others = [s for s in segments if not _negations(s, labels)]
    if not denials or not others:
        return None
    if any(_denial_prefix(s, item) is None for s in denials):
        return None
    subject = any(
        _names_item(w, item.item_id, labels) or _question_word(w, item)
        for s in denials
        for w in s
        if w not in _NO_WORDS and not _is_negation(w, labels)
    )
    if strict and not subject:
        return None
    cues = _flag_cues(item)
    related = {t[:3] for text in (*item.labels, item.question) for t in tokens(text) if len(t) >= 3}
    related |= {stem[:3] for stems, _ in cues for stem in stems if len(stem) >= 3}
    quiet = _GLUE | _SAID_WORDS | _FILLERS | _SOMETIMES_WORDS | _YES_WORDS | _ASIDE_WORDS
    finding = False
    for seg in others:
        if any(_cue_spans(seg, stems, ordered) for stems, ordered in cues):
            return None
        for w in seg:
            if w in quiet or len(w) < 3 or w.isdigit():
                continue
            if _names_item(w, item.item_id, labels):
                return None
            alarm = _alarm_word(w)
            if alarm and (strict or not w.startswith(_SOFT_ALARMS)):
                return None
            if strict and w[:3] in related:
                return None
            if w.startswith(_OTHER_FINDING_STEMS) or _other_item_symptom(w, item.item_id) or alarm:
                finding = True
    if not finding:
        return None
    return Understood("no", c.text.strip(), "needs_check", end_check=True)


def _guarded_yes_no_plain(c: _Ctx) -> tuple[list[Understood], Abstain | None]:
    """r11b C2 safety invariant on ``_guarded_yes_no_inner``: a reply that starts with an explicit yes
    word ("evet …") is never a "no"; a reading that says "no", or none beside a negation (which the
    keyword reader would take as a "no"), abstains.

    Sim review r12 (C1): on a red flag, a reply that holds a negation and says none of the flag's cues
    is never a "yes" ("uykulu değil, yorgun sadece. kafa tamam"): it abstains."""
    found, abstain = _guarded_yes_no_inner(c)
    if change_question(c.item) and not _other_voice(c.toks):
        said = [u.value for u in found]
        if said == ["yes"] and _bare_there(c) and not (c.item.red_flag and _red_flag_cue_said(c)):
            # Sim review r13 M2: "var" (it is there) to "… giderek daha sık hâle geldi mi?" says nothing
            # about a change: no reading, the question is put again. A red flag's own signed cue ("bacağım
            # gergin", pack revision 33) is a checked yes as everywhere (P6).
            return [], "episodic"
        if said == ["no"] and _says_growth(c.toks):
            return [], "episodic"  # "aynı değil, arttı": a change said beside a no word is never a no
        if not found and abstain is None and _says_growth(c.toks) and not _negations(c.toks, c.item.labels):
            return [Understood("yes", c.text.strip(), "needs_check")], None  # "hep artıyor"
    if (
        c.item.red_flag
        and [u.value for u in found] == ["yes"]
        and _negations(c.toks, c.item.labels)
        and not leads_with_yes(c.toks)
        and not _red_flag_cue_said(c)
    ):
        return [], "episodic"
    if not leads_with_yes(c.toks):
        return found, abstain
    if [u.value for u in found] == ["no"] or (
        not found and abstain is None and _negations(c.toks, c.item.labels)
    ):
        return [], "episodic"
    return found, abstain


# Sim review r11b M5: words that only say "you just asked" ("şimdi sordun, kusmadım dedim"): a clause of
# them (with "şimdi") is no content and no time.
_ASKED_WORDS = frozenset("sordun sordunuz soruyorsun soruyosun soruyon sormustun sormustunuz".split())
_REASSURE_WORDS = _FINE_WORDS | _STATE_WORDS | frozenset({"ayni", "aynisi", "gibi"})
_SUDDEN_QUESTION = re.compile(r"\b(?:birden|aniden|ani)\b")
_GRADUAL = frozenset({"yavas", "yavastan", "yavasca", "azar"})


def _question_word(w: str, item: ItemTerms) -> bool:
    """``w`` shares its first four letters with a word of the item's question ("oturunca" for
    "otururken"): the patient answers in the question's own terms."""
    return len(w) >= 4 and any(len(q) >= 4 and q[:4] == w[:4] for q in tokens(item.question))


def _denial_prefix(clause: Sequence[str], item: ItemTerms) -> tuple[int, bool] | None:
    """(length, reassured) of the explicit denial that is the whole of ``clause`` ("yok", "hayır",
    "bayılmak yok", "kusmadım dedim", "yok şu an oturunca iyiyim"): only no words, negated verbs, the
    item's own words, glue, "dedim" and reassurance ("iyiyim", "aynı"); "şimdi/şu an" only when the item
    asks about now. None when the clause holds anything else ("yok pek")."""
    labels = list(item.labels)
    if any(w in _REASSURE_WORDS and v in _NOT_FINE for w, v in zip(clause, clause[1:], strict=False)):
        return None  # "nefes normal değil", "iyi değilim": not fine, never a no (r8 F4)
    now_ok = asks_now(item)
    now = _phrase_spans(list(clause), _NOW_PHRASES)
    # "yok öyle bir şey yok" (sim review r12, M2), "yok öyle değil" (r13, M3)
    such = _phrase_spans(list(clause), _GLUE_PHRASES + _NOT_SO_PHRASES)
    end = 0
    reassured = False
    seen_no = False
    for k, w in enumerate(clause):
        is_no = w in _NO_WORDS or w in _NOT_FINE or _is_negation(w, labels)
        if is_no and _foreign_negated_verb(w, item.item_id, labels) and w.startswith(_SYMPTOM_VERB_STEMS):
            break  # Sim review r17 C2: "kusmadım" denies vomiting, never the nausea item
        if is_no:
            seen_no = True
        elif w in _REASSURE_WORDS or (w in _GRADUAL and _SUDDEN_QUESTION.search(fold(item.question))):
            reassured = True
        elif w in _NOW_WORDS or k in now:
            if not now_ok:
                return None  # "hayır, şimdi yok" to a past event stays open (R2-M6)
        elif not (
            k in such
            or w in _GLUE
            or w in _FILLERS
            or w in _SAID_WORDS
            or _names_item(w, item.item_id, labels)
            or _question_word(w, item)
        ):
            break
        if seen_no:
            end = k + 1
    if not seen_no or end != len(clause):
        return None  # the denial is its whole clause: "yok pek. …" (not really) is no clear no
    reassured = reassured and any(w in _REASSURE_WORDS or w in _GRADUAL for w in clause[:end])
    return end, reassured


def _alarm_word(w: str) -> bool:
    """An alarm word (``item_vocab.ALARM_STEMS``); "bulantı" (nausea) is none, "bulanık" (blurred) is."""
    return len(w) >= 4 and w.startswith(ALARM_STEMS) and not w.startswith("bulanti")


_MILD_WORDS = frozenset("biraz az azcik azicik hafif hafiften".split())
_SEVERE_WORDS = frozenset("cok siddetli fena dayanilmaz birden aniden ani".split())
_SEVERE_QUESTION = re.compile(r"\bsiddetli\b")


def _related_stems(item: ItemTerms) -> set[str]:
    """First three letters of every word of the item's labels, question and flag cues."""
    related = {t[:3] for text in (*item.labels, item.question) for t in tokens(text) if len(t) >= 3}
    return related | {stem[:3] for stems, _ in _flag_cues(item) for stem in stems if len(stem) >= 3}


def _mild_pain(words: Sequence[str], item: ItemTerms) -> bool:
    """A clause that says only a little pain ("biraz ağrı", "hafif sancı") to a flag asked as very severe
    ("çok şiddetli", sim review r12 M2): a mild word, a pain word, no severity word and nothing else."""
    if not _SEVERE_QUESTION.search(fold(item.question)) and not any(
        _SEVERE_QUESTION.search(fold(label)) for label in item.labels
    ):
        return False
    if any(w in _SEVERE_WORDS for w in words) or not any(w in _MILD_WORDS for w in words):
        return False
    if not any(w.startswith(_PAIN_F) for w in words):
        return False
    return all(w in _MILD_WORDS or w.startswith(_PAIN_F) or w in _GLUE or w in _FILLERS for w in words)


# Sim review r16 M2: "çok değil", "o kadar değil", "pek değil": the severity the question asks is denied.
_NOT_SO_MUCH_HEAD = frozenset({"cok", "pek", "fazla", "kadar", "siddetli"})
_NOT_SO_MUCH_GLUE = frozenset({"o", "oyle", "ama", "yani", "de", "da", "ki", "hic"})


def _not_so_severe(words: Sequence[str], item: ItemTerms) -> bool:
    """Sim review r16 M2: a clause that only denies the severity ("çok değil", "o kadar değil") to a flag
    asked as very severe ("… birden başladı ve çok mu şiddetli?"): it leaves the denial before it
    standing ("yok yok, biraz agri. cok degil")."""
    if not _SEVERE_QUESTION.search(fold(item.question)) and not any(
        _SEVERE_QUESTION.search(fold(label)) for label in item.labels
    ):
        return False
    said = [w for w in words if w not in _NOT_SO_MUCH_GLUE and w not in _FILLERS]
    return len(said) == 2 and said[0] in _NOT_SO_MUCH_HEAD and said[1] in _NOT_FINE


def _question_word_denied(words: Sequence[str], item: ItemTerms) -> bool:
    """Sim review r17 M4: a clause that only denies a word of the question ("birden değil" to "Karın
    ağrınız birden başladı ve çok mu şiddetli?"): the denial before it stands."""
    said = [w for w in words if w not in _NOT_SO_MUCH_GLUE and w not in _FILLERS]
    return len(said) == 2 and _question_word(said[0], item) and said[1] in _NOT_FINE


_BARE_HAPPEN = re.compile(r"^ol(?:u|ur|uyor|uyo|uyi|du|dugu|unca|ursa|abil)\w*$")


def _now_residue(words: Sequence[str], item: ItemTerms) -> bool:
    """After "şimdi yok" to an item asked about now (sim review r12, M2): a clause about something else
    ("ha aklıma geldi", "tansiyon hapının adı belok, sabah bir tane içiyrum"), residue for staff. Never
    one that may say the symptom at another time: a bare "olur/oluyor", a pain word, an exertion, a
    peak or frequency cue, an alarm word, an item word."""
    labels = list(item.labels)
    for w in words:
        if (
            _BARE_HAPPEN.match(w)
            or w.startswith(_PAIN_F)
            or w.startswith(_EXERTION_STEMS)
            or w in _SOMETIMES_WORDS
            or _alarm_word(w)
            or _names_item(w, item.item_id, labels)
        ):
            return False
    return _time_cue(list(words)) != "peak" and not _phrase_spans(list(words), _SOMETIMES_PHRASES)


def _harmless(
    words: Sequence[str], item: ItemTerms, reassured: bool, such: bool = False, now_head: bool = False
) -> bool:
    """A clause after a clear denial that leaves it standing (r11b M5): it names nothing of the item
    (no item word, flag cue, finding or alarm word) and affirms nothing at another time, unless what it
    affirms is plainly another complaint ("sadece yorgun", "biraz mide bulantı bazen") or reassurance
    ("aynı gibi"), or the denial itself said the patient is fine ("oturunca iyiyim, gece oluyor")."""
    labels = list(item.labels)
    fine, not_fine = _fine_spans(words, item.item_id, labels)
    if fine and not not_fine and all(k in fine or w in _GLUE or w in _FILLERS for k, w in enumerate(words)):
        return True  # "kafa tamam", "nefesim rahat" (sim review r12, C1): the item said to be fine
    if _mild_pain(words, item):
        return True  # "yok, biraz ağrı" to "… birden başladı ve çok mu şiddetli?" (sim review r12, M2)
    if _not_so_severe(words, item):
        return True  # "yok yok, biraz agri. cok degil" (sim review r16, M2)
    if _question_word_denied(words, item):
        return True  # "yok, birden değil. biraz ağrı, hafif" (sim review r17, M4)
    # After a "such" denial, "gibi" (like) is no item word, though the label says "yırtılır gibi" (r13 M3).
    if any(_names_item(w, item.item_id, labels) for w in words if not (such and w == "gibi")):
        return False
    if any(_cue_spans(words, stems, ordered) for stems, ordered in _flag_cues(item)):
        return False
    if any(_cue_spans(words, stems, True) for stems in item.deny_findings):
        return False
    if _other_voice(words) or any(_is_negation(w, labels) or w in _NOT_FINE for w in words):
        return False  # "yok, durunca da geçmez": a denied relief is the flag's finding (A2 semantics 2)
    if such and item.red_flag:
        # "yok öyle bir şey yok, sıkışıyı sadece" to the tearing flag (sim review r12, M2): "such a thing"
        # denied, then a word with nothing of the flag (no word sharing three letters with its labels,
        # question or cues): the patient describes another pain, a checked no.
        # "gibi" (like) is a function word: "sıkışma gibi" shares nothing with "yırtılır gibi" (r13, M3).
        related = _related_stems(item)
        return not any(len(w) >= 3 and w[:3] in related for w in words if w not in _GLUE and w != "gibi")
    if now_head and _now_residue(words, item):
        return True
    nausea = _nausea_at(words)
    if any(_alarm_word(w) for k, w in enumerate(words) if k not in nausea):
        return False
    affirms = any(
        w not in _NOW_WORDS
        and w not in _REASSURE_WORDS
        and not _is_negation(w, labels)
        and (_affirmative_verb(w) or bool(_PROGRESSIVE_F.search(w)))  # dialect "kalıyrum" too
        for w in words
    )
    if not affirms:
        return True
    if _reassures(words, item.item_id, labels, item.question):
        return True
    if _other_symptom(words, item) or _other_topic(words, item):
        return True
    return reassured


def _nausea_at(words: Sequence[str]) -> set[int]:
    """Sim review r13 M3: indices of "bulan-" said right after "mide/midem" ("midem bulanıyor"): nausea,
    another complaint, never the alarm "bulanık" (blurred sight) or "bilinç bulanıklığı"."""
    return {
        k
        for k, w in enumerate(words)
        if k > 0 and w.startswith("bulan") and not w.startswith("bulanik") and words[k - 1].startswith("mide")
    }


def _clear_no(c: _Ctx) -> Understood | None:
    """Sim review r11b M5: a reply that opens with an explicit no ("yok, aynı gibi", "bayılmak yok.
    sadece yorgun", "kusmak yok. biraz mide bulantı bazen", "yok yok, yavaş yavaş", "şimdi sordun,
    kusmadım dedim") whose other clauses are all ``_harmless``: a checked no, never an abstention. The
    episodic abstention stays when another clause affirms the item at another time ("şimdi yok,
    merdivende oluyor dedim" to a "now" item). None when the rule does not apply."""
    item = c.item
    clauses = [
        cl
        for cl in _clauses(_marked(c.toks, c.text))
        if not (any(w in _ASKED_WORDS for w in cl) and all(w in _ASKED_WORDS or w in _NOW_WORDS for w in cl))
    ]  # "şimdi sordun": no content, no time
    if not clauses:
        return None
    head = _denial_prefix(clauses[0], item)
    if head is None:
        return None
    end, reassured = head
    such = bool(_phrase_spans(list(clauses[0][:end]), _GLUE_PHRASES + _NOT_SO_PHRASES))
    head_words = list(clauses[0][:end])
    now_head = asks_now(item) and (
        any(w in _NOW_WORDS for w in head_words) or bool(_phrase_spans(head_words, _NOW_PHRASES))
    )
    rest = [clauses[0][end:], *clauses[1:]]
    if all(_harmless(cl, item, reassured, such, now_head) for cl in rest if cl):
        return Understood("no", c.text.strip(), "needs_check")
    return None


# Sim review r11b m5: an operation named by what was done ("sezaryen oldum bi kere") answers "Daha önce
# ameliyat oldunuz mu?" yes. Procedures that are operations themselves (folded word starts) …
_PROCEDURE_STEMS = (
    "sezaryen", "sezeryan", "sezeryen", "sezaryan", "baypas", "bypass", "histerektomi", "apandektomi",
)  # fmt: skip
# … and conditions that are an operation only with a verb of having it done ("fıtık ameliyatı", "bademcik
# aldırdım", "katarakt oldum"); "fıtığım var" is the condition, never an operation.
_OPERATED_STEMS = (
    "apandisit", "fitik", "fitig", "bademcik", "katarakt", "safra", "protez", "rahim", "rahm", "menisk",
)  # fmt: skip
_DONE_VERB = re.compile(r"^(?:oldu|olmus|aldir|alin|aldil|yaptir|yapil|takil|taktir|degistir)\w*$")
_SURGERY_QUESTION = re.compile(r"\bameliyat")


def _procedure_yes(c: _Ctx) -> Understood | None:
    """r11b m5: to an operation question (its text names "ameliyat"), a clause of the patient's own with
    a procedure (``_PROCEDURE_STEMS``) or an operated condition with a done verb (``_OPERATED_STEMS``,
    ``_DONE_VERB``) and no negation: a checked yes. None otherwise."""
    if not _SURGERY_QUESTION.search(fold(c.item.question)):
        return None
    for clause in _clauses(_marked(c.toks, c.text)):
        if _other_voice(clause) or any(_is_negation(w) or w in _NOT_FINE for w in clause):
            continue
        if any(w.startswith(_PROCEDURE_STEMS) for w in clause) or (
            any(w.startswith(_OPERATED_STEMS) for w in clause) and any(_DONE_VERB.match(w) for w in clause)
        ):
            return Understood("yes", c.text.strip(), "needs_check")
    return None


def _label_restated(c: _Ctx) -> Understood | None:
    """r11b M2: a reply that says the item's own Turkish label of two or more words ("kolestrol yuksek",
    "tansiyon, bi de kolestrol yuksek" to "Yüksek kolesterol"), every label word as a word start of the
    patient's own words, with no negation, hedge, not knowing or question: a checked yes. Never on a
    red flag (those need their own cues)."""
    item = c.item
    if item.red_flag or not item.labels or "?" in c.text or _other_voice(c.toks):
        return None
    label = [w for w in tokens(item.labels[0]) if len(w) >= 3]
    if len(label) < 2 or any(_is_negation(w) or w in _NOT_FINE for w in c.toks):
        return None
    if _hedged(c.toks):
        return None
    if all(any(w.startswith(lw[:5]) for w in c.toks) for lw in label):
        return Understood("yes", c.text.strip(), "needs_check")
    return None


# Sim review r12 (M2): the now-pain question ("Şu anda vücudunuzun herhangi bir yerinde ağrı var mı?",
# label "Şu anda ağrı": no word of its own but the generic "ağrı") answered with a place that aches now.
_PAIN_NOW_ITEMS = frozenset({"pain_present"})
_PAIN_VERB = re.compile(
    r"^(?:agri|sizl|zonkl|aci|yan|bat|sanci)\w*?(?:[iu]?yor(?:um|sun|uz|sunuz|lar)?|[iu]yo[mnz]?|[iu]yi|[iu]yu)$"
)


def _pain_now_yes(c: _Ctx) -> Understood | None:
    """ "boğazım biraz ağrıyo hala" to the now-pain question (``_PAIN_NOW_ITEMS``): a present pain verb
    in the patient's own words, no negation, no question, no relative and no past form: a checked yes."""
    if c.item.item_id not in _PAIN_NOW_ITEMS or "?" in c.text:
        return None
    if _other_voice(c.toks) or reported_speech(c.toks) or _has_kin(c.toks):
        return None
    if _negations(c.toks, c.item.labels) or any(w in _NOT_FINE for w in c.toks):
        return None
    if any(w.isascii() and _PAIN_VERB.match(w) for w in c.toks):
        return Understood("yes", c.text.strip(), "needs_check")
    return None


# Sim review r17 M4: wet work said by what it is ("ev hanımıyım, bulaşık çamaşır hep bende"): folded starts.
_WET_WORK_ITEMS = frozenset({"skin_wet_work"})
_WET_WORK_STEMS = ("bulasik", "camasir", "temizlik", "kuafor", "hemsire", "evhanim")
_WET_WORK_PHRASES = (("ev", "hanimiyim"), ("ev", "hanimi"), ("ev", "isi"), ("ev", "isleri"))


def _wet_work_yes(c: _Ctx) -> Understood | None:
    """Sim review r17 M4: to the wet-work question, the patient's own words naming wet work (dishes,
    laundry, cleaning, hairdresser, nurse, housewife), with no negation, question or relative: a
    checked yes."""
    if c.item.item_id not in _WET_WORK_ITEMS or "?" in c.text:
        return None
    if _other_voice(c.toks) or _has_kin(c.toks) or _negations(c.toks, c.item.labels):
        return None
    if any(w in _NOT_FINE for w in c.toks):
        return None
    if any(w.startswith(_WET_WORK_STEMS) for w in c.toks) or _phrase_spans(c.toks, _WET_WORK_PHRASES):
        return Understood("yes", c.text.strip(), "needs_check")
    return None


# Sim review r15 M5: a question about the bowel or urination, and the words that say it works as usual.
_TOILET_QUESTION = re.compile(r"\b(?:disk\w*|tuvalet\w*|idrar\w*|gaz cikar\w*)")
_TOILET_FINE = frozenset(
    "normal normaldir normaldi sorunsuz rahat yapiyorum yapiyom yapiyorum cikiyor cikiyo cikariyorum".split()
)
_TOILET_GLUE = frozenset(
    "ne tuvalet tuvaletim buyuk kucuk idrar idrarim kaka cis gaz disk diskim yok hayir sorun her sey"
    " hersey de da ki ya iyi".split()
)


def _toilet_fine(c: _Ctx) -> Understood | None:
    """Sim review r15 M5: "ne? tuvalet normal", "hayır, yapıyorum, sorun yok" to a question about the
    bowel or urination: it works as usual, a checked no. Only when every word is a toilet word, a fine
    word or glue (never with an alarm word, blood or a burning), and nothing says "değil"."""
    if c.item.kind != "yes_no" or not _TOILET_QUESTION.search(fold(c.item.question)):
        return None
    words = [w for w in c.toks if w != "?"]
    if not words or any(w in _NOT_FINE for w in words):
        return None
    fine = any(w in _TOILET_FINE for w in words) or bool(_find_phrase(words, ("sorun", "yok")))
    if not fine or not all(w in _TOILET_FINE or w in _TOILET_GLUE for w in words):
        return None
    return Understood("no", c.text.strip(), "needs_check")


#: Sim review r15 M5: a past form of a verb ("ağrıyordu", "ağrıdı").
_PAST_FORM = re.compile(r"^\w{3,}(?:yordu|yodu|d[iu]|t[iu])$")


def _over_now_no(c: _Ctx) -> Understood | None:
    """Sim review r15 M5: "boğazım biraz ağrıyordu, o da geçti sayılır" to a question about now (not a
    past event): what was there is over, so there is none now. A checked no, kept for the end check;
    never with a present-tense affirmation or a time-free "var"."""
    item = c.item
    if item.past_event or item.red_flag or not asks_now(item):
        return None
    words = c.toks
    if not any(w in _OVER_WORDS for w in words) or any(w in {"var", "oluyor", "oluyo"} for w in words):
        return None
    if not any(_PAST_FORM.match(w) for w in words if w not in _OVER_WORDS):
        return None
    if any(_affirmative_verb(w) and not _PAST_FORM.match(w) and w not in _OVER_WORDS for w in words):
        return None
    return Understood("no", c.text.strip(), "needs_check", end_check=True)


def _guarded_yes_no_inner(c: _Ctx) -> tuple[list[Understood], Abstain | None]:
    """``_guarded_yes_no_core`` with the round-9 guards (sim review r9): a name the patient does not know
    is set aside (M6); relief with rest is a no to a "did not go with rest" flag (M2/M8); a stopped
    medicine is no current use; and a red flag the story told "yes" (``ItemTerms.told_yes``) is read
    "no" only from an explicit no word, else it abstains so the clarify text is shown (C1)."""
    item = c.item
    spans = _name_unknown_spans(c.toks)
    inner = c
    for a, b in reversed(spans):
        rest, rest_text = _without_span(inner.toks, inner.text, a, b)
        inner = _Ctx(item, rest_text, rest)
    if spans and not inner.toks:
        return [], None
    novelty = _novelty_reading(inner)
    if novelty is not None:
        return novelty
    change = _change_reading(inner)  # sim review r13 M2 (a told red flag still needs an explicit no, below)
    relief = None if change is not None else _relief_no(inner) or _exertion_only_no(inner)
    found: list[Understood]
    abstain: Abstain | None
    if change is not None:
        found, abstain = change
    elif relief is not None:
        found, abstain = [relief], None
    elif item.item_id in _REGULAR_USE_ITEMS and _stopped_medicine(inner):
        found, abstain = [Understood("no", c.text.strip(), "needs_check")], None
    else:
        found, abstain = _guarded_yes_no_core(inner)
        if not found and abstain in (None, "episodic") and (clear := _clear_no(inner)) is not None:
            found, abstain = [clear], None
        if not found and abstain is None and (fine := _toilet_fine(inner)) is not None:
            found = [fine]  # r15 M5: "ne? tuvalet normal. büyük tuvalet normal"
        if not found and abstain == "episodic" and (over := _over_now_no(inner)) is not None:
            found, abstain = [over], None  # r15 M5: "boğazım biraz ağrıyordu, o da geçti sayılır"
        if not found and abstain is None and (done := _procedure_yes(inner)) is not None:
            found = [done]
        if not found and abstain is None and (restated := _label_restated(inner)) is not None:
            found = [restated]
        if not found and abstain is None and (aches := _pain_now_yes(inner)) is not None:
            found = [aches]
        if not found and abstain is None and (wet := _wet_work_yes(inner)) is not None:
            found = [wet]
    if spans:
        found = [replace(u, quote=c.text.strip(), confidence="needs_check") for u in found]
    if (
        item.red_flag
        and item.told_yes
        and [u.value for u in found] == ["no"]
        and not any(w in _EXPLICIT_NO for w in inner.toks)
        and not _phrase_spans(inner.toks, _NO_PHRASES)
    ):
        neg_verb = any(w.isascii() and _TR_NEG_VERB(w) for w in inner.toks)
        return [], "symptom_negation" if neg_verb else "episodic"
    return found, abstain


# A cue word whose suffix negates it: "kendimden geç-medim", "bayıl-madım", "geç-miyor" (not "-mak",
# "-ması", "-mış": the infinitive, the noun and the past tense are no denial).
_CUE_NEG_REST = re.compile(r"^m(?:[ae][dzmy]|[iu]yo)")
# Past and evidential denials after a cue ("kapkara değildi", "siyah yoktu").
_CUE_DENIAL = re.compile(r"^(?:degil\w*|yok(?:tu|du|mus|tur)?)$")


class _GuardedCue(tuple):
    """C-FLOW v1.0.1 (C-MED ruling (b)): a table cue with its row's ``not_after`` words
    (``ItemTerms.cue_not_after``): a span right after one of them is no span of the cue."""

    not_after: tuple[str, ...]

    def __new__(cls, stems: Sequence[str], not_after: tuple[str, ...]) -> _GuardedCue:
        cue = super().__new__(cls, stems)
        cue.not_after = not_after
        return cue


def _flag_cues(item: ItemTerms) -> list[tuple[tuple[str, ...], bool]]:
    """(stems, ordered) per red-flag cue of ``item``: the decision table's alert cues (consecutive
    words) and the reader's own (``item_vocab.RED_FLAG_CUES``, any order in one clause)."""
    if not item.red_flag:
        return []
    guard = item.cue_not_after
    out = [(_GuardedCue(cue, guard) if guard else tuple(cue), True) for cue in item.cues if cue]
    return out + [(stems, False) for stems in RED_FLAG_CUES.get(item.item_id, ())]


def _cue_spans(clause: Sequence[str], stems: Sequence[str], ordered: bool) -> list[list[int]]:
    if ordered:
        n = len(stems)
        guard = getattr(stems, "not_after", ())
        return [
            list(range(i, i + n))
            for i in range(len(clause) - n + 1)
            if all(stem_said(clause[i + k], stems[k]) for k in range(n))
            and not (guard and i > 0 and clause[i - 1].startswith(guard))
        ]
    span = [next((k for k, w in enumerate(clause) if stem_said(w, s)), -1) for s in stems]
    return [span] if -1 not in span else []


# A question particle, bare or personal (folded): "felç *mi*", "felç olur *muyum*", "inme *midir*".
_ASKED_PARTICLE = re.compile(r"^m[iu](?:yim|yum|sin|sun|yiz|yuz|siniz|sunuz|dir|dur|ydi|ydu|ymis|ymus)?$")
_ASK_REACH = 2  # a particle at most this many words after the cue asks about it
_ABLATIVE = ("dan", "den", "tan", "ten")  # "felç-ten korkuyorum": afraid of it
_WORRY = ("endise", "kaygi", "tedirgin")  # a worry word asks about what it follows, without "diye"


def _question_segments(text: str) -> list[tuple[str, ...]]:
    """The words of each piece of ``text`` that ends in "?" (``_CLAUSE_BREAK`` pieces)."""
    parts = re.split(f"({_CLAUSE_BREAK.pattern})", text)
    out: list[tuple[str, ...]] = []
    for k in range(0, len(parts), 2):
        words = tuple(t for t in tokens(parts[k]) if t != "?")
        if words and k + 1 < len(parts) and "?" in parts[k + 1]:
            out.append(words)
    return out


def _ends_asked(clause: Sequence[str], segments: Sequence[tuple[str, ...]]) -> bool:
    """The clause is the end of a piece that ends in "?" ("yok. *bu felç mi yoksa??*")."""
    n = len(clause)
    return any(len(seg) >= n and seg[-n:] == tuple(clause) for seg in segments)


def _cue_reading(
    clause: Sequence[str],
    cues: Sequence[tuple[tuple[str, ...], bool]],
    labels: Sequence[str],
    ends_asked: bool = False,
) -> tuple[bool, int | None]:
    """(affirmed, asked) for one clause. ``affirmed``: the clause says a red-flag cue and does not deny
    it (R5-C1): no cue word negated by its suffix, no "ne … ne" before it and no negation after it in
    the clause ("siyah dışkı yok", "kömür gibi değildi"). A denial before the cue is another statement
    ("kan görmedim dışkım kömür gibiydi").

    A cue the patient asks about or fears is no affirmation (R7-C1): a question particle at most two
    words after it, owned by the nearest cue before it ("bu *felç mi*", "*felç* olur *muyum*", not the
    "elim tutmadı" of "elim tutmadı felç mi"); the last cue of a clause ending in "?"; a cue before
    "diye … kork-/endişe-" or a worry word, or said in the ablative before a fear word ("felçten
    korkuyorum"). ``asked``: where the first such cue starts (the question runs from there to the
    clause end), None when there is none."""
    from .narrative_fill import _FEAR  # local: narrative_fill imports this module

    spans = [(span, stems) for stems, ordered in cues for span in _cue_spans(clause, stems, ordered)]
    if not spans:
        return False, None
    ends = [max(span) for span, _ in spans]

    def owner(at: int) -> int | None:
        before = [i for i, end in enumerate(ends) if end < at]
        return max(before, key=lambda i: ends[i]) if before else None

    asked: set[int] = set()
    for k, w in enumerate(clause):
        if _ASKED_PARTICLE.match(w):
            i = owner(k)
            if i is not None and k - ends[i] <= _ASK_REACH:
                asked.add(i)
        elif _FEAR.match(w):
            diye = [d for d in range(k) if clause[d] == "diye"]
            i = owner(diye[-1]) if diye else owner(k)
            if i is None:
                continue
            if diye or w.startswith(_WORRY) or clause[ends[i]].endswith(_ABLATIVE):
                asked.add(i)
    if ends_asked:
        asked.add(max(range(len(spans)), key=lambda i: ends[i]))
    affirmed = False
    for i, (span, stems) in enumerate(spans):
        if i in asked:
            continue
        if any(_CUE_NEG_REST.match(clause[k][len(s) :]) for k, s in zip(span, stems, strict=True)):
            continue
        start = min(span)
        if start > 0 and clause[start - 1] == "ne":
            continue
        rest = [clause[k] for k in range(start, len(clause)) if k not in span]
        if cue_stands(clause, span):
            # Pack revision 21 (review of the build, N1): "suyum geldi sancım yok", "kesem patladı ağrım
            # olmadı": the denial is of the word right before it (another symptom), never of the cue said
            # as an affirmed verb. A word of the item itself denied ("... sıvı yok") still denies it.
            other = {
                k
                for k in range(start, len(clause))
                if (_is_negation(clause[k], labels) or _CUE_DENIAL.match(clause[k]))
                and denial_of_another(clause, k, span)
                and not _label_word(clause[k - 1], labels)
            }
            # The denied word itself can look like a negated verb ("kanamam yok": the noun).
            other |= {k - 1 for k in other if _CUE_DENIAL.match(clause[k])}
            rest = [clause[k] for k in range(start, len(clause)) if k not in span and k not in other]
        if any(_TR_NEG_VERB(clause[k]) for k in span):
            # Sim review r23 C2: a cue that is a negated verb ("kıpırdamadı bugün hiç"): a "hiç" after
            # it stresses it, never denies it.
            rest = [w for w in rest if w not in _PAST_DENIAL_LOOSE]
        if any(_is_negation(w, labels) or _CUE_DENIAL.match(w) for w in rest) or _phrase_spans(
            rest, _NO_PHRASES
        ):
            continue
        affirmed = True
    return affirmed, (min(min(spans[i][0]) for i in asked) if asked else None)


#: Pack revision 16 (sign-off item 18): the bare "it happened" verbs that may follow a deny cue.
_CUE_VERBS = frozenset("oldu oluyor oluyo olmus olmustu".split())


def _drop_cue_verb(clause: Sequence[str], item: ItemTerms) -> list[str]:
    """``clause`` without an "oldu" right after one of the item's deny cues ("yavaş yavaş oldu"); the
    clause as is when a finding of the flag is in it."""
    words = list(clause)
    if any(_cue_spans(words, stems, True) for stems in item.deny_findings):
        return words
    drop: set[int] = set()
    for cue in item.deny_cues:
        for span in _cue_spans(words, cue, True):
            k = span[-1] + 1
            if k < len(words) and words[k] in _CUE_VERBS:
                drop.add(k)
    return [w for k, w in enumerate(words) if k not in drop]


def _deny_supported(clauses: Sequence[Sequence[str]], item: ItemTerms) -> bool:
    """A denial beside other content is kept (checked) when a clause says one of the flag's deny cues
    (pack revision 9, A2 and R7-1), not negated by its suffix or after it ("durunca geçmiyor" fails),
    and no clause says one of the flag's own findings, negated or not."""
    if not item.deny_cues:
        return False
    if any(_cue_spans(cl, stems, True) for cl in clauses for stems in item.deny_findings):
        return False
    cues = [(tuple(cue), True) for cue in item.deny_cues if cue]
    return any(_cue_reading(cl, cues, item.labels)[0] for cl in clauses)


def _own_denial_beside_no_cue(clauses: Sequence[Sequence[str]], item: ItemTerms) -> bool:
    """An item whose yes needs a cue (``item_vocab.YES_CUES``, sim review r8 F4/F6): a clause denies
    the item by its own words ("kafa karışık yok") and every other clause names neither the item nor
    one of its cues ("sadece yorgun, gece uyumak az"): the denial stands, checked."""
    if item.item_id not in YES_CUES:
        return False
    denied = [
        cl
        for cl in clauses
        if _negations(cl, item.labels) and any(_names_item(w, item.item_id, item.labels) for w in cl)
    ]
    if not denied:
        return False
    text = ". ".join(" ".join(cl) for cl in clauses if cl not in denied)
    others = [cl for cl in clauses if cl not in denied]
    if any(_names_item(w, item.item_id, item.labels) for cl in others for w in cl):
        return False
    return yes_cue_missing(item.item_id, "yes", text, [(0, len(text))])


def _only_then_own_denial(clauses: Sequence[Sequence[str]], item: ItemTerms) -> bool:
    """Sim review r15 M5: "yok, sadece ellerde, ateşim yok" to the widespread-rash-with-fever flag: the
    last clause denies the flag by its own label word, and every other clause either denies too or only
    narrows ("sadece ellerde") with no alarm word: the denial stands, checked."""
    if len(clauses) < 2:
        return False
    labels = list(item.labels)
    last = clauses[-1]
    if not _negations(last, labels) or not any(_label_word(w, labels) for w in last):
        return False
    for cl in clauses[:-1]:
        if _negations(cl, labels):
            continue
        if cl[0] not in _ONLY_WORDS or any(w.startswith(ALARM_STEMS) for w in cl):
            return False
    return True


def _red_flag_mixed(clauses: Sequence[Sequence[str]], item: ItemTerms) -> bool:
    """A red flag with no cue to read (R5-C1): some clause denies, another says something else with no
    negation ("ateşim yok, ama boynum kaskatı"). That other content may be the flag itself: no "no"."""
    return len(clauses) > 1 and any(
        not _negations(cl, item.labels)
        and _other_content(cl, item.labels, item.item_id)
        and not _other_topic(cl, item)  # "hayır. ama ağız çok kurumak" (sim review r9, M8)
        for cl in clauses
    )


_POLARITY_EXTRA = frozenset({"yoktu", "yokmus", "vardir", "varmis"})
_RESTATE_GLUE = frozenset({"de", "da", "hic", "ki", "ya", "yani", "zaten"})


def _is_polarity(w: str, labels: Sequence[str]) -> bool:
    return w in _YES_WORDS or w in _POLARITY_EXTRA or _is_negation(w, labels)


def _restates(clause: Sequence[str], other: ItemTerms) -> bool:
    """The clause restates ``other`` (R5-M2): its term, then a polarity word, then "dedim" ("ateş yok
    dedim", "ateşi var dedim ya", "ateş de yok dedim"). Not "ateşi düşünce oynuyo dedim ya"."""
    for s, w in enumerate(clause):
        if w not in _SAID_WORDS:
            continue
        j, polar = s - 1, False
        while j >= 0 and (_is_polarity(clause[j], other.labels) or clause[j] in _RESTATE_GLUE):
            polar |= _is_polarity(clause[j], other.labels)
            j -= 1
        if polar and j >= 0 and _names_item(clause[j], other.item_id, other.labels):
            return True
    return False


def _correction(
    item: ItemTerms, toks: Sequence[str], text: str, answered: Sequence[ItemTerms]
) -> tuple[str, str] | None:
    """(item_id, "yes"|"no") when the reply says "X yok/var dedim" about one yes/no item answered
    before and does not name the current item: the patient correcting an earlier answer ("ne ateşi?
    ateş yok dedim, mafi yani yok", sim-review r3 C1). Only a clause that restates that item's own term
    with a polarity word before "dedim" (``_restates``, r5 R5-M2), read on its own."""
    if not any(w in _SAID_WORDS for w in toks):
        return None
    if item.item_id and _term_score(item.item_id, item.labels, toks):
        return None
    if any(_label_word(w, item.labels) for w in toks):
        return None
    clauses = _clauses(_marked(toks, text))
    found = [
        (o, cl)
        for o in answered
        if o.kind == "yes_no" and o.item_id != item.item_id
        for cl in clauses
        if _restates(cl, o)
    ]
    if len({o.item_id for o, _ in found}) != 1:
        return None
    other, clause = found[0]
    r = _read_yes_no(clause, "", other.labels, other.item_id, other.past_event, other.red_flag)
    return (other.item_id, r.value) if r.value in {"yes", "no"} else None


# --------------------------------------------------------------------------- correction / premise denial

# Live booth (2026-12-12): "Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun
# başladı mı?" answered "basim agriyo dedim belim degil". The question presupposes a symptom the patient
# never had; the reply denies it and restates what was said before. That is the patient correcting the
# booth: never a "no" to the question (it is not applicable, P9) and never "Sizi tam anlayamadım".
#
# The presupposed body part is read from the signed question ("<part> ağrınız…", "<part> ağrısı";
# "Ağrıyan yer", "Ağrınız" presuppose pain itself: ``"agri"``). Folded nominatives; the reply's own forms
# ("belim", "göğsüm", "başımda") are matched by ``_PART_FORMS``. Shared by the API, which finds the
# premise item (``premise_label``) and records the denial as a told "no" for the end check (P2).
_PART_FORMS: dict[str, re.Pattern[str]] = {
    part: re.compile(rf"^(?:{forms})$")
    for part, forms in {
        "bel": r"bel(?:im|imde|imden|imin|imi|i|de|den|in|e)?",
        "gogus": r"go(?:gus|gs)\w*",
        "bas": r"bas(?:im|imda|imdan|imin|imi|i|ta|tan|in)?",
        "karin": r"kar(?:in|n)\w*",
        "mide": r"mide\w*",
        "boyun": r"boy(?:un|n)\w*",
        "sirt": r"sirt\w*",
        "diz": r"diz(?:im|ler|lerim|i|de)\w*",
        "omuz": r"om(?:uz|z)\w*",
        "kalca": r"kalca\w*",
        "bogaz": r"bogaz\w*",
        "kulak": r"kula(?:k|g)\w*",
        "bacak": r"baca(?:k|g)\w*",
        "dis": r"dis(?:im|lerim|ler)\w*",
    }.items()
}
PAIN = "agri"  # the presupposition of "Ağrıyan yer …", "Ağrınız …": pain itself
_PRESUPPOSED_PART = re.compile(rf"\b({'|'.join(_PART_FORMS)})\s+agri(?:niz|si)")
#: Sim review r27 D1: "Bu ağrı başladığından beri …?", "Ağrı başladığından beri …?" take the pain for granted.
_PRESUPPOSED_PAIN = re.compile(r"\bagri(?:niz|yan)\w*|\bagri\s+basladigindan\s+beri\b")
_PAIN_NOUN = re.compile(r"^agri(?:m|si|sim|lar\w*)?$")
# Pack revision 16 (sign-off item 6, sim review r17 M1): the verbal nouns "sızlama", "zonklama" (aching,
# throbbing: what the pain is like) are no denial of pain; "sızlamıyor", "zonklamadı" still are.
_PAIN_NEG = re.compile(r"^(?:agrim[aiu]\w+|(?:sizla|zonkla)m(?!a$|asi$|alar\w*$)\w*)$")
_PAIN_AFFIRM = re.compile(
    r"^(?:agri(?:yo|yi|yr|iy)\w*|sizl[ai]\w*|zonkl[ai]\w*|catli\w*|yaniyo\w*|batiyo\w*)$"
)
_NOT_WORDS = frozenset("degil degildi degilki deyil".split())
_NONE_WORDS = frozenset("yok yoktu yokki olmuyor olmuyo".split())
_HAS_WORDS_P = frozenset({"var", "vardi"})
_PREMISE_SAID = _SAID_WORDS | frozenset("diyorum diyom diyorumya".split())
_PREMISE_GLUE = _GLUE | _FILLERS | frozenset("ki benim bende falan filan asil esas sey hep simdi o".split())
_PART_GLUE = frozenset("de da ki hic falan filan".split())


def presupposition(question: str) -> str | None:
    """The body part the signed question takes for granted ("Bel ağrınızla birlikte …" → ``"bel"``),
    ``"agri"`` for pain itself ("Ağrıyan yer şiş …", "Ağrınız geceleri …"), else None. A question that
    asks whether there is pain ("… ağrı var mı?") or where the complaint is presupposes nothing."""
    q = fold(question or "")
    found = _PRESUPPOSED_PART.search(q)
    if found is not None:
        return found.group(1)
    if "sikayet" in q:
        return None
    return PAIN if _PRESUPPOSED_PAIN.search(q) else None


def premise_label(part: str, label: str) -> bool:
    """Is ``label`` (a signed Turkish item label) the yes/no premise of ``part``: "Bel ağrısı" for
    ``"bel"``, "Göğüs ağrısı" for ``"gogus"``, "(Şu anda) ağrı" for pain itself?"""
    words = [w for w in tokens(label) if w not in {"su", "anda"}]
    return words == ([PAIN] if part == PAIN else [part, "agrisi"])


def _any_part(word: str) -> str | None:
    return next((p for p, form in _PART_FORMS.items() if form.match(word)), None)


def _skip(clause: Sequence[str], j: int) -> int:
    while j < len(clause) and clause[j] in _PART_GLUE:
        j += 1
    return j


def _denial(clause: Sequence[str], part: str) -> tuple[int, int] | None:
    """(start, end) of the clause words that deny ``part``: "belim değil", "belim ağrımıyor", "bel
    ağrım yok", "belimde ağrı yok"; for pain itself "ağrım yok", "hiç ağrımıyor" (no part named)."""
    for k, w in enumerate(clause):
        if part == PAIN:
            if k and _any_part(clause[k - 1]):
                continue
            if _PAIN_NEG.match(w):
                return k, k + 1
            if _PAIN_NOUN.match(w):
                j = _skip(clause, k + 1)
                if j < len(clause) and (clause[j] in _NONE_WORDS or clause[j] in _NOT_WORDS):
                    return k, j + 1
            continue
        if not _PART_FORMS[part].match(w):
            continue
        j = _skip(clause, k + 1)
        nxt = clause[j] if j < len(clause) else ""
        if nxt in _NOT_WORDS or _PAIN_NEG.match(nxt):
            return k, j + 1
        if _PAIN_NOUN.match(nxt):
            j2 = _skip(clause, j + 1)
            if j2 < len(clause) and (clause[j2] in _NONE_WORDS or clause[j2] in _NOT_WORDS):
                return k, j2 + 1
    return None


def _other_complaint(clause: Sequence[str], part: str, used: set[int]) -> tuple[int, int] | None:
    """(start, end) of "başım ağrıyor", "midem ağrıyor", "dizimde ağrı var": another part said to hurt."""
    for k, w in enumerate(clause):
        other = _any_part(w)
        if k in used or other is None or other == part:
            continue
        j = _skip(clause, k + 1)
        nxt = clause[j] if j < len(clause) else ""
        if _PAIN_AFFIRM.match(nxt) and not _PAIN_NEG.match(nxt):
            return k, j + 1
        if _PAIN_NOUN.match(nxt):
            j2 = _skip(clause, j + 1)
            if j2 < len(clause) and clause[j2] in _HAS_WORDS_P:
                return k, j2 + 1
    return None


def _content(words: Sequence[str]) -> list[str]:
    polar = _YES_WORDS | _NO_WORDS | _NONE_WORDS | _HAS_WORDS_P
    return [w for w in words if w not in _PREMISE_GLUE and w not in polar and w not in _PREMISE_SAID]


def _restated(clause: Sequence[str], used: set[int]) -> tuple[int, int] | None:
    """(start, end) of what the clause says was said before: the words before "dedim" ("başım ağrıyor
    dedim"), or after a leading "dedim ya" ("dedim ya başım çatlıyor"). None when that is only a
    yes/no ("yok dedim ya"): the content is then read as the answer."""
    for s, w in enumerate(clause):
        if w not in _PREMISE_SAID:
            continue
        a = s
        while a > 0 and (a - 1) not in used:
            a -= 1
        if _content(clause[a:s]):
            return a, s
        b = s + 1
        while b < len(clause) and b not in used:
            b += 1
        if _content(clause[s + 1 : b]):
            a = s + 1
            while a < b and clause[a] in _PREMISE_GLUE:
                a += 1
            return a, b
    return None


def _premise(item: ItemTerms, words: Sequence[str], text: str) -> Premise | None:
    """The reply denies what the question presupposes and/or restates what the patient said before
    (``Premise``); None for anything that may answer the question itself. Conservative: a yes word, a
    relative, reported speech, a word the denial and the restated words do not explain, or the item's
    own term or red-flag cue beside them, and the reply is read as an answer as before."""
    part = presupposition(item.question)
    if part is None or item.kind == "free_text" or not words:
        return None
    if _has_kin(words) or reported_speech(words) or any(w in _YES_WORDS - _HAS_WORDS_P for w in words):
        return None
    denied: str | None = None
    said: list[str] = []
    named: list[str] = []  # words the restated or other complaint uses
    for clause in _clauses(_marked(words, text)):
        used: set[int] = set()
        span = _denial(clause, part)
        if span is not None:
            denied = part
            used |= set(range(*span))
        restated = _restated(clause, used)
        if restated is not None:
            said += clause[restated[0] : restated[1]]
            used |= set(range(*restated))
        other = None if part == PAIN else _other_complaint(clause, part, used)
        while other is not None:
            said += clause[other[0] : other[1]]
            used |= set(range(*other))
            other = _other_complaint(clause, part, used)
        left = [w for k, w in enumerate(clause) if k not in used]
        if _content([w for w in left if not (_any_part(w) or w in _NOT_WORDS)]):
            return None  # something else is said: maybe the answer itself
        named += [clause[k] for k in sorted(used)]
    if denied is None and not said:
        return None
    if denied is None:
        # A restatement alone: another body part's complaint ("başım ağrıyor dedim"), never the
        # presupposed part, pain itself, or an answer said again ("otururken dedim ya").
        if part == PAIN or any(_PART_FORMS[part].match(w) for w in said):
            return None
        if not any(_any_part(w) for w in said):
            return None
    content = [
        w
        for w in named
        if not (_any_part(w) or _PAIN_NOUN.match(w) or _PAIN_NEG.match(w) or _PAIN_AFFIRM.match(w))
        and w not in _NOT_WORDS
    ]
    if any(_names_item(w, item.item_id, item.labels) for w in _content(content)):
        return None
    if any(_cue_spans(words, stems, ordered) for stems, ordered in _flag_cues(item)):
        return None
    return Premise(denied, " ".join(said))


#: Sim review r14 M3: the words that say a pain denial is insisted on ("ağrı yok ki", "ağrım yok diyorum
#: ya!", "ne alakası var, ağrımıyor", "ağrı değil dedim kaç kere", "sadece kaşınıyor"). Folded.
_INSIST_WORDS = frozenset(
    "ki yokki degilki zaten sadece yalniz ne alaka alakasi alakas kac kere defa diyorum diyom dedim "
    "dedimya demistim soyledim soyluyorum".split()
)
#: Words a pain denial's own clause may hold beside the denial and the insistence (no other content: "gece
#: ağrı yok" says when, never that there is no pain at all).
_PAIN_DENIAL_GLUE = _PREMISE_GLUE | _INSIST_WORDS | _PREMISE_SAID | frozenset({"ya", "!"})


def _insisted_part_denial(item: ItemTerms, clause: Sequence[str]) -> tuple[int, int] | None:
    """Owner decision 98: "karnım ağrımıyor ki", "başım ağrımıyor ki" to a question that takes the pain for
    granted ("Ağrınızı en iyi hangileri anlatıyor?"): the named part's pain denied with an insistence
    word in the same clause is a denial of the pain. Never on a question that asks where the pain is
    ("Ağrınız nerede?": "dizim ağrımıyor" may leave another place that hurts)."""
    if "nere" in fold(item.question) or not any(w in _INSIST_WORDS for w in clause):
        return None
    for k in range(1, len(clause)):
        if _any_part(clause[k - 1]) and _PAIN_NEG.match(clause[k]):
            return k - 1, k + 1
    return None


def _pain_denial(item: ItemTerms, words: Sequence[str], text: str) -> Premise | None:
    """Sim review r14 M3: a question that takes a pain for granted ("Ağrınız nerede?", "Ağrınız sürekli
    mi …?", "… göğüs ağrınız artıyor mu?") answered with an insisted denial of the pain itself: "agri yok
    ki, kasinti var dedim. ellerde", "agrim yok diyorum ya! kasinti", "ne alakasi var, agrimiyo. sadece
    kasiniyo", "ya agrı yok diyorum, hayır". The pain is denied (``Premise.denied``: ``"agri"``, or the
    presupposed part, "gogus" for "göğüs ağrınız"), the other complaint named is restated (``said``),
    read again by the caller with the story rules. Conservative: an insistence word or the restated
    complaint must be there, the denial's own clause holds nothing else (a time: "gece ağrı yok"), no yes
    word, no relative, no reported speech, no pain affirmed elsewhere, and nothing that names the item."""
    part = presupposition(item.question)
    if part is None or item.kind == "free_text" or not words:
        return None
    if _has_kin(words) or reported_speech(words) or any(w in _YES_WORDS - _HAS_WORDS_P for w in words):
        return None
    clauses = _clauses(_marked(words, text))
    denied_at: int | None = None
    said: list[str] = []
    for n, clause in enumerate(clauses):
        span = _denial(clause, PAIN) or _insisted_part_denial(item, clause)
        if span is not None and denied_at is None:
            left = [w for k, w in enumerate(clause) if not span[0] <= k < span[1]]
            if any(w not in _PAIN_DENIAL_GLUE and w not in _NONE_WORDS and w not in _NO_WORDS for w in left):
                return None  # "gece ağrı yok": the denial is scoped, the reply may answer the question
            denied_at = n
            continue
        if any(_PAIN_AFFIRM.match(w) and not _PAIN_NEG.match(w) for w in clause):
            return None  # "ağrı yok ama dizim ağrıyor": not a denial of the pain
        said += [
            w
            for w in clause
            if w not in _PAIN_DENIAL_GLUE
            and w not in _NONE_WORDS
            and w not in _NO_WORDS
            and w not in _HAS_WORDS_P
            and w not in _NOT_WORDS
        ]
    if denied_at is None:
        return None
    insisted = "!" in text or any(w in _INSIST_WORDS for w in words)
    if not insisted and not said:
        return None
    if any(_names_item(w, item.item_id, item.labels) for w in said):
        return None
    if any(_cue_spans(words, stems, ordered) for stems, ordered in _flag_cues(item)):
        return None
    return Premise(part, " ".join(said))


# Sim review r4 (R4-M1): items that ask about *regular* use ("Her gün ya da düzenli kullandığınız bir ilaç
# var mı?"). There "ara sıra … yok" is a no with detail and "her gün/sürekli/düzenli" a yes, not an
# abstention. Folded words; ``_regular_use`` reads them.
_REGULAR_USE_ITEMS = frozenset({"current_medicines"})
_REGULAR_WORDS = frozenset("duzenli surekli devamli hergun gunluk sabahlari aksamlari geceleri".split())
_REGULAR_PHRASES = (("her", "gun"), ("her", "sabah"), ("her", "aksam"), ("her", "gece"))


# As-needed use said with a "when …" verb (sim review r8, F5): "ağrıyınca parol içiyorum", "ateş
# yükselince şurup veriyorum", "başım tutunca ilaç alıyorum". A verb that is the symptom counts alone; a
# general verb ("çık-", "yüksel-", "tut-", "ol-") only beside a symptom word, so "sabah kalkınca" or
# "dışarı çıkınca" is none.
_WHEN_FORM = re.compile(r"^\w{2,}(?:unca|ince|unce|inca|[dt][iu]kc[ae])$")
_SYMPTOM_VERBS = ("agri", "sizla", "zonkla", "sancila", "kasin", "oksur", "kus", "bulan")
_GENERAL_VERBS = ("cik", "yuksel", "art", "tut", "basla", "kotules", "ol", "gel", "kab", "agirlas", "dus")
_SYMPTOM_WORDS = (
    "ates", "agri", "sanci", "oksur", "ishal", "kusma", "bulanti", "tansiyon", "seker", "nobet", "kriz",
    "atak", "basim", "basi", "migren", "alerji", "kasinti", "nefes", "sikinti", "carpinti",
)  # fmt: skip


def _as_needed(clause: Sequence[str]) -> bool:
    for k, w in enumerate(clause):
        if not _WHEN_FORM.match(w):
            continue
        if w.startswith(_SYMPTOM_VERBS):
            return True
        if w.startswith(_GENERAL_VERBS) and any(
            v.startswith(_SYMPTOM_WORDS) for j, v in enumerate(clause) if j != k
        ):
            return True
    return False


def _occasional(clause: Sequence[str]) -> bool:
    """Occasional use in the clause ("ara sıra", "arada", "bazen", "lazım olunca"), as needed included
    ("gerektikçe", "ateş çıkınca", "ağrıyınca …", sim review r8 F5); "bu arada" (by the way) is none."""
    return (
        any(
            w in _SOMETIMES_WORDS and not (w == "arada" and k and clause[k - 1] == "bu")
            for k, w in enumerate(clause)
        )
        or bool(_phrase_spans(clause, _SOMETIMES_PHRASES))
        or _as_needed(clause)
    )


def occasional_use(text: str) -> bool:
    """Does a clause of ``text`` say occasional or as-needed use (``_occasional``)? Shared with the
    extraction guards: such a reply never says regular use (sim review r8, F5)."""
    toks = [t for t in tokens(text) if t != "?"]
    return any(_occasional(cl) for cl in _clauses(_marked(toks, text)))


def _regular_use(toks: Sequence[str], text: str, labels: Sequence[str]) -> _YesNo | None:
    """The reading of a reply to a regular-use question: a regular-use word in a clause with no negation
    is a checked yes ("neredeyse hergun parol majezik", "her gün … içiyorum, başka yok"); a regular-use
    word denied in its clause is a checked no ("düzenli yok, sadece …"). With no regular-use word,
    occasional use ("ara sıra", "arada", "bazen", "lazım olunca", "nadiren") is a checked no, with or
    without a "yok" ("yok. agri kesici iciyom ara sira", "agri kesici iciyom ara sira", sim review r7
    R7-m5). Pack revision 15 (sign-off item 24, reverses R7-m5): occasional or as-needed use is a
    checked yes, with the "only when needed" note on the medicine entry. None when there is neither,
    or both."""
    affirmed = denied = occasional = False
    for clause in _clauses(_marked(toks, text)):
        negated = bool(_negations(clause, labels))
        regular = any(w in _REGULAR_WORDS for w in clause) or bool(_phrase_spans(clause, _REGULAR_PHRASES))
        occasional |= _occasional(clause)
        affirmed |= regular and not negated
        denied |= regular and negated
    if occasional and not affirmed:
        # Pack revision 15 (sign-off item 24): "düzenli yok, ağrı kesici içiyom arada" is a yes too.
        return _YesNo("yes", True)
    if affirmed != denied:
        return _YesNo("yes" if affirmed else "no", True)
    return None


# A use verb in an affirmative form (folded): "içiyorum", "içiyom", "iciyrum", "içerim", "kullanıyom",
# "alıyorum", "insülin yapıyorum", "krem sürüyorum" (sim review r6, R6-M3). A negative form is a negation.
# Past or stopped use (round-8 open bug): "içiyordum", "kullanıyodum", "alırdım", "içmiştim"; "bıraktım",
# "kestim", "kesildi"; "eskiden", "önceden".
_PAST_USE = re.compile(r"(?:yor?|yr)d[iu]|[ie]rd[iu]|m[iu]st[iu]")
_STOPPED = re.compile(
    r"^(?:birak(?:tim|tik|mistim|mistik|ti|tilar|tiler|mis)|kes(?:tim|tik|mistim|mistik|tiler)|kesild\w*)$"
)
_FORMERLY = frozenset("eskiden onceden evvelden oncesinde".split())
_USE_VERB = re.compile(
    r"^(?:kullan(?:iyo|iyr|ir|ici|dig|acag)|ic(?:iyo|iyr|eyr|erim|er$|iy|tig|ecek)|al(?:iyo|iyr|irim|dig)"
    r"|yap(?:iyo|iyr|arim|tig)|sur(?:uyo|uyr|erim))\w*$"
)


def _medicine_use(clauses: Sequence[Sequence[str]], labels: Sequence[str]) -> bool:
    """A clause of the patient's own (relatives and reported speech already set aside) with no negation
    and no "ara sıra/bazen" that names a medicine (a medicine word, ``narrative_fill._MEDICINE_CUE``, or
    an entry of the list reader) with a use verb: the regular-use question answered by its medicine."""
    from .medicines import parse_medicines  # local: the list reader imports this module
    from .narrative_fill import _MEDICINE_CUE

    for clause in clauses:
        if _negations(clause, labels) or _other_voice(clause):
            continue
        if _occasional(clause):
            continue
        if not any(_USE_VERB.match(w) and not _PAST_USE.search(w) for w in clause):
            continue  # "içiyordum" (past use) is no current use (round-8 open bug)
        if any(w.startswith(_MEDICINE_CUE) for w in clause) or parse_medicines(" ".join(clause)):
            return True
    return False


_BARE_MEDICINE_WORDS = 4


def _bare_medicine(item_id: str, toks: Sequence[str], text: str) -> bool:
    """A reply to the regular-use question that is only a medicine or class phrase, at most four words
    with no negation, occasional use, relative or question ("tansiyon hapi", "şeker ilacı", sim review
    r8 F4): the list reader's yes-plus-entries reading (``medicines.list_reply``) holds. A checked yes;
    the entries are offered with it, never recorded before the patient confirms (P2)."""
    from .medicines import _said_filler, list_reply  # local: the list reader imports this module

    # Sim review r18 C1: "kumadin dedim ya kalp için": the said filler ("dedim ya") is not counted.
    if not toks or sum(not _said_filler(toks, k) for k in range(len(toks))) > _BARE_MEDICINE_WORDS:
        return False
    return list_reply(item_id, text) is not None


def _own_clause_none(c: _Ctx) -> Understood | None:
    """Sim review r15 M5: other_person split by clause. A reply whose own clause denies ("bana kimse
    söylemedi", "bende yok") and whose other clauses are all about a relative ("babam şeker hastası")
    answers the "Hiçbiri" option for the patient, checked; the relative's clause is the story's (family
    history), never an option here."""
    none = [k for k in c.item.options if k in _NONE_OPTION_CODES]
    if not none or says_not_known(c.text):
        return None  # "bana söylenmedi. babam şeker var, ben bilmiyorum": not known, never "Hiçbiri"
    clauses = _clauses(_marked(c.toks, c.text))
    clauses = [cl for cl in clauses if any(w not in _CLAUSE_WORDS and w not in _GLUE for w in cl)]
    own = [cl for cl in clauses if not _other_voice(cl)]
    if not own or len(own) == len(clauses):
        return None
    option_words = _option_words(c.item)
    for cl in own:
        if not _negations(cl, c.item.labels) or any(_names_word(w, option_words) for w in cl):
            return None
    return Understood(none[0], c.text.strip(), "needs_check")


#: Sim review r27 N13: the history checklists that ask "Daha önce size bunlardan hangileri söylendi?" (or
#: what the patient meets at work or home): a bare no there is "Hiçbiri" too, as for "… var mı?".
_HISTORY_CHECKLISTS = frozenset({"chronic_conditions", "heart_history", "exposure"})


def _bare_none(c: _Ctx) -> Understood | None:
    """A whole reply that is only a no ("yok", "hayır", "yok galiba", "bilmem, yok") to a multi-choice
    "… var mı?" question, or to a history checklist (``_HISTORY_CHECKLISTS``), with a "Hiçbiri" option
    (sim review r8, F4): that option, checked."""
    item = c.item
    none = [k for k in item.options if k in _NONE_OPTION_CODES]
    asks = _VAR_MI.search(fold(item.question or "")) or item.item_id in _HISTORY_CHECKLISTS
    if not none or not asks or not c.toks:
        return None
    allowed = _NO_WORDS | _GLUE | _FILLERS | _BARE_NO_EXTRA
    if any(w not in allowed for w in c.toks):
        return None
    if _read_yes_no(c.toks, c.text).value != "no":
        return None
    return Understood(none[0], c.text.strip(), "needs_check")


def _denied_question_none(c: _Ctx) -> Understood | None:
    """Sim review r12 (M2): a single choice whose "none" option is a negated verb ("Yayılmıyor" to "Ağrı
    başka bir yere de vuruyor mu?"), answered with an explicit no and the question's own verb negated
    ("yok, bi yere vurmayı, ortada" → "vurmuyor") or with a bare no ("yok"): that option, checked. Never
    with a relative's words, a question back or an affirmative verb."""
    item = c.item
    # Sim review r13 M4: the none option is the one whose text is a single negated verb ("Yayılmıyor"),
    # whatever its code ("none", or ``yayilmiyor`` in ``ddx_abdominal_pain.yaml``).
    none = [
        code
        for code, texts in item.options.items()
        if any(len(ws) == 1 and _TR_NEG_VERB(ws[0]) for t in texts[:1] if (ws := tokens(t)))
    ]
    if not none or not c.toks or "?" in c.text or _other_voice(c.toks) or reported_speech(c.toks):
        return None
    question = [q for q in tokens(item.question) if len(q) >= 4]
    spread = _spread_question(question)
    denied = any(
        w.isascii()
        and _TR_NEG_VERB(w)
        and (any(q[:3] == w[:3] for q in question) or (spread and w.startswith(_SPREAD_VERBS)))
        for w in c.toks
    )
    # "sadece orada", "hep orada", "bir yerde": the pain stays where it is (a spread question only).
    stays = spread and _stays_there(c.toks)
    bare = all(w in _NO_WORDS or w in _GLUE or w in _FILLERS for w in c.toks)
    if not (denied or bare or stays) or not (stays or any(w in _NO_WORDS or _is_negation(w) for w in c.toks)):
        return None
    # Sim review r14 m3: "burda kalıyor" (it stays here) is the pain staying put, no spreading verb.
    if any(
        _affirmative_verb(w) and not _is_negation(w) and not (spread and w.startswith("kal")) for w in c.toks
    ):
        return None
    return Understood(none[0], c.text.strip(), "needs_check")


# Sim review r13 M4: a "does it spread" question ("… başka bir yere de vuruyor mu?", "yayılıyor mu?") is
# denied with any spreading verb negated ("gitmiyor", "vurmuyor", "yayılmıyor", "geçmiyor") or by
# saying the pain stays put ("sadece orada", "hep orada", "orada kalıyor").
_SPREAD_VERBS = ("vur", "yayil", "git", "gec", "uzan", "inm", "cik", "vurmu")
_STAY_WORDS = frozenset({"orada", "orda", "oradadir", "burada", "burda", "ayni", "yerde", "yerinde"})
_STAY_LEAD = frozenset({"sadece", "hep", "yalniz", "yalnizca", "ayni"})


def _spread_question(question: Sequence[str]) -> bool:
    return any(q.startswith(("vuruyor", "yayiliyor", "yayil")) for q in question)


def _stays_there(toks: Sequence[str]) -> bool:
    """ "sadece orada", "hep orada", "aynı yerde", "orada kalıyor": the pain does not spread. Never with
    an affirmative spreading verb ("sırta da vuruyor ama sadece orada değil")."""
    if any(w.startswith(_SPREAD_VERBS) and not _is_negation(w) and _affirmative_verb(w) for w in toks):
        return False
    if "degil" in toks:
        return False
    for k, w in enumerate(toks):
        if w in _STAY_WORDS and (k > 0 and toks[k - 1] in _STAY_LEAD or toks[k + 1 : k + 2] == ["kaliyor"]):
            return True
    return False


_OTHER_CODES = ("other", "diger")
_HAS_WORDS = frozenset({"var", "vardi", "varmis", "vardir", "olmus", "oldu"})


def _kin_other(c: _Ctx) -> Understood | None:
    """A relative's illness that no option names, on an item about relatives with an "other" option
    (sim review r9, C3): "annemde migren var" is "Başka bir hastalık", checked; never the option whose
    text holds the kin word ("Anne, baba, kardeş …"). None with a negation or no illness word left."""
    item = c.item
    other = next((k for k in _OTHER_CODES if k in item.options), None)
    if other is None or not _about_kin(item) or not _has_kin(c.toks):
        return None
    if not any(w in _HAS_WORDS for w in c.toks) or _negations(c.toks, item.labels):
        return None
    used = {k for k, w in enumerate(c.toks) if KIN.match(w) or w in _HAS_WORDS}
    if not _leftover(c, used):
        return None
    return Understood(other, c.text.strip(), "needs_check")


def _without_span(words: Sequence[str], text: str, a: int, b: int) -> tuple[list[str], str]:
    """``words`` without ``words[a:b]`` (an intent phrase), and a text that keeps the clause breaks."""
    out: list[str] = []
    i = 0
    for w in _marked(words, text):
        if w != _MARK:
            i += 1
            if a <= i - 1 < b:
                continue
        out.append(w)
    clauses = _clauses(out)
    return [w for cl in clauses for w in cl], ". ".join(" ".join(cl) for cl in clauses)


# Sim review r13 m6: the continuous option of a pattern item ("Ağrınız sürekli mi, yoksa gelip gidiyor
# mu?": ``surekli``) said in other words: "hep var", "devamlı", "hiç geçmiyor", "geçmiyor". Never beside
# a come-and-go word ("bazen", "arada", "gelip gidiyor") or a passing verb ("geçiyor").
_CONTINUOUS_CODE = "surekli"
_CONTINUOUS_WORDS = frozenset({"surekli", "devamli", "durmadan", "hepsi"})
_HEP_THERE = re.compile(r"^(?:var\w*|agri\w*|sizl\w*|zonk\w*|devam\w*|suruy\w*)$")
_NOT_PASSING = re.compile(r"^gecm(?:[iu]yo|ez|eyi|eyu|iyi)\w*$")
_PASSING = re.compile(r"^(?:gec(?:iy|er|ti|ip)|gel(?:ip|iy|ir)|gid(?:iy|er|ip))\w*$")


def _continuous(c: _Ctx) -> Understood | None:
    """r13 m6: the continuous option (``_CONTINUOUS_CODE``) of a single-choice item said in other words,
    checked; None otherwise."""
    if _CONTINUOUS_CODE not in c.item.options or _other_voice(c.toks):
        return None
    toks = c.toks
    if any(w in _SOMETIMES_WORDS or _PASSING.match(w) for w in toks):
        return None
    if _phrase_spans(toks, _SOMETIMES_PHRASES):
        return None
    said = any(w in _CONTINUOUS_WORDS or _NOT_PASSING.match(w) for w in toks) or any(
        w == "hep" and k + 1 < len(toks) and _HEP_THERE.match(toks[k + 1]) for k, w in enumerate(toks)
    )
    return Understood(_CONTINUOUS_CODE, c.text.strip(), "needs_check") if said else None


def partial_options(item: ItemTerms, text: str) -> list[str]:
    """Sim review r14 m4: the two-attribute options of a multi-choice item the reply names only in part
    ("kırmızı" for "Kırmızı ve kabarık", ``_partial_options``) beside an option it names in full, so the
    booth sends them to the end check for the patient to confirm (the full option is the answer). Empty
    for any other item or reply, or when no option is named in full."""
    if item.kind != "multi_choice" or not text.strip():
        return []
    c = _Ctx(item, text, [t for t in tokens(text) if t != "?"])
    partial = _partial_options(c)
    if not partial:
        return []
    named = {str(u.value) for u in understand(item, text).candidates}
    if not named - set(partial):
        return []
    return [p for p in partial if p not in named]


#: Pack revision 22 (sim review r24 S3): "ölçmedik", "ölçemedim", "olcmedim" (not measured), any letters.
#: Review of revision 22: "termometre yok", "evde termometrem yok" (nothing to measure with), the same.
_NOT_MEASURED_WORDS = re.compile(
    r"\b[öo]l[çc](?:me|eme)(?:d|y|z|m)\w*|\b(?:evde\s+)?termometre\w*\s+yok\w*(?:\s+evde)?",
    re.IGNORECASE,
)


def understand(
    item: ItemTerms, text: str, answered: Sequence[ItemTerms] = (), lexicon: Any = None
) -> Understanding:
    """Deterministic reading of a reply to ``item``: an intent, candidates, or nothing.

    The reading of ``_understand_whole`` (every rule up to round 22), then the round-23 rules (``_r23``).
    Sim review r23 M5: in a proxy session (``ItemTerms.proxy``, the relative the story is written for)
    that relative is the patient: the reply is read without the word naming them ("he doğru, dedem
    kimseyi tanımıyo" is read as "he doğru, kimseyi tanımıyo"), always checked, so their clause is never
    set aside as someone else's. Any other relative's clause still is; a yes in a clause of its own
    beside it ("he doğru, annem kimseyi tanımıyo") is the answer of whoever types, in any session, as
    "evet, dedem sürekli uyuyo" was before round 23 (a checked yes)."""
    unmeasured = _NOT_MEASURED_WORDS.sub(" ", text) if item.kind == "yes_no" else text
    rest = [
        t
        for t in tokens(unmeasured)
        if t not in ("?", ",", ".", "ki", "ya", "da", "de", "hic", "hicbir", "zaten")
    ]
    if unmeasured != text and not [t for t in rest if t not in _FILLERS]:
        # Pack revision 22 (sim review r24 S3): "ölçmedim", "hiç ölçmedik": not measured, never a "no".
        return Understanding(candidates=(Understood("unknown", text.strip(), "needs_check"),))
    if unmeasured != text:
        # "var gibi, ölçmedik": the thermometer was not used, which denies nothing the reply says; the
        # rest is read, always checked.
        got = understand(item, unmeasured, answered, lexicon)
        found = tuple(replace(u, quote=text.strip(), confidence="needs_check") for u in got.candidates)
        return replace(got, candidates=found)
    if item.proxy:
        plain = replace(item, proxy="")
        # Never on a question about relatives ("Anne, baba ya da kardeşlerinizde …"): read as before.
        own = text if _about_kin(item) else _without_proxied(text, item.proxy)
        if own != text:
            got = understand(plain, own, answered, lexicon)
            found = tuple(replace(u, quote=text.strip(), confidence="needs_check") for u in got.candidates)
            return replace(got, candidates=found)
        item = plain
    got = _r23(item, text, _understand_whole(item, text, answered, lexicon))
    got = _history_reply(item, text, _family_reply(item, text, _r24(item, text, got, answered, lexicon)))
    got = _s17(item, text, _r25(item, text, got, answered, lexicon), answered, lexicon)
    got = _r31(item, text, got)
    got = _death_wish(item, text, _litotes(item, text, _not_known_said(item, text, got)))
    got = _not_noticed_red_flag(item, text, got)
    got = _missed_dose(item, text, got)
    got = _foreign_presence(item, text, _foreign_negation(item, text, got, lexicon), answered, lexicon)
    got = _asked_back_no(item, text, _past_yes_not_now(item, text, _told_with_var(item, text, got)))
    got = _no_but_item(item, text, got)
    if item.red_rule and not item.red_flag and item.kind == "yes_no":
        # Kit 3e: a "no" to a RED rule's input is never confident: the patient confirms it.
        found = tuple(replace(u, confidence="needs_check") if u.value == "no" else u for u in got.candidates)
        got = replace(got, candidates=found)
    got = _severity_word_denied(item, text, got)
    got = _pregnancy_in_reply(item, text, got)
    return _loss_of_function_yes(item, text, _explicit_red_flag_yes(item, text, got))


#: C-SIM verify-5 finding 12: replies that state an ongoing pregnancy to questions asked of a woman who
#: is not pregnant. "Hamileyim, 26 haftalığım" to the last-period days question was 26 (or 182) days;
#: "Gebelik takibi" to the visit reason was "Gebelik isteği ya da gebe kalamama".
_LMP_ITEM = "lmp_days_ago"
_GYN_REASON_ITEM = "gyn_visit_reason"
_FOLLOW_UP_WORDS = ("takib", "takip", "kontrol")


#: Finding 12 (verifier): what may follow a pregnancy word and undo it: a denial ("hamile değilim"), a
#: question ("hamile miyim"), the wish or plan to conceive ("gebe kalamıyorum", "gebelik istiyorum",
#: "hamile olmak", "gebelik planlıyoruz"), a test said negative.
_PREGNANCY_UNDONE = ("degil", "mi", "mu", "kal", "ol", "iste", "planl", "negatif", "yok")
_PREGNANCY_STEMS = ("hamile", "gebe")
#: "26 haftalığım", "haftalıkım": the week of the patient's own pregnancy (first person).
_OWN_WEEKS = re.compile(r"^haftal[iı](?:g|k|y)?[iı]m$")


def _pregnancy_now(words: Sequence[str]) -> bool:
    """Finding 12 (verifier): the reply states a pregnancy now, in the patient's own words: a first-person
    or bare pregnancy word ("hamileyim", "gebeyim", "26 haftalık gebe"), "26 haftalığım", or a pregnancy
    noun with a follow-up word ("gebelik takibi"). Never with a denial, a question, the wish or plan to
    conceive or a negative test anywhere after a pregnancy word; never "karnımda" alone."""
    hits = [k for k, w in enumerate(words) if w.startswith(_PREGNANCY_STEMS)]
    if any(w.startswith(_PREGNANCY_UNDONE) for k in hits for w in words[k + 1 : k + 3]):
        return False
    if any(w.startswith(("iste", "planl", "negatif")) for w in words):
        return False
    own = any(words[k] in ("hamile", "gebe", "hamileyim", "gebeyim", "hamiledir", "gebedir") for k in hits)
    weeks = any(_OWN_WEEKS.match(w) for w in words)
    follow = any(words[k].startswith(("gebelik", "hamilelik")) for k in hits) and any(
        w.startswith(_FOLLOW_UP_WORDS) for w in words
    )
    return own or weeks or follow


#: Finding 12 (verifier): someone else's pregnancy ("annem hamile", "kızım gebe", "eşim hamile").
_OTHER_PERSON = re.compile(
    r"^(?:anne|kiz|ogl|es(?:im|i)|kar[iı]m|kardes|abla|yenge|gelin|arkadas|komsu|baci|teyze|hala|kuzen|"
    r"torun|yegen)\w*$"
)


def pregnancy_said(text: str) -> bool:
    """Owner bug of 2026-12-26: the words speak of a pregnancy now, anyone's ("eşim hamile", "hamileyim").
    For a man's session only: such words go to the staff line and open nothing."""
    return _pregnancy_now([w for w in tokens(text) if w.isalnum()])


def pregnancy_stated_now(text: str, proxy: bool = False) -> bool:
    """Finding 12 (C-MED ruling (c)): the reply states the patient's pregnancy now (:func:`_pregnancy_now`):
    the API puts a pregnancy answered "no" once again as a check («Hamile olduğunuzu söylediniz…»). The
    patient's own reply: a first-person word ("hamileyim", "26 haftalığım") always counts; otherwise never
    when it names another person ("annem hamile"), whose pregnancy is not the patient's. A relative's reply
    (``proxy``, C-MED): it speaks of the patient, so "hasta hamile", "kızım hamile", "eşim gebe" count; the
    relative's own first-person "hamileyim" is the relative's, never the patient's."""
    words = [w for w in tokens(text) if w.isalnum()]
    if not _pregnancy_now(words):
        return False
    own = any(w in ("hamileyim", "gebeyim") or _OWN_WEEKS.match(w) for w in words)
    if proxy:
        return not own or any(w in ("hamile", "gebe", "hamiledir", "gebedir") for w in words)
    if own:
        return True
    return not any(_OTHER_PERSON.match(w) for w in words)


def _pregnancy_in_reply(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Finding 12: a reply stating the pregnancy ("hamileyim", "26 haftalığım", "gebelik takibi") gives
    the last-period question no day count (the week of a pregnancy is no days since the last period: it
    abstains, so the question is asked again), and to the visit reason never the wish to conceive; a
    follow-up word ("takibi", "kontrolü") is the "Kontrol ya da tarama" option. The pregnancy itself is
    told by the reply's own facts (``reply_facts_from_text``). Reading only, never triage."""
    if item.item_id not in (_LMP_ITEM, _GYN_REASON_ITEM) or got.intent is not None:
        return got
    words = [w for w in tokens(text) if w.isalnum()]
    ongoing = _pregnancy_now(words)
    if not ongoing:
        return got
    if item.item_id == _LMP_ITEM:
        return replace(got, candidates=(), abstain="premise_correction")
    found = [u for u in got.candidates if u.value != "gebelik_istegi"]
    if any(w.startswith(_FOLLOW_UP_WORDS) for w in words) and "kontrol" in item.options:
        if not any(u.value == "kontrol" for u in found):
            found.append(Understood("kontrol", text.strip(), "needs_check"))
    return replace(got, candidates=tuple(found))


#: Form audit 2026-12-24 (C-FORM item 4): a verbal severity word the reply denies ("az değil", "hiç az
#: değil", "az buz değil": it is not mild; "fena değil": it is not bad), folded: the option it would give.
_SEVERITY_DENIED = re.compile(r"\b(az(?: buz)?|fena|cok|orta)(?: \w+)? degil\b")
_SEVERITY_WORD_CODE = {"az": "az", "az buz": "az", "fena": "cok", "cok": "cok", "orta": "orta"}


def _severity_word_denied(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Form audit 2026-12-24 (C-FORM item 4): on ``severity_verbal`` a denied word gives no option ("az
    değil" was "Az" against "çok şiddetli"); the reply's other words still do ("az değil, çok": "Çok").
    "çok değil" (the signed alias of "Az") is left as it is. Nothing is guessed: no option, no answer."""
    if item.item_id != "severity_verbal" or not got.candidates:
        return got
    folded = " ".join(t for t in tokens(text) if t.isalnum())
    denied = {
        _SEVERITY_WORD_CODE[m.group(1)] for m in _SEVERITY_DENIED.finditer(folded) if m.group(1) != "cok"
    }
    if not denied:
        return got
    kept = tuple(u for u in got.candidates if u.value not in denied)
    return replace(got, candidates=kept)


#: Sim review r28 R7: the child's vaccines said complete or not, in the parent's words, to
#: ``child_vaccines`` (options ``tam`` / ``eksik``). Folded words.
_VACCINES_DONE = frozenset({"tam", "tamam", "tamamlandi", "eksiksiz", "yapildi", "oldu", "vuruldu"})
_VACCINES_MISSING = frozenset({"eksik", "eksigi", "eksikleri", "yapilmadi", "olmadi", "vurulmadi", "kaldi"})
_VACCINES_NOT = frozenset({"degil", "yok", "hayir", "bilmiyorum", "emin", "hatirlamiyorum"})
#: Sim review r27 N17: "biraz halsiz ama oynuyor": a "but" and the child playing or about, said to the
#: drowsy and floppy red flag: a "no" for the parent's check, never confident.
_BUT = frozenset({"ama", "fakat", "ancak", "yine", "gene"})
_CHILD_ACTIVE = re.compile(
    r"^(?:oyn(?:uyor|uyo|ar|ayabiliyor)\w*|kos(?:uyor|uyo)\w*|aktif\w*|hareketli\w*|cevap\w*)$"
)
_DROWSY_STRONG = re.compile(r"^(?:uyan(?:mi|dir|amiyor)\w*|uyuyor\w*|uyuyo|baygin\w*|gevsek\w*|tepki\w*)$")


#: Pack revision 31 (decision 134, M2 option a): a place or activity that contradicts a question asked "at
#: rest" ("Şu anda otururken bile …"): "merdivende", "merdiven çıkınca", "yürürken", "yokuşta", "koşunca",
#: "efor yapınca". Folded word starts.
_AT_REST_WORDS = ("otururken", "dinlenirken", "hareket etmeden")
_EXERTION = re.compile(r"^(?:merdiven\w*|yururken|yuruyunce|yokus\w*|kosunca|kosarken|efor\w*)$")
#: The reply also says it at rest, now or always: the yes stands.
_AT_REST_TOO = re.compile(r"^(?:otururken|dinlen\w*|simdi|hep|surekli|her zaman)$")
#: Pack revision 31 (decision 134, L1 option b): the urine part alone ("çişi normal", "çişini yapıyor",
#: "çişi iyi") denies `child_dehydration`, now asked on its own; a negation or "az" keeps it unread.
_URINE = re.compile(r"^cis(?:i|ini|leri|ler)?$")
_URINE_FINE = frozenset(
    {"normal", "iyi", "yapiyor", "yapiyo", "yapar", "geliyor", "geliyo", "rahat", "duzenli"}
)
_URINE_NOT = frozenset({"az", "azaldi", "yok", "degil", "yapmiyor", "yapmadi", "hic", "kuru", "bilmiyorum"})


def _r31(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """The round-31 rules over the reading ``got`` (``test_r31_reader``): R7 the vaccines said complete
    or not, N17 a drowsy child said to be playing, L1 the urine said normal; always checked, only an unread
    reply. M2 (decision 134, option a): a yes to a question asked "at rest" said with a place or activity
    that contradicts it ("evet merdivende") is no answer: the reader abstains (``episodic``) and the
    question is asked again with its buttons."""
    words = [t for t in tokens(text) if t not in ("?", ".")]
    if (
        item.kind == "yes_no"
        and [u.value for u in got.candidates] == ["yes"]
        and got.intent is None
        and any(w in fold(item.question or "") for w in _AT_REST_WORDS)
        and any(_EXERTION.match(w) for w in words)
        and not any(_AT_REST_TOO.match(w) for w in words)
        and " ".join(words) not in ("evet",)
    ):
        return Understanding(abstain="episodic")
    if item.item_id == "child_dehydration" and got.intent is None and got.premise is None:
        # The urine said normal answers the whole (now single) question, whatever an earlier rule made of the
        # words it shares with the label ("çişini yapıyor").
        urine = next((i for i, w in enumerate(words) if _URINE.match(w)), None)
        if (
            urine is not None
            and any(w in _URINE_FINE for w in words[urine + 1 : urine + 3])
            and not any(w in _URINE_NOT for w in words)
        ):
            return Understanding(candidates=(Understood("no", text.strip(), "needs_check"),))
    if got.candidates or got.intent is not None or got.premise is not None or got.corrects_item is not None:
        return got
    if item.item_id == "child_dehydration":
        # The urine part said to be less ("bugün az yaptı", "çişi azaldı"), read as before the split (U1).
        if (
            any(w == "az" or w.startswith("azal") for w in words)
            and any(w.startswith(("yap", "cis", "azal")) for w in words)
            and not any(
                w in ("degil", "yok", "normal", "bilmiyorum", "mi", "acaba")
                or w.startswith(("yapmi", "yapma"))
                for w in words
            )
        ):
            return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
        return got
    if item.item_id == "child_vaccines":
        missing = any(w in _VACCINES_MISSING for w in words)
        done = any(w in _VACCINES_DONE for w in words)
        if missing and not done:
            return Understanding(candidates=(Understood("eksik", text.strip(), "needs_check"),))
        if done and not missing and not any(w in _VACCINES_NOT for w in words):
            return Understanding(candidates=(Understood("tam", text.strip(), "needs_check"),))
        return got
    if item.item_id == "child_lethargy" and got.abstain is None:
        but = next((i for i, w in enumerate(words) if w in _BUT), None)
        if (
            but is not None
            and any(_CHILD_ACTIVE.match(w) for w in words[but + 1 :])
            and not any(_DROWSY_STRONG.match(w) or w == "cok" for w in words)
        ):
            return Understanding(candidates=(Understood("no", text.strip(), "needs_check"),))
    return got


#: Pack revision 23 (sign-off items H1, H2, H4, H5, P1): the sibling and children counts.
_COUNT_ITEMS = frozenset({"siblings_sisters", "siblings_brothers", "children_daughters", "children_sons"})
_SIBLING_ITEMS = frozenset({"siblings_sisters", "siblings_brothers"})
_GIRL = re.compile(r"^(?:kiz\w*|abla\w*)$")
_BOY = re.compile(r"^(?:erkek\w*|abi\w*|agabey\w*|ogl\w*)$")
#: The words naming this count's sex, and the other sex's ("kızım yok, iki oğlum var" to the daughters).
_COUNT_SEX = {
    "siblings_sisters": (_GIRL, _BOY),
    "children_daughters": (_GIRL, _BOY),
    "siblings_brothers": (_BOY, _GIRL),
    "children_sons": (_BOY, _GIRL),
}
#: "yok", "hiç", "hiç yok", "kız kardeşim yok", "erkek çocuğum yok": none (folded words that may stand
#: beside the no word; a number or another word keeps the reading as it was).
_COUNT_NONE_WORDS = frozenset({"yok", "hic", "yoktur", "hicbir", "hicbiri"})
_COUNT_NOUNS = re.compile(
    r"^(?:kiz|erkek|kardes\w*|abla\w*|abi\w*|agabey\w*|cocug\w*|cocuk\w*|evlad\w*|da|de|ki)$"
)
#: "3 kardeşiz" (we are three, the patient included), "kardeşler": no sister or brother count.
_SIBLINGS_WE = re.compile(r"^kardes(?:iz|ler\w*|leriz)$")
#: "tek çocuğum", "tek çocuk", "tek evlat" said of oneself to a sibling question: none.
_ONLY_CHILD = re.compile(r"^(?:cocug\w*|cocuk\w*|evlad\w*|evlat\w*)$")
#: "vefat etti", "öldü", "kaybettik": a child who died is never counted nor a "yes" (kept as said).
_DIED = re.compile(r"^(?:vefat\w*|oldu|olmus\w*|kaybett\w*|kaybet\w*|rahmetli\w*)$")
_CHILD_WORD = re.compile(r"^(?:kiz(?:im|imin|imda|imin)\w*|ogl(?:um|umun|umda)\w*|cocug(?:um|umun|umda)\w*)$")
#: Illness words that, beside a child word, tell a child's health problem ("kızım şeker hastası").
_ILLNESS_STEMS = (
    "seker",
    "diyabet",
    "astim",
    "epilep",
    "sara",
    "hasta",
    "kalp",
    "bobrek",
    "tiroid",
    "otizm",
    "alerji",
    "kanser",
    "romatizma",
    "migren",
    "felc",
    "engel",
)


def _no_pregnancy_now(words: Sequence[str]) -> bool:
    """Pack revision 23 (sign-off item H9, women to 60): "menopozdayım", "adetten kesildim çoktan", "rahmim
    alındı" (the periods have stopped, the womb was removed) tell no pregnancy now; never with a negation."""
    if _negations(words) and not any(w.startswith("menopoz") for w in words):
        return False
    stopped = any(w.startswith("adet") for w in words) and any(w.startswith("kesil") for w in words)
    womb = any(w in ("rahmim", "rahim", "rahmimi") for w in words) and any(w.startswith("al") for w in words)
    return any(w.startswith("menopoz") for w in words) or stopped or womb


def _history_reply(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Pack revision 23 (sign-off items H1 to H6 and P1, the draft's reply tables): the new history items.

    - A count ("Kaç kız kardeşiniz var?"): "yok", "hiç", "hiç yok", "kız kardeşim yok" are 0, checked;
      "3 kardeşiz" (we are three, self included) is never a count (no reading, asked again); to a sibling
      count, "tek çocuğum" (an only child) is 0, checked; "kızım yok, iki oğlum var" is 0 daughters, and to
      the daughters' count "iki oğlum var" (only the other sex named) is no reading.
    - "Çocuğunuz var mı?": a child who died ("bir çocuğum vardı vefat etti") is never a "yes" nor a count:
      no reading (``past_event``), the words kept as said.
    - "… sürekli bir sağlık sorunu var mı?": a child word with an illness word ("kızım şeker hastası",
      "oğlumda epilepsi var") and no negation is a checked yes.
    - The pregnancy question (asked to 60 now): "menopozdayım", "adetten kesildim", "rahmim alındı" are a
      checked no."""
    if got.intent is not None or got.corrects_item is not None:
        return got
    iid = item.item_id
    words = [w for w in tokens(text) if w not in ("?", ",", ".")]
    if iid in _COUNT_ITEMS:
        if any(_SIBLINGS_WE.match(w) for w in words):
            return Understanding()
        own, other = _COUNT_SEX[iid]
        mine = [k for k, w in enumerate(words) if own.match(w)]
        if any(k + 1 < len(words) and words[k + 1] in _COUNT_NONE_WORDS for k in mine):
            return Understanding(candidates=(Understood(0, text.strip(), "needs_check"),))
        if got.candidates and not mine and any(other.match(w) for w in words):
            return Understanding()  # "iki oğlum var" to the daughters' count: not this count
        said = {
            {**_UNITS_W, "bi": 1}.get(words[k - 1], int(words[k - 1]) if words[k - 1].isdigit() else None)
            for k in mine
            if k
        } - {None}
        if len(got.candidates) > 1 and len(said) == 1:
            # "2 kız 1 erkek", "iki ablam bir abim var": the number right before this count's own word.
            return Understanding(candidates=(Understood(said.pop(), text.strip(), "needs_check"),))
        if got.candidates:
            return got
        if iid in _SIBLING_ITEMS and "tek" in words and any(_ONLY_CHILD.match(w) for w in words):
            return Understanding(candidates=(Understood(0, text.strip(), "needs_check"),))
        if _COUNT_NONE_WORDS.intersection(words) and all(
            w in _COUNT_NONE_WORDS or _COUNT_NOUNS.match(w) for w in words
        ):
            return Understanding(candidates=(Understood(0, text.strip(), "needs_check"),))
        return got
    if iid == "pregnancy" and not got.candidates and got.abstain is None and _no_pregnancy_now(words):
        return Understanding(candidates=(Understood("no", text.strip(), "needs_check"),))
    if iid == "children_any" and any(_DIED.match(w) for w in words):
        return Understanding(abstain="past_event")
    if (
        iid == "children_health"
        and not got.candidates
        and got.abstain is None
        and any(_CHILD_WORD.match(w) for w in words)
        and any(w.startswith(_ILLNESS_STEMS) for w in words)
        and not _negations(words, item.labels)
    ):
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
    return got


def _family_reply(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Pack revision 23 (sign-off item H7, the draft's reply table): a reply to the family-history question.

    - "bende tansiyon var" (the patient's own illness, no relative named) is no family history: no reading
      (``other_person``), asked again.
    - Several relatives, each with an illness ("annemde şeker babamda tansiyon var"): the words from one
      relative word to the next are read on their own (an option said in full in one part no longer hides
      the illness of another, "şeker"). Each is checked."""
    if item.item_id != "family_history" or item.kind != "multi_choice" or got.intent is not None:
        return got
    words = [w for w in tokens(text) if w != "?"]
    named = [u for u in got.candidates if u.value not in ("none", "unknown")]
    if named and not has_kin(words) and (_SELF_WORDS | {"ben"}).intersection(words):
        return Understanding(abstain="other_person")
    starts = [k for k in range(len(words)) if kin_at(words, k)]
    if not named or len(starts) < 2:
        return got
    from .answer_support import interpret_answer  # local: the keyword reader, as in _option_after_unknown

    have = {u.value for u in got.candidates}
    more: list[object] = []
    for a, b in zip(starts, [*starts[1:], len(words)], strict=True):
        part = words[a:b]
        said = " ".join(part)
        ctx = _Ctx(item, said, part)
        if _negations(part, item.labels):
            continue  # "annemde şeker yok": that part names nothing
        own = _option_match(ctx) or _head_noun_match(ctx) or interpret_answer(item, said)
        more += [u.value for u in own if u.value not in have and u.value not in more]
    more = [v for v in more if v not in ("none", "unknown")]
    if not more:
        return got
    codes = [code for code in item.options if code in have or code in more]
    return replace(got, candidates=tuple(Understood(code, text.strip(), "needs_check") for code in codes))


def _understand_whole(
    item: ItemTerms, text: str, answered: Sequence[ItemTerms] = (), lexicon: Any = None
) -> Understanding:
    """Deterministic reading of a reply to ``item``: an intent, candidates, or nothing (``_understand``).

    Sim review r9 (M2): when the reply as typed gives no answer or only "unknown", it is read again in
    standard spelling (``normalise_tr``: "daralayi" → "daralıyor", "olmayi" → "olmuyor"); that reading
    is taken when it gives a yes/no, an option or a number (always checked) or a typed abstention.

    Sim review r10 C1: to the allergy yes/no question, a reply that links an allergen or medicine the
    signed lexicons (``lexicon``, default ``content/lexicon``) name exactly to a reaction ("pamador yiyince
    ağzım kaşınıyo") is a checked yes, whatever yes/no reading its other words give (it was a "no").

    Sim review r12 (M6): a fire simile ("ateş gibi yanıyor", ``item_vocab.fever_simile_spans``) is no
    word of a fever item: the reply is read without it."""
    echo = _label_echo_spans(item, text)
    if not echo and _asks_item_word(item, text):
        # Sim review r17 m9: "kusmuk ne?" alone asks what the question's word means: the booth explains
        # the question (its signed clarify text) and asks again; never an answer. Sim review r20 C12: an
        # answer said after the question ("ihtimal ne demek 7 haftalik hamileyim") is read below.
        return Understanding(intent="not_understood")
    if echo:
        # Sim review r16 (C1, M3): "kafa karisik ne? …", "diski ne demek? kan yok": the question about the
        # item's own words is set aside and the rest is read as the answer, checked. Nothing read past it:
        # the question alone stands (an intent), else no reading (the booth asks again); never the
        # reading of the echoed label words themselves.
        rest_text = text
        for a, b in reversed(echo):
            rest_text = rest_text[:a] + " " + rest_text[b:]
        got = understand(item, rest_text, answered, lexicon)
        if got.candidates or got.abstain is not None or got.corrects_item is not None:
            found = tuple(replace(u, quote=text.strip(), confidence="needs_check") for u in got.candidates)
            return replace(got, candidates=found)
        if got.intent is not None:
            return got
        whole = _understand_spelled(item, text, answered)
        return Understanding(intent=whole.intent) if whole.intent is not None else Understanding()
    words = [t for t in tokens(text) if t != "?"]
    similes = fever_simile_spans(words)
    if similes and _names_item("ates", item.item_id, list(item.labels)):
        # Sim review r12 (M6): "ateş gibi yanıyor" is a burning, never a fever: read without the simile,
        # the patient's own words kept as the quote.
        rest_text = text
        for a, b in reversed(similes):
            words, rest_text = _without_span(words, rest_text, a, b)
        got = _understand_spelled(item, rest_text, answered) if words else Understanding()
        found = tuple(replace(u, quote=text.strip(), confidence="needs_check") for u in got.candidates)
        return replace(got, candidates=found)
    flank = flank_word_spans(text) if _CHEST_CODE in item.options else []
    if _CHEST_CODE in item.options and set(_FLANK_BY_SIDE.values()) <= set(item.options):
        # Pack revision 17 (sign-off item 8): with the sided flank options, "sol böğrüm" (a side word before
        # a form of the chest alias "boğrum") is the flank of that side, never the chest.
        flank = sorted({*flank, *_sided_alias_spans(text)})
    if flank:
        # Sim review r19 M7: "Sol bel, böğrün arkası": "böğrün" (the flank's) folds like the chest alias
        # "boğrum"; it names no option here (no flank option yet): read without it, never the chest.
        rest_text = text
        for a, b in reversed(flank):
            rest_text = rest_text[:a] + " " + rest_text[b:]
        got = understand(item, rest_text, answered, lexicon) if rest_text.strip() else Understanding()
        found = tuple(replace(u, quote=text.strip(), confidence="needs_check") for u in got.candidates)
        # Pack revision 17 (sign-off item 8): the chest is kept only when the rest says it ("göğsüm").
        chest_said = any(
            fold(m.group()).startswith(("gogus", "gogs")) for m in _WORD_SPAN_ANY.finditer(rest_text)
        )
        found = tuple(u for u in found if u.value != _CHEST_CODE or chest_said)
        # Pack revision 17 (sign-off item 8, sim review r20 C5): "sağ böğrüm" is the sided flank option where
        # the item has one; a flank word with no side still names no option.
        sided = [
            c for c in _sided_flank(text, flank) if c in item.options and c not in [u.value for u in found]
        ]
        if sided and (got.intent is None or not found):
            extra = tuple(Understood(c, text.strip(), "needs_check") for c in sided)
            return replace(got, candidates=(*found, *extra), abstain=None)
        return replace(got, candidates=found)
    first = _understand_spelled(item, text, answered)
    if first.intent is None or first.intent in ANSWER_WITH_INTENT:
        if _told_allergy(item, text, lexicon):
            yes = Understood("yes", text.strip(), "needs_check")
            return Understanding(candidates=(yes,), intent=first.intent)
    if (
        first.intent is None
        and [u.value for u in first.candidates] in ([], ["no"], ["unknown"])
        and _named_medicine(item, text, lexicon)
    ):
        # Sim review r20 C4: "ventolin. 2 saatte bi. pek ise yaramiyo": a medicine the signed lexicon names is
        # taken; "işe yaramıyor" says how well it works, never the answer. A yes, checked; the booth reads
        # the name into the medicine list (``list_reply``) and keeps the words.
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
    if first.intent is None and not first.candidates and first.abstain is None and _says_pregnant(item, text):
        # Sim review r20 C12: "7 haftalik hamileyim" to "… hamile olma ihtimaliniz var mı?" is a yes, checked.
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
    if (
        first.intent is None
        and [u.value for u in first.candidates] in ([], ["unknown"])
        and _named_condition(item, text, lexicon)
    ):
        # Sim review r19 M6: "dizlerum kireçlenmiş dediler, başka bişey bilmeyrum" names a condition; the
        # not-knowing is about other illnesses. A yes, checked; the booth adds the named list.
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
    return _nothing_new(item, text, first)


# --------------------------------------------------------------------------- sim review r23


def proxied_relative(story: str) -> str:
    """Sim review r23 M5: the folded word of the relative a proxy story is written for ("dedem için
    yazıyorum" → "dedem", "oğlum için geldim" → "oglum"), "" when the patient writes for themselves
    (``narrative_fill.proxy_story``). The caller passes it as ``ItemTerms.proxy``."""
    from .narrative_fill import _proxy_word  # local: narrative_fill imports this module

    return _proxy_word(story) or "" if story else ""


def _without_proxied(text: str, proxy: str) -> str:
    """``text`` with every word naming the proxied relative ("dedem", "dedemin", "dedemde") blanked;
    ``text`` itself when nothing else would be left."""
    out = text
    for m in reversed(list(_WORD_SPAN.finditer(text))):
        if fold(m.group()).startswith(proxy):
            out = out[: m.start()] + " " * (m.end() - m.start()) + out[m.end() :]
    return out if out.strip(" .,;:!?\n") else text


#: M9: words that add nothing to a "bilmiyorum" (folded).
_UNKNOWN_GLUE = _GLUE | _FILLERS | frozenset("pek tam hic emin acaba galiba herhalde sanirim belki".split())


def _content_beside_unknown(c: _Ctx) -> bool:
    """Sim review r23 M9: does the reply say more than not knowing ("bilmiyom, kalp için hap veriyolar
    işte", "bilmem ki.. epey rahatsız ediyo")? A word of three letters or more that is no not-knowing
    phrase, yes/no word, glue or word of the item itself."""
    toks = c.toks
    used: set[int] = set()
    for phrase in (*_UNKNOWN_PHRASES, *_HEDGE_PHRASES):
        for a, b, _ in _phrase_hits(toks, [phrase]):
            used.update(range(a, b))
    labels = list(c.item.labels)
    for k, w in enumerate(toks):
        if k in used or len(w) < 3 or w in _UNKNOWN_GLUE or w in _YES_WORDS or w in _NO_WORDS:
            continue
        if (
            w.startswith(("bilm", "bilem"))
            or _names_item(w, c.item.item_id, labels)
            or _label_word(w, labels)
        ):
            continue
        return True
    return False


#: M10: the question's qualifier ("birden artan bir şişlik"), the words that negate it and the words that
#: say "as always" instead (folded).
_SUDDEN_WORDS = frozenset({"birden", "aniden", "ani", "birdenbire", "ansizin"})
_SUDDEN_NOT = _NOT_FINE | frozenset({"olmadi", "olmuyor", "olmuyo", "yok"})
_SUDDEN_GAP = frozenset({"de", "da", "ki", "hic", "pek", "oyle", "yani"})
_AS_ALWAYS = (("hep", "oyle"), ("hep", "boyle"), ("her", "zamanki"), ("hep", "ayni"))
#: After "hep öyle": it stays as it is ("hep öyle duruyor", "hep öyle kalıyo"), not "as it always was".
_STAYS = ("dur", "kal", "gecm", "inm")
#: Said new, worse, as an event or of the face and hands: never lowered by "birden değil / hep öyle".
_NEW_OR_WORSE = (
    *("yeni", "art", "cok", "inm", "kotu", "fazla", "daha", "gittikce", "buyu", "sist", "ilk"),
    *("yuz", "goz", "elim", "ellerim", "dudak"),
)
_BUT_WORDS = frozenset({"ama", "fakat", "ancak", "lakin"})


def _qualifier_denied(c: _Ctx) -> bool:
    """Sim review r23 M10: the question asks about something sudden ("… birden artan bir şişlik oldu
    mu?") and the reply negates that very word ("birden değil", "aniden olmadı") or says it is as always
    ("hep öyle", "her zamanki gibi"), with no explicit yes first and the sudden word nowhere affirmed.
    Never on a red flag or an item that guards one (there "birden değil" alone decides nothing).

    Review of round 23 (the item feeds a pre-eclampsia rule): never when the reply says the finding is
    new, worse, lasting or of the face or hands (``_NEW_OR_WORSE``: "yeni şişti", "çok arttı", "inmiyo",
    "yüzüm …"), when "hep öyle" is itself denied or means it stays ("hep öyle değildi", "hep öyle
    duruyor"), or when a "but" after the negated word brings anything other than "as always" ("aniden
    olmadı ama sabahları şiş"). Then the earlier reading stands."""
    item, toks = c.item, c.toks
    if item.red_flag or item.item_id in RED_FLAG_GUARDS or not _SUDDEN_QUESTION.search(fold(item.question)):
        return False
    if not toks or toks[0] in _EXPLICIT_YES:
        return False
    if any(w.startswith(_NEW_OR_WORSE) for w in toks):
        return False
    always: set[int] = set()
    for a, b in _phrase_spans_ranges(toks, _AS_ALWAYS):
        after = toks[b : b + 2]
        if any(w in _NOT_FINE for w in after) or (after and after[0].startswith(_STAYS)):
            return False
        always.update(range(a, b))
    denied = affirmed = False
    for k, w in enumerate(toks):
        if w not in _SUDDEN_WORDS:
            continue
        j = k + 1
        while j < len(toks) and toks[j] in _SUDDEN_GAP:
            j += 1
        if j < len(toks) and toks[j] in _SUDDEN_NOT:
            denied = True
            but = next((i for i in range(j + 1, len(toks)) if toks[i] in _BUT_WORDS), None)
            if but is not None and any(
                i not in always and len(toks[i]) >= 3 and toks[i] not in _GLUE and toks[i] not in _FILLERS
                for i in range(but + 1, len(toks))
            ):
                return False
        else:
            affirmed = True
    if affirmed:
        return False
    return denied or bool(always)


#: M11: a count question ("Kaç kez doğum yaptınız?", "… haftada kaç kez …?"), folded.
_COUNT_QUESTION = re.compile(r"\bkac (?:kez|kere|defa|sefer|tane|adet)\b")
_NEVER_WORDS = frozenset({"hic", "hicbir", "yok", "olmadi", "asla", "yoktur"})
#: Count items whose question counts the present one too ("Şu anki gebelik varsa onu da sayın"): "ilk
#: hamileliğim" is 1. Never the births ("ilk doğumum olacak" is none yet).
_FIRST_IS_ONE = frozenset({"gravida"})
_FIRST_WORDS = frozenset({"ilk", "ilki", "birinci"})
#: The only words beside "ilk" that leave it a plain "this is my first": the pregnancy or the baby in the
#: nominative ("hamileliğim", "gebelik", "hamileyim", "bebeğim"), "kez/defa", glue and "dedim" (folded).
_FIRST_NOUN = re.compile(
    r"^(?:(?:hamile|gebe)(?:li[kg](?:im|imiz)?|yim)?|bebe(?:k|gim|gimiz)|cocu(?:k|gum|gumuz))$"
)
_FIRST_GLUE = frozenset({"kez", "kere", "defa", "sefer", "olacak", "olcak"})


def _first_plain(w: str) -> bool:
    return bool(_FIRST_NOUN.match(w)) or w in _FIRST_GLUE or w in _GLUE or w in _FILLERS or w in _SAID_WORDS


def _count_in_words(c: _Ctx) -> Understood | None:
    """Sim review r23 M11: a count said without a number. "ilk hamileliğim", "bu ilk" to the pregnancy
    count is 1; "hiç", "hiç yapmadım", "hiç olmadı", "hiç kullanmıyorum" to a "kaç kez …?" question is 0.
    Always checked. A clause that only restates ("ilk dedim") is left out; a "hiç" beside an "ilk" on the
    pregnancy count is no reading. The 0 needs a never word, and every other word must be the
    question's own (its verb negated: "yapmadım" for "yaptınız"), "olmadı" or glue: "hiç işe yaramıyo" to
    "… haftada kaç kez kullanıyorsunuz?" says how well the spray works, never how often."""
    item = c.item
    if item.kind != "number" or _numbers(c.toks):
        return None
    clauses = [cl for cl in _clauses(_marked(c.toks, c.text)) if not any(w in _SAID_WORDS for w in cl)]
    words = [w for cl in clauses for w in cl] or list(c.toks)
    never = any(w in _NEVER_WORDS for w in words)
    first = any(w in _FIRST_WORDS for w in words)
    if first and not never and item.item_id in _FIRST_IS_ONE and _in_range(item, 1):
        # Review of round 23: only "the first" said plainly. "ilk değil (ikinci)", "ilk hamileliğimde
        # düşük oldu", "ilk hamileliğimi düşürdüm" say it is not the first: no reading.
        if all(w in _FIRST_WORDS or len(w) < 3 or _first_plain(w) for w in c.toks):
            return Understood(1, c.text.strip(), "needs_check")
        return None
    if not never or first or not _in_range(item, 0) or not _COUNT_QUESTION.search(fold(item.question)):
        return None
    stems = {q[:3] for q in tokens(item.question) if len(q) >= 4}
    for w in words:
        if w in _NEVER_WORDS or w in _GLUE or w in _FILLERS or len(w) < 3 or _question_word(w, item):
            continue
        if _TR_NEG_VERB(w) and (w[:3] in stems or w.startswith("olm")):
            continue
        return None
    return Understood(0, c.text.strip(), "needs_check")


#: M4: a clause about the usual rate, not the present one (folded).
_BASELINE_WORDS = frozenset("normalde genelde genellikle eskiden onceden evvelden oncesinde".split())
_BASELINE_PHRASES = (("normal", "zamanda"), ("her", "zaman"), ("daha", "once"))


def _current_rate(c: _Ctx) -> list[Understood] | None:
    """Sim review r23 M4: "haftada demedim. 2 gündür 2 saatte bir çekiyorum. normalde haftada 1-2": the
    usual rate ("normalde …") is the baseline, the other clause the answer. The reply is read without its
    baseline clauses (``_weekly_count``); None when no baseline is said or nothing else is left."""
    if c.item.kind != "number" or not _weekly_item(c.item):
        return None
    kept: list[str] = []
    dropped = False
    for part in _TIME_CLAUSE.split(c.text):
        words = tokens(part)
        if any(w in _BASELINE_WORDS for w in words) or _phrase_spans(words, _BASELINE_PHRASES):
            dropped = True
        elif part.strip():
            kept.append(part)
    if not dropped or not kept:
        return None
    rest = ". ".join(p.strip() for p in kept)
    got = _weekly_count(_Ctx(c.item, rest, [t for t in tokens(rest) if t != "?"]))
    if got is None or got[1] is not None or not got[0]:
        return None
    return [replace(u, quote=c.text.strip(), confidence="needs_check") for u in got[0]]


#: Words that only round off a yes to a told number ("evet o kadar eder herhalde"), folded.
_TOLD_YES_GLUE = frozenset(
    "o kadar eder ediyor edir oyle dogru asagi yukari falan filan gibi olabilir".split()
)


def _told_number_yes(c: _Ctx) -> Understood | None:
    """Sim review r23 M4: the question was put as a check of a told number ("Anlattığınıza göre: …: 56
    kez. Doğru mu?") and the reply is a yes with no number of its own, hedged or not ("evet o kadar eder
    herhalde"): the told value, checked. Only a yes: any other content ("evet ama daha fazla") is no
    reading (the question is asked again)."""
    item, value = c.item, c.item.told_value
    if isinstance(value, bool) or not isinstance(value, int | float) or not _in_range(item, value):
        return None
    if _numbers(c.toks) or not c.toks:
        return None
    yn = _yes_no(c.toks, c.text)
    if yn is None or yn[0] != "yes" or not (c.toks[0] in _YES_WORDS or c.toks[0] in _YES_SOUNDS):
        return None
    if any(_find_phrase(c.toks, p) for p in _UNKNOWN_PHRASES):
        return None
    hedges = {w for p in _HEDGE_PHRASES for w in p}
    plain = _YES_WORDS | _YES_SOUNDS | _GLUE | _FILLERS | _TOLD_YES_GLUE | hedges
    if not all(w in plain for w in c.toks):
        return None  # "evet ama daha fazla": more than a yes; asked again
    return Understood(_num(value), c.text.strip(), "needs_check")


#: m2: a converb of the question's premise ("Düşerken ya da çarparken …"), folded: its verb stem.
_PREMISE_CONVERB = re.compile(r"^(\w{3,}?)[ae]rken$")
_PREMISE_NO_GLUE = _GLUE | _FILLERS | _SAID_WORDS | frozenset({"ki", "hic"})
_HEAD_STARTS = ("bas", "kafa")
#: Review of round 23 (the item is a red flag): the face and neck, and a blow said another way (folded
#: word starts). After "yok düşmedim" any of them is no denial of a blow to the head.
_BLOW_STARTS = (
    *("yuz", "surat", "alin", "alni", "ense", "cene", "burun", "burn", "goz", "kulak", "kulag"),
    *("dis", "dudak", "dudag", "boyun", "boyn", "sakak", "sakag", "kas"),
    *("tosla", "kapaklan", "carp", "vur", "gel", "deg", "isabet", "yed"),
)
#: The other body parts the denial may go on to ("sadece ayağım döndü", "bileğim burkuldu").
_ELSEWHERE = (
    *("ayak", "ayag", "bilek", "bileg", "diz", "bacak", "bacag", "kalca", "topuk", "topug"),
    *("parmak", "parmag", "omuz", "omz", "dirsek", "dirseg"),
)


def _premise_denied_no(c: _Ctx) -> bool:
    """Sim review r23 m2: "yok düşmedim ki, sadece ayağım döndü" to "Düşerken ya da çarparken başınızı
    bir yere vurdunuz mu?". The reply starts with a no word and negates the verb of the question's own
    premise ("düşmedim"); what follows is another matter: it names neither the item, the head, a word of
    the question nor an alarm word, and holds no negation. Then the no decides (checked).

    Review of round 23 (a red flag, an input of a RED rule): only when nothing follows the denial or what
    follows names another body part (``_ELSEWHERE``). A "but", the face or neck, or a blow said another
    way (``_BLOW_STARTS``: "yüzümün üstüne kapaklandım", "top geldi suratıma", "ama duvara tosladım")
    leaves the reply unread, as before round 23."""
    item, toks = c.item, c.toks
    question = [q for q in tokens(item.question) if len(q) >= 4]
    stems = [m.group(1) for q in question if (m := _PREMISE_CONVERB.match(q))]
    if not stems or not toks or toks[0] not in _LEAD_NO:
        return False
    end, denied = 1, False
    while end < len(toks):
        w = toks[end]
        if _TR_NEG_VERB(w) and w.startswith(tuple(stems)):
            denied = True
        elif w not in _PREMISE_NO_GLUE and w not in _NO_WORDS:
            break
        end += 1
    if not denied:
        return False
    labels = list(item.labels)
    starts = tuple({q[:3] for q in question} | {t[:3] for lb in labels for t in tokens(lb) if len(t) >= 4})
    rest = [w for w in toks[end:] if w not in _GLUE and w not in _FILLERS and len(w) >= 3]
    for w in rest:
        if w in _BUT_WORDS or w.startswith(_BLOW_STARTS):
            return False  # "ama duvara tosladım", "top geldi suratıma": asked again
        if w.startswith(starts) or w.startswith(_HEAD_STARTS) or _alarm_word(w):
            return False
        if _is_negation(w, labels) or _names_item(w, item.item_id, labels):
            return False
    if [w for w in rest if w not in CONTRAST_WORDS] and not any(w.startswith(_ELSEWHERE) for w in rest):
        return False  # something else happened and no other body part is named
    return not (item.cues and _cue_reading(list(toks), _flag_cues(item), labels)[0])


def symptom_clause_said(
    item_id: str,
    clause: Sequence[str],
    labels: Sequence[str] = (),
    *,
    reply: bool = False,
    ends_asked: bool = False,
) -> bool:
    """Does the clause say one of the item's negated-symptom cues (``item_vocab.NEGATED_SYMPTOM_CUES``,
    ``NEGATED_SYMPTOM_PHRASES``; ``reply``: also what only a reply to the item's own question says,
    ``REPLY_SYMPTOM_CUES``), not denied after it, asked about or feared (``_cue_reading``)?"""
    stems = NEGATED_SYMPTOM_CUES.get(item_id, ())
    phrases = NEGATED_SYMPTOM_PHRASES.get(item_id, ())
    extra = REPLY_SYMPTOM_CUES.get(item_id, ()) if reply else ()
    if not stems and not phrases and not extra:
        return False
    cues = [(cue, False) for cue in stems] + [(cue, len(cue) > 1) for cue in extra]
    # "hareket yok": the exact word with "yok" right after it, never "hareketlerinde azalma yok".
    cues += [
        ((a, b), True)
        for words, tail in phrases
        for a, b in itertools.pairwise(clause)
        if a in words and b.startswith(tail)
    ]
    return _cue_reading(clause, cues, labels, ends_asked)[0]


def _negated_symptom_said(c: _Ctx, *, reply: bool = False) -> bool:
    """Sim review r23 C2: a clause of the patient's own says one of the item's negated-verb cues
    (``item_vocab.NEGATED_SYMPTOM_CUES``: "hiç kıpırdamıyo", "bebek oynamıyor") and does not deny it after
    ("kıpırdamıyor değil"), ask about it or fear it (``_cue_reading``). ``reply``: the words are the reply
    to the item's own question (``symptom_clause_said``)."""
    segments = _question_segments(c.text)
    for cl in _clauses(_marked(c.toks, c.text)):
        if _other_voice(cl):
            continue
        if symptom_clause_said(
            c.item.item_id, cl, c.item.labels, reply=reply, ends_asked=_ends_asked(cl, segments)
        ):
            return True
    return False


def negated_symptom_said(item: ItemTerms, text: str) -> bool:
    """Do the patient's own words (a reply or the story) say ``item``'s symptom with its negated verb
    (``_negated_symptom_said``: "sabahtan beri bebek kıpırdamıyo")?"""
    return _negated_symptom_said(_Ctx(item, text, [t for t in tokens(text) if t != "?"]))


def _bare_no(toks: Sequence[str]) -> bool:
    return bool(toks) and all(w in _LEAD_NO or w in _FILLERS for w in toks)


def _unsure_reply(c: _Ctx) -> str | None:
    """Pack revision 21 (review of the build, N4): the reading of ``item_vocab.REPLY_UNSURE`` for the
    reply, or None. "hiç yok" and a less after a contrast are a yes, "fark etmedim" an "unknown", a reply
    that is only the finding's opposite ("normal hareket ediyor") a no; the caller checks them all."""
    rule = REPLY_UNSURE.get(c.item.item_id)
    if rule is None or "?" in c.text or _other_voice(c.toks) or reported_speech(c.toks):
        return None
    words = [w for w in c.toks if w not in _FILLERS and w not in {"ki", "valla"}]
    if tuple(words) == rule.none_at_all:
        return "yes"
    for k, w in enumerate(words):
        if w in CONTRAST_WORDS:
            for j in range(k + 1, len(words)):
                nxt = words[j + 1] if j + 1 < len(words) else ""
                if words[j] in rule.less and not nxt.startswith(("once", "evvel", "degil")):
                    return "yes"
    if any(_cue_spans(words, stems, True) for stems in rule.unsure):
        return "unknown"
    rest, k, moves = list(words), 0, False
    while k < len(rest):
        w = rest[k]
        tails = rule.fine_after.get(w)
        if tails and k + 1 < len(rest) and rest[k + 1].startswith(tails) and not _TR_NEG_VERB(rest[k + 1]):
            moves, k = True, k + 2
        elif w.startswith(rule.fine) and not _TR_NEG_VERB(w):
            moves, k = True, k + 1
        elif w in rule.fine_words:
            k += 1
        else:
            return None
    if rule.fine_needs and not rule.fine_needs & set(words):
        return None  # pack revision 22 (SC2): "yapıyorum" alone echoes the question
    return "no" if moves else None


#: Pack revision 22 (review of the build, SC2): the low-urine questions and the words that say little or no
#: urine in a reply ("az" as a word, never before "önce", "daha" or "değil"; "tuvalete gitmedim").
_LOW_URINE_ITEMS = frozenset({"uro_low_urine", "low_urine"})


def _little_said(words: Sequence[str]) -> bool:
    if any(w.startswith("degil") for w in words):
        return False
    for k, w in enumerate(words):
        nxt = words[k + 1] if k + 1 < len(words) else ""
        if w == "az" and not nxt.startswith(("once", "evvel", "daha", "kalsin", "kaldi")):
            return True
        if w.startswith("tuvalet") and nxt.startswith(("gitmed", "gitmiy", "gidemed", "gidemiy", "cikmad")):
            return True
    return False


def _yes_then_fine(c: _Ctx) -> bool:
    """Pack revision 22 (P8): a yes word, then only the finding's opposite ("evet hareket ediyor", "evet
    kıpırdıyor"): it may answer the question or say the baby moves."""
    if not c.toks or not (c.toks[0] in _YES_WORDS or c.toks[0] in _YES_SOUNDS):
        return False
    rest = [w for w in c.toks[1:] if w not in _YES_WORDS]
    if not rest or _negated_symptom_said(c, reply=True):
        return False
    return _unsure_reply(replace(c, toks=rest, text=" ".join(rest))) == "no"


def _asked_verb_then_another_denied(c: _Ctx) -> bool:
    """Pack revision 21 (review of the build, N1): the reply's first clause is the question's own verb said
    affirmatively in the third person ("geldi", "geliyor" to "… sıvı geliyor mu?") and every denial after
    it is of another word right before it ("ama sancım yok", "ağrım olmadı"): the waters came and there
    is no contraction. Never a first person ("geldim"), a negated verb, a question or another's words."""
    item, toks = c.item, c.toks
    verb = _asked_verb(item.question)
    if verb is None or len(verb) < 3 or "?" in c.text or _other_voice(toks) or reported_speech(toks):
        return False
    labels = list(item.labels)
    clauses = [cl for cl in _clauses(_marked(toks, c.text)) if cl]
    if len(clauses) < 2:
        return False
    first = [w for w in clauses[0] if w not in _FILLERS and w not in _EXPLICIT_YES]
    if len(first) != 1:
        return False
    said = first[0]
    if (
        said[:3] != verb[:3]
        or not _TR_AFFIRM_VERB.search(said)
        or _TR_NEG_VERB(said)
        or FIRST_PERSON_VERB.search(said)
    ):
        return False
    denied = False
    for cl in clauses[1:]:
        for k, w in enumerate(cl):
            if w in CONTRAST_WORDS:
                continue
            if _is_negation(w, labels) or _CUE_DENIAL.match(w):
                after = cl[k + 1] if k + 1 < len(cl) else ""
                if (_is_negation(after, labels) or _CUE_DENIAL.match(after)) and denial_of_another(
                    cl, k + 1, ()
                ):
                    continue  # "kanamam olmadı": the noun the next word denies
                if not denial_of_another(cl, k, ()) or _label_word(cl[k - 1], labels):
                    return False
                denied = True
    return denied


#: Pack revision 22 (sign-off item SC8): the words that confirm the check of a told "no" ("Anlattığınıza göre
#: ateş yok, doğru mu?"): a yes or "doğru", alone or with "yok" and the item's own words ("evet ateşim yok").
_ABSENT_CONFIRM = frozenset(
    {"evet", "evt", "aynen", "tamam", "tamamdir", "tmm", "dogru", "dogrudur", "he", "hee"}
)
_ABSENT_GLUE = frozenset({"yok", "yoktu", "ki", "hic", "zaten", "oyle", "dedim", "ya", "valla", "evet"})
#: Review of revision 22: the negations that keep the item's own words a confirmation ("evet ateşim yok").
_ABSENT_NEGATION = frozenset({"yok", "yoktu", "degil", "olmadi", "olmuyo", "olmuyor", "hic"})
#: The words that say the check is wrong ("hayır", "yanlış", "doğru değil"): the item's own question is asked.
_ABSENT_WRONG = frozenset({"hayir", "hayr", "yanlis", "degil", "dogru"})


def _told_absent_check(item: ItemTerms, text: str) -> Understanding | None:
    """Pack revision 22 (sign-off item SC8, sim review r24 F5): the reply to a yes/no question put as the
    check of a told "no" (``ItemTerms.told_value`` "no"; never a red flag, which is asked as its own
    question).
    A bare confirmation ("evet", "doğru", "he", "aynen", "evet yok", "evet ateşim yok") is that "no",
    checked; a bare "hayır" / "yanlış" / "doğru değil" is no reading (the question is asked again). Any
    other reply (None here) is read as an answer to the item's own question: "evet var aslında", "biraz
    ateşim var" are a yes, never a confirmed "no"."""
    if item.kind != "yes_no" or item.red_flag or item.told_value != "no":
        return None
    words = [t for t in tokens(text) if t not in ("?", ",", ".")]
    words = [w for w in words if w not in _FILLERS]
    if not words or "?" in text:
        return None
    labels = list(item.labels)
    if words[0] in _ABSENT_CONFIRM and all(
        w in _ABSENT_CONFIRM or w in _ABSENT_GLUE or _label_word(w, labels) for w in words[1:]
    ):
        if any(_label_word(w, labels) for w in words[1:]) and not any(w in _ABSENT_NEGATION for w in words):
            # Review of revision 22: the item named with no negation ("evet ateş", "he ateşim") is the
            # item itself, a yes (checked), never the told "no".
            return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
        return Understanding(candidates=(Understood("no", text.strip(), "needs_check"),))
    if all(w in _ABSENT_WRONG for w in words) and (words[0] != "dogru" or "degil" in words):
        return Understanding(abstain="episodic")
    return None


#: Pack revision 22 (sign-off item SC9, sim review r24 R2; owner decision 83): the pain pattern
#: (``pain_frequency``: "Gelip gidiyor" / "Sürekli"). A bare "hep aynı" is "Sürekli", checked, only when the
#: clause ends at "aynı" or goes on with "şekilde", "şiddette", "devam" or "gidiyor", and the reply says no
#: "değil", no place ("yerde"), no time ("saatte") and no "gelip gidiyor" / "dalga dalga geliyor".
_SAME_ITEM = "pain_frequency"
_SAME_NEXT = ("sekil", "siddet", "devam", "gidiyo", "gidiy", "suruyo", "suruy")
_SAME_NOT = ("degil", "yer", "saat", "zaman", "gun", "gece", "sabah", "aksam", "taraf", "nokta")


def _same_all_along(item: ItemTerms, text: str) -> bool:
    """Is the reply the bare "hep aynı" of :data:`_SAME_ITEM` read as constant (see there)?"""
    if item.item_id != _SAME_ITEM or "surekli" not in item.options:
        return False
    words = [w for w in tokens(text) if w != "?"]
    if any(w.startswith(_SAME_NOT) for w in words):
        return False
    for k, w in enumerate(words):
        if w == "gelip" or (w.startswith("gid") and k > 0 and words[k - 1] == "gelip"):
            return False
        if (
            w == "dalga"
            and k + 2 < len(words)
            and words[k + 1] == "dalga"
            and not tr_negative_verb(words[k + 2])
        ):
            return False
    for k, w in enumerate(words):
        if w == "hep" and k + 1 < len(words) and words[k + 1] == "ayni":
            nxt = words[k + 2] if k + 2 < len(words) else ""
            if not nxt or nxt in {",", "."} or nxt.startswith(_SAME_NEXT):
                return True
    return False


#: Pack revision 22 (sign-off item SC9): the words that may stand beside the signed "içmem" aliases of
#: ``alcohol_use`` "Hiç kullanmıyorum" in a confident reading; any other content ("yılbaşında bi kadeh, onun
#: dışında içmem", "normalde içmem", "sigara içmem") leaves the reading checked (a read-back).
_NEVER_DRINK_ITEM = "alcohol_use"
_NEVER_DRINK_WORDS = frozenset(
    "icmem icmiyom icmiyorum hic kullanmam kullanmiyorum alkol yok hayir artik eskiden icerdim dedim ya ki "
    "asla katiyen valla evet".split()
)


#: Review of revision 22 (SC9): words that undo an "içmem" ("dersem yalan olur"), a drinking verb in the
#: present ("içerim", "içiyorum").
_DRINK_DENIAL_UNDONE = frozenset({"dersem", "yalan"})
_DRINK_NOW = ("icerim", "iceriz", "iciyo", "icerk")


#: Review of revision 22 (SC5): "Bu kiloyu ne kadar sürede aldınız?" answered in digits ("3 gün içinde",
#: "1 hafta", "15 günde"): the option whose span holds those days, always checked.
_PERIOD_ITEM = "weight_gain_period"
_PERIOD_SAID = re.compile(r"\b(\d{1,3})\s*(gun|hafta|ay)\w*")
_PERIOD_DAYS = {"gun": 1, "hafta": 7, "ay": 30}
_PERIOD_OPTIONS = ((3, "days_1_3"), (7, "week_1"), (10_000, "weeks_2_plus"))


def _period_in_digits(item: ItemTerms, text: str) -> Understood | None:
    if item.item_id != _PERIOD_ITEM:
        return None
    said = _PERIOD_SAID.findall(fold(text))
    if len(said) != 1 or int(said[0][0]) == 0:
        return None
    days = int(said[0][0]) * _PERIOD_DAYS[said[0][1]]
    code = next(c for limit, c in _PERIOD_OPTIONS if days <= limit)
    return Understood(code, text.strip(), "needs_check") if code in item.options else None


def _r23(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """The round-23 rules over the reading ``got`` of the earlier rounds (see the tests of
    ``test_r23_reader``): a count said in words (M11) and a yes to a told number (M4) where nothing was
    read; the current rate over the usual one (M4); "bilmiyorum" with content after it checked (M9); the
    question's "birden" negated (M10); a no with the premise denied (m2); and a "no" against the story's
    own alert (C4). An intent, a correction or a premise denial is returned as it is."""
    if got.intent is not None or got.corrects_item is not None or got.premise is not None:
        return got
    absent = _told_absent_check(item, text)
    if absent is not None:
        return replace(got, candidates=absent.candidates, abstain=absent.abstain)
    if not got.candidates and got.abstain is None and _same_all_along(item, text):
        # Pack revision 22 (sign-off item SC9): "hep aynı", "dalga dalga gelmiyo, hep aynı".
        return replace(got, candidates=(Understood("surekli", text.strip(), "needs_check"),))
    if (
        item.item_id == _NEVER_DRINK_ITEM
        and [(u.value, u.confidence) for u in got.candidates] == [("hic", "confident")]
        and any(
            w not in _NEVER_DRINK_WORDS and w not in _FILLERS and not w.startswith(("icm", "kullanm"))
            for w in tokens(text)
            if w != "?"
        )
    ):
        # Pack revision 22 (sign-off item SC9): "normalde içmem", "sigara içmem": a read-back.
        got = replace(got, candidates=(replace(got.candidates[0], confidence="needs_check"),))
    if item.item_id == _NEVER_DRINK_ITEM and [u.value for u in got.candidates] in (["hic"], ["ara_sira"]):
        drink = [w for w in tokens(text) if w != "?"]
        undone = any(w in _DRINK_DENIAL_UNDONE or w.startswith(_DRINK_NOW) for w in drink)
        if "?" in text or (undone and got.candidates[0].value == "hic"):
            # Review of revision 22 (SC9): "içmem dersem yalan olur", "içmem mi? içerim": the "içmem" is
            # undone; no reading (asked again).
            return replace(got, candidates=(), abstain="conflicting_options")
        if any(w in _BUT_WORDS for w in drink):
            # "pek içmem ama her akşam bir bira": more is said after it; a read-back, never confident.
            got = replace(got, candidates=tuple(replace(u, confidence="needs_check") for u in got.candidates))
    words = [t for t in tokens(text) if t != "?"]
    if not words:
        return got
    c = _Ctx(item, text, words)
    found, abstain = list(got.candidates), got.abstain
    if item.kind == "number":
        current = _current_rate(c)
        if current is not None:
            found, abstain = current, None
    if not found and abstain is None:
        period = _period_in_digits(item, text)
        if period is not None:
            found = [period]
    if item.kind in {"number", "scale"} and not found and abstain is None:
        read = _count_in_words(c) or _told_number_yes(c)
        if read is not None:
            found = [read]
    if (
        item.kind != "multi_choice"
        and [(u.value, u.confidence) for u in found] == [("unknown", "confident")]
        and _content_beside_unknown(c)
    ):
        found = [replace(found[0], confidence="needs_check")]
    if (
        item.kind == "yes_no"
        and abstain not in ("question", "mixed_parts")
        and _negated_symptom_said(c, reply=True)
    ):
        # C2: the negated verb is the symptom ("hiç kıpırdamıyo"): a checked yes, never the "no" it read.
        if [u.value for u in found] != ["yes"]:
            found, abstain = [Understood("yes", text.strip(), "needs_check")], None
    elif item.kind == "yes_no":
        values = [u.value for u in found]
        if values in ([], ["yes"]) and abstain in (None, "episodic") and _qualifier_denied(c):
            found, abstain = [Understood("no", text.strip(), "needs_check", end_check=True)], None
        elif not found and abstain == "episodic" and _premise_denied_no(c):
            found, abstain = [Understood("no", text.strip(), "needs_check")], None
    if item.kind == "yes_no" and item.item_id in REPLY_UNSURE and abstain not in ("question", "mixed_parts"):
        # Pack revision 21 (review of the build, N4): "hiç yok", "yok ama bugün biraz az gibi" (a yes read as
        # a no), "fark etmedim" (an unsure read as a no), "normal hareket ediyor" (a no read as a yes).
        unsure = None if _negated_symptom_said(c, reply=True) else _unsure_reply(c)
        if unsure is not None and [u.value for u in found] != [unsure]:
            found, abstain = [Understood(unsure, text.strip(), "needs_check")], None
        elif unsure is None and _yes_then_fine(c):
            # Pack revision 22 (item P8 of the review of revision 21, owner decision 90): "evet hareket
            # ediyor" is a yes to the question or "yes, it moves": no reading, the question is asked again.
            found, abstain = [], "episodic"
    if (
        item.kind == "yes_no"
        and item.red_flag
        and [u.value for u in found] == ["no"]
        and _asked_verb_then_another_denied(c)
    ):
        # Pack revision 21 (review of the build, N1): "geldi ama sancım yok" to "… sıvı geliyor mu?".
        found, abstain = [Understood("yes", text.strip(), "needs_check")], None
    if (
        item.kind == "yes_no"
        and item.item_id in REPLY_SYMPTOM_CUES
        and [(u.value, u.confidence) for u in found] == [("no", "confident")]
        and not _bare_no(words)
        and not _plain_no(c)
    ):
        # Pack revision 21 (review of the build, N2): where a negated verb can be the finding itself, only
        # a bare no or a no with the question's own verb negated ("hayır azalmadı") is a confident one
        # ("kullanmıyorum ki", "spreyim yok" are checked).
        found = [replace(found[0], confidence="needs_check")]
    if item.kind == "yes_no" and item.item_id in _LOW_URINE_ITEMS and _little_said(words):
        # Pack revision 22 (review of the build, SC2): "su içmiyorum o yüzden az", "az ama su içmedim",
        # "normalden az", "bugün hiç tuvalete gitmedim": the urine is less; a checked yes, never a no.
        if [u.value for u in found] != ["yes"]:
            found, abstain = [Understood("yes", text.strip(), "needs_check")], None
    if (
        item.kind == "yes_no"
        and not item.red_flag
        and item.told_value == "no"
        and [(u.value, u.confidence) for u in found] == [("yes", "confident")]
    ):
        # Pack revision 22 (sign-off item SC8): a yes against the told "no" it was checked as ("evet var
        # aslında") is the item's answer, checked.
        found = [replace(found[0], confidence="needs_check")]
    conflict = False
    if item.story_alert and item.kind == "yes_no" and [u.value for u in found] == ["no"]:
        conflict = True
        if _bare_no(words):
            found = [replace(found[0], confidence="needs_check", end_check=True)]
        else:
            found, abstain = [], "episodic"
    if found == list(got.candidates) and abstain == got.abstain and not conflict:
        return got
    return replace(got, candidates=tuple(found), abstain=abstain, story_conflict=conflict)


# --------------------------------------------------------------------------- sim review r24

#: Sim review r24 R1: the swollen adjective ("bacaklarım şiş", "şişik", "şişmiş"), a nominal predicate.
_SWOLLEN = frozenset({"sis", "sisik", "sismis", "siskin"})
#: Words that may stand beside it in a plain answer ("evet şiş işte", "onu dedim ya başta").
_SWOLLEN_PARTICLES = frozenset(
    "evet he iste ya cok biraz baya bayagi epey hep de da tabi tabii valla ikisi ikiside iki oyle hala "
    "simdi onu bunu basta zaten demin".split()
)
_SWOLLEN_DENY = frozenset({"degil", "degiller", "yok", "hayir", "hayr", "yoo", "mi", "mu", "misin", "musun"})
#: Sim review r24 S3 (fever told with "not measured"): a measuring verb negated ("ölçmedik", "derece
#: koymadık", "termometreyle bakmadık"): the fever was not measured, never denied. One pattern with the
#: story reader (``narrative_fill.NOT_MEASURED``).
_NOT_MEASURED = re.compile(r"^(?:olc|bak|koy)(?:tur|tir|dur|dir)?(?:[ae]m[ae]|m[aeiu])(?:d|y|z|m)\w*$")
_PLAIN_NO = frozenset({"yok", "hayir", "hayr", "yoo", "yo", "degil", "no"})
#: Sim review r24 S3: a measuring verb told ("ölçtük", "baktım", "ölçtürdük"): how the "no" beside it was
#: known ("ateşi yok, ölçtük"), never other content.
_MEASURED = re.compile(r"^(?:olc|bak)(?:tur|tir|dur|dir)?(?:t[iu]|d[iu])(?:k|m|n|n[iu]z)?$")


def _swelling_pairs(item: ItemTerms) -> tuple[tuple[str, ...], ...]:
    """The item's two-word swelling cues (``item_vocab.ITEM_SYNONYMS``: a limb with "şiş"), or ()."""
    return tuple(e for e in ITEM_SYNONYMS.get(item.item_id, ()) if len(e) > 1 and "sis" in e)


def _swollen_said(item: ItemTerms, text: str) -> bool:
    """Sim review r24 R1: a clause of ``text`` says the item's swelling as an adjective ("bacaklarım şiş",
    "şiş işte"): the adjective with the item's own limb words or plain particles only, never denied,
    asked or someone else's."""
    pairs = _swelling_pairs(item)
    if item.kind != "yes_no" or not pairs:
        return False
    limbs = tuple(dict.fromkeys(stem for e in pairs for stem in e if stem != "sis"))
    for clause in re.split(r"[.,;:!?\n]+", text):
        words = [w for w in tokens(clause) if w != "?"]
        if not any(w in _SWOLLEN for w in words) or has_kin(words):
            continue
        if any(w in _SWOLLEN_DENY or (tr_negative_verb(w) and w not in _SWOLLEN) for w in words):
            continue
        if all(w in _SWOLLEN or w in _SWOLLEN_PARTICLES or w.startswith(limbs) for w in words):
            return True
    return False


_CIRCUMSTANCE_END = ("ken", "inca", "ince", "unca", "unce", "de", "da", "te", "ta")


def _circumstance(text: str) -> bool:
    """Sim review r24 R1: a word that tells when or where ("merdivende", "yürürken", "kalkınca")."""
    return any(
        len(w) > 3 and w not in _SWOLLEN_PARTICLES and w.endswith(_CIRCUMSTANCE_END)
        for w in tokens(text)
        if w != "?"
    )


def _fever_item(item: ItemTerms) -> bool:
    """A yes/no item about a fever (its label names "ateş"; never the antipyretic given)."""
    if item.kind != "yes_no":
        return False
    words = [w for label in item.labels for w in tokens(label)]
    return any(w.startswith("ates") for w in words) and not any(w.startswith("dusur") for w in words)


def _r24(
    item: ItemTerms, text: str, got: Understanding, answered: Sequence[ItemTerms] = (), lexicon: Any = None
) -> Understanding:
    """The round-24 rules over the reading ``got`` of the earlier rounds (``test_r24_reader_replies``):

    - R1: "bacaklarım şiş" (the adjective) to the leg-swelling question is a checked yes where nothing
      was read; a "said before" reply ("onu dedim ya başta. bacaklarım şiş işte") is read from the words
      left once the said-words are set aside, checked, when they answer (never a red flag's or a time
      window's "no") and name the item; else it stays ``said_before`` (asked again with the signed
      clarify text).
    - S3: to a fever question, "ölçmedik" (not measured) is never a "no": alone it is a checked unknown;
      beside a plain no ("ateşim yok ölçmedim ama") the no is checked; a told measuring verb beside a
      no ("ateşi yok, ölçtük") is how it was known, a checked no."""
    if got.intent is not None or got.corrects_item is not None or got.premise is not None:
        return got
    if got.abstain == "said_before" and not got.candidates:
        rest = strip_said_words(text)
        # As r10 M7: only words that name the item answer it ("merdivende oluyo dedim ya" stays), and
        # never with a circumstance ("merdivende ağrıyor dedim ya": when, not whether; asked again).
        named = _respelled_item_term(item, rest) or _swollen_said(item, rest)
        if fold(rest) != fold(text) and named and not _circumstance(rest):
            second = understand(item, rest, answered, lexicon)
            if second.intent is None and second.corrects_item is None and second.premise is None:
                window = time_window_question(item.question)
                found = tuple(
                    replace(u, quote=text.strip(), confidence="needs_check")
                    for u in second.candidates
                    if not (u.value == "no" and (item.red_flag or window))
                )
                if found and all(u.value != "unknown" for u in found):
                    return Understanding(candidates=found, duration=second.duration or got.duration)
        return got
    if not got.candidates and got.abstain is None and _swollen_said(item, text):
        return replace(got, candidates=(Understood("yes", text.strip(), "needs_check"),))
    words = [w for w in tokens(text) if w != "?"]
    if (
        _fever_item(item)
        and not got.candidates
        and got.abstain == "episodic"
        and any(map(_MEASURED.match, words))
    ):
        # "ateşi yok, ölçtük": the no is read without the measuring verb, checked.
        second = understand(item, " ".join(w for w in words if not _MEASURED.match(w)), answered, lexicon)
        if [u.value for u in second.candidates] == ["no"]:
            return Understanding(
                candidates=tuple(replace(u, confidence="needs_check") for u in second.candidates)
            )
    if _fever_item(item) and any(_NOT_MEASURED.match(w) for w in words):
        values = [u.value for u in got.candidates]
        if "no" in values:
            plain = any(w in _PLAIN_NO or (tr_negative_verb(w) and not _NOT_MEASURED.match(w)) for w in words)
            if plain:
                found = tuple(replace(u, confidence="needs_check") for u in got.candidates)
            else:
                kept = [u for u in got.candidates if u.value != "no"]
                found = tuple(kept) or (Understood("unknown", text.strip(), "needs_check"),)
            return replace(got, candidates=found)
    return got


def _mirror_heads(item: ItemTerms) -> dict[str, tuple[str, ...]]:
    """Sim review r20 C5: ``{stem: mirror codes}`` for the head word of the alternative two mirror options
    share ("el bileği" of "Sağ/Sol el ya da el bileği"): a compound's "-ği" dropped and its "k" restored
    ("bilek"), so "bilek", "bileğim", "bilekte" name that shared site (no new alias)."""
    mirrors = mirror_codes(item)
    out: dict[str, set[str]] = {}
    for code in mirrors:
        for part in _OR_SPLIT.split(fold(item.options[code][0]))[1:]:
            words = [w for w in tokens(part) if w != "?"]
            if not words or any(w in ("sag", "sol") for w in words):
                continue
            last = words[-1]
            if len(last) >= 5 and last[-2] == "g" and last[-1] in "iu":
                out.setdefault(last[:-2] + "k", set()).add(code)
    return {stem: tuple(sorted(codes)) for stem, codes in out.items() if len(codes) == 2}


def _names_head(word: str, stem: str) -> bool:
    soft = stem[:-1] + "g"
    return (
        word == stem
        or (word.startswith(stem) and len(word) - len(stem) <= 3)
        or (word.startswith(soft) and len(word) - len(soft) <= 4)
    )


def _sided(c: _Ctx, found: list[Understood]) -> list[Understood]:
    """Sim review r20 C5: the options read, with the mirror option the side said rules out dropped
    (``answer_support.side_filter``); a shared site named by its head word alone ("sol bilek", "iki
    bileğim") read too. Anything dropped or added leaves every reading checked."""
    seen = [u.value for u in found]
    added = [
        code
        for stem, codes in _mirror_heads(c.item).items()
        if any(_names_head(w, stem) for w in c.toks)
        for code in codes
        if code not in seen
    ]
    if added and c.item.kind == "single_choice" and seen:
        added = []
    codes = side_filter(c.item, [*seen, *added], c.toks)
    if codes == seen:
        return found
    by_code = {u.value: u for u in found}
    return [
        replace(by_code[code], confidence="needs_check")
        if code in by_code
        else Understood(code, c.text.strip(), "needs_check")
        for code in codes
    ]


#: Sim review r20 C4: the regular-medicine yes/no; words saying how well a medicine works ("işe yaramıyor",
#: "faydası yok", "etki etmiyor"), folded word starts, whose negation is never the answer's; the words a
#: "yok"/"değil" right after them makes efficacy too.
_MEDICINE_ITEMS = frozenset({"current_medicines"})
_EFFICACY_STARTS = ("yara", "fayda", "etki", "yarar", "hayr", "iyi", "gec", "kes")
_EFFICACY_NEG = re.compile(r"^(?:yara|fayda|etki|gec|kes)\w*m[aeiu]\w*$")
_NO_WORDS_HERE = frozenset({"yok", "yoktur", "degil", "degilim", "olmaz", "hayir", "hic"})


def _named_medicine(item: ItemTerms, text: str, lexicon: Any) -> bool:
    """Sim review r20 C4: does the reply to the regular-medicine question name a medicine of the signed
    lexicon (``parse_medicines``: an exact or taken name, never a relative's or a denied one), with no
    "no" of its own: no leading "hayır/yok", no negated or stopped use ("kullanmıyorum", "bıraktım"), no
    "yok/değil" but after an efficacy word ("faydası yok")? Every other negation is about efficacy."""
    if item.item_id not in _MEDICINE_ITEMS or item.kind != "yes_no" or not text.strip() or "?" in text:
        return False
    words = [w for w in tokens(text) if w != "?"]
    if not words or words[0] in _NO_WORDS_HERE or _yes_no(words[:1]) == ("no", False):
        return False
    for k, w in enumerate(words):
        if w in _NO_WORDS_HERE and not (k > 0 and words[k - 1].startswith(_EFFICACY_STARTS)):
            return False
        if _STOPPED.match(w) or w in _FORMERLY:
            return False
        if _TR_NEG_VERB(w) and not _EFFICACY_NEG.match(w) and not w.startswith(("ise", "pek")):
            return False
    from .medicines import load_lexicons, parse_medicines  # local: medicines imports this module

    entries = parse_medicines(text, lexicon or load_lexicons())
    return any(e.name and e.status == "ok" and e.reason not in ("relative", "class_only") for e in entries)


#: Sim review r20 C12: the pregnancy yes/no, and "I am pregnant" said as such ("hamileyim", "gebeyim"),
#: folded; the reply's other words may only say how far ("7 haftalık", "2 aylık") or be glue.
_PREGNANCY_ITEMS = frozenset({"pregnancy"})
_PREGNANT_WORD = re.compile(r"^(?:hamile|gebe)(?:yim|yimdir|im)$")
_PREGNANT_GLUE = frozenset("ben su an simdi zaten ya yani evet de da hafta haftalik ay aylik".split())


def _says_pregnant(item: ItemTerms, text: str) -> bool:
    if item.item_id not in _PREGNANCY_ITEMS or item.kind != "yes_no" or "?" in text:
        return False
    words = tokens(fold(text))
    if not any(_PREGNANT_WORD.match(w) for w in words):
        return False
    return all(
        _PREGNANT_WORD.match(w) or w in _PREGNANT_GLUE or w.isdigit() or _word_value(w, False) is not None
        for w in words
    )


#: Sim review r18 m1: on a question about something new ("… yeni bir şeyle temasınız oldu mu?"), words
#: that make a mention habitual ("bazen", "hep aynı", "zaten"), and "yeni bir şey yok".
_HABITUAL_WORDS = frozenset({"bazen", "hep", "zaten", "surekli", "genelde", "genellikle", "eskiden"})
_NOTHING_NEW = re.compile(
    r"\byeni\s+(?:(?:bir|bi|hicbir|hic)\s+)?(?:sey|bisey|birsey|seyler)\s+(?:de\s+|da\s+)?(?:yok|yoktu|olmadi)\b"
)


def _nothing_new(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Sim review r18 m1: a multi-choice question about something new with a "none" option
    ("skin_new_contact"): "yeni bişey yok, hep aynı boyalar … eldiveni de bazen takıyom" is that option
    (checked), and an option named only in a clause that makes it habitual ("bazen", "hep aynı") is not
    picked as new. Anything else is left as read."""
    none = next((c for c in ("hicbiri", "none") if c in item.options), None)
    if item.kind != "multi_choice" or none is None or "yeni" not in fold(item.question).split():
        return got
    folded = fold(text)
    if _NOTHING_NEW.search(folded):
        return Understanding(candidates=(Understood(none, text.strip(), "needs_check"),))
    if not got.candidates:
        return got
    habitual = [
        clause
        for clause in re.split(r"[.,;!?\n]+|\b(?:ama|fakat)\b", folded)
        if any(w in _HABITUAL_WORDS for w in clause.split()) and "yeni" not in clause.split()
    ]
    if not habitual:
        return got

    def only_habitual(code: str) -> bool:
        names = [fold(n) for n in item.options.get(str(code), ())]
        stems = {w[:5] for n in names for w in n.split() if len(w) >= 4}
        said = [c for c in re.split(r"[.,;!?\n]+|\b(?:ama|fakat)\b", folded) if any(x in c for x in stems)]
        return bool(said) and all(c in habitual for c in said)

    kept = tuple(c for c in got.candidates if not only_habitual(c.value))
    return got if len(kept) == len(got.candidates) else replace(got, candidates=kept)


# Sim review r16 (C1, M3): a question back about the item's own words ("kafa karisik ne?", "diski ne
# demek?", "ne demek o?"): an asking word, the item's label or question words, and glue only.
_ECHO_ASK = frozenset({"ne", "nedir", "neymis", "nedemek", "nedemekki"})
_ECHO_GLUE = frozenset({"demek", "yani", "o", "bu", "su", "ki", "peki", "acaba", "mi", "mu", "sey", "ya"})
_ECHO_PIECE = re.compile(r"[^.,;:!?\n]*\?")


def _asks_item_word(item: ItemTerms, text: str) -> bool:
    """Sim review r17 m9: the whole reply only asks what the item's own word means ("kusmuk ne?", "kusmuk
    nedir?"): an asking word, the item's label or question words and glue, at least one of them."""
    words = [w for w in tokens(text) if w != "?"]
    if not words or not any(w in _ECHO_ASK for w in words):
        return False
    labels = list(item.labels)
    asked = [q for q in tokens(item.question) if len(q) >= 4]
    asks = [k for k, w in enumerate(words) if w in _ECHO_ASK]
    content = [w for w in words if w not in _ECHO_ASK and w not in _ECHO_GLUE]
    if len(asks) != 1 or words.index(content[0] if content else words[0]) > asks[0]:
        return False  # "ne kusma ne bulantı" (neither … nor …) is an answer
    return bool(content) and all(
        _names_item(w, item.item_id, labels) or (len(w) >= 4 and any(q[:4] == w[:4] for q in asked))
        for w in content
    )


#: Sim review r20 C12: "ihtimal ne demek 7 haftalik hamileyim": a question about a word of the item put
#: without a question mark, at the start of the reply or of a clause, the answer after it.
_ECHO_NE_DEMEK = re.compile(
    r"(?:^|(?<=[.,;:!]))\s*[^\W\d_]+(?:\s+[^\W\d_]+)?\s+(?:ne\s+demek|nedemek)(?:\s+(?:yani|ki|ya))?\b[.,;:!]?",
    re.IGNORECASE,
)


def _label_echo_spans(item: ItemTerms, text: str) -> list[tuple[int, int]]:
    """Sim review r16 (C1, M3): the character spans of each clause of ``text`` that only asks about the
    item's own words ("kafa karisik ne?", "diski ne demek?"), when the reply says more than them. Empty
    when there is none or nothing else is said. Sim review r20 C12: "ihtimal ne demek …" without a
    question mark too (``_ECHO_NE_DEMEK``)."""
    pieces = list(_ECHO_PIECE.finditer(text)) if "?" in text else []
    pieces += [m for m in _ECHO_NE_DEMEK.finditer(text) if not any(m.start() < p.end() for p in pieces)]
    if not pieces:
        return []
    labels = list(item.labels)
    asked = [q for q in tokens(item.question) if len(q) >= 4]
    spans: list[tuple[int, int]] = []
    for m in pieces:
        words = [w for w in tokens(m.group(0)) if w != "?"]
        if not words or not any(w in _ECHO_ASK for w in words):
            continue
        content = [w for w in words if w not in _ECHO_ASK and w not in _ECHO_GLUE]
        if all(
            _names_item(w, item.item_id, labels) or (len(w) >= 4 and any(q[:4] == w[:4] for q in asked))
            for w in content
        ):
            spans.append((m.start(), m.end()))
    if not spans:
        return []
    rest = text
    for a, b in reversed(spans):
        rest = rest[:a] + " " + rest[b:]
    return spans if [w for w in tokens(rest) if w != "?"] else []


#: The allergy yes/no item (``content/packs/common.yaml``, ``common_cocuk.yaml``).
_ALLERGY_ITEM = "allergies"


def _told_allergy(item: ItemTerms, text: str, lexicon: Any) -> bool:
    """Does the reply to the allergy question link an exact lexicon allergen to a reaction, in the
    patient's own, non-denied clause (``narrative_fill.allergy_facts_from_narrative``)?"""
    if item.item_id != _ALLERGY_ITEM or item.kind != "yes_no" or not text.strip():
        return False
    from .medicines import load_lexicons  # local: medicines imports this module
    from .narrative_fill import allergy_facts_from_narrative

    found = allergy_facts_from_narrative(
        text, [{"item_id": _ALLERGY_ITEM, "kind": "yes_no"}], lexicon or load_lexicons(), asked=True
    )
    return any(i == _ALLERGY_ITEM and v == "yes" for i, v, _ in found)


#: Sim review r19 M7: the chest option of the site items; "böğür" (flank) words, folded, and the forms of
#: the signed chest alias "boğrum" (``common.yaml`` ``pain_sites``; body-sites lexicon ``chest_or_flank``).
_CHEST_CODE = "gogus"
_FLANK_WORD = re.compile(r"^bog(?:u?r)\w*$")
_CHEST_ALIAS_FORMS = frozenset({"bogrum", "bogrumde", "bogrumun", "bogrumu", "bogrumda"})
_WORD_SPAN_ANY = re.compile(r"\w+")


#: Pack revision 17 (sign-off item 8): the sided flank options of ``pain_sites`` by side word (folded).
_FLANK_BY_SIDE = {"sag": "sag_yan", "sol": "sol_yan"}


def _sided_flank(text: str, spans: Sequence[tuple[int, int]]) -> list[str]:
    """Pack revision 17 (sign-off item 8): the sided flank codes of the "böğür" words of ``spans`` whose
    word right before is "sağ" or "sol" ("sol böğrüm" → ``sol_yan``)."""
    out: list[str] = []
    for a, _ in spans:
        before = [fold(m.group()) for m in _WORD_SPAN_ANY.finditer(text[:a])]
        code = _FLANK_BY_SIDE.get(before[-1]) if before else None
        if code is not None and code not in out:
            out.append(code)
    return out


def _sided_alias_spans(text: str) -> list[tuple[int, int]]:
    """Pack revision 17 (sign-off item 8): (start, end) of each form of the chest alias "boğrum" right
    after "sağ" or "sol"."""
    words = list(_WORD_SPAN_ANY.finditer(text))
    return [
        (m.start(), m.end())
        for k, m in enumerate(words)
        if k and fold(m.group()) in _CHEST_ALIAS_FORMS and fold(words[k - 1].group()) in _FLANK_BY_SIDE
    ]


def flank_word_spans(text: str) -> list[tuple[int, int]]:
    """Sim review r19 M7: (start, end) of each "böğür" word of ``text`` ("böğrün", "böğrünün", "böğür")
    that is no form of the signed chest alias "boğrum": it never reads as the chest."""
    out = []
    for m in _WORD_SPAN_ANY.finditer(text):
        w = fold(m.group())
        if _FLANK_WORD.match(w) and w not in _CHEST_ALIAS_FORMS and not w.startswith("bogaz"):
            out.append((m.start(), m.end()))
    return out


#: Pack revision 22 (item P6 of the review of revision 21, option (i)): a chest word other than "boğrum".
_CHEST_WORDS = ("gogus", "gogs", "kalb", "kalp", "yureg", "gogsum")


def bare_flank_said(text: str) -> bool:
    """Pack revision 22 (P6, option (i)): does ``text`` say "böğrüm" / "boğrum" with no side ("sağ"/"sol")
    before it and no other chest word? In urology that is the flank, never the chest (the API drops the
    chest reading; the sided options "Sağ yan" / "Sol yan" are then asked)."""
    words = [fold(m.group()) for m in _WORD_SPAN_ANY.finditer(text)]
    if any(w.startswith(_CHEST_WORDS) or w.startswith("bagr") for w in words):
        return False
    return any(
        (w in _CHEST_ALIAS_FORMS or (_FLANK_WORD.match(w) and not w.startswith("bogaz")))
        and not (k and words[k - 1] in _FLANK_BY_SIDE)
        for k, w in enumerate(words)
    )


#: Sim review r19 M6: the chronic-illness yes/no whose reply may name the conditions themselves.
_CHRONIC_ITEMS = frozenset({"chronic_illness"})
#: "başka", "diğer", "gerisi": the not-knowing clause is about other conditions (folded word starts).
_OTHER_ONES = ("baska", "diger", "geris", "gerisin", "disinda")
_CLAUSE_SPLIT = re.compile(r"[;:!?\n]+|[.,](?!\d)|\b(?:ama|fakat|ancak|lakin)\b")


def _named_condition(item: ItemTerms, text: str, lexicon: Any) -> bool:
    """Sim review r19 M6: does the reply to the chronic-illness question name one of the patient's own
    conditions of the signed lexicon (``medicines.parse_conditions``: never a denied one or a relative's),
    in a clause with no not-knowing and no question, while every not-knowing clause is about other
    conditions ("başka bişey bilmeyrum")?"""
    if item.item_id not in _CHRONIC_ITEMS or item.kind != "yes_no" or not text.strip():
        return False
    from .medicines import load_lexicons, parse_conditions  # local: medicines imports this module

    lex = lexicon or load_lexicons()
    named = False
    for clause in _CLAUSE_SPLIT.split(fold(text)):
        if not clause or not clause.strip():
            continue
        words = [t for t in tokens(clause) if t != "?"]
        if not words:
            continue
        if says_not_known(clause):
            if not any(w.startswith(_OTHER_ONES) for w in words):
                return False
            continue
        if "?" in clause or any(w in {"mi", "mu", "mii", "midir", "mudur"} for w in words):
            return False
        entries = parse_conditions(clause, lex)
        if any(e.code and e.reason not in ("relative", "no_name", "not_in_lexicon") for e in entries):
            named = True
    return named


def _understand_spelled(item: ItemTerms, text: str, answered: Sequence[ItemTerms] = ()) -> Understanding:
    """``_understand``, then the reply in standard spelling when that reading gives nothing (r9 M2)."""
    first = _understand(item, text, answered)
    respell = first.abstain == "said_before" and not first.candidates  # r10 M7: "dedim ya terleyirum"
    if first.intent is not None or (first.abstain is not None and not respell) or first.corrects_item:
        return first
    if first.candidates and [u.value for u in first.candidates] != ["unknown"]:
        return _respelled_exact(item, text, first)
    if item.kind == "free_text":
        return first
    from .normalise_tr import normalise_tr  # local: normalise_tr loads its lexicon lazily

    alt = normalise_tr(text)
    if tokens(alt) == tokens(text):
        return first
    second = _understand(item, alt, answered)
    if second.intent is not None or second.corrects_item is not None:
        return first
    if respell and not (second.candidates and _respelled_item_term(item, alt)):
        return first  # "merdivende oluyo dedim ya" stays said_before: only a respelled item word counts
    if second.abstain is not None and not second.candidates:
        return Understanding(abstain=second.abstain, duration=first.duration)
    if not second.candidates or [u.value for u in second.candidates] == ["unknown"]:
        return first
    found = tuple(
        replace(
            u, quote=text.strip(), confidence=u.confidence if _exact_option(item, alt, u) else "needs_check"
        )
        for u in second.candidates
    )
    return Understanding(candidates=found, duration=second.duration or first.duration, abstain=second.abstain)


def _respelled_exact(item: ItemTerms, text: str, first: Understanding) -> Understanding:
    """Sim review r16 m6: a single checked option ("hic kullanmiyom" read loosely as "Hiç kullanmıyorum")
    whose standard spelling is exactly that option's words is confident (``_exact_option``)."""
    if item.red_flag or item.kind != "single_choice" or len(first.candidates) != 1:
        return first
    only = first.candidates[0]
    if only.confidence == "confident":
        return first
    from .normalise_tr import normalise_tr  # local: normalise_tr loads its lexicon lazily

    alt = normalise_tr(text)
    second = _understand(item, alt)
    if [u.value for u in second.candidates] != [only.value] or not _exact_option(
        item, alt, second.candidates[0]
    ):
        return first
    return replace(first, candidates=(replace(only, confidence="confident"),))


def _exact_option(item: ItemTerms, alt: str, u: Understood) -> bool:
    """Sim review r16 m6: the reply in standard spelling is exactly one option's own words ("hic
    kullanmiyom" → "hiç kullanmıyorum", the option "Hiç kullanmıyorum"), read confidently: it stays
    confident on a choice item that is no red flag (a red flag is always confirmed)."""
    if item.red_flag or item.kind != "single_choice" or u.confidence != "confident":
        return False
    said = [t for t in tokens(alt) if t != "?"]
    return any(said == tokens(label) for label in item.options.get(str(u.value), ())[:1])


def _respelled_item_term(item: ItemTerms, alt: str) -> bool:
    """r10 M7: the reply in standard spelling names the item itself ("terleyirum" → "terliyorum" to
    cold sweat), so its verb now reads; a bare "oluyor" names nothing and stays said_before."""
    labels = list(item.labels)
    return any(_names_item(w, item.item_id, labels) for w in tokens(alt))


# --------------------------------------------------------------------------- sim review r22

_ANKLE = re.compile(r"\b(aya[gğk]\w*)(\s+)(bile[gğk]\w*)", re.IGNORECASE)


def _ankle_text(item: ItemTerms, text: str) -> str:
    """Sim review r22 C8: "ayak bileği" is the ankle, one compound: to a choice item with a foot option
    and a wrist option ("Sağ el ya da el bileği", alias "sağ bilek") the "bileği" of the ankle is set
    aside, so the reply names the foot only (live: "Sag ayak bilegi" was the right foot and hand)."""
    if item.kind not in _CHOICE_KINDS or not _ANKLE.search(text):
        return text
    texts = [fold(t) for ts in item.options.values() for t in ts]
    if not any("ayak" in t for t in texts) or not any("bilek" in t for t in texts):
        return text
    return _ANKLE.sub(lambda m: m.group(1) + " " * (len(m.group(2)) + len(m.group(3))), text)


_NEVER_OPTION = re.compile(r"^hic (\w{2,}?)m[ae]d[iu]m?$")
_FORMER_WORDS = ("eskiden", "birak", "once", "daha once")


def _never_option(c: _Ctx) -> Understood | None:
    """Sim review r22 minor: an option said "Hiç <verb>-medim" ("Hiç içmedim") read in any order and
    tense of the denied verb ("icmiyorum hic", "hic icmem"); never beside a former-use word."""
    if "hic" not in c.toks or any(w.startswith(_FORMER_WORDS) for w in c.toks):
        return None
    for code, texts in c.item.options.items():
        m = _NEVER_OPTION.match(" ".join(tokens(texts[0])) if texts else "")
        if m is None:
            continue
        stem = m.group(1)
        if any(re.match(rf"^{re.escape(stem)}m(?:[iu]yo|[ae]m|[ae]z|[ae]d[iu])\w*$", w) for w in c.toks):
            return Understood(code, c.text.strip(), "confident")
    return None


_LEAD_NO = frozenset({"hayir", "hayr", "yok", "yoo", "yo"})
_PLAIN_NO_GLUE = frozenset(
    "ya dedim yani de da ki hic asla oyle bisey birsey bir sey hicbir hicbisey".split()
)
_FAILURE_VERB = re.compile(
    r"^(?:yara|gec|etki|faydal|ac|kesil|duzel|iyiles)\w*m(?:[iu]yo|[ae]d[iu]|[ae]z)\w*$"
)
_FAILURE_GLUE = frozenset("ya dedim yani de da ki hic artik pek is ise isime faydasi etkisi etki yok".split())
_MUCH_NOT = (("cok", "degil"), ("pek", "degil"), ("o", "kadar", "degil"), ("cok", "fazla", "degil"))


def _asked_verb(question: str) -> str | None:
    """The question's own verb: the word right before its question particle ("kustunuz" of "… kustunuz
    mu?", "var" of "… kanama var mı?"), folded."""
    words = [w for w in tokens(question) if w != "?"]
    for k, w in enumerate(words[1:], start=1):
        if w in _QUESTION_PARTICLES:
            return words[k - 1]
    return None


def _plain_no(c: _Ctx) -> bool:
    """Sim review r22 minor: "hayır kusmadım", "hayir kanama yok": a no word with only the question's own
    verb negated ("kusmadım" to "kustunuz mu?") or a noun of the question with "yok" (to
    "… kanama var mı?"), and nothing else but glue."""
    toks, item = c.toks, c.item
    if not toks or toks[0] not in _LEAD_NO or item.told_yes:
        return False
    verb = _asked_verb(item.question)
    asked = set(tokens(item.question))
    content = [w for w in toks[1:] if w not in _LEAD_NO and w not in _PLAIN_NO_GLUE]
    if not content or verb is None:
        return False  # a bare "hayır" / "yok dedim" on a red flag stays checked
    if verb == "var":
        return all(w in asked and w != "var" for w in content) and toks[-1] in _LEAD_NO
    return len(content) == 1 and bool(_TR_NEG_VERB(content[0])) and content[0][:3] == verb[:3]


def _r22_yes_no(c: _Ctx, found: list[Understood], abstain: Abstain | None) -> tuple[list[Understood], bool]:
    """Sim review r22 (C7 and minors): the guarded yes/no reading (``found``, ``abstain``) adjusted for clear
    replies it abstained on or kept checked. Returns the readings and whether a "no" is plain (confident
    even on a red flag). Never a yes or an abstention turned into a no but where noted.

    * "bilegim agriyor ya zaten, baska yer yok" (C7): a "no" from a "başka (yer) yok" clause; the rest read
      alone says "yes": the yes (checked).
    * "hayır kusmadım", "hayir kanama yok": a "no" that is plain (:func:`_plain_no`): confident.
    * "yok uykulu degil, konusuyo normal" (an abstention): a leading no with only negations or
      "normal"/"iyi" after it, no hedge, no affirmed symptom verb and no cue of the flag: a checked no.
    * "evet dedim ya ise yaramiyo" (an abstention): a leading yes with only a "does not work / pass" verb
      after it (which agrees with the yes): a checked yes.
    * "biraz var, cok degil" to a "çok …?" question (an abstention): not "much", a checked no."""
    item, toks = c.item, c.toks
    values = [u.value for u in found]
    if not toks or _other_voice(toks):
        return found, False
    clauses = _clauses(_marked(toks, c.text))
    if values == ["no"]:
        others = [cl for cl in clauses if cl and cl[0] in ("baska", "diger")]
        rest = [cl for cl in clauses if not (cl and cl[0] in ("baska", "diger"))]
        if others and rest and all(any(w in _NO_WORDS for w in cl) for cl in others):
            got = _understand_spelled(item, ". ".join(" ".join(cl) for cl in rest))
            if got.intent is None and [u.value for u in got.candidates] == ["yes"]:
                return [replace(got.candidates[0], quote=c.text.strip(), confidence="needs_check")], False
        if not _hedged(toks) and _plain_no(c):
            return [replace(found[0], confidence="confident")], True
        return found, False
    if found or abstain != "episodic" or _hedged(toks) or _not_noticed(toks):
        return found, False
    if toks[0] in _LEAD_NO and not any(w in _EXPLICIT_YES for w in toks):
        negated = _negations(toks, item.labels)
        if (
            all(
                any(w in _NO_WORDS or w in _NOT_FINE or _TR_NEG_VERB(w) or w in _FINE_WORDS for w in cl)
                for cl in clauses
            )
            and not any(w in CONTRAST_WORDS for w in toks)
            and not _affirmed_symptom_verb(toks, negated)
            and not _any_cue(c)
        ):
            return [Understood("no", c.text.strip(), "needs_check")], False
    if toks[0] in _EXPLICIT_YES:
        rest_words = [w for w in toks[1:] if w not in _FAILURE_GLUE]
        if rest_words and all(_FAILURE_VERB.match(w) for w in rest_words):
            return [Understood("yes", c.text.strip(), "needs_check")], False
    if "cok" in tokens(item.question) and not any(w in _EXPLICIT_YES for w in toks) and not _any_cue(c):
        if _phrase_hits(toks, _MUCH_NOT):
            return [Understood("no", c.text.strip(), "needs_check")], False
    return found, False


def _any_cue(c: _Ctx) -> bool:
    """Any alert cue or deny finding of the flag said anywhere in the reply (affirmed or not)."""
    if any(_cue_spans(c.toks, stems, ordered) for stems, ordered in _flag_cues(c.item)):
        return True
    return any(_cue_spans(c.toks, stems, True) for stems in c.item.deny_findings)


_PER_HOUR_WORDS = frozenset({"saatte", "saatde", "saatlerde"})
_PER_DAY_WORDS = frozenset({"gunde", "gunlük", "gunluk"})
_PER_WEEK_WORDS = frozenset({"haftada"})
_ONE_WORDS = frozenset({"bir", "bi"})
#: Pack revision 20 (sign-off item 4, sim review r23 M2): "N saatte bir" is counted over the 24 hours of
#: a day (it was 16 waking hours), as the signed reliever threshold defines it (2-hourly: 84 a week).
_RATE_HOURS = 24


def _weekly_item(item: ItemTerms) -> bool:
    """A count asked per week ("… haftada kaç kez …?"), in a unit that is no time unit."""
    unit = (item.unit or "").lower()
    return "haftada" in tokens(item.question) and unit not in {"gun", "day", "days", "hafta", "week"}


def _weekly_count(c: _Ctx) -> tuple[list[Understood], Abstain | None] | None:
    """Sim review r22 C4: a per-week count said as a rate. "N saatte bir" is round(24/N × 7) a week (24
    hours a day, pack revision 20 item 4; it was 16 waking hours), "her saat" N = 1, "günde N" 7N,
    "haftada N" N, "her gece" 7 (a nights item); a range gives its upper end first. Rates that disagree
    abstain (``conflicting_options``), never the first number. Above the signed maximum: the maximum. A
    converted value is checked. None: no rate said (read as before)."""
    item, toks = c.item, c.toks
    if not _weekly_item(item):
        return None
    nums = _numbers(toks)
    at_end = {n.end: n for n in nums}
    at_start = {n.start: n for n in nums}

    def after(k: int) -> list[float]:
        n = at_start.get(k)
        if n is None:
            return []
        m = at_start.get(n.end)
        return [n.value] + ([m.value] if m is not None and m.value > n.value else [])

    phrases: list[tuple[list[float], bool]] = []
    hours_only = False
    for k, w in enumerate(toks):
        prev = toks[k - 1] if k else ""
        if w in _PER_HOUR_WORDS or (w == "saat" and prev == "her"):
            n = at_end.get(k)
            one = k + 1 < len(toks) and (toks[k + 1] in _ONE_WORDS or toks[k + 1] == "1")
            if n is not None:
                # Pack revision 20 (review of the build): hours are a rate only as "N saatte bir" or "her
                # N saatte" ("2 saatte geçiyor etkisi" says how long it lasts); a range is read on its
                # frequent end ("2-3 saatte bir": every two hours, the higher count).
                if not one and not (n.start > 0 and toks[n.start - 1] == "her"):
                    hours_only = True  # the number is of hours, never a count of uses
                    continue
                low = at_end.get(n.start)
                hours = low.value if low is not None and 0 < low.value < n.value else n.value
            elif prev == "her" or one:
                hours = 1.0
            else:
                continue
            if hours <= 0:
                continue
            phrases.append(([round(_RATE_HOURS / hours * 7)], True))
        elif w in _PER_DAY_WORDS and (said := after(k + 1)):
            phrases.append(([7 * v for v in reversed(said)], True))
        elif w in _PER_WEEK_WORDS and (said := after(k + 1)):
            phrases.append((list(reversed(said)), False))
        elif w == "gece" and prev == "her" and (item.unit or "") == "gece":
            phrases.append(([7.0], True))
    if not phrases:
        # Pack revision 20 (review of the build): "2 saatte geçiyor etkisi": hours with no rate say no
        # count, so the 2 is not read as two uses a week; the question is asked again.
        return ([], "episodic") if hours_only and len(nums) == 1 else None
    if len({p[0][0] for p in phrases}) > 1:
        return [], "conflicting_options"
    values, converted = phrases[0]
    top = item.max
    values = [min(v, top) if top is not None else v for v in values]
    conf: Confidence = "needs_check" if converted or len(values) > 1 else "confident"
    out = [Understood(_num(v), c.text.strip(), conf) for v in dict.fromkeys(values) if _in_range(item, v)]
    return out, None


def _understand(item: ItemTerms, text: str, answered: Sequence[ItemTerms] = ()) -> Understanding:
    """One deterministic reading of ``text`` (``understand``).

    A yes/no reply that says both a clear polarity and a "why are you asking?" ("yok. ne alakası var")
    returns the answer (checked) and the intent together; every other intent returns alone.

    ``answered``: items answered before. A reply that restates one of them ("ateş yok dedim") and does
    not name ``item`` returns ``corrects_item`` and no candidates (it does not answer ``item``)."""
    text = _ankle_text(item, text)
    toks = tokens(text)
    if not [t for t in toks if t != "?"] and "?" not in text:
        return Understanding()
    words = [t for t in toks if t != "?"]
    # Sim review r14 M3: an insisted denial of the pain the question takes for granted is a correction
    # of the booth before any "why do you ask" ("ne alakası var, ağrımıyor. sadece kaşınıyor").
    # Sim review r25 D1: "aslında", "artık", "şu an" beside the denial never stop it.
    plain_words, plain_text = _without_now(words, text)
    denial = _pain_denial(item, plain_words, plain_text)
    if denial is not None:
        return Understanding(intent=PREMISE_DENIED, premise=denial)
    said = _intent_at(words, item.labels) if words else None
    intent = detect_intent(text, item.labels)
    if intent == "not_understood" and said is not None and said[0] == "not_understood":
        # C-MED gate (3f.2e): "anlamadım ama göğsüm ağrıyor", "ne demek, nefesim daralıyor": the words
        # beside the clarify phrase are read as a plain reply (every guard, red flags checked), never
        # dropped for a re-ask; only a reply that is nothing but the clarify phrase is re-asked.
        rest, rest_text = _without_span(words, text, said[1], said[2])
        # Nothing read beside it ("ihtimal ne demek?", sim review r20 C12): the clarify request stands.
        if [w for w in rest if w not in _CLARIFY_REST_FILLER]:
            sub = _understand(item, rest_text)
            if sub != Understanding():
                return replace(
                    sub, candidates=tuple(replace(u, confidence="needs_check") for u in sub.candidates)
                )
    if intent is not None:
        if said is not None and said[0] in ANSWER_WITH_INTENT and item.kind == "yes_no":
            rest, rest_text = _without_span(words, text, said[1], said[2])
            # The same guards as a plain reply: a relative's clause, a red flag's own cue (R5-C1).
            read, _ = _guarded_yes_no(_Ctx(item, rest_text, rest)) if rest else ([], None)
            if [u.value for u in read] in (["yes"], ["no"]):
                answer = replace(read[0], quote=text.strip(), confidence="needs_check")
                return Understanding(candidates=(answer,), intent=intent)
        elif said is not None and said[0] in ANSWER_WITH_INTENT and item.kind in _CHOICE_KINDS:
            # Sim review r8, F4: "ne alakası var. bilmem, yok" to a choice item: the rest read as a
            # plain reply (every guard), each option checked, kept next to the intent.
            rest, rest_text = _without_span(words, text, said[1], said[2])
            sub = _understand(item, rest_text) if rest else Understanding()
            if sub.candidates and sub.intent is None and sub.abstain is None:
                found = tuple(
                    replace(u, quote=text.strip(), confidence="needs_check") for u in sub.candidates
                )
                return Understanding(candidates=found, intent=intent, duration=sub.duration)
        return Understanding(intent=intent)
    premise = _premise(item, plain_words, plain_text)
    if premise is None and presupposition(item.question) is None:
        premise = _restatement(item, words, text)
    if premise is not None:
        return Understanding(intent=PREMISE_DENIED, premise=premise)
    corrects = _correction(item, words, text, answered) if answered else None
    if corrects is not None:
        return Understanding(corrects_item=corrects)
    c = _Ctx(item, text, words)
    found: list[Understood] = []
    duration: Duration | None = None
    abstain: Abstain | None = None
    plain_no = False
    if item.kind == "multi_choice":
        found, abstain = _guarded_choices(c)
        if not found and abstain is None and (none := _bare_none(c)) is not None:
            found = [none]  # r8, F4: "yok" to "… var mı?" is "Hiçbiri", checked
        if not found and abstain == "other_person" and (own := _own_clause_none(c)) is not None:
            found, abstain = [own], None  # r15 M5: "bana kimse söylemedi. babam şeker hastası ama"
        if not found and abstain is None and (other := _kin_other(c)) is not None:
            found = [other]  # r9, C3: "annemde migren var" is another illness, never a kin-word option
    elif item.kind == "single_choice":
        found, abstain = _posture_reading(c) if posture_codes(item) else (_option_match(c), None)
        codes = set(item.options)
        if not found and (always := _continuous(c)) is not None:
            found = [always]  # r13 m6: "hep var, sabahları daha çok" is "Sürekli"
        if not found and (_ONSET_CODES <= codes or item.item_id == "onset"):
            # r10, m5: "bi aydır … 2 gündür" is two starts, never 32 days: the first is taken, checked.
            duration = parse_duration(text) or first_duration(text)
            if duration is not None:
                found = _understand_onset(c, duration)
        elif not found and codes and codes <= _UNIT_ITEM_CODES | {"unknown"}:
            duration = parse_duration(text)
            if duration is not None and duration.unit in _UNIT_CODE:
                found = [Understood(_UNIT_CODE[duration.unit], text.strip(), _conf(duration.typo))]
        if not found and (none := _denied_question_none(c)) is not None:
            found = [none]  # r12, M2: "yok, bi yere vurmayı" to "… vuruyor mu?" is "Yayılmıyor"
        if not found and abstain is None and (never := _never_option(c)) is not None:
            found = [never]  # r22 minor: "icmiyorum hic" is "Hiç içmedim"
        if not found and abstain is None:
            yn = _yes_no(c.toks)  # "bilmiyorum": offered only where the question allows unknown
            if yn and yn[0] == "unknown":
                found = _option_after_unknown(c) or [Understood("unknown", text.strip(), _conf(yn[1]))]
    elif item.kind == "yes_no":
        if not item.past_event and time_window_question(item.question):
            # Sim review r16 C1: "… ya da son günlerde ateşlendiniz mi?" asks about a window too: "geçen
            # hafta … vardı şimdi yok" is no "no" (read as a past-event question: it abstains).
            c = _Ctx(replace(item, past_event=True), text, words)
        if (beyond := _threshold_reading(c)) is not None:
            found = [beyond]  # r16 M1: "10 dk sonra açılıyo" to "… yarım saatten uzun …?" is a no
        else:
            found, abstain = ([], "mixed_parts") if _mixed_parts(c) else _guarded_yes_no(c)
            if abstain != "mixed_parts":
                # Sim review r22: clear replies the guarded reading abstained on or kept checked.
                adjusted, plain_no = _r22_yes_no(c, found, abstain)
                if adjusted != found:
                    found, abstain = adjusted, None
        if not found and abstain in (None, "episodic") and (other := _no_beside_other_finding(c)) is not None:
            found, abstain = [other], None  # r19 M2: "kanama yok. morluk var sadece büyüyo"
    elif item.kind in {"number", "scale"}:
        yn = _yes_no(c.toks)
        if yn is not None and yn[0] == "unknown" and not _numbers(c.toks):
            found = [Understood("unknown", text.strip(), _conf(yn[1]))]
        else:
            weekly = _weekly_count(c) if item.kind == "number" else None
            if weekly is not None:
                found, abstain = weekly  # r22 C4: "2 saatte bir" to "haftada kaç kez?" is 56
            else:
                found = _understand_number(c)
            if _hedged(c.toks) or _bounded(c.toks):
                # "ağrı yok ki … belki 7": a number said with a hedge or a negation is checked; so is
                # a bound ("20 günden fazla", sim review r8 F17); a hedge is kept (r11b m5)
                hedge = _hedged(c.toks)
                found = [replace(u, confidence="needs_check", hedged=u.hedged or hedge) for u in found]
    if item.kind in _CHOICE_KINDS and abstain is None and mirror_codes(item):
        found = _sided(c, found)  # r20 C5: "sol el bileği" is the left one only
    if abstain == "conflicting_options":
        found = []  # r14 M1: the patient chooses; no later reading picks one of the two
    if not found and abstain is None and item.kind in _CHOICE_KINDS:
        found = _site_reply(item, words, text)
    if not found and abstain is None and item.kind == "yes_no":
        found = _site_yes(item, words, text)
    if not found and abstain is None and item.kind == "multi_choice" and not item.red_flag:
        # Sim review r13 m5: "bilmiyorum" (or "bilmiyom. sızlıyor işte") to a multi-choice question that
        # names no option is "unknown", checked; the booth offers it only where the item allows unknown
        # (``allow_unknown``), so the question is never asked again and again.
        # Sim review r15 M6: never when a clause after it describes the complaint ("bilmiyom. sızlıyor
        # işte"): the patient went on to say what it is like.
        if says_not_known(text) and not _describes_after_unknown(words):  # "bilmiyorum", never "belki"
            found = [Understood("unknown", text.strip(), "needs_check")]
        elif says_not_known(text) and (other := [k for k in item.options if k in _OTHER_CODES]):
            # "bilmiyom. sızlıyor işte": a description no option names is "Diğer", checked; the booth
            # keeps the patient's words with it as the note (``other_words``).
            found = [Understood(other[0], text.strip(), "needs_check")]
    if found and item.kind == "multi_choice" and says_not_known(text):
        # Pack revision 15 (sign-off item 22): "sızlıyo" and "batıyo" read their option by an alias now;
        # after "bilmiyom" the reading stays checked with the patient, as before the aliases.
        found = [replace(u, confidence="needs_check") for u in found]
    if (
        item.kind == "yes_no"
        and (item.red_flag or item.item_id in RED_FLAG_GUARDS)
        and [(u.value, u.hedged) for u in found] == [("no", True)]
    ):
        # Sim review r12 (C3): a hedged no ("bilmiyorum. yok galiba", "sanmıyorum") is never kept on a
        # red flag or an item that guards one: unknown, checked (the signed unknown rules then apply).
        found = [replace(found[0], value="unknown", confidence="needs_check")]
    if item.kind == "yes_no" and item.red_flag and [u.value for u in found] == ["yes"]:
        # Sim review r16 C1: a red flag goes RED only from a real affirmation.
        found, abstain = _red_flag_yes_guard(_Ctx(item, text, words), found, abstain)
    if item.red_flag and not plain_no:
        # Sim review r22 minor: never a plain "hayır kusmadım" (a no word and the asked verb negated only).
        found = [replace(u, confidence="needs_check") for u in found]
    elif item.item_id in RED_FLAG_GUARDS and not _said_yes_word(words):
        # Sim review r13 M2: a yes on an item that guards a red flag, said without an explicit yes word
        # ("5 gündür var …" to the progressive headache question), is always checked.
        found = [replace(u, confidence="needs_check") if u.value == "yes" else u for u in found]
    if item.item_id in _ALLERGY_ITEMS and [u.value for u in found] == ["no"] and says_not_known(text):
        # Sim review r15 m4 (supersedes R4-m1 / R6-M6 for allergies): "yok bilmeyrum alerji", "bilmiyorum,
        # yok galiba": the patient does not know of an allergy; unknown, checked, never a firm no.
        # A "no" the patient still confirms over it waits in the end check (``end_check``).
        found = [replace(found[0], value="unknown", confidence="needs_check", end_check=True)]
    if item.item_id in _AIDED_ITEMS and item.kind == "single_choice":
        # Pack revision 18 (sign-off item 6): the three-option limb question. Only with help, or a bare
        # "hayır" (the old "no"), is "Hiç basamıyorum ya da kullanamıyorum", checked: never lower than before.
        values = {u.value for u in found}
        if (values <= {"normal", "zor", "yes"} and _aided(words)) or (
            not values and words and set(words) <= _NO_WORDS | {"hic"}
        ):
            found = [Understood(_AIDED_NONE, text.strip(), "needs_check", end_check=True)]
    elif item.item_id in _AIDED_ITEMS and [u.value for u in found] in ([], ["yes"]) and _aided(words):
        # Pack revision 16 (sign-off item 13, sim review r18 C6): bearing weight only with help ("yardımla
        # basabiliyorum", "tutunarak", "bastonla", "biri tutunca") is a no to "can you bear weight",
        # checked; "yardımsız", "tutunmadan" stay what they were.
        found = [Understood("no", text.strip(), "needs_check", end_check=True)]
    elif item.item_id in _AIDED_ITEMS and [u.value for u in found] in ([], ["yes"]) and _can_bear_yes(words):
        found = [Understood("yes", text.strip(), "confident")]  # r21 C6: "kullanabiliyom ama zor"
    if item.told_yes and [u.value for u in found] == ["no"]:
        # Sim review r15 C2: a no to what the story already told as "yes" contradicts a told fact; it is
        # never confident (the patient confirms it, and it stays in the end check).
        found = [replace(found[0], confidence="needs_check", end_check=True)]
    if item.kind == "yes_no":
        # Sim review r14 M8: a hedged yes ("öksürünce artıyo galiba") or no ("yok galiba") is kept with
        # its hedge and also waits in the end check, never turned into "unknown" or a firm answer.
        found = [replace(u, end_check=True) if u.hedged and u.value in {"yes", "no"} else u for u in found]
    return Understanding(candidates=tuple(found), duration=duration, abstain=abstain)


#: Sim review r15 m4: the allergy question (common packs).
_ALLERGY_ITEMS = frozenset({"allergies"})

#: Pack revision 16 (sign-off item 13): the weight-bearing question (yes = can bear weight) and the words
#: (folded) that say the weight is borne only with help; never their "-sız/-madan" (without) forms.
_AIDED_ITEMS = frozenset({"cannot_bear_weight"})
#: Pack revision 18 (sign-off item 6): its "not at all" option.
_AIDED_NONE = "hic"
_AIDED_WORD = re.compile(
    r"^(?:yardim(?!s[iu]z)\w*|destek(?!s[iu]z)\w*|tutun(?!m[aeiu])\w*|tutar(?:sa|ak)\w*|baston\w*|"
    r"degnek\w*|degneg\w*|yurutec\w*)$"
)


#: Sim review r21 C6: "tutunca" is also "tut-unca" (when I grip it): followed by a pain or difficulty word
#: ("tutunca acıyo") it says when it hurts, never help ("biri tutunca basabiliyorum" stays help).
_WHEN_HELD = frozenset({"tutunca", "tutunce"})
_HURTS = re.compile(r"^(?:aci|agri|sizl|zonk|zorlan|art|batiy|yaniy)\w*$")


def _aided(words: Sequence[str]) -> bool:
    return any(
        _AIDED_WORD.match(w) and not (w in _WHEN_HELD and k + 1 < len(words) and _HURTS.match(words[k + 1]))
        for k, w in enumerate(words)
    )


#: Sim review r21 C6: the question's own ability verb said in an affirmative form ("kullanabiliyom",
#: "basabiliyorum", "basabiliyo"), folded; its negative ("kullanamıyorum") never matches.
_CAN_BEAR = re.compile(r"^(?:bas|kullan)(?:abil|ebil)(?:iyo|iyr|ir|di)\w*$")
#: What the patient may add about it without saying no: it is hard or it hurts ("ama zor, tutunca acıyo").
_CAN_BEAR_REST = frozenset(
    "ama fakat ancak zor zorla zorlaniyorum zorlaniyom biraz cok az de da ya evet tabi ki aciyor aciyo "
    "agriyor agriyo sizliyor sizliyo tutunca tutarken kaldirinca oynatinca hareket edince hep".split()
)


def _can_bear_yes(words: Sequence[str]) -> bool:
    """Sim review r21 C6: "kullanabiliyom ama zor, tutunca acıyo" to "… kolunuzu kullanabiliyor musunuz?":
    the ability verb said, with only difficulty or pain beside it, is a confident yes (can use it); never
    with a no word, a negated verb or help said (``_aided``)."""
    if not any(_CAN_BEAR.match(w) for w in words) or _aided(words):
        return False
    return all(_CAN_BEAR.match(w) or w in _CAN_BEAR_REST for w in words)


# Sim review r16 M1: a threshold the yes/no question states ("yarım saatten uzun", "20 dakikadan uzun").
_THRESHOLD_UNIT = re.compile(r"^(dakika|saat)(?:d[ae]n|t[ae]n)$")
_THRESHOLD_MORE = frozenset({"uzun", "fazla"})
_REPLY_MINUTE = re.compile(r"^(?:dk|dak|dakika\w*|dakka\w*|dakk\w*|minute\w*|min)$")
_REPLY_HOUR = re.compile(r"^(?:saat\w*|sa|hour\w*)$")
_REPLY_ABLATIVE = re.compile(r"(?:d[ae]n|t[ae]n)$")
_REPLY_LESS = frozenset({"az", "kisa", "once", "less"})
_REPLY_MORE = frozenset({"fazla", "uzun", "cok", "more", "longer"})
_ALTERNATIVE_Q = re.compile(r"\s(?:ya da|veya|yahut)\s")


def _question_threshold(item: ItemTerms) -> tuple[float, bool] | None:
    """Sim review r16 M1: (minutes, two_part) of the duration threshold a yes/no question states
    ("Sabah … yarım saatten uzun süre tutuk mu kalıyor?" → 30; "… dinlenirken başladı ve 20 dakikadan uzun
    sürdü mü?" → 20, two-part: the duration is one of two conditions). None without one, or when the
    question lists alternatives ("… ya da …"), where a short duration denies only one of them."""
    if item.kind != "yes_no":
        return None
    question = fold(item.question)
    if _ALTERNATIVE_Q.search(question):
        return None
    toks = tokens(question)
    for n in _numbers(toks):
        k = n.end
        if k + 1 < len(toks) and (m := _THRESHOLD_UNIT.match(toks[k])) and toks[k + 1] in _THRESHOLD_MORE:
            minutes = n.value * (60.0 if m.group(1) == "saat" else 1.0)
            return minutes, " ve " in f" {question} "
    return None


def _said_minutes(toks: Sequence[str]) -> list[tuple[float, int]]:
    """Sim review r16 M1: each duration in minutes or hours the reply says, in minutes, with its bound:
    -1 "less than" ("yarım saatten az"), +1 "more than" ("yarım saatten fazla"), 0 as said."""
    out: list[tuple[float, int]] = []
    for n in _numbers(toks):
        k = n.end
        if k >= len(toks):
            continue
        unit = toks[k]
        if _REPLY_MINUTE.match(unit):
            minutes = n.value
        elif _REPLY_HOUR.match(unit):
            minutes = n.value * 60.0
        else:
            continue
        nxt = toks[k + 1] if k + 1 < len(toks) else ""
        bound = 0
        if _REPLY_ABLATIVE.search(unit) and nxt in _REPLY_LESS:
            bound = -1
        elif _REPLY_ABLATIVE.search(unit) and nxt in _REPLY_MORE:
            bound = 1
        elif nxt in _NOT_FINE or nxt in {"yok", "degil"}:
            continue  # "10 dakika değil": the number is denied, no duration said
        out.append((minutes, bound))
    return out


def _threshold_reading(c: _Ctx) -> Understood | None:
    """Sim review r16 M1: a duration said against the question's threshold (``_question_threshold``).
    Every duration below it: a checked no ("biraz tutuk oluyo ama 10 dk sonra aciliyo" to "… yarım saatten
    uzun …?"; "15 dakika sürdü" to "… 20 dakikadan uzun sürdü mü?"); every one above it: a checked yes,
    except on a two-part question (a long duration says nothing of the other condition). Both wait in
    the end check, and the booth keeps the words as a note (``threshold_words_kept``). None when no
    duration is said, one equals the threshold, they disagree, or the reply is about someone else."""
    asked = _question_threshold(c.item)
    if asked is None or _other_voice(c.toks):
        return None
    limit, two_part = asked
    said = _said_minutes(c.toks)
    if not said:
        return None
    below = [m < limit or (m == limit and b < 0) for m, b in said]
    above = [m > limit or (m == limit and b > 0) for m, b in said]
    if all(below):
        return Understood("no", c.text.strip(), "needs_check", end_check=True)
    if all(above) and not two_part:
        return Understood("yes", c.text.strip(), "needs_check", end_check=True)
    return None


def threshold_words_kept(item: ItemTerms, text: str) -> bool:
    """Sim review r16 M1: the reply answers a threshold question with a stated duration
    (``_threshold_reading``): the booth keeps the patient's words with the answer as a note."""
    words = [t for t in tokens(text) if t != "?"]
    return bool(words) and _threshold_reading(_Ctx(item, text, words)) is not None


#: Sim review r16 C1: fatigue words (folded word starts): tiredness is another complaint, never the
#: drowsiness or confusion flag's yes (``item_vocab.YES_CUES``: "yorgun" holds none of its cues).
_FATIGUE_STEMS = ("yorgun", "yorul", "halsiz", "bitkin", "dermansiz", "takatsiz")


def _red_flag_yes_guard(
    c: _Ctx, found: list[Understood], abstain: Abstain | None
) -> tuple[list[Understood], Abstain | None]:
    """Sim review r16 C1: a red flag's yes read with no explicit yes word and none of the flag's cues
    said (``_red_flag_cue_said``) is kept only when it is the item's own affirmation:

    * a reply that also says the item's own words are fine ("yorgun var ama kafa iyi") abstains
      (``mixed_parts``): neither a yes nor a no;
    * a "var" or a verb that goes with a fatigue word ("yorgun var", "halsizim") and with no word of the
      item is another complaint: no reading, the booth asks again."""
    if _said_yes_word(c.toks) or _red_flag_cue_said(c):
        return found, abstain
    labels = list(c.item.labels)
    if _fine_spans(c.toks, c.item.item_id, labels)[0]:
        return [], "mixed_parts"
    fatigue = any(w.startswith(_FATIGUE_STEMS) for w in c.toks)
    named = any(_names_item(w, c.item.item_id, labels) for w in c.toks if not w.startswith(_FATIGUE_STEMS))
    if fatigue and not named:
        return [], abstain
    return found, abstain


def _site_reply(item: ItemTerms, words: Sequence[str], text: str) -> list[Understood]:
    """A reply to a site item's own question read with the body-site table ("dizim", "gotum", "sağ
    bacağım", "iki elimde" to "Ağrınız nerede?"): the codes the sites give, always checked with the
    patient. A generic symptom word alone names no site; an ambiguous form ("kalçam", "arkam") gives
    nothing (the question is asked again or settled). Live bug 2026-12-12."""
    from .body_sites import load_body_sites

    table = load_body_sites()
    if item.item_id not in table.site_items() or _has_kin(words) or reported_speech(words):
        return []
    symptoms = table.symptoms_in(words)
    hits = [h for h in table.sites_in(words) if symptoms or not h.near]
    hits = [h for h in hits if not _site_denied(h, hits, words, symptoms)]
    values = table.item_values(item.item_id, hits, item.options)
    if item.kind == "single_choice" and len(values) != 1:
        return []
    return [Understood(v, text.strip(), "needs_check") for v in values]


#: Form audit 2026-12-24 (C-FORM item 1): words that deny the site before them ("başım değil", "başımda
#: ağrı yok") and a negated verb ("başım ağrımıyor", "ağrımıyo"), folded.
_SITE_DENIAL_WORDS = frozenset("degil yok".split())
_NEGATED_VERB = re.compile(r"^\w*?m[iu]yo(?:r\w*)?$")


def _site_denied(hit: Any, hits: Sequence[Any], words: Sequence[str], symptoms: Sequence[Any]) -> bool:
    """Form audit 2026-12-24 (C-FORM item 1): whether the reply denies the site ``hit`` names ("başım
    ağrımıyor, kalçam ağrıyor" never puts the pain in the head; "başımda ağrı yok"; "başım değil"). Only the
    words after the site up to the next site count, and only until the first word that says the pain is
    there: "başım ağrıyor, başka yerde yok" keeps the head."""
    pain_at = {i for _c, i in symptoms}
    end = min((h.start for h in hits if h.start >= hit.end), default=len(words))
    for k in range(hit.end, end):
        w = words[k]
        if w.startswith(("baska", "diger")):
            return False  # "başım, başka yer yok": the rest is about other places (r14 m10)
        if w in _SITE_DENIAL_WORDS or _NEGATED_VERB.match(w):
            return True
        if k in pain_at or w in ("var", "vardi"):
            return k + 1 < end and words[k + 1] in _SITE_DENIAL_WORDS
    return False


_SITE_YES_AMOUNT = frozenset("biraz az azcik cok".split())
_SITE_YES_GLUE = frozenset(
    "biraz az azcik cok en de da hep sag sol iki her ve orasi orada orda ortasi su bu".split()
)


def _site_yes(item: ItemTerms, words: Sequence[str], text: str) -> list[Understood]:
    """Sim round 10 (m7): the site alone, maybe with "biraz", to a site-specific pain question ("karın,
    biraz" to "Karnınızda ağrı var mı?") is a yes, always checked with the patient. Only a clause that
    says nothing but the site, a symptom word and glue: a negation, a relative or any other word gives
    nothing (the question is asked again)."""
    from .body_sites import load_body_sites

    table = load_body_sites()
    if item.item_id not in table.site_items() or _has_kin(words) or reported_speech(words):
        return []
    hits = table.sites_in(words)
    if not hits or table.item_values(item.item_id, hits, ("yes",)) != ["yes"]:
        return []
    symptoms = table.symptoms_in(words)
    used = {k for h in hits for k in range(h.start, h.end)} | {i for _c, i in symptoms}
    if any(k not in used and w not in _SITE_YES_GLUE for k, w in enumerate(words)):
        return []
    if not symptoms and not any(w in _SITE_YES_AMOUNT for w in words):
        return []  # a bare "karnım" is not a yes (a verbless item term, sim review r3)
    return [Understood("yes", text.strip(), "needs_check")]


# Restatement (owner, 2026-12-12: "dedim ya gotum agriyo diye basta" to "Size daha önce şeker hastalığı
# olduğu söylendi mi?"): a reply that only says the complaint was told before answers nothing. It is read
# as ``PREMISE_DENIED`` with no denied premise (``Premise.denied`` None), so the booth acknowledges it and
# asks the same question again (never a "not understood", never an answer: P9); the restated words are
# read again by the story rules (new told facts, P2). Doctor panel section 5, D1/D5/D6.
_RESTATEMENT_GLUE = frozenset(
    "diye basta bastan en once onceden demin az zaten daha simdi size sana ben benim hani iste ki".split()
)


def _restatement(item: ItemTerms, words: Sequence[str], text: str) -> Premise | None:
    """``Premise(None, said)`` when the reply says a complaint was told before ("dedim ya gotum agriyo
    diye basta", "başta söyledim, dizim ağrıyor") and nothing else; None for anything that may answer
    the question (a yes/no word, the item's own term, a relative, any other word)."""
    from .body_sites import load_body_sites

    if item.kind == "free_text" or not any(w in _PREMISE_SAID for w in words):
        return None
    table = load_body_sites()
    if item.item_id in table.site_items() and item.kind in _CHOICE_KINDS:
        return None  # "gotum dedim ya" to "Ağrınız nerede?" is the answer (``_site_reply``)
    hits = table.sites_in(words)
    # "belim değil karnım dedim": a site moved, not a no (the "değil" right after a site, another after).
    moved = {
        h.end
        for h in hits
        if h.end < len(words) and words[h.end] == "degil" and any(o.start > h.end for o in hits)
    }
    no_words = [w for k, w in enumerate(words) if w in _YES_WORDS | _NO_WORDS and k not in moved]
    if _has_kin(words) or reported_speech(words) or no_words:
        return None
    if item.item_id and _term_score(item.item_id, item.labels, words):
        return None
    if any(_label_word(w, item.labels) for w in words):
        return None
    symptoms = table.symptoms_in(words)
    if not hits and not symptoms:
        return None
    used = {k for h in hits for k in range(h.start, h.end)} | {i for _c, i in symptoms} | moved
    glue = _PREMISE_GLUE | _PREMISE_SAID | _RESTATEMENT_GLUE | _SITE_GLUE_U
    if any(k not in used and w not in glue for k, w in enumerate(words)):
        return None
    said = [w for k, w in enumerate(words) if k in used]
    return Premise(None, " ".join(said))


_SITE_GLUE_U = frozenset("biraz cok de da ve ile var vardi hep sag sol iki her".split())


# Word tables are written in plain spelling; compare them in the same folded form as the input
# ("половиной" → "половинои", "أسبوع" → "اسبوع").
def _f(word: str) -> str:
    return " ".join(tokens(word))


_UNITS_W = {_f(k): v for k, v in _UNITS_W.items()}
_TEENS_W = {_f(k): v for k, v in _TEENS_W.items()}
_TENS_W = {_f(k): v for k, v in _TENS_W.items()}
_HUNDRED = {_f(k) for k in _HUNDRED}
_HALF_WORDS = {_f(k): v for k, v in _HALF_WORDS.items()}
_ONE_AND_HALF = {_f(k) for k in _ONE_AND_HALF}
_PLUS_HALF = {_f(k) for k in _PLUS_HALF}
_FEW = {_f(k) for k in _FEW}
_COUPLE = {_f(k) for k in _COUPLE}
_EVERY = {_f(k) for k in _EVERY}
_UNIT_WORDS = {_f(k): v for k, v in _UNIT_WORDS.items()}
_RELATIVE = [(tuple(tokens(" ".join(p))), u, a, lo, hi) for p, u, a, lo, hi in _RELATIVE]
_YES = [_f(w) for w in _YES]
_NO = [_f(w) for w in _NO]
_YES_WORDS = frozenset(_YES) | {"hi"}  # "hı hı"
_NO_WORDS = frozenset(_NO)
_UNKNOWN_PHRASES = tuple(tuple(tokens(" ".join(p))) for p in _UNKNOWN_PHRASES)
_HEDGE_PHRASES = tuple(tuple(tokens(" ".join(p))) for p in _HEDGE_PHRASES)


#: Sim review r21 C11: to the urinary retention question, little urine passing ("çok az geliyo, damla
#: damla", "yapabiliyorum ama az"): the low urine output red flag is told (a pending reply fact the
#: patient is asked to check next, never triage by itself, P2). Folded words; "az önce" is a time.
_LOW_URINE_VERB = re.compile(r"^(?:geli|gel[iy]|cik[iı]y|cik[ai]|yap|akiy|ak[ia])\w*$")
_LOW_URINE_NOT = frozenset({"once", "kalsin", "kaldi", "daha"})


def low_urine_said(text: str) -> bool:
    """Does the reply say the urine is little ("damla damla", "az geliyor", "çok az", "ama az")? Never a
    reply that denies it ("az değil") or a time ("az önce")."""
    words = tokens(text)
    if any(w in {"degil", "degildi"} for w in words):
        return False
    for k, w in enumerate(words):
        if w == "damla" and k + 1 < len(words) and words[k + 1] == "damla":
            return True
        if w != "az" or (k + 1 < len(words) and words[k + 1] in _LOW_URINE_NOT):
            continue
        before = words[k - 1] if k > 0 else ""
        after = words[k + 1] if k + 1 < len(words) else ""
        if before in {"cok", "ama", "pek", "biraz"} or _LOW_URINE_VERB.match(after) or not after:
            return True
    return False


#: Pack revision 22 (sign-off item SC2, sim review r24 S4): the words of urine ("idrarı", "çişim", "sidik").
_URINE_WORD = re.compile(r"^(?:idrar|cis|sidi[gk])\w*$")
#: The urine word, then "yapmıyor / yapmadı / yapamıyor" (no urine passed).
_NO_URINE_VERB = re.compile(r"^yap(?:mad|miy|mi$|maz|ami|amad)\w*$")


def low_urine_named(text: str) -> bool:
    """Pack revision 22 (sign-off item SC2): does a reply to another question say little or no urine *and*
    name the urine ("çişi de az yapıyo", "idrarı damla damla", "hiç idrar yapmadı")? For internal
    medicine, whose reduced-urine red flag ``low_urine`` is asked with a fever or a confusion: a clause
    with no urine word ("sporu az yapıyor") never tells it. Never a denial ("çişi az değil")."""
    words = tokens(text)
    if not any(_URINE_WORD.match(w) for w in words):
        return False
    if any(w in {"degil", "degildi"} for w in words):
        return False
    if low_urine_said(text):
        return True
    return any(
        _URINE_WORD.match(w) and k + 1 < len(words) and _NO_URINE_VERB.match(words[k + 1])
        for k, w in enumerate(words)
    ) or any(w.startswith("azal") and not tr_negative_verb(w) for w in words)


# --------------------------------------------------------------------------- round 25

#: Sim review r25 U1: where a signed red-flag question joins two parts ("… az çiş yapıyor mu, ya da ağzı
#: çok kuru …?"). Folded.
_EITHER = re.compile(r",?\s+(?:ya\s+da|yada|yahut|veya|veyahut)\s+")
#: Words of a question part that say nothing of its own (degree, time, a bare "var/olur", the particle).
_PART_SKIP = frozenset(
    "her cok daha pek bir hic son ve ile gibi kadar var yok oldu oluyor olur olan mi mu misin musun misiniz "
    "musunuz".split()
)
#: A part is said with this many of its own word starts in one clause.
_PART_WORDS = 2


def _either_parts(item: ItemTerms) -> list[dict[str, bool]]:
    """U1: the parts of a two-part red-flag yes/no question, each as {word start: negated in the
    question}; a part with fewer than two own words is left out. Empty for any other item."""
    if not item.red_flag or item.kind != "yes_no":
        return []
    pieces = _EITHER.split(fold(item.question))
    if len(pieces) < 2:
        return []
    parts: list[dict[str, bool]] = []
    for piece in pieces:
        part: dict[str, bool] = {}
        for w in tokens(piece):
            if w == "?" or w in _PART_SKIP or w.startswith("zaman") or w.isdigit():
                continue
            part.setdefault(w[:3], bool(_TR_NEG_VERB(w)))
        if len(part) >= _PART_WORDS:
            parts.append(part)
    return parts


def _part_hits(part: dict[str, bool], clause: Sequence[str]) -> set[str]:
    return {stem for stem in part if any(w.startswith(stem) for w in clause)}


def _opposite_said(part: dict[str, bool], clause: Sequence[str]) -> bool | None:
    """Revision 24 W5: the clause names a signed opposite of the part's own word with its subject ("ağzı
    da ıslak" to "ağzı çok kuru"): True when said, False when said and negated ("ağzı ıslak değil"),
    None when not said."""
    for stem, (subject, opposite) in item_vocab.R25_PART_OPPOSITES.items():
        if (
            stem in part
            and any(w.startswith(subject) for w in clause)
            and any(w.startswith(opposite) for w in clause)
        ):
            return not any(
                w in _NOT_WORDS or w in _NONE_WORDS or w in _NO_WORDS or _TR_NEG_VERB(w) for w in clause
            )
    for stem, subject, verbs in item_vocab.R28_PART_OPPOSITES:  # revision 28 (decision 128): L2
        said = any(w in subject for w in clause) and any(w.startswith(verbs) for w in clause)
        if stem in part and said:
            return not any(
                w in _NOT_WORDS or w in _NONE_WORDS or w in _NO_WORDS or _TR_NEG_VERB(w) for w in clause
            )
    return None


def _clause_denies(part: dict[str, bool], clause: Sequence[str]) -> bool:
    """A word of the clause denies: a fine word, "değil/yok/hayır", or a negative verb that is not the
    question's own negated word ("gözyaşı gelmiyor" asks a "gelmiyor"); or a signed opposite of the part
    (W5), never negated."""
    opposite = _opposite_said(part, clause)
    if opposite is not None:
        return opposite
    for w in clause:
        if w in _FINE_WORDS or w in _NOT_WORDS or w in _NONE_WORDS or w in _NO_WORDS:
            return True
        if _TR_NEG_VERB(w) and not any(neg and w.startswith(stem) for stem, neg in part.items()):
            return True
    return False


def _either_reading(item: ItemTerms, text: str) -> str | None:
    """U1: "yes" when a clause affirms one part of a two-part red flag with two of that part's own words
    ("bugün az yaptı" under "… az çiş yapıyor mu, ya da …"; the subject may be elided), "no" when every
    part is denied ("çişi normal, ağzı kuru değil", W5 "çişi normal, ağzı da ıslak"), "unread" for a
    negated signed opposite ("ağzı ıslak değil": no reading, asked again), else None. Never with a
    question, an "I don't know", a relative or reported speech: those are read as before."""
    parts = _either_parts(item)
    words = [t for t in tokens(text) if t != "?"]
    if not parts or not words or "?" in text or _has_kin(words) or reported_speech(words):
        return None
    if any(w in _QUESTION_PARTICLES or w.startswith("bilm") for w in words):
        return None
    clauses = _clauses(_marked(words, text))
    for clause in clauses:
        for part in parts:
            if len(_part_hits(part, clause)) >= _PART_WORDS and not _clause_denies(part, clause):
                return "yes"
    if any(_opposite_said(part, c) is False for c in clauses for part in parts):
        return "unread"
    denied = [any(_part_hits(part, c) and _clause_denies(part, c) for c in clauses) for part in parts]
    return "no" if all(denied) and len(denied) == len(_EITHER.split(fold(item.question))) else None


#: D1: words that say "now" or "actually" beside an insisted pain denial ("başım ağrımıyor ki aslında").
_NOW_GLUE = frozenset({"aslinda", "artik"})
_NOW_PAIRS = (("su", "an"), ("su", "anda"))


def _without_now(words: Sequence[str], text: str) -> tuple[list[str], str]:
    """``words`` and a text (clause breaks kept) without "aslında", "artık", "şu an(da)" (D1)."""
    marked = _marked(words, text)
    out: list[str] = []
    skip = 0
    for k, w in enumerate(marked):
        if skip:
            skip -= 1
            continue
        if w in _NOW_GLUE:
            continue
        if any(tuple(marked[k : k + 2]) == pair for pair in _NOW_PAIRS):
            skip = 1
            continue
        out.append(w)
    if len(out) == len(marked):
        return list(words), text
    clauses = _clauses(out)
    return [w for cl in clauses for w in cl], ". ".join(" ".join(cl) for cl in clauses)


#: D2: the recent-injury question, the only item revision 24 signed W4 for (sim review r26 N2: never the
#: fainting question, "Düşmeden önce bayıldınız mı …?").
_INJURY_ITEM = "recent_injury"
#: D4: the bare negative aorist of taking medicines ("içmem"), alone or with "ilaç" and glue.
_TAKE_NONE = frozenset({"icmem", "icmeyiz"})


def _injury_said(item: ItemTerms, text: str, words: Sequence[str]) -> bool:
    """D2, revision 24 W4: the reply to an injury question names an injury with an affirmed verb ("ayağım
    burkuldu", "maçta sakatlandım", "kapıya çarptım"); never a question, an "I don't know", a relative's
    injury or someone else's words. Only the recent-injury question (sim review r26 N2)."""
    if item.item_id != _INJURY_ITEM:
        return False
    if "?" in text or _has_kin(words) or reported_speech(words):
        return False
    if any(w in _QUESTION_PARTICLES or w.startswith("bilm") for w in words):
        return False
    return any(w.startswith(item_vocab.R25_INJURY_VERBS) and not _TR_NEG_VERB(w) for w in words)


def _fall_only_denied(item: ItemTerms, words: Sequence[str]) -> bool:
    """Sim review r27 N9: a bare "düşmedim" ("yok düşmedim", "düşmedim ki") to "Bu şikâyet bir düşme,
    çarpma ya da kazadan sonra mı başladı?" denies the fall only, never the blow or the accident: a "no"
    the patient checks, never a confident one. Only the recent-injury question."""
    if item.item_id != _INJURY_ITEM:
        return False
    rest = [w for w in words if w not in _LEAD_NO and w not in _GLUE and w not in _FILLERS]
    return (
        bool(rest)
        and all((w.startswith("dus") and _TR_NEG_VERB(w)) or w in {"ki", "hic", "ben"} for w in rest)
        and any(w.startswith("dus") for w in rest)
    )


def fall_only_denied(item_id: str, text: str) -> bool:
    """Sim review r28 (N9 remainder): ``text`` to the recent-injury question is a bare fall denial
    ("düşmedim", "yok düşmedim ki"): it denies a fall only, never a sprain or a blow the story told (the API
    keeps that told injury and asks again)."""
    words = [t for t in tokens(text) if t != "?"]
    return _fall_only_denied(ItemTerms(item_id=item_id, kind="yes_no"), words)


def injury_denied(text: str) -> bool:
    """Sim review r29 S1: ``text`` denies the injury itself with a signed recent-injury verb (revision 24 W4,
    ``item_vocab.R25_INJURY_VERBS``) in the signed negative ("burkmadım", "incinmedi", "çarpmadım",
    "sakatlanmadım", "incitmedim"), never a fall ("düşmedim" denies the fall only,
    :func:`fall_only_denied`)."""
    words = [t for t in tokens(text) if t != "?"]
    return any(w.startswith(item_vocab.R25_INJURY_VERBS) and _TR_NEG_VERB(w) for w in words)


def _in_waves(item: ItemTerms, words: Sequence[str]) -> bool:
    """D5 (r24 S10, revision 24 W3): "dalga dalga geliyo" to "Ağrınız sürekli mi, yoksa gelip gidiyor mu?" is
    the coming-and-going option; never denied ("dalga dalga gelmiyo, hep aynı") nor beside "hep aynı"
    ("dalga dalga geliyo hep ayni" says both: no reading, asked again)."""
    if item.item_id != _SAME_ITEM or "aralikli" not in item.options:
        return False
    if any(w == "hep" and nxt == "ayni" for w, nxt in zip(words, words[1:], strict=False)):
        return False
    return any(
        w == "dalga" and words[k + 1] == "dalga" and not any(_TR_NEG_VERB(x) for x in words[k + 2 :])
        for k, w in enumerate(words[:-1])
    )


def _r25(
    item: ItemTerms, text: str, got: Understanding, answered: Sequence[ItemTerms] = (), lexicon: Any = None
) -> Understanding:
    """The round-25 rules over the reading ``got`` (``test_r25_reader``): U1 two-part red flags, D2 an
    injury verb a checked "yes" to the recent-injury question (W4), D5 "dalga dalga" (W3), D4 the answer
    beside "why" and the bare "içmem"."""
    if got.corrects_item is not None or got.premise is not None:
        return got
    words = [t for t in tokens(text) if t != "?"]
    if got.intent == "why_asked" and not got.candidates and item.kind == "yes_no" and words:
        said = _intent_at(words, item.labels)
        if said is not None and said[0] == "why_asked":
            rest, rest_text = _without_span(words, text, said[1], said[2])
            sub = understand(item, rest_text, answered, lexicon) if rest else Understanding()
            if sub.intent is None and [u.value for u in sub.candidates] in (["yes"], ["no"]):
                answer = replace(sub.candidates[0], quote=text.strip(), confidence="needs_check")
                return Understanding(candidates=(answer,), intent=got.intent)
        return got
    if got.intent is not None:
        return got
    values = [u.value for u in got.candidates]
    either = _either_reading(item, text) if got.abstain is None and values in ([], ["no"]) else None
    if either == "yes" or (either == "no" and not values):
        return Understanding(candidates=(Understood(either, text.strip(), "needs_check"),))
    if either == "unread":
        return replace(got, candidates=())
    if values in ([], ["no"]) and got.abstain in (None, "episodic") and _injury_said(item, text, words):
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
    if values == ["no"] and _fall_only_denied(item, words):
        # Sim review r27 N9: the fall alone denied: a "no" for the patient's check, never confident.
        return replace(got, candidates=(replace(got.candidates[0], confidence="needs_check"),))
    if not got.candidates and got.abstain is None and _in_waves(item, words):
        return Understanding(candidates=(Understood("aralikli", text.strip(), "needs_check"),))
    if (
        not got.candidates
        and got.abstain is None
        and item.item_id in _REGULAR_USE_ITEMS
        and any(w in _TAKE_NONE for w in words)
        and all(
            w in _TAKE_NONE or w.startswith("ilac") or w in _FILLERS or w in {"ben", "ki", "hic"}
            for w in words
        )
    ):
        return Understanding(candidates=(Understood("no", text.strip(), "needs_check"),))
    return got


# --------------------------------------------------------------------------- on-site round 17 (style)

#: On-site round 17 (slang, off-topic, angry, elderly and "historian" patients): the words of a colloquial
#: denial ("olmaz öyle şey", "öyle şey olmaz", "yok öyle bir şey", "hiç olmadı", "katiyen", "asla", "yok
#: canım"). A reply made only of them (and fillers) is a checked "no"; "öyle" in it is never the yes word.
#: Folded. "ne alakası var" stays the "why are you asking?" intent (it asks, it does not deny).
_DENIAL_WORDS = frozenset(
    "olmaz olmadi olmamisti olmamis yok yoktur hayir hayr asla katiyen katiyyen kesinlikle hic hicbir "
    "oyle boyle sey bisey birsey bisi bir bi canim yahu be ki da de ne gezer munasebet efendim".split()
)
#: At least one of these makes the words a denial ("öyle bir şey" alone is no answer).
_DENIAL_HEADS = frozenset(
    "olmaz olmadi olmamisti olmamis yok yoktur hayir hayr asla katiyen katiyyen".split()
)
#: "ne gezer", "ne münasebet": a denial only as the pair ("ne" alone asks).
_DENIAL_PAIRS = (("ne", "gezer"), ("ne", "munasebet"))
#: "kesinlikle" alone affirms ("kesinlikle var"): a denial word only beside a head.
_DENIAL_NEEDS_HEAD = frozenset({"kesinlikle", "hic", "hicbir", "ne", "gezer", "munasebet"})
#: "doğru dürüst" (properly, "çalışmıyordu doğru dürüst"): an idiom, never the yes word "doğru".
_IDIOM_PAIRS = (("dogru", "durust"),)


def _denial_words(words: Sequence[str]) -> list[str]:
    return [w for w in words if w not in _FILLERS and w != "?"]


def slang_denial(text: str) -> bool:
    """On-site round 17: the whole reply is a colloquial denial ("olmaz öyle şey", "yok öyle bir şey",
    "katiyen", "ne gezer"): every word a denial word or a filler, and a denial head among them. Never a
    reply with any other word ("olmaz öyle şey, ağrıyor tabii" is not one), a "?" or a question
    particle ("olur mu öyle şey" stays the side question it was)."""
    if "?" in text:
        return False
    words = _denial_words(tokens(text))
    if not words or any(w not in _DENIAL_WORDS for w in words):
        return False
    pairs = {k for a, b in _DENIAL_PAIRS for k in range(len(words) - 1) if (words[k], words[k + 1]) == (a, b)}
    heads = any(w in _DENIAL_HEADS for w in words) or bool(pairs)
    such = any(w in _SUCH for w in words) and any(w in _THING for w in words)
    if not heads or not (any(w in _SLANG_HEADS for w in words) or such):
        return False  # "hayır", "yok", "hiç olmadı": the reader's own no words, read as before
    # "ne" / "gezer" / "münasebet" only as their pair.
    loose = {"ne", "gezer", "munasebet"}
    paired = pairs | {k + 1 for k in pairs}
    return all(w not in loose or k in paired for k, w in enumerate(words))


#: The slang of a denial: one of these in the opening run of denial words makes it a phrase of its own
#: ("olmaz öyle şey, …", "katiyen, …"); a lone "yok" / "hayır" before other words is read as before.
_SLANG_HEADS = frozenset("olmaz asla katiyen katiyyen canim yahu gezer munasebet".split())
_SUCH = frozenset({"oyle", "boyle"})
_THING = frozenset({"sey", "bisey", "birsey", "bisi"})


def _slang_rest(text: str) -> str:
    """The words after an opening colloquial denial phrase ("olmaz öyle şey, çok öksürüyorum" → "çok
    öksürüyorum"); "" when the reply opens with none or nothing follows it. The phrase is the first
    clause, a :func:`slang_denial` with a slang head ("olmaz", "katiyen", …) or "öyle/böyle … şey"."""
    if "?" in text:
        return ""
    parts = re.split(r"[;:!\n]+|[.,](?!\d)", text.strip(), maxsplit=1)
    if len(parts) < 2 or not slang_denial(parts[0]):
        return ""
    head = set(tokens(parts[0]))
    if not (head & _SLANG_HEADS or (head & _SUCH and head & _THING)):
        return ""
    return parts[1].strip()


#: Time, degree, pronoun and particle words: no content of their own in a narrative.
_NARRATIVE_FRAME = frozenset(
    "dun bugun yarin gecen evvelsi once sonra simdi zaman o bu su sey aksam sabah gece oglen hafta ay "
    "yil sene gun eskiden bazen biraz cok az hafif epey baya bayagi fazla pek gayet ben sen biz siz onlar "
    "bizim sizin onun benim senin bana sana bize size mi mu ki de da ise ile ve veya gibi kadar icin "
    "falan filan ama fakat ancak hep her hic daha en oyle boyle soyle baska".split()
)
#: Numbers, counts and hedges ("üç dört ay", "ilk kez", "galiba"): an answer's words, never content.
_COUNTING = frozenset(
    "bir bi iki uc dort bes alti yedi sekiz dokuz on yirmi otuz kirk elli yuz bin birkac kac ilk son kez "
    "kere defa sefer galiba herhalde sanirim sanki belki".split()
)


def _counting(w: str) -> bool:
    return w in _COUNTING or w in _HALF_WORDS or w in _FEW


#: On-site round 17 (site texts): a time word with a case ending ("sabaha kadar sürdü", "akşamdan"), "it
#: lasted" ("sürdü") and the patient's earlier visit ("geldiğimde", the typo "gelişimde") frame a narrative;
#: none is a symptom word ("öksürük iki hafta sürdü" still names the cough).
_NARRATIVE_TIME = re.compile(
    r"^(?:(?:sabah|aksam|gece|oglen|ogle)(?:a|e|ya|ye|tan|ten|dan|den|ta|te|da|de|leyin)"
    r"|sur(?:du|mustu|mus|uyordu))$"
)
_NARRATIVE_VISIT = re.compile(r"^gel(?:dig|is)(?:im|imiz)de$")
_NARRATIVE_PRONOUNS = frozenset("bizim sizin benim senin onun onlarin".split())
#: A first-person word ("gittim", "gözüm", "numaram", "görüyorum", "yaşadık"): the patient tells of
#: themselves, so the reply is never set aside as a narrative about something else. Broad on purpose.
_FIRST_PERSON_END = re.compile(r"(?:[iu]m|[ae]m|om|[iu]z|d[iu]k|t[iu]k|[iu]m[iu]z|yim|yum)$")
#: The answer particles that, opening a clause, put it in the answer slot ("Evet, …", "Yok, …").
_SLOT_PARTICLES = frozenset(
    "evet evt eet aynen tabii tabi elbette hayir hayr yok yoo yo var olmaz olmadi asla katiyen".split()
)


def _polarity_word(w: str) -> bool:
    return w in _YES_WORDS or w in _NO_WORDS or (w.isascii() and len(w) >= 6 and bool(_TR_NEG_VERB(w)))


#: The stray Turkish polarity words of a narrative ("vardı", "yoktu", "doğru", a negated verb such as
#: "çalışmıyordu"); never "oldu" / "oluyor" ("bi ay oldu galiba" is a duration) nor another language.
_NARRATIVE_POLARITY = frozenset(
    "var vardi vardir varmis yok yoktu yoktur yokmus degil degildi dogru evet hayir olmadi".split()
)


def _narrative_polarity(w: str) -> bool:
    return w in _NARRATIVE_POLARITY or (
        w.isascii() and len(w) >= 6 and bool(_TR_NEG_VERB(w)) and w not in _NO_WORDS
    )


def _clause_words(text: str) -> list[list[str]]:
    out = []
    for part in re.split(r"[;:!?\n]+|[.,](?!\d)|\b(?:ama|fakat|ancak|lakin)\b", text):
        words = [t for t in tokens(part) if t != "?"]
        if words:
            out.append(words)
    return out


def _medical_stems() -> frozenset[str]:
    """Every symptom stem of four letters or more the reader knows of any item (synonyms, cues, red-flag
    cues, reply cues): a word starting with one is never "something else" in a narrative."""
    global _MEDICAL
    if _MEDICAL is None:
        tables = (
            item_vocab.ITEM_SYNONYMS,
            item_vocab.CUE_STEMS,
            item_vocab.RED_FLAG_CUES,
            item_vocab.REPLY_SYMPTOM_CUES,
            item_vocab.YES_CUES,
        )
        _MEDICAL = frozenset(
            stem
            for table in tables
            for phrases in table.values()
            for p in phrases
            for stem in p
            if len(stem) >= 4
        )
    return _MEDICAL


_MEDICAL: frozenset[str] | None = None


def _medical(w: str, item: ItemTerms) -> bool:
    if _names_item(w, item.item_id, item.labels) or w.startswith(_SYMPTOM_VERB_STEMS):
        return True
    if any(w.startswith(c) for cues in (*item.cues, *item.deny_cues, *item.deny_findings) for c in cues):
        return True
    return w.startswith(tuple(_medical_stems()))


def off_topic_narrative(item: ItemTerms, text: str) -> bool:
    """On-site round 17: a narrative about something else entirely, whose "var" / "yok" / "doğru" is no
    answer to the yes/no question ("dün bizim sokakta düğün vardı", "o zaman da çalışmıyordu doğru
    dürüst"). All of: a yes/no item; no number, "?" or relative; no word of the item, its cues, any
    symptom stem the reader knows, a body site or a first-person word anywhere; and every clause with a
    polarity word has it outside the answer slot: the clause does not open with an answer particle and
    says at least two content words of something else beside it ("dün akşam vardı", "kan yok, katran
    gibi" are answers). The booth then says the off-topic line and asks again; never an answer."""
    if item.kind != "yes_no" or re.search(r"\d", text) or "?" in text:
        return False
    if loss_of_function_said(item, text):
        return False  # P0 #463: "sabahtan beri çişi yok" says the red flag itself
    clauses = _clause_words(text)
    words = [w for c in clauses for w in c]
    if not words or not any(_narrative_polarity(w) for w in words) or has_kin(words):
        return False
    if any(_CHILD_WORD.match(w) for w in words):
        return False  # Sign-off r23: "oğlumda epilepsi var" to the children's health question is an answer
    from .body_sites import load_body_sites

    table = load_body_sites()
    if table.symptoms_in(words) or table.sites_in(words):
        return False
    for w in words:
        frame = w in _NARRATIVE_POLARITY or w in _YES_WORDS or w in _NO_WORDS or w in _NARRATIVE_FRAME
        frame = frame or bool(_NARRATIVE_TIME.match(w) or _NARRATIVE_VISIT.match(w))
        if not frame and _medical(w, item):
            return False  # ("olmadı" is no word of "… bayılacak gibi olma", nor "geçen" of "gece")
        if (
            w not in _NARRATIVE_PRONOUNS
            and len(w) >= 3
            and _FIRST_PERSON_END.search(w)
            and w not in _NARRATIVE_FRAME
        ):
            return False
    for clause in clauses:
        if not any(_narrative_polarity(w) for w in clause):
            continue
        bare = [w for w in clause if w not in _GLUE and w not in _FILLERS and w not in _NARRATIVE_FRAME]
        if not bare or bare[0] in _SLOT_PARTICLES:
            return False  # "Var, dün …", "Hayır, …": the answer slot
        idiom = {
            k + d
            for x, y in _IDIOM_PAIRS
            for k in range(len(clause) - 1)
            if (clause[k], clause[k + 1]) == (x, y)
            for d in (0, 1)
        }
        content = [
            w
            for k, w in enumerate(clause)
            if k in idiom
            or not (
                _polarity_word(w)
                or _narrative_polarity(w)
                or w in _GLUE
                or w in _FILLERS
                or w in _NARRATIVE_FRAME
                or _counting(w)
            )
        ]
        if len(set(content)) < 2:
            return False  # "dün akşam vardı", "o zaman da yoktu": the polarity with time words only
    return True


def _own_item_word(w: str, item: ItemTerms) -> bool:
    """A word of the item, except "gözlük…" (glasses: "gözlük numaram değişti" says nothing of the eye)."""
    return _names_item(w, item.item_id, item.labels) and not w.startswith(("gozluk", "gozlug"))


#: A change verb ("değişti", "değişik"): the yes of a "değişiklik var mı?" question only when said of the
#: item, never of something else ("gözlük numaram değişti", "ilaçlarım değişti").
_CHANGE_STEM = re.compile(r"^degis")


def _without_stray_change(item: ItemTerms, text: str) -> str:
    """On-site round 17: ``text`` without its clauses that say a change of something else: a change verb
    beside a content word that names nothing of the item and no symptom ("gözlük numaram değişti
    sadece"), not opened by an answer particle ("evet, değişti" is kept). ``text`` itself when none."""
    from .body_sites import load_body_sites

    table = load_body_sites()
    parts = [p for p in re.split(r"[;:!?\n]+|[.,](?!\d)", text) if p.strip()]
    kept = []
    for part in parts:
        words = [t for t in tokens(part) if t != "?"]
        change = [w for w in words if _CHANGE_STEM.match(w) and not _TR_NEG_VERB(w)]
        others = [
            w
            for w in words
            if not _CHANGE_STEM.match(w)
            and w not in _GLUE
            and w not in _FILLERS
            and w not in _NARRATIVE_FRAME
            and not _polarity_word(w)
        ]
        stray = (
            bool(change)
            and bool(others)
            and words[0] not in _SLOT_PARTICLES
            and not any(_own_item_word(w, item) for w in others)
            and not table.symptoms_in(others)
        )
        if not stray:
            kept.append(part.strip())
    return text if len(kept) == len(parts) else ". ".join(kept)


#: The explicit words that open the last sentence whose polarity wins ("… Hayır, bulanıklık yok.").
_LAST_YES = frozenset({"evet", "evt", "eet", "aynen"})
_LAST_NO = frozenset({"hayir", "hayr"})
_SENTENCE_END = re.compile(r"(?<=[.!?;\n])\s+")


def _last_polarity(item: ItemTerms, text: str, answered: Sequence[ItemTerms], lexicon: Any) -> str | None:
    """On-site round 17: the last sentence opens with an explicit "Hayır" / "Evet" and reads that value
    alone ("Altı ay önce … gözlük numaram değişti sadece. Hayır, bulanıklık yok." is a no): that value,
    unless an earlier sentence names the item and reads the other value ("bulanık görüyorum. Hayır,
    bulanıklık yok" says both: None, asked again). The last sentence names the item or says only the
    polarity ("Hayır, yok."); a deliberate abstention of the whole reply is never overturned."""
    sentences = [s for s in _SENTENCE_END.split(text.strip()) if [t for t in tokens(s) if t != "?"]]
    if len(sentences) < 2:
        return None
    last = [t for t in tokens(sentences[-1]) if t != "?" and t not in _FILLERS]
    if not last or (last[0] not in _LAST_YES and last[0] not in _LAST_NO):
        return None
    want = "yes" if last[0] in _LAST_YES else "no"
    rest = [w for w in last[1:] if not _polarity_word(w) and w not in _GLUE]
    if rest and not any(_names_item(w, item.item_id, item.labels) for w in last):
        return None  # "Hayır, bulanıklık yok" to the fever question says nothing of fever
    alone = understand(item, sentences[-1], answered, lexicon)
    if alone.intent is not None or [u.value for u in alone.candidates] != [want]:
        return None
    for said in sentences[:-1]:
        earlier = _without_stray_change(item, said)  # "gözlük numaram değişti" says nothing of the item
        words = [t for t in tokens(earlier) if t != "?"]
        if not any(_own_item_word(w, item) for w in words):
            continue
        before = understand(item, earlier, answered, lexicon)
        if any(u.value not in (want, "unknown") for u in before.candidates):
            return None
    return want


def _s17(
    item: ItemTerms, text: str, got: Understanding, answered: Sequence[ItemTerms] = (), lexicon: Any = None
) -> Understanding:
    """The on-site round-17 rules over the reading ``got`` (``test_site_r17_reader``), yes/no items only:
    a colloquial denial is a checked no (and "öyle" in one is never a yes); a narrative about something
    else is no answer (the caller says the off-topic line); the last explicit polarity wins. When in
    doubt, no reading: the booth asks again, never a guess."""
    if item.kind != "yes_no" or got.corrects_item is not None or got.premise is not None:
        return got
    if got.intent is not None and got.intent != "why_asked":
        return got
    values = [u.value for u in got.candidates]
    if got.intent is None and slang_denial(text):
        if values == ["no"]:
            return got  # "yok öyle bir şey", "asla": read as before
        return Understanding(candidates=(Understood("no", text.strip(), "needs_check"),))
    rest = _slang_rest(text)
    if got.intent is None and got.abstain is None and rest and values != ["no"]:
        # "olmaz öyle şey, …" with more words: the rest read alone decides. Nothing read (or a no) keeps
        # the denial, a checked no; a yes beside it ("olmaz öyle şey, çok öksürüyorum") says both: no
        # reading, asked again (never the keyword reader's "no"). The "öyle" of it is never a yes.
        after = understand(item, rest, answered, lexicon)
        said = [u.value for u in after.candidates]
        if after.intent is None and after.abstain is None and said in ([], ["no"]):
            return Understanding(candidates=(Understood("no", text.strip(), "needs_check"),))
        return Understanding(abstain="mixed_parts")
    if got.intent is None and values and set(values) <= {"yes", "no"} and off_topic_narrative(item, text):
        return Understanding()
    if got.intent is None and values == ["yes"] and (kept := _without_stray_change(item, text)) != text:
        # "gözlük numaram değişti sadece" to "… görmenizde bir değişiklik …?": the change said of something
        # else is no yes. The rest decides only when it reads the yes itself; else asked again.
        rest = understand(item, kept, answered, lexicon) if kept else Understanding()
        if [u.value for u in rest.candidates] == ["yes"] and rest.intent is None:
            return got
        return Understanding()
    if got.intent is None and got.abstain is None and not _says_flag_cue(item, text):
        # Safety property P6: on a red flag, a cue of the flag anywhere in the reply beside a denial is never
        # a "no" ("felç. hayır"): the last polarity wins only when no cue of the flag is said.
        last = _last_polarity(item, text, answered, lexicon)
        if last is not None and values != [last]:
            return Understanding(candidates=(Understood(last, text.strip(), "needs_check"),))
    return got


def _says_flag_cue(item: ItemTerms, text: str) -> bool:
    """Safety property P6 (P0 hotfix): a clause of the reply says one of the red flag's cues (the decision
    table's alerts, ``RED_FLAG_CUES``, ``YES_CUES``), denied or not. False on any other item."""
    if item.red_rule and not item.red_flag:
        # A RED rule's input with no cues of its own (the pre-eclampsia signs): its own words are the cue.
        return any(_own_item_word(w, item) for w in tokens(text))
    if not item.red_flag:
        return False
    cues = _flag_cues(item) + [(stems, True) for stems in YES_CUES.get(item.item_id, ())]
    if not cues:
        return False
    toks = tokens(text)
    return any(
        _cue_spans(cl, stems, ordered) for cl in _clauses(_marked(toks, text)) for stems, ordered in cues
    )


#: Site hotfix (P0, kit line): the explicit affirmations a reply to a red flag may open with ("evet", "var",
#: "oldu", "aynen", "yes", "да", "نعم", …), folded. Never "tamam"/"olur" (an acknowledgement) or "doğru".
_RED_YES_LEAD = frozenset(
    _f(w)
    for w in (
        "evet evt eet ewet eveet eveett aynen tabii tabi tabiki elbette var vardi oldu oluyor "
        "yes yeah yep yup да есть бывает конечно نعم اجل بلى ايوه ايه يوجد"
    ).split()
)
#: "now" words a "not now" may stand beside ("evet, dün oldu ama şimdi yok", "yes yesterday but not now").
_RED_NOW = frozenset(_f(w) for w in "simdi suan artik now сейчас الان".split())
_RED_NOW_AFTER_SU = frozenset({"an", "anda"})
_RED_QUESTION_PARTICLES = frozenset({"mi", "mu", "mii", "muu"})


def _explicit_red_flag_yes(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Site hotfix (P0, kit line), the last rule: a reply to a red flag that opens with an explicit
    affirmation ("evet", "var", "oldu", "evet var", "aynen", "yes", "да", "نعم") is a checked yes, never
    "episodic" or no reading because of a time word or tense ("evet şu an da kanıyor", "evet birden
    konuşamadı", "evet bazen oluyor", "var, geçen hafta"): the booth's red confirmation still applies.

    "Yes, it happened but not now" ("evet dün oldu ama şimdi yok", "yes yesterday but not now") is a
    checked yes too, the stricter reading: no signed decision table says that a past-only event of a red
    flag is not red. Only when nothing else in the reply could make it a no or another answer: no "no" word
    other than one beside a "now" word, no hedge or "bilmiyorum", no question, no one else's words; and only
    when the reading already gives no yes/no/unknown and no intent (a deliberate "other_person",
    "mixed_parts", "question", … abstention stands)."""
    if not (item.red_flag or item.red_rule) or item.kind != "yes_no" or got.intent is not None:
        return got
    if got.candidates or got.abstain not in (None, "episodic", "past_event", "symptom_negation"):
        return got
    if got.corrects_item is not None or got.premise is not None:
        return got
    toks = [t for t in tokens(text) if t not in (",", ".", ";", "!")]
    if (
        not toks
        or toks[0] not in _RED_YES_LEAD
        or "?" in toks
        or any(t in _RED_QUESTION_PARTICLES for t in toks)
    ):
        return got
    if _other_voice(toks) or _phrase_hits(toks, _UNKNOWN_PHRASES) or _phrase_hits(toks, _HEDGE_PHRASES):
        return got
    if any(w in _NEG_HEDGES for w in toks):
        return got
    now = {k for k, w in enumerate(toks) if w in _RED_NOW}
    now |= {k + 1 for k, w in enumerate(toks[:-1]) if w == "su" and toks[k + 1] in _RED_NOW_AFTER_SU}
    pairs = _phrase_spans(toks, _NO_PHRASES)
    # A no word of the item's own signed label ("bleeding that does not stop", "نزيف لا يتوقف") said as
    # the label is the symptom's name, never a denial.
    own = {
        i + d
        for label in item.labels
        if len(lt := [t for t in tokens(label) if t not in (",", ".", "?")]) >= 2
        for i in range(len(toks) - len(lt) + 1)
        if toks[i : i + len(lt)] == lt
        for d in range(len(lt))
    }
    now_no = set()
    for k, w in enumerate(toks):
        if k in own:
            continue
        if w in _NO_WORDS or k in pairs:
            if not any(abs(k - j) <= _NOW_REACH for j in now):
                return got  # "evet ama kanama yok", "evet hiç olmadı": never lifted to a yes
            now_no.add(k)
    # Only the time words may stand in the way: the reply without them (and without a "not now") is a yes,
    # or names the flag's inability ("evet birden konuşamadı"). A signed abstention for another reason
    # stays ("evet hareket ediyor" to reduced movements, a bare "var" to "… daha sık hâle geldi mi?").
    timed = _red_time_spans(toks) | now | now_no
    rest = [w for k, w in enumerate(toks) if k not in timed]
    if any(_ABILITY_NEG.match(w) for w in rest[1:]):
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
    if not timed:
        return got
    content = [
        w for k, w in enumerate(toks) if k and k not in timed and k not in own and w not in _GLUE | _FILLERS
    ]
    if all(_names_item(w, item.item_id, item.labels) for w in content):
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))  # "evet, şu an"
    plain = understand(item, " ".join(rest))
    if plain.intent is not None or [c.value for c in plain.candidates] != ["yes"]:
        return got
    return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))


#: The time words and tenses of a reply to a red flag (folded): "şu an", "birden", "dün", "geçen hafta",
#: "bazen", "now", "suddenly", "вчера", "الان", ….
_RED_TIME_WORDS = frozenset(
    _f(w)
    for w in (
        "simdi suan artik birden aniden dun dunden hala bazen arada arasira sabah aksam gece "
        "now suddenly yesterday still sometimes today сейчас вдруг внезапно вчера иногда сегодня "
        "الان فجاه امس احيانا اليوم"
    ).split()
)
_RED_TIME_PHRASES = tuple(
    tuple(_f(w) for w in p.split())
    for p in (
        "su an",
        "su anda",
        "gecen hafta",
        "bu sabah",
        "ara sira",
        "right now",
        "last week",
        "до сих пор",
    )
)
#: An abilitive negative verb ("konuşamadı", "yutamıyorum", "göremiyorum", "kaldıramadım"): the flag's
#: inability said, a yes beside an explicit "evet".
_ABILITY_NEG = re.compile(r"^\w{2,}y?[ae]m(?:[ae]d[iu]\w*|[iu]yo\w*|[ae]z\w*)$")


def _red_time_spans(toks: Sequence[str]) -> set[int]:
    out = {k for k, w in enumerate(toks) if w in _RED_TIME_WORDS}
    for p in _RED_TIME_PHRASES:
        n = len(p)
        out |= {i + d for i in range(len(toks) - n + 1) if tuple(toks[i : i + n]) == p for d in range(n)}
    return out


def answer_beside_said(item: ItemTerms, text: str) -> bool:
    """On-site round 17 ("Daha önceki doktorum emekli oldu dediler, kim bakacak şimdi?"): the piece of a
    reply said beside a side question answers the item only when it opens with a yes/no word or names the
    item or a symptom ("evet yanıyo, kanser mi bu?"); "doktorum emekli oldu dediler" is about something
    else, and its "oldu" is no yes."""
    words = [w for w in tokens(text) if w not in (",", ".", ";", "!", "?") and w not in _FILLERS]
    if not words:
        return False
    if words[0] in _YES_WORDS or words[0] in _NO_WORDS:
        return True
    if any(_own_item_word(w, item) for w in words):
        return True
    from .body_sites import load_body_sites

    table = load_body_sites()
    return bool(table.symptoms_in(words) or table.sites_in(words))


def _not_known_said(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Pod round (kit 3c): "eskiden de böyleydi. bilmiyorum" to the regular medicines question was a "no",
    and to the smoking question "former". With a not-knowing phrase ("bilmiyorum", ``_UNKNOWN_PHRASES``) in
    the reply, a "no" needs a no word or a negated verb, and an option needs a word of the item or of that
    option beyond time words ("eskiden"); else the reading is "unknown", checked. Yes/no and single-choice
    items only; any other reading (a yes, an intent, an abstention) stands.

    Kit 3e.1 (K3F-FLOW, uroloji): a bare "Bilmiyorum" / "bilmiyom" / "emin değilim" to a red flag or a
    RED-rule input whose question is put in the negative ("… şu anda hiç yapamıyor musunuz?") abstained
    (its "-mi-" read as the question's own negation): a reply of not-knowing words alone is "unknown",
    checked, whatever the reader abstained for (the unknown rule marks the flag at once)."""
    if (
        (item.red_flag or item.red_rule)
        and item.kind == "yes_no"
        and got.intent is None
        and not got.candidates
        and got.abstain in (None, "symptom_negation", "episodic", "past_event")
        and _only_not_known(text)
    ):
        return Understanding(candidates=(Understood("unknown", text.strip(), "needs_check"),))
    if item.kind not in ("yes_no", "single_choice") or got.intent is not None or not got.candidates:
        return got
    toks = [t for t in tokens(text) if t not in ("?", ",", ".", ";", "!")]
    spans = [f for p in _UNKNOWN_PHRASES if (f := _find_phrase(toks, p, True)) is not None]
    if not spans:
        return got
    unknown = {k for a, b, _ in spans for k in range(a, b)}
    values = [u.value for u in got.candidates]
    if item.kind == "yes_no":
        # "bilmiyorum" is no negated verb here, nor "hiç" ("hiç bilmiyorum") or a negative hedge a no word
        rest = [
            w
            for k, w in enumerate(toks)
            if k not in unknown
            and not w.startswith("bilm")  # every "bilmiyorum" of the reply
            and w not in ("hic", "hicbir")
            and w not in _NEG_HEDGES
            and w not in _FILLERS
        ]
        if values != ["no"] or _negations(rest, item.labels) or any(w in _NO_WORDS for w in rest):
            return got
    else:
        if "unknown" in values:
            return got
        said = {
            w
            for w in _option_words(item, [str(v) for v in values])
            if w not in _NARRATIVE_FRAME and not _NARRATIVE_TIME.match(w) and w not in _GLUE
        }
        if any(_names_item(w, item.item_id, item.labels) for w in toks):
            return got
        if any(_word_is(w, o) is not None for w in toks for o in said):
            return got
    return Understanding(candidates=(Understood("unknown", text.strip(), "needs_check"),))


#: Words said to the listener beside a reply ("hiç bilmiyorum evladım", "bilmiyorum doktor bey").
_ADDRESS_WORDS = frozenset(
    "evladim evlat kizim oglum yavrum hocam doktor doktorum bey hanim hemsire hemsirem abi abla "
    "efendim".split()
)


def _only_not_known(text: str) -> bool:
    """Is ``text`` not-knowing words alone ("bilmiyorum", "bilmiyom", "emin değilim", "hiç bilmiyorum
    valla"), beside fillers, "hiç" or a word said to the listener?"""
    toks = [t for t in tokens(text) if t not in ("?", ",", ".", ";", "!")]
    spans = [f for p in _UNKNOWN_PHRASES if (f := _find_phrase(toks, p, True)) is not None]
    if not spans:
        return False
    unknown = {k for a, b, _ in spans for k in range(a, b)}
    rest = [
        w
        for k, w in enumerate(toks)
        if k not in unknown
        and not w.startswith("bilm")
        and w not in ("hic", "hicbir", "ki", "da", "de")
        and w not in _FILLERS
        and w not in _ADDRESS_WORDS
    ]
    return not rest


#: Words a Turkish litotes may carry beside its two negations ("yok değil yani", "olmadı da değil").
_LITOTES_GLUE = frozenset("da de yani hic aslinda valla vallahi ki".split())


def _litotes(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Verifier probe (kit 3e): on a red flag, the Turkish litotes "yok değil", "olmadı değil", "olmuyor
    değil", "hiç olmuyor değil" (a double negative: it is there, it does happen) is a checked yes, never a
    "no"; the tag question "değil mi" ("isn't it?") is no answer. Only a reply of those words alone."""
    if item.kind != "yes_no" or got.intent is not None:
        return got
    red = item.red_flag or item.red_rule
    toks = [t for t in tokens(text) if t not in (",", ".", ";", "!")]
    if "degil" not in toks and "sayilmaz" not in toks:
        return got
    words = [t for t in toks if t not in _LITOTES_GLUE and t != "?"]
    if red and words in (["degil", "mi"], ["degil", "mu"]):
        return Understanding(abstain="question")
    if red and words in _HEDGED_NO and [u.value for u in got.candidates] == ["no"]:
        # Kit 3e.1 (MED-DIRECTOR): "pek sayılmaz" (not really) is a hedge, never a "no" to a red flag.
        return Understanding(candidates=(Understood("unknown", text.strip(), "needs_check"),))
    if len(words) >= 2 and words[-1] in ("degil", "sayilmaz"):
        neg = words[-2]
        before = words[:-2]
        if (neg in ("yok", "olmadi", "olmuyor", "olmuyo") or (neg.isascii() and _TR_NEG_VERB(neg))) and all(
            w in _LITOTES_FRAME or _names_item(w, item.item_id, item.labels) for w in before
        ):
            # "öyle bir şey yok değil", "güçsüzlük yok değil", "yok sayılmaz"; kit 3e.1 (MED-DIRECTOR): on
            # every yes/no item ("yok değil" to the blood-thinner question was a confident no)
            return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
        if not red:
            return got
        if neg in ("yok", "olmadi", "olmuyor", "olmuyo") and [u.value for u in got.candidates] == ["no"]:
            return Understanding()  # a litotes about something else: never a "no", asked again
    return got


#: A hedged no ("pek sayılmaz": not really): unknown on a red flag, never a "no".
_HEDGED_NO = (["pek", "sayilmaz"], ["sayilmaz", "pek"], ["pek", "degil"], ["pek", "yok"])
#: Words that may open a litotes ("öyle bir şey yok değil").
_LITOTES_FRAME = frozenset("oyle boyle bir sey seyler".split())


#: A wish to die said in the patient's words (folded): "yaşamak istemiyorum", "ölmek istiyorum",
#: "kendimi öldürmek istiyorum", "canıma kıymak istiyorum" (never the bare topic word "intihar").
_DEATH_WISH = re.compile(
    r"\byasamak\s+istemiyo\w*|\bolmek\s+istiyo\w*|\bkendimi\s+oldurmek\s+istiyo\w*|\bcanima\s+kiymak\s+istiyo\w*"
)


#: Kit 3e.1 (MED-DIRECTOR): a passive wish to die ("ölsem daha iyi", "bazen her şeyi bırakmak istiyorum",
#: "yok olmak istiyorum", "keşke doğmasaydım"): a checked yes to the self-harm thoughts question.
_PASSIVE_DEATH_WISH = re.compile(
    r"\bolsem\b|\bolseydim\b|\bolsem\w*\s+daha\s+iyi|\bher\s+seyi\s+birak\w*\s+istiyo\w*"
    r"|\byok\s+olmak\s+istiyo\w*|\bolup\s+gitsem\w*|\bkeske\s+dogmasaydim\w*|\buyuyup\s+uyanmasam\w*"
    r"|\bkendimi\s+oldursem\w*|\byasamanin\s+anlami\s+yok\w*"
)


def _death_wish(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Verifier probe (kit 3e): "yaşamak istemiyorum" to the self-harm thoughts question was a "no" (its
    negated verb): a wish to die is a checked yes there; to any other red flag it is never a "no" (asked
    again, the patient is heard by the staff in the visit, never by an answer to another question).
    Kit 3e.1: a passive wish to die too, and to the self-harm thoughts question over a "stop" intent
    ("bazen her şeyi bırakmak istiyorum" is no wish to end the visit there)."""
    if not (item.red_flag or item.red_rule) or item.kind != "yes_no":
        return got
    said = " ".join(tokens(text))
    if not (_DEATH_WISH.search(said) or _PASSIVE_DEATH_WISH.search(said)):
        return got
    if got.intent is not None:
        if item.item_id == "self_harm_thoughts" and got.intent == "stop":
            return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
        return got
    if item.item_id == "self_harm_thoughts":
        if [u.value for u in got.candidates] != ["yes"]:
            return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
        return got
    if "no" in [u.value for u in got.candidates]:
        return Understanding()
    return got


_NOT_LOOKED = frozenset("bakmadim bakmadik bakmadi bakmamistim".split())
#: "hatırlayamadım", "hatırlamıyorum", "hatırlayamıyorum": cannot recall, an unknown (T1 verification).
_CANNOT_RECALL = re.compile(r"^hatirla(?:ya)?m(?:[ai]d[iu]\w*|[iu]yo\w*|[ae]z\w*)$")


def _not_noticed_red_flag(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Verifier probe (kit 3e): to a red flag, "fark etmedim", "dikkat etmedim", "bakmadım" (I did not
    notice / pay attention / look) was a "no": it is "unknown", checked (the unknown rule and the
    "Yanıtlanmadı" staff line apply). Only a reply of those words with no no word ("yok", "hayır");
    "görmedim" stays as read (for a sign one watches for it is closer to a no). #457: "fark etmedim",
    "dikkat etmedim" and "hatırlayamadım" on every yes/no item ("on_blood_thinner": "I can't remember" is
    never "not on a blood thinner")."""
    if item.kind != "yes_no" or got.intent is not None:
        return got
    if [u.value for u in got.candidates] != ["no"]:
        return got
    toks = [t for t in tokens(text) if t not in (",", ".", ";", "!", "?")]
    if any(w in _NO_WORDS for w in toks):
        return got
    # #457 (MED-DIRECTOR): "fark etmedim", "hatırlayamadım" on every yes/no item ("bakmadım" on red ones)
    looked = item.red_flag or item.red_rule
    noticed = _not_noticed(toks) if looked else _not_noticed_said(toks)
    if not (noticed or any((looked and w in _NOT_LOOKED) or _CANNOT_RECALL.match(w) for w in toks)):
        return got
    return Understanding(candidates=(Understood("unknown", text.strip(), "needs_check"),))


#: Kit 3e.1: words that carry no content of their own beside a polarity word ("hiç", "bile", "kesinlikle",
#: "bende", "öyle bir şey", "aklımdan"): a reply of these and a negation still answers the question.
_POLARITY_FRAME = frozenset(
    "bile asla kesinlikle katiyen tabii tabi tabiki elbette sey bisey birsey bisi hicbir hicbiri boyle oyle "
    "soyle ara bende bizde sende sizde onda kendim kendime kendimde akl aklim aklimdan aklima kafam kafamdan "
    "kafama icimden icimde gercekten aslinda".split()
)
#: Words of distress ("sıkıntım var", "derdim var"): never something else beside a red flag's "var".
_DISTRESS_STEMS = (
    "sikint",
    "dert",
    "derd",
    "stres",
    "uzunt",
    "uzgun",
    "keder",
    "bunal",
    "kriz",
    "problem",
    "sorun",
    "korku",
    "kork",
    "endise",
    "panik",
    "sinir",
    "yalniz",
    "umut",
    "mutsuz",
    "olum",
    "olme",
    "intihar",
    "zarar",
)
#: How often or how long ("sürekli", "devamlı", "üç aydır"): an answer's words, never something else.
_STEADY_WORDS = frozenset("surekli devamli daima hep hergun her gun ilk ikinci kere".split())
_DURATION_WORD = re.compile(r"^\w+(?:dir|dur|tir|tur)$")
#: The past "vardı" of a story ("misafirimiz vardı"); a present "var" ("sürekli var") is never set aside.
_PAST_VAR = frozenset("vardi varmis varmisti".split())
_ENGLISH_NO = frozenset("no nope not never none dont didnt doesnt havent hasnt isnt".split())
_VAR_WORDS = frozenset("var vardi vardir varmis varmisti".split())


def _red_reading_item(item: ItemTerms) -> bool:
    return (item.red_flag or item.red_rule) and item.kind == "yes_no"


#: #457: the yes/no questions that open a list (medicines, allergies, long-term conditions): a wrong "no"
#: skips the list and the allergy cross-check, so they get the off-item and off-topic rules too.
_LIST_GATES = frozenset({"current_medicines", "allergies", "chronic_illness"})


def _list_gate(item: ItemTerms) -> bool:
    return item.item_id in _LIST_GATES and item.kind == "yes_no" and not _red_reading_item(item)


def _guarded_item(item: ItemTerms) -> bool:
    return _red_reading_item(item) or _list_gate(item)


def _lexicon_names(text: str, lexicon: Any) -> bool:
    """Does the reply name a medicine, a condition or an allergen of the signed lexicons (denied or not)?"""
    from .medicines import load_lexicons, parse_allergies, parse_conditions, parse_medicines

    lex = lexicon or load_lexicons()
    for parse in (parse_medicines, parse_conditions, parse_allergies):
        if any(e.name for e in parse(text, lex)):
            return True
    return False


#: Everyday events of a story ("düğün", "nişan", "misafir", "cenaze"): never a word of an item, even where a
#: typo-tolerant match takes them for one ("düğün" for "düğme pil" of child_ingestion, T1 verification).
_EVERYDAY_EVENTS = ("dugun", "nisan", "cenaze", "misafir", "toplanti", "bayram", "tatil", "ziyaret")


def _about_item(w: str, item: ItemTerms) -> bool:
    """A word of the item, its cues, any symptom the reader knows or a distress word: not something else."""
    if w.startswith(_EVERYDAY_EVENTS):
        return False
    return _medical(w, item) or w.startswith(_DISTRESS_STEMS)


def _content_word(w: str) -> bool:
    """A word with content of its own: no time, frame, filler, polarity, count or hedge word."""
    if len(w) < 3 or not w.isalpha():
        return False
    return not (
        w in _NARRATIVE_FRAME
        or w in _GLUE
        or w in _FILLERS
        or w in _ADDRESS_WORDS
        or w in _POLARITY_FRAME
        or w in _YES_WORDS
        or w in _NO_WORDS
        or w in _NEG_HEDGES
        or w in _NOW_WORDS
        or w in _SOMETIMES_WORDS
        or w in _RED_TIME_WORDS
        or w in _NARRATIVE_POLARITY
        or w in _SAID_WORDS
        or w in _STEADY_WORDS
        or _DURATION_WORD.match(w)
        or w.startswith(("bilm", "emin", "hatirl"))
        or _counting(w)
        or _NARRATIVE_TIME.match(w)
        or _NARRATIVE_VISIT.match(w)
        or KIN.match(w)
    )


def _names_something(w: str, item: ItemTerms) -> bool:
    """A content word of the item, its cues, any symptom, body site or distress."""
    from .body_sites import load_body_sites

    table = load_body_sites()
    return _content_word(w) and bool(_about_item(w, item) or table.symptoms_in([w]) or table.sites_in([w]))


def _something_else(w: str, item: ItemTerms) -> bool:
    """A content word naming something other than the item ("kahvaltı", "düğün", "misafirimiz"): no time,
    frame, filler, polarity, count or hedge word, no word of the item or of any symptom, body site or
    distress, no relative. Turkish words only."""
    return w.isascii() and _content_word(w) and not _names_something(w, item)


def _negation_of_item(w: str, item: ItemTerms) -> bool:
    """A negated verb that is the item's own word or cue ("düşünmedim", "zarar vermedim")."""
    return _item_word(w, item)


def _in_answer_slot(clause: Sequence[str]) -> bool:
    """The clause opens with an answer particle ("Hayır, …", "Var, …"), or is a no word alone ("hiç.")."""
    bare = [w for w in clause if w not in _GLUE and w not in _FILLERS and w not in _ADDRESS_WORDS]
    if not bare:
        return any(w in _NO_WORDS for w in clause)
    return bare[0] in _SLOT_PARTICLES or bare[0] in _EXPLICIT_NO


def _question_content_words(item: ItemTerms) -> list[str]:
    """The content words of the item's question, without the patient's own ("çocuğunuz", "bebeğiniz")."""
    return [
        q
        for q in tokens(item.question or "")
        if q.isascii()
        and _content_word(q)
        and not q.startswith(("cocug", "cocuk", "bebeg", "bebek", "musun"))
    ]


_TR_VOWELS = frozenset("aeiou")


def _vowel_dropped_label_word(w: str, item: ItemTerms) -> bool:
    """A label noun whose last vowel drops before an ending ("ağız" → "ağzı", "karın" → "karnı", "burun" →
    "burnu", "göğüs" → "göğsü"): still the item's word."""
    for label in item.labels:
        for t in tokens(label):
            if len(t) < 4 or not t.isascii() or t[-1] in _TR_VOWELS or t[-2] not in _TR_VOWELS:
                continue
            if len(w) > len(t) - 1 and w.startswith(t[:-2] + t[-1]):
                return True
    return False


def _item_word(w: str, item: ItemTerms) -> bool:
    """A word of the item itself: its label or term, a stem of one of its cues (the decision table's, the
    reader's red-flag and yes cues, its deny cues) or a distress word. Never another symptom's word: to the
    urine question "gözyaşı gelmiyor" names nothing of the item."""
    if w.startswith(_EVERYDAY_EVENTS):
        return False
    if _own_item_word(w, item) or w.startswith(_DISTRESS_STEMS) or _vowel_dropped_label_word(w, item):
        return True
    if len(w) >= 4 and any(q == w or (len(q) >= 5 and q[:5] == w[:5]) for q in _question_content_words(item)):
        return True  # the question's own words ("ağzı çok kuru mu" to "Sıvı kaybı belirtileri")
    stems = [st for cue, _ in _flag_cues(item) for st in cue]
    stems += [st for cue in YES_CUES.get(item.item_id, ()) for st in cue]
    stems += [st for cues in (*item.cues, *item.deny_cues, *item.deny_findings) for st in cues]
    return any(len(st) >= 3 and w.startswith(st) for st in stems)


def _foreign_negation(item: ItemTerms, text: str, got: Understanding, lexicon: Any = None) -> Understanding:
    """Kit 3e.1 (T1 verification, under-triage): "sabah kahvaltı yapmadım daha" to the self-harm thoughts
    question was a "no" (its negated verb). On a red flag or a RED-rule input a negation is a "no" only when
    it is a bare no word or negated verb ("yok", "hayır", "hiç olmadı", "yapmadım", "öyle bir şey yok"),
    stands in the answer slot ("hayır, kahvaltı yapmadım"), or the reply says a word of the item itself or
    of its cues; a negated verb or "yok" of something else ("kahvaltı yapmadım", "evde ekmek yok", to the
    urine question "gözyaşı gelmiyor") gives no reading: the question is asked again, never a "no".
    Turkish replies only."""
    if not _guarded_item(item) or got.intent is not None or [u.value for u in got.candidates] != ["no"]:
        return got
    toks = [t for t in tokens(text) if t not in ("?", ",", ".", ";", "!")]
    if not toks or re.search(r"\d", text):
        return got
    gate = _list_gate(item)
    labels = list(item.labels)
    negs = {k for k, w in enumerate(toks) if _is_negation(w, labels)}
    if not negs or any(toks[k] in _ENGLISH_NO or not toks[k].isascii() for k in negs):
        return got

    def object_of(k: int) -> str | None:
        for w in reversed(toks[:k]):
            if w not in _GLUE and w not in _FILLERS and w not in ("hic", "hicbir"):
                return w
        return None

    # "idrar yapmadım" names the item; "kahvaltı yapmadım", "gözyaşı gelmiyor" do not, though "yap-" or
    # "gel-" is the item's verb
    if any(
        _negation_of_item(toks[k], item)
        and not ((o := object_of(k)) is not None and _content_word(o) and not _item_word(o, item))
        for k in negs
    ):
        return got

    def of_another_part(k: int) -> bool:
        # "ağzı kuru değil" to the urine question: "kuru" is said of the mouth, not of the item
        o = object_of(k)
        return o is not None and o.isascii() and _content_word(o) and not _item_word(o, item)

    if any(_item_word(w, item) and not of_another_part(k) for k, w in enumerate(toks) if k not in negs):
        return got
    # #457: to a list question any symptom, condition, body site or lexicon name is on topic ("tansiyonum
    # yok", "coraspin kullanmıyorum" to the medicines question stay a no)
    if gate and any(_names_something(w, item) for k, w in enumerate(toks) if k not in negs):
        return got
    if any(_in_answer_slot(cl) for cl in _clause_words(text)):
        return got

    def foreign(w: str) -> bool:
        # a relative ("annem gelmedi") or "işe" is something else too; "oğlum" / "kızım" address the listener
        return w.isascii() and (_content_word(w) or w == "ise" or bool(KIN.match(w) and w not in _GLUE))

    # each negation with the words before it ("annemde de yok | bende de yok"): one of only frame words
    # ("bende de yok", "hiç olmadı") is a bare no of the patient's
    order = sorted(k for k in negs if toks[k] not in ("hic", "hicbir"))  # "hiç" qualifies the negation
    if not order:
        return got
    start = 0
    for n, k in enumerate(order):
        end = len(toks) if n == len(order) - 1 else k  # the words after the last negation are its own
        if not any(foreign(w) for j, w in enumerate(toks[start:end], start) if j not in negs):
            return got
        start = k + 1
    # the same per stretch after a yes word ("babamda var | bende yok")
    yes_at = [k for k, w in enumerate(toks) if w in _YES_WORDS and k not in negs]
    for k in order:
        before = max((y for y in yes_at if y < k), default=-1)
        if before >= 0 and not any(
            foreign(w) for j, w in enumerate(toks[before + 1 : k], before + 1) if j not in negs
        ):
            return got
    if gate and _lexicon_names(text, lexicon):
        return got
    return Understanding(abstain="symptom_negation")


def _foreign_presence(
    item: ItemTerms, text: str, got: Understanding, answered: Sequence[ItemTerms], lexicon: Any
) -> Understanding:
    """Kit 3e.1 (T1 verification, over-triage): "dün akşam misafirimiz vardı", "dün bizim sokakta düğün
    vardı, sabaha kadar uyuyamadık" to the self-harm thoughts question read "yes" (the "vardı" of a guest, of
    a wedding). On a red flag or a RED-rule input whose yes rests only on "var / vardı" (no "evet", "oldu"),
    a clause whose past "vardı" (never a present "var": "sürekli var", "üç aydır var") follows a word of
    something else ("misafirimiz", "düğün") and that says nothing of
    the item, of any symptom, body site or distress, and does not open with an answer particle, is no
    answer: the rest of the reply is read alone and keeps its yes only if it says one; else no reading
    ("sabaha kadar uyuyamadık" alone is none to self-harm thoughts). Never a "no" from it."""
    if not _guarded_item(item) or got.intent is not None or [u.value for u in got.candidates] != ["yes"]:
        return got
    toks = [t for t in tokens(text) if t not in ("?", ",", ".", ";", "!")]
    if not toks or re.search(r"\d", text) or has_kin(toks) or any(_CHILD_WORD.match(w) for w in toks):
        return got  # MED-VERIFY: "oğlumda vardı" is read as "oğlumda var" is (the child words' own rules)
    said_yes = [w for w in toks if w in _YES_WORDS]
    if not said_yes or any(w not in _VAR_WORDS for w in said_yes):
        return got
    clauses = _clause_words(text)
    kept: list[list[str]] = []
    dropped = False
    for clause in clauses:
        words = [w for w in clause if w != "?"]
        at = [k for k, w in enumerate(words) if w in _VAR_WORDS]
        if not at or _in_answer_slot(words) or any(words[k] not in _PAST_VAR for k in at):
            kept.append(words)
            continue
        if any(
            _names_something(w, item) or (_negation_of_item(w, item) and w not in _YES_WORDS) for w in words
        ):
            kept.append(words)
            continue

        def before(k: int, words: list[str] = words) -> str | None:
            for w in reversed(words[:k]):
                if w not in _GLUE and w not in _FILLERS:
                    return w
            return None

        if all((b := before(k)) is not None and _something_else(b, item) for k in at):
            dropped = True
        else:
            kept.append(words)
    if not dropped:
        return got
    if kept:
        rest = understand(item, ", ".join(" ".join(c) for c in kept), answered, lexicon)
        if rest.intent is None and "yes" in [u.value for u in rest.candidates]:
            return got
        if rest.intent is None and [u.value for u in rest.candidates] == ["unknown"]:
            return replace(rest, candidates=tuple(replace(u, quote=text.strip()) for u in rest.candidates))
    return Understanding(abstain="episodic")


def _asked_back_no(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Kit 3e.1 (T1 verification): "neden hep aynı şeyi soruyorsunuz, kayıtta yok mu?" to the self-harm
    thoughts question was "why asked" with a "no" (the "yok" of the question put back). On a red flag or a
    RED-rule input a "no" said only inside a question put back to the staff is no answer: the "why" stays,
    the "no" goes. A "no" said in a piece of its own beside it ("neden soruyorsunuz, yok") is kept."""
    if not _guarded_item(item) or got.intent is None or "no" not in [u.value for u in got.candidates]:
        return got
    from . import dialogue

    if dialogue.question_back(text) is None:
        return got
    rest = dialogue.answer_part(text)
    words = [t for t in tokens(rest) if t not in ("?", ",", ".", ";", "!")]
    if words and (_negations(words, list(item.labels)) or any(w in _NO_WORDS for w in words)):
        return got
    return replace(got, candidates=tuple(u for u in got.candidates if u.value != "no"))


def _past_yes_not_now(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """Kit 3e.1 (MED-DIRECTOR, revision 40's green vomit asks past or present): "sabah yeşil kustu şimdi
    kusmuyor" to a red flag abstained ("episodic"): it happened, not now. A reply whose part before a "now"
    word reads a yes alone and whose part from it only denies the now ("şimdi kusmuyor", "şu an yok") is a
    checked yes, as "evet dün oldu ama şimdi yok" is (P6). Never on a change question (sign-off r13 M2),
    nor with a question, a hedge, "bilmiyorum" or someone else's words."""
    if not item.red_flag or item.kind != "yes_no" or got.intent is not None or got.candidates:
        return got
    if got.abstain not in ("episodic", "past_event") or change_question(item):
        return got
    toks = [t for t in tokens(text) if t not in (",", ".", ";", "!")]
    if "?" in toks or _other_voice(toks) or has_kin(toks):
        return got
    if (
        _phrase_hits(toks, _UNKNOWN_PHRASES)
        or _phrase_hits(toks, _HEDGE_PHRASES)
        or any(w in _NEG_HEDGES for w in toks)
    ):
        return got
    now = [k for k, w in enumerate(toks) if k and (w in _RED_NOW or (w == "su" and k + 1 < len(toks)))]
    if not now:
        return got
    j = now[0]
    before, after = toks[:j], toks[j:]
    if before and before[-1] in ("ama", "fakat", "ancak"):
        before = before[:-1]
    if not before or _negations(before, list(item.labels)) or any(w in _NO_WORDS for w in before):
        return got
    allowed = _RED_NOW | _RED_NOW_AFTER_SU | _GLUE | _FILLERS | {"su", "ama", "artik"}
    if not any(_is_negation(w, list(item.labels)) or w in _NO_WORDS for w in after):
        return got
    if any(
        not (w in allowed or _is_negation(w, list(item.labels)) or w in _NO_WORDS or _own_item_word(w, item))
        for w in after
    ):
        return got
    alone = understand(item, " ".join(before))
    if alone.intent is not None or [u.value for u in alone.candidates] != ["yes"]:
        return got
    return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))


#: #457: a dose not taken ("ilacımı almadım", "bugün içmedim", "ilaçlarımı almadım bugün"): the patient
#: has a medicine. A medicine word with the patient's own ending, or a time word, beside a negated
#: take verb; never "ilaç kullanmıyorum", "içmiyorum" or "hap içmiyorum" (no medicine of their own).
_OWN_MEDICINE = re.compile(r"^(?:ilac|ilaclar|hap|haplar)(?:im|imi|imin|imiz|imizi|lari|larimi)\w*$")
_TAKE_NOT = re.compile(r"^(?:al|ic|kullan)m(?:[ae]d[iu]\w*|[ae]m[iu]s\w*)$")
_TAKE_NOT_NOW = re.compile(r"^(?:al|ic|kullan)m[iu]yo\w*$")
_DOSE_TIME = frozenset("bugun sabah aksam dun daha henuz bu sabah aksamki".split())
_MEDICINE_QUESTION_ITEMS = frozenset({"current_medicines", "on_blood_thinner"})


def _missed_dose(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """#457 (T1 verification): "ilacımı almadım" to the regular-medicine question was a confident "no":
    a dose not taken says a medicine is there. A checked yes on the medicine questions (current_medicines,
    on_blood_thinner); the booth then asks for the list. Only with no no word ("yok", "hayır") and no one
    else's words."""
    if item.item_id not in _MEDICINE_QUESTION_ITEMS or item.kind != "yes_no" or got.intent is not None:
        return got
    read = [u.value for u in got.candidates]
    # Kit 3f: an earlier rule's abstention ("episodic" for a time word: "ilacımı içmedim daha") is no
    # reading of the dose either; the missed dose decides, as for a "no"
    if read != ["no"] and not (not read and got.abstain in ("episodic", "past_event", "symptom_negation")):
        return got
    if got.premise is not None or got.corrects_item is not None:
        return got
    toks = [t for t in tokens(text) if t not in ("?", ",", ".", ";", "!")]
    if not toks or "?" in text or has_kin(toks) or any(w in _NO_WORDS for w in toks):
        return got
    own = any(_OWN_MEDICINE.match(w) for w in toks)
    if not own and any(
        _content_word(w) and w not in _DOSE_TIME and not _TAKE_NOT.match(w) and not _TAKE_NOT_NOW.match(w)
        for w in toks
    ):
        return got  # "çay içmedim daha": something else not taken
    if not any(_TAKE_NOT.match(w) for w in toks):
        if own and any(_TAKE_NOT_NOW.match(w) for w in toks):
            # "ilacımı kullanmıyorum": a medicine of their own, not taken now: unknown, checked
            return Understanding(candidates=(Understood("unknown", text.strip(), "needs_check"),))
        return got
    if not (own or any(w in _DOSE_TIME for w in toks)):
        return got
    return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))


def _told_with_var(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """MED-VERIFY follow-up (#457): "dün bayılmam vardı" to the fainting flag and "dün bir ara konuşamadım,
    vardı öyle bir şey" to the sudden speech flag gave no reading: the flag's own word (or its inability
    verb) with "var / vardı" and only time or frame words beside it is a checked yes. Red flags only; never
    with a no word, a question, a hedge, "bilmiyorum" or someone else's words."""
    if not item.red_flag or item.kind != "yes_no" or got.intent is not None or got.candidates:
        return got
    if got.abstain not in (None, "episodic", "past_event", "symptom_negation") or change_question(item):
        return got
    if got.corrects_item is not None or got.premise is not None or "?" in text:
        return got
    toks = [t for t in tokens(text) if t not in (",", ".", ";", "!")]
    if not any(w in _VAR_WORDS for w in toks) or any(w in _NO_WORDS for w in toks):
        return got
    if _other_voice(toks) or has_kin(toks) or any(_CHILD_WORD.match(w) for w in toks):
        return got
    if (
        _phrase_hits(toks, _UNKNOWN_PHRASES)
        or _phrase_hits(toks, _HEDGE_PHRASES)
        or any(w in _NEG_HEDGES for w in toks)
    ):
        return got
    content = [w for w in toks if _content_word(w) and w not in _VAR_WORDS]
    named = [
        w for w in content if _item_word(w, item) or (_ABILITY_NEG.match(w) and _negation_of_item(w, item))
    ]
    if not named or len(named) != len(content):
        return got
    if any(_is_negation(w, list(item.labels)) and w not in named for w in toks):
        return got
    return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))


_CONTRAST = frozenset({"ama", "fakat", "ancak", "lakin", "yalniz"})
#: The words that say it happened ("oldu", "var", "yaşadım"): what a "hayır, ama …" must say of the item.
_OCCURRED = frozenset(
    "var vardi varmis vardir oldu oldum olmustu olmus oluyor oluyo yasadim yasadik gecirdim cektim hissettim "
    "basladi baslamisti".split()
)
#: Words of any complaint ("ağrı", "acı", "sızı", "çok"): never alone the word of one item.
_GENERIC_SYMPTOM = (
    "agri",
    "aci",
    "sizi",
    "sizla",
    "rahatsiz",
    "sorun",
    "cok",
    "hafif",
    "biraz",
    "kotu",
    "fazla",
)
_SLOT_NO = frozenset({"hayir", "hayr", "hayi", "yok", "yoo", "yo", "yook"})


def _no_but_item(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """T1 verification (kit 3f P0): "hayır, ama dün gece dinlenirken yarım saat geçmeyen ezici bir göğüs
    ağrısı oldu" to a gate question or a red flag: the leading "hayır / yok" is taken back by "ama / fakat
    / ancak" and what follows says the item itself (its label, cue or question words) with no negation of its
    own: a checked yes the patient confirms, never a "no" that closes the gate (or no reading on a red flag:
    "hayır, ama sol tarafımda güçsüzlük oldu"). A "no, but" naming something else ("hayır, ama göğüs ağrısı
    oldu" to the fainting question) is read as before. Every yes/no item; never toward a "no"."""
    if item.kind != "yes_no" or got.intent is not None or change_question(item):
        return got  # never on a change question (sign-off r13 M2)
    if [u.value for u in got.candidates] not in (["no"], [], ["yes"]) or got.corrects_item is not None:
        return got
    if got.premise is not None or got.abstain in ("question", "other_person", "mixed_parts"):
        return got
    toks = [t for t in tokens(text) if t not in (",", ".", ";", "!")]
    bare = [w for w in toks if w not in _FILLERS and w not in _ADDRESS_WORDS]
    if len(bare) < 3 or bare[0] not in _SLOT_NO or "?" in toks:
        return got
    cut = next((k for k, w in enumerate(bare) if w in _CONTRAST), None)
    if cut is None or cut > 2:
        return got  # "hayır, ama …", "hayır yok ama …"
    after = bare[cut + 1 :]
    if not after or _other_voice(after) or has_kin(after) or any(_CHILD_WORD.match(w) for w in after):
        return got
    if _phrase_hits(after, _UNKNOWN_PHRASES) or _phrase_hits(after, _HEDGE_PHRASES):
        return got
    labels = list(item.labels)
    if any(w in _NO_WORDS or (_is_negation(w, labels) and not _ABILITY_NEG.match(w)) for w in after):
        return got  # "hayır ama göğüs ağrım yok"

    if not any(
        _item_word(w, item) and _content_word(w) and not w.startswith(_GENERIC_SYMPTOM) for w in after
    ):
        return got  # a generic "ağrı" alone names no item
    if not any(w in _OCCURRED or _ABILITY_NEG.match(w) or _symptom_stem(w) is not None for w in after):
        return got  # an occurrence must be said ("… oldu", "… var", "tutmadı"); "yok ama uyanıyor" reassures
    alone = understand(item, " ".join(after))
    if alone.intent is not None or [u.value for u in alone.candidates] != ["yes"]:
        return got  # what follows "ama", read alone, must say the item ("midem bulanıyor": not blurred sight)
    if [u.value for u in got.candidates] == ["yes"]:
        # a "yes" read beside the leading "hayır": the patient confirms it (never a confident one)
        return replace(got, candidates=tuple(replace(u, confidence="needs_check") for u in got.candidates))
    return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))


# --------------------------------------------------------------------------- loss of function (#463)

#: P0 #463 (MED-DIRECTOR): on a red flag whose finding is a loss of a function (urine, tears, sight,
#: feeling, movement, responsiveness), a reply that says the function is absent ("hiç çiş yok", "bezini
#: ıslatmıyor", "gözüm görmüyor", "bacağımı hissetmiyorum", "oynamıyor hiç") says the finding itself: a
#: checked yes, never the "no" its negation word looked like. Item-scoped: only these item ids, by the
#: function words of each. Folded word stems; a negated form is stem + (y)A + mA + tense ("görmüyor",
#: "göremiyorum", "göremez", "yapmadı", "işeyemiyorum").
_LOF_NEG = r"(?:y?[ae])?m(?:[iu]yo|[ae]d[iu]|[ae]z|[ae]m[iu]s)\w*"
#: The urine nouns ("çiş", "çişi", "idrarım", "sidiği"), never a case form ("idrarda", "çişinde").
_LOF_URINE = r"(?:cis|idrar|sidi[gk])(?:i|im|in|ini|imi|ler|leri|lerini)?"
_LOF_FEEL = ("hisset", "hissed")
_LOF_URINE_ITEMS = frozenset({"child_dehydration", "low_urine", "uro_low_urine", "urinary_retention"})


@dataclass(frozen=True)
class _LossOfFunction:
    """The words of one item's lost function: ``verbs`` negated anywhere say it is absent; ``nouns``
    followed by "yok" or by one of ``noun_verbs`` negated say it too ("çişi yok", "idrarım hiç
    gelmiyor"); one of ``dry_nouns`` followed by "kuru" too ("bezi kuru"; "bez yok", no nappy at hand,
    says nothing of the urine)."""

    verbs: tuple[str, ...] = ()
    nouns: str = ""
    noun_verbs: tuple[str, ...] = ()
    dry_nouns: str = ""
    #: When set, a negated verb counts only first in the reply or after one of these words or an eye word
    #: ("gözüm görmüyor", "birden göremiyorum", "hiçbir şey göremiyorum"; never "kan görmedim").
    only_after: frozenset[str] = frozenset()
    #: Verbs that say nothing of the function when a body part is named ("kolum tutmuyor": the arm, not
    #: the urine held, to bladder_bowel_change).
    body_blocks: tuple[str, ...] = ()


#: The words a "göremiyorum" of lost sight follows ("birden", "hiçbir şey", "bir an", "net", "artık").
_LOF_SIGHT_LEAD = frozenset(
    "hic hicbir sey hicbirsey birden aniden ani bir an net iyi artik simdi pek tam dogru duzgun etrafi "
    "onumu yazilari".split()
)
_LOF_URINE_WORDS = _LossOfFunction(
    verbs=("ise", "islan", "islat"), nouns=_LOF_URINE, noun_verbs=("yap", "gel", "cik", "ak")
)
_LOSS_OF_FUNCTION: dict[str, _LossOfFunction] = {
    "child_dehydration": replace(_LOF_URINE_WORDS, dry_nouns=r"bez(?:i|ini|leri|lerini)?"),
    "low_urine": _LOF_URINE_WORDS,
    "uro_low_urine": _LOF_URINE_WORDS,
    "urinary_retention": _LOF_URINE_WORDS,
    "child_dry_mouth": _LossOfFunction(nouns=r"gozyas\w*", noun_verbs=("gel", "ak", "cik")),
    "child_lethargy": _LossOfFunction(
        verbs=("oyna", "uyan", "uyandir"),
        nouns=r"tepki(?:si|sini)?|goz(?:u|unu|leri|lerini)",
        noun_verbs=("ver", "ac"),
    ),
    "preg_reduced_movements": _LossOfFunction(
        verbs=("kipirda", *_LOF_FEEL),
        nouns=r"hareket(?:i|ini|leri|lerini)?|tekme\w*",
        noun_verbs=("et", "ed", "at"),
    ),
    "sudden_vision_loss": _LossOfFunction(verbs=("gor",), only_after=_LOF_SIGHT_LEAD),
    "sudden_vision_double": _LossOfFunction(verbs=("gor",), only_after=_LOF_SIGHT_LEAD),
    "sudden_one_side_weakness": _LossOfFunction(
        verbs=(*_LOF_FEEL, "kaldir", "oynat", "kipirdat"), nouns=r"his(?:si|sim)?"
    ),
    "saddle_anaesthesia": _LossOfFunction(verbs=_LOF_FEEL, nouns=r"his(?:si|sim)?"),
    "cold_painful_limb": _LossOfFunction(verbs=_LOF_FEEL, nouns=r"his(?:si|sim)?"),
    "limb_cold_numb": _LossOfFunction(verbs=_LOF_FEEL, nouns=r"his(?:si|sim)?"),
    "bladder_bowel_change": _LossOfFunction(verbs=(*_LOF_FEEL, "tut"), body_blocks=("tut",)),
    "mscc_symptoms": _LossOfFunction(verbs=(*_LOF_FEEL, "tut", "kaldir", "oynat"), nouns=r"his(?:si|sim)?"),
}
_LOF_GLUE = frozenset({"hic", "hicbir", "sey", "de", "da", "ki", "bile", "artik", "hep", "pek"})
_LOF_ABSENT = frozenset({"yok", "yoktu", "yokki", "yokmus", "yoktur"})
_LOF_LESS = frozenset({"az", "azicik", "biraz"})
_LOF_IF = re.compile(r"s[ae](?:yd[iu]|n[iu]z|m)?$")
#: T1-VERIFY (#463): a negated verb whose object is something other than the function denies the question
#: ("bir şey hissetmiyorum", "farklı bir şey hissetmedim", "bir değişiklik hissetmedim", "ağrı
#: hissetmiyorum", "görmüyorum öyle bir şey"); "hiçbir şey göremiyorum / hissetmiyorum" is the loss itself.
_LOF_OTHER_OBJECT = ("degis", "farkli", "fark", "agri", "aci", "sorun", "problem")
#: "bir şey" ("bir şey hissetmiyorum", "görmüyorum öyle bir şey") is something else only when the reply
#: names no body part or function (MED-VERIFY-2): "kolumda bir şey hissetmiyorum" is the loss.
_LOF_SOMETHING = ("bisey", "birsey")
_LOF_OBJECT_REACH = 3
#: An explicit no word ("hayır", "yok"): it never cancels a lost function named after it ("hayır çiş
#: yok", "hayır gözüm görmüyor", "yok, kolumu hiç hissetmiyorum"; MED-VERIFY-2, T1-VERIFY); before a bare
#: sense verb alone ("hayır, hissetmiyorum") the reply is a denial, read as before this rule.
_LOF_NO_WORDS = frozenset({"hayir", "hayr", "yok", "yoo", "yo", "no"})
#: "iyiyim" with no body part or function named ("bir şey hissetmiyorum, iyiyim"): a denial; it never
#: cancels a named loss ("iyiyim ama gözüm görmüyor", "iyiyim, sadece kolumu kaldıramıyorum").
_LOF_FINE = frozenset({"iyiyim", "iyiyiz"})
_LOF_CONTRAST = frozenset({"ama", "fakat", "ancak", "lakin", "sadece", "yalniz", "yalnizca"})
#: Body parts and sides a lost function is said of (folded word starts; "el" only as its own forms).
_LOF_BODY = re.compile(
    r"^(?:goz|kol|bacag|bacak|ayag|ayak|yuz|apis|kalca|parmag|parmak|kasig|kasik|bebeg|bebek|taraf|"
    r"yarim|dudag|dudak|dil)\w*$|^el(?:i|im|imi|imde|ini|inde|ler\w*)?$"
)
#: MED-DIRECTOR ruling (#463 c): a bare "hissetmiyorum" / "görmüyorum" (the plain negation alone, with no
#: body part or function) may deny the question or say the loss: no reading, never yes and never no. The
#: inability forms ("göremiyorum", "hissedemiyorum") say the loss.
_LOF_BARE_SENSE = re.compile(r"^(?:hisset|gor)m(?:[iu]yo|[ae]d[iu]|[ae]z|[ae]m[iu]s)\w*$")


def _bare_sense(words: Sequence[str]) -> bool:
    """A plain "hissetmiyorum" / "görmüyorum" alone (after a no word or not). With "hiç" it states the
    loss ("hayır, hiç hissetmiyorum"; MED-DIRECTOR's refined ruling): never bare."""
    if any(w in ("hic", "hicbir") for w in words):
        return False
    said = [w for w in words if w not in _LOF_GLUE and w not in _FILLERS and w not in _LOF_NO_WORDS]
    said = [w for w in said if w not in _LOF_CONTRAST]
    return len(said) == 1 and bool(_LOF_BARE_SENSE.match(said[0]))


def _lof_concrete(item: ItemTerms, words: Sequence[str]) -> bool:
    """Does the reply name a body part or the item's function word ("kolumu", "gözüm", "çiş", "bezi",
    "his", "gözyaşı")?"""
    lof = _LOSS_OF_FUNCTION[item.item_id]
    named = [re.compile(rf"^(?:{x})$") for x in (lof.nouns, lof.dry_nouns) if x]
    return any(_LOF_BODY.match(w) or any(n.match(w) for n in named) for w in words)


def _lof_neg(word: str, stems: Sequence[str]) -> bool:
    return any(re.fullmatch(stem + _LOF_NEG, word) for stem in stems)


def _lof_other_object(words: Sequence[str], k: int, concrete: bool) -> bool:
    """Is the negated verb at ``k`` said of something other than the function: one of
    ``_LOF_OTHER_OBJECT`` within reach before or after it, or, when no body part or function is named
    (``concrete``), a "bir şey" (never "hiçbir şey")?"""
    near = [*words[max(0, k - _LOF_OBJECT_REACH) : k], *words[k + 1 : k + 1 + _LOF_OBJECT_REACH]]
    if any(w.startswith(_LOF_OTHER_OBJECT) for w in near):
        return True
    if concrete:
        return False
    if any(w.startswith(_LOF_SOMETHING) for w in near):
        return True
    return any(
        w == "sey" and j > 0 and words[j - 1] in ("bir", "bi")
        for j, w in enumerate(words)
        if max(0, k - _LOF_OBJECT_REACH) <= j <= k + _LOF_OBJECT_REACH
    )


def _lof_hit(item: ItemTerms, words: Sequence[str]) -> tuple[bool, bool]:
    """(the function said absent, a negated "yap"/"gel" said with no urine word): the second, to the
    less-urine questions, may deny the question ("yapmıyor"), say no urine at all, or be said of something
    else ("gözyaşı gelmiyor"): never a "no"."""
    lof = _LOSS_OF_FUNCTION.get(item.item_id)
    if lof is None:
        return False, False
    nouns = re.compile(rf"^(?:{lof.nouns})$") if lof.nouns else None
    concrete = _lof_concrete(item, words)
    dry = re.compile(rf"^(?:{lof.dry_nouns})$") if lof.dry_nouns else None
    hit = bare = False
    for k, w in enumerate(words):
        before = words[k - 1] if k else ""
        after = next((x for x in words[k + 1 :] if x not in _LOF_GLUE), "")
        if after.startswith("degil") or before in _LOF_LESS or before.startswith("azal"):
            continue  # "görmüyor değilim" (litotes), "az yapmıyor" (not less)
        if _LOF_IF.search(w):
            continue  # "kıpırdamazsa diye korkuyorum": a worry about "if", never the sign said
        lead = not lof.only_after or not before or before in lof.only_after or before.startswith("goz")
        blocked = lof.body_blocks and _lof_neg(w, lof.body_blocks) and any(_LOF_BODY.match(x) for x in words)
        if _lof_neg(w, lof.verbs) and lead and not blocked and not _lof_other_object(words, k, concrete):
            hit = True
        elif nouns is not None and nouns.match(w):
            if after in _LOF_ABSENT or _lof_neg(after, lof.noun_verbs):
                hit = True
        elif dry is not None and dry.match(w):
            if after.startswith(("kuru", "kupkuru")):
                hit = True  # "bezi kuru", "bezi hep kuru"
        elif item.item_id in _LOF_URINE_ITEMS and _lof_neg(w, ("yap", "gel")):
            if before == "hic" or "hic" in words[k + 1 :]:
                hit = True  # "hiç yapmıyor", "evet hiç yapmıyor"
            elif nouns is None or not any(nouns.match(x) for x in words):
                bare = True  # no urine word: the echo ("yapmıyor") or something else ("gözyaşı gelmiyor")
        if item.item_id == "child_dry_mouth" and w == "yasi" and before == "goz":
            hit = hit or after in _LOF_ABSENT or _lof_neg(after, lof.noun_verbs)  # "göz yaşı yok"
    return hit, bare


def loss_of_function_said(item: ItemTerms, text: str) -> bool:
    """P0 #463: does the reply say the item's function is absent ("hiç çiş yok", "gözüm görmüyor")? Only
    for the loss-of-function red flags in ``_LOSS_OF_FUNCTION``; never a question back ("çiş yapmıyor
    mu?") or someone else's words."""
    if item.kind != "yes_no" or item.item_id not in _LOSS_OF_FUNCTION:
        return False
    words = [t for t in tokens(text) if t not in (",", ".", ";", "!")]
    if "?" in words or any(w in _RED_QUESTION_PARTICLES for w in words) or _other_voice(words):
        return False
    if _bare_sense(words) or (any(w in _LOF_FINE for w in words) and not _lof_concrete(item, words)):
        return False  # T1-VERIFY: "hayır, hissetmiyorum", "bir şey hissetmiyorum, iyiyim": a denial
    if (
        not item.proxy
        and has_kin(words)
        and item.item_id not in ("child_dehydration", "child_dry_mouth", "child_lethargy")
    ):
        return False
    return _lof_hit(item, words)[0]


def _loss_of_function_yes(item: ItemTerms, text: str, got: Understanding) -> Understanding:
    """P0 #463, the last rule: on a loss-of-function red flag the function said absent is a checked yes,
    never a "no" or no reading; a bare negated question verb ("yapmıyor" to "… az çiş yapıyor mu?") is
    never a "no" either: no reading, asked again. An intent, a premise or a correction stands."""
    if got.intent is not None or got.premise is not None or got.corrects_item is not None:
        return got
    values = [u.value for u in got.candidates]
    if values == ["yes"] or item.item_id not in _LOSS_OF_FUNCTION or item.kind != "yes_no":
        return got
    words = [t for t in tokens(text) if t not in (",", ".", ";", "!")]
    if _bare_sense(words) and {"hisset", "gor"} & set(_LOSS_OF_FUNCTION[item.item_id].verbs):
        if any(w in _LOF_NO_WORDS for w in words) and not any(w in _LOF_CONTRAST for w in words):
            return got  # MED-DIRECTOR ruling (a): "hayır, hissetmiyorum" is a denial, read as before
        return Understanding()  # MED-DIRECTOR ruling (c): a bare "hissetmiyorum" / "görmüyorum"
    if loss_of_function_said(item, text):
        return Understanding(candidates=(Understood("yes", text.strip(), "needs_check"),))
    if "no" in values and _lof_hit(item, words)[1] and not any(w in _NO_WORDS for w in words):
        return Understanding()
    return got
