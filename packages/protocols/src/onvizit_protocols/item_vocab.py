"""The words that name an item: its labels (every language) and a table of extra word stems.

One source for every deterministic check that asks "does this clause talk about the item?": the extraction
and interpret guards in services/inference (``lanes/guards.py``) and the reply reader
(``understand``: an item term in an affirmative verb form is a checked yes). Folded text only
(``answer_support.fold``).
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from .answer_support import _content, _has, _tokens, fold

__all__ = [
    "ALARM_STEMS",
    "CONTACT_CODES",
    "CUE_STEMS",
    "GENERIC_LABEL_WORDS",
    "ITEM_SYNONYMS",
    "NEGATED_SYMPTOM_CUES",
    "NEGATED_SYMPTOM_PHRASES",
    "LABEL_TIME_WORDS",
    "OTHER_TOPIC_STEMS",
    "OTHER_TOPIC_WORDS",
    "REASSURE_CUES",
    "RED_FLAG_CUES",
    "REPLY_SYMPTOM_CUES",
    "REPLY_UNSURE",
    "STORY_SYMPTOM_CONTEXT",
    "RED_FLAG_GUARDS",
    "RELIEF_CONTEXT_STEMS",
    "RELIEF_NO_ITEMS",
    "YES_CUES",
    "fever_simile_spans",
    "term_lists",
    "term_score",
    "term_word",
    "yes_cue_missing",
]

# Label words too generic to identify an item alone ("ağrı" is every pain, "ani" every sudden thing).
# A whole label still matches: "Ağrı" for pain_present, "Baş ağrısı" for "başım ağrıyor".
GENERIC_LABEL_WORDS = frozenset(
    (
        "agri agrisi agrinin agrilar ani cok siddetli degisiklik degisikligi sorun sorunu bilinen uzun "
        "sureli hastalik hastaligi hastaliklar hastaliklari belirti belirtileri gecirilmis duzenli riski "
        "sikayet sikayeti sikayetleri istemeden istemsiz tarafta taraf tek son yeri yer niteligi "
        "ozellikleri suresi sikligi puani zorluk zorlugu guclugu olasiligi kaybi durumlari onceki "
        "pain sudden change difficulty history known problem severe new"
    ).split()
)

# Time words a label may carry ("Şu anda ağrı", pack revision 7, A7): they say when, never what, so
# they are left out of the label's terms (folded forms; every language).
LABEL_TIME_WORDS = frozenset("anda simdi right now сеичас الان".split())

#: Sim review r12 M1: the dermatology "new contact" item's words (folded word starts) and the signed
#: option code each names (``dermatoloji.yaml`` ``skin_new_contact``). A ring, an earring or nickel is
#: "Metal eşya ya da takı"; a perfume is a cosmetic. Never "takı" as a stem ("takınca": wearing).
CONTACT_CODES: dict[str, str] = {
    "deterjan": "deterjan",
    "yumusatici": "deterjan",
    "temizlik": "deterjan",
    "sabun": "deterjan",
    "krem": "krem_kozmetik",
    "losyon": "krem_kozmetik",
    "makyaj": "krem_kozmetik",
    "parfum": "krem_kozmetik",
    "kozmetik": "krem_kozmetik",
    "kupe": "metal_taki",
    "nikel": "metal_taki",
    "kolye": "metal_taki",
    "yuzuk": "metal_taki",
    "bilezik": "metal_taki",
    "bileklik": "metal_taki",
    "metal": "metal_taki",
    "eldiven": "eldiven",
    "bitki": "bitki",
}

#: Sim review r19 M3: a headache worse week by week ("her hafta daha kötü oluyo", "haftadan haftaya",
#: "gün geçtikçe", "günden güne artıyor"); never a bare "kötü" ("2 haftadır … çok kötü" is no progression)
#: nor "daha kötü" alone ("sabahları daha kötü" is the morning item).
_HA_PROGRESSIVE: tuple[tuple[str, ...], ...] = (
    ("giderek",),
    ("gittikce",),
    ("gun", "art"),
    ("kotules",),
    ("hafta", "daha", "kotu"),
    ("hafta", "daha", "art"),
    ("haftadan", "haftaya"),
    ("gunden", "gune"),
    ("gectikce",),
)
#: Sim review r19 M3: blurred vision said as a verb ("gözüm bulanıklaşıyo", "gözlerim bulanık").
_HA_VISUAL: tuple[tuple[str, ...], ...] = (
    ("bulanik", "gor"),
    ("cift", "gor"),
    ("goz", "karar"),
    ("goz", "bulanik"),
    ("bulaniklas",),
)
#: Sim review r19 M3: swollen feet, ankles or legs ("ayaklarım şişiyo", "bileklerim şişiyor", "ayakkabıya
#: sığmıyo"). A limb with a swelling verb; a denied one ("şişmiyor") is the cue fill's told "no".
_LEG_SWELLING: tuple[tuple[str, ...], ...] = (
    *((limb, "sis") for limb in ("ayak", "ayag", "bacak", "bacag", "bilek", "bileg")),
    ("ayakkabi", "sigm"),
    ("ayakkabi", "sigam"),
)

#: Site round 5 (2026-12-23): chest pain said of the heart ("kalbimin üstünde sıkışma oluyor", "kalp ağrısı"):
#: the heart with a pressing, aching, burning or heavy word (folded word starts, one clause).
_HEART_CHEST: tuple[tuple[str, ...], ...] = tuple(
    (heart, word) for heart in ("kalb", "kalp") for word in ("sikis", "agri", "bask", "yan", "agirl")
)
#: Site test 2026-12-22, finding 3: coughing blood in the patient's words (folded word starts, one clause).
_COUGHING_BLOOD: tuple[tuple[str, ...], ...] = (("kan", "balgam"), ("kan", "tukur"), ("oksur", "kan"))

# Extra word stems (folded, matched as word starts) that name an item, keyed by item id (booth packs
# and the eval catalogues). All stems of one entry must occur.
ITEM_SYNONYMS: dict[str, tuple[tuple[str, ...], ...]] = {
    "dizziness": (("donu",), ("donme",), ("donuy",), ("sersem",), ("dizzy",)),
    "headache_present": (("bas", "agri"), ("bas", "catl"), ("migren",), ("basim", "agri"), ("kafam", "agri")),
    "headache": (("bas", "agri"), ("bas", "catl"), ("migren",)),
    "headache_sudden_onset": (("bas", "agri"), ("bas", "catl")),
    "worst_headache": (("bas", "agri"), ("bas", "catl")),
    # Sim review r10 M7: sweating said as a verb ("terliyorum", Karadeniz "terleyirum" via normalise_tr).
    "cp_cold_sweat": (("terl",), ("terlem",)),
    "chest_pain_exertional": (("merdiven",), ("yuru",), ("efor",), ("yokus",), ("kos",), ("hareket",)),
    "hemoptysis": (("kan", "balgam"), ("kan", "tukur"), ("kanli",)),
    # Site test 2026-12-22, finding 3: the signed coughing-blood red flag ("Öksürükle kan gelmesi") said as
    # blood in the sputum ("balgamımda kan var", "kanlı balgam"), spat ("kan tükürüyorum") or with the
    # cough ("öksürünce kan geliyor"). The model's told "yes" was dropped for naming no term of the label.
    "coughing_blood": _COUGHING_BLOOD,
    "trauma_history": (("dus",), ("darbe",), ("carp",), ("burk",), ("ters",), ("kaza",), ("incin",)),
    "movement_limitation": (("kaldir",), ("hareket",), ("oynat",), ("bukem",), ("donemiy",), ("acam",)),
    "chest_pain_present": (("gogs",), ("gogus",), ("bagr",), ("bogr",), ("sikis",), *_HEART_CHEST),
    # The evaluation catalogues' chest-pain item, the same words as ``chest_pain_present`` (its cue stems
    # below are a subset of these).
    "chest_pain": (("gogs",), ("gogus",), ("bagr",), ("bogr",), ("sikis",), *_HEART_CHEST),
    # Pack revision 11 ("follow the complaint"): abdominal pain told in any department; a fever told
    # with a headache ("başım çatlıyor, ateşim de var") is the headache set's own fever question.
    "ha_fever": (("ates",),),
    "abdominal_pain": (("karn", "agri"), ("karin", "agri"), ("karn", "sanci"), ("karin", "sanci")),
    # Pack revision 31 (decision 134, R3.1): the child's belly ache, pediatri's `child_belly_pain`.
    "child_belly_pain": (("karn", "agri"), ("karin", "agri"), ("karn", "sanci"), ("karin", "sanci")),
    # Where the chest pain spreads (kardiyoloji ``cp_radiation``): "sol koluma vuruyor", "çeneme yayılıyor".
    "cp_radiation": (
        ("vur",),
        ("yayil",),
        ("kol", "agir"),
        ("kol", "agri"),
        ("kol", "uyus"),
        ("cene", "agri"),
        ("cene", "agir"),
        # Revision 9 (B3): the back is an option of its own.
        ("sirt", "agri"),
        ("sirt", "agir"),
        ("sirt", "uyus"),
    ),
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
    "sudden_one_side_weakness": (
        ("gucsuz",),
        ("uyus",),
        ("tutmad",),
        ("tutamad",),
        ("kuvvet",),
        ("kaldiramad",),
    ),
    # Revision 9 (A8): numbness is its own item, ``leg_numbness``; weakness keeps the strength words.
    "leg_weakness": (("gucsuz",), ("kuvvet",), ("dermansiz",)),
    "leg_numbness": (("uyus",), ("karincalan",)),
    "numbness_tingling": (("uyus",), ("karincalan",), ("kariman",)),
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
    # Revision 9 (B6/B7): passing urine often and thirst, split off ``urination_change`` (burning).
    "polyuria": (("idrar",), ("tuvalet",), ("cis",)),
    # Sim review r12 M1: thirst said as "susuyorum", "susuzluk", or a dry mouth ("ağzım kuru").
    "polydipsia": (("susa",), ("susu",), ("su", "ic"), ("agz", "kuru"), ("agiz", "kuru")),
    # Sim review r12 M1: high cholesterol named in a reply about past illnesses ("kolestrol yüksek").
    "high_cholesterol": (("koles",),),
    # Sim round 13 smoke: the revision-13 headache questions a story tells ("üç haftadır başım
    # ağrıyor, sabahları daha kötü, giderek artıyor, bazen kusuyorum"). Folded word starts. Never
    # "kusu" ("kusura bakmayın" is an apology) nor a bare "artıyor" (any complaint grows); none of
    # them is a red flag, and each told value is still confirmed by a yes/no told-check.
    "ha_morning_worse": tuple(("sabah", word) for word in ("kotu", "beter", "fazla", "siddet", "art")),
    "ha_progressive": _HA_PROGRESSIVE,
    "ha_vomiting": (("kusuy",), ("kust",), ("kusma",), ("kusac",), ("kusar",)),
    "ha_visual": _HA_VISUAL,
    # Sim review r13 M8: dizziness or a blackout on standing up (the orthostatic red flag's words).
    "abd_faint": tuple(("kalk", verb) for verb in ("don", "karar", "bayil", "bayila")),
    "leg_swelling": _LEG_SWELLING,
    "smoking": (("sigara",),),
    "child_lethargy": (("uyku",), ("uyan",), ("gevsek",)),
    "child_breathing_difficulty": (("nefes",),),
    # Pack revision 12 (sim review r11b M6): itch said in the story ("kaşıntı var", "kaşınıyor").
    "skin_itch": (("kasin",),),
    # Sim review r12 M1: a new contact told in the story ("yeni deterjan ve yumuşatıcı", "nikel küpe").
    "skin_new_contact": tuple((stem,) for stem in CONTACT_CODES),
}

#: Sign-off revision 24 (2026-12-21, decision 114): the round-25 reader words, signed word for word by the
#: clinical owner (docs/review/clinical-signoff-r24-2026-12-21.md). W1, W2: story cue stems (as
#: :data:`CUE_STEMS`) for "başım dönüyo / döndü / dönmesi" and "midem ağrıyo / sancı". W7, a bare "dönüyo"
#: ("başım kötü, dönüyo"), is not signed and not read.
R25_CUE_STEMS: dict[str, tuple[tuple[str, ...], ...]] = {
    "dizziness": (("bas", "donu"), ("bas", "dondu"), ("bas", "donmesi")),
    "abdominal_pain": (("mide", "agri"), ("mide", "sanci")),
}
#: W4: injury verbs (folded word starts) that, affirmed, answer the recent-injury question "yes" (checked).
#: Revision 28 (decision 128, V1): "incit" ("ayağımı incittim").
R25_INJURY_VERBS = ("burk", "incin", "sakatlan", "carp", "incit")
#: W5: {a two-part red-flag question's own word start: (its subject's word starts, the opposite's word
#: start)}: "ağzı (da) ıslak" denies "ağzı çok kuru" (``child_dehydration``); "gözü ıslak" is not signed.
R25_PART_OPPOSITES: dict[str, tuple[tuple[str, ...], str]] = {"kur": (("agz", "agiz"), "islak")}
#: Revision 28 (decision 128, sim review r28 R2, docs/review/signoff-r28-ped.md), signed word for word: (a
#: part's own word start, its subject (exact folded words), the opposite's verb word starts). L2 "gözyaşı
#: geliyor" / "gözyaşı akıyor" denies the "ağlarken gözyaşı gelmiyor" part of ``child_dehydration``; a negated
#: verb ("gözyaşı gelmiyor") never denies. L1 ("su içiyor") was not signed and is not read.
R28_PART_OPPOSITES: tuple[tuple[str, frozenset[str], tuple[str, ...]], ...] = (
    ("goz", frozenset({"gozyasi", "gozyaslari"}), ("geliy", "gelio", "akiy", "akio")),
)


def cue_stems(item_id: str) -> tuple[tuple[str, ...], ...]:
    """The story cue stems of ``item_id``: :data:`CUE_STEMS` with the signed round-25 words."""
    return CUE_STEMS.get(item_id, ()) + R25_CUE_STEMS.get(item_id, ())


#: The stricter subset of :data:`ITEM_SYNONYMS` the API's story cue fill uses
#: (``narrative_fill.cue_facts_from_narrative``): a stem that alone, in a clause without a negation,
#: makes a story turn a pending "yes" for an item that gates a module or a rule (sim review r2 M4).
#: Every entry is an :data:`ITEM_SYNONYMS` stem of the same item, alone or with a second word that
#: pins the reading: a bare "sıkışıyor", "uyuşuyor" (leg) or "tuvalet" says too little to fill a fact.
CUE_STEMS: dict[str, tuple[tuple[str, ...], ...]] = {
    # Pack revision 12 (sim review r11b M6): the dermatology itch item ("kaşıntı var", "kaşınıyor";
    # "geceleri kaşınıyor" is the night itch). Only dermatoloji has the item.
    "skin_itch": (("kasin",),),
    "chest_pain_present": (("gogs",), ("gogus",), ("bagr",), ("bogr",), *_HEART_CHEST),
    # The evaluation catalogues' chest-pain item (evals/datasets/catalogues.yaml), read the same way.
    "chest_pain": (("gogs",), ("gogus",), ("bagr",), ("bogr",), *_HEART_CHEST),
    "smoking": (("sigara",),),
    "leg_weakness": tuple((limb, "gucsuz") for limb in ("bacak", "bacag", "ayak", "ayag")),
    "leg_numbness": tuple((limb, "uyus") for limb in ("bacak", "bacag", "ayak", "ayag")),
    # Live bug 2026-12-12: "uyuşma var" says no site; the item asks about the hands or feet, so the
    # hand or foot must be named ("ellerim uyuşuyor", "ayağımda karıncalanma").
    "numbness_tingling": tuple(
        (limb, verb)
        for limb in ("elim", "eller", "parmak", "parmag", "ayak", "ayag")
        for verb in ("karincalan", "uyus")
    ),
    "urination_change": tuple((stem, "yan") for stem in ("tuvalet", "idrar", "cis")),
    "polyuria": tuple(
        (stem, word) for stem in ("tuvalet", "idrar", "cis") for word in ("cok", "sik", "gece")
    ),
    # Sim review r3 M6: presence items the story told ("basim agriyor", "ateşi var", "sol koluma
    # vuruyor", "sağ elim bardağı tutamadı"). The head or the hand is named: a bare "başladı" or
    # "tutamadım" says too little.
    "headache_present": (("basim", "agri"), ("basim", "catl"), ("kafam", "agri"), ("migren",)),
    # Pack revision 11 ("follow the complaint"): the abdominal-pain set opens on the told complaint;
    # the headache set's fever question is the told fever too.
    "ha_fever": (("ates",),),
    "abdominal_pain": (("karn", "agri"), ("karn", "sanci"), ("karin", "agri")),
    # Pack revision 31 (decision 134, R3.1): "karnı ağrıyor", "karnı sancılanıyor" in a child's story.
    "child_belly_pain": (("karn", "agri"), ("karn", "sanci"), ("karin", "agri"), ("karin", "sanci")),
    "fever_present": (("ates",),),
    "child_fever": (("ates",),),
    # Sim review r21 C15: the general fever item of the packs without ``fever_present`` (göğüs
    # hastalıkları, ortopedi): "ateş yok" in an asthma story is its told "no", never the headache set's.
    "fever": (("ates",),),
    "cp_radiation": tuple(
        (place, verb)
        for place in ("kol", "cene", "sirt")
        for verb in ("agir", "agri", "vur", "yayil", "uyus")
    ),
    "sudden_one_side_weakness": tuple(
        (limb, verb) for limb in ("elim", "kolum") for verb in ("tutmad", "tutamad", "kaldiramad", "gucsuz")
    )
    + (("bardag", "tutmad"), ("bardag", "tutamad")),
    # Sim review r7 M2: history items (T1/T2, never red flags) a rules-only story lost and the booth
    # asked again ("çok yorgun olmak", "kilo vermek, 6 kilo", "tansiyonum var, tansiyon hapı içerim").
    # Weight loss and blood pressure need the second word: "kilo aldım", "tansiyonum düştü" say neither.
    "fatigue": (("yorgun",), ("halsiz",)),
    # Sim review r8 F10: "kilo gitmek, altı kilo", "kilo kaybettim" (never "kilo aldım").
    "weight_loss": (("kilo", "ver"), ("kilo", "git"), ("kilo", "kayb")),
    "hypertension": (("tansiyon", "var"), ("tansiyon", "hap")),
    # Sim review r12 M1: told facts asked again. A new contact before a rash (the option codes are
    # ``CONTACT_CODES``), thirst or a dry mouth (water drunk a lot, "su çok içmek", is read by
    # ``narrative_fill``: "su" folds like "şu"), and high cholesterol said in any reply ("tansiyon. bi
    # de kolestrol yüksek" to the heart-history question). None of them is a red flag.
    "skin_new_contact": tuple((stem,) for stem in CONTACT_CODES),
    "polydipsia": (("susa",), ("susu",), ("agz", "kuru"), ("agiz", "kuru")),
    "high_cholesterol": (("koles",),),
    # Sim round 13 smoke: the revision-13 headache questions a story tells ("üç haftadır başım
    # ağrıyor, sabahları daha kötü, giderek artıyor, bazen kusuyorum"). Folded word starts. Never
    # "kusu" ("kusura bakmayın" is an apology) nor a bare "artıyor" (any complaint grows); none of
    # them is a red flag, and each told value is still confirmed by a yes/no told-check.
    "ha_morning_worse": tuple(("sabah", word) for word in ("kotu", "beter", "fazla", "siddet", "art")),
    "ha_progressive": _HA_PROGRESSIVE,
    "ha_vomiting": (("kusuy",), ("kust",), ("kusma",), ("kusac",), ("kusar",)),
    "ha_visual": _HA_VISUAL,
    # Sim review r13 M8: dizziness or a blackout on standing up ("kalkınca da başım dönüyor biraz",
    # "ayağa kalkınca gözüm kararıyor") is the gastroenterology pack's orthostatic red flag ("ayağa
    # kalkınca bayılacak gibi oldunuz mu?", ``ddx_abdominal_pain.yaml``). A red flag the cue fill may
    # name (``narrative_fill.CUE_RED_FLAGS``): its fact stays urgent and is asked directly, as a check.
    "abd_faint": tuple(("kalk", verb) for verb in ("don", "karar", "bayil", "bayila")),
    "leg_swelling": _LEG_SWELLING,
    # Site test 2026-12-22, finding 3: coughing blood told in the story is a told red flag
    # (``narrative_fill.CUE_RED_FLAGS``): asked directly and first as a check, never an answer (P2).
    "coughing_blood": _COUGHING_BLOOD,
}

#: Red-flag mentions the reply reader (``understand``) takes as the patient affirming the flag, beside
#: the department decision table's alert cues (``ItemTerms.cues``), which it always uses too: stems
#: that must all occur in one clause, in any order (sim review r5, R5-C1). Black or tarry stool is
#: melena: "dışkım siyahtı", "kakam kapkaraydı", "kömür gibi", "katran gibi", "simsiyah". Never shown
#: to the patient; they only keep a red flag from being read as "no".
RED_FLAG_CUES: dict[str, tuple[tuple[str, ...], ...]] = {
    "blood_vomit_stool": (
        ("siyah",),
        ("simsiyah",),
        ("kapkara",),
        ("katran",),
        ("komur",),
        ("kara", "diski"),
        ("kara", "kaka"),
    ),
}

#: Sim review r23 C2: red flags said with a negated verb that is the symptom itself, never a denial. The
#: baby not moving: "hiç kıpırdamıyo", "bebek oynamıyor", "hareket etmiyor", "tekme atmıyor", "bebeği
#: hissetmiyorum". Stems that must all occur in one clause, in any order; negative forms only (present,
#: past, aorist): "oynuyor", "kıpırdıyor" and the noun "oynaması" start with none of these. A clause that
#: says one, not denied after it, is a checked yes whatever the reading was (``understand``); the item's
#: other readings are unchanged.
NEGATED_SYMPTOM_CUES: dict[str, tuple[tuple[str, ...], ...]] = {
    "preg_reduced_movements": (
        # Pack revision 20 (review of the build): "kımıldamıyor" beside "kıpırdamıyor" and "oynamıyor".
        *(
            (f"{verb}{neg}",)
            # Pack revision 21 (review of the build): the spoken "gıpırdamıyo"; "tekmelemiyor".
            for verb in ("kipirdam", "oynam", "kimildam", "gipirdam")
            for neg in ("iyo", "iyi", "ad", "az", "iy")
        ),
        *((f"tekmelem{neg}",) for neg in ("iyo", "ed", "ez", "iy")),
        *(("hareket", f"hisse{neg}") for neg in ("tmiyo", "tmed", "demiyo", "demed", "tmiy", "demiy")),
        *(("hareket", f"etm{neg}") for neg in ("iyo", "ed", "ez", "iy")),
        *(("tekme", f"atm{neg}") for neg in ("iyo", "ad", "az", "iy")),
        *(("bebe", f"hisse{neg}") for neg in ("tmiyo", "tmed", "demiyo", "demed", "tmiy", "demiy")),
        # Pack revision 20 (review of the build): the movements said to be fewer or gone, in any tense
        # ("hareketleri çok azaldı", "hareketlerinde azalma var", "hareketleri azalmış"; the signed cue is
        # the two words side by side in the past only) and "hareketsiz". A negated "azal-" ("azalmadı",
        # "azalmıyor") and "azalma yok" deny it (``understand._cue_reading``).
        ("hareket", "azal"),
        ("hareketsiz",),
    ),
}

#: The same said with "yok" ("hareket yok", "bebeğin hareketi yok", "kıpırtı yok"): the exact word, then a
#: "yok" form right after it. Never the question's own words denied ("hareketlerinde azalma yok",
#: "hareket var azalma yok") nor a leading no ("yok hareket ediyor", "yok hareketleri aynı"): those read
#: as they did (review of round 23). Pack revision 20 (review of the build): "az" right before the verb
#: of movement ("az kıpırdıyor", "çok az oynuyor", "az hareket ediyor"): the exact word, so "biraz" and
#: "azalmadı" are none.
NEGATED_SYMPTOM_PHRASES: dict[str, tuple[tuple[frozenset[str], str], ...]] = {
    "preg_reduced_movements": (
        (frozenset({"hareket", "hareketi", "hareketleri"}), "yok"),
        (frozenset({"kipirti", "kipirtisi"}), "yok"),
        (frozenset({"az"}), "kipird"),
        (frozenset({"az"}), "kimild"),
        (frozenset({"az"}), "oynu"),
        (frozenset({"az"}), "hareket"),
        (frozenset({"az"}), "tekme"),  # pack revision 21 (review of the build): "çok az tekme atıyor"
        (frozenset({"az"}), "gipird"),
    ),
}

#: Pack revision 20 (review of the build): what only a reply to the item's own question says. The question
#: names the baby, so the reply need not: "hissetmiyorum", "hissetmedim bugün", "durdu tamamen", "yok
#: azaldı" (a no word before it is no denial of it), "oynuyor ama eskisi gibi değil". Read like
#: :data:`NEGATED_SYMPTOM_CUES` (a checked yes), never in a story.
REPLY_SYMPTOM_CUES: dict[str, tuple[tuple[str, ...], ...]] = {
    "preg_reduced_movements": (
        *((f"hisse{neg}",) for neg in ("tmiyo", "tmed", "demiyo", "demed", "tmiy", "demiy")),
        ("durdu",),
        ("azaldi",),
        ("azalmis",),
        ("azaliyo",),
        ("eskisi", "gibi", "degil"),
    ),
    # Pack revision 21 (review of the build, N1): "Vajinanızdan su gibi bir sıvı geliyor mu?" answered
    # with a wetness after a no ("yok ama iç çamaşırım ıslak", "yok sadece biraz ıslaklık", "pedim
    # ıslanıyor"): an unsure reply on a red flag is a checked yes, never the no it read as. "ıslak değil",
    # "ıslaklık yok" still deny it.
    "preg_fluid_leak": (("islak",), ("islan",)),
    # Pack revision 21 (review of the build, N2): "Son günlerde nefes açıcı (kurtarıcı) spreyinizin etkisi
    # azaldı mı?" names the reliever, so a reply says only what the signed reliever rows say after the
    # name: "yetmiyor", "hiç etki etmiyor", "işe yaramadı", "rahatlatmıyor", "etkisi azaldı", "faydası
    # olmuyor", "fayda görmüyorum", "etkisiz". The negated verb is the finding (it read as a confident
    # no). Every predicate of the two signed rows (``test_signoff_r21_review``), their past and aorist,
    # and what patients say for the same: "kâr etmiyor", "etkisi kalmadı", "eskisi gibi değil", "tutmuyor",
    # "rahatlamıyorum", "geçmiyor". Replies only, never the story (the signed rows read the story).
    "reliever_failing": (
        *(("ise", f"yara{neg}") for neg in ("mi", "mad", "maz")),
        *((noun, f"et{neg}") for noun in ("etki", "fayda", "kar") for neg in ("mi", "med", "mez")),
        *((f"{verb}{neg}",) for verb in ("ac", "rahatlat", "rahatla") for neg in ("mi", "mad", "maz")),
        *((f"{verb}{neg}",) for verb in ("yet", "gec") for neg in ("mi", "med", "mez")),
        *(("fayda", f"{verb}{neg}") for verb in ("ver", "gor") for neg in ("mi", "mu", "med", "mez")),
        *(("faydasi", tail) for tail in ("olmu", "olmad", "olmaz", "yok", "kalmad")),
        *(("etkisi", tail) for tail in ("azal", "kalmad", "kalmiy", "yok", "gecti", "bitti")),
        ("etkisini", "kaybet"),
        ("etkisiz",),
        ("tutmu",),
        ("azaldi",),
        ("azalmis",),
        ("azaliyo",),
        ("eskisi", "gibi", "degil"),
        ("eskisi", "kadar", "degil"),
    ),
    # Review of revision 22 (SC4): "Dinlenirken de nefes darlığınız var mı?" answered "konuşurken yetmiyor",
    # "konuşunca yetmiyor": the breath not enough for speech (the signed SC4 row without "nefes"); the
    # negated verb is the finding. A checked yes.
    "breathless_at_rest": tuple(
        (when, f"yet{neg}") for when in ("konusurken", "konusunca") for neg in ("mi", "med", "mez")
    ),
    # Pack revision 22 (sign-off item SC2, sim review r24): "Son bir günde her zamankinden çok daha az idrar
    # mı yapıyorsunuz?" (urology ``uro_low_urine``, internal medicine ``low_urine``) answered with no urine
    # at all ("hiç yapmadı sabahtan beri", "hiç gelmedi", "hiç çıkmadı") read as a checked no: the negated
    # verb is the finding. Also "çok az", "damla damla", "azaldı", "pek yapmadım", "idrar yapmadım",
    # "yapamıyorum". A checked yes.
    **{
        item: (
            *(("hic", f"{verb}{neg}") for verb in ("yap", "cik") for neg in ("mad", "miy", "maz")),
            *(("hic", f"gel{neg}") for neg in ("med", "miy", "mez")),
            *(("pek", f"{verb}{neg}") for verb in ("yap", "cik") for neg in ("mad", "miy")),
            *(("pek", f"gel{neg}") for neg in ("med", "miy")),
            *((noun, f"yap{neg}") for noun in ("idrar", "cis") for neg in ("mad", "miy", "maz")),
            # Cannot pass urine at all ("idrar yapamıyorum", "yapamadım"): no less than the finding.
            *((f"yapam{neg}",) for neg in ("iyo", "iy", "ad")),
            ("cok", "az"),
            ("damla", "damla"),
            ("azaldi",),
            ("azalmis",),
            ("azaliyo",),
        )
        for item in ("uro_low_urine", "low_urine")
    },
}


@dataclass(frozen=True)
class ReplyUnsure:
    """Pack revision 21 (review of the build, N4): the replies to a red flag's own question the reader
    reads against what they read as before, each a checked reading (the patient confirms it):

    * ``none_at_all``: the whole reply (fillers aside) is the symptom at its extreme ("hiç yok": no
      movement at all), a yes;
    * ``less``: a word of less after a contrast word ("yok ama bugün biraz *az* gibi"), a yes; never
      before "önce" ("az önce tekmeledi": a moment ago) or "değil";
    * ``unsure``: the patient did not notice ("fark etmedim", "dikkat etmedim"), an "I don't know";
    * ``fine`` / ``fine_words``: the reply is only the finding's opposite ("hareket ediyor", "normal
      hareket ediyor"), with nothing but these words beside it, a no."""

    none_at_all: tuple[str, ...]
    less: frozenset[str]
    unsure: tuple[tuple[str, ...], ...]
    fine: tuple[str, ...]
    fine_after: dict[str, tuple[str, ...]]
    fine_words: frozenset[str]
    #: Pack revision 22 (sign-off item SC2): a word one of which a "fine" reply must say ("normal yapıyo"
    #: is a no; a bare "yapıyorum" echoes the question and is not read here). Empty: none needed.
    fine_needs: frozenset[str] = frozenset()


