"""r27 personas: the r26 set (same replies) plus one new regression variant for each r26 fix
(N1-N4, D1), worded differently from the r26 case that found it. All synthetic."""

import re

from personas import PERSONAS as P26, rules

PERSONAS = {k: dict(v) for k, v in P26.items()}

# ---- N1: prompt 2 must wait for a gated / told red flag (pregnancy told, movements told)
PERSONAS["n1-preg-32w-less-moving"] = dict(
    dept="kadin_dogum",
    story=["32 haftalık gebeyim, dünden beri bebeğim çok az hareket ediyor"],
    follow={1: "dünden beri, endişeliyim", 2: "hastalığım yok, demir hapı içiyorum, sezaryen oldum"},
    answer=rules(
        [
            (r"hareket|kipir|oynu", "evet çok azaldı"),
            (r"kanama|lekelenme|su gel|sivi|su ak|kasilma|agri", "yok"),
            (r"hafta", "32"),
            (r"hamile|gebe", "evet 32 haftalık"),
            (r"ameliyat", "evet sezaryen"),
        ],
        "29",
        "kadın",
        meds="demir hapı",
    ),
)

# ---- N2: injury words must not answer the fainting question
PERSONAS["n2-knee-twist-no-faint"] = dict(
    dept="ortopedi",
    story=["halı sahada dizim burkuldu, şişti"],
    answer=rules(
        [
            (r"bayil|basiniz dondu", "düşmedim, dizim burkuldu sadece. bayılmadım"),
            (r"dus", "düşmedim"),
            (r"kafa|bas(i|in)i? vur", "hayır"),
            (r"bas(a|i)bil|ustune bas|yuk ver|agirlik ver|yuruy", "basabiliyorum ama acıyor"),
            (r"siddet|0-10|0 ile 10|puan", "5"),
            (r"\bsis", "evet şişti"),
            (r"sicak|kizarik|ates|soguk|uyusma|kanama", "yok"),
        ],
        "24",
        "erkek",
    ),
)

# ---- N3: follow answers carry severity 0-10, a told operation and denials
PERSONAS["n3-follow-facts"] = dict(
    dept="dahiliye",
    story=["karnımın sağ üst tarafı ağrıyor"],
    follow={
        1: "üç gündür, şiddeti 10 üzerinden 6 gibi",
        2: "hastalığım yok, ilaç kullanmıyorum, iki yıl önce apandisit ameliyatı oldum",
    },
    answer=rules(
        [
            (r"ameliyat", "evet apandisit"),
            (r"siddet|0-10|0 ile 10|puan", "6"),
            (r"siyah|kan|kus|ates|sarari|birden|ani |bayil", "yok"),
            (r"ne zaman basla|kac gun", "3 gün"),
        ],
        "41",
        "kadın",
    ),
    rb22=True,
)

# ---- N4: a first clause with an owned noun and a finite verb stays in the complaint
PERSONAS["n4-sleep-clause"] = dict(
    dept="psikiyatri",
    story=["uykum kaçtı, iştahım kesildi, hiçbir şeyden zevk almıyorum"],
    follow={1: "iki aydır böyle", 2: "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım"},
    answer=rules(
        [(r"siddet|0-10|0 ile 10|puan", "7"), (r"kendine zarar|intihar|olmek", "hayır öyle düşüncem yok")],
        "33",
        "erkek",
    ),
    rb22=True,
)

# ---- D1: premise denial on a red-flag item after an earlier yes, other wording and department
_D1B = {"yes": False}


def _d1b_extra(key, hay, q, n, qn, screen):
    if key == "abdominal_pain" and not _D1B["yes"]:
        _D1B["yes"] = True
        return "evet ağrıyordu"
    if key.startswith("pc-"):
        return "evet, şimdi ağrım yok"
    if _D1B["yes"] and screen == "question" and re.search(r"karin|agri", hay) and key != "abdominal_pain":
        return "aslında ağrım yok ki"
    return None


PERSONAS["d1-abdomen-denier"] = dict(
    dept="gastroenteroloji",
    story=["dün akşam midem bulandı, bir kere kustum"],
    answer=rules(
        [
            (r"siyah|kan|ates|sarari|bayil", "yok"),
            (r"kus", "bir kere kustum"),
            (r"ne zaman basla|kac gun", "dün"),
        ],
        "37",
        "erkek",
        extra=_d1b_extra,
    ),
)
