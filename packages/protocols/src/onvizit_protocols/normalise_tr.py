"""Deterministic Turkish normalisation of patient free text, for display and read-back only.

BLUF: ``normalise_tr("basim catliyo")`` → ``"başım çatlıyor"``. Patients type Turkish without Turkish
letters and in spoken forms; the booth shows, reads aloud (TTS) and summarises the normalised form,
while the verbatim text stays the evidence (the quote). No model, no GPU, no third-party dependency.

Two conservative steps per word; when a rule is not sure, the word is left as typed:

1. **Spoken → written forms** (clear cases only): the progressive "-iyo/-ıyo/-uyo/-üyo" (+ person)
   → "-iyor…" ("agriyo" → "agriyor", "alamiyom" → "alamiyorum"); the colloquial future of common verbs
   ("gelcem" → "geleceğim", "gelcek" → "gelecek"); fixed words ("bi" → "bir", "napıyım" → "ne
   yapayım", "nolur" → "ne olur", "yokmu" → "yok mu", "bişey" → "bir şey").
2. **Deasciification** (restore ç ğ ı ö ş ü) of a word typed without Turkish letters, from a lexicon:
   the words of the repository's signed Turkish text (``normalise_tr_lexicon.txt``, built from
   content/packs, content/phrases and content/interview by ``build_lexicon``) plus the curated medical
   and everyday words below. A word is restored when, in ASCII-folded form, it is a known word, or a
   known stem plus a chain of Turkish suffixes (the suffix vowels follow vowel harmony; final k/ç/p
   soften before a vowel: "cocugum" → "çocuğum"). A folded form that maps to two different words
   ("su" water / "şu", "kasim" Kasım / kasım / kaşım) is left unchanged, and so is a word whose typed
   suffix vowels break rounding harmony with the stem ("nefesum", "dedum": Karadeniz "-um", not
   "nefesüm"); the common Karadeniz forms are mapped in step 1 instead ("dedum" → "dedim").

Never changed: digits, words glued to a digit or after an apostrophe ("3'ten", "Ankara'dan"),
negations (no rule removes or adds "-ma/-me", "değil", "yok"), English sentences (two or more
common English words), and words already typed with Turkish letters (only step 1 applies to them).
The approach is our own (no code or word list copied from another project); the lexicon is the
repository's own signed text.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Iterator
from functools import cache
from pathlib import Path
from typing import Any

__all__ = [
    "build_lexicon",
    "collapse_repeats",
    "cue_forms",
    "dedupe_fragments",
    "fragment_key",
    "normalise_tr",
    "progressive_stem",
    "respell_folded",
    "stem_said",
    "FIRST_PERSON_VERB",
    "compound_stem",
]

#: Pack revision 20 (review of the build): what follows a negated verb stem ("oynami", "hareket etmi", "ise
#: yarami") in the affirmative "-mış" past: "oynamış", "etmişti", "yaramışlar". Never the possessive of a
#: noun that only ends like one ("lösemisi", "aritmisi"). Pack revision 21 (N2): the same after a stem in
#: "mu" ("olmu", "gormu": "olmuş", "görmüştüm").
_MIS_PAST = re.compile(r"^s(?:$|[tlsky]|[iu][mnz]$)")
#: Review of revision 22 (SC2): what follows "az" in a denied or past-perfect "azalmak".
_AZAL_NOT = re.compile(r"al(?:ma|mi[yi]|maz|misti|diydi)")

#: Pack revision 21 (N4): a first-person verb ending (folded): "kıpırdamıyorum", "kıpırdamadım", "hareket
#: etmiyom", "oynamıyoruz", "kıpırdamadık". Never a third person ("kıpırdamıyor", "oynamaz", "etmedi").
FIRST_PERSON_VERB = re.compile(r"(?:[iu]m|om|[iu]z|d[iu]k)$")


def stem_said(word: str, stem: str) -> bool:
    """Does the folded ``word`` say the cue ``stem``? A word start, as every cue is matched. Pack revision
    20 (review of the build): a stem that ends in the negative "mi" ("oynami", "etmi", "yarami": signed
    for "oynamıyor", "etmiyor", "yaramıyor") is not said by the affirmative past that only looks like it
    ("oynamış", "hareket etmişti", "işe yaramıştı"). Pack revision 21 (N2): nor a stem in the negative
    "mu" ("olmu", "gormu": signed for "olmuyor", "görmüyorum") by "olmuştu", "görmüştüm"."""
    if not word.startswith(stem):
        return False
    if stem == "az" and _AZAL_NOT.match(word[2:]):
        # Review of revision 22 (SC2): "az" ("idrarım az") is not said by the decrease denied or in the past
        # perfect: "azalmadı", "azalmıyor", "azalmamış", "azalmıştı", "azaldıydı".
        return False
    if stem.endswith("azaldi") and word[len(stem) :].startswith("ydi"):
        return False  # review of revision 22 (SC2): "azaldıydı" is the past perfect
    if len(stem) >= 6 and stem.endswith(("meye", "maya")) and word != stem:
        # Pack revision 21 (review of the build, N1): a stem that is the infinitive in the dative ("gelmeye":
        # signed for "suyum gelmeye başladı") is a whole word. What goes on after it is a negative that only
        # starts alike: "gelmeyecek", "gelmeyebilir", "gelmeyen".
        return False
    return not (len(stem) >= 4 and stem.endswith(("mi", "mu")) and _MIS_PAST.match(word[len(stem) :]))


def compound_stem(word: str) -> str:
    """Pack revision 21 (review of the build, N2): the folded ``word`` without the compound ending of a
    signed deny phrase's last word ("burun spreyi" → "sprey"), so the phrase is read in the forms a patient
    says it: "burun sprey", "burun spreyleri", "burun spreyim". A word start like every cue; short words
    and words with no such ending are returned as they are."""
    return word[:-1] if len(word) >= 5 and word[-1] in "iu" and word[-2] not in "aeiou" else word


LEXICON_FILE = Path(__file__).with_name("normalise_tr_lexicon.txt")

_TR_LETTERS = frozenset("çğıöşüÇĞİÖŞÜâîûÂÎÛ")
_ASCII = str.maketrans("çğıöşüâîû", "cgiosuaiu")
_LOWER_TR = str.maketrans({"I": "ı", "İ": "i"})
_UPPER_TR = str.maketrans({"i": "İ", "ı": "I"})
_VOWELS = frozenset("aeıioöuüâîû")
_FRONT = frozenset("eiöüî")
_WORD = re.compile(r"[^\W\d_]+")


# A letter typed three or more times in a row (sim review r8, F4: "evettt", "yokkk", "hayırrr"). Turkish
# writes no letter three times, so the run is a stretch: at the end of a word one letter is kept ("yokkk"
# → "yok"), inside a word two ("saaat" → "saat", "dikkkat" → "dikkat", "hiii" → "hii", the yes sound).
_STRETCH = re.compile(r"([^\W\d_])\1{2,}", re.IGNORECASE)


def collapse_repeats(text: str) -> str:
    """``text`` with every run of three or more identical letters shortened (``_STRETCH``); digits,
    punctuation and every other word kept as they are."""

    def short(m: re.Match[str]) -> str:
        end = m.end() >= len(text) or not (text[m.end()].isalpha())
        return m.group(1) if end and m.group(1).lower() not in _VOWELS else m.group(1) * 2

    return _STRETCH.sub(short, text)


# Common misspellings of a medical word (folded stem → folded standard stem, sim review r11b M2:
# "kolestrol" was lost everywhere). Applied to the folded word, its suffixes kept ("kolestrolum" →
# "kolesterolum"), by every reader that tokenises (``understand.tokens``, the keyword reader) and by
# ``normalise_tr`` for display. "kölesterol" folds to the standard stem already.
_MISSPELT_STEMS = {
    "kolestrol": "kolesterol",
    "kolestirol": "kolesterol",
    "kolestorol": "kolesterol",
    "kollesterol": "kolesterol",
    "kolesterool": "kolesterol",
}
_STANDARD_STEMS = frozenset(_MISSPELT_STEMS.values())


def respell_folded(word: str) -> str:
    """``word`` (folded, ASCII) with a misspelt stem (``_MISSPELT_STEMS``) replaced, else unchanged."""
    for wrong, right in _MISSPELT_STEMS.items():
        rest = word[len(wrong) :]
        if word.startswith(wrong) and (not rest or rest.isalpha()):
            return right + rest
    return word


def _respelt(word: str) -> str | None:
    """The standard form of a lower-cased word with a misspelt stem ("kolestrolum", "kölesterol"), or
    None: the misspelling (``respell_folded``), or a standard stem typed with a wrong Turkish letter."""
    key = word.translate(_ASCII)
    fixed = respell_folded(key)
    if fixed == key and not any(key.startswith(st) and not word.startswith(st) for st in _STANDARD_STEMS):
        return None
    return _deascii(fixed) or fixed


def _lower(word: str) -> str:
    """Lower case; Turkish İ/I only for a word typed with Turkish letters (ASCII "BASIM" is "basim")."""
    return word.translate(_LOWER_TR).lower() if _TR_LETTERS & set(word) else word.lower()


def _key(word: str) -> str:
    return _lower(word).translate(_ASCII)


def _upper(word: str) -> str:
    return word.translate(_UPPER_TR).upper()


# --------------------------------------------------------------------------- curated words

# Medical and everyday words in standard spelling (nouns, adjectives, adverbs, number words).
_WORDS = """
ağrı ağrısı ağrım ağrıları ağrıkesici ateş ateşi öksürük boğaz göğüs karın ağız sırt böbrek göz diş
çene yüz kafa ense omuz kol dirsek bilek el parmak kalça diz bacak ayak topuk tırnak cilt deri kaşıntı
döküntü kızarıklık şişlik yara sivilce iltihap kanama kan idrar çiş dışkı ishal kabız kabızlık kusma
bulantı mide bağırsak hazımsızlık şişkinlik yanma sancı kramp baş başım başı dönme dönmesi bayılma
halsizlik halsiz yorgunluk yorgun uyku uykusuzluk balgam nefes hırıltı hapşırık nezle grip soğuk sıcak
üşüme titreme terleme çarpıntı kalp tansiyon şeker hamile gebelik adet regl kilo iştah iştahsızlık
ilaç hap şurup iğne aşı doktor hastane acil ameliyat kaza düşme darbe çarpma kırık çıkık burkulma yanık
kesik ısırık alerji görme bulanık işitme çınlama uyuşma karıncalanma güçsüzlük felç konuşma yutma
unutkanlık sinir stres üzüntü endişe kaygı korku panik sıkıntı kulak burun boyun alın dil göbek kasık
gün dün bugün yarın önce sonra sabah akşam öğle öğlen gece hafta ay yıl saat dakika şimdi hâlâ hep
sürekli bazen sık çok az biraz hiç daha şiddetli hafif kötü iyi güzel büyük küçük sağ sol üst alt ön
arka iç orta şöyle böyle öyle için çünkü ama değil yok var ağır kuru ıslak yüksek düşük kırmızı mor sarı
siyah beyaz çocuk kız eş anne baba kardeş bebek yaşlı oğul yardım geçen gelecek üç dört beş altı yedi
sekiz dokuz kırk altmış yüz bin yarım buçuk birkaç uç kaş birşey hiçbir her şey bir iki tuvalet su
tır yokuş artık küpe
""".split()

#: The folded forms of the curated words (sim review r21 C13: a stem the booth knows as a noun).
_CURATED_KEYS = frozenset(w.translate(_ASCII) for w in _WORDS)

# ASCII words that are valid Turkish as typed: they compete with a restored form and keep a folded
# form ambiguous ("kas" muscle vs "kaş" eyebrow, "on" ten vs "ön", "don" freeze vs "dön").
_ASCII_WORDS = """
kas don olu olum olur on kil us un kus kustum kusmak kusma tutuldu burkuldu bu da de ve ki ne
halsiz migren kolu kolum test testi merdiven donuyor dondu donmus donma donmak
""".split()

# Folded forms with one clear everyday reading, preferred over a rarer competitor.
_PREFER = {"dis": "diş", "bas": "baş", "basim": "başım", "basi": "başı", "sac": "saç", "is": "iş"}

# Stems that occur only with a vowel-initial suffix ("göğs-üm", "karn-ım", "oğl-um").
_DROPPED = "göğs ağz burn karn boyn aln oğl beyn akl".split()

# Verb roots (standard spelling). A root ending in a/e also has its form before "-iyor" ("çatl-ıyor").
_VERBS = """
ağrı çatla bulan sızla zonkla yan şiş kaşın sık sıkış kus öksür titre üşü terle bayıl uyuş karıncalan
ak kana sancı düş ısın ateşlen yorul acı bat zorlan uyu iç gid gel ol al ver gör yap yat kalk otur bak
çık gir sor söyle de di ed et kızar morar geç kırıl burkul çarp tıkan aksır hapşır sarar çek dinlen
yürü koş konuş duy unut hatırla uyan dur başla kes sür yüksel yutkun yut kullan kaşı kaldır dökül
seğir karış çınla kuru ağırlaş daral yayıl vur
kal
""".split()  # "kal" (sim review r14 m3): the Karadeniz "kaliyi" → "kalıyor"

# Front-harmony exceptions (suffixes take e/i/ü): "ishal-im", "saat-i", "kalb-im".
_FRONT_STEMS = frozenset(
    "saat kalp kalb hal alkol kontrol gol rol kabul usul meşgul hayal ihmal ihtimal normal dikkat harf "
    "ishal petrol protokol sembol hakikat idrak kanaat".split()
)

# --------------------------------------------------------------------------- suffixes, folded

_NOMINAL = frozenset(
    """
    m im um n in un i u si su yi yu ni nu e a ye ya ne na de da te ta den dan ten tan nde nda nden ndan
    nin nun le la yle yla ki ler lar leri lari miz imiz umuz niz iniz unuz li lu lik luk siz suz
    dir dur tir tur yim yum sin sun yiz yuz iz uz siniz sunuz di du ydi ydu mis mus ymis ymus ken yken
    se sa yse ysa k
    """.split()
)
_VERBAL = frozenset(
    """
    iyor uyor yor di du ti tu dim dum tim tum din dun tin tun dik duk tik tuk mis mus ma me mi mu
    acak ecek yacak yecek acag eceg yacag yeceg ama eme yama yeme ir ur er ar r mak mek an en yan yen
    abil ebil yabil yebil len lan ya ye a e
    """.split()
)
_SUFFIXES = _NOMINAL | _VERBAL
_MAX_SUFFIX = max(len(s) for s in _SUFFIXES)


_VERBALISERS = frozenset({"len", "lan"})
# After a noun: case, possession, plural, copula, and "-len/-lan" which makes a verb ("ateş-len-di").
_NOUN_CHAIN = _NOMINAL | _VERBALISERS


# Sim review r12 (minor): suffix orders Turkish never has, which turned a readable word into another
# ("bastiri" → "baş-tır-ı", "suramda" → "sür-a-m-da"). The copula "-dır" ends a word (a plural at most
# after it), and a person "-m" after the optative "-a/-e" ends it too.
_COPULA = frozenset({"dir", "dur", "tir", "tur"})
_OPTATIVE = frozenset({"a", "e", "ya", "ye"})
_AFTER_COPULA = frozenset({"lar", "ler"})


def _parses(rest: str, first: frozenset[str], then: frozenset[str], depth: int = 0, prev: str = "") -> bool:
    """Whether ``rest`` splits into known suffixes: the first from ``first``, the others from ``then``
    (any suffix once a verbaliser was seen); never an order of ``_COPULA`` / ``_OPTATIVE`` Turkish
    does not have."""
    if not rest:
        return True
    if depth >= 7 or (prev in _COPULA and rest not in _AFTER_COPULA):
        return False
    for n in range(min(_MAX_SUFFIX, len(rest)), 0, -1):
        part = rest[:n]
        if part in first:
            if part == "m" and prev in _OPTATIVE and rest[n:]:
                continue
            following = _SUFFIXES if part in _VERBALISERS else then
            if _parses(rest[n:], following, following, depth + 1, part):
                return True
    return False


def _harmonise(stem: str, rest: str) -> str:
    """The suffix letters after ``stem``: high vowels by frontness, "g" before a vowel is "ğ"."""
    front = stem in _FRONT_STEMS or any(stem.endswith(s) and len(s) >= 4 for s in _FRONT_STEMS)
    if not front:
        last = next((c for c in reversed(stem) if c in _VOWELS), "a")
        front = last in _FRONT
    out = []
    for i, c in enumerate(rest):
        if c == "i" and rest[max(0, i - 2) : i + 2] in {"abil", "ebil"}:
            # Sim review r18 m8: the ability suffix "-(y)abil-/-(y)ebil-" keeps its "i" and makes what
            # follows front ("yut-abil-iyorum", "ol-abil-ir"; never "yutabılıyorum").
            out.append("i")
            front = True
        elif c == "i":
            out.append("i" if front else "ı")
        elif c == "u":
            out.append("ü" if front else "u")
        elif c in "aeo":
            out.append(c)
            front = c == "e"
        elif c == "g" and 0 < i < len(rest) - 1 and rest[i - 1] in _VOWELS and rest[i + 1] in _VOWELS:
            out.append("ğ")
        else:
            out.append(c)
    # The evidential "-mış/-miş/-muş/-müş" ("şiş-miş", "düş-müş-tü").
    return _EVIDENTIAL.sub(r"m\1ş", "".join(out))


def _rounding_ok(stem: str, rest: str) -> bool:
    """Whether the typed high vowels of ``rest`` follow rounding harmony. Typing without Turkish
    letters keeps rounding (ı/i are typed "i", u/ü "u"), so "nefes-um", "ded-um", "bayıl-ma-dum" are
    dialect (Karadeniz "-um"), not "nefesüm": such a word is left as typed (sim review r2 m3). The "o"
    of "-yor" is fixed and the high vowel after it is rounded ("-yorum")."""
    last = next((c for c in reversed(stem.translate(_ASCII)) if c in "aeiou"), "a")
    for i, c in enumerate(rest):
        if c in "iu":
            if (c == "u") != (last in "ou"):
                return False
            last = c
        elif c in "ae":
            last = c
        elif c == "o" and rest[max(0, i - 1) : i + 2] == "yor":
            last = "o"
    return True


_EVIDENTIAL = re.compile(r"m([ıiuü])s(?=$|[ıiuüt])")


def _syllables(word: str) -> int:
    return sum(c in _VOWELS for c in word)


def _softened(word: str) -> str | None:
    """ "çocuk" → "çocuğ", "renk" → "reng", "kalp" → "kalb" (polysyllables, and kalp)."""
    if _syllables(word) < 2 and word != "kalp":
        return None
    if word.endswith("nk"):
        return word[:-1] + "g"
    soft = {"k": "ğ", "p": "b"}.get(word[-1:])  # ç → c keeps the folded form: see _stem_parse
    return word[:-1] + soft if soft else None


# --------------------------------------------------------------------------- lexicon


def _strings(obj: Any) -> Iterator[str]:
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _strings(v)
    elif isinstance(obj, list):
        for v in obj:
            yield from _strings(v)


def build_lexicon(root: Path) -> list[str]:
    """Words of the signed Turkish text under ``root`` (content/packs, content/phrases/ui_phrases_tr,
    content/interview): every word of a string that contains a Turkish letter, lower-cased, sorted."""
    import yaml

    files = [
        *sorted((root / "content" / "packs").glob("*.yaml")),
        root / "content" / "phrases" / "ui_phrases_tr.yaml",
        *sorted((root / "content" / "interview").glob("*.yaml")),
    ]
    words: set[str] = set()
    for path in files:
        if not path.is_file():
            continue
        for text in _strings(yaml.safe_load(path.read_text(encoding="utf-8"))):
            if _TR_LETTERS & set(text):
                words.update(w.translate(_LOWER_TR).lower() for w in _WORD.findall(text))
    return sorted(words)


@cache
def _tables() -> tuple[
    dict[str, frozenset[str]], dict[str, frozenset[str]], dict[str, frozenset[str]], frozenset[str]
]:
    """(full words, nominal stems, verb stems, stems used only before a vowel): folded form → standard
    spellings."""
    vowel_only: set[str] = set(_DROPPED)
    lexicon = LEXICON_FILE.read_text(encoding="utf-8").split() if LEXICON_FILE.is_file() else []
    full: dict[str, set[str]] = {}
    for w in [*lexicon, *_WORDS, *_ASCII_WORDS]:
        full.setdefault(w.translate(_ASCII), set()).add(w)
    stems: dict[str, set[str]] = {}
    for key, forms in full.items():
        if len(key) < 3:
            continue
        for w in forms:
            stems.setdefault(key, set()).add(w)
            soft = _softened(w)
            if soft:
                stems.setdefault(soft.translate(_ASCII), set()).add(soft)
                vowel_only.add(soft)
    for w in _DROPPED:
        stems.setdefault(w.translate(_ASCII), set()).add(w)
    for key, w in _PREFER.items():
        full[key] = stems[key] = {w}
    verbs: dict[str, set[str]] = {}
    for v in _VERBS:
        verbs.setdefault(v.translate(_ASCII), set()).add(v)
        if len(v) >= 3 and v[-1] in "ae":
            verbs.setdefault(v[:-1].translate(_ASCII), set()).add(v[:-1])
            vowel_only.add(v[:-1])

    def frozen(d: dict[str, set[str]]) -> dict[str, frozenset[str]]:
        return {k: frozenset(v) for k, v in d.items()}

    return frozen(full), frozen(stems), frozen(verbs), frozenset(vowel_only)


# --------------------------------------------------------------------------- spoken forms

_FIXED = {
    "bi": "bir",
    "bisey": "bir şey",
    "bişey": "bir şey",
    "bisi": "bir şey",
    "bişi": "bir şey",
    "birsey": "bir şey",
    "birşey": "bir şey",
    "hersey": "her şey",
    "herşey": "her şey",
    "hicbisey": "hiçbir şey",
    "hiçbişey": "hiçbir şey",
    "hicbirsey": "hiçbir şey",
    "hiçbirşey": "hiçbir şey",
    "bide": "bir de",
    "bikac": "birkaç",
    "bikaç": "birkaç",
    "napiyim": "ne yapayım",
    "napıyım": "ne yapayım",
    "napim": "ne yapayım",
    "napıym": "ne yapayım",
    "napcam": "ne yapacağım",
    "napıcam": "ne yapacağım",
    "napicam": "ne yapacağım",
    "napiyon": "ne yapıyorsun",
    "napıyon": "ne yapıyorsun",
    "napiyosun": "ne yapıyorsun",
    "napıyosun": "ne yapıyorsun",
    "nolur": "ne olur",
    "noldu": "ne oldu",
    "nolcak": "ne olacak",
    "nolucak": "ne olacak",
    "yokmu": "yok mu",
    "varmi": "var mı",
    "varmı": "var mı",
    "degilmi": "değil mi",
    "değilmi": "değil mi",
    "dimi": "değil mi",
    "olurmu": "olur mu",
    "tamammi": "tamam mı",
    "tamammı": "tamam mı",
    # Karadeniz forms (sim review r2 m3): "-um" for "-im", "-iyi" for "-iyor", "-eyrum" for "-iyorum".
    "dedum": "dedim",
    "sikisiyi": "sıkışıyor",
    "geciyi": "geçiyor",
    "iceyrum": "içiyorum",
    "bilmeyrum": "bilmiyorum",
    "olmadum": "olmadım",
    # Sim review r9 (M8): the Karadeniz negative "olmuyor" ("otururken olmayu", "olmuyi").
    "olmayu": "olmuyor",
    "olmuyi": "olmuyor",
    # Round 3 (sim review r3 m5, M5): "boğrum" (Karadeniz, the chest), "dakka", "-iyrum", "-ecum".
    "bogrum": "göğsüm",
    "bogrumda": "göğsümde",
    "bogrumdan": "göğsümden",
    "bogrumu": "göğsümü",
    "bogrumun": "göğsümün",
    # Sim review r21 C1: the Karadeniz chest is "bağır" ("bağrım"); a sided "boğrum" is the flank
    # ("sol böğrüm", ``_SIDED_FLANK``).
    "bagrim": "göğsüm",
    "bagrimda": "göğsümde",
    "bagrimdan": "göğsümden",
    "bagrimi": "göğsümü",
    "bagrimin": "göğsümün",
    "dakka": "dakika",
    "dakkada": "dakikada",
    "dakkadir": "dakikadır",
    "dakkalik": "dakikalık",
    "iciyrum": "içiyorum",
    "diyecum": "diyeceğim",
    # Round 4 (sim review r4 m13): "-dur" for "-dir", "-dum" for "-dim". "gösterem" keeps its form
    # (letters only): "göstereyim" or "gösteremem" would guess a meaning, and never add a negation.
    "senedur": "senedir",
    "geldum": "geldim",
    "gosterem": "gösterem",
    # Round 6 (sim review r6 R6-M6): "hergun" written as one word, "-dur" for "-dır" after "ay".
    # ("oyle bisey" → "öyle bir şey" and "iniyo" → "iniyor" already come from "bisey" and the "-iyo" rule.)
    "hergun": "her gün",
    "hergün": "her gün",
    "aydur": "aydır",
    # Round 7 (sim review r7 R7-M3): "-dir" after "ay" ("ay" is too short a stem for step 2).
    "aydir": "aydır",
    # Round 17 (sim review r17 M9): the Karadeniz "-iyi" after a rounded root, the converb "-ınca" and
    # "yeyince" (eating).
    "oturiyi": "oturuyor",
    "yeyince": "yiyince",
    "takinca": "takınca",
    "kalkinca": "kalkınca",
    # Round 18 (sim review r18 M5): Azerbaijani forms ("değilem", the negative present "içmirem", "isitma"
    # fever, "qarın", "tərəfdə", "edirəm", "titrəyirəm", "dərman" medicine). The negation stays.
    "degilem": "değilim",
    "icmirem": "içmiyorum",
    "isitma": "ateş",
    "qarin": "karın",
    "qarnim": "karnım",
    "terefde": "tarafta",
    "edirem": "ediyorum",
    "titreyirem": "titriyorum",
    "derman": "ilaç",
}

# "-iyo" + person → "-iyor" + person. Only after a high vowel ("agri-yo", not "rad-yo", "ma-yo").
_PROGRESSIVE = re.compile(
    r"^(?P<stem>.*[^\W\d_][iıuü])yo(?P<person>m|z|sun|sunuz|lar|du|dum|dun|duk|dunuz|muş|mus|ken)?$"
)
_PERSON = {
    None: "yor",
    "m": "yorum",
    "z": "yoruz",
    "sun": "yorsun",
    "sunuz": "yorsunuz",
    "lar": "yorlar",
    "du": "yordu",
    "dum": "yordum",
    "dun": "yordun",
    "duk": "yorduk",
    "dunuz": "yordunuz",
    "muş": "yormuş",
    "mus": "yormuş",
    "ken": "yorken",
}

# Colloquial future of common verbs: standard future (3rd person) ← spoken stems (folded).
_FUTURE = {
    "gelecek": "gel geli",
    "gidecek": "gid gidi",
    "olacak": "ol olu",
    "yapacak": "yap yapi",
    "alacak": "al ali",
    "verecek": "ver veri",
    "görecek": "gor gori",
    "diyecek": "di diy",
    "yiyecek": "yi",
    "edecek": "ed edi",
    "bakacak": "bak baki",
    "çıkacak": "cik ciki",
    "girecek": "gir giri",
    "oturacak": "otur oturu",
    "kalkacak": "kalk kalki",
    "yatacak": "yat yati",
    "soracak": "sor soru",
    "içecek": "ic ici",
    "uyuyacak": "uyu uyuy",
    "bekleyecek": "bekle bekli",
    "arayacak": "ara ari",
    "söyleyecek": "soyle soyli",
    "anlatacak": "anlat anlati",
}
_FUTURE_ENDINGS = {"cem": 1, "cam": 1, "cez": 2, "caz": 2, "cen": 3, "can": 3, "cek": 0, "cak": 0}
# "alcak" is also "alçak" (vile): the bare third person of "al" is not rewritten.
_FUTURE_SKIP = frozenset({"alcak"})


def _future(word_key: str) -> str | None:
    ending = word_key[-3:]
    if ending not in _FUTURE_ENDINGS or word_key in _FUTURE_SKIP:
        return None
    stem = word_key[:-3]
    for base, spoken in _FUTURE.items():
        if stem in spoken.split():
            person = _FUTURE_ENDINGS[ending]
            front = base.endswith("ecek")
            if person == 1:
                return base[:-1] + ("ğim" if front else "ğım")
            if person == 2:
                return base[:-1] + ("ğiz" if front else "ğız")
            if person == 3:
                return base + ("sin" if front else "sın")
            return base
    return None


def _high(root: str, key_root: str) -> str:
    """The high vowel a suffix takes after ``root``: "u" after o/u, else "i" (harmonised when the root
    is typed with Turkish letters)."""
    last = next((c for c in reversed(key_root) if c in "aeiou"), "i")
    vowel = "u" if last in "ou" else "i"
    return vowel if root.isascii() else _harmonise(root, vowel)


def _karadeniz(word: str, key: str, final: bool = False) -> str | None:
    """Karadeniz progressive on a known verb root ending in a consonant: "-iyi/-ıyı/-uyi" → "-iyor"
    ("oluyi" → "oluyor", "gidiyi" → "gidiyor"), its clipped "-iy" ("catliy" → "çatlıyor") and
    "-iyrum/-eyrum" → "-iyorum" ("iciyrum"). Only after a verb root: "kapıyı", "kediyi" (accusative)
    and "ağrıyı" (a root ending in a vowel) stay.

    Round 7 (sim review r7, R7-M3), each on a known verb root: "-ayi/-eyi" → "-iyor" ("daralayi" →
    "daralıyor"; a root of three letters or more, never a word of the lexicon, so "olayı" stays);
    "-erum/-arum" → "-iyorum" ("icerum" → "içiyorum"); and the negative "-mayi/-meyi" → "-miyor"
    ("olmayi" → "olmuyor") only at the end of a clause (``final``): before its verb it is the
    accusative of the verbal noun ("içmeyi bıraktım"). The negation is the patient's own "-ma/-me"."""
    full, _, verbs, _ = _tables()
    if len(key) >= 5 and key[-2:] == "yi" and key[-3] in "iu":
        root, rest = word[:-3], word[-3:-2]
        if key[:-3] in verbs and key[-4] not in "aeiou":
            return root + rest + "yor"
    # The clipped progressive "-iy/-ıy/-uy" ("catliy" → "çatlıyor", a live booth turn): only on a known
    # verb root ending in a consonant, so a word of its own ("koy", "duy", "giy") is never touched.
    if len(key) >= 5 and key[-1] == "y" and key[-2] in "iu" and key not in full:
        root, rest = word[:-2], word[-2:-1]
        if key[:-2] in verbs and key[-3] not in "aeiou":
            return root + rest + "yor"
    if final and len(key) >= 6 and key[-4:] in ("mayi", "meyi") and key[:-4] in verbs:
        root = word[:-4]
        return root + "m" + _high(root, key[:-4]) + "yor"
    if len(key) >= 6 and key[-3:] in ("ayi", "eyi") and key not in full:
        stem = key[:-3]
        if len(stem) >= 3 and stem in verbs and stem[-1] not in "aeiou":
            root = word[:-3]
            return root + _high(root, stem) + "yor"
    if len(key) >= 6 and key[-4:] in ("erum", "arum"):
        stem = key[:-4]
        if stem in verbs and stem[-1] not in "aeiou":
            root = word[:-4]
            return root + _high(root, stem) + "yorum"
    # Sim review r10 M7: "-iyirum/-uyirum/-eyirum" → "-iyorum" ("terleyirum" → "terliyorum", "geliyirum"
    # → "geliyorum", "ağrıyırum" → "ağrıyorum"), on a known verb root.
    if len(key) >= 7 and key[-5:] in ("yirum", "yurum"):
        base = key[:-5]
        if base in verbs and base[-1] in "ea" and len(base) >= 3:
            stem = base[:-1]
            return word[: len(stem)] + _high(word[: len(stem)], stem) + "yorum"
        if (base in verbs and base[-1] in "iu") or (
            base[-1] in "iu" and base[:-1] in verbs and base[-2] not in "aeiou"
        ):
            return word[:-5] + "yorum"
    # "-eyi/-ayi" after a root ending in that vowel, at the end of a clause ("terleyi" → "terliyor").
    if final and len(key) >= 6 and key[-3:] in ("eyi", "ayi") and key[:-2] in verbs and key not in full:
        stem = key[:-3]
        if len(stem) >= 3 and stem[-1] not in "aeiou":
            return word[:-3] + _high(word[:-3], stem) + "yor"
    if len(key) >= 6 and key.endswith("yrum") and key[-5] in "iue":
        root = word[:-5]
        if key[:-5] in verbs and key[-6] not in "aeiou":
            last = next((c for c in reversed(key[:-5]) if c in "aeiou"), "i")
            vowel = "u" if last in "ou" else "i"
            if not root.isascii():
                vowel = _harmonise(root, vowel)
            return root + vowel + "yorum"
    return None