REPLY_UNSURE: dict[str, ReplyUnsure] = {
    "preg_reduced_movements": ReplyUnsure(
        none_at_all=("hic", "yok"),
        less=frozenset({"az", "azcik", "azicik"}),
        unsure=tuple((w, f"etm{neg}") for w in ("fark", "dikkat") for neg in ("ed", "iyo", "iy")),
        fine=("kipirdi", "kimildi", "oynuyo", "oynadi", "tekmeliyo", "tekmeledi", "tekmeliy"),
        fine_after={"hareket": ("ediyo", "ediy", "etti", "eder"), "tekme": ("atiyo", "atti")},
        fine_words=frozenset(
            "normal iyi gayet guzel her zamanki gibi hep hala bebek bebegim bebem cok de da simdi suan bugun "
            "rahat bol aktif hayir yok yoo".split()
        ),
    ),
    # Pack revision 22 (sign-off item SC2, sim review r24): the reduced-urine question. "normal yapıyo",
    # "idrarım normal geliyor", "her zamanki gibi yapıyorum" read as a checked yes (the question's verb);
    # they say the output is as usual: a checked no. "hiç yok" (no urine at all) and "yapıyorum ama az" are
    # a yes. A no needs "normal" or "her zamanki gibi" ("yapıyorum" alone is not read here).
    **{
        item: ReplyUnsure(
            none_at_all=("hic", "yok"),
            less=frozenset({"az", "azcik", "azicik"}),
            # Review of revision 22: "dikkat etmedim", "fark etmedim": not noticed, unknown, never a no.
            unsure=tuple((w, f"etm{neg}") for w in ("fark", "dikkat") for neg in ("ed", "iyo", "iy")),
            fine=("yapiyo", "yapiyor", "yapiyom", "yapabiliyo", "yapti", "geliyo", "geldi", "cikiyo"),
            fine_after={},
            fine_words=frozenset(
                "normal gayet her zamanki gibi gunluk hep yine idrar idrarim idrari cis cisim cisi tuvalete "
                "de da simdi bugun rahat iyi hayir yok yoo".split()
            ),
            fine_needs=frozenset({"normal", "zamanki"}),
        )
        for item in ("uro_low_urine", "low_urine")
    },
}

