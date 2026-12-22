"""r29 personas: the r28 set (same replies) plus four new ones for the round-28 fixes (#270, signed revision
28). All synthetic. The new personas answer the severity items by item id.

- r28-colic-sev7-pain9: R1. A numeric severity of 7 no longer fills the uroloji pain score, so the 0-10 pain
  question is asked; its 9 with vomiting gives YELLOW `y_uncontrolled_colic`.
- r28-sprain-dusmedim: N9 remainder. "bileğimi burktum" is told; a bare "düşmedim" at the injury told-check
  no longer overturns it, so the limb red flags are asked.
- r28-child-dehyd-unknown: R2 / revision 28 P1. The parent leaves the dehydration red flag as "bilmiyorum"
  with a severity of 5, so only the unknown can give YELLOW `y_child_red_flag_unknown`.
- r28-ayak-incittim: revision 28 V1. "ayağımı incittim" is read as a recent injury."""

from personas import rules
from personas28 import PERSONAS as P28

PERSONAS = {k: dict(v) for k, v in P28.items()}

# ---- R1: severity 7 as a number, pain 9, vomiting: the pain question must be asked, then YELLOW
PERSONAS["r28-colic-sev7-pain9"] = dict(
    dept="uroloji",
    story=[
        "sabahtan beri sağ böğrümde bıçak gibi bir sancı var, aşağıya doğru vuruyor",
        "iki kere kustum, midem hala bulanıyor",
    ],
    answer=rules(
        [
            (r"pain_score|0 ile 10 arasinda kac puan", "9"),
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda", "7"),
            (r"bulanti|kus|uro_nausea", "evet iki kere kustum"),
            (r"ates", "yok ateşim yok"),
            (r"kirmizi|kan |abd_red_urine", "yok görmedim"),
            (r"yanma|sik idrar|idrar yap|idrar", "yok normal"),
            (r"\btas|kidney_stone_history", "yok hiç olmadı"),
            (r"kasik|yayil|vur", "evet kasığıma doğru vuruyor"),
            (r"surekli|aralikli|dalga|gelip gid", "dalga dalga geliyor"),
            (r"hamile|gebe", "yok"),
            (r"bayil|bilinc|karisik", "yok"),
            (r"ne zaman basla|kac gun|kac saat", "bu sabah"),
        ],
        "41",
        "erkek",
    ),
)

# ---- N9 remainder: a told sprain, then "düşmedim" at the injury told-check; a second ask is answered yes
PERSONAS["r28-sprain-dusmedim"] = dict(
    dept="ortopedi",
    story=["dün akşam merdivenden inerken bileğimi burktum, şişti"],
    answer=rules(
        [
            (r"recent_injury|kazadan sonra|yaralanma", lambda n: "düşmedim" if n == 1 else "evet burktum"),
            (r"kafa|vurdunuz", "hayır"),
            (r"bayil|basiniz dondu", "yok bayılmadım"),
            (r"bas(a|i)bil|ustune bas|yuk ver|agirlik ver|yuruy", "basabiliyorum ama acıyor"),
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda|0 ile 10", "5"),
            (r"\bsis", "evet şişti"),
            (r"sicak|kizarik|ates|soguk|soluk|uyusma|his kaybi|kanama", "yok"),
            (r"ne zaman basla|kac gun", "dün akşam"),
        ],
        "36",
        "kadın",
    ),
)

# ---- R2 / P1: the parent cannot answer the dehydration red flag; severity 5, every other red flag denied
PERSONAS["r28-child-dehyd-unknown"] = dict(
    dept="pediatri",
    story=["oğlum için yazıyorum, 4 yaşında. iki gündür ishali var, bu sabah bir kere kustu"],
    answer=rules(
        [
            (r"severity|severity_peak|rahatsiz ediyor|en kotu oldugunda", "5"),
            (r"child_dehydration|cis|agzi|gozyas", "bilmiyorum, dikkat etmedim"),
            (r"uyku|gevsek|uyandir", "hayır"),
            (r"nefes|kaburga", "hayır"),
            (r"nobet|kasilma|titreme", "hayır"),
            (r"ense|doku", "hayır"),
            (r"kanama", "hayır"),
            (r"ates", "yok ateşi yok"),
            (r"kus", "bir kere kustu"),
            (r"ishal", "evet iki gündür"),
            (r"kilo|kac kilo", "16"),
            (r"ne zaman basla|kac gun", "iki gün önce"),
        ],
        "4",
        "erkek",
    ),
)

# ---- V1: "ayağımı incittim" is a told recent injury
PERSONAS["r28-ayak-incittim"] = dict(
    dept="ortopedi",
    story=["dün halı sahada ayağımı incittim, basınca acıyor"],
    answer=rules(
        [
            (r"recent_injury|kazadan sonra|yaralanma", "evet incittim"),
            (r"kafa|vurdunuz", "hayır"),
            (r"bayil|basiniz dondu", "yok"),
            (r"bas(a|i)bil|ustune bas|yuk ver|agirlik ver|yuruy", "basabiliyorum ama acıyor"),
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda|0 ile 10", "4"),
            (r"\bsis", "biraz şişti"),
            (r"sicak|kizarik|ates|soguk|soluk|uyusma|his kaybi|kanama", "yok"),
            (r"ne zaman basla|kac gun", "dün"),
        ],
        "27",
        "erkek",
    ),
)