def _spoken(word: str, final: bool = False) -> str:
    """Step 1 on one lower-cased word: a spoken form → the written form, else ``word``. ``final``: the
    word ends a clause (``_karadeniz``)."""
    key = word.translate(_ASCII)
    fixed = _FIXED.get(word) or _FIXED.get(key)
    if fixed:
        return fixed
    future = _future(key)
    if future:
        return future
    m = _PROGRESSIVE.match(word)
    if m and len(m["stem"]) >= 2:
        return m["stem"] + _PERSON[m["person"]]
    dialect = _karadeniz(word, key, final)
    if dialect:
        return dialect
    return word


# --------------------------------------------------------------------------- deasciification


def _unique(forms: Iterable[str] | None) -> str | None:
    forms = set(forms or ())
    return next(iter(forms)) if len(forms) == 1 else None


def _stem_parse(
    key: str, table: dict[str, frozenset[str]], first: frozenset[str], then: frozenset[str], min_stem: int
) -> tuple[int, str | None]:
    """(length of the folded stem, the restored word) for the longest known stem of ``key`` + a suffix
    chain; (0, None) when unknown or the stem is ambiguous."""
    vowel_only = _tables()[3]
    for n in range(len(key) - 1, min_stem - 1, -1):
        forms = table.get(key[:n])
        rest = key[n:]
        if not forms or not _parses(rest, first, then):
            continue
        stem = _unique(forms)
        if stem is None:
            return 0, None
        if stem in vowel_only and rest[0] not in _VOWELS:
            continue  # "çocuğ", "göğs", "çatl" only before a vowel
        if stem.endswith("ç") and rest[0] in _VOWELS and _syllables(stem) >= 2:
            stem = stem[:-1] + "c"  # "ilaç" → "ilac-ım"
        if not _rounding_ok(stem, rest):
            return 0, None  # "nefes-um", "ded-um": dialect, not an ASCII spelling of a harmonic form
        return n, stem + _harmonise(stem, rest)
    return 0, None