#: Pack revision 20 (review of the build): the story's own second layer for a red flag whose signed table
#: cues are verb stems of one tense (kadın doğum's movement row: "kipirdami", "hareket etmi"). A story
#: clause that says one of :data:`NEGATED_SYMPTOM_CUES` / :data:`NEGATED_SYMPTOM_PHRASES` tells the flag
#: (a pending "yes": asked first, staff alerted, never triage) when the clause names the unborn baby (a
#: word that starts with one of the first stems) or the story says the pregnancy (the second), and the
#: verb of movement is not the patient's own ("yerimden kıpırdamadım": the third, first-person endings).
#: Pack revision 21 (N4): the signed movement cues now need the baby in their own sentence, so the baby
#: named anywhere in the story counts like the pregnancy ("bebeğim 32 haftalık. dünden beri hiç oynamıyo"
#: keeps its alert); the patient's own movement still tells nothing.
STORY_SYMPTOM_CONTEXT: dict[str, tuple[tuple[str, ...], tuple[str, ...], tuple[str, ...]]] = {
    "preg_reduced_movements": (
        ("bebe",),
        ("hamile", "gebe", "bebe"),
        ("kipirdam", "oynam", "kimildam", "etm", "atm", "gipirdam", "tekmelem"),
    ),
}

#: Reassurance an item's question is answered by (sim review r9, C2): stems matched as word starts, all
#: in one clause and in this order. After a no word, "yok ama uyanıyor" (the child wakes up) or "yok sadece
#: normal görüyorum" says the item is fine, never that it is there: a checked no, unless the same clause
#: says one of the flag's own cues ("çok uykulu", "uyanmıyor"). Affirmative forms only: "uyanmıyor" and
#: "uyandırmak zor" start with none of these.
REASSURE_CUES: dict[str, tuple[tuple[str, ...], ...]] = {
    # Never "normal" as a stem: "normalden çok uyuyor" (sleeps more than usual) is the flag itself.
    "child_lethargy": (("uyaniy",), ("uyaniyo",), ("oynuy",), ("oyun", "oyn"), ("tepki", "ver")),
    "vision_change": (("normal", "gor"), ("iyi", "gor"), ("net", "gor"), ("rahat", "gor")),
    "drowsy_confused": (("kafa", "yerinde"), ("kafam", "yerinde")),
}

