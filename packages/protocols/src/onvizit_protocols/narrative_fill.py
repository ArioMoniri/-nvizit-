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
"torunum getirdi", "sağolsun") is left out (sim review r2 m4). Round 3 (m4): a greeting with a
trailing particle ("merhaba ya …", "selam hocam"), the closings "şükran"/"şukran", "teşekkürler",
"sağ olun", and a stated fear at the start or end of a turn ("bu tümör mü?", "ben korkmak yani") are
left out too. A fear is not a complaint: ``concerns_from_narrative`` gives those clauses to the
staff-only "Hastanın endişesi" line, never to patient-facing text. ``covered_by_items`` tells the API
that a later turn only said what other items of the same turn already hold ("tansiyonum var"), so the
turn adds nothing to the complaint.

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

Sim review r7 M2 (the GPU never ready, every story rules-only): the patient's own medicines
(``medicine_facts_from_narrative``: a told "yes" for regular medicines and the told list, joined by the
model lane's merge), fatigue, weight loss and hypertension (``CUE_STEMS``) and the age
(``age_from_narrative``) are filled the same way: pending facts, never someone else's, a reported or a
denied one.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from typing import TYPE_CHECKING, Any

from .answer_support import fold
from .engine import _FREE_TEXT_MAX
from .item_vocab import CUE_STEMS, term_word
from .understand import (
    _NO_PHRASES,
    _NO_WORDS,
    KIN,
    Duration,
    _numbers,
    onset_buckets,
    parse_duration,
    reported_speech,
    tokens,
    yes_no_reply,
)

if TYPE_CHECKING:
    from .medicines import Lexicons

__all__ = [
    "AGE_ITEM",
    "COMPLAINT_ITEM",
    "MEDICINES_ITEM",
    "age_from_narrative",
    "alert_fact_from_narrative",
    "medicine_facts_from_narrative",
    "concerns_from_narrative",
    "covered_by_items",
    "is_medicine_item",
    "medicine_clauses",
    "merge_medicine_text",
    "FREE_TEXT_MAX",
    "ONSET_AMOUNT_ITEM",
    "ONSET_ITEM",
    "ONSET_UNIT_ITEM",
    "CUE_ITEMS",
    "complaint_from_narrative",
    "cue_facts_from_narrative",
    "dizziness_not_head_pain",
    "HEAD_WORDS",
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
_THANKS = frozenset(
    "sagolsun sagol sagolun tesekkur tesekkurler ederim allah razi olsun sukran sukranlar".split()
)
# Words that follow a greeting without content of their own ("merhaba ya", "selam hocam").
_PARTICLES = frozenset("ya yani iste hocam doktor doktorum bey hanim efendim abi abla".split())
# Two-word closings whose words are content alone ("sağ" is also a side).
_CLOSING_PHRASES = frozenset({"sag olun", "sag ol", "sag olsun", "cok sagolun", "cok tesekkurler"})
# A stated fear: a fear word, or a question whether it is a grave illness ("bu tümör mü?").
_FEAR = re.compile(r"^(?:kork\w*|endise\w*|kaygi\w*|kaygilan\w*|tedirgin\w*)$")
_GRAVE = re.compile(r"^(?:tumor\w*|kanser\w*|ur|urmu|felc\w*|inme\w*|enfarkt\w*|olecek\w*|olur)$")
_QUESTION = re.compile(r"^(?:mi|mu|misin|musun|miyim|muyum|midir|mudur)$")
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


def _fear(words: list[str], text: str = "") -> bool:
    """A clause that states a fear ("korkuyorum", "ben korkmak yani") or asks whether it is a grave
    illness ("bu tümör mü?")."""
    if any(_FEAR.match(w) for w in words):
        return True
    return any(_GRAVE.match(w) for w in words) and ("?" in text or any(_QUESTION.match(w) for w in words))


def _small_talk(words: list[str]) -> bool:
    """A clause that is a greeting, thanks, an identity or language note, or "X getirdi"."""
    if not words:
        return True
    if all(w in _GREETING or w in _THANKS or w in _PARTICLES for w in words) and not all(
        w in _PARTICLES for w in words
    ):
        return True
    if " ".join(words) in _CLOSING_PHRASES:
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

    def aside(piece: re.Match[str]) -> bool:
        words = [w for w in tokens(piece.group()) if w != "?"]
        return _small_talk(words) or _fear(words, piece.group())

    while pieces and aside(pieces[0]):
        pieces.pop(0)
    while pieces and aside(pieces[-1]):
        pieces.pop()
    if not pieces:
        return None
    start = pieces[0].start() + len(pieces[0].group()) - len(pieces[0].group().lstrip())
    end = pieces[-1].end()
    # A greeting word before the story or a thanks after it in the same clause ("karnım ağrıyor
    # sağolsun"); the story's own punctuation stays.
    inner = list(_WORD.finditer(text, start, end))
    greeted = False
    while inner and (_talk_word(inner[0].group()) or (greeted and fold(inner[0].group()) in _PARTICLES)):
        greeted = True
        start = inner.pop(0).end()
    while inner and (
        _talk_word(inner[-1].group())
        or (len(inner) > 2 and fold(f"{inner[-2].group()} {inner[-1].group()}") in _CLOSING_PHRASES)
    ):
        if not _talk_word(inner[-1].group()):
            inner.pop()
        end = inner.pop().start()
    if not inner:
        return None
    start += len(text[start:end]) - len(text[start:end].lstrip(" \t\n,;:-"))
    words = text[start:end].rstrip().rstrip(",;:-").rstrip()
    if yes_no_reply(words) is not None or " ".join(tokens(words)) in _CLOSING:
        return None
    words = words[:limit].rstrip()
    return words, start, start + len(words)


def concerns_from_narrative(text: str) -> list[str]:
    """The clauses of a story turn that state a fear ("bu tümör mü?", "korkuyorum"), as written, for
    the staff-only "Hastanın endişesi" line (sim review r3 m4). Never patient-facing text."""
    out = []
    for m in _PIECE.finditer(text):
        piece = m.group().strip()
        words = [w for w in tokens(piece) if w != "?"]
        if piece and _fear(words, piece):
            out.append(piece.rstrip(".,;"))
    return out


# Words that add nothing beyond the item they sit with ("tansiyonum var", "şeker hastasıyım").
_COVER_FILLER = frozenset(
    "var yok bir bi de da ve ile hem ayrica ben bende benim cok biraz hasta hastasiyim hastayim "
    "hastaligim hastaligi oldu olmak hep zaten bir de".split()
)


def covered_by_items(words: str, items: Iterable[tuple[str, Iterable[str]]]) -> bool:
    """Is every content word of ``words`` a term of one of ``items`` (``(item_id, labels)``, the other
    items this turn filled), so the turn says nothing more for the complaint (sim review r3 m4)?"""
    named = [(i, tuple(labels)) for i, labels in items]
    content = [w for w in tokens(words) if w != "?" and len(w) >= 3 and w not in _COVER_FILLER]
    if not content or not named:
        return False
    return all(any(term_word(i, labels, w) for i, labels in named) for w in content)


# --------------------------------------------------------------------------- medicines

# A clause about a medicine the patient takes: a use verb or a medicine word (folded word starts).
_MEDICINE_CUE = ("kullan", "ilac", "hap", "insulin", "igne", "surup", "damla", "krem", "sprey", "tablet")
_MEDICINE_WORD = _MEDICINE_CUE[1:]  # a medicine named, not only the verb


def is_medicine_item(item_id: str, labels: Iterable[str] = ()) -> bool:
    """The free-text list of the patient's medicines (``medicine_list`` and the eval catalogues'
    ``current_medications``): a label with "ilaç"."""
    return item_id in {"medicine_list", "current_medications"} or any(
        "ilac" in fold(label) for label in labels
    )


#: A clause about an allergy ("penisilin alerjim var", "aspirin dokunuyor"), never a medicine taken.
_ALLERGY = ("alerj", "dokun")
#: A medicine no longer taken ("eskiden … içerdim", "bıraktım", "doktor kesti").
_STOPPED = re.compile(r"^(?:birak\w*|eskiden|eskden|onceden|kesti\w*|kestim\w*|kesildi\w*)$")
#: A use verb in the rules fill (R7-M2): "ilaç kullanıyorum" without a named drug is still a medicine.
_USE = "kullan"


def _named(clause: str, lexicon: Lexicons | None) -> bool:
    """Does the clause name a medicine of the signed lexicon: a name said exactly or a class phrase
    ("tansiyon hapı", "ağrı kesici")? Never a fuzzy guess or an unknown word said with a number."""
    if lexicon is None:
        return False
    from .medicines import parse_medicines

    return any(e.match == "exact" or e.reason == "class_only" for e in parse_medicines(clause, lexicon))


def medicine_clauses(
    text: str, lexicon: Lexicons | None = None, pediatric: bool = True
) -> list[tuple[int, int]]:
    """(start, end) of each clause of ``text`` that names a medicine the patient takes: a use verb or
    medicine word, or (with the signed ``lexicon``, sim review r7 M2) a medicine the lexicon names
    ("her gün aspirin içiyom"); no negation, not about someone else (a relative or neighbour, or
    reported speech: "o da demir hapı mı içiyon dedi"), not denied or stopped by the very next clause
    ("…, içmiyorum ki"; sim review r6, R6-M4), not an allergy, not a medicine given up ("bıraktım").
    ``pediatric=False``: a clause about the patient's child ("oğlum ventolin kullanıyor") is left out."""
    from .medicines import denies_use  # local: medicines loads its lexicons lazily

    out = []
    parts = list(_clauses(text))
    for n, (start, end, words) in enumerate(parts):
        if not any(w.startswith(_MEDICINE_CUE) for w in words) and not _named(text[start:end], lexicon):
            continue
        if any(_DENY.match(w) for w in words) or any(_KIN.match(w) for w in words) or reported_speech(words):
            continue
        if any(w.startswith(_ALLERGY) for w in words) or any(_STOPPED.match(w) for w in words):
            continue
        if not pediatric and any(_CHILD.match(w) for w in words):
            continue
        after = parts[n + 1][2] if n + 1 < len(parts) else []
        if (
            after
            and not any(w.startswith(_MEDICINE_WORD) for w in after)
            and (denies_use(after) or any(_STOPPED.match(w) for w in after))
        ):
            continue
        out.append((start, end))
    return out


def _join_clauses(
    value: str,
    text: str,
    clauses: Iterable[tuple[int, int]],
    covered: Iterable[tuple[int, int]],
    limit: int,
) -> tuple[str, list[tuple[int, int]]]:
    from .normalise_tr import normalise_tr

    spans = list(covered)
    added: list[tuple[int, int]] = []
    parts = [value.strip()] if value.strip() else []
    for start, end in clauses:
        if any(a < end and start < b for a, b in spans):
            continue
        piece = normalise_tr(text[start:end]).strip()
        if piece and fold(piece) not in fold(", ".join(parts)):
            candidate = ", ".join([*parts, piece])
            if len(candidate) > limit:
                break
            parts.append(piece)
            added.append((start, end))
    return ", ".join(parts), added


def merge_medicine_text(
    value: str,
    text: str,
    covered: Iterable[tuple[int, int]],
    limit: int = 200,
    lexicon: Lexicons | None = None,
    pediatric: bool = True,
) -> tuple[str, list[tuple[int, int]]]:
    """A medicine list from one clause of ``text`` ("aspirin, ağrı kesici") plus every other medicine
    clause of the same text the value's spans (``covered``) leave out ("şeker hastasıyım metformin
    kullanıyorum"), in standard written form, so no drug named in another clause is lost (sim review
    r3 m3). Returns the value and the spans of the clauses added."""
    return _join_clauses(value, text, medicine_clauses(text, lexicon, pediatric), covered, limit)


#: The yes/no item "takes medicines regularly" of ``common.yaml`` and ``common_cocuk.yaml``.
MEDICINES_ITEM = "current_medicines"
#: The told medicine list's limit, the same as the model lane's merge.
_MEDICINE_LIST_MAX = 200


def medicine_facts_from_narrative(
    text: str, specs: Iterable[Mapping[str, Any]], pediatric: bool = False, lexicon: Lexicons | None = None
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r7 M2: the rules story fill of the patient's medicines (the GPU warming or the lane
    down). ``(item, value, spans)``: ``current_medicines`` "yes" and the free-text medicine list
    (``is_medicine_item``) joined from every own medicine clause (``medicine_clauses``, the model
    lane's merge) that names a drug of the signed ``lexicon`` or says a use verb ("ilaç kullanıyorum");
    never "doktor ilaç verdi". Only items of ``specs`` (the department's pack items), never red flags or
    derived items. Pending told facts: the patient checks them at the end (P2)."""
    allowed = {str(c["item_id"]): c for c in specs if not c.get("red_flag") and not c.get("derived_from")}
    clauses = [
        (start, end)
        for start, end in medicine_clauses(text, lexicon, pediatric)
        if _named(text[start:end], lexicon) or any(w.startswith(_USE) for w in tokens(text[start:end]))
    ]
    if not clauses:
        return []
    out: list[tuple[str, Any, list[tuple[int, int]]]] = []
    spec = allowed.get(MEDICINES_ITEM)
    if spec is not None and spec.get("kind") == "yes_no":
        out.append((MEDICINES_ITEM, "yes", [clauses[0]]))
    for item_id, spec in allowed.items():
        if spec.get("kind") == "free_text" and is_medicine_item(item_id, [str(spec.get("label_tr") or "")]):
            value, added = _join_clauses("", text, clauses, [], _MEDICINE_LIST_MAX)
            if value:
                out.append((item_id, value, added))
            break
    return out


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
# Someone else's story: "babam sigara içiyor", "eşim şeker hastası", "ailemde herkes içer" (pediatri: the
# child is the patient). One definition with the reply reader (``understand.KIN``, sim review r4 R4-C1).
_KIN = KIN
_CHILD = re.compile(r"^(?:oglum|kizim|cocugum|bebegim)\w*$")
_SPLIT = re.compile(r"[.,;:!?\n]+|\b(?:ama|fakat|ancak|lakin)\b", re.IGNORECASE)
_PAST_SMOKER = re.compile(r"^(?:birak\w*|eskiden|eskden|onceden)$")
# Pain words and the body words of ``pain_sites`` (a side is needed for an arm, a leg or a foot). The
# foot options "Sağ ayak" / "Sol ayak" are signed (revision 8, round-4 C4); a foot is never "Sağ bacak".
# A foot with no side names no option and stays in the patient's own complaint words.
_PAIN = ("agri", "sizl", "sanci", "zonk", "aciy", "acit", "yaniy", "batiy")
# Radiation verbs (sim review r6, R6-M7: "sağ bacağa iniyo"): a pain word only once the story named pain
# in an earlier clause. "in-" (iniyor, indi, iner; never "inme", a stroke), "vur-", "yayıl-".
_RADIATE = re.compile(r"^(?:ini(?:yo|yor|yi)\w*|indi\w*|iner\w*|vur(?:uyo|du|ar)\w*|yayil\w*)$")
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
    ("sag", "ayak"): "sag_ayak",
    ("sol", "ayak"): "sol_ayak",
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


#: The folded words that name the head as a pain site ("başım", "kafam").
HEAD_WORDS = frozenset(_SITES["bas"])
# "başım dönüyor" is dizziness, never a head pain site (sim review r5, R5-m12): "dönüyo", "dönme", "döndü".
_DIZZY = ("donu", "donme", "dondu", "doner")


def dizziness_not_head_pain(words: list[str]) -> bool:
    """Does the clause name the head only as dizziness ("başım dönüyo", "başım dönüyo karnım ağrıyo")?
    A head word not followed by a turning word is a head site; so is "başım dönüyor ve ağrıyor", whose
    pain word names no other site. Shared with the model lane's guard (``lanes.guards``)."""
    heads = [i for i, w in enumerate(words) if w in HEAD_WORDS]
    if not heads or any(i + 1 >= len(words) or not words[i + 1].startswith(_DIZZY) for i in heads):
        return False
    pain = any(w.startswith(_PAIN) for w in words)
    other_site = any(w in forms for code, forms in _SITES.items() if code != "bas" for w in words) or any(
        w.startswith(stems) for stems in _LIMB_STEMS.values() for w in words
    )
    return not pain or other_site


def _pain_named(words: list[str]) -> bool:
    return any(w.startswith(_PAIN) for w in words)


def _sites(words: list[str], radiating: bool = False) -> list[str]:
    """The body sites a clause names with a pain word, or with a radiation verb when ``radiating`` (an
    earlier clause of the story named pain: "belim ağrıyor. sağ bacağa iniyor", R6-M7)."""
    if not _pain_named(words) and not (radiating and any(_RADIATE.match(w) for w in words)):
        return []
    out: list[str] = []
    for code, forms in _SITES.items():
        if any(w in forms for w in words) and not (code == "bas" and dizziness_not_head_pain(words)):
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
    the arm with its side (pack revision 9, B3): "sol kol" → left_arm, "sağ kol" → right_arm, "iki
    kol", "her iki kol", "kollarım" or both sides → both_arms; an arm with no side is not filled (the
    question asks it). Then the back ("sırtıma vuruyor"). None when nothing is named."""
    if any(w.startswith(("cene", "boyn")) for w in words):
        return "jaw"
    sides: set[str] = set()
    for k, w in enumerate(words):
        if not w.startswith("kol") or w.startswith(_NOT_ARM):
            continue
        before = words[k - 1] if k > 0 else ""
        if w.startswith("kollar") or before in {"iki", "her"} or before.startswith("ikisi"):
            sides |= {"left", "right"}
        elif before.startswith("sol"):
            sides.add("left")
        elif before.startswith("sag"):
            sides.add("right")
        else:
            sides.add("")
    if len(sides) > 1:
        sides.discard("")
    if sides == {"left", "right"}:
        return "both_arms"
    if sides == {"left"}:
        return "left_arm"
    if sides == {"right"}:
        return "right_arm"
    if sides:
        return None
    if any(w.startswith("sirt") for w in words):
        return "back"
    return None


def cue_facts_from_narrative(
    text: str, specs: Iterable[Mapping[str, Any]], pediatric: bool = False, before: str = ""
) -> list[tuple[str, Any, int, int]]:
    """(item, value, start, end) for each cue item of ``specs`` (the department's pack items) that a
    clause of ``text`` names without a negation: "yes" for a yes/no item, ``current`` (or ``former``,
    "bıraktım") for smoking, ``arm`` or ``jaw`` for where chest pain spreads, the body sites said with
    a pain word for ``pain_sites``. Red flags other than ``CUE_RED_FLAGS`` and derived items are never
    filled; the first clause that names an item gives its span.

    ``pain_sites`` gathers the sites of every clause (its span runs from the first to the last), and a
    radiation verb ("iniyor", "vuruyor", "yayılıyor") names a site once an earlier clause of the story,
    of ``text`` or of ``before`` (the story's earlier turns), named pain (sim review r6, R6-M7)."""
    allowed = {
        str(c["item_id"]): c
        for c in specs
        if c.get("item_id") in CUE_ITEMS
        and (not c.get("red_flag") or c.get("item_id") in CUE_RED_FLAGS)
        and not c.get("derived_from")
    }
    out: dict[str, tuple[str, Any, int, int]] = {}

    def own(words: list[str]) -> bool:
        """The patient's own clause: not denied, not someone else's story ("babam sigara içiyor") or
        words ("doktor sigara içiyon mu dedi", R6-M4)."""
        if not words or _denied(words) or any(_KIN.match(w) for w in words) or reported_speech(words):
            return False
        return pediatric or not any(_CHILD.match(w) for w in words)

    pain_before = any(own(words) and _pain_named(words) for _, _, words in _clauses(before))
    for start, end, words in _clauses(text):
        if not own(words):
            continue
        radiating = pain_before
        pain_before = pain_before or _pain_named(words)
        for item_id, spec in allowed.items():
            codes = {str(o.get("code")) for o in spec.get("options") or []}
            if item_id == "pain_sites":
                sites = [c for c in _sites(words, radiating) if c in codes]
                if sites:
                    old = out.get(item_id)
                    if old is not None:
                        merged = list(dict.fromkeys([*old[1], *sites]))
                        out[item_id] = (item_id, merged, old[2], end)
                    else:
                        out[item_id] = (item_id, sites, start, end)
                continue
            if item_id in out:
                continue
            value: Any = None
            if any(_has(words, stems) for stems in CUE_STEMS.get(item_id, ())):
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


#: Words that deny an alert phrase said in the same clause ("kanama durmuyor değil", "öyle bir şey yok").
_ALERT_DENY = frozenset({"yok", "degil", "degildi", "hayir", "yoktu"})


def alert_fact_from_narrative(
    text: str, item_id: str, cues: Iterable[tuple[str, ...]], pediatric: bool = False
) -> tuple[str, str, int, int] | None:
    """Pack revision 10 (round-8 F18): ``(item_id, "yes", start, end)`` for the first own clause of
    ``text`` that says one of the decision table's alert ``cues`` for the red flag ``item_id`` (folded
    word stems, consecutive: "kanama durmuyor", "durmayan kanama"), with no denial word in the clause and
    not about someone else. A told fact, urgent like every red-flag fact: still asked directly and first
    (P6/P9), never an answer (P2). None when no clause says one."""
    phrases = [tuple(c) for c in cues if c]
    for start, end, words in _clauses(text):
        if not words or any(w in _ALERT_DENY for w in words) or any(_KIN.match(w) for w in words):
            continue
        if reported_speech(words) or (not pediatric and any(_CHILD.match(w) for w in words)):
            continue
        for phrase in phrases:
            n = len(phrase)
            if any(
                all(words[i + k].startswith(phrase[k]) for k in range(n)) for i in range(len(words) - n + 1)
            ):
                return item_id, "yes", start, end
    return None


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


# --------------------------------------------------------------------------- age

#: The number item "age in years" of ``common.yaml`` and ``common_cocuk.yaml`` (same id in both).
AGE_ITEM = "age_years"
#: "4 yaşında", "68 yaşındayım", "yaşındadır": the age now; never "yaşındayken" or "yaşından beri".
_AGE_WORD = re.compile(r"^yas(?:inda|indayim|indayiz|indadir|indaydi)$")


def age_from_narrative(
    text: str, low: float, high: float, pediatric: bool = False
) -> tuple[int, int, int] | None:
    """Sim review r7 M2: the age a story says ("4 yaşında", "kırk beş yaşındayım"), with the span of its
    clause, when exactly one whole number in ``low``..``high`` (the age item's own bounds) is said in an
    own clause (not a relative's, not reported, not denied; a child only in pediatrics). Two different
    ages are never guessed. A pending told fact, checked at the end (P2)."""
    found: list[tuple[int, int, int]] = []
    for start, end, words in _clauses(text):
        if not words or _denied(words) or any(_KIN.match(w) for w in words) or reported_speech(words):
            continue
        if not pediatric and any(_CHILD.match(w) for w in words):
            continue
        for n in _numbers(words):
            if n.end >= len(words) or not _AGE_WORD.match(words[n.end]) or n.typo:
                continue
            if float(n.value).is_integer() and low <= n.value <= high:
                found.append((int(n.value), start, end))
            else:
                return None  # an age out of bounds or not whole: nothing is guessed
    if len({v for v, _, _ in found}) != 1:
        return None
    return found[0]