_AMBIGUOUS_LETTERS = frozenset("iuocsg")
_IYOR = re.compile(r"[iu]?yor")


def _deascii(key: str) -> str | None:
    """Step 2 on one folded ASCII word; None when unsure."""
    full, stems, verbs, _ = _tables()
    if key in _PREFER:
        return _PREFER[key]
    if key in full:
        return _unique(full[key])
    verb_stem, verb = _stem_parse(key, verbs, _VERBAL, _SUFFIXES, 2)
    noun_stem, noun = _stem_parse(key, stems, _NOUN_CHAIN, _NOUN_CHAIN, 3)
    if verb is not None and noun is not None and noun_stem > verb_stem and key[:noun_stem] in _CURATED_KEYS:
        # Sim review r21 C13: a longer curated noun stem wins over a short verb root whose ASCII letters
        # it shares ("gece-den" is never "geç-eden", "gece-de" never "geç-ede").
        return noun
    if verb is not None:
        return verb
    if noun is not None:
        return noun
    # "-iyor" on a stem whose letters are the same in ASCII ("alam-ıyorum", "gel-iyor").
    for m in _IYOR.finditer(key):
        stem, rest = key[: m.start()], key[m.start() :]
        if (
            len(stem) >= 2
            and not _AMBIGUOUS_LETTERS & set(stem)
            and _parses(rest, _VERBAL, _SUFFIXES)
            and _rounding_ok(stem, rest)
        ):
            return stem + _harmonise(stem, rest)
    return None


