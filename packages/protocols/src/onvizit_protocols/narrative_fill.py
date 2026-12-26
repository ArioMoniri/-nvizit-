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
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import TYPE_CHECKING, Any

from .answer_support import (
    CONTRAST_WORDS,
    TR_AFFIRM_VERB,
    cue_affirmed_verb,
    cue_stands,
    denial_of_another,
    fold,
    tr_negative_verb,
)
from .engine import _FREE_TEXT_MAX
from .item_vocab import (
    CONTACT_CODES,
    CUE_STEMS,
    R25_CUE_STEMS,
    RED_FLAG_CUES,
    STORY_SYMPTOM_CONTEXT,
    cue_stems,
    fever_simile_spans,
    term_score,
    term_word,
)
from .normalise_tr import FIRST_PERSON_VERB, compound_stem, cue_forms, normalise_tr, stem_said
from .story_context import cue_context_ok, subject_said
from .understand import (
    _NO_PHRASES,
    _NO_WORDS,
    _YES_WORDS,
    KIN,
    Duration,
    _numbers,
    detect_intent,
    has_kin,
    kin_at,
    onset_buckets,
    parse_duration,
    reported_speech,
    strip_said_words,
    symptom_clause_said,
    symptom_negative,
    tokens,
    understand,
    yes_no_reply,
)

if TYPE_CHECKING:
    from .answer_support import ItemTerms
    from .medicines import Lexicons

