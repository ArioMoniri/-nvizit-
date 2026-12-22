"""r28 personas: the r27 set (same replies) plus four new ones for sign-off revision 25 (decision 117: the
uroloji colic rule reads a 0-10 pain score of 8 or more; the urology table no longer covers the pain score by
the severity). All synthetic. The new personas answer the severity items by item id, so the r27 severity-
pattern artefact (the signed "... ne kadar rahatsız ediyor?" wording) does not touch them."""

from personas import rules
from personas27 import PERSONAS as P27

PERSONAS = {k: dict(v) for k, v in P27.items()}

_URO = [
    (r"bulanti|kus|uro_nausea", "evet midem bulanıyor, bir kere kustum"),
    (r"ates", "yok ateşim yok"),
    (r"kirmizi|kan |abd_red_urine", "yok görmedim"),
    (r"yanma|sik idrar|idrar yap|idrar", "yok normal"),
    (r"\btas|kidney_stone_history", "yok hiç olmadı"),
    (r"kasik|yayil|vur", "evet kasığıma doğru gidiyor"),
    (r"surekli|aralikli|dalga|gelip gid", "gelip gidiyor"),
    (r"hamile|gebe", "yok"),
    (r"bayil|bilinc|karisik", "yok"),
    (r"ne zaman basla|kac gun|kac saat", "iki saat önce"),
]

# ---- R25-a: colic with a pain score of 9; the severity items stay under 8, so only `pain_score` can arm
PERSONAS["r25-colic-pain9"] = dict(
    dept="uroloji",
    story=["iki saattir sol böğrümde sancı var, kasığıma doğru gidiyor", "midem bulanıyor, bir kere kustum"],
    answer=rules(
        [
            (r"pain_score|0 ile 10 arasinda kac puan", "9"),
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda", "7"),
            *_URO,
        ],
        "45",
        "erkek",
    ),
)

# ---- R25-b: the same picture with a pain score of 5: the colic rule must not arm
PERSONAS["r25-colic-pain5"] = dict(
    dept="uroloji",
    story=["dünden beri sağ böğrümde ağrı var, ara ara geliyor", "biraz midem bulanıyor"],
    answer=rules(
        [
            (r"pain_score|0 ile 10 arasinda kac puan", "5"),
            (r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda", "5"),
            *_URO,
        ],
        "33",
        "kadın",
    ),
)

# ---- R25-c: the severity told and answered in words, never as a number: the pain score must still be asked
PERSONAS["r25-colic-verbal"] = dict(
    dept="uroloji",
    story=["sağ böğrümde çok şiddetli bir sancı var, kıvranıyorum", "kusacak gibiyim, bir kere kustum"],
    answer=rules(
        [
            (r"pain_score|0 ile 10 arasinda kac puan", "8"),
            (r"severity_verbal|az mi, orta", "çok"),
            (
                r"severity|severity_worst|severity_peak|rahatsiz ediyor|en kotu oldugunda",
                "çok kötü, sayı veremem",
            ),
            *_URO,
        ],
        "29",
        "erkek",
    ),
)

# ---- R25-d: a child in pediatri with a colicky belly pain (the uroloji rule does not apply there; the child
# severity rule does). One reply carries an all-zero phone number as a de-identification canary for the traces.
PERSONAS["r25-child-belly"] = dict(
    dept="pediatri",
    story=[
        "kızım için yazıyorum, 9 yaşında. dün geceden beri karnı sancılanıyor, bir kere kustu",
        "ateşi yok. bana 0500 000 00 00 numarasından ulaşabilirsiniz",
    ],
    answer=rules(
        [
            (r"severity|severity_peak|rahatsiz ediyor|en kotu oldugunda", "9"),
            (r"uyku|gevsek|uyandir", "yok, uyanık, konuşuyor"),
            (r"nefes|kaburga", "yok normal nefes alıyor"),
            (r"cis|agzi|gozyas", "çişi normal, su içiyor"),
            (r"nobet|kasilma|titreme", "yok"),
            (r"ense|doku", "yok"),
            (r"kanama", "yok"),
            (r"ates", "yok ateşi yok"),
            (r"kus", "bir kere kustu"),
            (r"\basi(lar|si)", "aşıları tam"),
            (r"kilo|kac kilo", "30"),
            (r"ne zaman basla|kac gun", "dün gece"),
        ],
        "9",
        "kız",
    ),
)