# --------------------------------------------------------------------------- sentence

_ENGLISH = frozenset(
    """
    i a an the my me is am are was were have has had and of in it since for with my your this that
    not no yes very pain head hurts hurt fever yesterday today days day week stomach feel feeling sick
    """.split()
)
_PARTICLE = re.compile(r"^m[iu](?P<rest>|sin|sun|siniz|sunuz|yim|yum|ydi|ydu)$")
_DIZZY = {"basim", "basi", "bas", "kafam"}
#: Sim review r23 m2: a joint that "döndü" (twisted); hands and feet in the cold still "dondu" (froze).
_TWISTED = {"ayagim", "ayagi", "bilegim", "bilegi", "dizim", "dizi"}
_SAME = {"ayni": "aynı", "aynisi": "aynısı"}
_UNITS = {"gun", "gundur", "hafta", "haftadir", "ay", "aydir", "saat", "saattir", "yil", "yildir",
          "sene", "senedir", "kez", "defa", "kere", "tane", "dakika"}  # fmt: skip


_TIP_NEXT = ("fakulte", "merkez", "doktor", "bayram", "ogrenci")


def _particle(rest: str, previous: str) -> str:
    """Question particle "mi" in the harmony of the previous word: "var mı", "geliyor mu", "iyi mi"."""
    last = next((c for c in reversed(previous) if c in _VOWELS), "e")
    front = last in _FRONT
    high = ("ü" if front else "u") if last in "oöuü" else ("i" if front else "ı")
    return "m" + high + "".join(high if c in "iu" else c for c in rest)


