"""The complaint item is never asked again after the patient told their story.

When the opening narrative has a non-empty patient turn but extraction produced no fact for the
complaint item (the model was cold or down, or did not match ASCII Turkish such as "basim catliyo"),
the API fills it deterministically with the patient's own words of that turn. The fill is a pending
narrative fact written into the same ``facts_extracted`` event, so it goes through the single batched
check (P2) and the log replays the same (P15). A rejected fact puts the item back in the questions.

The onset item is filled the same way when the story says one unambiguous start ("birkaç aydır"), so
the booth never asks again what the patient already said. Two different starts in one story ("2
yıldır şekerim var, ağrı dün başladı") or a boundary reading are never guessed: the item is asked.

The complaint keeps the patient's story, not the small talk around it: a greeting, an identity or
language note, or a thanks at the start or end of a turn ("merhaba. ben Suriye. Türkçe az biliyor",
"torunum getirdi", "sağolsun") is left out (sim review r2 m4).

A few items that gate a module or a rule are filled from the story's own words when extraction found
nothing for them ("merdiven çıkarken boğrum sıkışıyı" → chest pain; "40 yıldur sigara içerum" →
smoking): an item stem (``item_vocab.CUE_STEMS``) in a clause without a negation, never for
someone else ("babam sigara içiyor"), only items of the department's pack. Always a
pending "yes" for the patient's check (sim review r2 M4).

Sim review r3 M6 adds the presence items patients were asked again after telling them: headache
("başım ağrıyor"), fever ("ateşim var"; "ateşi var", "ateşlendi" only for the child in pediatrics),
where chest pain spreads ("sol kolum da ağırlaşıyor" → arm, "çeneme vuruyor" → jaw) and a hand or arm
that would not hold ("sağ elim bardağı tutamadı"). That last one is a red flag: the only red flag the
fill names (``CUE_RED_FLAGS``). Its fact stays urgent, so it is still asked directly and first
(P6/P9); the question then carries the told fact (``question.told``), so the patient checks what they
said instead of hearing a cold question.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import Any

from .answer_support import fold
from .engine import _FREE_TEXT_MAX
from .item_vocab import CUE_STEMS
from .understand import _NO_PHRASES, _NO_WORDS, Duration, onset_buckets, parse_duration, tokens, yes_no_reply

__all__ = [
    "COMPLAINT_ITEM",
    "FREE_TEXT_MAX",
    "ONSET_AMOUNT_ITEM",
    "ONSET_ITEM",
    "ONSET_UNIT_ITEM",
    "CUE_ITEMS",
    "complaint_from_narrative",
    "cue_facts_from_narrative",
    "onset_facts_from_narrative",
    "onset_from_narrative",
]

#: The free-text complaint item of ``common.yaml`` and ``common_cocuk.yaml`` (same id in both).
COMPLAINT_ITEM = "chief_complaint"

#: The single-choice onset item of ``common.yaml`` and ``common_cocuk.yaml`` (same id and codes).
ONSET_ITEM = "onset"
#: Its detail items (module ``onset_detail``): unit and amount, when the patient said a number.
ONSET_UNIT_ITEM = "onset_unit"
ONSET_AMOUNT_ITEM = "onset_amount"
ONSET_AMOUNT_MAX = 100
_UNIT_CODES = {"day": "gun", "week": "hafta", "month": "ay", "year": "yil"}

#: Clause breaks: sentence ends, commas, semicolons and line breaks.
_CLAUSE = re.compile(r"[^.,;:!?\n]+")

#: The engine's limit for a free-text value.
FREE_TEXT_MAX = _FREE_TEXT_MAX


# Small talk around a story, on folded words.
_GREETING = frozenset(
    "merhaba merhabalar selam selamlar selamun aleykum aleykumselam gunaydin iyi gunler aksamlar "
    "hayirli kolay gelsin hocam doktor doktorum bey hanim efendim hello hi".split()
)
_THANKS = frozenset("sagolsun sagol sagolun tesekkur tesekkurler ederim allah razi olsun".split())
_IDENTITY_HEAD = frozenset({"ben", "adim", "ismim"})
_BROUGHT = re.compile(r"^getir(?:di|dim|diler|en)\w*$")
_LANGUAGE = frozenset({"turkce", "turkcem", "turkcemiz"})
#: A turn that only closes the story ("bu kadar", "başka yok") adds nothing to the complaint.
_CLOSING = frozenset({"bu kadar", "o kadar", "baska yok", "yok baska", "hepsi bu", "bu kadar yani"})
# Clause breaks for the complaint trim: sentence ends, commas and line breaks.
_PIECE = re.compile(r"[^.,;!?\n]+[.,;!?\n]*")


_WORD = re.compile(r"[^\W_]+")


# Words stripped one by one at the edge of the story ("merhaba basım çatlıyor", "… sağolsun").
_EDGE_WORDS = frozenset(
    "merhaba merhabalar selam selamlar selamun aleykum aleykumselam gunaydin hello".split()
) | (_THANKS - {"allah", "razi", "olsun", "ederim"})


def _talk_word(word: str) -> bool:
    return fold(word) in _EDGE_WORDS


def _small_talk(words: list[str]) -> bool:
    """A clause that is a greeting, thanks, an identity or language note, or "X getirdi"."""
    if not words:
        return True
    if all(w in _GREETING or w in _THANKS for w in words):
        return True
    if words[0] in _IDENTITY_HEAD and len(words) <= 3:
        return True  # "ben Suriye", "adım Ayşe", "ben 68 yaşındayım"
    if len(words) <= 4 and (any(_BROUGHT.match(w) for w in words) or any(w in _LANGUAGE for w in words)):
        return True  # "torunum getirdi", "Türkçe az biliyor"
    return False


def complaint_from_narrative(text: str, limit: int = FREE_TEXT_MAX) -> tuple[str, int, int] | None:
    """The patient's words of a narrative turn, trimmed to ``limit``, with their span in ``text``
    (``start``, ``end``); small talk at the start or the end of the turn left out. ``None`` for a
    blank turn, one that is only small talk, or one that only answers yes/no or closes the story."""
    pieces = [m for m in _PIECE.finditer(text) if m.group().strip()]
    while pieces and _small_talk(tokens(pieces[0].group())):
        pieces.pop(0)
    while pieces and _small_talk(tokens(pieces[-1].group())):
        pieces.pop()
    if not pieces:
        return None
    start = pieces[0].start() + len(pieces[0].group()) - len(pieces[0].group().lstrip())
    end = pieces[-1].end()
    # A greeting word before the story or a thanks after it in the same clause ("karnım ağrıyor
    # sağolsun"); the story's own punctuation stays.
    inner = list(_WORD.finditer(text, start, end))
    while inner and _talk_word(inner[0].group()):
        start = inner.pop(0).end()
    while inner and _talk_word(inner[-1].group()):
        end = inner.pop().start()
    if not inner:
        return None
    start += len(text[start:end]) - len(text[start:end].lstrip(" \t\n,;:-"))
    words = text[start:end].rstrip().rstrip(",;:-").rstrip()
    if yes_no_reply(words) is not None or " ".join(tokens(words)) in _CLOSING:
        return None
    words = words[:limit].rstrip()
    return words, start, start + len(words)


# --------------------------------------------------------------------------- cue fill

#: Items the cue fill may fill (when the department's pack has them and they are not red flags).
CUE_ITEMS = tuple(CUE_STEMS) + ("pain_sites",)
#: The red flags the cue fill may name: their fact stays urgent, so they are still asked directly and
#: first (P6, P9); the question shows the told fact as a check (sim review r3 M6).
CUE_RED_FLAGS = frozenset({"sudden_one_side_weakness"})
#: Verbs whose negative form is the symptom itself ("tutamadı": could not hold), never a denial.
_SYMPTOM_NEGATIVES = ("tutmad", "tutamad", "tutamiy", "tutmuy", "kaldiramad")
#: Third-person fever ("ateşi var", "ateşlendi"): the child's in pediatrics, someone else's otherwise.
_THIRD_FEVER = re.compile(r"^ates(?:i|in|ini|lendi|lenmis|leniyor|leniyo|leniyi)$")
#: Words that start like an arm ("kol") but are not one.
_NOT_ARM = ("kolay", "koles", "kolon", "kolej", "kolonya")
# A clause that denies or plays down: a negation word or verb, or "normal".
_DENY = re.compile(
    r"^(?:yok(?:tu\w*|mu\w*|tur)?|degil\w*|hayir|olmad\w*|olmuyo\w*|hic|normal|no|not|never|none)$"
    r"|^\w{2,}m[aeiu](?:d[iu]|yo|z|m[iu]s)\w*$"  # iç-me-dim, ağrı-mı-yor, ol-maz, iç-me-miş
)
# Someone else's story: "babam sigara içiyor", "eşim şeker hastası" (pediatri: the child is the patient).
_KIN = re.compile(
    r"^(?:babam|annem|ablam|abim|agabeyim|dedem|ninem|anneannem|babaannem|teyzem|amcam|dayim|halam|"
    r"esim|kocam|karim|kardesim|komsum|arkadasim|torunum)\w*$"
)
_CHILD = re.compile(r"^(?:oglum|kizim|cocugum|bebegim)\w*$")
_SPLIT = re.compile(r"[.,;:!?\n]+|\b(?:ama|fakat|ancak|lakin)\b", re.IGNORECASE)
_PAST_SMOKER = re.compile(r"^(?:birak\w*|eskiden|eskden|onceden)$")
# Pain words and the body words of ``pain_sites`` (a side is needed for an arm or a leg).
_PAIN = ("agri", "sizl", "sanci", "zonk", "aciy", "acit", "yaniy", "batiy")
_SITES = {
    "bas": {"bas", "basim", "basimda", "basimin", "kafam", "kafamda", "kafamin"},
    "boyun": {"boyun", "boynum", "boynumda", "ensem", "ensemde"},
    "sirt": {"sirt", "sirtim", "sirtimda", "sirtimin"},
    "gogus": {"gogus", "gogsum", "gogsumde", "gogsumun", "bagrim", "bogrum"},
    "bel": {"bel", "belim", "belimde", "belimin"},
    "karin": {"karin", "karnim", "karnimda", "karnimin"},
}
_LIMBS = {
    ("sag", "kol"): "sag_kol",
    ("sol", "kol"): "sol_kol",
    ("sag", "bacak"): "sag_bacak",
    ("sol", "bacak"): "sol_bacak",
    ("sag", "ayak"): "sag_bacak",
    ("sol", "ayak"): "sol_bacak",
}
_LIMB_STEMS = {"kol": ("kol",), "bacak": ("bacak", "bacag"), "ayak": ("ayak", "ayag")}


def _clauses(text: str) -> Iterable[tuple[int, int, list[str]]]:
    """(start, end, folded words) of each clause of ``text``, split at punctuation and "ama"."""
    pos = 0
    for m in [*_SPLIT.finditer(text), None]:
        end = m.start() if m else len(text)
        piece = text[pos:end]
        if piece.strip():
            start = pos + len(piece) - len(piece.lstrip())
            yield start, pos + len(piece.rstrip()), [w for w in tokens(piece) if w != "?"]
        pos = m.end() if m else end


def _has(words: list[str], stems: tuple[str, ...]) -> bool:
    return all(any(w.startswith(s) for w in words) for s in stems)


def _sites(words: list[str]) -> list[str]:
    if not any(w.startswith(_PAIN) for w in words):
        return []
    out: list[str] = []
    for code, forms in _SITES.items():
        if any(w in forms for w in words):
            out.append(code)
    for i, w in enumerate(words[:-1]):
        nxt = words[i + 1]
        for limb, stems in _LIMB_STEMS.items():
            if w in ("sag", "sol") and nxt.startswith(stems):
                out.append(_LIMBS[(w, limb)])
    return list(dict.fromkeys(out))


def _denied(words: list[str]) -> bool:
    """A clause that denies: a negation word or verb (``_DENY``), or a no word or phrase of the reply
    reader (``understand``: one definition of "mafi", "yoktur", "ma fi" …). "tutamadı" (could not hold)
    is the symptom itself, never a denial."""
    if any((_DENY.match(w) or w in _NO_WORDS) and not w.startswith(_SYMPTOM_NEGATIVES) for w in words):
        return True
    return any(tuple(words[i : i + len(p)]) == p for p in _NO_PHRASES for i in range(len(words)))


_FEVER_ITEMS = frozenset({"fever_present", "child_fever"})


def _third_fever_only(words: list[str]) -> bool:
    fever = [w for w in words if w.startswith("ates")]
    return bool(fever) and all(_THIRD_FEVER.match(w) for w in fever)


def _radiation(words: list[str]) -> str | None:
    """Where the chest pain spreads: the jaw or neck first (the rarer, more specific answer), then
    the arm. None when neither is named."""
    if any(w.startswith(("cene", "boyn")) for w in words):
        return "jaw"
    if any(w.startswith("kol") and not w.startswith(_NOT_ARM) for w in words):
        return "arm"
    return None


def cue_facts_from_narrative(
    text: str, specs: Iterable[Mapping[str, Any]], pediatric: bool = False
) -> list[tuple[str, Any, int, int]]:
    """(item, value, start, end) for each cue item of ``specs`` (the department's pack items) that a
    clause of ``text`` names without a negation: "yes" for a yes/no item, ``current`` (or ``former``,
    "bıraktım") for smoking, ``arm`` or ``jaw`` for where chest pain spreads, the body sites said with
    a pain word for ``pain_sites``. Red flags other than ``CUE_RED_FLAGS`` and derived items are never
    filled; the first clause that names an item gives its span."""
    allowed = {
        str(c["item_id"]): c
        for c in specs
        if c.get("item_id") in CUE_ITEMS
        and (not c.get("red_flag") or c.get("item_id") in CUE_RED_FLAGS)
        and not c.get("derived_from")
    }
    out: dict[str, tuple[str, Any, int, int]] = {}
    for start, end, words in _clauses(text):
        if not words or _denied(words):
            continue
        if any(_KIN.match(w) for w in words) or (not pediatric and any(_CHILD.match(w) for w in words)):
            continue  # someone else's story
        for item_id, spec in allowed.items():
            if item_id in out:
                continue
            codes = {str(o.get("code")) for o in spec.get("options") or []}
            value: Any = None
            if item_id == "pain_sites":
                sites = [c for c in _sites(words) if c in codes]
                value = sites or None
            elif any(_has(words, stems) for stems in CUE_STEMS.get(item_id, ())):
                if item_id in _FEVER_ITEMS and not pediatric and _third_fever_only(words):
                    value = None  # "ateşi var" in an adult department: someone else's fever
                elif spec.get("kind") == "yes_no":
                    value = "yes"
                elif spec.get("kind") == "single_choice" and item_id == "smoking":
                    value = "former" if any(_PAST_SMOKER.match(w) for w in words) else "current"
                    value = value if value in codes else None
                elif spec.get("kind") == "single_choice" and item_id == "cp_radiation":
                    value = _radiation(words)
                    value = value if value in codes else None
            if value is not None:
                out[item_id] = (item_id, value, start, end)
    return list(out.values())


def _one_start(text: str) -> tuple[Duration, str, int, int] | None:
    """The single start said in ``text`` (duration, onset code, clause span), or None."""
    found: list[tuple[Duration, str, int, int]] = []
    for clause in _CLAUSE.finditer(text):
        duration = parse_duration(clause.group())
        if duration is None:
            continue
        codes, boundary = onset_buckets(duration)
        if boundary or len(codes) != 1:
            return None
        start = clause.start() + len(clause.group()) - len(clause.group().lstrip())
        found.append((duration, codes[0], start, clause.start() + len(clause.group().rstrip())))
    return found[0] if len(found) == 1 else None


def onset_from_narrative(text: str) -> tuple[str, int, int] | None:
    """The onset option code said in a narrative turn, with the span of the clause that says it;
    ``None`` unless exactly one clause states a start and its reading is one bucket, not a boundary."""
    one = _one_start(text)
    return None if one is None else one[1:]


def onset_facts_from_narrative(text: str) -> list[tuple[str, Any, int, int]]:
    """(item, value, start, end) for the onset and, when the start was said with a whole number of
    days, weeks, months or years ("iki gündür", "3 aydır"), its unit and amount too."""
    one = _one_start(text)
    if one is None:
        return []
    duration, code, start, end = one
    out: list[tuple[str, Any, int, int]] = [(ONSET_ITEM, code, start, end)]
    unit = _UNIT_CODES.get(duration.unit)
    amount = duration.amount
    if (
        unit is not None
        and amount is not None
        and not duration.is_range
        and not duration.relative
        and float(amount).is_integer()
        and 1 <= amount <= ONSET_AMOUNT_MAX
    ):
        out += [(ONSET_UNIT_ITEM, unit, start, end), (ONSET_AMOUNT_ITEM, int(amount), start, end)]
    return out