#: Items that guard a red flag (sim review r12, C3): the items a red-flag protection (a pack's
#: ``protected`` row) keeps in the session and the gates its ``when`` reads: the raised-pressure questions
#: of ``content/packs/ddx_headache.yaml`` and their gates, the periods of ``ddx_abdominal_pain.yaml``.
#: A hedged "no" ("bilmiyorum. yok galiba", "sanmıyorum") is never kept on one of these, nor on a red
#: flag: the reader gives "unknown" (checked). A test checks this set against those ``protected`` rows.
RED_FLAG_GUARDS = frozenset(
    {
        "ha_wakes_from_sleep",
        "ha_positional",
        "ha_valsalva",
        "ha_progressive",
        "ha_pattern_change",
        "ha_morning_worse",
        "ha_vomiting",
        "ha_visual",
        # Pack revision 16 (sign-off item 2): nausea joins the raised-pressure set.
        "ha_nausea",
        "periods_stopped",
    }
)

#: A fire simile (sim review r12, M6): "ateş gibi yanıyor" (burning like fire), "ateş ateş yanıyor" is
#: a burning, never a fever. Folded words; a burning verb ("yan-", "yak-") within two words after it.
_SIMILE_AFTER = frozenset({"gibi", "ates"})
_BURNING = ("yan", "yak")
#: Sim review r13 M1: a burning verb form said before "ateş gibi" ("yanıyor", "yakıyor", "yanar", "yandı").
_BURNING_VERB = re.compile(r"^ya[nk](?:[iu]y|[ae]r|[dt][iu]|[iu]p|m[ae]|[ae]c)\w*$")