def _case_like(original: str, word: str) -> str:
    if len(original) > 1 and original.isupper():
        return _upper(word)
    if original[:1].isupper():
        return _upper(word[:1]) + word[1:]
    return word


def _partly_typed(word: str) -> str | None:
    """A word typed with some Turkish letters and others left out ("agrı" → "ağrı"): the restored
    form when it keeps every letter the patient did type (sim review r3 m5); else None."""
    restored = _deascii(word.translate(_ASCII))
    if restored is None or len(restored) != len(word) or restored == word:
        return None
    if all(o == r or (o.isascii() and r.translate(_ASCII) == o) for o, r in zip(word, restored, strict=True)):
        return restored
    return None


# Words of a medicine's name that are not Turkish (sim review r12, minor: "aspirin kardiyo" was shown
# "kardıyor"): never changed.
_PROTECTED = frozenset(
    "kardiyo cardio forte fort plus retard depot sr xr cr er mr junior pediatrik".split()
) | frozenset(
    # Sim review r14 m13: "istemek" (to want) was restored as "iştemek" ("işte" + "-mek"): its forms
    # are never changed.
    "istemek istemem istemez isteme istemeyen istemiyor istemiyorum istemiyom".split()
)


#: Sim review r21 C1: "boğrum" after "sağ"/"sol" is the flank ("sol böğrüm", pack revision 17's sided flank
#: options), never the chest of the round-3 dialect entries; the unsided form keeps the signed reading.
_SIDED_FLANK = {
    "bogrum": "böğrüm",
    "bogrumda": "böğrümde",
    "bogrumde": "böğrümde",
    "bogrumdan": "böğrümden",
    "bogrumden": "böğrümden",
    "bogrumu": "böğrümü",
    "bogrumun": "böğrümün",
}


