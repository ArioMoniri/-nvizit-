"""Word stems that name a pack item in the patient's own (folded, often ASCII) Turkish.

One table for two deterministic readers: the extraction lane's guards (an extracted "yes" needs an item
term in its quote; ``services/inference`` ``lanes/guards.py``) and the API's cue fill
(:func:`onvizit_protocols.narrative_fill.cue_facts_from_narrative`), which turns a stricter subset,
:data:`CUE_STEMS`, into pending story facts the patient checks (P2). Stems are folded
(``answer_support.fold``) and matched as word starts; all stems of one entry must occur.
"""

from __future__ import annotations

__all__ = ["CUE_STEMS", "ITEM_STEMS"]

# Keyed by item id (booth packs and the eval catalogues).
ITEM_STEMS: dict[str, tuple[tuple[str, ...], ...]] = {
    "dizziness": (("donu",), ("donme",), ("donuy",), ("sersem",), ("dizzy",)),
    "headache_present": (("bas", "agri"), ("bas", "catl"), ("migren",)),
    "headache": (("bas", "agri"), ("bas", "catl"), ("migren",)),
    "headache_sudden_onset": (("bas", "agri"), ("bas", "catl")),
    "worst_headache": (("bas", "agri"), ("bas", "catl")),
    "chest_pain_exertional": (("merdiven",), ("yuru",), ("efor",), ("yokus",), ("kos",), ("hareket",)),
    "hemoptysis": (("kan", "balgam"), ("kan", "tukur"), ("kanli",)),
    "trauma_history": (("dus",), ("darbe",), ("carp",), ("burk",), ("ters",), ("kaza",), ("incin",)),
    "movement_limitation": (("kaldir",), ("hareket",), ("oynat",), ("bukem",), ("donemiy",), ("acam",)),
    "chest_pain_present": (("gogs",), ("gogus",), ("bagr",), ("bogr",), ("sikis",)),
    "chest_pain": (("gogs",), ("bagr",), ("bogr",), ("sikis",)),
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
    "sudden_one_side_weakness": (("gucsuz",), ("uyus",), ("tutmad",), ("tutamad",), ("kuvvet",)),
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
    "smoking": (("sigara",),),
    "leg_weakness": (("uyus",), ("gucsuz",), ("kuvvetsiz",), ("dermansiz",)),
    "numbness_tingling": (("uyus",), ("karincalan",)),
    "child_lethargy": (("uyku",), ("uyan",), ("gevsek",)),
    "child_breathing_difficulty": (("nefes",),),
}

#: Stems that alone (no negation in the clause) make a story turn a pending "yes" for an item that
#: gates a module or a rule, when extraction produced nothing for it (sim review r2 M4). Stricter than
#: :data:`ITEM_STEMS`: a bare "sıkışıyor" or "tuvalet" says too little to fill a fact on its own.
CUE_STEMS: dict[str, tuple[tuple[str, ...], ...]] = {
    "chest_pain_present": (("gogs",), ("gogus",), ("bagr",), ("bogr",)),
    "smoking": (("sigara",),),
    "leg_weakness": (
        ("bacak", "uyus"),
        ("bacag", "uyus"),
        ("ayak", "uyus"),
        ("ayag", "uyus"),
        ("bacak", "gucsuz"),
        ("bacag", "gucsuz"),
        ("ayak", "gucsuz"),
        ("ayag", "gucsuz"),
    ),
    "numbness_tingling": (("karincalan",), ("uyus",)),
    "urination_change": (
        ("tuvalet", "cok"),
        ("tuvalet", "sik"),
        ("tuvalet", "gece"),
        ("idrar", "cok"),
        ("idrar", "sik"),
        ("idrar", "yan"),
        ("cis", "cok"),
        ("cis", "sik"),
        ("cis", "yan"),
        ("gece", "kalk"),
    ),
}