def fever_simile_spans(words: Sequence[str]) -> list[tuple[int, int]]:
    """(start, end) of each "ateş gibi" / "ateş ateş" said before a burning verb in ``words`` (folded
    tokens), or "ateş gibi" said after one (r13 M1): those words name no fever (``M6``)."""
    out: list[tuple[int, int]] = []
    for k, w in enumerate(words[:-1]):
        if w != "ates" or words[k + 1] not in _SIMILE_AFTER:
            continue
        if any(v.startswith(_BURNING) for v in words[k + 2 : k + 4]):
            out.append((k, k + 2))
        elif words[k + 1] == "gibi" and any(_BURNING_VERB.match(v) for v in words[max(0, k - 2) : k]):
            # Sim review r13 M1: the burning verb first, the simile after ("kaburganın altı yanıyor, ateş
            # gibi", "yakıyor ateş gibi"); a verb form only, so "yanımda" (beside me) is none.
            out.append((k, k + 2))
    return out


#: Items asked as "… did not go with rest?" (sim review r9, M2/M8): relief said with rest ("durunca
#: geçiyor", "dinlenince azalıyor", "bir iki dakkada geçiyi") is a checked no, unless the reply also says
#: a yes word, a relief that fails ("geçmedi"), one of the flag's own findings or a long time ("yarım
#: saat", "20 dakika", "uzun"). A code guard: the decision tables are not changed.
RELIEF_NO_ITEMS = frozenset({"cp_breathless_rest", "cp_rest_20min"})
#: The rest or the short time the relief must be said with ("durunca", "dinlenince", "oturunca", "bir iki
#: dakkada"): a bare "geçti" says nothing of rest.
RELIEF_CONTEXT_STEMS: tuple[str, ...] = (
    "durunca", "durdug", "durup", "durur", "dinlen", "oturunca", "oturdug", "oturup", "dakika", "dakka", "dk",
)  # fmt: skip