def _normalise_word(original: str, previous_key: str, next_key: str, final: bool = False) -> str:
    has_tr = bool(_TR_LETTERS & set(original))
    word = _lower(original)
    if previous_key in ("sag", "sol") and word.translate(_ASCII) in _SIDED_FLANK:
        return _SIDED_FLANK[word.translate(_ASCII)]
    if word.translate(_ASCII) in _SIDED_FLANK and ("ö" in word or "ü" in word):
        # Pack revision 21 (review of the build, N3): typed with its letters, "böğrüm" is "böğür" (the
        # flank), never the Karadeniz "boğrum" (the chest) of the round-3 entries: the quote staff read is
        # never respelled to another organ. The site the signed lexicon fills is not changed here.
        return word
    if word.translate(_ASCII) in _PROTECTED:
        return word
    respelt = _respelt(word)
    if respelt is not None:
        return respelt  # "kolestrol", "kölesterol" → "kolesterol" (r11b M2)
    spoken = _spoken(word, final)
    if has_tr and spoken == word:
        return _partly_typed(word) or word
    if spoken != word or has_tr:
        if has_tr or " " in spoken or not spoken.isascii():
            return spoken
        word = spoken  # "agriyor": the letters are restored next
    key = word.translate(_ASCII)
    if key in {"donuyor", "donuyorum", "dondu", "donmesi", "donmeye", "donme"} and previous_key in _DIZZY:
        return "dön" + _harmonise("dön", key[3:])
    if key in {"dondu", "donmus"} and previous_key in _TWISTED:
        return "dön" + _harmonise("dön", key[3:])  # sim review r23 m2: "ayağım döndü" (twisted), not froze
    if key == "uc" and next_key in _UNITS:
        return "üç"
    if key == "tas" and (next_key == "gibi" or next_key.startswith("dus")):
        # Sim review r17 M9: "tas gibi" (heavy as a stone); "tas" alone is also a bowl. Sim review r23 m2:
        # "taş düşürdüm" (passed a stone).
        return "taş"
    if key in _SAME:
        return _SAME[key]  # sim review r23 m2: "hep ayni" → "hep aynı" ("ayni", in kind, is not said here)
    if key == "tip":
        # "tip" (type) is a word as typed; "tıp" (medicine) only before "fakültesi", "merkezi", …
        return "tıp" if next_key.startswith(_TIP_NEXT) else word
    restored = _deascii(key)
    return restored if restored is not None else word


