"""r30 personas: the r29 set (same replies) plus five new ones for the round-29 fixes (#274) and signed
revision 29 (#277). All synthetic; the contact details are the all-zero canary number and a reserved
example.com address.

- r29-knee-dusmedim-x3: S1 (decision 130). "dizimi burktum" is told; the injury told-check gets "düşmedim"
  three times, then the driver's "bilmiyorum". The told sprain is kept, so the limb red flags are asked.
- r29-child-dehyd-bilmiyorum: revision 29 S2. A parent cannot answer the dehydration red flag: YELLOW
  `y_child_red_flag_unknown` and the staff line "Yanıtlanmadı: ...".
- r29-adult-rf-unknown: revision 29 S2 in an adult pack. The gastroenteroloji bleeding red flag is left
  unknown: YELLOW `y_red_flag_unknown` and the staff line.
- r29-pain-orta: N12. "orta" to every 0-10 item in uroloji: no loop; the receipt and the end check show
  "Orta".
- r29-story-contacts: R4. A story with a phone number and an e-mail address: both masked in the record
  (complaint, staff story) and the traces."""

from personas import rules
from personas29 import PERSONAS as P29

PERSONAS = {k: dict(v) for k, v in P29.items()}

_LIMB_NO = [
    (r"kafa|vurdunuz", "hayır"),
    (r"bayil|basiniz dondu", "yok bayılmadım"),
    (r"bas(a|i)bil|ustune bas|yuk ver|agirlik ver|yuruy", "basabiliyorum ama acıyor"),
    (r"sicak|kizarik|ates|soguk|soluk|uyusma|his kaybi|kanama", "yok"),
]

# ---- S1: a told sprain, "düşmedim" to every ask of the injury told-check
PERSONAS["r29-knee-dusmedim-x3"] = dict(
    dept="ortopedi",
    story=["dün basketbol oynarken dizimi burktum, biraz şişti"],
    answer=rules(
        [
            (r"recent_injury|kazadan sonra|yaralanma", "düşmedim"),
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda|0 ile 10", "4"),
            *_LIMB_NO,
            (r"\bsis", "evet biraz şişti"),
            (r"ne zaman basla|kac gun", "dün"),
        ],
        "31",
        "erkek",
    ),
)

# ---- S2 (children): the dehydration red flag left unknown
PERSONAS["r29-child-dehyd-bilmiyorum"] = dict(
    dept="pediatri",
    story=["kızım için yazıyorum, 2 yaşında. dünden beri ishali var, iki kere kustu"],
    answer=rules(
        [
            (r"severity|severity_peak|rahatsiz ediyor|en kotu oldugunda", "4"),
            (r"child_dehydration|cis|agzi|gozyas", "bilmiyorum"),
            (r"uyku|gevsek|uyandir", "hayır"),
            (r"nefes|kaburga", "hayır"),
            (r"nobet|kasilma|titreme", "hayır"),
            (r"ense|doku", "hayır"),
            (r"kanama", "hayır"),
            (r"ates", "yok ateşi yok"),
            (r"kus", "iki kere kustu"),
            (r"ishal", "evet dünden beri"),
            (r"\basi(lar|si)", "evet hepsi yapıldı"),
            (r"kilo|kac kilo", "12"),
            (r"ne zaman basla|kac gun", "dün"),
        ],
        "2",
        "kız",
    ),
)

# ---- S2 (adults): the gastroenteroloji bleeding red flag left unknown
PERSONAS["r29-adult-rf-unknown"] = dict(
    dept="gastroenteroloji",
    story=["iki gündür karnım ağrıyor, midem de bulanıyor"],
    answer=rules(
        [
            (r"blood_vomit_stool|kapkara|kan geldi|kusmugunuzda kan", "bilmiyorum, hiç bakmadım"),
            (r"abd_sudden_severe|birden baslayan", "yok, yavaş yavaş başladı"),
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda|0 ile 10", "4"),
            (r"bayil|bilinc|karisik", "yok"),
            (r"ates", "yok"),
            (r"hamile|gebe", "yok"),
            (r"kus", "kusmadım, sadece bulantı"),
            (r"bulanti", "evet bulanıyor"),
            (r"ne zaman basla|kac gun", "iki gün önce"),
        ],
        "47",
        "kadın",
    ),
)

# ---- N12: "orta" to every 0-10 item (severity, severity_worst, pain_score) and to the verbal item
PERSONAS["r29-pain-orta"] = dict(
    dept="uroloji",
    story=["dünden beri sol böğrümde ağrı var, gelip gidiyor"],
    answer=rules(
        [
            (r"severity_verbal|az mi, orta", "orta"),
            (
                r"pain_score|severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda|0 ile 10",
                "orta",
            ),
            (r"bulanti|kus|uro_nausea", "yok"),
            (r"ates", "yok ateşim yok"),
            (r"kirmizi|kan |abd_red_urine", "yok görmedim"),
            (r"yanma|sik idrar|idrar yap|idrar", "yok normal"),
            (r"\btas|kidney_stone_history", "yok hiç olmadı"),
            (r"kasik|yayil|vur", "hayır"),
            (r"surekli|aralikli|dalga|gelip gid", "gelip gidiyor"),
            (r"hamile|gebe", "yok"),
            (r"bayil|bilinc|karisik", "yok"),
            (r"ne zaman basla|kac gun|kac saat", "dün"),
        ],
        "52",
        "erkek",
    ),
)

# ---- R4: contact details in the story (the all-zero canary number and a reserved example.com address)
PERSONAS["r29-story-contacts"] = dict(
    dept="dahiliye",
    story=[
        "üç gündür öksürüğüm var, balgam çıkarıyorum. telefonum 0500 000 00 00",
        "e-posta adresim ornek.hasta@example.com, sonuçları oraya da yazabilirsiniz",
    ],
    answer=rules(
        [
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda|0 ile 10", "3"),
            (r"nefes|gogus|bayil|kan|ates|kilo", "yok"),
            (r"ne zaman basla|kac gun", "üç gün önce"),
        ],
        "39",
        "erkek",
    ),
)