#: Body parts and complaints that are plainly another topic beside a no (sim review r9, M8): "hayır. ama
#: ağız çok kurumak" to the fast-breathing flag is a checked no about breathing plus another complaint,
#: not a reason to ask again. Folded word starts (``bel`` exact words only, never "belki"). A word that
#: shares its first three letters with the item's labels, question or alert cues is never another topic
#: (the reader checks), so "ağzım kaydı" stays the one-sided weakness cue.
OTHER_TOPIC_STEMS: tuple[str, ...] = (
    "agiz", "agz", "bogaz", "mide", "karin", "karn", "sirt", "diz", "kulak", "kulag", "burun", "burn",
    "cilt", "deri", "istah", "idrar", "kasin", "oksur", "ishal", "kabiz", "hapsir", "uyku", "uykum",
)  # fmt: skip
OTHER_TOPIC_WORDS = frozenset({"bel", "belim", "belimde", "belde"})
#: Alarm words that are never "another topic" beside a no, whatever the item (folded word starts): a
#: drooping mouth ("ağzım kaydı", "çarpıldı"), numbness, paralysis, a limb that will not hold, speech,
#: blood, black stool, breath, fainting, fits, a stiff neck, the chest.
ALARM_STEMS: tuple[str, ...] = (
    "kay", "carpil", "egril", "uyus", "felc", "inme", "tutm", "tutam", "konus", "pelte", "kan", "siyah",
    "kara", "nefes", "bayil", "kasil", "havale", "sert", "kaskati", "gogus", "gogs", "sikis", "bulan",
)  # fmt: skip