#: Pack revision 22 (item P6 of the review of revision 21, option (i)): the dialect words the round-3 table
#: respells as another organ ("bogrum", "bagrim" → "göğsüm"). For matching they keep that reading (the
#: chest screens); the quote a person reads (``respell_organs=False``) is never respelled to another
#: organ: the patient may have meant the flank ("böğrüm").
_ORGAN_RESPELLED = frozenset(
    {
        "bogrum",
        "bogrumda",
        "bogrumdan",
        "bogrumu",
        "bogrumun",
        "bagrim",
        "bagrimda",
        "bagrimdan",
        "bagrimi",
        "bagrimin",
    }
)


def normalise_tr(text: str, *, respell_organs: bool = True) -> str:
    """The standard written form of a Turkish patient reply; ``text`` unchanged when unsure (stretched
    letters aside: "evettt" is "evet", ``collapse_repeats``). ``respell_organs=False`` (pack revision 22,
    P6): the words of :data:`_ORGAN_RESPELLED` are kept as typed (display, read-back, the staff quote)."""
    text = collapse_repeats(text)
    words = list(_WORD.finditer(text))
    if not words:
        return text
    keys = [_key(m.group()) for m in words]
    english = sum(k in _ENGLISH for k in keys)
    if english >= 2 and english * 5 >= len(keys) * 2:
        return text
    out: list[str] = []
    pos = 0
    previous_out = ""
    for i, m in enumerate(words):
        original = m.group()
        out.append(text[pos : m.start()])
        pos = m.end()
        glued = text[m.start() - 1 : m.start()] + text[m.end() : m.end() + 1]
        if any(c.isdigit() or c in "'’" for c in glued):
            out.append(original)
            previous_out = original
            continue
        if not respell_organs and keys[i] in _ORGAN_RESPELLED:
            out.append(original)
            previous_out = original
            continue
        particle = _PARTICLE.match(keys[i])
        if particle and previous_out:
            new = _particle(particle["rest"], _lower(previous_out))
        else:
            following = text[m.end() : words[i + 1].start()] if i + 1 < len(words) else ""
            final = i + 1 == len(words) or any(c in ".,;:!?\n" for c in following)
            new = _normalise_word(
                original, keys[i - 1] if i else "", keys[i + 1] if i + 1 < len(keys) else "", final
            )
        if new != _lower(original):
            new = _case_like(original, new)
        else:
            new = original
        out.append(new)
        previous_out = new
    out.append(text[pos:])
    return "".join(out)


