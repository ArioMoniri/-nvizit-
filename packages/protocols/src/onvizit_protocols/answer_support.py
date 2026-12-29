"""Does the patient's own text support a proposed answer? Deterministic, any of tr/en/ar/ru.

BLUF: an AI-proposed or keyword-matched value is shown to the patient only if the words they said
contain evidence for that exact value. A number must appear (digits or words), a choice must appear
(its option text or a listed synonym), a yes/no must mention the item and, for "no"/"unknown", a
negation or uncertainty. When in doubt the value is dropped: an unstated item is asked later.

``interpret_answer`` is the no-LLM fallback for free-text answers to one scripted question: it
returns candidate codes/values with the words that support them. Nothing here sets an answer; the
patient confirms, and triage runs only on confirmed codes.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from .normalise_tr import respell_folded
from .spoken import int_to_words_tr
from .spoken_i18n import int_to_words

__all__ = [
    "Candidate",
    "EXPLICIT_YES_LEAD",
    "ItemTerms",
    "Support",
    "TR_NEG_VERB",
    "asks_past_event",
    "fold",
    "interpret_answer",
    "item_terms",
    "keyword_fallback",
    "leads_with_yes",
    "lexicon_words",
    "count_follows",
    "cue_affirmed_verb",
    "cue_stands",
    "denial_of_another",
    "posture_codes",
    "posture_sides",
    "posture_time_spans",
    "supports",
    "time_window_question",
    "tr_negative_verb",
]

_TR_UPPER = str.maketrans({"I": "ı", "İ": "i"})
_FOLD = str.maketrans(
    {
        "ı": "i",
        "ё": "е",
        "أ": "ا",
        "إ": "ا",
        "آ": "ا",
        "ٱ": "ا",
        "ة": "ه",
        "ى": "ي",
        "ـ": None,
        "’": "'",
    }
)
_ARABIC_INDIC = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹", "01234567890123456789")
_TOKEN = re.compile(r"[^\W_]+", re.UNICODE)

# Short Turkish endings after a short word ("iki-dir", "gün-dür", "on-dan"), folded.
_SUFFIXES = frozenset(
    "dir dur tir tur den dan ten tan de da te ta ye ya e a i u yi yu si su ler lar im in um un m n "
    "imiz iniz umuz unuz imden indan imde inde umda unda imi ini umu unu ime ine uma una".split()
)
_DERIVED = frozenset("li lu lik luk siz suz si su i u".split())
_STOP = frozenset(
    (
        # tr
        "ve veya ya da de ile bir birkac daha cok once mi mu ne bu su icin gibi olan sonra kadar "
        "sizin siz hic her en icinde uzerinde "
        # en
        "the a an and or of in on at to for with your you do have has did is are was ago more than few "
        "several earlier before any some it my me i "
        # ru
        "и или в на с у вас вы не ещё еще раньше назад несколько чем более по к о от за "
        # ar
        "و او في من على عن مع قبل منذ بعض عده لديكم هل ان او ما"
    ).split()
)
#: A Turkish negative verb (folded): a stem, the negative -ma/-me (-mı/-mi/-mu before -yor), then a real
#: verb ending: past bayıl-ma-dım, progressive ağrı-mı-yor (spoken -mıyo, -mıyom; dialect -mıyı), aorist
#: ol-maz / iç-mez (first person kullan-mam, a stem of 3+ letters), reported iç-me-miş, future
#: ol-ma-yacak. Sim review r10 C1: "pamador" (a tomato, pa-ma-d-or), "kırmızı" (red), "temiz", "tamam",
#: "simit" end in no verb ending and are never a denial (dialect -mıyı(m): r15 C1 below). Shared by the
#: reply reader (``understand``) and the story reader (``narrative_fill._DENY``).
TR_NEG_VERB = re.compile(
    r"^(?:\w{2,}?(?:"
    r"m[ae]d[iu](?:m|n|k|n[iu]z|lar|ler)?"
    r"|m[iu]yo(?:r)?(?:[iu]?m|uz|z|s[iu]n|sunuz|n[iu]z|n|lar|du|dum|duk|di|dim|mus|mis)?"
    r"|m[ae]z(?:s[iu]n|s[iu]n[iu]z|lar|ler|d[iu]|d[iu]m|m[iu]s|sa|se)?"
    r"|m[ae]m[iu]s(?:t[iu]m?|t[iu]k|[iu]m|s[iu]n|lar|ler)?"
    r"|m[ae]y[ae]c[ae]k\w{0,4}"
    r"|m[ae]y[iu]z"
    # Sim review r18 M5: the Azerbaijani negative present with a person ending ("içmirem", "bilmirem",
    # "yazmıram"); never a bare "-mir" ("demir", "tamir" are nouns).
    r"|m[iu]r(?:[ae]m|[iu]k|s[ae]n|s[iu]n[iu]z)"
    r")|\w{3,}m[ae]m"
    # Sim review r15 C1: the dialect -mıyı(m) only after a verb-stem ending (a consonant, -la/-le,
    # -ste, or the stems de-/ye-): "olmuyi", "bilmiyim", "anlamiyim". A noun plus copula
    # ("hanımıyım", "adamıyım") ends the stem in a vowel and is never a denial.
    r"|(?:\w+[^aeiou\W\d]|\w*l[ae]|\w*ste|[dy]e)m[iu]y[iu]m?"
    r")(?:ki|ya)?$"
)


@lru_cache(maxsize=1)
def lexicon_words() -> frozenset[str]:
    """The folded one-word names and aliases of the signed allergen and medicine lexicons
    (``content/lexicon`` of this checkout): never a negation, whatever their shape (sim review r10 C1:
    "pamador"). Empty when the lexicons cannot be read (the verb endings alone then decide)."""
    try:
        from .medicines import load_lexicons

        lex = load_lexicons()
    except Exception:  # a missing or invalid lexicon leaves only the regex
        return frozenset()
    out: set[str] = set()
    for name in lex.medicines.names:
        if len(name.words) == 1:
            out.add(name.words[0])
    if lex.allergens is not None:
        for allergen in lex.allergens.allergens:
            out.update(w[0] for w in allergen.words if len(w) == 1)
    return frozenset(w for w in out if len(w) >= 4)


@lru_cache(maxsize=1)
def _lexicon_sound_keys() -> frozenset[str]:
    """Sim review r18 C1: the sound keys (``medicines.phonetic``) of the lexicon names that look like a
    negative verb, so a name as it is heard ("kumadin" for Coumadin: "-madı") is never a denial either."""
    try:
        from .medicines import phonetic
    except Exception:  # see ``lexicon_words``
        return frozenset()
    return frozenset(k for w in lexicon_words() if TR_NEG_VERB.match(k := phonetic(w)))


def tr_negative_verb(word: str) -> bool:
    """A folded word that is a Turkish negative verb (``TR_NEG_VERB``) and no lexicon name, as written
    or as it sounds (r18 C1: "kumadin")."""
    if not TR_NEG_VERB.match(word) or word in lexicon_words():
        return False
    keys = _lexicon_sound_keys()
    if not keys:
        return True
    from .medicines import phonetic

    return phonetic(word) not in keys


_NEGATION_WORDS = re.compile(
    r"^(yok|yoktur|mafi|mafis|degil|hayir|olmad\w*|olmuyor|hic|asla|no|not|never|none|nope|dont|didnt|doesnt|havent|hasnt|isnt|"
    r"нет|не|ни|никогда|لا|ليس|ليست|لم|لن|ما)$"
)


class _Negation:
    """A negation word or a Turkish negative verb (``tr_negative_verb``); ``match`` like a pattern."""

    @staticmethod
    def match(word: str) -> bool:
        return bool(_NEGATION_WORDS.match(word)) or tr_negative_verb(word)


_NEGATION = _Negation()
_UNCERTAIN = re.compile(
    r"^(bilmiyorum|bilmem|emin|sanmiyorum|galiba|belki|herhalde|sanirim|unsure|maybe|perhaps|"
    r"possibly|probably|знаю|наверное|может|возможно|ربما|اعرف|متاكد)$"
)
#: Sim review r11b C2: words that, said first, make the reply an explicit yes ("evet böyle hiç
#: olmamıştı"). Such a reply is never read as a "no" by any reader: at most it is left unread.
EXPLICIT_YES_LEAD = frozenset(
    "evet evt eet ewet eveet eveett aynen tabii tabi tabiki elbette yes yeah yep yup".split()
)


def leads_with_yes(words: Sequence[str]) -> bool:
    """Folded ``words`` start with an explicit yes word (``EXPLICIT_YES_LEAD``)."""
    return bool(words) and words[0] in EXPLICIT_YES_LEAD


_AFFIRM = re.compile(r"^(evet|var|oldu|oluyor|yes|yeah|yep|да|есть|бывает|نعم|اجل|بلى|يوجد)$")
# "ma fi" (Arabic "there is none", as Syrian patients write it): a negation said in two words.
_NEGATION_PAIRS = (("ma", "fi"),)
#: Affirmative Turkish verb endings, folded, standard and spoken/dialect ("sıkışıyor", "sıkışıyo",
#: "sıkışıyı", "uyuştu", "daralmış"). Shared with the reply reader (``understand``); a negative form
#: (``-mıyor``, ``-madı``) is checked before it.
TR_AFFIRM_VERB = re.compile(
    r"(?:[aeiu]yo(?:r)?(?:um|m|uz|z|sun|lar|du|dum|di|dim|mus)?|[iu]y[iu](?:m)?|"
    r"(?:d|t)[iu](?:m|k|n|niz|lar)?|m[iu]s(?:tim|tum|ti|tu)?)$"
)
#: Pack revision 21 (review of the build, N1): words a "yok" or "değil" after them does not own: with one
#: of these before it the no word still denies what was said before ("suyum geldi diye bir şey yok",
#: "suyum geldi falan yok", "geldi gibi değil", "geldi şimdi yok").
_DENIAL_GLUE = frozenset(
    "sey seyi bisey birsey durum oyle boyle falan filan gibi diye hic hicbir bir bi pek da de o bu su ya ki "
    "yani artik daha henuz simdi an suan bugun dun sonra once ama cok fazla".split()
)


def cue_affirmed_verb(words: Sequence[str], span: Iterable[int]) -> bool:
    """Is the cue at ``span`` said as an affirmed finite verb ("suyum *geldi*", "sularım *geliyo*", "kesem
    *patladı*")? Never a noun cue ("siyah dışkı") nor a cue that is a negated verb ("kıpırdamıyor")."""
    return any(TR_AFFIRM_VERB.search(words[k]) and not tr_negative_verb(words[k]) for k in span)


#: Pack revision 21 (review of the build, N1): "it is there" right after a noun cue ("kanama *var*",
#: "kanama *oldu*").
_THERE = frozenset("var vardi varmis oldu oluyor oluyo olmus olmustu".split())


def cue_stands(words: Sequence[str], span: Iterable[int]) -> bool:
    """Pack revision 21 (review of the build, N1, and the same check on the other two obstetric rows): is
    the cue at ``span`` said as a statement of its own, so that a no word after it can deny another
    word instead (:func:`denial_of_another`)? An affirmed verb ("suyum *geldi*"), a cue that is a negated
    verb, which is the finding itself ("bebeğim *kıpırdamıyor*"), or a noun cue with "var" / "oldu" right
    after it ("hamileyim kanama *var*")."""
    span = list(span)
    if not span:
        return False
    if cue_affirmed_verb(words, span) or any(tr_negative_verb(words[k]) for k in span):
        return True
    after = max(span) + 1
    return after < len(words) and words[after] in _THERE


def denial_of_another(words: Sequence[str], k: int, span: Iterable[int]) -> bool:
    """Pack revision 21 (review of the build, N1): does the no word or negated verb at ``words[k]`` deny
    the word right before it and not the cue at ``span``? "suyum geldi *sancım yok*", "kesem patladı
    *ağrım yok*", "*kanamam yok* suyum geldi": the waters broke and there is no contraction yet. Only
    when that word is no word of the cue, no verb, no number and none of the words a denial reaches back
    over (``_DENIAL_GLUE``: "suyum geldi diye bir şey yok" still denies the leak). The caller checks that
    the cue is an affirmed verb (:func:`cue_affirmed_verb`)."""
    cue = set(span)
    if k < 1 or k in cue or (k - 1) in cue:
        return False
    before = words[k - 1]
    if len(before) < 3 or before in _DENIAL_GLUE or not before.isalpha():
        return False
    # A finite verb before it is no such word ("geldi sandım yok"); "kanamam" (the noun) is.
    return not TR_AFFIRM_VERB.search(before)


# Words that open a contrast after a "no": "yok, sadece merdivende sıkışıyor" (sim-review r3, C4).
CONTRAST_WORDS = frozenset("sadece ama ancak yalniz yalnizca fakat lakin".split())

_WEEK = ("hafta", "week", "недел", "اسبوع", "اسابيع")
_MONTH = ("ay", "month", "месяц", "شهر", "اشهر")
_HALF = ("bucuk", "half", "половин", "نصف")
_YESTERDAY = ("dun", "yesterday", "вчера", "امس")

# Extra words that support an option beyond its own text, by item id and option code (all languages).
SYNONYMS: Mapping[str, Mapping[str, Sequence[str]]] = {
    "onset": {
        "today": (
            "bu sabah",
            "bu gece",
            "az once",
            "sabahtan beri",
            "this morning",
            "tonight",
            "сегодня",
            "утром",
            "اليوم",
            "هذا الصباح",
        ),
        # Pack revision 17 (sign-off item 10): "dün" is its own option.
        "yesterday": ("dun", "dunden", "yesterday", "вчера", "امس"),
        "few_days": ("ايام", "дня", "дней"),
        "weeks": ("hafta", "week", "недел", "اسبوع"),
        "months": ("month", "месяц", "شهر", "اشهر", "yil", "year", "год", "سنه"),
    },
}
# Pain words shared by the chest-pain character items (pack ``cp_character``, eval ``chest_pain_character``).
_PAIN = {
    "pressure": (
        "sikisma",
        "agirlik",
        "basi",
        "pressure",
        "tight",
        "heavy",
        "давит",
        "сжима",
        "тяжест",
        "ضغط",
        "ثقل",
    ),
    "stabbing": ("bicak", "saplan", "sharp", "stabbing", "колющ", "острая", "طعن", "وخز"),
    "burning": ("burning", "жжение", "жжет", "حرقه", "حرقان"),
}
SYNONYMS = {
    **SYNONYMS,
    "cp_character": _PAIN,
    "chest_pain_character": {"pressing": _PAIN["pressure"], **_PAIN},
}


def fold(text: str) -> str:
    """Case-, diacritic- and script-variant-insensitive form: "Başım ağrıyo" → "basim agriyo"."""
    text = unicodedata.normalize("NFKD", text.translate(_TR_UPPER).translate(_ARABIC_INDIC).lower())
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    return text.translate(_FOLD)


def _tokens(text: str) -> list[str]:
    out = []
    for tok in _TOKEN.findall(fold(text)):
        if len(tok) > 4 and tok.startswith("ال"):
            tok = tok[2:]
        out.append(respell_folded(tok))  # r11b M2: "kolestrol" reads as "kolesterol"
    return out


def _content(text: str) -> list[str]:
    return [t for t in _tokens(text) if t not in _STOP and (len(t) >= 2 or t.isdigit())]


def _token_match(term: str, word: str) -> bool:
    if term == word:
        return True
    if term.isdigit() or word.isdigit():
        return False
    if len(term) <= 3:
        return word.startswith(term) and word[len(term) :] in _SUFFIXES
    # Turkish softens a final k before a vowel ending (ayak → ayağım, folded "ayagim"): the same word.
    if term.endswith("k") and word.startswith(term[:-1] + "g") and word[len(term) :] in _SUFFIXES:
        return True
    if len(word) >= 5 and word[:4] == term[:4]:
        return True  # sim review r10 M9: never a 4-letter word ("yani" is not "Yanıcı")
    if len(word) >= 3 and term.startswith(word) and term[len(word) :] in _DERIVED:
        return True  # the root of the term: "kan" for "kanlı"
    # Turkish drops a vowel before a suffix (göğüs → göğsüm, omuz → omzum): same start, same consonants.
    skeleton = _consonants(term)
    if not (
        len(skeleton) >= 2
        and word[:1] == term[:1]
        and _consonants(word)[: min(3, len(skeleton))] == skeleton[:3]
    ):
        return False
    # Sim review r13 M4: the same consonants with other vowels are another word ("bilmiyorum" is not
    # "bele", "sadece" is not "side"): up to those consonants the word is the term itself or the term
    # with one vowel dropped or added ("gogsum" for "gogus", "daralayi" for "darligi").
    n = min(3, len(skeleton))
    head_w, head_t = _upto_consonants(word, n), _upto_consonants(term, n)
    return head_w == head_t or _one_vowel_off(head_t, head_w) or _one_vowel_off(head_w, head_t)


def _one_vowel_off(longer: str, shorter: str) -> bool:
    """``shorter`` is ``longer`` without one of its vowels ("gogus" → "gogs", "daral" → "darl")."""
    return any(
        longer[:k] + longer[k + 1 :] == shorter for k in range(len(longer)) if not _consonants(longer[k])
    )


def _upto_consonants(word: str, n: int) -> str:
    """``word`` up to and including its ``n``-th consonant."""
    seen = 0
    for k, ch in enumerate(word):
        if _consonants(ch):
            seen += 1
            if seen == n:
                return word[: k + 1]
    return word


def _consonants(word: str) -> str:
    return re.sub(r"[aeiouаеиоуыэюяاوي]", "", word)


def _has(term_tokens: Iterable[str], words: Sequence[str]) -> bool:
    """Every token of the term occurs in ``words``."""
    toks = list(term_tokens)
    return bool(toks) and all(any(_token_match(t, w) for w in words) for t in toks)


@dataclass(frozen=True)
class ItemTerms:
    """What the patient might say about one item, in every available language."""

    item_id: str
    kind: str
    labels: tuple[str, ...] = ()
    options: Mapping[str, tuple[str, ...]] = field(default_factory=dict)
    unit: str | None = None
    red_flag: bool = False
    min: float | None = None
    max: float | None = None
    #: The signed question text as asked (Turkish): "Şu anda ne kadar şiddetli?" asks about now.
    question: str = ""
    # The question asks about an event that may be over ("… oldu mu?", a red flag not asked about
    # "şu an"): "şimdi yok" / "geçti" does not answer it (``asks_past_event``).
    past_event: bool = False
    #: Red-flag mention cues (folded word stems, consecutive) of this item: the department decision
    #: table's ``alerts`` (``decision_model.alert_cues``). A clause that says one affirms the flag
    #: (sim review r5, R5-C1); empty when the caller has no table.
    cues: tuple[tuple[str, ...], ...] = ()
    #: Deny cues (pack revision 9, A2 and R7-1): words of the stable pattern that support a "no" the
    #: reader already found beside other content, and the flag's own findings that still make it
    #: abstain (``decision_model.deny_cues``); empty when the caller has no table.
    deny_cues: tuple[tuple[str, ...], ...] = ()
    deny_findings: tuple[tuple[str, ...], ...] = ()
    #: The story already told "yes" for this item, still pending (the question is put as a check of
    #: what was told). On a red flag the reply reader then takes a "no" only from an explicit no word,
    #: never from a negated verb alone (sim review r9, C1).
    told_yes: bool = False
    #: Sim review r23 M4: the value the story told for this item, when the question is put as a check of
    #: it ("Anlattığınıza göre: …: 56 kez. Doğru mu?"). A yes to a number item's check is that number.
    told_value: Any = None
    #: Sim review r23 C4: the story's own words say this item's alert cue (the department decision
    #: table's ``alerts``). A "no" that contradicts it is read only from a bare no word, checked.
    story_alert: bool = False
    #: Sim review r23 M5: the folded word of the relative a proxy story is written for ("dedem", "annem",
    #: ``understand.proxied_relative``); "" when the patient writes. That relative is the patient: their
    #: clause is never set aside as someone else's.
    proxy: str = ""
    #: Kit 3e (medical verification): a RED rule reads this item (the pre-eclampsia warning signs are no
    #: red flag, yet "yes" there makes the visit red). The reader's red-flag safety rules (litotes, "değil
    #: mi", "fark etmedim", a wish to die, the last-polarity guard) apply, and a "no" is never confident.
    red_rule: bool = False
    #: C-FLOW v1.0.1 (C-MED ruling (b), harm_to_others only): the ``not_after`` words of the item's alert
    #: rows (``decision_model.table_terms``). A table cue right after one tells nothing: the cue is set
    #: aside, never read as a denial («kendimi öldüreceğim» to the harm-to-others question).
    cue_not_after: tuple[str, ...] = ()


_PAST_QUESTION = re.compile(r"\b(?:oldu mu|yasadiniz mi)\b")
_NOW_QUESTION = re.compile(r"\b(?:su anda|su an|simdi)\b")


def asks_past_event(question_text: str | None, red_flag: bool = False) -> bool:
    """Does the question ask whether something happened, not only whether it is there now? Its text says
    "oldu mu" / "yaşadınız mı", or it is a red flag whose text does not ask about "şu an(da)"/"şimdi"."""
    text = fold(question_text or "")
    if _PAST_QUESTION.search(text):
        return True
    return red_flag and not _NOW_QUESTION.search(text)


# Sim review r16 C1: a question about a time window: "son günlerde/haftalarda/zamanlarda …", "geçen …", or
# a past-tense question put to the patient ("ateşlendiniz mi?", "hissettiniz mi?"; "oldu mu?" is
# ``_PAST_QUESTION``).
_WINDOW_QUESTION = re.compile(
    r"\b(?:son (?:gun|hafta|ay|yil|zaman)\w*|gecen \w+)|\b\w{2,}[dt][iu]n[iu]z m[iu]\b"
)


def time_window_question(question_text: str | None) -> bool:
    """Sim review r16 C1: does the yes/no question ask about a time window or a past event ("Son günlerde
    … hissettiniz mi?", "Ateşiniz var mı, ya da son günlerde ateşlendiniz mi?"), not only about now? A
    bare "yok"/"var" to it may be about now only ("… vardı şimdi yok")."""
    text = fold(question_text or "")
    return bool(_PAST_QUESTION.search(text) or _WINDOW_QUESTION.search(text))


@dataclass(frozen=True)
class Support:
    # The quote is the whole narrative: keep only with an explicit "Yani … doğru mu?" confirmation.
    confirm_explicitly: bool = False


@dataclass(frozen=True)
class Candidate:
    value: Any  # option code, list of codes, number, "yes"/"no"/"unknown" or free text
    quote: str
    confirm_explicitly: bool = False


_TOP = 200


def _numbers_in(words: Sequence[str], top: int = _TOP) -> list[tuple[int, int, int]]:
    """(start, end, n) for each number said; "otuz sekiz" is 38, not also 8."""
    found: list[tuple[int, int, int]] = []
    for n in range(0, top + 1):
        found += [(a, b, n) for a, b in _number_spans(n, words)]
    return sorted(f for f in found if not any(o != f and o[0] <= f[0] and f[1] <= o[1] for o in found))


def _number_forms(n: int) -> list[list[str]]:
    forms = [[str(n)]]
    words = [int_to_words_tr(n)]
    for lang in ("en", "ru", "ar"):
        words.append(int_to_words(n, lang))
    for w in words:
        toks = [t for t in _tokens(w.replace("-", " ")) if t not in {"and", "و"}]
        if toks:
            forms.append(toks)
    return forms


def _number_spans(n: int, words: Sequence[str]) -> list[tuple[int, int]]:
    spans = []
    for form in _number_forms(n):
        size = len(form)
        for i in range(len(words) - size + 1):
            pairs = zip(form, words[i : i + size], strict=True)
            if all(_num_token(f, w, j == size - 1) for j, (f, w) in enumerate(pairs)):
                spans.append((i, i + size))
    return spans


#: Pod round (kit 3c): the folded Turkish number words. Said with a suffix, only a number's own endings
#: count ("ikidir", "beşe", "üçer", "ikinci", "dörde"): never a word that holds one ("ona", "onu", "onlar",
#: "birden", "birisi", "ikisi", "dörtyol", "altında", "yedim", "ellerim", "oturunca", "kırıldı", "dokundu").
_TR_NUMBER_WORDS = frozenset(
    "sifir bir iki uc dort bes alti yedi sekiz dokuz on yirmi otuz kirk elli altmis yetmis seksen doksan "
    "yuz bin".split()
)
_TR_NUMBER_SUFFIXES = frozenset(
    "dir dur tir tur de da te ta den dan ten tan e a ye ya er ar ser sar inci unci nci uncu".split()
)
#: Pronoun and adverb forms that are a number word with an allowed ending: never a number.
_TR_NOT_NUMBERS = frozenset("ona onda ondan birde birden bire".split())


def _tr_number_word(form: str, word: str) -> bool:
    if word == form:
        return True
    if word in _TR_NOT_NUMBERS or not word.isascii():
        return False
    stems = (form, form[:-1] + "d") if form.endswith("t") else (form,)  # "dört" → "dörde", "dördüncü"
    return any(word.startswith(st) and word[len(st) :] in _TR_NUMBER_SUFFIXES for st in stems)


def _num_token(form: str, word: str, last: bool = True) -> bool:
    if not last:  # inside a compound ("on yedi"), words carry no suffix: "ondan yedi" is not 17
        return word == form
    if form.isdigit():
        return word == form or (word.startswith(form) and not word[len(form) :][:1].isdigit())
    if form in _TR_NUMBER_WORDS:
        return _tr_number_word(form, word)
    if len(form) <= 3:
        return _token_match(form, word)
    k = max(3, len(form) - 1)
    return word[:k] == form[:k]


def _supports_number(value: Any, kind: str, unit: str | None, words: Sequence[str]) -> bool:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    whole = int(value)
    found = _numbers_in(words)
    if kind == "scale":
        # Sim review r10 M11: "5 gündür ağrı var" counts days, never a score of 5; a number before a
        # unit or counting word ("3 kere", "2 yaşında", "5 üzerinden") is no score.
        found = [f for f in found if not count_follows(words, f[1])]
    said = {n for _, _, n in found}
    if kind == "scale":
        said = _scale_scores(said, words)
    if value != whole and kind != "number":
        return False
    if value != whole and whole in said and any(_has([h], words) for h in _HALF):
        return True
    if value == whole and (whole in said or (whole > _TOP and _number_spans(whole, words))):
        return True
    if kind == "number" and unit in {"day", "days", "gun"}:
        if value == 1 and any(_has([y], words) for y in _YESTERDAY):
            return True
        half = any(_has([h], words) for h in _HALF)
        for factor, unit_words in ((7, _WEEK), (30, _MONTH)):
            count = value / factor
            said_count = (count == int(count) and int(count) in said) or (
                count - 0.5 == int(count - 0.5) and int(count) in said and half
            )
            if said_count and any(_has([u], words) for u in unit_words):
                return True
    return False


# "seven out of ten", "ondan yedi", "7/10": the ten is the scale, not the score.
#: Folded word starts after a number that make it a count or a measure, never a scale score (r10 M11).
_COUNT_STEMS = (
    "gun",
    "hafta",
    "yil",
    "sene",
    "saat",
    "dakika",
    "saniye",
    "kere",
    "kez",
    "defa",
    "sefer",
    "tane",
    "yas",
    "kilo",
    "kg",
    "derece",
    "adet",
    "bardak",
    "uzerinden",
    "day",
    "week",
    "month",
    "year",
    "hour",
    "minute",
    "time",
    "дн",
    "недел",
    "месяц",
    "год",
    "лет",
    "час",
    "раз",
    "يوم",
    "ايام",
    "اسبوع",
    "شهر",
    "ساع",
)
#: Exact folded month words ("ay" starts "ayak", so never a prefix).
_COUNT_EXACT = frozenset("ay aydir aydan ayi aylik aylar aylardir".split())


def count_follows(words: Sequence[str], end: int) -> bool:
    """True when the word after a number (ending at ``end``) makes it a count or a measure."""
    if end >= len(words):
        return False
    nxt = words[end]
    return nxt in _COUNT_EXACT or nxt.startswith(_COUNT_STEMS)


_OUT_OF_TEN = re.compile(r"(\d+ 10$|^10 \d+|out of ten|ondan|on uzerinden|из десяти|من عشره)")


def _scale_scores(said: set[int], words: Sequence[str]) -> set[int]:
    if 10 in said and len(said) > 1 and _OUT_OF_TEN.search(" ".join(words)):
        return said - {10}
    return said


#: Pack revision 23 (sign-off item H7): items whose aliases of several words are said as a phrase only;
#: their words alone ("hastası" of "tansiyon hastası", "geçirdi" of "felç geçirdi", "kanaması" of "beyin
#: kanaması") never name the option ("babam şeker hastası", "kalp krizi geçirdi", "mide kanaması").
PHRASE_ALIAS_ITEMS = frozenset({"family_history"})


def _option_terms(item: ItemTerms, code: str) -> list[list[str]]:
    """Token lists that point at ``code``: the words of its texts not shared with sibling options,
    plus listed synonyms."""
    others: set[str] = set()
    for other, texts in item.options.items():
        if other != code:
            for t in texts:
                others.update(_content(t))
    # Sim review r20 C6: a word of the question itself ("artıyor" of "Ağrınız hangi durumlarda artıyor?")
    # says nothing about which option: never an option's own term.
    asked = set(_content(item.question))
    terms = []
    phrase_only = item.item_id in PHRASE_ALIAS_ITEMS
    for n, text in enumerate(item.options.get(code, ())):
        toks = _content(text)
        if phrase_only and n and len(toks) > 1:
            terms.append(toks)  # pack revision 23: a several-word alias is said as a phrase
            continue
        own = [t for t in toks if t not in others and t not in asked]
        # A generic symptom word ("ağrıyor" of "Zonklayarak ağrıyor") never points at one option alone:
        # "ağrım var" is not throbbing (live bug 2026-12-12, ``body_sites``).
        specific = [t for t in own if not _symptom_word(t)]
        own = specific or ([] if len(own) < len(toks) or len(toks) > 1 else own)
        terms += [[t] for t in own] if own else ([toks] if toks else [])
    terms += [_content(s) for s in SYNONYMS.get(item.item_id, {}).get(code, ())]
    return [t for t in terms if t]


#: Spoken fillers (sim review r10 M9): "yani", "işte", "şey", "falan", "hani" never name an option.
FILLER_WORDS = frozenset("yani iste sey seyi falan filan hani isde".split())


def _symptom_word(word: str) -> bool:
    from .body_sites import load_body_sites

    return bool(load_body_sites().symptoms_in([word]))


def _option_supported(item: ItemTerms, code: str, words: Sequence[str]) -> bool:
    words = [w for w in words if w not in FILLER_WORDS]
    if _other_denied(item, code, words):
        return False
    return any(_has(term, words) for term in _option_terms(item, code))


#: Sim review r20 (major): "tansiyonum var başka yok": "başka/diğer" with a no after it ends the list; it
#: never names the "Başka uzun süreli bir hastalık" option.
_OTHER_LEADS = frozenset({"baska", "diger"})
_OTHER_DENIED = frozenset({"yok", "yoktur", "degil", "olmaz", "hic"})


def _other_denied(item: ItemTerms, code: str, words: Sequence[str]) -> bool:
    texts = item.options.get(code, ())
    if not texts or not _OTHER_LEADS & set(_tokens(texts[0])):
        return False
    return any(
        w in _OTHER_LEADS and any(v in _OTHER_DENIED for v in words[k + 1 : k + 4])
        for k, w in enumerate(words)
    )


#: Sim review r20 C5: the side words, folded, and "both" said of a shared site ("iki bileğim").
SIDE_WORDS = {"sag": "sag", "sagda": "sag", "sagdaki": "sag", "sol": "sol", "solda": "sol", "soldaki": "sol"}
BOTH_WORDS = frozenset({"iki", "ikisi", "ikisinde", "ikisinin", "ikisininde", "her", "both"})


def mirror_codes(item: ItemTerms) -> dict[str, tuple[str, str]]:
    """Sim review r20 C5: ``{code: (side, mirror code)}`` for the options whose Turkish text differs from
    another option's only by the side word ("Sağ el ya da el bileği" / "Sol el ya da el bileği")."""
    if item.kind not in {"single_choice", "multi_choice"}:
        return {}
    keyed: dict[tuple[str, ...], dict[str, str]] = {}
    for code, texts in item.options.items():
        if not texts:
            continue
        toks = _tokens(texts[0])
        sides = [k for k, t in enumerate(toks) if t in ("sag", "sol")]
        if len(sides) != 1:
            continue
        rest = tuple("<side>" if k == sides[0] else t for k, t in enumerate(toks))
        keyed.setdefault(rest, {})[toks[sides[0]]] = code
    out: dict[str, tuple[str, str]] = {}
    for pair in keyed.values():
        if set(pair) == {"sag", "sol"}:
            out[pair["sag"]] = ("sag", pair["sol"])
            out[pair["sol"]] = ("sol", pair["sag"])
    return out


def side_filter(item: ItemTerms, codes: Sequence[str], words: Sequence[str]) -> list[str]:
    """Sim review r20 C5: ``codes`` read from ``words`` (folded), without the mirror option the patient's
    side words rule out. Each time the option's own words are said, the side word(s) right before them
    decide ("sağ dizim ve sol el bileğim": the left wrist; "sağ ve sol el bileği": both); with none
    before them, the one side said in the reply. A shared site read with no side word and no "both" word
    ("el bileğim") names neither mirror option (the patient chooses); "iki bileğim" names both."""
    mirrors = mirror_codes(item)
    if not mirrors or not any(c in mirrors for c in codes):
        return list(codes)
    said = {SIDE_WORDS[w] for w in words if w in SIDE_WORDS}
    both = any(w in BOTH_WORDS for w in words)
    out: list[str] = []
    for code in codes:
        if code not in mirrors:
            out.append(code)
            continue
        side, other = mirrors[code]
        near = _sides_before(item, code, words)
        if near:
            keep = side in near
        elif len(said) == 1:
            keep = side in said
        elif said:
            keep = True  # both sides said, neither tied to these words
        else:
            keep = both or other not in codes
        if keep:
            out.append(code)
    return out


_SIDE_JOIN = frozenset({"ve", "ile", "veya", "da", "de", "hem"})


def _sides_before(item: ItemTerms, code: str, words: Sequence[str]) -> set[str]:
    """The sides said right before each place the words of ``code``'s option text other than its side are
    said (``side_filter``): the nearest side word, with the sides joined to it ("sağ ve sol"). Empty when
    no side word comes before them."""
    own = [t for t in _content(item.options[code][0]) if t not in ("sag", "sol")]
    hit = [any(_token_match(t, w) for t in own) for w in words]
    out: set[str] = set()
    for k in range(len(words)):
        if not hit[k] or (k > 0 and hit[k - 1]):
            continue
        j = k - 1
        while j >= 0 and words[j] not in SIDE_WORDS:
            j -= 1
        while j >= 0 and (words[j] in SIDE_WORDS or words[j] in _SIDE_JOIN):
            if words[j] in SIDE_WORDS:
                out.add(SIDE_WORDS[words[j]])
            j -= 1
    return out


def _relevant(item: ItemTerms, words: Sequence[str]) -> bool:
    for label in item.labels:
        # Every word of the label: "karnım ağrıyor" is not about "Baş ağrısı".
        if _has([t for t in _content(label) if len(t) >= 3], words):
            return True
    # Site round 5 (2026-12-23): the item's own story cue words, every stem a word start ("göğsümde sıkışma
    # oluyor" says the chest pain although no word of "Göğüs ağrısı" is in it as written).
    from .item_vocab import RED_FLAG_CUES, cue_stems  # item_vocab reads this module

    entries = (*RED_FLAG_CUES.get(item.item_id, ()), *cue_stems(item.item_id))
    return any(all(any(w.startswith(stem) for w in words) for stem in entry) for entry in entries)


def _whole(quote: str, narrative: str | None) -> bool:
    return narrative is not None and _tokens(quote) == _tokens(narrative)


def supports(item: ItemTerms, value: Any, quote: str, narrative: str | None = None) -> Support | None:
    """``Support`` when the quote holds evidence for ``value``; ``None`` means drop the value."""
    words = _tokens(quote)
    if not words:
        return None
    if item.kind in {"number", "scale"}:
        return Support() if _supports_number(value, item.kind, item.unit, words) else None
    if item.kind == "single_choice":
        ok = isinstance(value, str) and value in item.options and _option_supported(item, value, words)
        return Support() if ok else None
    if item.kind == "multi_choice":
        codes = value if isinstance(value, list) else [c.strip() for c in str(value).split(",")]
        ok = bool(codes) and all(c in item.options and _option_supported(item, c, words) for c in codes)
        return Support() if ok else None
    if item.kind == "yes_no":
        return _supports_yes_no(item, value, words, _whole(quote, narrative))
    # free_text: a short summary of the patient's words; it must share a word with them (or be a
    # "none" answer to a negated quote).
    text = _content(str(value))
    if any(_has([t], words) for t in text if len(t) >= 2):
        return Support()
    if text and all(_NEGATION.match(t) for t in text) and any(_NEGATION.match(w) for w in words):
        return Support()
    return None


def _supports_yes_no(item: ItemTerms, value: Any, words: Sequence[str], whole: bool) -> Support | None:
    """Drop a whole-narrative quote that never mentions the item; anything short of
    topic + matching polarity + a focused quote is kept only for an explicit yes/no confirmation."""
    negated = bool(_negations(words))
    uncertain = any(_UNCERTAIN.match(w) for w in words)
    relevant = _relevant(item, words)
    if value not in {"yes", "no", "unknown"}:
        return None
    if whole and not relevant:
        return None
    polarity = {"yes": not negated and not uncertain, "no": negated and not uncertain, "unknown": uncertain}
    return Support(confirm_explicitly=whole or not relevant or not polarity[value])


def _quote_of(text: str, start: int, end: int) -> str:
    """Original words ``start``..``end`` (token indices) of ``text``."""
    spans = [m.span() for m in _TOKEN.finditer(text)]
    if not spans or start >= len(spans):
        return text.strip()
    return text[spans[start][0] : spans[min(end, len(spans)) - 1][1]]


# --------------------------------------------------------------------------- posture (sim review r14 M1)
# "Baş ağrınız duruşunuzla değişiyor mu?": lying is yat-/uzan- ("yatınca", "uzanınca", "yatarken"),
# standing is "ayağa kalk-", "dikil-", "ayakta". "sabah kalkınca", "uyanınca" and a bare "kalktığımda"
# say when, never a posture: they are no evidence for "Ayağa kalkınca artıyor" (sim review r14 M1:
# "yatinca daha kotu sanki, sabah kalkinca cok" was read as the standing option, the opposite).
_LIE_STEMS = ("yat", "uzan")
_NOT_LIE = ("yatak", "yatir", "yatis")  # "yatak" the bed ("yataktan kalkınca" is a time phrase)
_STAND_STEMS = ("dikil", "ayakta")
_TIME_LEAD = frozenset({"sabah", "sabahlari", "sabahleyin", "sabahtan", "uykudan", "yataktan"})
_GETTING_UP_WHEN = re.compile(r"^kalkt[iu]g(?:[iu]m|[iu]n|[iu]m[iu]z|[iu])?(?:da|nda)$")
_POSTURE_WORSE = re.compile(r"^(?:art(?!ik)|kotules|siddetlen|agirlas|fazlalas|beter)\w*$|^kotu\w*$")
_POSTURE_BETTER = re.compile(r"^(?:azal|rahatl|hafifl|duzel|iyiles|gec(?:iy|er|ti|ip|mis))\w*$|^iyi\w*$")
_MORE_AFTER_DAHA = ("cok", "fazla", "kotu", "siddetli")


def posture_time_spans(words: Sequence[str]) -> set[int]:
    """r14 M1: the indexes of the time phrases among folded ``words`` ("sabah kalkınca", "uykudan
    kalkınca", "uyanınca", a bare "kalktığımda"); "ayağa kalktığımda" stays a posture."""
    out: set[int] = set()
    for k, w in enumerate(words):
        prev = words[k - 1] if k > 0 else ""
        if w.startswith("uyan"):
            out.add(k)
            if prev in _TIME_LEAD:
                out.add(k - 1)
        elif w.startswith("kalk"):
            if prev in _TIME_LEAD:
                out.update((k - 1, k))
            elif prev != "ayaga" and _GETTING_UP_WHEN.match(w):
                out.add(k)
    return out


def posture_sides(words: Sequence[str]) -> set[str]:
    """r14 M1: the posture(s) one clause says is worse: "lie" ("yatınca artıyor", "ayağa kalkınca
    geçiyor"), "stand" ("dikilince artıyor", "uzanınca azalıyor"). Empty without a posture word, with
    no direction or both directions, or with the direction verb negated ("yatınca artmıyor"). The
    caller removes the time phrases first (``posture_time_spans``)."""
    lie = any(w.startswith(_LIE_STEMS) and not w.startswith(_NOT_LIE) for w in words)
    stand = any(w.startswith(_STAND_STEMS) or w.startswith("kalk") for w in words)
    if not (lie or stand):
        return set()
    moving = [w for w in words if _POSTURE_WORSE.match(w) or _POSTURE_BETTER.match(w)]
    if any(tr_negative_verb(w) for w in moving):
        return set()
    worse = any(_POSTURE_WORSE.match(w) for w in words) or (
        "daha" in words and any(w.startswith(_MORE_AFTER_DAHA) for w in words)
    )
    better = any(_POSTURE_BETTER.match(w) for w in words)
    if worse == better:
        return set()
    out: set[str] = set()
    if lie:
        out.add("lie" if worse else "stand")
    if stand:
        out.add("stand" if worse else "lie")
    return out


def posture_codes(item: ItemTerms) -> dict[str, str]:
    """r14 M1: {"lie": code, "stand": code} for a single choice whose options say which posture is
    worse (``ha_positional``: "Ayağa kalkınca artıyor, uzanınca azalıyor", "Uzanınca artıyor"), read
    from the option texts themselves; empty for every other item."""
    if item.kind != "single_choice":
        return {}
    out: dict[str, str] = {}
    for code, texts in item.options.items():
        for text in texts[:1]:
            sides: set[str] = set()
            for part in re.split(r"[,;]", fold(text)):
                sides |= posture_sides(_tokens(part))
            if len(sides) == 1:
                out.setdefault(next(iter(sides)), code)
    return out if len(out) == 2 else {}


def keyword_fallback(item: ItemTerms, text: str) -> list[Candidate]:
    """Sim review r16 C1: the keyword reader as the booth's last lane (the deterministic reader gave
    nothing and the model lane is cold or empty). Never for a red flag, and never for a yes/no question
    about a time window or a past event (``asks_past_event``, ``time_window_question``): there an empty
    deterministic reading is an abstention ("yorgun var ama kafa iyi" was a red "Evet"; "geçen hafta …
    vardı şimdi yok" to the fever question was "Hayır"), so the booth asks again."""
    if item.red_flag:
        return []
    if item.kind == "yes_no" and (item.past_event or time_window_question(item.question)):
        return []
    from . import dialogue  # local: dialogue reads with the reader's tokens

    if dialogue.side_question(text) is not None or dialogue.question_back(text) is not None:
        # Pod rounds 51-54 (kit 3c): «Önceki raporlarım nerede, sizin sistemde yok mu?» to the headache
        # duration question was the option "sürekli": a question put back is no answer of any kind.
        return []
    return interpret_answer(item, text)


def interpret_answer(item: ItemTerms, text: str) -> list[Candidate]:
    """No-LLM reading of a free-text answer to one question: candidates for the patient to confirm."""
    words = _tokens(text)
    if not words:
        return []
    explicit = item.red_flag
    if item.kind == "free_text":
        return [Candidate(text.strip(), text.strip(), explicit)]
    if item.kind in {"number", "scale"}:
        top = 10 if item.kind == "scale" else _TOP
        found = _numbers_in(words)
        if item.kind == "scale":  # r10 M11: "5 gündür" is no score
            found = [f for f in found if not count_follows(words, f[1])]
        own = _DURATION_UNIT.get((item.unit or "").lower())
        if own is not None:
            # r11b C1: "bi iki aydır" to a weeks item: a number bound to another unit word is not one
            # of the item's unit (the deterministic reader converts it).
            found = [f for f in found if _unit_after(words, f[1]) in (None, own)]
        allowed = {n for _, _, n in found}
        if item.kind == "scale":
            allowed = _scale_scores(allowed, words)
        out, seen = [], set()
        low, high = item.min, item.max
        for a, b, n in found:
            if n > top or n not in allowed:
                continue
            if (low is not None and n < low) or (high is not None and n > high):
                continue  # owner report 2026-12 (age 567): never a number outside the item's bounds
            if n not in seen:
                seen.add(n)
                out.append(Candidate(n, _quote_of(text, a, b), explicit))
        return out
    if item.kind in {"single_choice", "multi_choice"}:
        if posture_codes(item):
            # Sim review r14 M1: "sabah kalkınca" is a time, never "Ayağa kalkınca artıyor".
            when = posture_time_spans(words)
            words = [w for k, w in enumerate(words) if k not in when]
        codes = side_filter(
            item, [code for code in item.options if _option_supported(item, code, words)], words
        )
        return [Candidate(code, text.strip(), explicit) for code in codes]
    if item.kind == "yes_no":
        if any(_UNCERTAIN.match(w) for w in words):
            return [Candidate("unknown", text.strip(), True)]
        negations = _negations(words)
        if negations and leads_with_yes(words):
            return []  # r11b C2: "evet böyle hiç olmamıştı" is never a "no"
        if negations:
            if _affirmed_after_contrast(item, words, min(negations)):
                # "yok, sadece merdivende sıkışıyor": never a no; too loose a reader to say yes either
                return []
            return [Candidate("no", text.strip(), True)]
        # A yes needs a yes word, or the item named with an affirmative verb ("ateşim yükseliyor"): the
        # item's own word beside words it cannot read is no answer ("ateş mafi" was a yes, sim r3 C1).
        if any(_AFFIRM.match(w) for w in words) or (
            _relevant(item, words) and any(_affirm_verb(w) for w in words)
        ):
            return [Candidate("yes", text.strip(), True)]
    return []


_DURATION_UNIT = {"gun": "gun", "day": "gun", "days": "gun", "hafta": "hafta", "week": "hafta"}
#: C-SIM verify-5 finding 12: "lık/luk" with an ending ("26 haftalığım", "2 haftalığına", "10 günlüğüne")
#: is the unit word too; "26 haftalığım" to the last-period days question was read as 26 days.
_UNIT_WORD = re.compile(
    r"^(saat|gun|hafta|ay|yil|sene)"
    r"(?:dir|dur|tir|tur|dan|den|tan|ten|da|de|ta|te|li[kg]\w*|lu[kg]\w*|lar\w*|ler\w*)?$"
)


def _unit_after(words: Sequence[str], end: int) -> str | None:
    """The duration unit word right after a number ("iki aydır" → "ay"; "sene" is "yil"), else None."""
    m = _UNIT_WORD.match(words[end]) if end < len(words) else None
    return None if m is None else {"sene": "yil"}.get(m.group(1), m.group(1))


def _negations(words: Sequence[str]) -> list[int]:
    """Positions of negation words, the two-word "ma fi" included."""
    found = [k for k, w in enumerate(words) if _NEGATION.match(w)]
    for a, b in _NEGATION_PAIRS:
        found += [k for k in range(len(words) - 1) if words[k] == a and words[k + 1] == b]
    return sorted(found)


def _affirm_verb(word: str) -> bool:
    return (
        word.isascii() and len(word) >= 5 and not _NEGATION.match(word) and bool(TR_AFFIRM_VERB.search(word))
    )


def _affirmed_after_contrast(item: ItemTerms, words: Sequence[str], first_negation: int) -> bool:
    """After the first negation, a contrast word ("sadece", "ama", …) followed by words with no negation
    that affirm something: an affirmative verb, a yes word or the item itself."""
    for c in range(first_negation + 1, len(words)):
        if words[c] not in CONTRAST_WORDS:
            continue
        seg = list(words[c + 1 :])
        if seg and not _negations(seg):
            if any(_affirm_verb(w) or _AFFIRM.match(w) for w in seg) or _relevant(item, seg):
                return True
    return False


def _read_items(p: Any) -> set[str]:
    """Item ids a predicate reads."""
    out = {p.item} if getattr(p, "item", None) else set()
    for sub in [*(getattr(p, "all_", None) or []), *(getattr(p, "any_", None) or [])]:
        out |= _read_items(sub)
    if getattr(p, "not_", None) is not None:
        out |= _read_items(p.not_)
    return out


#: Decision 218 (verifier D1 of f0890c403): RED-rule inputs that do not make the answer reader stricter. The
#: exertional chest pain rules read the confirmed chest pain so that a «Hayır» to it rules them out, but the
#: chest-pain gate keeps the reading it had before decision 218 (episodic and contrast replies unchanged).
READER_NEUTRAL_INPUTS: dict[str, frozenset[str]] = {
    "r_cp_exertion_new": frozenset({"chest_pain_present"}),
    "r_cp_exertion_recent": frozenset({"chest_pain_present"}),
}


#: C-MED rulings (b) and P3 on decision 218 (2026-12-26): RED-rule inputs that are no red flag but are read
#: as carefully as one (``ItemTerms.red_flag``): a hedged «hayır galiba» or «evet galiba» is «Bilmiyorum»,
#: and their edits get the red flags' protection. The two exertional chest pain follow-ups.
CAREFUL_RED_INPUTS: frozenset[str] = frozenset({"cp_exertion_lt2wk", "cp_exertion_ongoing"})


def _rule_reads_for_reader(pack: Any, item_id: str) -> bool:
    """Whether a RED rule reads the item, for the answer reader (:data:`READER_NEUTRAL_INPUTS` left out)."""
    return any(
        item_id in _read_items(r.when) and item_id not in READER_NEUTRAL_INPUTS.get(r.id, frozenset())
        for r in getattr(pack, "red_rules", None) or ()
    )


def guards_red_flag(pack: Any, item_id: str) -> bool:
    """Pack revision 10 (F1): an item a RED rule reads whose "yes" opens a red-flag question
    (``cp_breathless`` opens ``cp_breathless_rest``). A misread "no" would close that red-flag path, so
    its answer is read as carefully as a red flag's (mixed or episodic replies abstain)."""
    if not _rule_reads_for_reader(pack, item_id):
        return False
    for trigger in getattr(pack, "triggers", None) or ():
        if item_id not in _read_items(trigger.when):
            continue
        modules = set(trigger.activate_modules or ())
        opened = set(trigger.activate_items or ()) | {
            i for i, it in pack.items.items() if getattr(it, "module", None) in modules
        }
        if any(getattr(pack.items.get(i), "red_flag", False) for i in opened):
            return True
    return False


def item_terms(pack: Any, item_id: str, localized: Iterable[Any] = ()) -> ItemTerms:
    """``ItemTerms`` of a compiled pack item with its labels/options in every ``LocalizedPack``."""
    item = pack.items[item_id]
    careful = (
        bool(getattr(item, "red_flag", False))
        or guards_red_flag(pack, item_id)
        or item_id in CAREFUL_RED_INPUTS
    )
    red_rule = _rule_reads_for_reader(pack, item_id)
    labels = [item.label_tr]
    # C3 (pack revision 9): option aliases read like the option text; never shown or spoken.
    options: dict[str, list[str]] = {o.code: [o.text_tr, *(o.aliases_tr or ())] for o in item.options or ()}
    for loc in localized:
        if item_id in loc.labels:
            labels.append(loc.labels[item_id])
        for code, text in (loc.options.get(item_id) or {}).items():
            options.setdefault(code, []).append(text)
    unit = item.unit.code if getattr(item, "unit", None) else None
    return ItemTerms(
        item_id=item_id,
        kind=item.kind,
        labels=tuple(dict.fromkeys(labels)),
        options={k: tuple(dict.fromkeys(v)) for k, v in options.items()},
        unit=unit,
        red_flag=careful,
        red_rule=red_rule,
        min=getattr(item, "min", None),
        max=getattr(item, "max", None),
        question=str(getattr(item, "text_tr", "") or ""),
        past_event=asks_past_event(getattr(item, "text_tr", None), careful),
    )