#: Items whose "yes" needs one of these cues in the clause it was read from (sim review r8, F6): stems
#: matched as word starts, all in one clause and in this order. "Aşırı uyku hâli ya da kafa
#: karışıklığı" is drowsiness or confusion, never sleeplessness or fatigue: "uyku mafi. hep yorgun ben"
#: (P7) closed the story as a red flag. "uyku yok", "uykusuz", "uyuyamıyorum", "yorgun" hold none of
#: these. A code guard: the decision tables are not changed. Used by the extraction guards
#: (services/inference ``lanes/guards.py``) and the booth before a story fact is kept or closes the
#: story on a red flag.
YES_CUES: dict[str, tuple[tuple[str, ...], ...]] = {
    "drowsy_confused": (
        ("uykulu",),
        ("uyukl",),
        ("uyandiram",),
        ("uyandirilam",),
        ("uyanmi",),  # "uyanmıyor": will not wake
        ("kafa", "karis"),
        ("kafam", "karis"),
        ("kafasi", "karis"),
        ("bilinc", "bulan"),
        ("bilinc", "kapan"),
        # Sim review r22 C1: the signed dahiliye alert cues (pack revision 17, sign-off item 6) "saçmalıyor"
        # and "tanımıyor", in any spoken form ("sacmaliyo", "tanimiyo"): the story's told fact is kept.
        ("sacmal",),
        ("tanimiyo",),
        ("saskin",),
        ("ne", "yaptig", "bilm"),
        ("ne", "dedig", "bilm"),
        ("sleepy",),
        ("drowsy",),
        ("confus",),
        ("disorient",),
        ("сонлив",),
        ("спутан",),
        ("заторможен",),
        ("نعس",),
        ("مشوش",),
        ("ارتباك",),
    ),
}