__all__ = [
    "follow_answer_facts",
    "injury_verb_told",
    "asthma_story",
    "proxy_story",
    "alert_without_symptom",
    "chest_tightness_only",
    "chest_wheeze_only",
    "tightness_named",
    "SiteReading",
    "site_facts_from_text",
    "site_unsupported",
    "AGE_ITEM",
    "ALLERGY_ITEM",
    "ALLERGY_LIST_ITEM",
    "allergy_facts_from_narrative",
    "allergy_list_from_reply",
    "reaction_link",
    "ALMOST_EVERY_DAY",
    "ANTIPYRETIC_ITEM",
    "DIABETES_ITEM",
    "OCCASIONAL_NOTE",
    "STORY_CUE_ITEMS",
    "WEIGHT_ITEM",
    "answered_number",
    "weight_plausible",
    "COMPLAINT_ITEM",
    "MEDICINES_ITEM",
    "age_from_narrative",
    "alert_fact_from_narrative",
    "story_symptom_fact",
    "medicine_facts_from_narrative",
    "medicine_list_from_reply",
    "medicine_names_from_reply",
    "concerns_from_narrative",
    "covered_by_items",
    "is_medicine_item",
    "medicine_clauses",
    "merge_medicine_text",
    "FREE_TEXT_MAX",
    "ONSET_AMOUNT_ITEM",
    "ONSET_COUNT_ITEMS",
    "ONSET_ITEM",
    "ONSET_UNIT_ITEM",
    "CUE_ITEMS",
    "complaint_from_narrative",
    "cue_facts_for_table",
    "cue_facts_from_narrative",
    "told_part",
    "TOLD_PART_RELATED",
    "dizziness_not_head_pain",
    "HEAD_WORDS",
    "onset_facts_from_narrative",
    "onset_from_narrative",
    "DETAIL_CUE_ITEMS",
    "SEVERITY_ITEM",
    "SEVERITY_PEAK_ITEM",
    "peak_from_reply",
    "reply_facts_from_text",
    "reply_residue",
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
#: Sim review r12 M1: the onset number items (revision 11, ``ddx_onset_*`` modules, asked "only when
#: the onset answer gave a bucket and no number"), by onset bucket: (item, the unit the story must say,
#: the item's signed bounds). A year said with the months bucket is counted in months, as the item's
#: own question allows ("yılı aya çevirmeden de söyleyebilirsiniz"); no other unit is converted.
ONSET_COUNT_ITEMS: dict[str, tuple[str, str, int, int]] = {
    "few_days": ("onset_days_count", "day", 1, 13),
    "weeks": ("onset_weeks_count", "week", 1, 8),
    "months": ("onset_months_count", "month", 1, 600),
}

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
#: Sim review r17 M9: a filler at the very start of the complaint ("yani iki ay …"), whatever comes before it.
#: A trailing "yani" stays (test_narrative_first keeps "… çok su içmek yani"). Not "mafi" (Arabic "no":
#: "mafi güç" is "no strength").
_EDGE_FILLER = frozenset({"yani", "neyse"})
#: C-SIM finding 7 (kit 3f.2b): a topic-shift word opening a clause ("…, hava da çok soğuk bugün, neyse
#: kolumda kaşıntılı kızarıklık var"): what came before it, naming no symptom, is chatter, not the story.
_PIVOTS = (("neyse",), ("her", "neyse"), ("velhasil",), ("kisacasi",))
# Two-word closings whose words are content alone ("sağ" is also a side).
_CLOSING_PHRASES = frozenset({"sag olun", "sag ol", "sag olsun", "cok sagolun", "cok tesekkurler"})
# A stated fear: a fear word, or a question whether it is a grave illness ("bu tümör mü?").
_FEAR = re.compile(r"^(?:kork\w*|endise\w*|kaygi\w*|kaygilan\w*|tedirgin\w*)$")
_GRAVE = re.compile(r"^(?:tumor\w*|kanser\w*|ur|urmu|felc\w*|inme\w*|enfarkt\w*|olecek\w*|olur)$")
_QUESTION = re.compile(r"^(?:mi|mu|misin|musun|miyim|muyum|midir|mudur)$")
#: A grave word with the question particle glued on ("tumormu", "kansermi"; sim review r9 m6).
_GLUED_QUESTION = re.compile(r"^(?:tumor|kanser|felc|inme|ur)(?:mu|mi|mudur|midir)$")
#: "olmasın", "olmasin": a wish that it is not (a fear) beside a grave word ("kanser olmasın").
_WISH_NOT = ("olmasin", "olmasa")
_IDENTITY_HEAD = frozenset({"ben", "adim", "ismim"})
_BROUGHT = re.compile(r"^getir(?:di|dim|diler|en)\w*$")
_LANGUAGE = frozenset({"turkce", "turkcem", "turkcemiz"})
#: A turn that only closes the story ("bu kadar", "başka yok") adds nothing to the complaint.
_CLOSING = frozenset({"bu kadar", "o kadar", "baska yok", "yok baska", "hepsi bu", "bu kadar yani"})
# Clause breaks for the complaint trim: sentence ends, commas and line breaks.
_PIECE = re.compile(r"[^.,;!?\n]+[.,;!?\n]*")


@dataclass(frozen=True)
class _Piece:
    """A piece of a story turn (a ``_PIECE`` match or a part of one), read like a match."""

    text: str
    a: int
    b: int

    def group(self) -> str:
        return self.text[self.a : self.b]

    def start(self) -> int:
        return self.a

    def end(self) -> int:
        return self.b


def _pieces(text: str) -> list[_Piece]:
    """The ``_PIECE`` pieces of ``text``; sim review r21 C5: a piece that names a symptom and then a fear
    ("dün geceden beri kanamam var korktum çok") is two pieces (``_concern_cut``), so the symptom stays in
    the complaint and only the fear words go to the concern line."""
    out: list[_Piece] = []
    for m in _PIECE.finditer(text):
        cut = _concern_cut(m.group())
        if cut is None:
            out += _contact_split(_Piece(text, m.start(), m.end()))
        else:
            out += [_Piece(text, m.start(), m.start() + cut[0]), _Piece(text, m.start() + cut[1], m.end())]
    return out


# Sim review r30 (T3): a contact the patient gave in the story ("telefonum 0500 …", "e-posta adresim …") is
# masked before anything reads it (the API's ``mask_contacts``, the identity placeholder kept). The phrase
# around the placeholder and a request to use it ("sonuçları oraya da yazabilirsiniz") are no complaint.
#: The identity placeholder the API masks a contact with.
CONTACT_PLACEHOLDER = "[KİMLİK]"
#: Folded words that name a contact: "telefonum", "numaram", "mailim", "e-postam", "adresim", "tc".
_CONTACT_NOUN = re.compile(
    r"^(?:telefon\w*|tel|numara\w*|cep\w*|gsm|mail\w*|email\w*|eposta\w*|posta\w*|adres\w*|iletisim\w*"
    r"|whatsapp\w*|watsap\w*|sms|tc|kimlik\w*)$"
)
#: A request to use a contact ("yazabilirsiniz", "arayın", "gönderin", "ulaşabilirsiniz", "bildirin").
_CONTACT_REQUEST = re.compile(
    r"^(?:yaz|gonder|yolla|ara|ulas|bildir|ilet|mesaj|haber)\w*(?:siniz|sin|in|un|yin|yun|iniz|unuz|yiniz)$"
)
#: Words of a contact phrase around the placeholder ("benim cep telefonum …", "… numarasından da").
_CONTACT_GLUE = frozenset("benim bana bize e ev is no da de olur dur dir tur tir ki ya yani".split())
#: A request that points at a contact ("oraya", "buraya", "o numaraya").
_CONTACT_THERE = frozenset("oraya buraya suraya oradan buradan ona".split())


def _contact_word(word: str) -> bool:
    return bool(_CONTACT_NOUN.match(word) or _CONTACT_REQUEST.match(word))


def _contact_split(piece: _Piece) -> list[_Piece]:
    """Sim review r30 (T3): ``piece`` cut around a contact phrase (the placeholder with the contact words
    and requests beside it, ``_CONTACT_NOUN`` / ``_CONTACT_REQUEST``): the words before and after it stay
    pieces of their own, so a symptom said in the same clause stays in the complaint ("telefonum
    [KİMLİK] öksürüğüm var" → "öksürüğüm var"). A placeholder with no contact word beside it is kept."""
    raw = piece.group()
    at = raw.find(CONTACT_PLACEHOLDER)
    if at < 0:
        return [piece]
    spans = list(_WORD_SPAN.finditer(raw))
    keys = [fold(m.group()) for m in spans]
    inside = [k for k, m in enumerate(spans) if at <= m.start() < at + len(CONTACT_PLACEHOLDER)]
    if not inside:
        return [piece]
    first, last = inside[0], inside[-1]
    while first > 0 and (_contact_word(keys[first - 1]) or keys[first - 1] in _CONTACT_GLUE):
        first -= 1
    while last + 1 < len(keys) and (_contact_word(keys[last + 1]) or keys[last + 1] in _CONTACT_GLUE):
        last += 1
    if not any(_contact_word(k) for k in keys[first : last + 1]):
        return [piece]
    a = piece.a + spans[first].start() if first < inside[0] else piece.a + at
    b = piece.a + spans[last].end() if last > inside[-1] else piece.a + at + len(CONTACT_PLACEHOLDER)
    if last + 1 == len(keys):
        b = piece.b  # the clause's own punctuation goes with the contact
    out = [_Piece(piece.text, piece.a, a)] if piece.text[piece.a : a].strip(" \t,;:-") else []
    out.append(_Piece(piece.text, piece.a if not out else a, b))
    if piece.text[b : piece.b].strip(" \t,;:-.!?\n"):
        out.append(_Piece(piece.text, b, piece.b))
    elif b < piece.b:
        out[-1] = _Piece(piece.text, out[-1].a, piece.b)
    return out


def _contact_piece(piece: _Piece) -> bool:
    """Sim review r30 (T3): a piece that is only a masked contact ("telefonum [KİMLİK]", "e-posta adresim
    [KİMLİK]"): the placeholder with a contact word, and no symptom or site."""
    words = [w for w in tokens(piece.group()) if w != "?"]
    return (
        CONTACT_PLACEHOLDER in piece.group()
        and any(_contact_word(w) for w in words)
        and not _symptom_words(words)
    )


def _contact_request(piece: _Piece, contact_said: bool) -> bool:
    """Sim review r30 (T3): a request to use a contact ("sonuçları oraya da yazabilirsiniz", "beni arayın")
    in a turn that gave one (``contact_said``) or pointing at one ("oraya yazın"); never with a symptom."""
    words = [w for w in tokens(piece.group()) if w != "?"]
    return (
        any(_CONTACT_REQUEST.match(w) for w in words)
        and (contact_said or any(w in _CONTACT_THERE for w in words))
        and not _symptom_words(words)
    )


_WORD = re.compile(r"[^\W_]+")


# Words stripped one by one at the edge of the story ("merhaba basım çatlıyor", "… sağolsun").
_EDGE_WORDS = frozenset(
    "merhaba merhabalar selam selamlar selamun aleykum aleykumselam gunaydin hello".split()
) | (_THANKS - {"allah", "razi", "olsun", "ederim"})


def _talk_word(word: str) -> bool:
    return fold(word) in _EDGE_WORDS


def _fear(words: list[str], text: str = "") -> bool:
    """A clause that states a fear ("korkuyorum", "ben korkmak yani") or asks whether it is a grave
    illness ("bu tümör mü?"; sim review r9 m6: the question particle glued on, "tumormu", or "olmasın":
    "kanser olmasın")."""
    if any(_FEAR.match(w) for w in words):
        return True
    grave = [w for w in words if _GRAVE.match(w)]
    if not grave:
        return False
    if "?" in text or any(_QUESTION.match(w) or w.startswith(_WISH_NOT) for w in words):
        return True
    return any(_GLUED_QUESTION.match(w) for w in grave)


#: Sim review r11b M3: an opener with no content ("valla kızım nerden başlasam", "ne diyeyim"): the
#: words beside it are particles or vocatives only.
_OPENERS = frozenset(
    {
        "nerden baslasam",
        "nereden baslasam",
        "nerden baslayayim",
        "nereden baslayayim",
        "nerden baslayim",
        "ne diyeyim",
        "ne diyim",
        "ne deyim",
        "ne diyeyim ki",
        "ne diyim ki",
    }
)
_OPENER_GLUE = frozenset("valla vallahi billahi simdi hani yani iste ya ki bilmem bilmiyorum".split())


def _opener(words: list[str]) -> bool:
    """A clause that only opens the story ("valla kızım nerden başlasam", "ne diyeyim yani")."""
    rest = [w for w in words if w not in _OPENER_GLUE and w not in _PARTICLES and w not in _VOCATIVES]
    return bool(rest) and " ".join(rest) in _OPENERS


def _small_talk(words: list[str]) -> bool:
    """A clause that is a greeting, thanks, an identity or language note, "X getirdi" or an opener
    ("nerden başlasam", sim review r11b M3)."""
    if not words:
        return True
    if _opener(words):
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
    if len(words) <= 4 and words[0] in _TELL_OBJECT and _TELL_VERB.match(words[-1]):
        return True  # sim review r18 m6: "onu da söyliyim", "bunu da ekleyeyim"
    return False


#: Sim review r18 m6: a telling filler ("onu da söyleyeyim", "bunu da ekleyim", "şunu da belirteyim").
_TELL_OBJECT = frozenset({"onu", "bunu", "sunu", "onlari", "bunlari"})
_TELL_VERB = re.compile(r"^(?:soyl|soyli|belirt|ekl|yaz|anlat)\w*(?:eyim|ayim|iyim|yim|im)$")


#: History words of a story clause (sim review r8 F9/F14): a condition said as known ("şekerim var",
#: "tansiyon hastasıyım", "astımım var"), smoking, a medicine taken, an allergy, an operation, the age.
_CONDITION = ("seker", "diyabet", "tansiyon", "astim", "kolesterol", "tiroid", "guatr", "koah", "prostat")
#: Known conditions without their own yes/no item (diabetes and hypertension have one): r10 M8. Sim review
#: r20 (minor): "şekeri var bi de prostat" keeps the prostate in the list.
_OTHER_CONDITION = ("astim", "kolesterol", "tiroid", "guatr", "koah", "prostat")
_KNOWN = re.compile(r"^(?:var|vardi|varmis|hasta\w*|hap\w*|ilac\w*|kullan\w*|insulin\w*)$")
_HISTORY_WORDS = (
    "sigara",
    "alerj",
    "allerg",
    "ameliyat",
    "kullan",
    "ilac",
    "insulin",
    "tablet",
    "surup",
    "derman",
)
_PILL = re.compile(r"^hap(?:i|im|imi|imin|ini|lar\w*|larim\w*)?$")  # never "hapşırık"
_PATIENT_OF = re.compile(r"^hastas(?:i|iyim|iyiz|im|isin|idir)$")  # "şeker hastasıyım", "kalp hastası"


def _history_piece(words: list[str]) -> bool:
    """A clause of the patient's history, not the complaint: a relative's story, smoking, a medicine,
    an allergy or operation, the age, or a known condition ("şekerim var", "kalp hastasıyım"). "Şekerim
    yükseldi" or "tansiyonum çıktı" are complaints: a condition word needs "var", "hasta…", a pill."""
    if not words:
        return False
    if has_kin(words) or any(_AGE_WORD.match(w) or _PATIENT_OF.match(w) for w in words):
        return True
    if any(w.startswith(_HISTORY_WORDS) or _PILL.match(w) for w in words):
        return True
    if any(w in _CHILDHOOD for w in words) and any(_KNOWN.match(w) for w in words):
        return True  # sim review r18 m6: "çocukken egzama vardı bende" is history
    return any(w.startswith(_CONDITION) for w in words) and any(_KNOWN.match(w) for w in words)


#: Sim review r10 M10: words that address the listener ("kızım, …", "… yavrum"), stripped at a clause's
#: edge outside pediatrics (there "kızım", "oğlum" is the child). "canım" only apart from the rest by
#: punctuation or at the end: "canım yanıyor" is the complaint itself.
_VOCATIVES = frozenset("kizim yavrum oglum evladim canim hocam".split())
_VOCATIVE_LOOSE = frozenset({"canim"})


def _vocative_piece(words: list[str]) -> bool:
    """A clause of vocatives and particles only ("kızım", "hocam ya")."""
    return (
        bool(words)
        and all(w in _VOCATIVES or w in _PARTICLES for w in words)
        and any(w in _VOCATIVES for w in words)
    )


#: Sim review r24 S5: an amount the patient told ("3 kilo aldım", "5 kg verdim", "39 derece"): a number
#: (digits or a number word) right before a unit word (folded).
_AMOUNT_UNIT = re.compile(r"^(?:kilo\w*|kg|derece\w*|gram\w*)$")


def _told_amount(words: list[str]) -> bool:
    """Sim review r24 S5: does the piece tell an amount ("3 kilo aldım")? Kept in the complaint words:
    no pack item holds the amount."""
    return any(
        (a[:1].isdigit() or a in _NUMBER_WORDS) and _AMOUNT_UNIT.match(b)
        for a, b in zip(words, words[1:], strict=False)
    )


#: Sim review r26 N4: a noun the patient owns ("uykularım", "uykum"; folded 1st-person possessive) and a
#: finite verb about it ("kaçtı", "düştü", "bulanıyo", "artmış"). Word shapes only, no new word.
_OWNED = re.compile(r"^\w{2,}[iu]m$")
_FINITE_THIRD = re.compile(r"^\w{2,}(?:[dt][iu]|[iu]?yor|[iu]?yo|m[iu]s)$")


def _own_change(words: list[str]) -> bool:
    """Sim review r26 N4: a clause that tells a change in the patient's own body or life with a verb
    ("uykularım kaçtı"): a symptom clause even where no table has the word, never filler. Never a
    relative's doing ("kızım getirdi beni", "annem getirdi": who came with the patient)."""
    return any(
        _OWNED.match(w)
        and w not in _VOCATIVES
        and not kin_at(words, k)
        and _FINITE_THIRD.match(nxt)
        and not _OWNED.match(nxt)
        for k, (w, nxt) in enumerate(zip(words, words[1:], strict=False))
    )


def _pivot_index(clauses: Sequence[list[str]]) -> int:
    """C-SIM finding 7 (kit 3f.2b): the index of the last clause that opens with a topic-shift word
    (``_PIVOTS``: "neyse", "her neyse") when no clause before it names a symptom or a body site, else 0.
    The clauses before it are chatter ("Otoparkta yer bulamadım yarım saat döndüm, hava da çok soğuk
    bugün, neyse kolumda kaşıntılı kızarıklık var"): neither the complaint nor its start."""
    for k in range(len(clauses) - 1, 0, -1):
        words = clauses[k]
        if any(tuple(words[: len(p)]) == p for p in _PIVOTS):
            return 0 if any(_medical_words(c) for c in clauses[:k]) else k
    return 0


#: C-MED 8023921031: illness event verbs ("Dün bayıldım", "Kalbim çarpıyor", "nefesim daralıyor").
_ILLNESS_VERBS = ("bayil", "kus", "dust", "dusu", "kana", "uyus", "daral", "carp", "tutul", "kasil", "titre")
#: "dön-" is dizziness only as it happens to the patient ("dönüyor", "döndü"), never "döndüm" (circled).
_SPIN = re.compile(r"^don(?:uyor\w*|du|dugu\w*|me\w*|er|ecek\w*)$")
#: Weather and clock words that a pack label also uses as a qualifier ("Göğüs ağrısıyla soğuk ter", "… süre
#: (saat)"): alone they never make a clause medical; the whole term still does.
_EVERYDAY_LABEL_WORDS = frozenset({"soguk", "sicak", "saat"})
#: The three-letter item stems that are medical by themselves (kus-, şiş-, üşü-, yut-, hap, bat-, çiş, göz,
#: düğ-, vur-, düş-); other short stems ("gel-", "ver-", "yap-", "gün") are everyday words.
_SHORT_MEDICAL_STEMS = frozenset(
    {"kus", "sis", "usu", "yut", "hap", "bat", "cis", "goz", "dug", "vur", "dus"}
)


@lru_cache(maxsize=2)
def _pack_terms(packs_dir: str) -> tuple[frozenset[str], tuple[tuple[tuple[str, ...], bool], ...]]:
    """Every item term of every pack (labels and ``ITEM_SYNONYMS``, as the reply reader names items):
    the single distinct label words and their stems, and the multi-word terms (``prefix``: stems)."""
    import yaml

    from .item_vocab import term_lists

    single: set[str] = set()
    multi: set[tuple[tuple[str, ...], bool]] = set()
    for path in sorted(Path(packs_dir).glob("*.yaml")):
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        for item in data.get("items") or []:
            if not isinstance(item, dict) or not item.get("id"):
                continue
            labels = [str(item[k]) for k in ("label_tr",) if item.get(k)]
            for toks, _weight, prefix in term_lists(str(item["id"]), labels):
                if len(toks) == 1 and not prefix:
                    single.add(toks[0])
                elif len(toks) == 1 and (toks[0] in _EVERYDAY_LABEL_WORDS or toks[0] == "don"):
                    continue  # a weather or clock word alone; "dön-" is read by ``_SPIN``
                elif len(toks) == 1 and len(toks[0]) <= 3 and toks[0] not in _SHORT_MEDICAL_STEMS:
                    continue  # an everyday verb stem ("gel-", "ver-", "yap-") starts nearly any clause
                else:
                    multi.add((tuple(toks), prefix))
    return frozenset(single - _EVERYDAY_LABEL_WORDS), tuple(sorted(multi))


def _packs_dir() -> str | None:
    import os

    explicit = os.environ.get("ONVIZIT_PACKS_DIR", "").strip()
    if explicit:
        return explicit
    from .medicines import default_lexicon_dir

    beside = Path(default_lexicon_dir()).parent / "packs"
    return str(beside) if beside.is_dir() else None


def _medical_words(words: list[str]) -> bool:
    """C-MED 8023921031: does a clause carry any medical content: a symptom or body site
    (``_symptom_words``), a change in the patient ("kalbim", "nefesim"), an illness event verb, or any term
    of any pack item (red flags and RED inputs included)? Text is cut as chatter only when this is False;
    when in doubt it is kept (over-long is acceptable, a dropped symptom is not)."""
    if _symptom_words(words) or _own_change(words) or any(w.startswith(_CONDITION) for w in words):
        return True
    if any(w.startswith(_ILLNESS_VERBS) or _SPIN.match(w) for w in words):
        return True
    where = _packs_dir()
    if where is None:
        return True  # no pack terms to tell chatter by: keep the text
    single, multi = _pack_terms(where)
    if any(w in single or any(w.startswith(s) and len(s) >= 5 for s in single) for w in words):
        return True
    for toks, prefix in multi:
        if all(any(w.startswith(t) if prefix else w == t for w in words) for t in toks):
            return True
    return False


def _filler_lead(words: list[str]) -> int:
    """The number of words of a filler opening before a contrast word in the complaint's first clause
    ("kızım getirdi beni ama 3 gündür başım ağrıyor": who brought the patient), 0 when there is none: the
    opening is filler (``_filler_piece``) and what follows names a symptom."""
    for k, w in enumerate(words):
        if w in CONTRAST_WORDS and 0 < k < len(words) - 1:
            lead, rest = words[:k], words[k + 1 :]
            if _filler_piece(lead, " ".join(lead)) and _symptom_words(rest):
                return k + 1
            return 0
    return 0


def _filler_piece(words: list[str], said: str) -> bool:
    """Sim review r16 m4: a piece with no symptom or site word, no condition word ("şekerim yükseldi")
    and no time ("3 haftadır"): filler when it comes before the complaint ("o olmasa gelemezdim valla.").
    Sim review r24 S5: never a piece that tells an amount ("3 kilo aldım"); r26 N4: nor one that tells a
    change in the patient ("uykularım kaçtı")."""
    if _medical_words(words) or _told_amount(words):
        return False  # C-MED 8023921031: any medical content stays ("Nefes alamıyorum", "Siyah dışkı yaptım")
    return parse_duration(said) is None


def complaint_from_narrative(
    text: str, limit: int = FREE_TEXT_MAX, history_alone: bool = True, pediatric: bool = False
) -> tuple[str, int, int] | None:
    """The patient's words of a narrative turn, trimmed to ``limit``, with their span in ``text``
    (``start``, ``end``); small talk at the start or the end of the turn left out. ``None`` for a
    blank turn, one that is only small talk, or one that only answers yes/no or closes the story.
    ``history_alone=False`` (a later turn, the complaint already told): ``None`` for a turn of
    history only ("40 yıldır sigara içerim, tansiyonum var"), which adds nothing to the complaint.
    Outside pediatrics (``pediatric=False``) a vocative at a clause's edge ("kızım, …", sim review r10
    M10) is left out, and a turn of vocatives alone gives no complaint."""
    pieces = [m for m in _pieces(text) if m.group().strip()]
    # Sim review r30 (T3): a masked contact and a request to use it are left out wherever they stand; the
    # words around them stay one complaint.
    said = any(_contact_piece(p) for p in pieces)
    contacts = [p for p in pieces if _contact_piece(p) or _contact_request(p, said)]
    pieces = [p for p in pieces if p not in contacts]

    def aside(piece: _Piece) -> bool:
        words = [w for w in tokens(piece.group()) if w != "?"]
        if not pediatric and _vocative_piece(words):
            return True
        return _small_talk(words) or _fear(words, piece.group())

    def vocative(k: int, words: list[re.Match[str]], lead: bool) -> bool:
        key = fold(words[k].group())
        if pediatric or key not in _VOCATIVES:
            return False
        if key not in _VOCATIVE_LOOSE:
            return True
        if lead:  # "canım, …" yes; "canım yanıyor" no
            return k + 1 < len(words) and bool(
                re.search(r"[.,;:!?]", text[words[k].end() : words[k + 1].start()])
            )
        return True

    while pieces and aside(pieces[0]):
        pieces.pop(0)
    while pieces and aside(pieces[-1]):
        pieces.pop()
    if not pieces:
        return None
    pivot = _pivot_index([[w for w in tokens(p.group()) if w != "?"] for p in pieces])
    if pivot:
        pieces = pieces[pivot:]

    # Sim review r8 F14: the complaint is the first complaint clause(s), not the history, smoking,
    # medicines, a relative's illness or a fear the patient adds after it ("…, bu tümör mü??
    # tansiyonum var, 40 yıldır sigara içerim"). A turn of history alone keeps its words as before.
    # Sim review r11b M3: someone else's clause ("ama onunki safra kesesiymiş", "komşum … dedi") is off
    # too, and the run kept is the first one that names a symptom or a body site; the first run only
    # when none does.
    def piece_words(p: _Piece) -> list[str]:
        return [w for w in tokens(p.group()) if w != "?"]

    history = [_history_piece(piece_words(p)) for p in pieces]
    for k in range(1, len(pieces) if not history_alone else 0):
        # Sim review r15 M4: in a later turn (the complaint already told), a piece with no symptom or site
        # word right after a history piece goes on with it ("sigara içiyorum kırk senedir, bırakamadım."):
        # history too, never a complaint fragment. A first turn keeps "şekerim var, kontrole geldim".
        if history[k - 1] and not history[k] and not _symptom_words(piece_words(pieces[k])):
            history[k] = True
    off = [aside(p) or history[k] or _other_person(piece_words(p)) for k, p in enumerate(pieces)]
    if all(off) and not history_alone:
        return None
    # A turn of history alone keeps its history words, never someone else's clause or an aside.
    others = [aside(p) or _other_person(piece_words(p)) for p in pieces]
    if all(off) and all(others):
        return None
    if all(off):
        pieces = pieces[others.index(False) : len(others) - others[::-1].index(False)]
    if not all(off):
        runs: list[tuple[int, int]] = []
        k = 0
        while k < len(pieces):
            if off[k]:
                k += 1
                continue
            first = k
            while k + 1 < len(pieces) and not off[k + 1]:
                k += 1
            runs.append((first, k))
            k += 1
        first, last = next(
            (
                r
                for r in runs
                if any(
                    _symptom_words(piece_words(p)) or _told_amount(piece_words(p))
                    for p in pieces[r[0] : r[1] + 1]
                )
            ),
            runs[0],
        )
        while (
            first < last
            and _filler_piece(piece_words(pieces[first]), pieces[first].group())
            and not all(_SUBCLAUSE.match(w) for p in pieces[first + 1 : last + 1] for w in piece_words(p))
        ):
            # Sim review r16 m4: a filler piece before the first symptom piece, with no symptom, site,
            # condition or time word ("o olmasa gelemezdim valla."), is no part of the complaint.
            # Sim review r17 M9: never when it leaves a fragment shorter than a clause ("kalkınca").
            first += 1
        pieces = pieces[first : last + 1]
    start = pieces[0].start() + len(pieces[0].group()) - len(pieces[0].group().lstrip())
    end = pieces[-1].end()
    # A greeting word before the story or a thanks after it in the same clause ("karnım ağrıyor
    # sağolsun"); the story's own punctuation stays.
    inner = list(_WORD.finditer(text, start, end))
    greeted = False
    while inner and (
        _talk_word(inner[0].group())
        or (greeted and fold(inner[0].group()) in _PARTICLES)
        or fold(inner[0].group()) in _EDGE_FILLER
        or (len(inner) > 1 and fold(inner[0].group()) == "her" and fold(inner[1].group()) == "neyse")
        or vocative(0, inner, True)
    ):
        greeted = True
        start = inner.pop(0).end()
    while inner and (
        _talk_word(inner[-1].group())
        or vocative(len(inner) - 1, inner, False)
        or (len(inner) > 2 and fold(f"{inner[-2].group()} {inner[-1].group()}") in _CLOSING_PHRASES)
    ):
        if not _talk_word(inner[-1].group()) and not vocative(len(inner) - 1, inner, False):
            inner.pop()
        end = inner.pop().start()
    if not inner:
        return None
    start += len(text[start:end]) - len(text[start:end].lstrip(" \t\n,;:-"))
    # Who brought the patient, before "ama" in the same clause, is filler too.
    lead = _filler_lead([fold(m.group()) for m in inner])
    if lead and lead < len(inner):
        start = inner[lead].start()
    words = text[start:end].rstrip().rstrip(",;:-").rstrip()
    inside = [p for p in contacts if p.a < start + len(words) and p.b > start]
    shown = _without(text, start, start + len(words), inside) if inside else words
    if yes_no_reply(shown) is not None or " ".join(tokens(shown)) in _CLOSING:
        return None
    if shown != words:
        return shown[:limit].rstrip(), start, start + len(words)
    words = words[:limit].rstrip()
    lone = tokens(words)
    if not history_alone and len(lone) < _CLAUSE_WORDS_MIN and all(_SUBCLAUSE.match(w) for w in lone):
        return None  # Sim review r17 M9: a later turn's lone sub-clause word ("kalkınca") is no complaint
    return words, start, start + len(words)


def _without(text: str, start: int, end: int, cut: Sequence[_Piece]) -> str:
    """Sim review r30 (T3): ``text[start:end]`` without the pieces ``cut`` (a masked contact inside the
    complaint), the words around them joined as written."""
    out, at = "", start
    for p in sorted(cut, key=lambda p: p.a):
        if p.a >= at and p.b <= end:
            out, at = out + text[at : p.a], p.b
        elif p.a < end < p.b and p.a >= at:
            out, at = out + text[at : p.a], end
    out += text[at:end]
    return re.sub(r"\s+([,;:.])", r"\1", re.sub(r"\s{2,}", " ", out)).strip().rstrip(",;:-").rstrip()


#: Sim review r17 M9: a complaint piece of fewer words is a fragment, not a clause.
_CLAUSE_WORDS_MIN = 2
#: A word that only opens a sub-clause (a converb, folded: "kalkınca", "yiyince", "yürürken", "kalkıp").
_SUBCLAUSE = re.compile(r"^\w{2,}(?:inca|ince|unca|unce|ken|ip|up)$")


#: Sim review r11b M3: words that put a clause on someone else ("onunki", "komşum", "arkadaşımın").
_OTHER_PERSON = re.compile(r"^(?:onunki\w*|onun|onlarin|komsu\w*|arkadasi\w*|arkadasim\w*)$")
#: "… dedi", "… diyor", "dediler": someone else's words (never the patient's "dedim").
_SAID_BY_OTHER = re.compile(r"^(?:dedi|dediler|demis|demisler|diyor|diyo|soyledi|soylemis)$")


def _other_person(words: list[str]) -> bool:
    """A clause about someone else or in someone else's words ("ama onunki safra kesesiymiş", "komşum
    da öyleydi", "doktor ülser dedi"): never the complaint (sim review r11b M3)."""
    if not words:
        return False
    return (
        any(_OTHER_PERSON.match(w) for w in words)
        or any(_SAID_BY_OTHER.match(w) for w in words)
        or reported_speech(words)
    )


#: Sim review r19 m5: symptoms the body-site table has no word for, so a complaint clause of chills or a
#: fever ("bir de titreme geliyo, üşüyorum", "ateşim de var gibi") is never trimmed as filler.
_SYMPTOM_STEMS = (
    "ates", "titre", "titri", "usuy", "usudu", "usume", "kusuy", "kustu", "kusma", "bulanti", "ishal",
    "oksur", "halsiz", "lekelen", "kanama", "kaniy",
    # C-SIM finding 7 (kit 3f.2b): the nausea verb ("Midem bulanıyor."), so it is never filler.
    "bulaniy", "bulandi", "bulanir", "bulanma",
)  # fmt: skip


def _symptom_words(words: list[str]) -> bool:
    """Does a clause name a symptom or a body site (a pain word, the body-site table's symptom or site
    words)? The complaint run is the first such run (sim review r11b M3)."""
    if _pain_named(words) or any(w.startswith(_SYMPTOM_STEMS) for w in words):
        return True
    try:
        from .body_sites import load_body_sites

        table = load_body_sites()
    except (OSError, ValueError):
        return False
    return bool(table.symptoms_in(words) or table.sites_in(words))


def concerns_from_narrative(text: str) -> list[str]:
    """The clauses of a story turn that state a fear ("bu tümör mü?", "korkuyorum"), as written, for
    the staff-only "Hastanın endişesi" line (sim review r3 m4). Never patient-facing text."""
    out = []
    for m in _pieces(text):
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
#: Sim review r22 C15: a medicine that ran out ("spreyim vardı o bitti", "ilacım bitmişti") is stopped too.
_STOPPED = re.compile(
    r"^(?:birak\w*|eskiden|eskden|onceden|kesti\w*|kestim\w*|kesildi\w*|bitti\w*|bitmis\w*)$"
)
#: A use verb in the rules fill (R7-M2): "ilaç kullanıyorum" without a named drug is still a medicine.
_USE = "kullan"


def _named(clause: str, lexicon: Lexicons | None) -> bool:
    """Does the clause name a medicine of the signed lexicon: a name said exactly or a class phrase
    ("tansiyon hapı", "ağrı kesici")? Never a fuzzy guess or an unknown word said with a number."""
    if lexicon is None:
        return False
    from .medicines import parse_medicines

    entries = parse_medicines(clause, lexicon)
    if any(e.match == "exact" or e.reason == "class_only" for e in entries):
        return True
    # Sim review r13 M5: a name heard as the lexicon's own sound ("majesik" for Majezik, ``ok`` status)
    # said with a use verb ("bi de majesik içtim bi kere") is a medicine taken too.
    return any(e.name and e.match == "fuzzy" and e.status == "ok" for e in entries) and _use_verb(clause)


#: Sim review r13 M5: a use verb ("içiyorum", "içtim", "kullandım", "aldım"), folded word starts.
_USE_VERB = re.compile(r"^(?:ic(?:iy|iyo|iyr|eyr|tim|ti|mis|er|ece)|kullan|aldim|aliyo)\w*$")


def _use_verb(text: str) -> bool:
    return any(_USE_VERB.match(w) for w in tokens(text))


#: Sim review r16 M5: negative verbs of a medicine clause that deny no use: not knowing or remembering
#: the name ("adını bilmiyorum", "hatırlamıyorum") or the medicine not helping ("pek geçmedi",
#: "yaramadı"). Folded starts.
_NOT_USE_DENIAL = ("bil", "hatirla", "gec", "yara", "isle", "fayda")


def _use_denied(words: Sequence[str]) -> bool:
    """A medicine clause that denies (``_DENY``) other than by not knowing the name or the medicine not
    helping (sim review r16 M5: "hap içiyorum adını bilmiyorum", "ağrı kesici içtim pek geçmedi")."""
    return any(_DENY.match(w) and not w.startswith(_NOT_USE_DENIAL) for w in words)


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
        if _use_denied(words) or has_kin(words) or reported_speech(words):
            continue
        if any(w.startswith(_ALLERGY) for w in words) or any(_STOPPED.match(w) for w in words):
            continue
        if reaction_link(words):
            continue  # "penisilin iğnesi olunca kaşındım": an allergy, never a medicine taken
        if not pediatric and _child_named(words):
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
        # Sim review r10 m4: "az önce söyledim ya penisilin" is told as "penisilin".
        piece = strip_said_words(normalise_tr(text[start:end])).strip()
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


#: Pediatrics' yes/no item "an antipyretic was given" (sim review r9 M7).
ANTIPYRETIC_ITEM = "antipyretic_given"
#: The yes/no item "known diabetes" of ``common.yaml``.
DIABETES_ITEM = "diabetes"
#: The staff note for a medicine taken only now and then, kept in the told list (sim review r9 M7).
OCCASIONAL_NOTE = "Ara sıra"
#: A medicine given once ("ateş düşürücü verdim", "şurup verdik"): not regular use (sim review r9 M7).
_ONE_OFF = re.compile(r"^(?:verdi\w*|verdik\w*|verildi\w*|ictirdi\w*|ictirdik\w*)$")
#: Regular use said in the clause ("her gün", "düzenli"): never occasional or one-off.
_REGULAR_WORDS = frozenset("duzenli surekli devamli hergun gunluk sabahlari aksamlari geceleri".split())
_ANTIPYRETIC = (("ates", "dusur"),)
#: Sim review r13 M5: "bir kere", "bi kez", "bir defa", said with no period word ("günde", "haftada").
_ONCE_WORDS = frozenset({"kere", "kez", "defa", "sefer", "kerre"})
_PERIOD_WORDS = frozenset({"gunde", "haftada", "ayda", "yilda", "her"})
#: Sim review r16 M5: a use said in the past ("içtim", "aldım", "kullandım"; folded).
_PAST_USE = re.compile(r"^(?:ic|al|kullan)(?:d|t)(?:i|im|ik|in|iniz|imiz)$")
#: Sim review r13 C1: a use said in the present ("içiyorum", "kullanıyom"): the medicine is taken now.
_ONGOING = re.compile(r"^(?:ic|kullan)\w*(?:iyor|iyo|iyr|eyr|uyor|uyo)\w*$")


def _use_kind(text: str) -> str:
    """How a medicine clause says it is taken: ``regular`` (the default, and any "her gün"),
    ``occasional`` (``understand.occasional_use``: "arada", "ara sıra", "ağrıyınca") or ``once``
    ("verdim", "verdik"; sim review r9 M7)."""
    from .understand import occasional_use

    words = [w for w in tokens(text) if w != "?"]
    if any(w in _REGULAR_WORDS for w in words) or any(
        a == "her" and b.startswith("gun") for a, b in zip(words, words[1:], strict=False)
    ):
        return "regular"
    if occasional_use(text):
        return "occasional"
    if not any(w in _PERIOD_WORDS for w in words) and any(
        a in ("bi", "bir") and b in _ONCE_WORDS for a, b in zip(words, words[1:], strict=False)
    ):
        # Sim review r13 M5: "bi de majesik içtim bi kere" (never "günde bir kere": a period word).
        return "once"
    if any(_ONGOING.match(w) for w in words):
        # Sim review r13 C1: "doktor largopen verdi, onu içiyorum hala" is a medicine taken now.
        return "regular"
    if any(_ONE_OFF.match(w) for w in words):
        return "once"
    if any(_PAST_USE.match(w) for w in words):
        # Sim review r16 M5: "ağrı kesici içtim (sadece)": a use in the past, no regular word: kept as the
        # told list's note for staff, as the present-tense occasional use (sim review r15 m4).
        return "occasional"
    return "regular"


def _name_said(clause: str, lexicon: Lexicons | None) -> bool:
    """Sim review r13 M5: does the clause say a lexicon medicine's name (exact or close; never a class
    phrase such as "ateş düşürücü" alone)?"""
    if lexicon is None:
        return False
    from .medicines import NEAR_SCORE, parse_medicines

    return any(e.name and e.score > NEAR_SCORE for e in parse_medicines(clause, lexicon))


#: Sim review r13 M5: "bir de" / "bi de" between two medicines of one clause.
_ALSO = re.compile(r"\b(?:bir|bi)\s+de\b", re.IGNORECASE)


def _also_parts(text: str, span: tuple[int, int], lexicon: Lexicons | None) -> list[tuple[int, int]]:
    """Sim review r13 M5: a medicine clause cut at "bi de" when its parts are taken differently ("parol
    içiyom arada bi de majesik içtim bi kere": now and then, and once), so each part keeps its own use;
    else the clause whole."""
    start, end = span
    cuts = [m for m in _ALSO.finditer(text, start, end) if m.start() > start]
    if not cuts:
        return [span]
    starts = [start, *(m.end() for m in cuts)]
    ends = [*(m.start() for m in cuts), end]
    parts = [(a, b) for a, b in zip(starts, ends, strict=True) if text[a:b].strip()]
    parts = [(a + len(text[a:b]) - len(text[a:b].lstrip()), a + len(text[a:b].rstrip())) for a, b in parts]
    if len(parts) < 2 or not all(_named(text[a:b], lexicon) for a, b in parts):
        return [span]
    if len({_use_kind(text[a:b]) for a, b in parts}) < 2:
        return [span]
    return parts


#: Sim review r16 M5: a take verb in any tense ("içiyorum", "içtim", "alıyom", "kullanıyorum"; folded).
_TAKE = re.compile(r"^(?:ic(?:iy|ey|iyo|ti|er|mis)|al(?:iy|ey|iyo|di|ir)|kullan)\w*$")
#: Sim review r16 M5: a pill or medicine word without a name ("hap", "ilacı", "haplarım").
_PILL_WORD = re.compile(r"^(?:hap(?:i|im|imi|imin|ini|lar\w*)?|ilac\w*)$")


def _pill_taken(words: Sequence[str]) -> bool:
    """Sim review r16 M5: "hap/ilaç + iç-/al-/kullan-" in any tense ("hap içiyorum adını bilmiyorum")
    opens a medicine clause even with no name: a told entry the medicine clarification asks about."""
    return any(_PILL_WORD.match(w) for w in words) and any(_TAKE.match(w) for w in words)


def _with_condition(text: str, span: tuple[int, int], lexicon: Lexicons | None) -> tuple[int, int]:
    """Sim review r17 M3: a nameless pill clause ("hap içiyorum adını bilmiyorum") right after the
    patient's own condition in the same sentence ("tansiyonum var, …") keeps that clause in the told
    list, in the patient's words, so the list reader takes the pill as of the condition's class
    (``medicines.condition_class``) and the clarification asks only for its name."""
    from .medicines import condition_class

    start, end = span
    if lexicon is None or _named(text[start:end], lexicon) or not _pill_taken(tokens(text[start:end])):
        return span
    before = [c for c in _clauses(text[:start]) if c[1] <= start]
    if not before or re.search(r"[.!?;]", text[before[-1][1] : start]):
        return span
    b0, _, words = before[-1]
    return (b0, end) if condition_class(words, lexicon.medicines) else span


def medicine_facts_from_narrative(
    text: str, specs: Iterable[Mapping[str, Any]], pediatric: bool = False, lexicon: Lexicons | None = None
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r7 M2: the rules story fill of the patient's medicines (the GPU warming or the lane
    down). ``(item, value, spans)``: ``current_medicines`` "yes" and the free-text medicine list
    (``is_medicine_item``) joined from every own medicine clause (``medicine_clauses``, the model
    lane's merge) that names a drug of the signed ``lexicon`` or says a use verb ("ilaç kullanıyorum");
    never "doktor ilaç verdi". Only items of ``specs`` (the department's pack items), never red flags or
    derived items. Pending told facts: the patient checks them at the end (P2).

    Sim review r9 M7 (the story and the reply reader disagreed): a medicine taken only now and then
    ("ağrı kesici içiyom arada") is no regular use, as in the reply reader: ``current_medicines`` "no"
    when no clause says regular use, and the named medicine kept in the told list as a note for staff
    ("Ara sıra: ağrı kesici"; a painkiller may be an NSAID). A medicine given once ("ateş düşürücü
    şurup verdim") is no regular use either; in pediatrics an antipyretic given is
    ``antipyretic_given`` "yes". M10: a told antidiabetic or insulin (``medicines.DIABETES_CLASSES``)
    tells ``diabetes`` "yes"."""
    from .medicines import DIABETES_CLASSES, medicine_classes, medicine_note_names
    from .normalise_tr import normalise_tr

    allowed = {str(c["item_id"]): c for c in specs if not c.get("red_flag") and not c.get("derived_from")}
    clauses = [
        (start, end)
        for start, end in medicine_clauses(text, lexicon, pediatric)
        if _named(text[start:end], lexicon)
        or any(w.startswith(_USE) for w in tokens(text[start:end]))
        or _pill_taken(tokens(text[start:end]))
    ]
    if not clauses:
        return []
    clauses = [part for span in clauses for part in _also_parts(text, span, lexicon)]
    clauses = [_with_condition(text, span, lexicon) for span in clauses]
    kinds = {span: _use_kind(text[span[0] : span[1]]) for span in clauses}
    regular = [c for c in clauses if kinds[c] == "regular"]
    occasional = [c for c in clauses if kinds[c] == "occasional"]
    once = [c for c in clauses if kinds[c] == "once"]
    out: list[tuple[str, Any, list[tuple[int, int]]]] = []

    def yes_no(item_id: str) -> bool:
        return (allowed.get(item_id) or {}).get("kind") == "yes_no"

    if pediatric and yes_no(ANTIPYRETIC_ITEM):
        given = [
            c for c in [*once, *occasional] if _any([w for w in tokens(text[c[0] : c[1]])], _ANTIPYRETIC)
        ]
        if given:
            out.append((ANTIPYRETIC_ITEM, "yes", [given[0]]))
    if yes_no(MEDICINES_ITEM):
        if regular:
            out.append((MEDICINES_ITEM, "yes", [regular[0]]))
        elif occasional:
            # Pack revision 15 (sign-off item 24, reverses R7-m5): as-needed use is a yes; the told list
            # keeps the "Ara sıra" note for staff.
            out.append((MEDICINES_ITEM, "yes", [occasional[0]]))
    for item_id, spec in allowed.items():
        if spec.get("kind") == "free_text" and is_medicine_item(item_id, [str(spec.get("label_tr") or "")]):
            # Sim review r13 M5: a medicine taken once ("bi de majesik içtim bi kere") is never dropped:
            # its own clause joins the list, as said (it is no regular use).
            taken = [
                c for c in clauses if c in regular or (c in once and _name_said(text[c[0] : c[1]], lexicon))
            ]
            value, added = _join_clauses("", text, taken, [], _MEDICINE_LIST_MAX)
            names = (
                [n for c in occasional for n in medicine_note_names(text[c[0] : c[1]], lexicon)]
                if lexicon is not None
                else []
            )
            if names:
                said = ", ".join(dict.fromkeys(normalise_tr(n) for n in names))
                note = f"{OCCASIONAL_NOTE}: {said}"
                joined = f"{value}, {note}" if value else note
                if len(joined) <= _MEDICINE_LIST_MAX:
                    value, added = joined, [*added, *occasional]
            if value:
                out.append((item_id, value, added))
            break
    if yes_no(DIABETES_ITEM) and lexicon is not None:
        treated = [
            c
            for c in [*regular, *occasional]
            if medicine_classes(text[c[0] : c[1]], lexicon) & DIABETES_CLASSES
        ]
        if treated:
            out.append((DIABETES_ITEM, "yes", [treated[0]]))
    return out


def medicine_names_from_reply(text: str, lexicon: Lexicons | None, pediatric: bool = True) -> list[str]:
    """Sim review r12 M4: the lexicon names of the medicines a reply to any question names as the
    patient's own ("simdi yok. ha aklima geldi, tansiyon hapinin adi belok, sabah bir tane" → Beloc),
    read even when the reader abstained on the answer. ``medicines.parse_medicines`` on each own clause
    (the guards of ``medicine_clauses``: no negation, relative, reported speech, allergy, reaction or
    stopped medicine, and no denial in the next clause); a name read exactly, or read as a close match
    with ``ok`` status in a clause that says a medicine word or a use verb. Never a guess: a ``check``
    (ambiguous, fuzzy) entry is left out. In the order said, each name once."""
    if lexicon is None or not text.strip():
        return []
    from .medicines import denies_use, parse_medicines

    out: list[str] = []
    parts = list(_clauses(text))
    for n, (start, end, words) in enumerate(parts):
        if any(_DENY.match(w) for w in words) or has_kin(words) or reported_speech(words):
            continue
        if any(w.startswith(_ALLERGY) for w in words) or any(_STOPPED.match(w) for w in words):
            continue
        if reaction_link(words) or (not pediatric and _child_named(words)):
            continue
        after = parts[n + 1][2] if n + 1 < len(parts) else []
        if after and (denies_use(after) or any(_STOPPED.match(w) for w in after)):
            continue
        cue = any(w.startswith((*_MEDICINE_CUE, "ic")) for w in words)
        for e in parse_medicines(text[start:end], lexicon):
            if not e.name or e.status != "ok" or not (e.match == "exact" or cue):
                continue
            if e.name not in out:
                out.append(e.name)
    return out


# --------------------------------------------------------------------------- told allergies

#: The yes/no item "any allergy" and the free-text allergy list of ``common.yaml`` / ``common_cocuk.yaml``.
ALLERGY_ITEM = "allergies"
ALLERGY_LIST_ITEM = "allergy_list"
#: The answers about allergies (the allergy question, the allergy list and "Başka alerjiniz"): their words
#: name an allergen, never a medicine taken ("evet penisilin" to "Alerjiniz var mı?"). The medicines are
#: asked on their own.
_ALLERGEN_LISTS = frozenset({ALLERGY_ITEM, ALLERGY_LIST_ITEM, "allergy_more"})
_ALLERGY_LIST_MAX = 200
# A reaction (folded): itching, a rash, redness (never "kızartma", frying), swelling, hives, eczema,
# sneezing, "dokunuyor" (it disagrees with me; never "dokununca", touching).
_REACTION = re.compile(
    r"^(?:kasin\w*|kasint\w*|dokuntu\w*|kizar(?!t)\w*|sis(?:iy|ti|ip|er|lik|kin|ik|me|iyo)\w*|kurdesen\w*"
    r"|urtiker\w*|egzama\w*|kabar\w*|hapsir\w*|dokunuy\w*|dokundu\w*|dokunur\w*|alerj\w*)$"
)
# What links an exposure to the reaction: "kullanınca", "takınca", "yiyince", "sokunca", "sürünce", "sonra",
# "yüzünden", "dolayı", "karşı" (and an allergy word itself, ``_REACTION``).
_LINK = re.compile(r"^(?!(?:bence|sence)$)(?:\w{2,}(?:nca|nce)|sonra|yuzunden|dolayi|karsi)$")


def reaction_link(words: Iterable[str]) -> bool:
    """A clause (folded words) that links something to a reaction ("yeni deterjan kullanınca
    kaşınıyorum", "yumuşatıcıdan sonra döküntü", "polene alerjim var"); "kaşıntı için krem
    kullanıyorum" is none (a medicine taken)."""
    ws = list(words)
    if not any(_REACTION.match(w) for w in ws):
        return False
    return any(w.startswith("alerj") or _LINK.match(w) for w in ws)


def allergy_facts_from_narrative(
    text: str, specs: Iterable[Mapping[str, Any]], lexicon: Lexicons | None = None, asked: bool = False
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """An exposure the patient links to a reaction in a story or any reply ("yeni deterjan kullanınca
    kaşınıyorum", "yumuşatıcıdan sonra döküntü", "nikel küpe takınca kızarıyor", "arı sokunca
    şişiyorum"): a told ``allergies`` "yes" and the told ``allergy_list`` (the patient's clauses, in
    standard written form). Only a clause with a reaction and a link (``reaction_link``) whose exposure
    the signed lexicons name exactly (an allergen or a medicine); never denied ("kaşınmıyorum"), never
    someone else's ("annem"), never reported speech. Only items of ``specs``. Pending told facts: the
    allergy question then checks what was told instead of asking blind, and nothing reaches triage
    before the patient confirms it (P2).

    ``asked`` (sim review r10 C1): ``text`` replies to the allergy question itself, which supplies the
    reaction: an exact allergen with a link alone ("pomidor yiyince") or with a reaction alone
    ("penisilin kaşıntı yapıyor") is enough."""
    from .medicines import parse_allergies

    if lexicon is None or lexicon.allergens is None:
        return []
    allowed = {str(c["item_id"]): c for c in specs if not c.get("red_flag") and not c.get("derived_from")}
    if ALLERGY_ITEM not in allowed and ALLERGY_LIST_ITEM not in allowed:
        return []
    clauses: list[tuple[int, int]] = []
    for start, end, words in _clauses(text):
        linked = reaction_link(words) or (asked and any(_REACTION.match(w) or _LINK.match(w) for w in words))
        if not linked:
            continue
        if any(_DENY.match(w) for w in words) or has_kin(words) or reported_speech(words):
            continue
        if any(
            e.match == "exact" and (e.code or e.ingredient) for e in parse_allergies(text[start:end], lexicon)
        ):
            clauses.append((start, end))
    if not clauses:
        return []
    out: list[tuple[str, Any, list[tuple[int, int]]]] = []
    if (allowed.get(ALLERGY_ITEM) or {}).get("kind") == "yes_no":
        out.append((ALLERGY_ITEM, "yes", [clauses[0]]))
    if (allowed.get(ALLERGY_LIST_ITEM) or {}).get("kind") == "free_text":
        value, added = _join_clauses("", text, clauses, [], _ALLERGY_LIST_MAX)
        if value:
            out.append((ALLERGY_LIST_ITEM, value, added))
    return out


def allergy_list_from_reply(
    text: str, specs: Iterable[Mapping[str, Any]], lexicon: Lexicons | None = None
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r10 C1/M8: the reply that answered the allergy yes/no question "yes" ("evet,
    penisilin, kaşıntı yapıyor", "pamador yiyince ağzım kaşınıyo, bi de nikel küpe takınca …") fills the
    told ``allergy_list`` with the patient's own clauses that name an allergen or medicine the signed
    lexicons know exactly (standard written form, said-words and complaints about the asking left
    out), so the list question checks what was said instead of asking again. Never a denied clause,
    someone else's or reported speech; only when ``allergy_list`` is in ``specs``. Pending (P2)."""
    from .medicines import parse_allergies

    allowed = {str(c["item_id"]): c for c in specs if not c.get("red_flag") and not c.get("derived_from")}
    if (allowed.get(ALLERGY_LIST_ITEM) or {}).get("kind") != "free_text" or lexicon is None:
        return []
    clauses: list[tuple[int, int]] = []
    taken = False
    for start, end, words in _clauses(text):
        if any(_DENY.match(w) for w in words) or has_kin(words) or reported_speech(words):
            taken = False
            continue
        if any(
            e.match == "exact" and (e.code or e.ingredient) for e in parse_allergies(text[start:end], lexicon)
        ):
            clauses.append((start, end))
            taken = True
        elif taken and any(_REACTION.match(w) for w in words):
            # Sim review r13 m7: the reaction said right after its allergen ("penisiline alerjim var,
            # kurdeşen döktürmüştü") stays next to it in the told list.
            clauses.append((start, end))
        else:
            taken = False
    value, added = _join_clauses("", text, clauses, [], _ALLERGY_LIST_MAX)
    return [(ALLERGY_LIST_ITEM, value, added)] if value else []


# --------------------------------------------------------------------------- cue fill

#: Items the cue fill may fill (when the department's pack has them and they are not red flags).
#: Sim review r8 (F1, F8): story details of the chest-pain and headache modules, family history, the
#: painkiller days and a child's highest fever, read by ``_detail_cues`` (never red flags).
DETAIL_CUE_ITEMS = (
    "cp_trigger",
    "cp_relief_rest",
    "aura_present",
    "aura_minutes",
    "headache_features",
    "headache_frequency",
    "headache_side",
    "family_history",
    "analgesic_days_month",
    "child_fever_max",
)
#: Sim review r9 M10: story items the rules lost and the booth asked again or left "Sorulmadı": a
#: child's ear pulling and cough, a known diabetes ("şekerim var", "şeker hastasıyım"), the smoking years
#: ("40 yıldır sigara içiyorum") and how long the chest pain lasts ("5 dakikada geçiyor"); read by
#: ``_story_cues``, never red flags, only items of the department's pack.
STORY_CUE_ITEMS = (
    "ear_pain",
    "cough",
    # Sim review r16 m7: "bi de öksürük var gece" tells the adult cough item too.
    "cough_present",
    # Sim review r13 m4: "kuru öksürük" tells no sputum.
    "sputum",
    "diabetes",
    "smoking_years",
    "cp_duration",
    # Sim review r10 M8: a known condition said as history ("astımım var") is a told long-term illness
    # and its list; thirst ("çok su içiyorum", "susuyorum") and the kilos lost ("altı kilo verdim").
    "chronic_illness",
    "chronic_illness_list",
    "polydipsia",
    "weight_loss_kg",
    # Sim review r11b M1/C3/M4: breathlessness on exertion or with the chest pain ("nefesum da
    # daraliyi"), passing urine at night ("gece 3 4 defa kalkiyorum"), a head injury denied ("düşmedim
    # çarpmadım"), nausea ("biraz mide bulantı") and a throbbing pain ("zonkluyor").
    "exertional_dyspnea",
    "cp_breathless",
    "polyuria",
    "ha_head_injury",
    "digestive_symptoms",
    "cp_nausea",
    "pain_qualities",
    # Sim review r14 M9: a swelling the patient volunteers ("akşamları şişiyo", "aksam sisiyo dedim")
    # is the joint-swelling item where the pack has one (ortopedi), never asked again.
    "joint_swelling",
    # Sim review r17 M5: getting up at night to pass urine ("gece de kalkmak", with a urine word), a
    # pressing chest pain ("sıkışıyor, taş gibi"), the reliever puffs a week ("haftada 4 5 kere
    # sıkıyorum" beside "ventalin") and stairs making the pain worse ("merdivende beter"). Pending told
    # facts (P2). A known condition in the history list is a code derivation (``told_derivations``).
    "nocturia",
    "cp_character",
    "reliever_per_week",
    "aggravating_activity",
    # Sim review r18 M4/M9: a headache worse in the morning or on bending and its nausea; the nights a
    # week an asthma wakes the patient, a stopped controller, an emergency visit and cortisone pills; no
    # appetite; childhood eczema; a fever with its number and chills (``_r18_story_cues``).
    "ha_morning_worse",
    "ha_valsalva",
    "ha_nausea",
    "night_waking_per_week",
    "controller_inhaler",
    "asthma_ed_visits_12m",
    "oral_steroid_12m",
    "abd_anorexia",
    "atopy_history",
    "fever_present",
    "fever_max",
    "chills",
)
CUE_ITEMS = (
    tuple(dict.fromkeys([*CUE_STEMS, *R25_CUE_STEMS])) + ("pain_sites",) + DETAIL_CUE_ITEMS + STORY_CUE_ITEMS
)
#: The red flags the cue fill may name: their fact stays urgent, so they are still asked directly and
#: first (P6, P9); the question shows the told fact as a check (sim review r3 M6).
#: Sim review r21 C3: a cold sweat beside a told chest pain and a told chest pain of 20 minutes or more
#: (``_r21_story_cues``), only ever a told "yes".
#: Site test 2026-12-22, finding 3: coughing blood told in the story ("balgamımda kan var").
CUE_RED_FLAGS = frozenset(
    {"sudden_one_side_weakness", "abd_faint", "cp_cold_sweat", "cp_rest_20min", "coughing_blood"}
)
#: Condition items an objection's "var" ("ne alakası var kolesterolle") never tells (r16 M4, r17 M5).
_IDIOM_ITEMS = frozenset({"hypertension", "high_cholesterol"})
#: Verbs whose negative form is the symptom itself ("tutamadı": could not hold), never a denial.
#: Sim review r11b M1: a pain that does not go away or ease ("başım ağrıyor hiç geçmiyor") is the
#: symptom too, never its denial.
_SYMPTOM_NEGATIVES = (
    "tutmad",
    "tutamad",
    "tutamiy",
    "tutmuy",
    "kaldiramad",
    "bakam",
    "dayanam",
    "katlanam",
    "gecmiy",
    "gecmed",
    "gecmez",
    "gecmiyo",
    "dinmiy",
    "dinmed",
    "dinmez",
    "azalmiy",
    "azalmad",
    # Sim review r19 M3: "ayakkabıya sığmıyo" (the feet do not fit the shoes) is the swelling itself.
    "sigmiy",
    "sigmad",
    "sigam",
    # Sim review r20 C2: "düz yatamıyom" (cannot lie flat) is the orthopnoea itself.
    "yatamiy",
    "yatamad",
    # Pack revision 22 (review of the build, SC4): "nefesim yetmiyor" (my breath is not enough) beside the
    # speech-limiting cue is the breathlessness itself; "konuşamıyorum" is the cue's own finding.
    "yetmiy",
    "yetmed",
    "konusamiy",
    "konusamad",
)
#: Third-person fever ("ateşi var", "ateşlendi"): the child's in pediatrics, someone else's otherwise.
_THIRD_FEVER = re.compile(r"^ates(?:i|in|ini|lendi|lenmis|leniyor|leniyo|leniyi)$")
#: Words that start like an arm ("kol") but are not one.
_NOT_ARM = ("kolay", "koles", "kolon", "kolej", "kolonya")
# A clause that denies or plays down: a negation word, or "normal".
_DENY_WORDS = re.compile(
    r"^(?:yok(?:tu\w*|mu\w*|tur)?|degil\w*|hayir|olmad\w*|olmuyo\w*|hic|normal|no|not|never|none)$"
)


class _Deny:
    """A negation word (``_DENY_WORDS``) or a Turkish negative verb with a real verb ending (iç-me-dim,
    ağrı-mı-yor, ol-maz, iç-me-miş; ``answer_support.tr_negative_verb``). Sim review r10 C1: never an
    allergen or medicine name ("pamador"), nor "kırmızı" ("kırmızı kabarıklık" is no denial)."""

    @staticmethod
    def match(word: str) -> bool:
        return bool(_DENY_WORDS.match(word)) or tr_negative_verb(word)


_DENY = _Deny()
# Someone else's story: "babam sigara içiyor", "eşim şeker hastası", "ailemde herkes içer" (pediatri: the
# child is the patient). One definition with the reply reader (``understand.KIN``, sim review r4 R4-C1).
_KIN = KIN
_CHILD = re.compile(r"^(?:oglum|kizim|cocugum|bebegim)\w*$")
# The patient's own first person as a whole word ("karnım", "başımda", "ağrıyor-um", "yanıyo-m"; round 24
# S2: "midem", "kakam", "yapamam", the possessive after "a"/"e", a vowel-final body word with its case
# "kafamı"), for ``_child_named``; never a word that only ends alike: ``_NOT_OWN``.
_FIRST_PERSON = re.compile(
    r"^(?:\w{2,}(?:[iu]m|[iu]m(?:d[ae]|[dt][ae]n|[iu]|[iu]n)|yorum|yom|[iu]yim|d[iu]m|[ae]m|[ae]m(?:d[ae]|[dt][ae]n))"
    r"|(?:kafa|kaka|arka|ense|cene|mide|kalca|meme|mesane)m(?:i|in|a|e|da|de|dan|den)?)$"
)
_NOT_OWN = frozenset(
    "tamam aksam aksamdan aksamda sistem problem program gram madem kalem bayram adam haram imam islem "
    "islemde islemden".split()
)


def _child_named(words: list[str], context: Sequence[str] = ()) -> bool:
    """Does the clause name a child (someone else's story outside pediatrics)? Sim review r10 M10: "kızım"
    or "oğlum" as it is at the clause's edge beside the patient's own first person ("kızım burda
    kaburgalarımın altı yanıyor", "karnım ağrıyor oğlum") addresses the listener: no child. ``context``
    (round 24 S2): words of the clause left out of ``words`` (an alert cue's own words, "nefes alamıyorum
    kızım", or the whole clause) that still show the patient's own first person."""
    found = [k for k, w in enumerate(words) if _CHILD.match(w)]
    if not found:
        return False
    for k in found:
        edge = k in (0, len(words) - 1) and words[k] in _VOCATIVES
        own = any(
            _FIRST_PERSON.match(w) and w not in _NOT_OWN
            for w in [*(w for j, w in enumerate(words) if j != k), *context]
            if w not in _VOCATIVES and not _CHILD.match(w)
        )
        if not (edge and own):
            return True
    return False


#: Sim review r14 M5: the items a chest tightness in a breathing story never tells.
_CHEST_ITEMS = frozenset({"chest_pain_present", "cp_trigger", "cp_relief_rest", "cp_radiation"})
#: Sim review r25 D5: a hedge on a cause ("maçta bağırdım ondan mı bilmem 3 gündür boğazım ağrıyor") ends
#: its clause when more words follow: the symptom said after it is a clause of its own; the hedge keeps its
#: words ("tansiyonum var mı bilmiyorum" stays one doubted clause).
_HEDGE_END = "|".join(f"(?<=\\bm[ıiuü] bil{end})" for end in ("mem", "miyorum", "miyom", "emem"))
_SPLIT = re.compile(rf"[.,;:!?\n]+|\b(?:ama|fakat|ancak|lakin)\b|(?:{_HEDGE_END})\s+(?=\w)", re.IGNORECASE)
_PAST_SMOKER = re.compile(r"^(?:birak\w*|eskiden|eskden|onceden)$")
# Pain words and the body words of ``pain_sites`` (a side is needed for an arm, a leg or a foot). The
# foot options "Sağ ayak" / "Sol ayak" are signed (revision 8, round-4 C4); a foot is never "Sağ bacak".
# A foot with no side names no option and stays in the patient's own complaint words.
# Sim round 10 (M1): "başım çatlıyor", "göğsüm sıkışıyor", "basınç" are pain words too ("çatlak", a skin
# crack, is not: only the verb forms).
_PAIN = (
    "agri",
    "sizl",
    "sanci",
    "zonk",
    "aciy",
    "acit",
    "yaniy",
    "batiy",
    "catliy",
    "catlay",
    "catlam",
    "sikis",
    "basinc",
)
# Radiation verbs (sim review r6, R6-M7: "sağ bacağa iniyo"): a pain word only once the story named pain
# in an earlier clause. "in-" (iniyor, indi, iner; never "inme", a stroke), "vur-", "yayıl-".
_RADIATE = re.compile(r"^(?:ini(?:yo|yor|yi)\w*|indi\w*|iner\w*|vur(?:uyo|du|ar)\w*|yayil\w*)$")
_SITES = {
    "bas": {"bas", "basim", "basimda", "basimin", "kafam", "kafamda", "kafamin"},
    "boyun": {"boyun", "boynum", "boynumda", "ensem", "ensemde"},
    # Pack revision 16 (item 16): the throat is a site of its own where the pack lists it.
    "bogaz": {"bogaz", "bogazim", "bogazimda", "bogazimin"},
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
# Sim round 10 (M5): a joint with its side names its limb ("sağ dizim" → "Sağ bacak", "sol omzum" →
# "Sol kol"); "kalça" and "bilek" are ambiguous (doctor panel 1.2) and left to the body-site reader.
_LIMB_STEMS = {
    "kol": ("kol", "omuz", "omz", "dirsek", "dirseg"),
    "bacak": ("bacak", "bacag", "diz"),
    "ayak": ("ayak", "ayag"),
}
# Pack revision 12 (sim review r11b m1): the shoulder and the knee have sided ``pain_sites`` options of
# their own ("sağ dizim" → "Sağ diz"); where a pack has none, the limb above stands (``_site_code``).
_JOINT_STEMS = {"omuz": ("omuz", "omz"), "diz": ("diz",), "kalca": ("kalca",)}
# Sim review r19 m7: a sided hip ("sol kalçam ağrıyo") is the pack's own sided hip option only ("Sol
# kalça", ortopedi); it names no limb (doctor panel 1.2), so a pack without that option gets no site.
_JOINT_LIMB = {"omuz": "kol", "diz": "bacak"}


def _site_code(code: str, codes: set[str]) -> str | None:
    """``code`` if the pack's item has it; a sided joint the item lacks falls back to its limb."""
    if code in codes:
        return code
    side, _, joint = code.partition("_")
    limb = _JOINT_LIMB.get(joint)
    fallback = f"{side}_{limb}" if limb else None
    return fallback if fallback in codes else None


def _clauses(text: str) -> Iterable[tuple[int, int, list[str]]]:
    """(start, end, folded words) of each clause of ``text``, split at punctuation and "ama". Sim review
    r21 C5: a concern said after a symptom in one clause ("kanamam var korktum çok") is its own clause
    (``_concern_cut``). Sim review r21 C1: a sided "boğrum" ("sol böğrüm", my left flank) reads as the
    flank word "bogur" (``_sided_flank_words``), never the chest alias."""
    pos = 0
    for m in [*_SPLIT.finditer(text), None]:
        end = m.start() if m else len(text)
        piece = text[pos:end]
        if piece.strip():
            start = pos + len(piece) - len(piece.lstrip())
            stop = pos + len(piece.rstrip())
            cut = _concern_cut(text[start:stop])
            parts = [(start, stop)] if cut is None else [(start, start + cut[0]), (start + cut[1], stop)]
            for a, b in parts:
                b = a + len(text[a:b].rstrip())
                yield a, b, _sided_flank_words([w for w in tokens(text[a:b]) if w != "?"])
        pos = m.end() if m else end


#: Sim review r21 C1: the folded forms of "böğür" (flank) after a side word; the chest alias "boğrum"
#: (body-sites lexicon ``chest_or_flank``) only when unsided.
_FLANK_FORM = re.compile(r"^bog(?:u?r)(?!az)\w*$")
FLANK_WORD = "bogur"
#: Pack revision 22 (item P6 of the review of revision 21, option (i)): the sided flank words besides "böğür".
_SIDED_YAN = frozenset({"yan", "yanim", "yanimda", "yanimdan", "yanima", "yanimin", "yanimi"})
_SIDED_FLANK_STEMS = ("bobreg", "bobrek", "boslug", "bosluk")


def _sided_flank_words(words: list[str]) -> list[str]:
    """``words`` with each "böğür" word right after "sağ"/"sol" read as the flank (``FLANK_WORD``): pack
    revision 17's sided flank options (``sol_yan``: "sol böğrüm"), never the chest (sim review r21 C1)."""
    if not any(w in ("sag", "sol") for w in words[:-1]):
        return words
    return [
        FLANK_WORD if k and words[k - 1] in ("sag", "sol") and _FLANK_FORM.match(w) else w
        for k, w in enumerate(words)
    ]


#: Sim review r21 C5: a fear said as a verb or an adjective ("korktum", "korkuyorum", "endişeliyim",
#: "kaygılıyım"); never "korkunç" (terrible: "korkunç ağrıyor" is a pain).
_CONCERN_WORD = re.compile(r"^(?:kork(?!unc)\w*|endise\w*|kaygi\w*|tedirgin\w*)$")
_WORD_SPAN = re.compile(r"[^\W_]+")


#: Sim review r24 S1: words between a told symptom and the fear word that belong to the fear ("bebek
#: kıpırdamıyo | çok korkuyorum", "kıpırdamıyo | diye korkuyorum").
_CONCERN_LEAD = frozenset(
    "cok baya bayagi asiri acayip cidden gercekten fena diye de da ondan o yuzden".split()
)
#: A conditional ("kıpırdamazsa", "olursa", "kıpırdamasa"): what may come, never told.
_CONDITIONAL = re.compile(r"\w(?:sa|se|saydi|seydi|sak|sek)$")


def _told_verb(word: str) -> bool:
    """Sim review r24 S1: a finite verb that tells what happens ("kıpırdamıyo", "kustum", "alamıyorum",
    "dolaştı"), never a conditional, a verbal noun ("olmaktan", "kıpırdamamasından") or a question."""
    if _QUESTION.match(word) or _CONDITIONAL.search(word):
        return False
    return bool(TR_AFFIRM_VERB.search(word)) or tr_negative_verb(word)


def _concern_cut(piece: str) -> tuple[int, int] | None:
    """Sim review r21 C5: (end of the symptom part, start of the concern part) of a clause that names a
    symptom (``_symptom_words``) and then a fear ("dün geceden beri kanamam var korktum çok"): the fear
    is a clause of its own, so the symptom clause is read by the cues and the complaint and the fear goes
    to the staff's concern line alone. None for a clause of a fear alone ("bu tümör mü diye korkuyorum")
    or with no symptom before it. Sim review r24 S1: also when the part before the fear ends in a told
    verb ("sabahtan beri bebek kıpırdamıyo çok korkuyorum", "… kıpırdamıyo diye korkuyorum"); the
    intensifier or "diye" right before the fear word goes with the fear. A fear of what may come
    ("kıpırdamazsa diye korkuyorum", "felç olmaktan korkuyorum", "hareket etmiyor mu diye") stays whole."""
    spans = list(_WORD_SPAN.finditer(piece))
    keys = [fold(m.group()) for m in spans]
    k = next((k for k, w in enumerate(keys) if k and _CONCERN_WORD.match(w)), None)
    if k is None:
        return None
    j = k
    while j > 0 and keys[j - 1] in _CONCERN_LEAD:
        j -= 1
    if j == 0:
        return None
    if not _symptom_words(keys[:j]) and not _told_verb(keys[j - 1]):
        return None
    return spans[j - 1].end(), spans[j].start()


def _has(words: list[str], stems: tuple[str, ...]) -> bool:
    return all(any(w.startswith(s) for w in words) for s in stems)


#: The folded words that name the head as a pain site ("başım", "kafam").
HEAD_WORDS = frozenset(_SITES["bas"])
# "başım dönüyor" is dizziness, never a head pain site (sim review r5, R5-m12): "dönüyo", "dönme", "döndü".
_DIZZY = ("donu", "donme", "dondu", "doner")


#: Sim review r13 M8: a clause about standing up and the head turning or the eyes going dark.
_STANDING = ("kalk",)
_ORTHOSTATIC_VERBS = ("don", "karar", "bayil")
#: Items an orthostatic clause never tells (the eyes going dark on standing is not a headache's
#: visual symptom).
_NOT_ORTHOSTATIC = frozenset({"ha_visual"})
_ORTHOSTATIC_ITEM = "abd_faint"


def orthostatic_clause(words: list[str]) -> bool:
    """ "kalkınca başım dönüyor", "ayağa kalkınca gözüm kararıyor" (sim review r13 M8)."""
    return any(w.startswith(_STANDING) for w in words) and any(
        w.startswith(_ORTHOSTATIC_VERBS) for w in words
    )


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


#: Sim review r14 M5: words that make the story a breathing (asthma, COPD, wheeze) story: "astımım var",
#: "hırıltı yapıyor", "KOAH". Folded word starts.
_ASTHMA_WORDS = ("astim", "astm", "hiril", "hirilt", "koah", "bronsit", "vizil", "wheez", "asthma")
#: Pain words proper (a tightness or a pressure is not one of them in a breathing story).
_PAIN_PROPER = ("agri", "sizl", "sanci", "zonk", "aciy", "acit", "yaniy", "batiy", "catliy", "catlay")
#: A tightness or pressure word ("sıkışıyor", "baskı", "ağırlık", "darlık").
_TIGHT = ("sikis", "sikist", "bask", "basinc", "agirl", "darl")


def asthma_story(clauses: Iterable[list[str]]) -> bool:
    """Sim review r14 M5: does a clause of the story name asthma, COPD or a wheeze?"""
    return any(any(w.startswith(_ASTHMA_WORDS) for w in words) for words in clauses)


def tightness_named(words: Sequence[str]) -> bool:
    """Sim review r14 M5: a tightness or pressure word ("sıkışma", "baskı") among ``words`` (folded)."""
    return any(w.startswith(_TIGHT) for w in words)


def chest_tightness_only(words: list[str]) -> bool:
    """Sim review r14 M5: a clause that names the chest with a tightness or pressure word and no pain word
    proper ("bi de göğsüm sıkışıyor gibi oluyor"): in a breathing story, asthma tightness, never a told
    chest pain or a pain site (no tightness item yet: the words stay in the complaint, a note)."""
    return (
        any(w in _SITES["gogus"] or w.startswith(("gogs", "gogus")) for w in words)
        and any(w.startswith(_TIGHT) for w in words)
        and not any(w.startswith(_PAIN_PROPER) for w in words)
    )


#: Sim review r15 m5: wheeze words ("hırıltı", "vızıltı", "ıslık gibi"). Folded word starts.
_WHEEZE = ("hiril", "vizil", "wheez")


def chest_wheeze_only(words: Sequence[str]) -> bool:
    """Sim review r15 m5: a clause that names the chest with a wheeze word and no pain word proper
    ("göğsüm hırıltı yapıyor"): a wheeze, never a told chest pain or a chest pain site."""
    return (
        any(w in _SITES["gogus"] or w.startswith(("gogs", "gogus")) for w in words)
        and any(w.startswith(_WHEEZE) for w in words)
        and not any(w.startswith(_PAIN_PROPER) for w in words)
    )


def _chest_not_pain(words: list[str], breathing: bool) -> bool:
    """The chest named for tightness in a breathing story (r14 M5) or for a wheeze (r15 m5)."""
    return (breathing and chest_tightness_only(words)) or chest_wheeze_only(words)


def _only_sites(words: list[str]) -> bool:
    """A clause that is only a site ("sağ dizim", "göğsümün ortası", "karın, biraz"): sim round 10 (C2),
    the pain an earlier clause or turn named with no site is there, as a radiation verb carries it."""
    site = False
    for w in words:
        if any(w in forms for forms in _SITES.values()) or w.startswith(
            ("gogsum", "karnim", "belim", "sirtim", "boynum")
        ):
            site = True
        elif any(w.startswith(stems) for stems in _LIMB_STEMS.values()) and not w.startswith(_NOT_ARM):
            site = True
        elif w not in _SITE_GLUE and w not in {"ortasi", "ortasinda", "orta", "ust", "alt", "ustu", "alti"}:
            return False
    return site


def _sites(words: list[str], radiating: bool = False, carry: bool = False) -> list[str]:
    """The body sites a clause names with a pain word, or with a radiation verb when ``radiating`` (an
    earlier clause of the story named pain: "belim ağrıyor. sağ bacağa iniyor", R6-M7)."""
    carried = carry and radiating and _only_sites(words)
    if not _pain_named(words) and not carried and not (radiating and any(_RADIATE.match(w) for w in words)):
        return []
    out: list[str] = []
    for code, forms in _SITES.items():
        if any(w in forms for w in words) and not (code == "bas" and dizziness_not_head_pain(words)):
            out.append(code)
    for i, w in enumerate(words[:-1]):
        nxt = words[i + 1]
        if w not in ("sag", "sol"):
            continue
        if nxt == FLANK_WORD:
            out.append(f"{w}_yan")  # sim review r21 C1: "sol böğrüm" is the sided flank option
            continue
        if nxt in _SIDED_YAN or nxt.startswith(_SIDED_FLANK_STEMS):
            # Pack revision 22 (P6, option (i)): a sided "yan", "böbrek" or "boşluk" is the sided flank
            # ("sol yanım", "sağ böbreğimde", "sol boşluğumda").
            out.append(f"{w}_yan")
            continue
        joint = next((j for j, stems in _JOINT_STEMS.items() if nxt.startswith(stems)), None)
        if joint is not None:
            out.append(f"{w}_{joint}")
            continue
        for limb, stems in _LIMB_STEMS.items():
            if nxt.startswith(stems):
                out.append(_LIMBS[(w, limb)])
    return list(dict.fromkeys(out))


#: Sim review r20 C1: symptom nouns ending in "-ma/-me" whose possessive ("kanamam": my bleeding) reads
#: like the negated verb "-mam/-mem" ("içmem": I do not drink). Folded stems.
_MA_NOUNS = frozenset(
    {"kanama", "lekelenme", "kasilma", "kusma", "yanma", "sisme", "titreme", "kasinma", "uyusma", "morarma"}
)
#: Words after a noun that make it the subject of a told symptom ("kanamam var", "kanamam oluyor").
_HAVE_AFTER = re.compile(
    r"^(?:var|vardi|varmis|ol(?:uy|du|mus|ur|ac)\w*|gel(?:iy|di|mis|ir)\w*|devam\w*|basl\w*|art\w*|cok|fazla)$"
)


def _possessive_noun(words: Sequence[str], k: int) -> bool:
    """Sim review r20 C1: is ``words[k]`` ("kanamam") a symptom noun with the first-person possessive
    rather than a negated verb: on the symptom-noun list (``_MA_NOUNS``), or any "-mam/-mem" word with
    "var", "oluyor", "geliyor" … right after it ("kanamam var kırmızı kırmızı"). "kanamam yok" keeps its
    "yok"; "kanamadı" is no possessive."""
    w = words[k]
    if not re.match(r"^\w{2,}m[ae]m$", w):
        return False
    nxt = words[k + 1] if k + 1 < len(words) else ""
    return w[:-1] in _MA_NOUNS or bool(_HAVE_AFTER.match(nxt))


def _denied(words: list[str]) -> bool:
    """A clause that denies: a negation word or verb (``_DENY``), or a no word or phrase of the reply
    reader (``understand``: one definition of "mafi", "yoktur", "ma fi" …). "tutamadı" (could not hold)
    is the symptom itself, never a denial; nor is a possessive symptom noun ("kanamam var", r20 C1)."""

    def symptom_neg(w: str) -> bool:
        return w.startswith(_SYMPTOM_NEGATIVES) or symptom_negative(w)

    for k, w in enumerate(words):
        if not (_DENY.match(w) or w in _NO_WORDS) or symptom_neg(w) or _possessive_noun(words, k):
            continue
        if w.startswith(("olcme", "olceme")) and NOT_MEASURED.match(w):
            continue  # pack revision 22 (sim review r24 S3): "ateşi var gibi, ölçmedik" is a told fever
        if w == "hic" and k + 1 < len(words) and symptom_neg(words[k + 1]):
            continue  # "hiç geçmiyor": it never goes away (sim review r11b M1)
        return True
    return any(tuple(words[i : i + len(p)]) == p for p in _NO_PHRASES for i in range(len(words)))


_FEVER_ITEMS = frozenset({"fever_present", "child_fever", "fever"})
#: Sim review r24 S3: a measuring verb negated ("ölçmedik", "ölçemedik", "bakmadık", "derece koymadık",
#: "ölçtürmedim"): the fever was not measured, never denied. In ``_denied`` only the thermometer's own
#: ("ölçme…", "ölçeme…") denies nothing the clause tells (pack revision 22: "ateşi de var gibi, ölçmedik"
#: is a told fever); "ateş ölçtürmedim" there stays a denial (sim review r12 M1).
NOT_MEASURED = re.compile(r"^(?:olc|bak|koy)(?:tur|tir|dur|dir)?(?:[ae]m[ae]|m[aeiu])(?:d|y|z|m)\w*$")


def _measure_apart(words: list[str]) -> list[str]:
    """Sim review r24 S3: ``words`` without a negated measuring verb (``NOT_MEASURED``) when the clause
    names a fever ("ateşi de var gibi ölçmedik"): "not measured" is no denial of the fever told."""
    if not any(w.startswith("ates") for w in words) or not any(NOT_MEASURED.match(w) for w in words):
        return words
    kept = [w for w in words if not NOT_MEASURED.match(w)]
    # "ateş ölçtürmedim" alone tells no fever either way: the clause as it is (sim review r12 M1).
    told = [w for w in kept if not w.startswith("ates") and w not in ("de", "da", "ki", "hic")]
    return kept if told else words


#: Sim review r12 M1: the dermatology new-contact item (multi choice) and the thirst item.
_CONTACT_ITEM = "skin_new_contact"
_THIRST_ITEM = "polydipsia"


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


# --------------------------------------------------------------------------- r12 M1 (told "no")

#: Words right after a cue that deny it ("ateş de yok", "kolesterolüm yok", "ateşim olmadı"): plain no
#: words only, never another negative verb ("kolesterol ölçtürmedim" is not knowing, not a no).
_DENY_AFTER = re.compile(
    r"^(?:yok|yoktu|yoktur|yokki|degil|degilim|degildi|degildir|hayir|olmadi|olmadim|olmamis|olmuyor"
    r"|olmuyo|olmaz)$"
)
#: Particles between a cue and its denial ("ateş de yok", "ateş falan yok", "ateş hiç olmadı").
_DENY_GAP = frozenset("de da ki hic falan filan felan yani ya iste".split())
#: A clause with any of these is never a told "no": not knowing or a hedge ("bilmiyorum", "sanmam",
#: "ölçtürmedim"), "now" only ("şu an yok", "artık yok": the item may ask whether there ever was), a
#: degree ("çok değil", "pek yok": a partial yes) or a question ("ateş var mı").
_NO_HEDGE = ("bilm", "bilem", "emin", "hatirla", "sanm", "sanir", "galiba", "herhalde", "belki", "olcm",
             "olct", "olcul", "baktir", "bakil", "fark", "dikkat")  # fmt: skip
_NO_NOW = frozenset("simdi simdilik suan anda artik bugun".split())
_NO_DEGREE = frozenset("cok pek fazla biraz az kadar".split())
_NO_QUESTION = re.compile(r"^(?:mi|mu|misin|musun|midir|mudur|miydi|muydu)$")


def _cue_words(words: list[str], stems: tuple[str, ...]) -> list[int] | None:
    """The positions of the words that carry each stem of a cue (the first word for each), or None."""
    found: list[int] = []
    for stem in stems:
        k = next((k for k, w in enumerate(words) if w.startswith(stem)), None)
        if k is None:
            return None
        found.append(k)
    return found


def _denied_cue(words: list[str], stems: tuple[str, ...]) -> bool:
    """Sim review r12 M1: does the clause deny this cue in so many words: a plain no word right after
    its last word ("ateş de yok", "kolesterolüm yok"), or that word in its own negative form ("başım
    ağrımıyor")? Never with a hedge, a "now", a degree or a question in the clause."""
    at = _cue_words(words, stems)
    if at is None:
        return False
    if any(w.startswith(_NO_HEDGE) or w in _NO_NOW | _NO_DEGREE or _NO_QUESTION.match(w) for w in words):
        return False
    if any(a == "su" and b.startswith("an") for a, b in zip(words, words[1:], strict=False)):
        return False  # "şu an yok"
    last = max(at)
    word = words[last]
    possessive = _possessive_noun(words, last)  # r20 C1: "kanamam var" is no denial
    if (
        tr_negative_verb(word)
        and not possessive
        and not (word.startswith(_SYMPTOM_NEGATIVES) or symptom_negative(word))
    ):
        return True
    k = last + 1
    while k < len(words) and words[k] in _DENY_GAP:
        k += 1
    return k < len(words) and bool(_DENY_AFTER.match(words[k]))


#: Water said with the words for drinking a lot ("su çok içmek", "çok su içiyorum", "suyu fazla
#: içerim"): "su" folds like "şu", so the water word must sit next to the verb or the amount.
_WATER = frozenset("su suyu suya sular sulari suyunu".split())
_A_LOT = frozenset("cok fazla bol surekli devamli sik litre litrelerce".split())


def _drinks_a_lot(words: list[str]) -> bool:
    if not any(w.startswith("ic") for w in words):
        return False
    if not any(w in _A_LOT or w.startswith("litre") for w in words):
        return False
    for k, w in enumerate(words):
        if w in _WATER:
            near = words[max(0, k - 1) : k] + words[k + 1 : k + 3]
            if any(n in _A_LOT or n.startswith(("ic", "litre")) for n in near):
                return True
    return False


#: Sim review r18 m1: words that make a contact habitual, never new ("bazen", "hep aynı", "zaten").
_HABITUAL = frozenset({"bazen", "hep", "zaten", "surekli", "genelde", "genellikle", "arada", "eskiden"})


def _contact_codes(words: list[str], codes: set[str]) -> list[str]:
    """The ``skin_new_contact`` option codes a clause names, in the order said (``CONTACT_CODES``). Sim
    review r18 m1: none from a clause that says the contact is habitual ("eldiven takıyom bazen", "hep
    aynı boyalar"), unless it calls it new ("yeni"): a contact used all along is no new contact."""
    if "yeni" not in words and (
        any(w in _HABITUAL for w in words)
        or any(a == "her" and b.startswith(("zaman", "gun")) for a, b in zip(words, words[1:], strict=False))
    ):
        return []
    out: list[str] = []
    for w in words:
        for stem, code in CONTACT_CODES.items():
            if w.startswith(stem) and code in codes and code not in out:
                out.append(code)
    return out


def cue_facts_from_narrative(
    text: str,
    specs: Iterable[Mapping[str, Any]],
    pediatric: bool = False,
    before: str = "",
    reply: bool = False,
) -> list[tuple[str, Any, int, int]]:
    """(item, value, start, end) for each cue item of ``specs`` (the department's pack items) that a
    clause of ``text`` names without a negation: "yes" for a yes/no item, ``current`` (or ``former``,
    "bıraktım") for smoking, ``arm`` or ``jaw`` for where chest pain spreads, the body sites said with
    a pain word for ``pain_sites``. Red flags other than ``CUE_RED_FLAGS`` and derived items are never
    filled; the first clause that names an item gives its span.

    ``pain_sites`` gathers the sites of every clause (its span runs from the first to the last), and a
    radiation verb ("iniyor", "vuruyor", "yayılıyor") names a site once an earlier clause of the story,
    of ``text`` or of ``before`` (the story's earlier turns), named pain (sim review r6, R6-M7).

    Sim review r8 (F1, F8, F10): the chest-pain and headache details, a relative's illness, the
    painkiller days and a child's highest fever (``DETAIL_CUE_ITEMS``, ``_detail_cues``). ``reply``:
    ``text`` is a reply to another question (``before`` the story): a detail that needs its context
    must then name it in its own clause ("merdivende" alone answers about breath, not chest pain)."""
    specs = list(specs)
    said = text  # sim review r21 C16: the relative written for, before the proxy mask
    if pediatric:
        # Sim review r20 C7: in a story written for an adult relative ("annem için yazıyorum") the
        # relative is the patient: their words are no other person's.
        story = f"{before}\n{text}"
        text, before = _proxy_masked(text, story), _proxy_masked(before, story)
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
        if not words or _denied(words) or has_kin(words) or reported_speech(words):
            return False
        return pediatric or not _child_named(words)

    def other_voice(words: list[str]) -> bool:
        if has_kin(words) or reported_speech(words):
            return True
        return not pediatric and _child_named(words)

    def told_yes(words: list[str], item_id: str) -> bool:
        if item_id in _IDIOM_ITEMS and _idiom_clause(words):
            return False  # sim review r17 M5: "ne alakası var tansiyonla" tells no blood pressure
        if item_id in _NOT_ORTHOSTATIC and orthostatic_clause(words):
            return False  # sim review r13 M8: "kalkınca gözüm kararıyor" is no visual headache symptom
        if item_id == "polyuria" and any(w in {"az", "azicik"} or w.startswith("azal") for w in words):
            return False  # pack revision 22 (SC2): "idrarı çok azaldı", "çişi çok az" is less urine
        if item_id == _ORTHOSTATIC_ITEM and any(
            w.startswith(_ORTHOSTATIC_VERBS) and tr_negative_verb(w) for w in words
        ):
            return False  # "kalkınca başım dönmüyor"
        return any(_has(words, stems) for stems in cue_stems(item_id)) or (
            item_id == _THIRST_ITEM and _drinks_a_lot(words)
        )

    # Sim review r12 M1: a denied cue of a yes/no item that is no red flag ("ateş de yok") is a told
    # "no", unless the story (this turn or an earlier one) tells it "yes" anywhere.
    deniable = {
        i
        for i, c in allowed.items()
        if c.get("kind") == "yes_no" and not c.get("red_flag") and i not in CUE_RED_FLAGS and cue_stems(i)
    }
    denied: dict[str, tuple[str, Any, int, int]] = {}
    said_yes = {i for _, _, words in _clauses(before) if own(words) for i in deniable if told_yes(words, i)}
    pain_before = any(own(words) and _pain_named(words) for _, _, words in _clauses(before))
    # Sim review r14 M5: a breathing story (asthma, COPD, a wheeze, this turn or an earlier one).
    breathing = asthma_story(w for _, _, w in [*_clauses(before), *_clauses(text)] if own(w))
    for start, end, words in _clauses(text):
        # Sim review r12 (M6): "ateş gibi yanıyor" is a burning, never a told fever (nor a denied one).
        simile = {k for a, b in fever_simile_spans(words) for k in range(a, b)}
        words = _measure_apart([w for k, w in enumerate(words) if k not in simile])
        if words and not other_voice(words):
            third_fever = not pediatric and _third_fever_only(words)  # "ateşi yok": someone else's
            for item_id in deniable - set(denied) - (_FEVER_ITEMS | {"ha_fever"} if third_fever else set()):
                if any(_denied_cue(words, stems) for stems in cue_stems(item_id)):
                    denied[item_id] = (item_id, "no", start, end)
        if not own(words):
            # Sim review r24 S8: "sağ kalçam çok ağrıyo hiç basamıyorum": the step denied is the weight
            # bearing (``_r23_story_cues``), no denial of the pain or its site said beside it.
            words = _step_apart(words)
            if not own(words):
                continue
        # Sim review r14 M5: "göğsüm sıkışıyor" in a breathing story is asthma tightness: no chest pain,
        # no chest pain site, no pain carried to the next clause.
        tight = _chest_not_pain(words, breathing)
        radiating = pain_before
        pain_before = pain_before or (_pain_named(words) and not tight)
        for item_id, spec in allowed.items():
            codes = {str(o.get("code")) for o in spec.get("options") or []}
            if tight and item_id in _CHEST_ITEMS:
                continue
            if item_id == "pain_sites":
                # A site-only clause carries the story's pain (sim round 10, C2); never in a reply to
                # another question ("sağ kolum" to the weakness question is not a pain site).
                found = (_site_code(c, codes) for c in _sites(words, radiating, carry=not reply))
                sites = list(
                    dict.fromkeys(c for c in found if c is not None and not (tight and c == "gogus"))
                )
                if sites:
                    old = out.get(item_id)
                    if old is not None:
                        merged = list(dict.fromkeys([*old[1], *sites]))
                        out[item_id] = (item_id, merged, old[2], end)
                    else:
                        out[item_id] = (item_id, sites, start, end)
                continue
            if item_id == _CONTACT_ITEM and spec.get("kind") == "multi_choice":
                # Every contact the story names, in the order said (sim review r12 M1).
                contacts = _contact_codes(words, codes)
                if contacts:
                    old = out.get(item_id)
                    merged = list(dict.fromkeys([*(old[1] if old else []), *contacts]))
                    out[item_id] = (item_id, merged, old[2] if old else start, end)
                continue
            if item_id in out:
                continue
            value: Any = None
            if told_yes(words, item_id):
                if item_id in _FEVER_ITEMS and not pediatric and _third_fever_only(words):
                    value = None  # "ateşi var" in an adult department: someone else's fever
                elif spec.get("kind") == "yes_no":
                    value = "yes"
                elif spec.get("kind") == "single_choice" and item_id == "smoking":
                    value = "former" if any(_PAST_SMOKER.match(w) for w in words) else "current"
                    value = value if value in codes else None
                elif spec.get("kind") == "single_choice" and item_id == "skin_itch":
                    night = any(w.startswith("gece") for w in words)
                    value = "gece_artar" if night else "var"
                    value = value if value in codes else None
                elif spec.get("kind") == "single_choice" and item_id == "cp_radiation":
                    value = _radiation(words)
                    value = value if value in codes else None
            if value is not None:
                out[item_id] = (item_id, value, start, end)
    for item_id, found in _detail_cues(text, allowed, pediatric, before, reply).items():
        out.setdefault(item_id, found)
    for item_id, found in _story_cues(text, allowed, pediatric, before).items():
        out.setdefault(item_id, found)
    if not reply:
        for item_id, found in _r19_story_cues(text, specs, pediatric, before).items():
            out.setdefault(item_id, found)
    for item_id, found in _r20_story_cues(text, specs, pediatric, before).items():
        out.setdefault(item_id, found)
    for item_id, found in _r21_story_cues(text, specs, pediatric, before, reply, said).items():
        out.setdefault(item_id, found)
    for item_id, found in _r22_story_cues(text, specs, pediatric).items():
        out.setdefault(item_id, found)
    for item_id, found in _r23_story_cues(text, specs, pediatric, before).items():
        out.setdefault(item_id, found)
    for item_id, found in denied.items():
        if item_id not in said_yes:
            out.setdefault(item_id, found)
    # Sim review r21 C15: a denied fever ("ateş yok") is the headache set's fever only beside a told
    # headache, where the pack has a general fever item (``fever``, ``fever_present``) to take it.
    general_no = any(out.get(i, (None, None))[1] == "no" for i in _FEVER_ITEMS)
    anchored = [
        i
        for i in _HEADACHE_ANCHORED
        if out.get(i, (None, None))[1] == "yes"
        or (i == _HA_FEVER and general_no and out.get(i, (None, None))[1] == "no")
    ]
    if anchored and not _headache_told(f"{before}\n{text}", other_voice):
        # Sim review r13 M1: the headache set's fever ("Baş ağrısıyla ateş") is told "yes" only beside a
        # told headache; "kaburganın altı yanıyor … ateşim var" in a gastroenterology story is none. The
        # same holds for the revision-13 headache details: "nefesim kötüleşti" in a chest story is no
        # worsening headache.
        for item_id in anchored:
            del out[item_id]
    return list(out.values())


#: The headache set's fever item (``content/packs/ddx_headache.yaml``): a fever *with headache*.
_HA_FEVER = "ha_fever"
#: Headache-set items a story cue tells "yes" only beside a told headache (sim review r13 M1; r19 C1:
#: ``ha_valsalva`` too, "öksürünce artıyo" in a belly story is no headache worse on straining).
_HEADACHE_ANCHORED = (
    _HA_FEVER,
    "ha_morning_worse",
    "ha_progressive",
    "ha_vomiting",
    "ha_visual",
    "ha_valsalva",
)


def _headache_told(text: str, other_voice: Any) -> bool:
    """Does a clause of the patient's own (not ``other_voice``) name a headache (``_HEADACHE``) it does
    not deny ("başım ağrıyor ateş yok" names it; "başım ağrımıyor" does not)?"""
    return any(
        not other_voice(words)
        and any(_has(words, st) and not _denied_cue(words, st) for st in _headache_stems(words))
        for _, _, words in _clauses(text)
    )


# ---------------------------------------------------------------- r8 detail cues (F1, F8, F10)

_CHEST = CUE_STEMS["chest_pain_present"]
_HEADACHE = (*CUE_STEMS["headache_present"], ("kafa", "agri"))
#: Sim review r19 C1: the head said as a whole word or one of its case forms ("baş", "başım", "başın",
#: "başımda", "başımın" …), never as the start of another word: "karnım ağrımaya başladı" is no headache.
_HEAD_WORD = re.compile(r"^bas(?:i|im|in|a|ima|ina|imda|inda|imdan|indan|imin|inin|imi|ini|imiz|imizda)?$")


def _headache_stems(words: list[str]) -> tuple[tuple[str, ...], ...]:
    """``_HEADACHE`` and, for a head word of the clause said whole ("baş ağrısı", "başın arkası
    ağrıyor"), that word with a pain word (r19 C1): stems for ``_has`` and ``_denied_cue``."""
    return (*_HEADACHE, *((w, "agri") for w in dict.fromkeys(words) if _HEAD_WORD.match(w)))


def _headache_named(words: list[str]) -> bool:
    """A clause that names a headache (``_headache_stems``)."""
    return any(_has(words, st) for st in _headache_stems(words))


# Chest pain said as pain, tightness, pressure or weight ("sıkışıyı", "baskı", "ağırlık").
_CHEST_FEEL = (*_PAIN, "sikis", "bask", "agirl", "yanma", "darlik")
# Exertion (F1): "merdiven çıkarken", "yürürken", "yokuşta", "koşunca", "spor yapınca".
_EXERTION = ("merdiven", "yokus", "yuru", "kosar", "kosun", "kosunca", "efor", "egzersiz", "spor", "tasir")
# Rest: a pain that comes at rest ("dururken de", "yatarken") makes the trigger not only exertion.
_AT_REST = ("dinlenirken", "dururken", "otururken", "yatarken", "istirahat", "uyurken", "uykuda")
# The clause is about breath or another symptom, not the chest pain ("merdivende nefesim daralıyor").
_NOT_CHEST = ("nefes", "solu", "yorul", "bayil", "terl", "carp", "basim", "kafam")
# Relief at rest (F1): "durunca geçiyor", "dinlenince geciyi" (Karadeniz), "oturunca düzeliyor".
_RESTING = ("durunca", "durdug", "durup", "dinlen", "oturunca", "oturdug", "bekleyince", "mola")
_EASES = re.compile(r"^(?:gec(?:iy|er|ti|ey|ip|iv|ici|ecek)\w*|duzel\w*|rahatl\w*|hafifl\w*|azal\w*)$")
# Aura (F8): "şimşek", "zikzak", "ışıklar çakıyor/görüyorum"; never "ışığa bakamıyorum" (photophobia).
_AURA_WORDS = ("simsek", "zigzag", "zikzak", "parilt", "parlama", "yildiz")
_LIGHTS = frozenset({"isik", "isiklar", "isiklari", "isiklarin"})
_LIGHT_VERBS = ("cak", "gor", "yan", "parl", "olus", "belir", "uc")
_MINUTE_WORDS = ("dk", "dak", "dakk")
# Headache features (F8): signed option codes only, by the patient's words.
_FEATURES = {
    "nausea": (("mide", "bulan"), ("bulanti",), ("kusacak",), ("kusma", "gibi")),
    "light": (("isiga", "bak"), ("isik", "rahatsiz"), ("isiktan",), ("isiga", "dayan"), ("isik", "bak")),
    "throbbing": (("zonk",),),
}
_OTHER_SYMPTOM = ("uyus", "karincal", "gucsuz", "felc", "tutm", "tutam", "kaldiram", "konusam")
_PAINKILLER = (("agri", "kesici"), ("agrikesici",), ("kesici",))
# A clause about another symptom: its frequency is not the headache's ("haftada 2 kusuyorum").
_NOT_HEADACHE = ("kus", "ishal", "ates", "oksur", "nefes", "bayil", "carp", "uyus")
# Family history (F8, F10): a parent or sibling ("annemde", "baba", "kardeşim"), never a spouse or
# grandparent; and the illness named.
_BLOOD_KIN = re.compile(
    r"^(?:anne(?!anne)\w*|baba(?!anne)\w*|kardes\w*|abla\w*|abi(?:m|si|sin|mde|me)?\w*|agabey\w*)$"
)
_FAMILY_ILLNESS = {
    "diabetes": ("seker", "diyabet"),
    # Pack revision 23 (sign-off item H7): high blood pressure, stroke and cancer have options of their own
    # (they were "other"); a pack with no such option keeps reading them as "other" (``_FAMILY_OTHER``).
    "hypertension": ("tansiyon",),
    "stroke": ("felc", "inme"),
    "cancer": ("kanser",),
    "other": ("migren", "astim", "tiroid", "guatr", "epilep", "sara"),
}
_FAMILY_CODES = ("diabetes", "hypertension", "early_heart", "stroke", "cancer", "other")
_FAMILY_OTHER = frozenset({"hypertension", "stroke", "cancer"})
#: Sim review r19 M3: a relative's heart attack, stent or bypass ("babam da 60ında kalp krizi geçirdi").
_FAMILY_HEART = (("kalp", "kriz"), ("enfarkt",), ("infarkt",), ("stent",), ("bypass",), ("baypas",))
#: The signed ``early_heart`` option: before 55 for a man, before 65 for a woman (``common.yaml``).
_EARLY_HEART_AGE = {"male": 55, "female": 65}
_MALE_KIN = re.compile(r"^(?:baba(?!anne)\w*|abi\w*|agabey\w*)$")
_FEMALE_KIN = re.compile(r"^(?:anne(?!anne)\w*|abla\w*)$")
#: "60 yaşında", "60ında", "45 yaşındayken": the number said as an age.
_AGE_AFTER = re.compile(r"^(?:yas\w*|inda|unda|nda|ında|indayken|undayken)$")


def _family_heart(words: list[str]) -> str | None:
    """Sim review r19 M3: the ``family_history`` code of a relative's heart attack, stent or bypass in the
    clause: ``early_heart`` unless the age said is not early by the signed option's bounds (a father at 60:
    55 for a man), then ``other`` (another illness in the family). No age said: ``early_heart``, checked
    by the patient against the option's own words (P2). None when the clause names none."""
    if not _any(words, _FAMILY_HEART):
        return None
    ages = [
        n.value
        for n in _numbers(words)
        if not n.typo and n.end < len(words) and _AGE_AFTER.match(words[n.end]) and 0 < n.value < 120
    ]
    if not ages:
        return "early_heart"
    male = any(_MALE_KIN.match(w) for w in words)
    female = any(_FEMALE_KIN.match(w) for w in words)
    bound = _EARLY_HEART_AGE["female"] if female and not male else _EARLY_HEART_AGE["male"]
    return "early_heart" if min(ages) < bound else "other"


_FEVER_NUMBER_AFTER = frozenset({"a", "e", "ya", "ye", "derece", "dereceye", "dereceydi", "kadar"})
#: "neredeyse her gün", "nerdeyse", "hemen hemen her gün": about 25 days a month (sim review r9 m6).
_ALMOST = frozenset({"neredeyse", "nerdeyse", "neredyse"})
ALMOST_EVERY_DAY = 25


def _any(words: list[str], entries: Iterable[tuple[str, ...]]) -> bool:
    return any(_has(words, stems) for stems in entries)


def _own_words(words: list[str], pediatric: bool) -> bool:
    if not words or _denied(words) or has_kin(words) or reported_speech(words):
        return False
    return pediatric or not _child_named(words)


def _minutes(words: list[str]) -> int | None:
    """Minutes said in a clause: "20 dk", "15 dakika", "yarım saat", "1 saat"; None otherwise. A range
    ("bir iki dakika", "5-10 dakika") is never collapsed to one end (sim review r9 M10): None, so the
    question asks it."""
    if any(w == "yarim" for w in words) and any(w.startswith("saat") for w in words):
        return 30
    nums = _numbers(words)
    if any(a.end == b.end - 1 and a.end < len(words) for a, b in zip(nums, nums[1:], strict=False)):
        return None  # two numbers in a row: a range
    for n in nums:
        if n.end < len(words) and not n.typo and float(n.value).is_integer():
            unit = words[n.end]
            if unit.startswith(_MINUTE_WORDS):
                return int(n.value)
            if unit.startswith("saat"):
                return int(n.value) * 60
    return None


def _detail_cues(
    text: str, allowed: Mapping[str, Mapping[str, Any]], pediatric: bool, before: str, reply: bool
) -> dict[str, tuple[str, Any, int, int]]:
    """Sim review r8 F1/F8/F10: details the rules read when the model cannot (the GPU warming). Each
    from the patient's own clause (never denied, someone else's or reported), mapped only to the
    pack's own option codes; pending told facts for the end check (P2)."""
    wanted = {i: allowed[i] for i in DETAIL_CUE_ITEMS if i in allowed}
    if not wanted:
        return {}
    own = [(s, e, w) for s, e, w in _clauses(text) if _own_words(w, pediatric)]
    context = [w for _, _, w in _clauses(before) if _own_words(w, pediatric)] + [w for _, _, w in own]
    # Sim review r14 M5: a chest tightness in a breathing story tells no chest pain detail.
    breathing = asthma_story(context)
    chest_told = any(_any(w, _CHEST) and not _chest_not_pain(w, breathing) for w in context)
    headache_told = any(_headache_named(w) for w in context)
    out: dict[str, tuple[str, Any, int, int]] = {}

    def codes(item_id: str) -> set[str]:
        return {str(o.get("code")) for o in wanted[item_id].get("options") or []}

    def put(item_id: str, value: Any, start: int, end: int) -> None:
        if item_id in wanted and item_id not in out:
            out[item_id] = (item_id, value, start, end)

    # F1: chest pain on exertion, eased by rest.
    at_rest = any(
        any(x.startswith(_AT_REST) for x in w) and not any(_EASES.match(x) for x in w) for w in context
    )
    for start, end, words in own:
        chest = _any(words, _CHEST) and not _chest_not_pain(words, breathing)
        feel = any(x.startswith(_CHEST_FEEL) for x in words)
        exertion = any(x.startswith(_EXERTION) for x in words)
        about_other = any(x.startswith(_NOT_CHEST) for x in words)
        if "cp_trigger" in wanted and exertion and not at_rest and "exertion" in codes("cp_trigger"):
            # The chest named in the clause, or a story that told chest pain and a clause about no
            # other symptom: a pain word ("ağrıyor", "sıkışıyor"), or in the story the bare
            # "merdiven çıkarken oluyor" (a reply must say its own pain word).
            if chest or (chest_told and not about_other and (feel or not reply)):
                put("cp_trigger", "exertion", start, end)
        if (
            "cp_relief_rest" in wanted
            and wanted["cp_relief_rest"].get("kind") == "yes_no"
            and chest_told
            and any(x.startswith(_RESTING) for x in words)
            and any(_EASES.match(x) for x in words)
            and not about_other
        ):
            put("cp_relief_rest", "yes", start, end)

    # F8: headache details, only in a story that tells a headache.
    if headache_told:
        features: list[str] = []
        span: tuple[int, int] | None = None
        for i, (start, end, words) in enumerate(own):
            head_here = _headache_named(words) or any(x.startswith(_PAIN) for x in words)
            if "aura_present" in wanted and wanted["aura_present"].get("kind") == "yes_no":
                aura = any(x.startswith(_AURA_WORDS) for x in words) or (
                    any(x in _LIGHTS for x in words) and any(x.startswith(_LIGHT_VERBS) for x in words)
                )
                if aura:
                    put("aura_present", "yes", start, end)
                    nxt = own[i + 1] if i + 1 < len(own) else None
                    minutes = _minutes(words)
                    if minutes is None and nxt is not None and any(x.startswith("sur") for x in nxt[2]):
                        minutes = _minutes(nxt[2])
                    if minutes is not None and 1 <= minutes <= 240:
                        put("aura_minutes", minutes, start, end)
            if "headache_features" in wanted:
                found = [
                    c
                    for c, entries in _FEATURES.items()
                    if c in codes("headache_features") and _any(words, entries)
                ]
                if found:
                    features += [c for c in found if c not in features]
                    span = (span[0], end) if span else (start, end)
            medicine = _any(words, _PAINKILLER) or any(x.startswith(_MEDICINE_CUE) for x in words)
            elsewhere = any(x.startswith(_NOT_HEADACHE) for x in words)
            if "headache_frequency" in wanted and not medicine and not elsewhere and (head_here or not reply):
                freq = None
                nums = _numbers(words)
                if "haftada" in words and (nums or "birkac" in words):
                    freq = "weekly"
                elif "ayda" in words and (nums or "birkac" in words):
                    freq = "monthly"
                elif head_here and (
                    ("her" in words and any(x.startswith("gun") for x in words)) or "hergun" in words
                ):
                    freq = "daily"
                if freq in codes("headache_frequency"):
                    put("headache_frequency", freq, start, end)
            if "headache_side" in wanted and wanted["headache_side"].get("kind") == "yes_no":
                side = any(x.startswith("taraf") for x in words) and any(
                    x in {"bir", "tek", "sag", "sol", "hep"} for x in words
                )
                both = any(x in {"iki", "her", "butun", "tum", "ikisi"} for x in words)
                short = len(words) <= 4 and not reply and not any(x.startswith(_OTHER_SYMPTOM) for x in words)
                if side and not both and (head_here or short):
                    put("headache_side", "yes", start, end)
            if "analgesic_days_month" in wanted and _any(words, _PAINKILLER):
                if ("her" in words and any(x.startswith("gun") for x in words)) or "hergun" in words:
                    # Sim review r9 m6: "neredeyse her gün" is about 25 days, never all 30 (the
                    # told fact is checked by the patient like every story fact).
                    almost = any(x in _ALMOST for x in words) or any(
                        a == b == "hemen" for a, b in zip(words, words[1:], strict=False)
                    )
                    put("analgesic_days_month", ALMOST_EVERY_DAY if almost else 30, start, end)
        if features and span is not None:
            put("headache_features", features, *span)

    # F8/F10: a parent's or sibling's illness ("annemde migren var", "baba şeker hasta").
    if "family_history" in wanted:
        named: list[str] = []
        span = None
        for start, end, words in _clauses(text):
            if not any(_BLOOD_KIN.match(w) for w in words) or _denied(words) or reported_speech(words):
                continue
            found = [
                code for code, stems in _FAMILY_ILLNESS.items() if any(w.startswith(stems) for w in words)
            ]
            heart = _family_heart(words)
            if heart is not None:
                found.append(heart)
            for code in found:
                if code in _FAMILY_OTHER and code not in codes("family_history"):
                    code = "other"
                if code in codes("family_history"):
                    named += [code] if code not in named else []
                    span = (span[0], end) if span else (start, end)
        if named and span is not None:
            put("family_history", [c for c in _FAMILY_CODES if c in named], *span)

    # A child's highest fever ("ateşi 39a kadar çıktı"), pediatrics only.
    if "child_fever_max" in wanted and pediatric:
        fever_told = any(any(x.startswith("ates") for x in w) for w in context)
        for start, end, words in own:
            fever_here = any(x.startswith("ates") or x.startswith("derece") for x in words)
            if not (fever_here or (fever_told and any(x.startswith("cik") for x in words))):
                continue
            temps = [
                n.value
                for n in _numbers(words)
                if 35 <= n.value <= 43 and n.end < len(words) and words[n.end] in _FEVER_NUMBER_AFTER
            ]
            if len(set(temps)) == 1:
                put(
                    "child_fever_max",
                    temps[0] if not float(temps[0]).is_integer() else int(temps[0]),
                    start,
                    end,
                )
                break
    return out


# ---------------------------------------------------------------- r9 story cues (M10)

_EAR = (("kulag", "cek"), ("kulag", "tut"), ("kulag", "agri"), ("kulak", "agri"), ("kulag", "sizl"))
_COUGH = ("oksur",)
_DIABETES_WORDS = ("seker", "diyabet")
_DIABETES_KNOWN = re.compile(r"^(?:var|vardi|varmis|hasta\w*)$")
#: "40 yıldır", "kırk senedur", "20 senedir": a duration in years said with the "-dır" ending.
_YEARS_FOR = re.compile(r"^(?:yil|sene)\w*d[iu]r$")
_SMOKING_YEARS_MAX = 90
_CP_DURATION_MAX = 1440
#: Sim review r10 M8: thirst. "su" right before an "iç-" verb with a word of how much ("çok su içiyorum",
#: "sürekli su içmek"), or "susadım", "susuzluk". "Şu ilacı içiyorum" ("şu" folds to "su") has no amount.
_THIRST = ("susa", "susuz")
_AMOUNT = frozenset("cok fazla sik surekli devamli hep durmadan".split())
_KILO = ("kilo", "kg")
#: Pack revision 22 (sign-off item SC5): the signed upper bound of kardiyoloji ``weight_gain_kg``.
_WEIGHT_GAIN_KG_MAX = 30
_WEIGHT_LOSS_KG_MAX = 60
_WEIGHT_GAIN = ("ald", "alm", "aliy", "alio", "art")
#: Sim review r11b M1: breath that runs short ("nefesim daralıyor", Karadeniz "nefesum da daraliyi",
#: "nefesim kesiliyor", "nefes nefese kalıyorum").
_BREATH = ("nefes",)
_BREATH_SHORT = ("daral", "kesil", "tikan", "zorlan", "yetm", "yetis")
#: Night, rest or lying down: breathlessness said with them is not on exertion.
_REST_OR_NIGHT = (*_AT_REST, "gece", "yatinca", "uzaninca")
#: Passing urine (folded word starts): "idrar", "tuvalet", "çiş".
_URINE = ("idrar", "tuvalet", "cis")
_TIMES = frozenset("defa kere kez sefer".split())
#: A head injury denied ("düşmedim çarpmadım", "başımı vurmadım", "darbe almadım").
_HEAD_INJURY = ("dus", "carp")
#: Words that start like a fall or a blow but are none: "düşünmek" (think), "çarpıntı" (palpitations).
_NOT_INJURY = ("dusun", "carpin")
#: Nausea ("midem bulanıyor", "biraz mide bulantı bazen", "kusacak gibi oluyorum").
_NAUSEA = (("mide", "bulan"), ("midem", "bulan"), ("bulanti",), ("kusacak",))
#: A throbbing pain ("zonkluyor", "zonk zonk"): the pain-quality option ``zonklayici``.
_THROB = ("zonk",)
#: Sim review r14 M9: a swelling verb or noun (folded: "şişiyor", "şişti", "şişlik", "şişkin"), never
#: "şişman" (fat) or "şişe" (a bottle); a denied form ("şişmiyor") does not match.
_SWELL = re.compile(r"^sis(?:iy|iyo|iyor|iyi|ti|mis|er|ik|lik|kin|ip|en)\w*$")
#: Sim review r17 M5: the night (``nocturia``): "gece", "geceleri", "gece de".
_NIGHT = ("gece",)
#: Sim review r17 M5: a pressing chest pain (``cp_character`` "pressure"): "baskı", "basınç", "ağırlık",
#: or "taş gibi" (dialect "tas gibi"). A bare "sıkışıyor" is left to the question: it is also the
#: chest-pain word itself, and the existing story rule (``test_narrative_first``) keeps
#: "merdiven çıkarken göğsüm sıkışıyor" to the chest pain, its trigger and its site.
_PRESSURE = ("bask", "basinc", "agirlik")
_STONE = frozenset({"tas", "tasi"})
#: Sim review r17 M5: the reliever inhaler said in the story ("mavi fısfıs", "ventalin", "sprey").
_INHALER = ("ventol", "vental", "fisfis", "sprey", "inhaler", "kurtarici", "pompa", "salbutamol")
_INHALER_COLOUR = frozenset({"mavi", "maviyi", "mavisi"})
#: Its use verbs ("sıkıyorum", "kullanıyom", "çekiyorum", "lazım oluyor").
_INHALER_USE = ("sik", "kullan", "cek", "lazim")
#: A count's period: per week, or per day (seven a week). Never per month or year.
_PER_WEEK = {"haftada": 1, "gunde": 7}
_RELIEVER_MAX = 100
_LONG_AGO = frozenset({"eskiden", "eskden", "onceden", "evvelden"})
_NOW_WORDS = frozenset({"simdi", "simdilerde", "artik", "suan", "bugunlerde"})
#: Sim review r17 M5: what makes the pain worse (``aggravating_activity``): the stairs, walking.
_ACTIVITY = {"merdiven": ("merdiven", "basamak"), "yurume": ("yuru",)}
_WORSE = re.compile(
    r"^(?:beter\w*|kotu(?:les|lesi|lesiy)?\w*|art(?:iy|iyo|iyor|iyi|ar|ti|maya|io)\w*|zorlan\w*|"
    r"agri(?:y|yo|r)\w*|agrir|sizl\w*|aci(?:y|r)\w*|fazlala\w*|siddetlen\w*)$"
)
#: Body parts whose swelling is no joint's ("karnım şişkin", "yüzüm şişti", "boğazım şişti").
_NOT_JOINT = (
    "karin",
    "karn",
    "mide",
    "yuz",
    "goz",
    "bogaz",
    "dil",
    "dudak",
    "gogus",
    "meme",
    "kulak",
    "burun",
)


#: Sim review r22 C8: the head ("alnında şişlik", "kafasında", "başımda"): its swelling is no joint's
#: unless the clause also names a joint ("başımı vurdum ama dizim de şişti"). Sim review r24 S2: a name of
#: its own (``_HEAD_WORD`` is the head of a headache, r19 C1).
_HEAD_PART = re.compile(
    r"^(?:aln\w*|alin|alinda|alinim|kafa\w*|bas|basi|basim|basin|basimda|basinda|basimin|basinin|basini|"
    r"basimi|basina|basima|basindan|basimdan|sakak\w*)$"
)
_JOINT_WORDS = (
    "eklem",
    "diz",
    "dirsek",
    "bilek",
    "bileg",
    "omuz",
    "omz",
    "kalca",
    "parmak",
    "topug",
    "topuk",
)


#: Sim review r17 M6: conditions with their own yes/no item (hypertension, diabetes), folded word starts.
_OWN_ITEM_CONDITION = ("tansiyon", "seker", "diyabet")


def _own_item_condition(words: list[str]) -> bool:
    """A clause telling the patient's own hypertension or diabetes ("tansiyonum var", "şeker hastasıyım";
    never "şekerim yükseldi")."""
    return (
        any(x.startswith(_OWN_ITEM_CONDITION) for x in words)
        and any(_KNOWN.match(x) for x in words)
        and not _idiom_clause(words)
    )


def _condition_names(said: str) -> str:
    """Sim review r22 C6: the conditions lexicon's names of the conditions ``said`` tells ("astımım var 3
    gündür çok kötü" → "Astım"), joined; empty when the lexicon names none or cannot be read."""
    from .medicines import LexiconError, parse_conditions

    try:
        entries = parse_conditions(said)
    except (LexiconError, OSError):
        return ""
    return ", ".join(dict.fromkeys(e.name for e in entries if e.name))


def _other_conditions(before: str, pediatric: bool) -> str:
    """The conditions without an item of their own an earlier story turn told ("kolesterol"), the
    patient's words, joined; empty when none."""
    from .normalise_tr import normalise_tr

    found = [
        w
        for a, b, words in _clauses(before)
        if _own_words(words, pediatric)
        and any(x.startswith(_OTHER_CONDITION) for x in words)
        and any(_KNOWN.match(x) for x in words)
        and not _idiom_clause(words)
        for w in re.findall(r"[^\W\d_]+", normalise_tr(before[a:b]))
        if fold(w).startswith(_OTHER_CONDITION)
    ]
    return ", ".join(dict.fromkeys(found))


def _with_own_item_conditions(said: str, before: str, text: str, pediatric: bool) -> str:
    """Sim review r17 M6: the told illness list with every condition the story (this turn or an earlier
    one) told as the patient's own, those with their own item too ("tansiyonum var" … "kolesterol" →
    "tansiyon, kolesterol"): one turn never drops another's. The condition words as the patient said
    them, normalised; nothing added when none is told."""
    from .normalise_tr import normalise_tr

    have = {fold(w) for w in re.findall(r"[^\W\d_]+", said)}
    extra = [
        w
        for src in (before, text)
        for a, b, words in _clauses(src)
        if _own_words(words, pediatric) and _own_item_condition(words)
        for w in re.findall(r"[^\W\d_]+", normalise_tr(src[a:b]))
        if fold(w).startswith(_OWN_ITEM_CONDITION) and not any(fold(w).startswith(h[:5]) for h in have)
    ]
    extra = list(dict.fromkeys(extra))
    return ", ".join([*extra, said]) if extra else said


def _story_cues(
    text: str, allowed: Mapping[str, Mapping[str, Any]], pediatric: bool, before: str
) -> dict[str, tuple[str, Any, int, int]]:
    """Sim review r9 M10: a child's ear pulling ("kulağını çekiştiriyor", "kulağını tutuyor") and
    cough, a known diabetes ("şekerim var", "şeker hastasıyım", never "şekerim yükseldi"), the years of
    smoking ("40 yıldır sigara içiyorum"; a stopped smoker's "5 yıl önce bıraktım" says none) and how
    long the chest pain lasts ("durunca 5 dakikada geçiyor"; a range is never collapsed: none). Each from
    the patient's own clause (never denied, someone else's or reported), pending told facts (P2)."""
    wanted = {i: allowed[i] for i in STORY_CUE_ITEMS if i in allowed}
    if not wanted:
        return {}
    own = [(s, e, w) for s, e, w in _clauses(text) if _own_words(w, pediatric)]
    out: dict[str, tuple[str, Any, int, int]] = {}

    def kind(item_id: str) -> str | None:
        return wanted[item_id].get("kind") if item_id in wanted else None

    def put(item_id: str, value: Any, start: int, end: int) -> None:
        if item_id in wanted and item_id not in out:
            out[item_id] = (item_id, value, start, end)

    context = [w for _, _, w in _clauses(before) if _own_words(w, pediatric)] + [w for _, _, w in own]
    chest_told = any(_any(w, _CHEST) for w in context)
    loss_told = any(_any(w, CUE_STEMS["weight_loss"]) for w in context)
    headache_told = any(_headache_named(w) for w in context)
    exertion_told = any(any(x.startswith(_EXERTION) for x in w) for w in context)
    urine_told = any(any(x.startswith(_URINE) for x in w) for w in context)
    if kind("ha_head_injury") == "yes_no" and headache_told:
        # A denial is the fact here, so the clause is read whatever its negation (never someone else's).
        for start, end, words in _clauses(text):
            if has_kin(words) or reported_speech(words):
                continue
            hits = [w for w in words if w.startswith(_HEAD_INJURY) and not w.startswith(_NOT_INJURY)]
            blow = any(w.startswith("darbe") for w in words) and _denied(words)
            if blow or (hits and all(tr_negative_verb(w) for w in hits)):
                put("ha_head_injury", "no", start, end)
                break
    if kind("sputum") == "single_choice" and "none" in {
        str(o.get("code")) for o in wanted["sputum"].get("options") or []
    }:
        # Sim review r13 m4: "kuru öksürük" (a dry cough) brings up no sputum: "Balgam çıkmıyor".
        for start, end, words in own:
            if any(a == "kuru" and b.startswith("oksur") for a, b in zip(words, words[1:], strict=False)):
                put("sputum", "none", start, end)
                break
    for start, end, words in own:
        breath = any(x.startswith(_BREATH) for x in words) and (
            any(x.startswith(_BREATH_SHORT) for x in words) or "nefes nefese" in " ".join(words)
        )
        resting = any(x.startswith(_REST_OR_NIGHT) for x in words)
        if kind("exertional_dyspnea") == "yes_no" and breath and not resting:
            if any(x.startswith(_EXERTION) for x in words) or exertion_told:
                put("exertional_dyspnea", "yes", start, end)
        if kind("cp_breathless") == "yes_no" and breath and chest_told:
            put("cp_breathless", "yes", start, end)
        if kind("polyuria") == "yes_no" and "gece" in words and any(x.startswith("kalk") for x in words):
            counted = any(x in _TIMES for x in words) or bool(_numbers(words))
            if counted and (urine_told or any(x.startswith(_URINE) for x in words)):
                put("polyuria", "yes", start, end)
        nausea = _any(words, _NAUSEA)
        if nausea and kind("digestive_symptoms") == "multi_choice":
            if "nausea" in {str(o.get("code")) for o in wanted["digestive_symptoms"].get("options") or []}:
                put("digestive_symptoms", ["nausea"], start, end)
        if nausea and chest_told and kind("cp_nausea") == "yes_no":
            put("cp_nausea", "yes", start, end)
        if (
            kind("joint_swelling") == "yes_no"
            and any(_SWELL.match(x) for x in words)
            and not any(x.startswith(_NOT_JOINT) for x in words)
            and (
                any(x.startswith(_JOINT_WORDS) for x in words) or not any(_HEAD_PART.match(x) for x in words)
            )
        ):
            # Sim review r14 M9: "aksam sisiyo dedim. kizarik sicak degil" (to the hot-joint flag) tells
            # the swelling: the joint-swelling item, pending for the end check (P2).
            put("joint_swelling", "yes", start, end)
        if kind("pain_qualities") == "multi_choice" and any(x.startswith(_THROB) for x in words):
            if "zonklayici" in {str(o.get("code")) for o in wanted["pain_qualities"].get("options") or []}:
                put("pain_qualities", ["zonklayici"], start, end)
        if (
            any(x.startswith(_OTHER_CONDITION) for x in words)
            and any(_KNOWN.match(x) for x in words)
            and not _idiom_clause(words)
        ):
            if kind("chronic_illness") == "yes_no":
                put("chronic_illness", "yes", start, end)
            if kind("chronic_illness_list") == "free_text":
                from .normalise_tr import normalise_tr

                said = strip_said_words(normalise_tr(text[start:end])).strip()
                if any(x.startswith(_MEDICINE_WORD) for x in words):
                    # Sim review r13 M5: "kolesterol ilacı ator içiyorum" tells the condition, never the
                    # medicine sentence as a disease: only the condition's own words are the list.
                    said = ", ".join(
                        dict.fromkeys(
                            w for w in re.findall(r"[^\W\d_]+", said) if fold(w).startswith(_OTHER_CONDITION)
                        )
                    )
                if said and (_symptom_words(words) or parse_duration(text[start:end]) is not None):
                    # Sim review r22 C6: a clause that tells the complaint or its start beside the condition
                    # ("astimim var 3 gundur cok kotu") lists the condition by its lexicon name ("Astım").
                    said = _condition_names(said) or said
                if said:
                    put(
                        "chronic_illness_list",
                        _with_own_item_conditions(said, before, text, pediatric),
                        start,
                        end,
                    )
        if (
            kind("chronic_illness_list") == "free_text"
            and "chronic_illness_list" not in out
            and _own_item_condition(words)
            and (earlier := _other_conditions(before, pediatric))
        ):
            # Sim review r17 M6: the list told in an earlier turn ("kolesterol") keeps it, with this one.
            put(
                "chronic_illness_list",
                _with_own_item_conditions(earlier, before, text, pediatric),
                start,
                end,
            )
        if kind("polydipsia") == "yes_no" and (
            any(x.startswith(_THIRST) for x in words)
            or any(
                x == "su" and k + 1 < len(words) and words[k + 1].startswith("ic")
                for k, x in enumerate(words)
            )
            and any(x in _AMOUNT for x in words)
        ):
            put("polydipsia", "yes", start, end)
        if (
            kind("weight_loss_kg") == "number"
            and loss_told
            and not any(
                x.startswith("kilo") and k + 1 < len(words) and words[k + 1].startswith(_WEIGHT_GAIN)
                for k, x in enumerate(words)
            )
        ):
            kilos = {
                n.value
                for n in _numbers(words)
                if n.end < len(words) and words[n.end].startswith(_KILO) and not n.typo
            }
            if len(kilos) == 1:
                (value,) = kilos
                if float(value).is_integer() and 1 <= value <= _WEIGHT_LOSS_KG_MAX:
                    put("weight_loss_kg", int(value), start, end)
        medicine = any(x.startswith((*_MEDICINE_CUE, "surub")) for x in words)  # "öksürük şurubu"
        if kind("ear_pain") == "yes_no" and pediatric and _any(words, _EAR):
            put("ear_pain", "yes", start, end)
        if kind("cough") == "yes_no" and not medicine and any(x.startswith(_COUGH) for x in words):
            put("cough", "yes", start, end)
        if kind("cough_present") == "yes_no" and not medicine and any(x.startswith(_COUGH) for x in words):
            put("cough_present", "yes", start, end)  # sim review r16 m7
        if (
            kind("diabetes") == "yes_no"
            and any(x.startswith(_DIABETES_WORDS) for x in words)
            and any(_DIABETES_KNOWN.match(x) for x in words)
        ):
            put("diabetes", "yes", start, end)
        if kind("smoking_years") == "number" and any(x.startswith("sigara") for x in words):
            years = {
                n.value
                for n in _numbers(words)
                if n.end < len(words) and _YEARS_FOR.match(words[n.end]) and not n.typo
            }
            if len(years) == 1 and not any(_PAST_SMOKER.match(x) for x in words):
                (value,) = years
                if float(value).is_integer() and 1 <= value <= _SMOKING_YEARS_MAX:
                    put("smoking_years", int(value), start, end)
        if (
            kind("cp_duration") == "number"
            and chest_told
            and any(_EASES.match(x) for x in words)
            and not any(x.startswith(_NOT_CHEST) for x in words)
        ):
            minutes = _minutes(words)
            if minutes is not None and 1 <= minutes <= _CP_DURATION_MAX:
                put("cp_duration", minutes, start, end)
    # The chest pain itself fillable (never a red flag here): only then its character.
    _r17_story_cues(own, context, wanted, put, chest_ok="chest_pain_present" in allowed)
    _r18_story_cues(text, own, context, wanted, put, pediatric)
    if kind("diabetes") == "yes_no" and "diabetes" not in out:
        # Sim review r15 m5: a known diabetes denied in so many words ("şeker yok", "şeker hastası
        # değilim") is a told "no" for the end check, unless the story says it "yes" anywhere.
        said_yes = any(
            any(x.startswith(_DIABETES_WORDS) for x in w) and any(_DIABETES_KNOWN.match(x) for x in w)
            for w in context
        )
        for start, end, words in _clauses(text):
            if said_yes or has_kin(words) or reported_speech(words):
                continue
            if any(_denied_cue(words, stems) for stems in _DIABETES_DENIED):
                put("diabetes", "no", start, end)
                break
    return out


def _codes(spec: Mapping[str, Any]) -> set[str]:
    return {str(o.get("code")) for o in spec.get("options") or []}


def _reliever_count(words: list[str]) -> int | None:
    """Sim review r17 M5: the puffs a week said in one clause ("haftada 4 5 kere", "günde 2 kere": 14),
    or None. A range is read on its safe side, the higher count (more reliever use is worse control);
    the patient checks it at the end (P2). Never a count said for the past ("eskiden …") or per month."""
    now = [k for k, w in enumerate(words) if w in _NOW_WORDS]
    if now:
        words = words[now[-1] + 1 :]  # "eskiden ayda bir iki kere … şimdi haftada 4 5 kere": the now part
    if any(w in _LONG_AGO for w in words):
        return None
    rate = _reliever_rate(words)
    period = next((_PER_WEEK[w] for w in words if w in _PER_WEEK), None)
    if period is None:
        return rate
    nums = [n for n in _numbers(words) if not n.typo and float(n.value).is_integer()]
    counted = [n for n in nums if n.end < len(words) and words[n.end] in _TIMES]
    if not counted:
        return rate
    last = counted[0]
    before = next((n for n in nums if n.end == last.start), None)  # "4 5 kere": the range's low end
    value = int(max(last.value, before.value if before else 0)) * period
    if not 0 <= value <= _RELIEVER_MAX:
        return rate
    return max(value, rate or 0)  # sim review r22 C14: "2 saatte bir, günde 10 kere": the higher count


#: Pack revision 20 (sign-off item 4, sim review r23 M2): the hours of a day a reliever used "every N
#: hours" is counted over. The signed threshold of 84 a week is defined as "every two hours or more often
#: (12 a day, 84 a week)", so the day is 24 hours (it was 16 waking hours, sim review r22 C14, and
#: "2 saatte bir" could never reach 84).
_RATE_HOURS = 24


def _reliever_rate(words: list[str]) -> int | None:
    """Sim review r22 C14: the puffs a week of a reliever used "every N hours", or None; None too above
    the item's bound ("saatte bir": asked, never guessed). Pack revision 20 (sign-off item 4): counted
    over 24 hours ("2 saatte bi sıkıyorum": 7 × 24 / 2 = 84, the signed threshold as its comment
    defines it). Review of the build: a range is read on its frequent end ("2-3 saatte bir": every two
    hours, as a count is read on its higher end), and only the patient's use now is a rate
    (``_rate_not_now``)."""
    if _rate_not_now(words):
        return None
    for k, w in enumerate(words):
        if w != "saatte" or k == 0 or k + 1 >= len(words) or words[k + 1] not in ("bir", "bi", "1"):
            continue
        nums = [n for n in _numbers(words[:k]) if not n.typo]
        last = next((n for n in nums if n.end == k), None)
        if last is None or last.value <= 0:
            return None
        low = next((n for n in nums if n.end == last.start and 0 < n.value < last.value), None)
        hours = low.value if low is not None else last.value
        value = round(7 * _RATE_HOURS / hours)
        return value if value <= _RELIEVER_MAX else None
    return None


#: Pack revision 20 (review of the build): a rate that is not what the patient does now. Someone's advice
#: ("doktor 2 saatte bir sık dedi"): a prescriber word with a verb of saying or prescribing.
_PRESCRIBER = ("doktor", "doktur", "hekim", "hoca", "eczaci", "hemsire")
_SAID_SO = re.compile(r"^(?:de(?:di|mis|r)\w*|diyo\w*|soyle\w*|oner\w*|yaz(?:di|mis)\w*|tembih\w*)$")
#: The past ("geçen sene krizde … sıkıyordum", "sıkardım o zaman").
_LAST = frozenset({"gecen", "gecenlerde", "evvelki", "onceki"})
_PAST_SPAN = ("sene", "yil", "ay", "kis", "yaz", "bahar", "sonbahar", "kriz", "atak")
_PAST_HABIT = re.compile(r"^\w{2,}(?:[iu]yor|[iu]yo)(?:d[iu]|mus|mis)\w*$")
#: A condition ("kötüleşirsem … sıkarım", "nefesim daralırsa", "gerekirse").
_IF_VERB = re.compile(r"^\w{3,}(?:[aeiu]?rs[ae]|[dt][iu]ys[ae]|m[ae]zs[ae])(?:m|n|k|niz|lar|ler)?$")
#: The relief, not the use ("sıkınca 2 saatte bir rahatlıyorum", "2 saatte bir açılıyor").
_RELIEF_VERB = ("rahatl", "ferahl", "duzel")


def _rate_not_now(words: list[str]) -> bool:
    """Pack revision 20 (review of the build): is the rate of this clause ("2 saatte bir") someone's
    advice ("doktor … sık dedi"), the past ("geçen sene … sıkıyordum"), a condition ("kötüleşirsem …
    sıkarım") or the relief ("sıkınca … rahatlıyorum") and so no count of the reliever used now? With
    84 a week for "2 saatte bir" (sign-off item 4) such a clause would pre-alert the staff for a patient
    who uses it twice a day."""
    if any(w.startswith(_PRESCRIBER) for w in words) and any(_SAID_SO.match(w) for w in words):
        return True
    past = any(
        a in _LAST and b.startswith(_PAST_SPAN) for a, b in zip(words, words[1:], strict=False)
    ) or any(_PAST_HABIT.match(w) for w in words)
    if past and not any(w in _NOW_WORDS for w in words):
        return True
    if any(_IF_VERB.match(w) for w in words):
        return True
    return any(w.startswith(_RELIEF_VERB) and not tr_negative_verb(w) for w in words)


def _inhaler_named(words: list[str]) -> bool:
    return any(w.startswith(_INHALER) or w in _INHALER_COLOUR for w in words)


def _r17_story_cues(
    own: list[tuple[int, int, list[str]]],
    context: list[list[str]],
    wanted: Mapping[str, Mapping[str, Any]],
    put: Any,
    chest_ok: bool = True,
) -> None:
    """Sim review r17 M5: story facts the booth asked again from scratch. Each from the patient's own
    clauses (never denied, someone else's or reported: ``own``), only for the department's pack items
    (``wanted``; red flags are never among them), as pending told facts for the end check (P2):

    - ``nocturia``: "gece" with a urine word in the clause ("gece tuvalete kalkıyorum"), or "gece" with
      "kalk-" once the story spoke of passing urine ("tuvalet çok gitmek, gece de kalkmak");
    - ``cp_character`` "pressure": "baskı", "basınç", "taş gibi" once the story named a chest pain,
      never in a breathing (asthma, COPD) story, where a tight chest is no chest pain (r14 M5);
    - ``reliever_per_week``: "haftada 4 5 kere" with the inhaler named in the clause or the story;
    - ``aggravating_activity``: the stairs or walking with a "worse" verb ("merdivende beter oluyo")."""

    def kind(item_id: str) -> str | None:
        return wanted[item_id].get("kind") if item_id in wanted else None

    urine_told = any(any(x.startswith(_URINE) for x in w) for w in context)
    chest_told = any(_any(w, _CHEST) for w in context)
    breathing = asthma_story(context)
    inhaler_told = any(_inhaler_named(w) for w in context)
    activities: list[str] = []
    span: tuple[int, int] | None = None
    reliever: tuple[int, int, int] | None = None
    for start, end, words in own:
        night = any(x.startswith(_NIGHT) for x in words)
        if kind("nocturia") == "yes_no" and night and not any(tr_negative_verb(x) for x in words):
            urine = any(x.startswith(_URINE) for x in words)
            if urine or (urine_told and any(x.startswith("kalk") for x in words)):
                put("nocturia", "yes", start, end)
        if kind("cp_character") == "multi_choice" and "pressure" in _codes(wanted["cp_character"]):
            pressing = any(x.startswith(_PRESSURE) for x in words) or any(
                a in _STONE and b == "gibi" for a, b in zip(words, words[1:], strict=False)
            )
            if pressing and chest_ok and chest_told and not breathing:
                put("cp_character", ["pressure"], start, end)
        if kind("reliever_per_week") == "number" and (
            _inhaler_named(words) or (inhaler_told and any(x.startswith(_INHALER_USE) for x in words))
        ):
            count = _reliever_count(words)
            if count is not None and (reliever is None or count > reliever[0]):
                reliever = (count, start, end)  # sim review r22 C14: the higher count said in the story
        if kind("aggravating_activity") == "multi_choice" and any(_WORSE.match(x) for x in words):
            codes = _codes(wanted["aggravating_activity"])
            named = [
                code
                for code, stems in _ACTIVITY.items()
                if code in codes and any(x.startswith(stems) for x in words)
            ]
            for code in named:
                if code not in activities:
                    activities.append(code)
                    span = (span[0], end) if span else (start, end)
    if reliever is not None:
        put("reliever_per_week", *reliever)
    if activities and span:
        put("aggravating_activity", activities, *span)


#: Sim review r18 M4: a headache worse on bending, straining or coughing (``ha_valsalva``), folded
#: word starts of the converb ("eğilince", "ıkınınca", "öksürünce", "hapşırınca", "eğildiğimde").
_VALSALVA = ("egil", "ikin", "oksur", "hapsir")
_MORNING = ("sabah",)
#: The nights a week said with an asthma night ("hırıltıyla uyanıyorum haftada 3 gece").
_NIGHT_SYMPTOM = ("hiril", "uyan", "nefes", "oksur", "tikan", "sikis")
#: A controller inhaler: by name, as "koruyucu", or by a colour that is no reliever's blue.
_CONTROLLER = (
    "koruyucu",
    "seretide",
    "symbicort",
    "foster",
    "pulmicort",
    "flixotide",
    "budesonid",
    "seroflo",
)
_CONTROLLER_COLOUR = ("turuncu", "mor", "kirmizi", "pembe", "kahverengi", "beyaz")
_STOPPED_USE = re.compile(r"^(?:birak(?:t|m|ti|tim|mis|iyor|tik)\w*|bitti\w*|bitmis\w*)$")
#: Sim review r22 C15: a cortisone inhaler ("kortizonlu sprey") is a controller; cortisone tablets are not.
_SPRAY = ("sprey", "spirey", "ispirey", "inhaler", "pompa", "fisfis")
_RELIEVER_NAMED = ("ventol", "vental", "salbutamol", "mavi")
#: An emergency visit ("acile gittim", "acile kaldırdılar", "acilde yattım").
_EMERGENCY = ("acil",)
_VISIT = re.compile(r"^(?:git|gid|gel|kaldir|yat|basvur|kos|getir|goturd)\w*$")
_LONG_PAST = frozenset({"cocukken", "kucukken", "yillar", "yillarca", "eskiden", "onceden"})
#: Cortisone tablets or syrup ("kortizon hap verdiler", "kortizon şurup içtim").
_CORTISONE = ("kortizon", "kortizan", "prednol", "deltacortril", "deltakortril", "medrol")
_ORAL = ("hap", "tablet", "surup", "ic", "ict")
#: No appetite ("iştahı yok", "iştahım kesildi", "hiç bir şey yemedi").
_APPETITE = ("istah", "istah")
_NO_APPETITE = re.compile(r"^(?:yok\w*|kesil\w*|azal\w*|kacti|kacmis)$")
_ATE_NOTHING = re.compile(r"^(?:ye(?:me|mi|mey)\w*|yiye(?:me|mi)\w*)$")
#: Atopy in the patient's own past ("çocukken egzama vardı", "küçükken astımım vardı").
_ATOPY = ("egzam", "egzem", "atopi", "saman")
_CHILDHOOD = frozenset({"cocukken", "kucukken", "bebekken", "eskiden", "onceden", "gencken"})
#: Fever words and a temperature said beside them (37.5 to 42 degrees).
_FEVER_WORDS = ("ates", "isitma", "derece", "olc", "termometre")
_TEMP = re.compile(r"(?<![\d.,])(3[5-9]|4[0-3])(?:[.,](\d))?(?![\d.,]|\s*(?:yas|yaş|kilo|kg|cm|gun|gün))")
_FEVER_SENTENCE = re.compile(
    r"(?:[;!?\n]|(?<!\d)[.,]|[.,](?!\d))+|\b(?:ama|fakat|ancak|lakin)\b", re.IGNORECASE
)
_CHILLS = ("titre", "usu", "titriy")


def _sentences(text: str) -> Iterable[tuple[int, int, str]]:
    """(start, end, text) of each clause, split like ``_clauses`` but never inside a decimal ("37.8")."""
    pos = 0
    for m in [*_FEVER_SENTENCE.finditer(text), None]:
        end = m.start() if m else len(text)
        if text[pos:end].strip():
            yield pos, end, text[pos:end]
        if m:
            pos = m.end()


def _this_week_nights(words: list[str]) -> int | None:
    """Sim review r22 C14: the nights this week the patient woke breathless or coughing ("bu hafta 3 kere
    gece nefessiz uyandım", "bu hafta 2 gece öksürükten uyandım"): a count of 0 to 7 said with "bu hafta",
    a night word and a night symptom in the clause; None otherwise."""
    at = next((k for k in range(len(words) - 1) if words[k] == "bu" and words[k + 1] == "hafta"), None)
    if at is None or not any(x.startswith(_NIGHT_SYMPTOM) for x in words):
        return None
    if not any(x.startswith("gece") for x in words):
        return None
    rest = words[at + 2 :]
    counts = [
        n
        for n in _numbers(rest)
        if not n.typo and float(n.value).is_integer() and n.end < len(rest)
        if rest[n.end] in _TIMES or rest[n.end].startswith("gece")
    ]
    if not counts:
        return None
    count = int(counts[0].value)
    return count if 0 <= count <= 7 else None


def _r18_story_cues(
    text: str,
    own: list[tuple[int, int, list[str]]],
    context: list[list[str]],
    wanted: Mapping[str, Mapping[str, Any]],
    put: Any,
    pediatric: bool,
) -> None:
    """Sim review r18 M4/M9: story facts the rules dropped, each from the patient's own clauses (never
    denied, someone else's or reported: ``own``), only for the department's pack items (``wanted``; red
    flags are never among them), pending told facts for the end check (P2):

    - ``ha_morning_worse`` / ``ha_valsalva``: "sabah … daha çok", "eğilince de artıyo" with a told
      headache; ``ha_nausea``: nausea with a told headache;
    - ``night_waking_per_week``: "haftada 3 gece" with a wheeze or waking in the clause (a range: its
      higher end); ``controller_inhaler`` "no": a controller (by name, "koruyucu" or a colour that is no
      reliever's blue) said stopped ("turuncu olanı bıraktım") in a story that names an inhaler;
      ``asthma_ed_visits_12m``: "acile gittim" (the times said, else 1); ``oral_steroid_12m``:
      cortisone tablets or syrup;
    - ``abd_anorexia``: "iştahı yok", "hiç bir şey yemedi"; ``atopy_history``: eczema in childhood;
    - ``fever_present`` / ``fever_max``: a temperature of 37.5 to 42 beside a fever word ("37.8
      ölçtük"); ``chills``: "titreme", "titriyorum"."""

    def kind(item_id: str) -> str | None:
        return wanted[item_id].get("kind") if item_id in wanted else None

    headache_told = any(_headache_named(w) for w in context)
    inhaler_told = any(_inhaler_named(w) for w in context)
    for start, end, words in own:
        worse = any(_WORSE.match(x) for x in words) or (
            "daha" in words and ("cok" in words or "fazla" in words)
        )
        if headache_told and worse and kind("ha_morning_worse") == "yes_no":
            if any(x.startswith(_MORNING) for x in words):
                put("ha_morning_worse", "yes", start, end)
        if headache_told and worse and kind("ha_valsalva") == "yes_no":
            if any(x.startswith(_VALSALVA) for x in words):
                put("ha_valsalva", "yes", start, end)
        if headache_told and kind("ha_nausea") == "yes_no" and _any(words, (*_NAUSEA, ("bulaniy",))):
            put("ha_nausea", "yes", start, end)
        this_week = _this_week_nights(words)
        if kind("night_waking_per_week") == "number" and this_week is not None:
            # Sim review r22 C14: "bu hafta 3 kere gece nefessiz uyandım" (this week's nights).
            put("night_waking_per_week", this_week, start, end)
        if kind("night_waking_per_week") == "number" and "haftada" in words:
            at = words.index("haftada")
            nights = [
                n
                for n in _numbers(words[at:])
                if not n.typo and float(n.value).is_integer() and n.end < len(words) - at
                if words[at + n.end].startswith("gece")
            ]
            night_said = any(x.startswith(_NIGHT_SYMPTOM) for x in words)
            if nights and night_said:
                low = next((n for n in _numbers(words[at:]) if n.end == nights[0].start), None)
                count = int(max(nights[0].value, low.value if low else 0))
                if 0 <= count <= 7:
                    put("night_waking_per_week", count, start, end)
        if kind("controller_inhaler") == "yes_no" and any(_STOPPED_USE.match(x) for x in words):
            controller = any(x.startswith(_CONTROLLER) or x in _CONTROLLER_COLOUR for x in words) or (
                any(x.startswith("kortizon") for x in words) and any(x.startswith(_SPRAY) for x in words)
            )
            reliever = any(x.startswith(_RELIEVER_NAMED) for x in words)
            if controller and not reliever and not any(x.startswith("sigara") for x in words):
                if inhaler_told or _inhaler_named(words) or any(x.startswith(_CONTROLLER) for x in words):
                    put("controller_inhaler", "no", start, end)
        if kind("asthma_ed_visits_12m") == "number" and any(x.startswith(_EMERGENCY) for x in words):
            if any(_VISIT.match(x) for x in words) and not any(x in _LONG_PAST for x in words):
                times = [
                    n.value
                    for n in _numbers(words)
                    if not n.typo and n.end < len(words) and words[n.end] in _TIMES
                ]
                count = int(max(times)) if times and float(max(times)).is_integer() else 1
                if 1 <= count <= 50:
                    put("asthma_ed_visits_12m", count, start, end)
        if kind("oral_steroid_12m") == "yes_no" and any(x.startswith(_CORTISONE) for x in words):
            if any(x.startswith(_ORAL) for x in words) and not any(x in _LONG_PAST for x in words):
                put("oral_steroid_12m", "yes", start, end)
        if kind("atopy_history") == "yes_no" and any(x.startswith(_ATOPY) for x in words):
            if any(x in _CHILDHOOD for x in words):
                put("atopy_history", "yes", start, end)
        if kind("chills") == "yes_no" and any(x.startswith(_CHILLS) for x in words):
            put("chills", "yes", start, end)
    # A clause that denies is never "own"; no appetite is said with "yok" or a negative verb, so it is
    # read from every clause that is not someone else's (a child's only in pediatrics or a proxy story).
    if kind("abd_anorexia") == "yes_no":
        for start, end, words in _clauses(text):
            if (
                not words
                or has_kin(words)
                or reported_speech(words)
                or (not pediatric and _child_named(words))
            ):
                continue
            appetite = any(
                x.startswith(_APPETITE) and k + 1 < len(words) and _NO_APPETITE.match(words[k + 1])
                for k, x in enumerate(words)
            )
            nothing = "hic" in words and any(_ATE_NOTHING.match(x) for x in words)
            if appetite or nothing:
                put("abd_anorexia", "yes", start, end)
                break
    if kind("fever_max") == "number" or kind("fever_present") == "yes_no":
        for start, end, said in _sentences(text):
            words = [w for w in tokens(said) if w != "?"]
            if not words or _denied(words) or has_kin(words) or reported_speech(words):
                continue
            if not pediatric and (_child_named(words) or _third_fever_only(words)):
                continue
            if not any(x.startswith(_FEVER_WORDS) for x in words) or any(
                x.startswith("tansiyon") for x in words
            ):
                continue
            temps = {
                float(f"{m.group(1)}.{m.group(2)}") if m.group(2) else float(m.group(1))
                for m in _TEMP.finditer(fold(said))
            }
            temps = {t for t in temps if 37.5 <= t <= 42}
            if len(temps) != 1:
                continue
            (temp,) = temps
            put("fever_present", "yes", start, end)
            if kind("fever_max") == "number":
                put("fever_max", int(temp) if temp.is_integer() else temp, start, end)
            break


# ---------------------------------------------------------------- r19 story cues (M1, M5, m9)

#: Sim review r19 M1: two red flags (``preg_vaginal_bleeding``, ``cp_crescendo``) are told across the
#: clauses of a story (a pregnancy told anywhere and spotting in an own clause; an exertional chest pain
#: and a later episode at rest). Only ever a told "yes": an urgent told fact, asked directly and first,
#: and the staff's story alert (P2, P6, P9); never a "no".
#: "hamileyim", "gebeyim" (first person, sim review r19 m9); a bare "hamile"/"gebe" only after a
#: gestational age ("9 haftalık hamile"). Never "hamile miyim", "hamile değilim", "hamile kalmaya …".
_PREGNANT_SELF = re.compile(r"^(?:hamile|gebe)(?:yim|im|yiz|iz)$")
_PREGNANT = frozenset({"hamile", "gebe"})
_GESTATION = ("haftalik", "aylik")
#: Spotting or bleeding said in a clause ("lekelenme oldu", "biraz kanama gibi", "kanıyor", "kan geldi").
_SPOTTING = (
    ("lekelen",),
    ("kanama",),
    ("kaniy",),
    ("kaniyo",),
    ("kanadi",),
    ("kan", "gel"),
    # Sim review r20 C1: clots passed ("pıhtı da geliyo").
    ("pihti", "gel"),
)
#: A bleeding from somewhere else ("burnum kanıyor", "diş etim", "idrarda kan", "dışkıda kan", a wound).
_OTHER_BLEED = (
    "burn", "agz", "agiz", "idrar", "cis", "tuvalet", "diski", "kaka", "kus", "balgam", "oksur", "yara",
    "goz", "kulak", "kesi", "dudak", "makat", "basur", "hemoroid", "diset", "cilt", "deri", "yuz",
)  # fmt: skip
_OTHER_BLEED_WORDS = frozenset({"dis", "disim", "dislerim", "el", "elim", "parmak", "parmagim"})
#: A told episode (sim review r19 M1): the pain came, started or held ("geldi", "oldu", "başladı", "tuttu").
_EPISODE = ("gel", "oldu", "oluy", "olu", "basl", "tut", "sikis", "agri", "bask", "sanci")
#: Where the belly pain is (``abd_location`` codes, sim review r19 M5): "göbek etrafı", "sağ alt".
_NAVEL = ("gobe",)
_MOVED = re.compile(r"^(?:kay|gec(?:ti|ti\w+|mis\w*|iyo\w*)|ind|yer)\w*$")
_ABD_PAIN = (("karn", "agri"), ("karin", "agri"), ("karn", "sanci"), ("karin", "sanci"), ("karn", "aci"))


def _pregnant_clause(words: list[str], said: str) -> bool:
    """A clause of the patient's own that states her pregnancy ("9 haftalık hamileyim"), with no question,
    hedge or fear (r19 M1, m9)."""
    if any(_NO_QUESTION.match(w) or w.startswith(_NO_HEDGE) for w in words) or _fear(words, said):
        return False
    return any(
        _PREGNANT_SELF.match(w) or (w in _PREGNANT and k > 0 and words[k - 1].startswith(_GESTATION))
        for k, w in enumerate(words)
    )


def _spotting_clause(words: list[str], said: str) -> bool:
    """Spotting or bleeding said in an own clause, from nowhere else (r19 M1)."""
    if not _any(words, _SPOTTING) or _fear(words, said) or any(_NO_QUESTION.match(w) for w in words):
        return False
    return not any(w.startswith(_OTHER_BLEED) or w in _OTHER_BLEED_WORDS for w in words)


def _belly_sites(words: list[str]) -> list[str]:
    """The ``abd_location`` codes a clause names (r19 M5): the navel ("göbek etrafı"; "göbeğin altı" is the
    middle of the lower belly, "göbeğin üstü" the pit of the stomach) and a side with up or down ("sağ
    alta", "sol üst")."""
    out: list[str] = []
    for k, w in enumerate(words):
        nxt = words[k + 1] if k + 1 < len(words) else ""
        if w.startswith(_NAVEL):
            near = words[k + 1 : k + 3]
            if any(x.startswith("alt") for x in near):
                out.append("kasik_ortasi")
            elif any(x.startswith("ust") for x in near):
                out.append("mide_ustu")
            else:
                out.append("gobek_cevresi")
        elif w in ("sag", "sol") and nxt.startswith(("alt", "ust")):
            out.append(f"{w}_{'alt' if nxt.startswith('alt') else 'ust'}")
    return list(dict.fromkeys(out))


#: Sim review r20 C9: pain words that, with the navel or a lower side, tell a belly pain.
_BELLY_PAIN = ("agri", "sanci", "aci", "kivran")
#: Body words that make "sağ alt"/"sol alt" another place ("sol alt dişim", "sağ alt bacağım").
_NOT_BELLY = (
    "dis", "bacak", "bacag", "kol", "ayak", "ayag", "goz", "kulak", "sirt", "diz", "kalca", "omuz",
    "gogus", "gogs", "kafa", "boyun", "cene", "kaburga", "dudak", "agiz", "agz", "parmak", "parmag",
)  # fmt: skip


def _belly_site_pain(words: list[str]) -> bool:
    """Sim review r20 C9: a clause that says a belly pain by its site, without "karın": the navel ("göbeğimin
    etrafı ağrımaya başladı") or a lower side ("sağ alt tarafım ağrıyor"), with a pain word and no other
    body part ("sol alt dişim ağrıyor")."""
    if not any(w.startswith(_BELLY_PAIN) for w in words) or any(w.startswith(_NOT_BELLY) for w in words):
        return False
    return bool(_belly_sites(words))


def _r19_story_cues(
    text: str, specs: list[Mapping[str, Any]], pediatric: bool, before: str
) -> dict[str, tuple[str, Any, int, int]]:
    """Sim review r19 (M1, M5, m9): told facts the story gives across its clauses, each from the patient's
    own clauses (never denied, someone else's or reported), only for items of the department's pack
    (``specs``), pending told facts for the patient's check (P2):

    - ``pregnancy`` "yes" and ``sex`` "kadin": "hamileyim", "9 haftalık gebeyim" (never in pediatrics);
    - ``preg_vaginal_bleeding`` "yes" (a red flag): that pregnancy told anywhere in
      the story and spotting or bleeding in an own clause ("lekelenme oldu, biraz kanama gibi");
    - ``cp_crescendo`` "yes" (a red flag): a chest pain on exertion told, then a later clause of an episode
      at rest ("bugün sabah otururken de geldi, 10 dakka sürdü");
    - ``abd_location``, ``abd_migration`` and ``abd_vomiting`` in a belly-pain story: where it hurts now,
      "göbek etrafı … şimdi sağ alta kaydı" (the place it moved to), and "kustum"."""
    by_id = {str(c["item_id"]): c for c in specs if not c.get("derived_from")}

    def kind(item_id: str) -> str | None:
        return by_id[item_id].get("kind") if item_id in by_id else None

    def codes(item_id: str) -> set[str]:
        return {str(o.get("code")) for o in by_id[item_id].get("options") or []}

    out: dict[str, tuple[str, Any, int, int]] = {}

    def put(item_id: str, value: Any, start: int, end: int) -> None:
        out.setdefault(item_id, (item_id, value, start, end))

    told_before = [(-1, -1, w, text) for _, _, w in _clauses(before) if _own_words(w, pediatric)]
    here = [(s, e, w, text[s:e]) for s, e, w in _clauses(text) if _own_words(w, pediatric)]
    every = [*told_before, *here]

    # m9 / M1: a pregnancy told, then spotting.
    if not pediatric:
        pregnant = [(s, e) for s, e, w, said in every if _pregnant_clause(w, said)]
        here_pregnant = [(s, e) for s, e in pregnant if s >= 0]
        if here_pregnant:
            if kind("pregnancy") == "yes_no":
                put("pregnancy", "yes", *here_pregnant[0])
            if kind("sex") == "single_choice" and "kadin" in codes("sex"):
                put("sex", "kadin", *here_pregnant[0])
        item = "preg_vaginal_bleeding"
        if pregnant and kind(item) == "yes_no" and by_id[item].get("red_flag"):
            spotting = [(s, e) for s, e, w, said in every if _spotting_clause(w, said)]
            spotting_here = [(s, e) for s, e in spotting if s >= 0]
            if spotting_here:
                put(item, "yes", *spotting_here[0])
            elif spotting and here_pregnant:
                put(item, "yes", *here_pregnant[0])

    # M1: an exertional chest pain, then an episode at rest.
    item = "cp_crescendo"
    if kind(item) == "yes_no" and by_id[item].get("red_flag"):
        breathing = asthma_story(w for _, _, w, _ in every)
        chest_told = any(_any(w, _CHEST) and not _chest_not_pain(w, breathing) for _, _, w, _ in every)
        exertion_at: int | None = None
        for k, (s, e, w, _) in enumerate(every):
            chest = _any(w, _CHEST) and not _chest_not_pain(w, breathing)
            other = any(x.startswith(_NOT_CHEST) for x in w)
            if exertion_at is None and any(x.startswith(_EXERTION) for x in w):
                if chest or (chest_told and not other):
                    exertion_at = k
                continue
            if exertion_at is None or s < 0 or other:
                continue
            rest = any(x.startswith(_AT_REST) for x in w) and not any(_EASES.match(x) for x in w)
            if rest and (chest or any(x.startswith(_EPISODE) for x in w)):
                put(item, "yes", s, e)
                break

    # M5: where the belly pain is, that it moved to the lower right, and vomiting. Sim review r20 C9: the
    # navel or a lower side said with a pain word opens the belly story without "karın".
    belly = any(_any(w, _ABD_PAIN) or _belly_site_pain(w) for _, _, w, _ in every)
    if belly:
        seen: list[str] = []
        moved_to: tuple[str, int, int] | None = None
        named: list[tuple[str, int, int]] = []
        for s, e, w, _ in every:
            sites = _belly_sites(w)
            if (
                any(_MOVED.match(x) for x in w)
                and "sag_alt" in sites
                and {"gobek_cevresi", "mide_ustu"} & set(seen)
            ):
                if s >= 0:
                    moved_to = ("sag_alt", s, e)
            if s >= 0:
                named += [(c, s, e) for c in sites]
            seen += sites
        if moved_to is not None and kind("abd_migration") == "yes_no":
            put("abd_migration", "yes", moved_to[1], moved_to[2])
        if kind("abd_location") == "multi_choice":
            loc = [moved_to] if moved_to is not None else named
            picked = list(dict.fromkeys(c for c, _, _ in loc if c in codes("abd_location")))
            if picked:
                spans = [(s, e) for c, s, e in loc if c in picked]
                put("abd_location", picked, spans[0][0], spans[-1][1])
        if kind("abd_vomiting") == "yes_no":
            vomit = next(((s, e) for s, e, w, _ in here if _any(w, CUE_STEMS["ha_vomiting"])), None)
            if vomit is not None:
                put("abd_vomiting", "yes", *vomit)
            elif not any(_any(w, CUE_STEMS["ha_vomiting"]) for _, _, w, _ in every):
                # Sim review r20 (minor): "midem bulanıyo ama kusmadım" is a told "no" (pending, P2),
                # never with a vomiting told anywhere in the story, a hedge or a "now" only.
                for s, e, w in _clauses(text):
                    if not w or has_kin(w) or reported_speech(w) or (not pediatric and _child_named(w)):
                        continue
                    if any(x.startswith(_NO_HEDGE) or x in _NO_NOW or _NO_QUESTION.match(x) for x in w):
                        continue
                    if any(_VOMIT_DENIED.match(x) for x in w):
                        put("abd_vomiting", "no", s, e)
                        break
    return out


# ---------------------------------------------------------------- r20 story cues

#: Sim review r20 C2: orthopnoea, "3 yastıkla yatıyom", "yüksek yastıkla", "düz yatamıyom".
_PILLOWS = frozenset("iki uc dort bes 2 3 4 5 birkac yuksek cok fazla".split())
_LIE_FLAT_NOT = re.compile(r"^yatam(?:iy|ad|am)\w*$")
#: Sim review r20 C7: a fall or a blow, the patient's own ("düştüm", "çarptım", "burktum", "kaza"); the
#: third person ("düşmüş", "düştü") only in a story written for the patient (``pediatric``: a child's or a
#: proxy story).
_FALL_OWN = re.compile(
    r"^(?:dus(?:tum|tuk|musum|mustum)|carp(?:tim|tik|misim)|burk(?:tum|uldum|ulmus\w*)|kaza(?:|da|ya|si)"
    r"|kaydim)$"
)
_FALL_THIRD = re.compile(r"^(?:dus(?:tu|mus|mustu|tuler)|carp(?:ti|mis|misti)|burk(?:tu|uldu|mus))$")
#: Sim review r27 N9, decision 114 (W4, the signed verbs ``item_vocab.R25_INJURY_VERBS``): the patient's
#: own injury in the story, first person ("maçta sakatlandım", "kapıya çarptım"), or the verb of the
#: patient's own body part ("dizim burkuldu", "ayağım burkuldu", "dizim incindi"; ``_own_site_said``).
_W4_OWN = re.compile(
    r"^(?:burk(?:tum|uldum)|incin(?:dim|mistim)|sakatlan(?:dim|dik|mistim)|carp(?:tim|tik)"
    # Revision 28 (decision 128, V1): "incittim" ("ayağımı incittim").
    r"|incit(?:tim|tik|mistim))$"
)
_W4_OF_SITE = re.compile(r"^(?:burkul(?:du|mus)|incin(?:di|mis)|sakatlan(?:di|mis))$")
#: Things that fall or hit that are no injury ("ateşim düştü", "tansiyonu düştü", "kalbim çarptı").
_NOT_FALL = (
    "ates", "tansiyon", "seker", "kilo", "nabiz", "oksijen", "bardak", "telefon", "kalb", "kalp", "sac",
    "deger", "sayi", "elimden", "elinden",
)  # fmt: skip
_FAINT_DENIED = re.compile(r"^bayil(?:madim|madik|mamisim|madi|mamis|mamisti|madi\w*)$")
_FAINT_OWN = re.compile(r"^bayil(?:madim|madik|mamisim)$")
_DIZZY_WORDS = ("donu", "donme", "dondu", "doner", "karar", "sersem", "bayilacak")
#: Sim review r20 C8: a headache that bursts or throbs on coughing ("öksürünce de bi patlıyo sanki").
_BURST = re.compile(r"^(?:patl|vur|zonk|art|siddetlen|kotules|beter)\w*$")
_WAKE = ("uyan", "kalk")
_STARTS = re.compile(r"^basl(?:iy|ar|adi|io)\w*$")
#: Sim review r20 C11: nausea ("midem bulanıyo", "bulantım var"); never "bulanık" (cloudy urine).
_NAUSEA_VERB = re.compile(r"^bulan(?:iy|io|di|ir|ma(?!y))\w*$")
_VOMIT_DENIED = re.compile(r"^kus(?:madim|madi|muyorum|muyom|muyo|muyor|mamisim|madik)$")
#: Sim review r20 (major): a low blood pressure is none ("tansiyonum düşük").
_LOW = ("dusuk", "dustu", "dusme", "dusuy", "dusur")


#: Sim review r22 C9: own vomiting ("kustum", "kusuyorum", "kusuyom"); the third person ("kustu",
#: "kusuyor") only in a story written for the patient (``pediatric``: a child's or a proxy story).
_VOMIT_OWN = re.compile(r"^kus(?:tum|tuk|uyorum|uyom|uyoz|uyoruz|mustum|tugum)$")
_VOMIT_THIRD = re.compile(r"^kus(?:tu|uyor|uyo|mus|mustu)$")
#: Sim review r22 C9: a red urine ("çişim pembe gibiydi", "idrarım kırmızı", "kanlı idrar", "idrarımda kan").
_URINE_WORD = re.compile(r"^(?:idrar|cis)\w*$")
_RED_WORD = re.compile(r"^(?:pembe|kirmizi|kipkirmizi|kanli)\w*$")


def _uro_nausea(words: list[str], pediatric: bool = False) -> bool:
    mide = any(w.startswith("mide") for w in words)
    vomited = any(_VOMIT_OWN.match(w) or (pediatric and _VOMIT_THIRD.match(w)) for w in words)
    return (
        (mide and any(_NAUSEA_VERB.match(w) for w in words))
        or any(w.startswith(("bulant", "kusacak")) for w in words)
        or (vomited and not any(_VOMIT_DENIED.match(w) for w in words))
    )


def _red_urine(words: list[str]) -> bool:
    """Sim review r22 C9: a clause that tells a red or pink urine: a red word within two words of a urine
    word, or blood said right after the urine ("idrarımda kan"); never a hedge or a question (an own
    clause is never denied, ``_own_words``)."""
    if any(w.startswith(_NO_HEDGE) or _NO_QUESTION.match(w) for w in words):
        return False
    urine = [k for k, w in enumerate(words) if _URINE_WORD.match(w)]
    red = [k for k, w in enumerate(words) if _RED_WORD.match(w)]
    if any(abs(u - r) <= 2 for u in urine for r in red):
        return True
    return any(k + 1 < len(words) and words[k + 1] == "kan" for k in urine)


def _w4_injury_said(words: list[str]) -> bool:
    """Sim review r27 N9 (decision 114, W4): an own clause tells an injury with a signed verb, first person
    ("maçta sakatlandım") or of the patient's own body site ("dizim burkuldu": a site word with the first
    person possessive); never a question or a hedge ("dizim burkuldu mu bilmiyorum")."""
    if any(w.startswith(_NO_HEDGE) or _NO_QUESTION.match(w) for w in words):
        return False
    if any(_W4_OWN.match(w) for w in words):
        return True
    if not any(_W4_OF_SITE.match(w) for w in words):
        return False
    from .body_sites import load_body_sites

    return any(words[h.end - 1].endswith("m") for h in load_body_sites().sites_in(words))


def injury_verb_told(text: str, pediatric: bool = False) -> bool:
    """Sim review r28 (N9 remainder): an own clause of the story ``text`` tells an injury that is no fall: a
    signed W4 verb ("dizim burkuldu", "maçta sakatlandım", "kapıya çarptım", ``_w4_injury_said``) or the
    sprain, blow or accident words that tell ``recent_injury`` ("burktum", "çarptım", "kaza"; the third
    person only in a story written for the patient). A bare "düşmedim" denies the fall only, so it never
    overturns such an injury. Never a fall itself ("düştüm"), a slip, a denied or someone else's clause."""
    for _, _, words in _clauses(text):
        if not _own_words(words, pediatric) or any(w.startswith(_NOT_FALL) for w in words):
            continue
        if _w4_injury_said(words):
            return True
        if any(
            (_FALL_OWN.match(w) or (pediatric and _FALL_THIRD.match(w))) and not w.startswith(("dus", "kay"))
            for w in words
        ):
            return True
    return False


def _r20_story_cues(
    text: str, specs: list[Mapping[str, Any]], pediatric: bool, before: str
) -> dict[str, tuple[str, Any, int, int]]:
    """Sim review r20: told facts the rules dropped, each from the patient's own clauses (never denied,
    someone else's or reported), only for the department's pack items (``specs``; never a red flag or a
    derived item), pending told facts for the patient's check (P2):

    - ``orthopnea`` "yes": "3 yastıkla yatıyom", "düz yatamıyom" (C2);
    - ``recent_injury`` "yes": "düştüm", "çarptım"; "düşmüş" in a story written for the patient (C7);
    - ``fall_fainted`` "no": "bayılmadım" ("bayılmadı" for the patient written for), never beside a
      dizziness or a hedge (flow);
    - ``ha_valsalva`` / ``ha_morning_worse`` "yes" with a told headache: "öksürünce … patlıyo",
      "sabahları uyanınca başlıyo" (C8);
    - ``uro_nausea`` "yes": "midem bulanıyo" (C11), "kustum" (r22 C9);
    - ``abd_red_urine`` "yes": "çişim pembe gibiydi", "idrarım kırmızı" (r22 C9)."""
    by_id = {str(c["item_id"]): c for c in specs if not c.get("derived_from") and not c.get("red_flag")}

    def kind(item_id: str) -> str | None:
        return by_id[item_id].get("kind") if item_id in by_id else None

    out: dict[str, tuple[str, Any, int, int]] = {}

    def put(item_id: str, value: Any, start: int, end: int) -> None:
        if kind(item_id) == "yes_no":
            out.setdefault(item_id, (item_id, value, start, end))

    own = [(s, e, w) for s, e, w in _clauses(text) if _own_words(w, pediatric)]
    story_own = [w for src in (before, text) for _, _, w in _clauses(src) if _own_words(w, pediatric)]
    headache = any(_headache_named(w) for w in story_own)
    for start, end, words in own:
        k = next((k for k, w in enumerate(words) if w.startswith("yastik")), None)
        if k is not None and k > 0 and words[k - 1] in _PILLOWS and any(w.startswith("yat") for w in words):
            put("orthopnea", "yes", start, end)
        if any(
            w == "duz" and k + 1 < len(words) and _LIE_FLAT_NOT.match(words[k + 1])
            for k, w in enumerate(words)
        ):
            put("orthopnea", "yes", start, end)
        fall = any(_FALL_OWN.match(w) or (pediatric and _FALL_THIRD.match(w)) for w in words)
        fall = fall or _w4_injury_said(words)
        if fall and not any(w.startswith(_NOT_FALL) for w in words):
            put("recent_injury", "yes", start, end)
        if headache and any(w.startswith(_VALSALVA) for w in words):
            if any(_BURST.match(w) and not tr_negative_verb(w) for w in words):
                put("ha_valsalva", "yes", start, end)
        if (
            headache
            and any(w.startswith(_MORNING) for w in words)
            and any(w.startswith(_WAKE) for w in words)
        ):
            if any(_STARTS.match(w) for w in words):
                put("ha_morning_worse", "yes", start, end)
        if _uro_nausea(words, pediatric):
            put("uro_nausea", "yes", start, end)
        if _red_urine(words):
            put("abd_red_urine", "yes", start, end)
    # The faint before the fall denied ("bayılmadı, ayağı kaymış galiba"): a told "no", never beside a
    # dizziness the story tells or a hedge.
    if kind("fall_fainted") == "yes_no":
        dizzy = any(any(w.startswith(_DIZZY_WORDS) for w in ws) for ws in story_own)
        for start, end, words in _clauses(text):
            if not words or has_kin(words) or reported_speech(words) or dizzy:
                continue
            if any(w.startswith(_NO_HEDGE) or _NO_QUESTION.match(w) for w in words):
                continue
            if any(w.startswith(_DIZZY_WORDS) for w in words):
                continue
            if any(_FAINT_OWN.match(w) or (pediatric and _FAINT_DENIED.match(w)) for w in words):
                put("fall_fainted", "no", start, end)
                break
    return out


# ---------------------------------------------------------------- r21 story cues (C3, C8, C16)

#: Sim review r21 C3: a blow to the head ("kafamı vurdum", "başımı çarptım"; "kafasını vurmuş" only in a
#: story written for the patient) and its denial ("kafamı çarpmadım").
_HEAD_OWN = re.compile(r"^(?:kafam|kafami|kafamizi|kafama|kafayi|basim|basimi|basima)$")
_HEAD_THIRD = re.compile(r"^(?:kafasi|kafasini|kafasina|basi|basini|basina)$")
_HEAD_DATIVE = frozenset({"kafama", "basima", "kafasina", "basina"})
_BLOW = re.compile(
    r"^(?:vur(?:du|dum|duk|dun|mus|musum|mustu|unca)|carp(?:ti|tim|tik|tin|mis|misim|misti|inca))$"
)
_BLOW_DENIED = re.compile(r"^(?:vur|carp)ma(?:di|dim|dik|mis|misim|misti|dan)$")
#: Sim review r21 C8: waking at night breathless (``pnd``), in any order within a sentence.
_NIGHT_WORD = re.compile(r"^gece(?:|leri|de|leyin|ler)$")
_WAKE_WORD = re.compile(r"^uyan\w*$")
_CHOKE = re.compile(r"^bogul\w*$")
_SENTENCE = re.compile(r"(?:[;!?\n]|(?<!\d)\.|\.(?!\d))+")
#: Sim review r21 C8: weight gain ("kilo aldım", "kilom arttı", "eteklerim dar geliyo").
_GAINED = re.compile(r"^(?:al(?:d|iy|io|mis)|art(?:t|iy|io|mis))\w*$")
_LOST = ("ver", "kayb", "kaybet", "git", "dus")
_CLOTHES = ("etek", "pantolon", "elbise", "kiyafet", "giysi", "kemer", "gomlek")
#: Sim review r21 C3: a reliever that does not help ("ventolin … pek işe yaramıyo", "nefes açıcı kesmiyor").
_NO_HELP = re.compile(r"^(?:yaram(?:iy|io|ad|az)|kesm(?:iy|io|ed|ez)|acm(?:iy|io|ad|az))\w*$")
_NO_EFFECT = re.compile(r"^(?:etm(?:iy|io|ed|ez)\w*|yok)$")
_HOURS_BACK = frozenset({"bir", "1", "iki", "2", "uc", "3", "dort", "4", "yarim"})
#: Sim review r21 C3: a chest pain told for 20 minutes or more ("40 dakkadır", "yarım saattir").
_REST_MINUTES = 20
_RATE_WORDS = ("saatte", "dakikada", "dakkada", "dkda", "gunde", "haftada")
_AGO = frozenset({"once", "evvel"})
_SWEAT = re.compile(r"^(?:ter|terl(?:e|iy|io|edi|emis)\w*)$")
#: Sim review r21 C16: a story written for a woman of the family ("annem için yazıyorum").
_FEMALE_PROXY = frozenset(
    {"annem", "ninem", "anneannem", "babaannem", "ablam", "teyzem", "halam", "kayinvalidem", "kaynanam"}
)


def _r21_sentences(text: str) -> Iterable[tuple[int, int]]:
    """(start, end) of each sentence of ``text`` (split at a full stop, never in "37.8", or a line)."""
    pos = 0
    for m in [*_SENTENCE.finditer(text), None]:
        end = m.start() if m else len(text)
        if text[pos:end].strip():
            yield pos, end
        if m:
            pos = m.end()


def _pnd_words(words: list[str]) -> bool:
    """Night, waking and choking or breathlessness in one sentence's own words (sim review r21 C8)."""
    if not any(_NIGHT_WORD.match(w) for w in words):
        return False
    if not any(_WAKE_WORD.match(w) and not tr_negative_verb(w) for w in words):
        return False
    choke = any(_CHOKE.match(w) and not tr_negative_verb(w) for w in words)
    breath = any(
        w.startswith("nefes") and k + 1 < len(words) and words[k + 1].startswith(("alam", "kesil"))
        for k, w in enumerate(words)
    )
    window = any(w.startswith("pencere") for w in words) and any(w.startswith("ac") for w in words)
    sit_up = any(w.startswith("kalk") for w in words) and any(w.startswith("otur") for w in words)
    return choke or breath or window or sit_up


def _weight_gain_words(words: list[str]) -> bool:
    """ "kilo aldım", "kilom arttı", "pantolonum dar geliyor" (sim review r21 C8); never a loss."""
    if any(w.startswith(_LOST) for w in words) or any(tr_negative_verb(w) for w in words):
        return False
    kilo = any(w.startswith("kilo") for w in words) and any(_GAINED.match(w) for w in words)
    tight = (
        any(w.startswith(_CLOTHES) for w in words)
        and "dar" in words
        and any(w.startswith("gel") for w in words)
    )
    return kilo or tight


def _reliever_often(words: list[str]) -> bool:
    """The reliever used every 4 hours or more often ("2 saatte bir sıkıyorum"), sim review r21 C3."""
    if not any(w.startswith(_INHALER_USE) for w in words) or _rate_not_now(words):
        return False  # pack revision 20 (review of the build): advice, the past or a condition is no use now
    for k, w in enumerate(words):
        if w == "saatte" and k + 1 < len(words) and words[k + 1] in ("bir", "1"):
            return k == 0 or words[k - 1] in _HOURS_BACK or not words[k - 1].isdigit()
        if w in ("dakikada", "dakkada") and k + 1 < len(words) and words[k + 1] in ("bir", "1"):
            return True
    return False


#: C-SIM verify-5 finding 13: the two-part red flag whose story fill reads the duration alone.
_DURATION_PART_ITEMS = frozenset({"cp_rest_20min"})
#: C-MED ruling on finding 13: the derived value a told part states, recorded when its check is answered
#: (``Fact.related``): the told duration of 20 minutes or more (read by ``r_cp_told_20min_onset_unknown``).
TOLD_PART_RELATED = {("cp_rest_20min", "duration"): ("cp_told_20min", "yes")}


def told_part(item_id: str, value: Any, text: str, start: int, end: int) -> str | None:
    """C-SIM verify-5 finding 13 (C-MED ruling (a)): ``"duration"`` when the fill told ``cp_rest_20min``
    "yes" from a chest pain told lasting 20 minutes or more ("yarım saattir") and the sentence of its span
    (``text[start:end]``) says no word of rest ("dinlenirken", "otururken", "yatarken" …), so the told check
    states the duration and asks the rest; None otherwise (a rest word said: the signed check states both
    parts, as it was said). Wording only (``Fact.told_part``): the value, the answers and triage are
    unchanged."""
    if item_id not in _DURATION_PART_ITEMS or value != "yes":
        return None
    # The whole sentence around the span: "Otururken başladı, yarım saattir …" says the rest in the clause
    # before the duration's.
    left = max(text.rfind(c, 0, start) for c in ".!?\n") + 1
    rights = [i for i in (text.find(c, end) for c in ".!?\n") if i >= 0]
    sentence = text[left : min(rights) if rights else len(text)]
    words = [fold(m.group()) for m in re.finditer(r"\w+", sentence)]
    # Verifier defect 4: a rest word denied ("yatarken değil") says no rest.
    said = [k for k, w in enumerate(words) if w.startswith(_AT_REST) and "degil" not in words[k + 1 : k + 3]]
    return None if said else "duration"


def _rest_minutes(words: list[str]) -> int | None:
    """Minutes a chest pain is told lasting ("40 dakkadır", "yarım saattir", "1 saattir"), or None."""
    if any(w.startswith(_RATE_WORDS) or w in _AGO for w in words):
        return None
    if any(w.startswith(("saatlerdir", "saatlerce")) for w in words):
        return 60
    return _minutes(words)


#: Sim review r22 C10: orthopnoea in other words: "oturarak uyuyorum", "geceleri yatamıyom", "kalkıp
#: pencereyi açıyom" (the review's cue; a sign of breathlessness lying down, checked by the patient, P2).
_SITTING = re.compile(r"^oturarak$")
_SLEEP = re.compile(r"^uyu(?:y|yo|r|dum|rum)\w*$")
_UP_TO_WINDOW = re.compile(r"^kalk(?:ip|iyo|ar|ip)\w*$")
#: Sim review r22 C10: an own heart attack in the past ("kalp krizi geçirdim", "kalp krizim oldu"); the
#: third person ("geçirdi") only in a story written for the patient. Never now ("geçiriyorum"), denied
#: (``_own_words``), feared or asked.
_HAD_OWN = re.compile(r"^gecir(?:dim|mistim|misim|dik)$")
_HAD_THIRD = re.compile(r"^gecir(?:di|mis|misti)$")


def _r22_story_cues(
    text: str, specs: list[Mapping[str, Any]], pediatric: bool
) -> dict[str, tuple[str, Any, int, int]]:
    """Sim review r22 C10: told facts the rules dropped, from the patient's own clauses (never denied,
    someone else's or reported), only for items of the department's pack (``specs``), pending told facts
    for the patient's check (P2):

    - ``orthopnea`` "yes": "oturarak uyuyorum", a night word with "yatamıyom", "kalkıp pencere…";
    - ``heart_history`` ["heart_attack"]: "5 sene önce kalp krizi geçirdim" (the told words keep the
      timing), where the option is the pack's."""
    by_id = {str(c["item_id"]): c for c in specs if not c.get("derived_from") and not c.get("red_flag")}
    out: dict[str, tuple[str, Any, int, int]] = {}
    for start, end, words in _clauses(text):
        if not _own_words(words, pediatric) or _fear(words, text[start:end]):
            continue
        if any(_QUESTION.match(w) or _NO_QUESTION.match(w) for w in words):
            continue
        sitting = any(
            _SITTING.match(w) and k + 1 < len(words) and _SLEEP.match(words[k + 1])
            for k, w in enumerate(words)
        )
        night_flat = any(_NIGHT_WORD.match(w) for w in words) and any(_LIE_FLAT_NOT.match(w) for w in words)
        window = any(
            _UP_TO_WINDOW.match(w) and k + 1 < len(words) and words[k + 1].startswith("pencere")
            for k, w in enumerate(words)
        )
        if (sitting or night_flat or window) and by_id.get("orthopnea", {}).get("kind") == "yes_no":
            out.setdefault("orthopnea", ("orthopnea", "yes", start, end))
        spec = by_id.get("heart_history")
        if spec is not None and spec.get("kind") == "multi_choice" and "heart_attack" in _codes(spec):
            heart = _has(words, ("kalp", "kriz"))
            had = any(_HAD_OWN.match(w) or (pediatric and _HAD_THIRD.match(w)) for w in words) or any(
                w == "krizim" and k + 1 < len(words) and words[k + 1] in ("oldu", "olmustu")
                for k, w in enumerate(words)
            )
            if heart and had and not any(w.startswith(_NO_HEDGE) for w in words):
                out.setdefault("heart_history", ("heart_history", ["heart_attack"], start, end))
    return out


#: Sim review r23 M3: a night lost to the chest ("gece oksuruk tutuyo uyuyamiyorum", "gece nefes
#: darlığından uyandım"): could not sleep, or woke (never "uyanmıyorum"), with a chest symptom named.
_SLEEPLESS = re.compile(r"^(?:uyuyam\w*|uyan(?:d|iy|io|ir(?!d))\w*)$")
_CHEST_NIGHT = ("oksur", "nefes", "hiril", "tikan", "sikis", "bogul")
#: "olmuyor", "yapmıyor", "gelmiyor" said of the chest symptom beside it ("hırıltı olmuyor").
_NOT_HAPPENING = re.compile(r"^(?:olm|yapm|gelm|tutm)\w*$")
#: Sim review r23 M7: "ateş basıyor", "sıcak basıyor", "ter bastı": a flush, never a step.
_FLUSH = ("ates", "sicak", "sikinti", "fenalik", "uyku")
_FLUSH_WORDS = frozenset({"ter", "teri"})
_FLUSH_VERB = re.compile(r"^bas(?:iy|ti|ar|mis)\w*$")
#: Sim review r23 M7: cannot bear weight ("basamıyorum", "basamadım", "basabilmiyorum"; never "basamak",
#: a stair step, nor the past "basamıyordum"), can ("basabiliyorum"), and with difficulty ("zor
#: basıyorum").
_STEP_UNABLE = re.compile(r"^(?:basam(?:[iu]y\w*|ad\w*|am|az)|basab[ie]lm(?:[iu]y|ed)\w*)$")
_STEP_ABLE = re.compile(r"^(?:basab[ie]l(?!m)\w*|basiy\w*|basarim)$")
_HARDLY = frozenset({"zor", "zorla", "zorlukla", "guc", "gucbela"})
#: Sim review r24 S8: the words around a step not taken ("üstüne hiç basamıyorum", "yere basamıyom").
_STEP_AROUND = frozenset({"hic", "ustune", "ustume", "uzerine", "yere", "ayagimin", "ayagima", "bacagima"})


def _step_apart(words: list[str]) -> list[str]:
    """Sim review r24 S8: ``words`` without the weight bearing said in them ("hiç basamıyorum üstüne"),
    so the pain and the site said in the same clause are read; ``words`` as they are when no step is
    denied (never "basamıyordum", the past)."""
    if not any(_STEP_UNABLE.match(w) and "yord" not in w for w in words):
        return words
    return [w for w in words if not (_STEP_UNABLE.match(w) or w in _STEP_AROUND)]


#: Sim review r23 M11: the week of a pregnancy ("34 haftalık", "34 haftadayım"), 1 to 42 where the item
#: says no bounds; a child named in the clause makes it the child's age.
#: C-SIM verify-5 finding 12: "26 haftalığım" folds to "haftaligim" (the soft g).
_WEEKS_ALONG = ("haftalik", "haftalig", "haftaday", "haftasinday")
_PREGNANCY_WORDS = ("hamile", "gebe")
_BABY_WORDS = ("bebek", "bebeg", "cocuk", "cocug", "oglum", "kizim", "torun")
_GESTATION_BOUNDS = (1, 42)
#: Sim review r23 m3: an own kidney stone in the past ("taş düşürmüştüm", "böbrek taşı kırdırdım",
#: "böbreğimde taş vardı"); never "taş gibi" or "taşıdım" (carried).
_STONE_WORD = re.compile(r"^tas(?:i|im|imi|ini|lar|lari|larim)?$")
_STONE_PASSED = re.compile(r"^(?:dusur|dok(?:t|u)|kirdir|aldir)\w*$")
_STONE_HAD = re.compile(r"^(?:vardi|varmis|cikmisti|cikti|olmustu|gecirdim|gecirmistim)$")


def _r23_story_cues(
    text: str, specs: list[Mapping[str, Any]], pediatric: bool, before: str
) -> dict[str, tuple[str, Any, int, int]]:
    """Sim review r23 (M3, M7, M11, m3): told facts the rules dropped, from clauses in the patient's own
    voice (never someone else's, reported, a question or a hedge), only for items of the department's
    pack (``specs``; never a red flag or a derived item), pending told facts for the patient's check (P2):

    - ``night_waking_per_week`` 1: a night word, a chest symptom and a sleep lost or broken in one clause
      ("gece oksuruk tutuyo uyuyamiyorum"): the least the words say; a count said ("bu hafta 3 kere") is
      read before this and stands;
    - ``cannot_bear_weight`` "hic" ("üstüne hiç basamıyorum") or "zor" ("zor basıyorum"); "basabiliyorum"
      alone tells nothing and the question is asked;
    - ``gestation_weeks``: "34 haftalık", "34 haftadayım" once the story or the clause names the
      pregnancy, a whole number inside the item's bounds; never a child's age or months;
    - ``kidney_stone_history`` "yes": "3 sene önce böbreğimden taş düşürmüştüm"."""
    by_id = {str(c["item_id"]): c for c in specs if not c.get("derived_from") and not c.get("red_flag")}
    out: dict[str, tuple[str, Any, int, int]] = {}

    def has(item_id: str, kind: str) -> bool:
        return by_id.get(item_id, {}).get("kind") == kind and item_id not in out

    def voice(words: list[str]) -> bool:
        if not words or has_kin(words) or reported_speech(words):
            return False
        if any(w.startswith(_NO_HEDGE) or _NO_QUESTION.match(w) or _QUESTION.match(w) for w in words):
            return False
        return pediatric or not _child_named(words)

    # C-MED gate m3 (2026-12-26): someone else's pregnancy ("kızım gebe, 20 haftalık": a child named outside
    # pediatrics is not the patient) never makes the next clause's weeks the patient's
    pregnant = any(
        any(w.startswith(_PREGNANCY_WORDS) for w in words)
        and not has_kin(words)
        and (pediatric or not _child_named(words))
        for src in (before, text)
        for _, _, words in _clauses(src)
    )
    for start, end, words in _clauses(text):
        if not voice(words):
            continue
        past = any(w in _LONG_AGO or w in _LONG_PAST for w in words)
        # night_waking_per_week
        if (
            not past
            and has("night_waking_per_week", "number")
            and any(w.startswith(_NIGHT) or w == "hergece" for w in words)
            and any(w.startswith(_CHEST_NIGHT) for w in words)
            and any(_SLEEPLESS.match(w) for w in words)
            and not any(w in _NO_WORDS or w.startswith(("yok", "degil")) for w in words)
            # a chest verb denied ("nefesim tıkanmıyor", "hırıltı olmuyor") is no chest symptom
            and not any(
                tr_negative_verb(w) and (w.startswith(_CHEST_NIGHT) or _NOT_HAPPENING.match(w)) for w in words
            )
        ):
            every = "hergece" in words or any(
                a == "her" and b.startswith(_NIGHT) for a, b in zip(words, words[1:], strict=False)
            )
            # "her gece": a stated frequency, seven nights a week; else the least the words say
            out["night_waking_per_week"] = ("night_waking_per_week", 7 if every else 1, start, end)
        # cannot_bear_weight
        spec = by_id.get("cannot_bear_weight")
        if not past and spec is not None and has("cannot_bear_weight", "single_choice"):
            unable = any(_STEP_UNABLE.match(w) and "yord" not in w for w in words)
            flushed = {
                k + 1
                for k, (a, b) in enumerate(zip(words, words[1:], strict=False))
                if (a.startswith(_FLUSH) or a in _FLUSH_WORDS) and _FLUSH_VERB.match(b)
            }
            able = any(
                _STEP_ABLE.match(w) and "yord" not in w for k, w in enumerate(words) if k not in flushed
            )
            hardly = any(  # "zor basıyorum": said of the step itself, never "zor nefes … ateş basıyor"
                a in _HARDLY and _STEP_ABLE.match(b) and k + 1 not in flushed
                for k, (a, b) in enumerate(zip(words, words[1:], strict=False))
            )
            if flushed:
                # the clause speaks of a flush: "zor basıyor" beside it is read only with the limb or
                # the first person named ("ayağıma zor basıyorum"); the question is asked otherwise
                hardly = hardly and any(
                    a in _HARDLY and _STEP_ABLE.match(b) and b.endswith(("m", "z"))
                    for a, b in zip(words, words[1:], strict=False)
                )
            code = "hic" if unable and not able else "zor" if able and hardly and not unable else None
            if code in _codes(spec) and not any(w.startswith("degil") for w in words):
                out["cannot_bear_weight"] = ("cannot_bear_weight", code, start, end)
        # gestation_weeks
        spec = by_id.get("gestation_weeks")
        if spec is not None and has("gestation_weeks", "number") and not pediatric:
            named = any(w.startswith(_PREGNANCY_WORDS) for w in words)
            child = any(w.startswith(_BABY_WORDS) for w in words)
            if (named or (pregnant and not child and not _symptom_words(words))) and not _denied(words):
                low = spec.get("min") if isinstance(spec.get("min"), int | float) else _GESTATION_BOUNDS[0]
                high = spec.get("max") if isinstance(spec.get("max"), int | float) else _GESTATION_BOUNDS[1]
                # the week word ends the clause or stands right before the pregnancy word ("34
                # haftalık", "34 haftalık hamileyim"); "2 haftalık gecikmem / izin / ilaç / kontrol" is
                # that noun's weeks, never the pregnancy's
                weeks = {
                    n.value
                    for n in _numbers(words)
                    if not n.typo
                    and n.end < len(words)
                    and words[n.end].startswith(_WEEKS_ALONG)
                    and (n.end + 1 == len(words) or words[n.end + 1].startswith(_PREGNANCY_WORDS))
                }
                if len(weeks) == 1:
                    (value,) = weeks
                    if float(value).is_integer() and low <= value <= high:
                        out["gestation_weeks"] = ("gestation_weeks", int(value), start, end)
        # kidney_stone_history
        if has("kidney_stone_history", "yes_no") and not _denied(words):
            stone = [k for k, w in enumerate(words) if _STONE_WORD.match(w)]
            simile = any(k + 1 < len(words) and words[k + 1] == "gibi" for k in stone)
            kidney = any(w.startswith(("bobre", "bobrek")) for w in words)
            passed = any(_STONE_PASSED.match(w) for w in words)
            had = kidney and any(_STONE_HAD.match(w) for w in words)
            if stone and not simile and (passed or had):
                out["kidney_stone_history"] = ("kidney_stone_history", "yes", start, end)
    return out


def _r21_story_cues(
    text: str, specs: list[Mapping[str, Any]], pediatric: bool, before: str, reply: bool, said: str
) -> dict[str, tuple[str, Any, int, int]]:
    """Sim review r21 (C3, C8, C16): told facts the rules dropped, from the patient's own clauses (never
    denied, someone else's or reported), only for items of the department's pack (``specs``), pending told
    facts for the patient's check (P2):

    - ``fall_head_strike`` "yes": "kafamı vurdum", "başımı çarptım" ("kafasını vurmuş" in a story written
      for the patient); "no": "kafamı çarpmadım", never with a blow told anywhere, a hedge or a question;
    - ``pnd`` "yes": night, waking and choking, "nefes alamadım", a window opened or sitting up, in any
      order within a sentence ("bazen gece uyanıyom boğulur gibi, kalkıp oturuyom");
    - ``weight_gain`` "yes": "kilo aldım", "kilom arttı", "eteklerim dar geliyo";
    - ``reliever_failing`` "yes": the reliever named and "işe yaramıyor", "kesmiyor", or used every
      4 hours or more often ("2 saatte bir sıkıyorum");
    - red flags (``CUE_RED_FLAGS``, never from a reply, only ever "yes"): ``cp_cold_sweat`` (a cold sweat
      with a chest pain told in the story) and ``cp_rest_20min`` (a chest pain told lasting 20 minutes or
      more, with no exertion word);
    - ``sex`` "kadin": a story written for the mother ("annem için yazıyorum", ``said`` before the
      proxy mask)."""
    by_id = {str(c["item_id"]): c for c in specs if not c.get("derived_from")}
    out: dict[str, tuple[str, Any, int, int]] = {}

    def put(item_id: str, value: Any, start: int, end: int) -> None:
        spec = by_id.get(item_id)
        if spec is None or (
            spec.get("red_flag") and (item_id not in CUE_RED_FLAGS or reply or value != "yes")
        ):
            return
        if spec.get("kind") == "yes_no" or (
            item_id == "sex" and value in {str(o.get("code")) for o in spec.get("options") or []}
        ):
            out.setdefault(item_id, (item_id, value, start, end))

    here = [(s, e, w) for s, e, w in _clauses(text) if _own_words(w, pediatric)]
    story = [w for src in (before, text) for _, _, w in _clauses(src) if _own_words(w, pediatric)]

    # fall_head_strike
    def blow(words: list[str]) -> bool:
        heads = [w for w in words if _HEAD_OWN.match(w) or (pediatric and _HEAD_THIRD.match(w))]
        if not heads or not any(_BLOW.match(w) for w in words):
            return False
        return not (set(heads) <= _HEAD_DATIVE and any(w.startswith(_PAIN) for w in words))

    if "fall_head_strike" in by_id:
        hit = next(((s, e) for s, e, w in here if blow(w)), None)
        if hit is not None:
            put("fall_head_strike", "yes", *hit)
        elif not any(blow(w) for w in story):
            for start, end, words in _clauses(text):
                if not words or has_kin(words) or reported_speech(words):
                    continue
                if any(w.startswith(_NO_HEDGE) or _NO_QUESTION.match(w) for w in words):
                    continue
                head = any(_HEAD_OWN.match(w) or (pediatric and _HEAD_THIRD.match(w)) for w in words)
                if head and any(_BLOW_DENIED.match(w) for w in words):
                    put("fall_head_strike", "no", start, end)
                    break

    # pnd and reliever_failing: a sentence's own clauses together
    inhaler_told = any(_inhaler_named(w) or _has(w, ("nefes", "acici")) for w in story)
    for a, b in _r21_sentences(text):
        parts = [(a + s, a + e, w) for s, e, w in _clauses(text[a:b]) if _own_words(w, pediatric)]
        words = [x for _, _, w in parts for x in w]
        if parts and _pnd_words(words):
            put("pnd", "yes", parts[0][0], parts[-1][1])
        # The reliever's failure is said as a negative ("işe yaramıyo"): the sentence's clauses that are
        # the patient's own voice (never someone else's or reported), negated or not.
        voice = [
            (a + s, a + e, w)
            for s, e, w in _clauses(text[a:b])
            if w and not has_kin(w) and not reported_speech(w) and (pediatric or not _child_named(w))
        ]
        said_words = [x for _, _, w in voice for x in w]
        if not voice or any(w.startswith(_NO_HEDGE) or _NO_QUESTION.match(w) for w in said_words):
            continue
        inhaler = _inhaler_named(said_words) or _has(said_words, ("nefes", "acici"))
        no_help = any(_NO_HELP.match(w) for w in said_words) or (
            any(w.startswith(("fayda", "etki")) for w in said_words)
            and any(_NO_EFFECT.match(w) for w in said_words)
        )
        if inhaler and no_help:
            put("reliever_failing", "yes", voice[0][0], voice[-1][1])
        elif inhaler_told and any(_reliever_often(w) for _, _, w in parts):
            put("reliever_failing", "yes", parts[0][0], parts[-1][1])

    gain_kg = by_id.get("weight_gain_kg")
    for start, end, words in here:
        if _weight_gain_words(words):
            put("weight_gain", "yes", start, end)
            # Pack revision 22 (sign-off item SC5, sim review r24 S5): "3 kilo aldım" also tells how many
            # kilos (kardiyoloji ``weight_gain_kg``): one number said right before "kilo"/"kg" in the clause,
            # within the item's signed bounds; a pending told fact the patient checks (P2).
            if gain_kg is not None and gain_kg.get("kind") == "number" and not reply:
                nums = list(_numbers(words))
                ends = {n.end for n in nums}
                kilos = {
                    n.value
                    for n in nums
                    if n.end < len(words)
                    and words[n.end].startswith(_KILO)
                    and not n.typo
                    and n.start not in ends  # never a range ("2-3 kilo", "iki üç kilo"): asked
                }
                ranged = any(
                    n.end < len(words) and words[n.end].startswith(_KILO) and n.start in ends for n in nums
                )
                if len(kilos) == 1 and not ranged:
                    (value,) = kilos
                    if 0 < value <= _WEIGHT_GAIN_KG_MAX:
                        kg = int(value) if float(value).is_integer() else float(value)
                        out.setdefault("weight_gain_kg", ("weight_gain_kg", kg, start, end))

    # The chest pain red flags (never from a reply).
    if not reply and ("cp_cold_sweat" in by_id or "cp_rest_20min" in by_id):
        breathing = asthma_story(story)

        def chest(words: list[str]) -> bool:
            return _any(words, _CHEST) and not _chest_not_pain(words, breathing)

        chest_told = any(chest(w) for w in story)
        exertion = any(chest(w) and any(x.startswith(_EXERTION) for x in w) for w in story)
        for k, (start, end, words) in enumerate(here):
            if chest_told and any(_SWEAT.match(w) and not tr_negative_verb(w) for w in words):
                if not any(w.startswith(("yok", "degil")) for w in words):
                    put("cp_cold_sweat", "yes", start, end)
            if exertion or not chest(words):
                continue
            nxt = here[k + 1][2] if k + 1 < len(here) and here[k + 1][0] >= end else []
            for w, (a, b) in ((words, (start, end)), (nxt, (start, here[k + 1][1] if nxt else end))):
                if not w or any(x.startswith(_EXERTION) for x in w) or (w is nxt and _symptom_words(w)):
                    continue
                minutes = _rest_minutes(w)
                if minutes is not None and _REST_MINUTES <= minutes <= _CP_DURATION_MAX:
                    put("cp_rest_20min", "yes", a, b)
                    break

    # sex: a story written for a woman of the family.
    if not pediatric or reply:
        return out
    word = _proxy_word(said)
    if word in _FEMALE_PROXY:
        clause = next(((s, e) for s, e, w in _clauses(said) if word in w), None)
        if clause is not None:
            put("sex", "kadin", *clause)
    return out


def alert_without_symptom(item_id: str, text: str, before: str, pediatric: bool = False) -> bool:
    """Sim review r20 C2: is a decision-table alert for ``item_id`` only the table's cue, with the symptom
    itself never told? For the chest pain item (``_ALERT_NEEDS_SYMPTOM``): its alert cues ("nefesim
    kesil", "terle", "geçmiyor") are features of a chest pain, so with no own clause of the story
    (``before`` and ``text``) naming the chest ("merdiven çıkarken nefesim kesiliyo") the alert says no
    chest pain: the story is not closed as if the red flag were told (its told fact is still asked first).
    False for every other item (their table cues are the red flag's own words: "kapkara", "dilim
    dolaştı")."""
    if item_id not in _ALERT_NEEDS_SYMPTOM:
        return False
    stems = CUE_STEMS.get(item_id, ())
    for src in (before, text):
        for _, _, words in _clauses(src):
            if _own_words(words, pediatric) and _any(words, stems):
                return False
    return True


#: Sim review r20 C2: red flags whose decision-table alert cues are features of the symptom, not the
#: symptom (kardiyoloji: "nefesim kesil" → chest pain).
_ALERT_NEEDS_SYMPTOM = frozenset({"chest_pain_present"})


def _list_hypertension(
    text: str, specs: Iterable[Mapping[str, Any]]
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r20 (major): "tansiyon" named in the reply to the long-term illness list ("kalp ritim
    bozukluğu işte, bir de tansiyon") is a told high blood pressure (pending, P2); never a low one
    ("tansiyonum düşük") or a denied one ("tansiyon yok")."""
    if not any(c.get("item_id") == "hypertension" and c.get("kind") == "yes_no" for c in specs):
        return []
    for start, end, words in _clauses(text):
        if not _own_words(words, False) or _idiom_clause(words):
            continue
        if any(re.match(r"^(?:hiper)?tansiyon\w*$", w) for w in words) and not any(
            w.startswith(_LOW) for w in words
        ):
            return [("hypertension", "yes", [(start, end)])]
    return []


_ITCH = ("kasin", "kasint")


def itch_only_story(text: str) -> bool:
    """Sim review r17 m6: is the story an itch with no pain ("kızarıklık var … çok kaşınıyo")? An own
    clause names the itch, and no clause names a pain word (``_PAIN``: "ağrı", "sızlıyor", "yanıyor",
    "batıyor" …) unless it denies it ("ağrı yok"). Then the generic "a pain now" question does not fit
    the complaint (``told_derivations.itch_covers``)."""
    itch = False
    for _start, _end, words in _clauses(text):
        if _pain_named(words) and not _denied(words):
            return False
        if any(w.startswith(_ITCH) for w in words) and _own_words(words, pediatric=True):
            itch = True
    return itch


#: Sim review r16 M4: the word of an objection ("ne alakası var kolesterolle"): the "var" of the idiom
#: never tells a condition. Folded start ("ne ilgisi var" is read by the why-asked phrases).
_IDIOM_STARTS = ("alaka",)


def _idiom_clause(words: Sequence[str]) -> bool:
    """Sim review r16 M4: a clause that objects to the question ("ne alakası var kolesterolle?", a
    why-asked phrase of the reply reader) or names "alaka": its "var" is the idiom's, never a
    known condition's."""
    return any(w.startswith(_IDIOM_STARTS) for w in words) or detect_intent(" ".join(words)) == "why_asked"


#: Sim review r15 m5: the words of a denied known diabetes ("şeker yok", "şeker hastası değilim").
_DIABETES_DENIED = (("seker",), ("diyabet",), ("seker", "hasta"), ("diyabet", "hasta"))


#: Words that deny an alert phrase said in the same clause ("kanama durmuyor değil", "öyle bir şey yok").
_ALERT_DENY = frozenset({"yok", "degil", "degildi", "hayir", "yoktu"})
#: Sim review r13 M6: red flags about breathlessness *now, at rest*. A clause about the night ("geceleri
#: nefes alamıyorum … uyanıyorum") with no word for now tells an episode, never one of these.
AT_REST_NOW_ITEMS = frozenset({"breathless_at_rest", "cp_breathless_rest"})
_NIGHT_START = ("gece", "uyan", "uykuda", "uykumdan", "uykudan")
_NOW_STARTS = ("simdi", "suan", "hala", "otururken", "dinlenirken", "dururken")


def nocturnal_only(words: Sequence[str]) -> bool:
    """A clause about the night or waking up ("geceleri", "uyanıyorum") with no word for now ("şimdi",
    "şu an", "otururken"): an episode, not a current symptom at rest (sim review r13 M6)."""
    if not any(w.startswith(_NIGHT_START) for w in words):
        return False
    now = any(w.startswith(_NOW_STARTS) for w in words) or any(
        a == "su" and b.startswith("an") for a, b in zip(words, words[1:], strict=False)
    )
    return not now


def awake_clauses(text: str) -> list[str]:
    """The clauses of ``text`` that are not about the night only (:func:`nocturnal_only`): where a rest
    symptom of :data:`AT_REST_NOW_ITEMS` said in the words closes the story (sim review r13 M6)."""
    return [text[start:end] for start, end, words in _clauses(text) if words and not nocturnal_only(words)]


def _cue_denied(words: list[str], i: int, n: int) -> bool:
    """Sim review r18 M2: is the alert cue at ``words[i : i + n]`` denied in its clause? Pack revision 21
    (review of the build, N1): a no word that denies the word right before it beside a cue said as an
    affirmed verb is another symptom's ("suyum geldi sancım yok": the waters broke, no contraction yet)."""
    span = range(i, i + n)
    affirmed = cue_affirmed_verb(words, span)
    # The same on the other two obstetric rows: a negated-verb cue ("bebeğim kıpırdamıyor kanamam yok")
    # and a noun cue with "var" ("hamileyim kanama var ağrım yok") stand as statements of their own.
    other: set[int] = set()
    if cue_stands(words, span):
        other = {k for k, w in enumerate(words) if w in _ALERT_DENY and denial_of_another(words, k, span)}
        other |= {k - 1 for k in other}
    if any(w in _ALERT_DENY for k, w in enumerate(words) if k not in span and k not in other):
        return True
    return not affirmed and _denied([w for k, w in enumerate(words) if k not in span and k not in other])


def cue_facts_for_table(
    table: Any,
    text: str,
    specs: Iterable[Mapping[str, Any]],
    pediatric: bool = False,
    before: str = "",
) -> list[tuple[str, Any, int, int]]:
    """Pack revision 21 (N2): :func:`cue_facts_from_narrative` for a department with a decision ``table``
    (None: no table). An item of an alert row with a ``deny`` list (``reliever_failing``: "burun spreyi",
    "boğaz spreyi") is told only when the story still tells it with the deny phrases' words written over
    (``decision_model.mask_alert_deny``): "burun spreyi işe yaramıyor" tells no failing reliever, "burun
    spreyi işe yaramıyor, ventolin de yetmiyor" still does. Every other item is told as before."""
    from .decision_model import mask_alert_deny  # local: decision_model is not loaded with this module

    found = list(cue_facts_from_narrative(text, specs, pediatric, before))
    guarded = {i for a in getattr(table, "alerts", ()) if a.deny for i in a.items}
    if not guarded or not any(f[0] in guarded for f in found):
        return found
    masked, masked_before = mask_alert_deny(table, text), mask_alert_deny(table, before)
    if masked == text and masked_before == before:
        return found
    kept = {f[0] for f in cue_facts_from_narrative(masked, specs, pediatric, masked_before)}
    return [f for f in found if f[0] not in guarded or f[0] in kept]


def alert_fact_from_narrative(
    text: str,
    item_id: str,
    cues: Iterable[tuple[str, ...]],
    pediatric: bool = False,
    rows: Iterable[Any] | None = None,
) -> tuple[str, str, int, int] | None:
    """Pack revision 10 (round-8 F18): ``(item_id, "yes", start, end)`` for the first own clause of
    ``text`` that says one of the decision table's alert ``cues`` for the red flag ``item_id`` (folded
    word stems, consecutive: "kanama durmuyor", "durmayan kanama"), with no denial word or negated verb
    (``_denied``, sim review r18 M2) beside it in the clause and not about someone else. A told fact,
    urgent like every red-flag fact: still asked directly and first (P6/P9), never an answer (P2). None
    when no clause says one.

    Pack revision 21: ``rows`` (``decision_model.alert_rows``), the signed alert rows of the item instead
    of their bare ``cues``, each read with what it signs beside its cues: ``deny`` (N2: a cue said with
    one of its words inside a deny phrase is not said), ``story_subject`` (N4: one of these word stems in
    the cue's sentence) and ``third_person`` (N4: those cues never in a first-person verb)."""
    if rows is None:
        return _alert_fact(text, item_id, cues, pediatric)
    for row in rows:
        found = _alert_fact(
            text,
            item_id,
            row.cues,
            pediatric,
            deny=tuple(row.deny),
            subject=tuple(row.story_subject),
            third_person=tuple(row.third_person),
            not_after=tuple(getattr(row, "not_after", ()) or ()),
        )
        if found is not None:
            return found
    return None


def _alert_fact(
    text: str,
    item_id: str,
    cues: Iterable[tuple[str, ...]],
    pediatric: bool,
    *,
    deny: tuple[tuple[str, ...], ...] = (),
    subject: tuple[str, ...] = (),
    third_person: tuple[tuple[str, ...], ...] = (),
    not_after: tuple[str, ...] = (),
) -> tuple[str, str, int, int] | None:
    """:func:`alert_fact_from_narrative` for one set of cues with its row's own conditions. Pack revision
    22 (P3): ``not_after``, a cue right after one of these words is not said ("safra kesem patladı")."""
    # Sim review r22 C1: each cue also in the forms a story says it in ("sacmaliyor" → "sacmaliyo").
    phrases = list(dict.fromkeys(f for c in cues if c for f in cue_forms(tuple(c))))
    guarded = frozenset(f for c in third_person if c for f in cue_forms(tuple(c)))
    unborn = item_id in _UNBORN_ALERT_ITEMS
    story = tuple(w for w in tokens(text) if w != "?")
    sentences = list(_r21_sentences(text)) if subject else []
    for start, end, raw in _clauses(text):
        clause = text[start:end]
        if subject:
            # Pack revision 21 (N4): the row's subject ("bebek") somewhere in the clause's sentence.
            a, b = next(((a, b) for a, b in sentences if a <= start < b), (start, end))
            if not subject_said(tokens(text[a:b]), story, subject):
                continue  # review of revision 22 (P1)
        if _alert_clause_skipped(raw, clause, item_id, pediatric):
            continue
        if _alert_said(_deny_set_aside(raw, deny), phrases, pediatric, unborn, guarded, not_after, story):
            return item_id, "yes", start, end
        # Sim review r22 C1: the clause in its written form too ("sacmaliyo" → "sacmaliyor"), so a signed
        # cue written in full matches the spoken or ASCII form; every check holds for that form as well.
        written = _sided_flank_words([w for w in tokens(normalise_tr(clause)) if w != "?"])
        if written != raw and not _alert_clause_skipped(written, clause, item_id, pediatric):
            if _alert_said(
                _deny_set_aside(written, deny), phrases, pediatric, unborn, guarded, not_after, story
            ):
                return item_id, "yes", start, end
    # Pack revision 22 (item P5 of the review of revision 21): a signed cue that says "ama" itself
    # ("ventolini çekiyorum ama rahatlamıyorum") spans two clauses; it is read in its sentence.
    across = [p for p in phrases if "ama" in p]
    for start, end in _r21_sentences(text) if across else ():
        sentence = text[start:end]
        raw = [w for w in tokens(sentence) if w != "?"]
        if subject and not subject_said(raw, story, subject):
            continue
        if _alert_clause_skipped(raw, sentence, item_id, pediatric):
            continue
        if _alert_said(_deny_set_aside(raw, deny), across, pediatric, unborn, guarded, not_after, story):
            return item_id, "yes", start, end
    return None


#: Pack revision 21 (N2): a word left where a deny phrase stood; it starts with no cue stem.
_SET_ASIDE = "\x00"


def _deny_set_aside(words: list[str], deny: tuple[tuple[str, ...], ...]) -> list[str]:
    """Pack revision 21 (N2): ``words`` with the words of every ``deny`` phrase set aside (the place is
    kept, so the words around it do not become neighbours)."""
    out = list(words)
    for signed in deny:
        phrase = (*signed[:-1], compound_stem(signed[-1]))  # review of the build: "burun sprey(leri)"
        n = len(phrase)
        for i in range(len(words) - n + 1):
            if all(words[i + k].startswith(phrase[k]) for k in range(n)):
                out[i : i + n] = [_SET_ASIDE] * n
    return out


def _alert_clause_skipped(words: list[str], clause: str, item_id: str, pediatric: bool) -> bool:
    """A clause that tells no red flag of the patient (``alert_fact_from_narrative``)."""
    # Sim review r22 C1: a no word is checked beside the cue (``_cue_denied``), never in the cue's own
    # words ("gozyasi yok", a signed cue, was never told).
    if not words:
        return True
    if has_kin(words) and not (
        (item_id in _MOVEMENT_ITEMS and _relative_reports_unborn(words))
        or (item_id in _LEAK_ITEMS and any(w in _HER_WATERS for w in words))
    ):
        return True
    if _fear(words, clause) or any(_QUESTION.match(w) for w in words):
        return True  # sim review r9: "felç mi bu?", "felç olmaktan korkuyorum" tell no flag
    if reported_speech(words):
        return True
    # Sim review r13 M6: "geceleri nefes alamıyorum … uyanıyorum" is no rest dyspnoea now.
    return item_id in AT_REST_NOW_ITEMS and nocturnal_only(words)


#: Pack revision 22 (item P7 of the review of revision 21, owner decision 90): a relative's report of the
#: unborn baby not moving counts ("eşim hamile, bebek hareket etmiyormuş", "torunum karnında hareket
#: etmiyormuş, gelinim hamile"): a clause with a kin word still tells the movement flag when it also names
#: the pregnancy, the baby, the grandchild or the womb.
_MOVEMENT_ITEMS = frozenset({"preg_reduced_movements"})
_UNBORN_WORDS = ("hamile", "gebe", "bebe", "bebis", "torun", "karnin", "karnim", "rahm")


#: Pack revision 22 (item P2 of the review of revision 21): a relative's report of the waters ("karımın
#: suyu geldi", "eşim hamile, suyu geldi"): the third-person "suyu" / "suları" in a clause with a kin word.
_LEAK_ITEMS = frozenset({"preg_fluid_leak"})
_HER_WATERS = frozenset({"suyu", "sulari"})


def _relative_reports_unborn(words: list[str]) -> bool:
    return any(w.startswith(_UNBORN_WORDS) for w in words)


#: Pack revision 20 (sign-off item 1): the fetal-movement cues are verb stems with no "bebek" word
#: ("kipirdami", "hareket etmi"), so "bebeğim" stands beside the cue, not in it. For the items of that
#: alert row it is the pregnant patient's own baby, never another patient ("bebeğim hiç hareket etmiyor").
_UNBORN_ALERT_ITEMS = frozenset({"pregnancy", "preg_reduced_movements"})
#: Pack revision 22 (item P1): the other words of the unborn baby the movement row now takes as its subject.
_OWN_BABY = re.compile(r"^(?:bebegim|bebisim|yavrum|cocugum|ikiz)\w*$")


def _alert_said(
    words: list[str],
    phrases: list[tuple[str, ...]],
    pediatric: bool,
    unborn: bool = False,
    third_person: frozenset[tuple[str, ...]] = frozenset(),
    not_after: tuple[str, ...] = (),
    story: Sequence[str] | None = None,
) -> bool:
    """Does the clause ``words`` say one of the alert cue ``phrases``, not denied and (outside a child's
    story) about no child? Sim review r22 C1: a child word of the cue itself ("bebegim hareket", the
    pregnant patient's baby) names no other patient. ``unborn`` (pack revision 20, sign-off item 1):
    "bebeğim" beside the cue names no other patient either (another child word still does).
    ``third_person`` (pack revision 21, N4): the phrases a first-person verb never says."""
    for phrase in phrases:
        n = len(phrase)
        at = [
            i
            for i in range(len(words) - n + 1)
            if all(stem_said(words[i + k], phrase[k]) for k in range(n))
            and not (phrase in third_person and FIRST_PERSON_VERB.search(words[i + n - 1]))
            and not (not_after and i > 0 and words[i - 1].startswith(not_after))
            # Review of revision 22 (P2, SC4): "evin suyu geldi", "yetmiyordu, şimdi iyiyim".
            and (story is None or cue_context_ok(phrase, words, i, story))
        ]
        # Sim review r18 M2: a negated verb denies the clause too ("bayılma falan da olmadı"), but never
        # the cue's own words ("kanama durmuyor" is the flag): those are left out of the check. A cue said
        # as an affirmed verb ("bayıldım, kusmadım") is denied by a no word only: the negated verb beside
        # it is another symptom's.
        for i in at:
            rest = words[:i] + words[i + n :]
            if unborn and any(_CHILD_PLACE.match(w) for w in rest):
                continue  # pack revision 22 (P1): "çocuğum parkta oynamıyor" is a born child
            if unborn:
                rest = [w for w in rest if not _OWN_BABY.match(w)]
            if not pediatric and _child_named(rest, words[i : i + n]):
                continue
            if not _cue_denied(words, i, n):
                return True
    return False


#: Pack revision 21 (review of the build, N4), folded: the pregnancy in the patient's words; "in my belly";
#: a place a born child is at ("parkta", "okulda", "evde", "sokakta", "kreşte", "dışarıda", "bahçede").
_PREGNANCY_SAID = ("hamile", "gebe")
_IN_THE_WOMB = frozenset({"karnimda", "karnimdaki", "karninda", "rahmimde"})
_CHILD_PLACE = re.compile(r"^(?:park|okul|ev|sokak|kres|disari|bahce|oda|yatak|besik)\w*[dt][ae]$")


def story_symptom_fact(
    text: str, item_id: str, before: str = "", pediatric: bool = False
) -> tuple[str, str, int, int] | None:
    """Pack revision 20 (review of the build), the story's second layer beside the signed table cues:
    ``(item_id, "yes", start, end)`` for the first own clause of ``text`` that says the red flag's
    symptom in the reader's own forms (``item_vocab.NEGATED_SYMPTOM_CUES``: "bebek hiç kıpırdamadı",
    "bebeğin hareketleri çok azaldı", "bebekte hareket yok", "bebek az kıpırdıyor"), not denied, asked
    about, feared or reported. Only where the words name whose symptom it is
    (``item_vocab.STORY_SYMPTOM_CONTEXT``): the baby in the clause, or the pregnancy anywhere in the story
    (``before`` and ``text``); never the patient's own movement ("yerimden kıpırdamadım"). A told fact
    like the table's (``alert_fact_from_narrative``): asked first, never an answer (P2). None for an item
    with no such context."""
    context = STORY_SYMPTOM_CONTEXT.get(item_id)
    if context is None:
        return None
    subject, condition, own_verbs = context
    story = tokens(f"{before}\n{text}")
    told = any(w.startswith(condition) for w in story)
    # Pack revision 21 (review of the build, N4): the pregnancy said in the patient's own words.
    pregnant = any(w.startswith(_PREGNANCY_SAID) for w in story)
    for start, end, raw in _clauses(text):
        clause = text[start:end]
        # "karnımda": what does not move in the belly is the unborn baby, whatever it is called
        # ("çocuk karnımda oynamıyor", "yavrum hiç hareket etmiyor karnımda").
        womb = any(w in _IN_THE_WOMB for w in raw)
        named = womb or any(w.startswith(subject) for w in raw)
        if not named and not told:
            continue
        rest = [w for w in raw if not w.startswith(subject)]
        if rest and _alert_clause_skipped(rest, clause, item_id, pediatric):
            continue
        if not pediatric and _child_named(rest, raw):
            # A pregnant patient's "çocuğum", "oğlum", "kızım" beside the verb of movement is the unborn
            # baby ("hamileyim, çocuğum 2 gündür kıpırdamıyor": revision 20 closed the story on it), unless
            # the clause says where a born child is ("oğlum parkta oynamıyor").
            if not (womb or pregnant) or any(_CHILD_PLACE.match(w) for w in rest):
                continue
        if any(w.startswith(own_verbs) and FIRST_PERSON_VERB.search(w) for w in raw):
            continue
        ends_asked = clause.rstrip().endswith("?") or text[end : end + 3].lstrip().startswith("?")
        if symptom_clause_said(item_id, raw, ends_asked=ends_asked):
            return item_id, "yes", start, end
    return None


#: Sim review r22 C6: a rate ("2 saatte bi", "her 4 saatte bir", "yarım saatte bir", "günde 3 kere") is
#: how often, never a start (folded).
_RATE = re.compile(
    r"\b(?:\d+|yarim|bir|iki|uc|dort|bes|alti|yedi|sekiz|on|birkac)\s+(?:saat|dakika|gun|hafta)(?:te|ta|de|da)"
    r"\s+(?:bir|bi)\b|\b(?:gunde|saatte|haftada)\s+(?:\d+|bir|bi|iki|uc|dort|bes|alti|on)\s*(?:kere|kez|defa)\b"
)
#: Sim review r22 C6: words that tell a known condition ("astımım var") before the complaint and its start
#: in one clause ("astimim var 3 gundur cok kotu").
_CONDITION_SAID = re.compile(r"\b(?:var|vardi|varmis|hastasiyim|hastasi)\b")


def _complaint_after_condition(clause: re.Match[str]) -> re.Match[str] | None:
    """Sim review r22 C6: the part of a history clause after its known condition ("astimim var | 3 gundur
    cok kotu", "tansiyonum var | 2 gundur basim agriyor") when that part says a start and more than the
    start (the complaint), as a match over the same text; None otherwise. "şekerim var 10 senedir" (only
    the condition's age) and "10 yıldır şekerim var" stay history."""
    said = clause.group()
    words = [w for w in tokens(said) if w != "?"]
    if not _history_piece(words) or has_kin(words) or not any(w.startswith(_CONDITION) for w in words):
        return None
    folded = fold(said)
    cut = None
    for m in _CONDITION_SAID.finditer(folded):
        cut = m.end()
    if cut is None or len(folded) != len(said):
        return None
    rest = _CLAUSE.match(clause.string, clause.start() + cut, clause.end())
    if rest is None or not rest.group().strip():
        return None
    rest_words = [w for w in tokens(rest.group()) if w != "?"]
    duration = parse_duration(rest.group())
    if duration is None or _history_piece(rest_words):
        return None
    content = [
        w for w in rest_words if not w[:1].isdigit() and parse_duration(w) is None and w not in _NUMBER_WORDS
    ]
    return rest if content else None


_NUMBER_WORDS = frozenset("bir iki uc dort bes alti yedi sekiz dokuz on yirmi otuz birkac kac".split())


def _one_start(text: str) -> tuple[Duration, str, int, int] | None:
    """The single start said in ``text`` (duration, onset code, clause span), or None.

    Sim review r8 F9: the start of the complaint, not of something else the story tells. A clause of
    the history ("2 yıldır şekerim var", "40 yıldır sigara içerim") says no start. When the complaint
    clause (the first clause that is not small talk, a fear or history, with the bare duration clauses
    right after it: "…, birkaç aydır, …") says a start, that one is taken and a start said for another
    symptom or event ("kulağını çekiştiriyor dün akşamdan beri", "bu sabah kolum uyuştu") is left out.
    Otherwise exactly one clause may say a start. A boundary or two readings are never guessed."""
    found: list[tuple[Duration, str | None, int, int, bool]] = []
    named: list[bool] = []  # the clause of each ``found`` names a symptom
    phase = "before"  # the complaint clause not reached yet, then "in" it, then "after" it
    clauses = []
    for whole in _CLAUSE.finditer(text):
        clause: re.Match[str] = _complaint_after_condition(whole) or whole
        words = [w for w in tokens(clause.group()) if w != "?"]
        if words:
            clauses.append((clause, words))
    # C-SIM finding 7 (kit 3f.2b): the clauses before a topic shift ("…, neyse kolumda kaşıntılı kızarıklık
    # var") that name no symptom are chatter and say no start ("yarım saat döndüm" is not "Bugün").
    pivot = _pivot_index([w for _, w in clauses])
    for k, (clause, words) in enumerate(clauses):
        other = (
            k < pivot
            or _history_piece(words)
            or _small_talk(words)
            or _fear(words, clause.group())
            or _gestation_piece(words)
        )
        # Sim review r22 C6: a rate ("2 saatte bi sıkıyorum", "günde 3 kere") says how often, not a start.
        duration = None if other or _RATE.search(fold(clause.group())) else parse_duration(clause.group())
        if phase == "before" and not other:
            phase = "in"
        elif phase == "in" and not (duration is not None and len(words) <= 3):
            phase = "after"  # a bare duration right after the complaint clause still belongs to it
        if duration is None:
            continue
        codes, boundary = onset_buckets(duration)
        if codes == ["months"] and _months_range(duration):
            boundary = False  # sim review r17 M5: "1-2 aydır artti" is months whichever end is meant
        if len(codes) == 1 and not duration.is_range:
            # Sim review r25 D5 (r24 S7): "bi haftadır", "1 haftadır" (exactly 7 days) is one bucket by
            # ONSET_RULE ("Birkaç hafta önce"), as the reply reader reads it; a told fact is checked anyway.
            boundary = False
        code = codes[0] if len(codes) == 1 and not boundary else None
        start = clause.start() + len(clause.group()) - len(clause.group().lstrip())
        end = clause.start() + len(clause.group().rstrip())
        found.append((duration, code, start, end, phase == "in"))
        named.append(bool(_symptom_words(words)))
    own = [f for f in found if f[4]]
    chosen = own if own else found
    if chosen and all(f[0].relative and not named[found.index(f)] for f in chosen):
        # Sim review r25 D3: "dün derbi vardı …, … 3 gündür boğazım ağrıyor": a "since" start said in the
        # clause that names the symptom, never the day of an event said in a clause that names none.
        since = [f for f, said in zip(found, named, strict=True) if said and not f[0].relative]
        chosen = since or chosen
    if any(not f[0].typo for f in chosen):
        # Sim review r17 M5: a misspelt reading ("gunduz merdiven": "gündüz", daytime, read as "gündür")
        # never outweighs a start said in so many words ("1-2 aydır artti") in the same story turn.
        chosen = [f for f in chosen if not f[0].typo]
    if len(chosen) != 1 or chosen[0][1] is None:
        return None
    duration, code, start, end, _ = chosen[0]
    assert code is not None
    return duration, code, start, end


def _gestation_piece(words: list[str]) -> bool:
    """Sim review r19 M8: a clause about the pregnancy itself ("9 haftalık hamileyim", "3 aylık gebeyim"),
    naming no symptom: its weeks are the gestation, never when the complaint started."""
    return any(w.startswith(("hamile", "gebe")) for w in words) and not (
        _symptom_words(words) or _any(words, _SPOTTING)
    )


def _months_range(d: Duration) -> bool:
    """Sim review r17 M5: a range of whole months or years, both ends a month or more ("1-2 aydır",
    "2-3 yıldır"): one onset bucket ("Birkaç ay önce ya da daha da önce") whichever end is meant. The
    amount is still never collapsed (``onset_facts_from_narrative`` leaves a range's amount out)."""
    return d.is_range and d.unit in {"month", "year"} and d.amount is not None and d.amount >= 1


def onset_from_narrative(text: str) -> tuple[str, int, int] | None:
    """The onset option code said in a narrative turn, with the span of the clause that says it;
    ``None`` unless exactly one clause states a start and its reading is one bucket, not a boundary."""
    one = _one_start(text)
    return None if one is None else one[1:]


def onset_facts_from_narrative(text: str) -> list[tuple[str, Any, int, int]]:
    """(item, value, start, end) for the onset and, when the start was said with a whole number of
    days, weeks, months or years ("iki gündür", "3 aydır"), its unit and amount too.

    Sim review r12 M1: the same whole number also fills the onset bucket's number item
    (``ONSET_COUNT_ITEMS``: "2 aydır" → ``onset_months_count`` 2, "2 yıldır" → 24), a pending told
    fact like the onset itself, so "Yaklaşık kaç ay önce başladı?" is not asked again before the
    end check. Only in the unit of its own bucket and inside the item's bounds."""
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
        count_item, count_unit, low, high = ONSET_COUNT_ITEMS.get(code, ("", "", 0, 0))
        count = int(amount)
        if count_unit == "month" and duration.unit == "year":
            count, count_unit = count * 12, "year"
        if count_item and count_unit == duration.unit and low <= count <= high:
            out.append((count_item, count, start, end))
    return out


# --------------------------------------------------------------------------- age

#: The number item "age in years" of ``common.yaml`` and ``common_cocuk.yaml`` (same id in both).
AGE_ITEM = "age_years"
#: "4 yaşında", "68 yaşındayım", "yaşındadır": the age now; never "yaşındayken" or "yaşından beri".
_AGE_WORD = re.compile(r"^yas(?:inda|indayim|indayiz|indadir|indaydi)$")
#: Sim review r18 m5: writing for a child ("oğlum için yazıyorum", "kızım adına soruyorum").
_PROXY_FOR = frozenset({"icin", "adina"})
_PROXY_VERB = re.compile(r"^(?:yaz|gel|sor|anlat|doldur|bak|getir)\w*$")
#: Sim review r20 C7: an adult relative written for ("annem için yazıyorum", "babam adına soruyorum").
_ADULT_PROXY = re.compile(
    r"^(?:annem|babam|esim|kocam|karim|dedem|ninem|anneannem|babaannem|kayinvalidem|kaynanam|kayinpederim"
    r"|kayinbabam|ablam|abim|agabeyim|kardesim|teyzem|halam|amcam|dayim)$"
)


def _proxy_word(text: str) -> str | None:
    """The folded word of the person the story is written for ("oğlum", "annem"), or None."""
    for _, _, words in _clauses(text):
        for k, w in enumerate(words[:-1]):
            if (
                (_CHILD.match(w) or _ADULT_PROXY.match(w))
                and words[k + 1] in _PROXY_FOR
                and any(_PROXY_VERB.match(x) for x in words[k + 2 :])
            ):
                return w
    return None


def proxy_story(text: str) -> bool:
    """Sim review r18 m5: is the story written by a parent for their child ("merhaba oğlum için
    yazıyorum 16 yaşında")? A child word ("oğlum", "kızım", "çocuğum") followed by "için"/"adına" and a
    verb of writing, coming or asking in one clause. A vocative ("merhaba oğlum, karnım ağrıyor") is
    none. Then the third-person clauses are the patient's (read as in pediatrics) and staff are told
    the story comes from an informant. Sim review r20 C7: an adult relative written for the same way
    ("annem için yazıyorum", "babam için yazıyorum", "eşim adına soruyorum") is a proxy story too."""
    return _proxy_word(text) is not None


def _proxy_masked(text: str, story: str) -> str:
    """Sim review r20 C7: ``text`` with the words naming the adult relative a proxy ``story`` is written
    for ("annem", "annemin", "annesi") blanked to the same length, so their clauses ("annem 83
    yaşında") read as the patient's; every span keeps its place. Unchanged outside an adult proxy story
    (a child word is never a relative word: ``KIN``)."""
    word = _proxy_word(story)
    if word is None or not _ADULT_PROXY.match(word):
        return text
    stem = word[:-1]

    def blank(m: re.Match[str]) -> str:
        w = fold(m.group())
        return " " * len(m.group()) if w.startswith(stem) and has_kin([w]) else m.group()

    return re.sub(r"[^\W\d_]+", blank, text)


def age_from_narrative(
    text: str, low: float, high: float, pediatric: bool = False
) -> tuple[int, int, int] | None:
    """Sim review r7 M2: the age a story says ("4 yaşında", "kırk beş yaşındayım"), with the span of its
    clause, when exactly one whole number in ``low``..``high`` (the age item's own bounds) is said in an
    own clause (not a relative's, not reported, not denied; a child only in pediatrics). Two different
    ages are never guessed. A pending told fact, checked at the end (P2)."""
    found: list[tuple[int, int, int]] = []
    if pediatric:
        text = _proxy_masked(text, text)  # sim review r20 C7: "annem 83 yaşında" in a proxy story
    for start, end, words in _clauses(text):
        if not words or _denied(words) or has_kin(words) or reported_speech(words):
            continue
        if not pediatric and _child_named(words):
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


# --------------------------------------------------------------------------- replies (r8 F10)

#: The scale item derived from the complaint's severity: its worst moment (C1, revision 9).
SEVERITY_ITEM = "severity"
SEVERITY_PEAK_ITEM = "severity_peak"


def peak_from_reply(text: str, answered: Any, low: float = 0, high: float = 10) -> int | float | None:
    """Sim review r8 F10: a severity reply that also says the worst moment ("şu an 3 ama ağrı tutunca 8
    9", "şimdi 2, atakta 7"): the number said in a clause about a peak ("tutunca", "olunca", "en kötü",
    "atakta", "-ince"), when another number of the same reply is the one ``answered`` (the severity
    recorded) and the peak is not. Two close numbers ("8 9", "8-9") are one estimate: its upper end,
    the worst. None for one number, no peak clause, or peak numbers far apart. The value is the derived
    ``severity_peak`` the answer's own words state, recorded with that answer (``answer_recorded
    .related``, the signed "Derived items" rule; reply facts never fill a derived item)."""
    from .understand import _TIME_CLAUSE, _now_none, _time_cue

    if isinstance(answered, bool) or not isinstance(answered, int | float):
        return None
    peak: list[float] = []
    other: list[float] = []
    cue: str | None = None
    for clause in _TIME_CLAUSE.split(fold(text)):
        if not clause or not clause.strip():
            continue
        toks = [t for t in tokens(clause) if t != "?"]
        cue = _time_cue(toks) or cue  # a clause without a time word takes the last one named
        nums = [n.value for n in _numbers(toks) if not n.typo and low <= n.value <= high]
        (peak if cue == "peak" else other).extend(nums)
    said = sorted(set(peak))
    if answered == 0 and 0.0 not in other and _now_none(text):
        other.append(0.0)  # "şimdi yok bişey … merdivende altı yedi": the 0 said for now (r12, M12)
    if not said or float(answered) not in other or float(answered) in said:
        return None
    if len(said) > 2 or said[-1] - said[0] > 2:
        return None
    best = said[-1]
    return int(best) if float(best).is_integer() else best


#: Sim review r22 C11: the faint *before* the fall (``fall_fainted``) and the head-strike questions whose
#: "bayılmadı" is about the blow, never about the fall's cause; a reply's words for the fall's cause.
FALL_FAINTED_ITEM = "fall_fainted"
_HEAD_STRIKE_ITEMS = frozenset(
    {
        "fall_head_strike",
        "head_injury_loc",
        "head_injury_drowsy",
        "head_injury_vomiting",
        "head_injury_headache",
    }
)
_FAINT_BEFORE_FALL = re.compile(
    r"\bdusmeden\b|\b(?:ondan|bu yuzden|o yuzden|bundan)(?: dolayi)? dus|\bdolayi dus"
)


def reply_facts_from_text(
    text: str,
    specs: Iterable[Mapping[str, Any]],
    pediatric: bool = False,
    story: str = "",
    lexicon: Lexicons | None = None,
    answered: str = "",
    answered_value: Any = None,
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r8 F10: what a question-phase reply volunteers for other items ("nefes normal. ama
    ben kilo gitmek, altı kilo"; "ben yok. ama baba şeker hasta"), read by the story's own rules:
    the cue fill (with the story as context, every detail needing its own words) and the medicine
    reader (not on a reply to the medicine question itself: its list is asked next, with the
    lexicon). ``specs``: the items the reply may fill (the API leaves out the answered item, red
    flags, derived items and items already answered, skipped or told). ``(item, value, spans)``;
    pending told facts for the end check (P2). ``answered_value``: what the answered item took; a "yes"
    to the allergy question fills the told allergy list from the reply (``allergy_list_from_reply``)."""
    specs = list(specs)
    out: dict[str, tuple[str, Any, list[tuple[int, int]]]] = {}
    if detect_intent(text) == "why_asked":
        # Sim review r16 M4: a reply that asks why the question is asked ("ne alakası var kolesterolle?
        # yok bilmiyom") fills no other item: its words object to the question, they tell nothing else.
        return []
    for item_id, value, start, end in cue_facts_from_narrative(text, specs, pediatric, story, reply=True):
        if item_id not in CUE_RED_FLAGS:
            out[item_id] = (item_id, value, [(start, end)])
    if FALL_FAINTED_ITEM in out and (
        answered in _HEAD_STRIKE_ITEMS or not _FAINT_BEFORE_FALL.search(fold(text))
    ):
        # Sim review r22 C11: "hayır bayılmadı" to the head-strike questions (fainting after the blow) says
        # nothing of a faint before the fall; a reply tells that one only in its own words ("düşmeden önce").
        del out[FALL_FAINTED_ITEM]
    if answered != MEDICINES_ITEM and not is_medicine_item(answered) and answered not in _ALLERGEN_LISTS:
        # The allergy list's own words ("penisilin") name an allergen, never a medicine taken: read as
        # the medicine list they put an allergen there as told and left the medicines unasked (#424's
        # order asks the allergy list first; the staff-only penicillin cross-check lost its medicine side).
        for item_id, value, spans in medicine_facts_from_narrative(text, specs, pediatric, lexicon):
            out.setdefault(item_id, (item_id, value, spans))
    if answered not in (ALLERGY_ITEM, ALLERGY_LIST_ITEM):
        for item_id, value, spans in allergy_facts_from_narrative(text, specs, lexicon):
            out.setdefault(item_id, (item_id, value, spans))
    elif answered == ALLERGY_ITEM and answered_value == "yes":
        for item_id, value, spans in allergy_list_from_reply(text, specs, lexicon):
            out.setdefault(item_id, (item_id, value, spans))
    if answered in ("chronic_illness_list", "chronic_illness"):
        for item_id, value, spans in _list_hypertension(text, specs):
            out.setdefault(item_id, (item_id, value, spans))
    if answered == MEDICINES_ITEM and answered_value == "yes":
        for item_id, value, spans in medicine_list_from_reply(text, specs, pediatric, lexicon):
            out.setdefault(item_id, (item_id, value, spans))
    if answered == SURGERY_ITEM and answered_value == "yes":
        # Sim review r14 m8: "sezaryen oldum bi kere" names the surgery: the told list.
        for item_id, value, spans in surgery_list_from_reply(text, specs, _SURGERY_LABELS):
            out.setdefault(item_id, (item_id, value, spans))
    # Sim review r14 m5: dust and animals named in any reply are the exposure item's options.
    for item_id, value, spans in exposure_facts_from_narrative(text, specs, lexicon):
        out.setdefault(item_id, (item_id, value, spans))
    return list(out.values())


def medicine_list_from_reply(
    text: str, specs: Iterable[Mapping[str, Any]], pediatric: bool = False, lexicon: Lexicons | None = None
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r13 C1: the reply that answered the regular-medicine question "yes" and names a
    medicine of the signed lexicon ("mavi fısfıs ventalin kullanıyorum … doktor largopen verdi onu
    içiyorum hala") fills the told medicine list with the patient's own medicine clauses (the story's
    reader, ``medicine_facts_from_narrative``), as the allergy question fills the allergy list
    (``allergy_list_from_reply``): the names are never lost when only the yes is taken. A lexicon name
    said exactly or read as close to one (a fuzzy match is checked by the patient at the end); a reply
    naming no lexicon medicine ("tansiyon hapı") leaves the list to its own question. Pending (P2)."""
    from .medicines import NEAR_SCORE, denies_use, parse_medicines

    if lexicon is None:
        return []
    lists = [
        str(c["item_id"])
        for c in specs
        if not c.get("red_flag")
        and c.get("kind") == "free_text"
        and is_medicine_item(str(c["item_id"]), [str(c.get("label_tr") or "")])
    ]
    if not lists:
        return []
    own = set(medicine_clauses(text, lexicon, pediatric))
    clauses: list[tuple[int, int]] = []
    brand = False
    parts = list(_clauses(text))
    for n, (start, end, words) in enumerate(parts):
        # the guards of ``medicine_clauses``: no negation, relative, reported speech, allergy, stopped
        if any(_DENY.match(w) for w in words) or has_kin(words) or reported_speech(words):
            continue
        if any(w.startswith(_ALLERGY) for w in words) or any(_STOPPED.match(w) for w in words):
            continue
        if reaction_link(words) or (not pediatric and _child_named(words)):
            continue
        after = parts[n + 1][2] if n + 1 < len(parts) else []
        if after and (denies_use(after) or any(_STOPPED.match(w) for w in after)):
            continue
        # the question asked for medicines: a close lexicon name is one without a use word too
        named = [e for e in parse_medicines(text[start:end], lexicon) if e.name and e.score > NEAR_SCORE]
        brand |= bool(named)
        if named or (start, end) in own:
            clauses.append((start, end))
        elif clauses and clauses[-1][1] == parts[n - 1][1] and any(w in _PERIOD_WORDS for w in words):
            # how often, said right after the medicine ("ventalin kullanıyorum, haftada 4 5 kere")
            clauses.append((start, end))
    if not brand:
        return []
    value, added = _join_clauses("", text, clauses, [], _MEDICINE_LIST_MAX)
    return [(lists[0], value, added)] if value else []


#: Sim review r14 M9: the leading words of a "no" to the regular-medicine question that say the rest is
#: all there is ("yok, sadece …", "hayır bir tek …"), folded.
_NO_LEAD = frozenset({"yok", "yoktur", "hayir", "duzenli"})
_ONLY_LEAD = frozenset({"sadece", "yalniz", "yalnizca", "bir", "bi", "tek", "ama", "ancak"})


def medicine_note_after_no(
    text: str, specs: Iterable[Mapping[str, Any]], pediatric: bool = False, lexicon: Lexicons | None = None
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r14 M9: the reply that answered the regular-medicine question "no" and names a
    medicine taken now and then after its no ("yok sadece agri kesici iciyom bas icin") keeps the
    medicine for staff as the told list's note "Ara sıra: agri kesici" (``OCCASIONAL_NOTE``, the note of
    sim review r9 M7: a painkiller may be an NSAID); the "no" (no regular medicine) stands. Only a
    clause that, past its leading no and "sadece", names a medicine of the signed lexicon (a name said
    exactly or a class phrase) with a use verb and denies nothing else; never someone else's, reported,
    an allergy or a stopped medicine. Only the free-text medicine list of ``specs``. Pending (P2)."""
    from .medicines import medicine_note_names
    from .normalise_tr import normalise_tr

    if lexicon is None:
        return []
    lists = [
        str(c["item_id"])
        for c in specs
        if not c.get("red_flag")
        and c.get("kind") == "free_text"
        and is_medicine_item(str(c["item_id"]), [str(c.get("label_tr") or "")])
    ]
    if not lists:
        return []
    names: list[str] = []
    spans: list[tuple[int, int]] = []
    for start, end, words in _clauses(text):
        k = 0
        while k < len(words) and words[k] in _NO_LEAD:
            k += 1
        lead = k > 0 or bool(spans)
        while k < len(words) and words[k] in _ONLY_LEAD:
            k += 1
        rest = words[k:]
        if not lead or not rest:
            continue
        if any(_DENY.match(w) for w in rest) or has_kin(rest) or reported_speech(rest):
            continue
        if any(w.startswith(_ALLERGY) for w in rest) or any(_STOPPED.match(w) for w in rest):
            continue
        if not pediatric and _child_named(rest):
            continue
        clause = text[start:end]
        if not _use_verb(clause):
            continue
        found = medicine_note_names(clause, lexicon)
        if found:
            names += [n for n in found if n.casefold() not in {x.casefold() for x in names}]
            spans.append((start, end))
    if not names:
        return []
    note = f"{OCCASIONAL_NOTE}: {', '.join(dict.fromkeys(normalise_tr(n) for n in names))}"
    return [(lists[0], note, spans)] if len(note) <= _MEDICINE_LIST_MAX else []


#: The yes/no item "had surgery before" and its free-text list (``common.yaml``).
SURGERY_ITEM = "previous_surgery"
SURGERY_LIST_ITEM = "surgery_list"
_SURGERY_LIST_MAX = 200
#: The words of the surgery question itself, never a surgery's name ("ameliyat oldum", "geçirdim"; the
#: reader's own vocabulary, no patient text).
_SURGERY_LABELS = (
    "ameliyat ameliyatlar oldum olmustum oldugum gecirdim gecirmistim yapildi kere defa sefer once sene yil",
)


def surgery_list_from_reply(
    text: str, specs: Iterable[Mapping[str, Any]], labels: Iterable[str] = ()
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r14 m8: the reply that answered the surgery question "yes" and says which one
    ("sezaryen oldum bi kere") fills the told surgery list with the patient's own clauses, as the yes
    to the medicine question fills the medicine list (r13 C1): the clauses with a word beyond the
    question's own ("ameliyat", "oldum"), yes words and fillers (``reply_residue``), in standard written
    form without the said-words ("dedim ya"). Never a denied clause; only when ``surgery_list`` is in
    ``specs``. Pending (P2): the list question then checks what was said instead of asking again."""
    allowed = {str(c["item_id"]): c for c in specs if not c.get("red_flag") and not c.get("derived_from")}
    if (allowed.get(SURGERY_LIST_ITEM) or {}).get("kind") != "free_text":
        return []
    labels = [str(x) for x in labels if x] + [str(allowed[SURGERY_LIST_ITEM].get("label_tr") or "")]
    clauses: list[tuple[int, int]] = []
    for start, end, words in _clauses(text):
        if _denied(words) or has_kin(words) or reported_speech(words):
            continue
        if reply_residue(text[start:end], SURGERY_ITEM, labels, "yes_no", "yes") is not None:
            clauses.append((start, end))
    value, added = _join_clauses("", text, clauses, [], _SURGERY_LIST_MAX)
    if not value:
        return []
    from .medicines import strip_list_filler

    return [(SURGERY_LIST_ITEM, strip_list_filler(value), added)]


#: Sim review r14 m5: the allergen lexicon's environment codes that are an exposure option of the chest
#: diseases pack (``exposure``: "Toz", "Kuş veya başka hayvanlar"). Only these; never a chemical guess.
EXPOSURE_ITEM = "exposure"
_EXPOSURE_CODES = {
    "house_dust": "dust",
    "cat": "animals",
    "dog": "animals",
    "animal_dander": "animals",
    "feathers": "animals",
}


def exposure_facts_from_narrative(
    text: str, specs: Iterable[Mapping[str, Any]], lexicon: Lexicons | None = None
) -> list[tuple[str, Any, list[tuple[int, int]]]]:
    """Sim review r14 m5: dust and animals the patient says they meet ("babannemlerde pisik var ona
    gidince daha da kötü oluyo, evde toz olunca da") are the exposure item's options (``exposure``:
    ``dust``, ``animals``), read by the signed allergen lexicon (pisik → Kedi tüyü, toz → Ev tozu):
    an exact hit in a clause that denies nothing and is not reported speech. A relative's home is still
    where the patient meets the animal, so a kin word does not set the clause aside. Only the options
    the pack's item has; pending (P2)."""
    from .medicines import parse_allergies

    if lexicon is None or lexicon.allergens is None:
        return []
    spec = next((c for c in specs if str(c.get("item_id")) == EXPOSURE_ITEM), None)
    if spec is None or spec.get("red_flag") or spec.get("kind") != "multi_choice":
        return []
    codes = {str(o.get("code")) for o in spec.get("options") or []}
    found: list[str] = []
    spans: list[tuple[int, int]] = []
    for start, end, words in _clauses(text):
        if _denied(words) or reported_speech(words):
            continue
        # The relative's word is set aside for the lexicon (it would read the clause as someone else's).
        clause = re.sub(
            r"\w+",
            lambda m: " " * len(m.group()) if _KIN.match(fold(m.group())) else m.group(),
            text[start:end],
        )
        hits = [
            _EXPOSURE_CODES[e.code]
            for e in parse_allergies(clause, lexicon)
            if e.match == "exact" and e.code in _EXPOSURE_CODES and _EXPOSURE_CODES[e.code] in codes
        ]
        if hits:
            found += [h for h in hits if h not in found]
            spans.append((start, end))
    if not found:
        return []
    return [(EXPOSURE_ITEM, [c for c in ("dust", "animals") if c in found], spans)]


# --------------------------------------------------------------------------- r11b M4 (residue)

#: Words that carry nothing beyond the answer itself: yes/no and not-knowing words, said-words,
#: particles, pronouns, quantity and hedge words, empty verbs (folded).
_RESIDUE_FILLER = frozenset(
    (
        "evet hayir dogru yanlis he hee yok yoktur yoktu var vardi degil degilim degildi bilmiyorum "
        "bilmiyom bilmem emin galiba sanirim herhalde belki aslinda zaten tabi tabii tamam aynen olur "
        "olmaz dedim dedimya "
        "demistim soyledim soylemistim diyorum diyom dedin sordun sormustun valla vallahi yani iste ya "
        "hocam efendim doktor doktorum hanim bey abi abla kizim oglum ben benim bende beni bana sen "
        "simdi suan anda hic pek cok biraz gibi oyle boyle sey bisey birsey herhangi olabilir oluyor "
        "oluyo oluyu oldu olmadi olmuyor olmuyo olmus ama fakat ile icin daha hem hep her sadece bir "
        "bunu buna onu ona sunu bura burasi orasi orda burda hatirlamiyorum hatirlamiyom neden niye "
        "soruyorsun soruyosun"
    ).split()
)
_RESIDUE_MAX = 300
#: The yes/no items that open a free-text list (``medicines.LIST_OPENERS``; kept here as ids so this
#: module does not load the lexicon module at import).
_LIST_OPENING_ITEMS = frozenset({"allergies", "current_medicines", "chronic_illness"})


def _residue_words(words: list[str], kind: str) -> list[str]:
    """The content words of a clause: three letters or more (any number for a yes/no item: "haftada 4
    5 kere"), not a filler, not a no word."""
    out = []
    for w in words:
        if w in _RESIDUE_FILLER or w in _NO_WORDS:
            continue
        if w[:1].isdigit():
            if kind == "yes_no":
                out.append(w)
            continue
        if len(w) >= 3:
            out.append(w)
    return out


def _cue_said(item_id: str, words: list[str]) -> bool:
    """Sim review r14 M11: does the clause say one of the item's own cues (``item_vocab.RED_FLAG_CUES``
    and ``CUE_STEMS``: "kapkara", "kömür gibi", "katran"), every stem as a word start in one clause?"""
    entries = (*RED_FLAG_CUES.get(item_id, ()), *CUE_STEMS.get(item_id, ()))
    return any(all(any(w.startswith(s) for w in words) for s in stems) for stems in entries)


def reply_residue(text: str, item_id: str, labels: Iterable[str], kind: str | None, value: Any) -> str | None:
    """Sim review r11b M4: the clauses of a reply whose content words the answer did not use, as the
    patient wrote them (never rewritten), for the staff brief only. ``labels``: the item's signed
    words (label, question, option texts): a word that starts like one of them (four letters, or the
    item's own term, ``item_vocab.term_word``) is the answer's own. A clause is kept when it has a
    content word that is not the item's, or, for a yes/no item, when it names the item with the other
    polarity than ``value`` ("aksam sisiyo dedim" with "Hayır" to "şiş, kızarık ve sıcak mı?"; a
    partial yes is never a plain no). None for a free-text item (the text is the answer) or a reply
    with nothing left (only yes/no, not knowing, fillers or the item's own words)."""
    if kind == "free_text" or not text.strip():
        return None
    labels = [str(x) for x in labels if x]
    own: set[str] = set()
    for label in labels:
        own |= {t[:4] for t in tokens(label) if len(t) >= 3 and not t[:1].isdigit()}
    # Sim review r12 (minor): a "yes" to a list-opening question names its entries with the item's
    # synonyms ("şeker var, tansiyon var" to the long-term illness question): those words are what the
    # yes said, never the item's own, so every clause is kept ("şeker var" was lost).
    named_entries = value == "yes" and item_id in _LIST_OPENING_ITEMS

    def item_word(w: str) -> bool:
        return w.startswith(tuple(own)) or (not named_entries and term_word(item_id, labels, w))

    kept: list[str] = []
    cue: list[str] = []
    denied_kept = False
    for start, end, words in _clauses(text):
        content = [w for w in _residue_words(words, kind or "") if not item_word(w)]
        named = any(item_word(w) for w in words if len(w) >= 3)
        other_polarity = (
            kind == "yes_no"
            and named
            and ((value == "no" and not _denied(words)) or (value == "yes" and _denied(words)))
        )
        if content or other_polarity:
            kept.append(text[start:end].strip())
            denied_kept |= other_polarity
        elif kind == "yes_no" and value == "yes" and not _denied(words) and _cue_said(item_id, words):
            cue.append(text[start:end].strip())
    if denied_kept and cue:
        # Sim review r14 M11: a yes whose words also deny part of the item ("evet dedim ya kapkara, kan
        # gormedim ama kusmadim da" → "Evet") quotes the clause that carries the item's own cue first
        # ("kapkara", "kömür gibi"), so the denials never read as the answer for staff.
        kept = [*cue, *kept]
    joined = "; ".join(k for k in kept if k)
    return joined[:_RESIDUE_MAX].rstrip() or None


# --------------------------------------------------------------------------- r9 M5 (numbers)

#: The body weight item of ``common.yaml`` (kg).
WEIGHT_ITEM = "weight_kg"
#: An adult's told body weight below this is never taken as told (sim review r9 M5: "6 kilo" lost
#: became the body weight). Needs clinical sign-off; the pack's own bounds still apply.
ADULT_WEIGHT_MIN_KG = 25
ADULT_AGE = 18


def weight_plausible(value: Any, age: Any = None, pediatric: bool = False) -> bool:
    """Can ``value`` be a told body weight? An adult (``age`` 18 or more, or no age in an adult
    department) under :data:`ADULT_WEIGHT_MIN_KG` kg cannot; a child's weight is left to the pack's
    bounds. Not a number: True (the engine's own validation decides)."""
    if isinstance(value, bool) or not isinstance(value, int | float):
        return True
    if isinstance(age, int | float) and not isinstance(age, bool):
        adult = age >= ADULT_AGE
    else:
        adult = not pediatric
    return not adult or value >= ADULT_WEIGHT_MIN_KG


def answered_number(value: Any, answered_value: Any) -> bool:
    """Sim review r9 M5: is ``value`` (a number another item was offered from a reply) the very number
    the answered item took ("6 kilo, başta dedim" to the weight lost is never the body weight)?"""
    numbers = (int, float)
    if isinstance(value, bool) or isinstance(answered_value, bool):
        return False
    if not (isinstance(value, numbers) and isinstance(answered_value, numbers)):
        return False
    return float(value) == float(answered_value)


# --------------------------------------------------------------------------- localisation (live bug)

# Live bug (owner, 2026-12-12): "ağrım var", "kızarıklık var", "şişlik var", "uyuşma var" told without
# a body site were never localised, or a site was assumed; the site said later ("dizim", "karın, biraz",
# "iki elimde") or in colloquial words ("gotum agriyor") never filled the site item. A generic symptom
# word never fills a site-specific item; the site is attached when it is said, in the same clause, a
# later clause or turn of the story, or a reply (``site_facts_from_text``), from the body-site table
# (``body_sites``, draft data). Pending told facts for the end check (P2), written by the API into the
# turn's own event (P15).

#: Words a clause that only names a site may also hold ("karın, biraz", "iki elimde", "sağ dizim galiba").
_SITE_GLUE = frozenset(
    (
        "biraz az cok en evet he hee galiba sanirim herhalde bence orasi orada orda burasi burada burda "
        "de da ki ya yani iste hocam efendim tarafi taraf tarafim tarafimda tarafinda bolge bolgesi "
        "bolgem bolgemde bolgesinde kismi kismim kisminda ic ici icinde ustu ustunde alti altinda arkasi "
        "on onu yan yani sag sol iki her ikisi ikisinde var vardi ve ile hep hem sadece yalnizca daha "
        "ozellikle bir bi su o bu ama asil esas dedim dedimya diyorum diyom soyledim yok degil "
        "orta ortasi ortasinda ortasindan ust ustte alt altta"
    ).split()
)
#: A correction of where the complaint is ("dizim dedim", "belim değil dizim").
_SITE_CORRECTION = frozenset(
    "dedim dedimya demistim soyledim soylemistim diyorum diyom degil degildi deyil".split()
)


@dataclass(frozen=True)
class SiteReading:
    """What a story turn or reply says of where a complaint is.

    ``facts``: the site facts it fills, ``(item, value, start, end, replaces)`` (``replaces`` for a
    correction of a told site). ``pending``: the symptoms still waiting for a site after it.
    ``localised``: ``(symptom, site)`` placed by it. ``unsettled``: ``(symptom, ask, site)`` for a site
    said in an ambiguous form ("kalçam", "arkam", "midem") or a limb with no side ("dizim" where the
    item needs the side): never filled silently; the question ``ask`` settles it (ONVIZIT_SITE_ASK)."""

    facts: tuple[tuple[str, Any, int, int, bool], ...] = ()
    pending: tuple[str, ...] = ()
    localised: tuple[tuple[str, str], ...] = ()
    unsettled: tuple[tuple[str, str, str], ...] = ()


def _site_only(words: list[str], sites: list[Any], symptoms: list[tuple[str, int]]) -> bool:
    """Does the clause say little but the site ("dizim", "karın, biraz", "iki elimde", "sağ dizim
    dedim")? Every other word is glue, a side, a symptom word or a said-word."""
    used = {k for h in sites for k in range(h.start, h.end)} | {i for _c, i in symptoms}
    return all(k in used or w in _SITE_GLUE or w in _NO_WORDS for k, w in enumerate(words))


def site_facts_from_text(
    text: str,
    specs: Iterable[Mapping[str, Any]],
    pending: Iterable[str] = (),
    localised: Iterable[str] = (),
    told: Mapping[str, Any] | None = None,
    pediatric: bool = False,
    sites: Any = None,
    correction: bool = False,
    reply: bool = False,
) -> SiteReading:
    """Localise the complaint in ``text`` (a story turn or a reply) with the body-site table.

    - A clause with a symptom and a site ("dizim ağrıyor", "gotum agriyor", "ellerim uyuşuyor") fills
      that symptom's site items (``BodySites.fills``).
    - A symptom said with no site anywhere in the text ("ağrım var") never fills a site item: it is
      ``pending`` (unless an earlier turn localised it, ``localised``). It may fill a generic item
      ("ağrım var" → ``pain_present`` yes).
    - A clause that names only a site ("dizim", "karın, biraz", "iki elimde") attaches it to every
      pending symptom (``pending``: the earlier turns'; the earlier clauses' of this text).
    - An ambiguous site ("kalçam", "arkam", "midem") or a limb with no side fills nothing and leaves the
      symptom pending (``unsettled``); "boğrum" fills as the chest (the safer reading) and is noted too.
    - A site item already told (``told``: pending facts' values) is never told again with another
      value, except by a correction ("dizim dedim", "belim değil dizim", or ``correction``: the caller
      read the reply as one): then the fact ``replaces`` the told one.

    Never someone else's or a denied clause ("dizim ağrımıyor"); ``specs`` are the items it may fill
    (the API leaves out red flags, derived items and answered ones).

    ``reply`` (sim review r14 M3): ``text`` is a reply to a question; a clause that names only a site
    ("sadece ellerde" to the fever-with-rash question) gives a pain its site only when the clause has a
    pain word itself: an itch's hands are never "Ağrının yeri"."""
    from .body_sites import load_body_sites

    table = sites if sites is not None else load_body_sites()
    forced = correction  # the caller read the words as a correction ("dizim dedim", premise_denied)
    specs = list(specs)
    told = dict(told or {})
    waiting = list(dict.fromkeys(pending))
    done = set(localised)
    facts: dict[str, tuple[str, Any, int, int, bool]] = {}
    found: list[tuple[str, str]] = []
    unsettled: list[tuple[str, str, str]] = []
    generic: list[tuple[str, int, int]] = []
    side_items = {
        r.item for r in table.fill_rules if any(isinstance(t, Mapping) for t in r.sites.values())
    } & {str(c.get("item_id")) for c in specs}

    def add(fills: Mapping[str, Any], start: int, end: int, correction: bool) -> None:
        for item_id, value in fills.items():
            old = told.get(item_id)
            replaces = False
            if old is not None and old != value:
                if isinstance(value, list) and isinstance(old, list):
                    if set(value) <= set(old):
                        continue
                    replaces = correction  # "belim değil karnım": the belly instead of the back
                elif not correction:
                    continue
                else:
                    replaces = True
            elif old is not None:
                continue
            prev = facts.get(item_id)
            if prev is not None and isinstance(prev[1], list) and isinstance(value, list):
                value = list(dict.fromkeys([*prev[1], *value]))
                start = prev[2]
            elif prev is not None:
                continue
            facts[item_id] = (item_id, value, start, end, replaces or (prev[4] if prev else False))

    def place(name: str, hits: list[Any], start: int, end: int, correction: bool) -> bool:
        """Attach ``hits`` to the symptom ``name``; False when every site is unsettled."""
        settled = [h for h in hits if table.settled(h)]
        for h in hits:
            if h.ask is not None:
                unsettled.append((name, h.ask, h.code))
            elif h.code in table.limbs and not h.sides and table.needs_side(h.code, side_items):
                unsettled.append((name, "side", h.code))
        if not settled:
            return False
        add(table.fills(name, settled, specs), start, end, correction)
        found.extend((name, table.fill_as.get(h.code, h.code)) for h in settled)
        return True

    for start, end, words in _clauses(text):
        if not words or has_kin(words) or reported_speech(words):
            continue
        if not pediatric and any(_CHILD.match(w) for w in words):
            continue
        symptoms = table.symptoms_in(words)
        names = list(dict.fromkeys(c for c, _i in symptoms))
        hits = [h for h in table.sites_in(words) if names or not h.near]
        said_sites = list(hits)
        correction = forced or any(w in _SITE_CORRECTION for w in words)
        if _denied(words) and not (correction and hits):
            continue
        if correction and hits:
            # "belim değil dizim": the site denied is not the site; the sites left stand.
            hits = [h for h in hits if not (h.end < len(words) and words[h.end] in _NOT_WORDS_SITE)]
        if names and hits:
            for name in names:
                if place(name, hits, start, end, correction):
                    done.add(name)
                    if name in waiting:
                        waiting.remove(name)
                elif name not in done and name not in waiting:
                    waiting.append(name)
        elif hits and not correction and any(_SPRAINED.match(w) for w in words):
            # Sim review r23 m3: "sol ayak bileğimi burktum" names where the complaint is (the items
            # the table fills for any complaint: ``pain_location``), never a pain's own items.
            settled = [h for h in hits if table.settled(h)]
            if settled:
                add(table.fills(_INJURY_SYMPTOM, settled, specs), start, end, False)
        elif hits and _site_only(words, said_sites, symptoms):
            targets = list(waiting) or ([*done] if correction else [])
            if reply and not _pain_named(words):
                targets = [n for n in targets if n != _PAIN_SYMPTOM]
            for name in targets:
                if place(name, hits, start, end, correction):
                    done.add(name)
                    if name in waiting:
                        waiting.remove(name)
        elif names:
            for name in names:
                if name not in done and name not in waiting:
                    waiting.append(name)
        generic.extend((name, start, end) for name in names)
    waiting = [w for w in waiting if w not in done]
    # What a symptom tells with no site ("ağrım var" → a pain now): only while no site is known for it;
    # a site said tells the rest (sim round 10, m8: "Şu anda ağrı var mı?" never once a site is known).
    for name, start, end in generic:
        if name not in done and name not in set(localised):
            add(table.generic_fills(name, specs), start, end, False)
    return SiteReading(
        tuple(facts.values()),
        tuple(waiting),
        tuple(dict.fromkeys(found)),
        tuple(dict.fromkeys(unsettled)),
    )


_NOT_WORDS_SITE = frozenset("degil degildi deyil".split())
#: Sim review r23 m3: a sprain or strain said of a site ("burktum", "burkuldu", "incittim"), and the
#: name it is placed under: no symptom of the body-site table, so only its ``symptoms: [any]`` items fill.
_SPRAINED = re.compile(r"^(?:burk(?:t|ul)|incit(?:t|i)|incin)\w*$")
_INJURY_SYMPTOM = "injury"
#: The body-site table's pain symptom (``body_sites_tr.yaml`` ``symptoms``).
_PAIN_SYMPTOM = "pain"


def site_unsupported(item_id: str, value: Any, text: str, sites: Any = None) -> bool:
    """A site item (``body_sites``: ``pain_location``, ``pain_sites``, "Baş ağrısı" …) read from words
    ``text`` (the fact's quote or clause) that place the complaint at no site giving ``value``, while
    they name another site or only a generic symptom word: "ağrım var" is never back pain, a headache
    or "Göğüs"; "karnım ağrıyor" is never "Bel". Words that name neither a site nor a symptom word
    ("merdiven çıkarken sıkışıyor"), items that name no site, and "unknown"/"no": False."""
    from .body_sites import load_body_sites

    table = sites if sites is not None else load_body_sites()
    if item_id not in table.site_items() or value in ("unknown", "no", None, [], "none"):
        return False
    wanted = table.item_sites(item_id, value)
    if not wanted:
        return False
    words = tokens(text)
    named = {table.fill_as.get(h.code, h.code) for h in table.sites_in(words) if table.settled(h)}
    unsure = {h.code for h in table.sites_in(words) if not table.settled(h)}
    if named & wanted:
        return False
    # An ambiguous word that may mean the wanted site ("Kalçamda ağrı var" for the signed "Kalça") stands.
    for h in table.sites_in(words):
        if not table.settled(h):
            readings = {h.code, *(x for o in table.asks.get(h.ask or "", ()) for x in o.sites)}
            if readings & wanted:
                return False
    if item_id == "pain_sites":
        # The story rules' own reading stands ("başım dönüyor ve ağrıyor": the head hurts too, R5-m12).
        values = set(value) if isinstance(value, list) else {value}
        if any(values & set(_sites(clause)) for _a, _b, clause in _clauses(text)):
            return False
    return bool(named or unsure or table.symptoms_in(words))


#: Sim review r26 N3: the clauses of a follow prompt's answer (commas, sentence marks, "ama", "ve").
_FOLLOW_CLAUSE = re.compile(r"[^.;!?,\n:]+")


def follow_answer_facts(
    text: str,
    covers: Sequence[ItemTerms],
    lexicon: Lexicons | None = None,
    filled: Sequence[ItemTerms] = (),
) -> list[tuple[str, Any, int, int]]:
    """Sim review r26 N3: what a story turn that answers an RB-22 follow prompt tells for the prompt's own
    ``covers`` items, read clause by clause by each item's own reply reader (``understand``): "orta
    şiddette" the verbal severity, "beş gibi" the 0-10 severity, "ameliyat olmadım" no operation,
    "hastalığım yok" no known illness. A clause answers one item: the one whose terms it names most, or the
    only one whose reader reads it ("sezaryen oldum"); a clause two items read alike and neither names
    ("yok") answers none. Never a number from a clause that tells a time ("bir aydır"), a premise denial, a
    question or "I don't know". ``(item, value, start, end)``: pending told facts for the end check (P2).

    Sim review r27 N10: a clause answers an item only when it names one of the item's words, or when the
    reading needs no word ("sezaryen oldum", "beş gibi"): never a bare yes or no word ("tiroidim var": the
    "var" is the thyroid's, never an operation). ``filled``: items another fill already read this turn;
    they still compete for a clause that names them, and such a clause answers no cover."""
    out: dict[str, tuple[str, Any, int, int]] = {}
    rivals = {t.item_id: t for t in filled}
    for m in _FOLLOW_CLAUSE.finditer(text):
        clause = m.group()
        words = [w for w in tokens(clause) if w != "?"]
        if not words or "?" in text[m.end() : m.end() + 1]:
            continue
        timed = parse_duration(clause) is not None
        readings: dict[str, Any] = {}
        for item in covers:
            if item.item_id in out or (timed and item.kind in ("scale", "number")):
                continue
            got = understand(item, clause, lexicon=lexicon)
            values = {c.value for c in got.candidates}
            if got.premise is not None or got.corrects_item is not None or len(values) != 1:
                continue
            value = next(iter(values))
            if value == "unknown" or (isinstance(value, str) and value.startswith("bilm")):
                continue
            readings[item.item_id] = value
        if not readings:
            continue
        terms = {**rivals, **{t.item_id: t for t in covers}}
        scores = {i: term_score(i, terms[i].labels, words) for i in {*readings, *rivals, *out}}
        best = max(scores.values())
        if best <= 0 and any(w in _YES_WORDS or w in _NO_WORDS for w in words):
            continue  # a bare "var"/"yok" said of something no cover names (N10)
        named = [i for i, score in scores.items() if score == best] if best > 0 else list(readings)
        if len(named) != 1 or named[0] not in readings:
            continue
        start = m.start() + len(clause) - len(clause.lstrip())
        end = m.start() + len(clause.rstrip())
        out[named[0]] = (named[0], readings[named[0]], start, end)
    return list(out.values())