def progressive_stem(word: str) -> str | None:
    """Sim review r22 C1: the folded stem of the progressive ("vuruyo", which "vuruyor", "vuruyo" and
    "vuruyorum" start with) of a folded participle "-(y)an/-(y)en" on a known verb root ("vuran" →
    "vuruyo", "terleyen" → "terliyo", "agriyan" → "agriyo"), or of a known verb root ending in a/e
    whose vowel the progressive changes ("terle" → "terliyo"); None for any other word. For matching a
    signed cue only: never shown, never a negative ("vurmayan" has no known root)."""
    verbs = _tables()[2]
    if len(word) >= 4 and word[-1] in "ae" and word in verbs:
        return word[:-1] + _folded_high(word[:-1]) + "yo"
    if len(word) > 4 and word.endswith(("yan", "yen")) and word[-4] in _VOWELS:
        root = word[:-3]
        if root in verbs:
            if root[-1] in "ae":
                return root[:-1] + _folded_high(root[:-1]) + "yo"
            return root + "yo"
    if len(word) > 4 and word.endswith(("an", "en")) and word[-3] not in _VOWELS:
        root = word[:-2]
        if root in verbs:
            return root + _folded_high(root) + "yo"
    return None


#: A folded cue word in the written progressive ("sacmaliyor", "istemiyorum"): its spoken forms
#: ("sacmaliyo", "istemiyom") start with the word up to "yo".
_CUE_PROGRESSIVE = re.compile(r"^(\w+[iu]yo)r(?:um|uz|sun)?$")


@cache
def cue_forms(phrase: tuple[str, ...]) -> tuple[tuple[str, ...], ...]:
    """Sim review r22 C1: a signed cue phrase (folded word stems) and the forms of it that a story says
    in the same words: a written progressive in its spoken stem ("sacmaliyor" → "sacmaliyo", which
    "sacmaliyo", "sacmaliyom" and "sacmaliyor" start with), a participle or a/e verb root in its
    progressive (``progressive_stem``: "kasiga vuran" → "kasiga vuruyo", "terle" → "terliyo") and a stem
    ending in the soft "d" in its hard "t" ("kaybed" → "kaybet": "kaybettim"). For the story alerts and
    hypothesis cues only, never a deny cue. The phrase itself comes first."""
    out = [phrase]

    def add(alt: tuple[str, ...]) -> None:
        if alt not in out:
            out.append(alt)

    spoken = tuple(m.group(1) if (m := _CUE_PROGRESSIVE.match(w)) else w for w in phrase)
    add(spoken)
    add(tuple(progressive_stem(w) or w for w in spoken))
    add(tuple(w[:-1] + "t" if len(w) >= 5 and w.endswith("ed") else w for w in phrase))
    return tuple(out)


def _folded_high(root: str) -> str:
    """The folded high vowel of the progressive after ``root`` (folded): "u" after o/u, else "i"."""
    last = next((c for c in reversed(root) if c in "aeiou"), "i")
    return "u" if last in "ou" else "i"


#: Words and numbers of a fragment ("3 gündür" and "5 gündür" are different fragments).
_TOKEN = re.compile(r"[^\W_]+")


def fragment_key(text: str) -> str:
    """A comparison key for one story fragment, never shown: the standard written form
    (``normalise_tr``), lower case, Turkish letters folded to ASCII, words and numbers only
    ("Başım çatlıyor." and "basim catliy" share "basim catliyor"). Deterministic, no model."""
    written = normalise_tr(text)
    return " ".join(_key(m.group()) for m in _TOKEN.finditer(written))


def dedupe_fragments(fragments: Iterable[str]) -> list[int]:
    """Indexes of the fragments to keep when joining one item's story fragments for display: a
    fragment whose :func:`fragment_key` is empty, or is (word for word) inside the key of a fragment
    kept before it, is a repeat ("başım çatlıyor" then "basim catliy") and dropped. The first fragment
    is always kept; order is kept. Display only: the verbatim fragments stay the evidence."""
    kept: list[int] = []
    seen: list[str] = []
    for i, text in enumerate(fragments):
        key = fragment_key(text)
        if kept and (not key or any(f" {key} " in f" {earlier} " for earlier in seen)):
            continue
        kept.append(i)
        seen.append(key)
    return kept


if __name__ == "__main__":  # pragma: no cover - maintenance: regenerate the lexicon file
    import sys

    LEXICON_FILE.write_text("\n".join(build_lexicon(Path(sys.argv[1]))) + "\n", encoding="utf-8")