# Clause breaks for ``yes_cue_missing`` (the same as ``item_mentions.CLAUSE``, which imports this module).
_CUE_CLAUSE = re.compile(r"[.;!?,\n:]+|\b(?:ama|fakat|ancak|lakin|yalniz|but|however|но|однако)\b|لكن")


def _cue_in(stems: Sequence[str], words: Sequence[str]) -> bool:
    k = 0
    for w in words:
        if k < len(stems) and w.startswith(stems[k]):
            k += 1
    return k == len(stems)


def yes_cue_missing(item_id: str, value: object, text: str, spans: Sequence[tuple[int, int]]) -> bool:
    """Is ``value`` a "yes" on an item of :data:`YES_CUES` with none of its cues in the clauses of
    ``text`` that the ``spans`` touch (the whole text when there is no span inside it)? Then the fact
    is dropped (the item is asked later, a red flag first). Any other value or item: False."""
    cues = YES_CUES.get(item_id)
    if cues is None or value != "yes":
        return False
    folded = fold(text)
    pieces: list[str] = []
    pos = 0
    for sep in [*_CUE_CLAUSE.finditer(folded), None]:
        end = sep.start() if sep else len(folded)
        if any(a < end and pos < b for a, b in spans) and folded[pos:end].strip():
            pieces.append(folded[pos:end])
        pos = sep.end() if sep else end
    if len(folded) != len(text) or not pieces:
        pieces = [folded]
    return not any(_cue_in(stems, _tokens(piece)) for piece in pieces for stems in cues)


# Turkish verbal-noun and abstract-noun endings: "Kusma" is said "kustum", "Şişlik" "şişti".
_DERIVATION = re.compile(r"(?:masi|mesi|ma|me|lik|luk)$")


def _stem(token: str) -> str | None:
    stem = _DERIVATION.sub("", token)
    return stem if stem != token and len(stem) >= 3 else None


def term_lists(item_id: str, labels: Sequence[str]) -> list[tuple[list[str], int, bool]]:
    """(tokens, weight, prefix) per way of naming the item. ``prefix``: stems matched as word starts."""
    out: list[tuple[list[str], int, bool]] = []
    for label in labels:
        toks = [t for t in _content(label) if len(t) >= 3 and t not in LABEL_TIME_WORDS]
        if toks:
            out.append((toks, 10 + len(toks), False))
        if len(toks) > 2:  # a phrase inside a long label: "baş ağrısı" of "Ani … baş ağrısı"
            out += [(list(pair), 2, False) for pair in zip(toks, toks[1:], strict=False)]
        distinct = [t for t in toks if len(t) >= 4 and t not in GENERIC_LABEL_WORDS]
        out += [([t], 1, False) for t in distinct]
        out += [([stem], 1, True) for t in distinct if (stem := _stem(t))]
    out += [(list(s), 1 + len(s), True) for s in ITEM_SYNONYMS.get(item_id, ())]
    return out


def _stem_in(stem: str, words: Sequence[str]) -> bool:
    return any(w.startswith(stem) for w in words)


def term_score(item_id: str, labels: Sequence[str], words: Sequence[str]) -> int:
    """How well ``words`` (folded tokens) name the item: 0 when no term of it occurs."""
    best = 0
    for toks, weight, prefix in term_lists(item_id, labels):
        hit = all(_stem_in(t, words) for t in toks) if prefix else _has(toks, words)
        if hit:
            best = max(best, weight)
    return best


def term_word(item_id: str, labels: Sequence[str], word: str) -> bool:
    """Is ``word`` alone (a folded token) one word of an item term? A distinct label word, its verb stem
    ("uyuşma" → "uyuşuyor"), or a one-stem synonym ("sıkışıyor" for chest pain). Generic label words
    ("ağrı") never count alone."""
    for toks, _weight, prefix in term_lists(item_id, labels):
        if len(toks) != 1:
            continue
        if prefix:
            if word.startswith(toks[0]):
                return True
        elif toks[0] not in GENERIC_LABEL_WORDS and _has(toks, [word]):
            return True
    return False
