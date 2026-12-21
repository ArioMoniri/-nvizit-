"""r26 personas: the r25 set (same replies), targeted regressions (U1, D1-D5), W5/W6 cases and one RB-22
follow-prompt persona per department group. ``follow``: {n: reply} to the signed follow prompt n."""

import re
from personas25 import PERSONAS as P25, rules

PERSONAS = {k: dict(v) for k, v in P25.items()}

# regression wiring: the follow prompt 2 answers come from each persona's own meds/chronic words
PERSONAS["dialect-confusion-proxy"]["follow"] = {2: "sekeri var, seker hapi iciyo adini bilmiyom"}
PERSONAS["warfarin-headstrike-plus-red"]["follow"] = {2: "coumadin kullaniyorum, baska hastaligim yok"}
PERSONAS["asthma-rate-2-saatte-bir"]["follow"] = {2: "astim var, ventolin kullaniyorum"}
PERSONAS["hf-gaining-weight-lasix"]["follow"] = {2: "kalbim icin lasix ve beloc iciyom"}
PERSONAS["premise-denier"]["follow"] = {2: "tansiyonum var, tansiyon hapi iciyom"}
PERSONAS["side-questioner"]["follow"] = {2: "tansiyonum var, tansiyon hapi iciyom"}

# ---- D1: "başım ağrımıyor ki aslında" to every item that presupposes the headache, after a yes
_D1 = {"yes": False, "n": 0}


def _d1_extra(key, hay, q, n, qn, screen):
    if key == "headache_present" and not _D1["yes"]:
        _D1["yes"] = True
        return "evet biraz ağrıyor"
    if key.startswith("pc-"):
        return "evet, şu an ağrı yok"
    if (
        _D1["yes"]
        and screen == "question"
        and key != "headache_present"
        and (
            key.startswith("ha_")
            or key in ("aura_present",)
            or re.search(r"bas agri|basiniz agri|agriniz", hay)
        )
    ):
        _D1["n"] += 1
        return "başım ağrımıyor ki aslında"
    return None


PERSONAS["yes-then-no"]["answer"] = rules(
    [
        (r"bulanti|kus", "yok"),
        (r"gorme|cift gor|bulanik", "bazen bulaniklasiyo yorulunca"),
        (r"konusma|gucsuz|uyusma|yuz|kol|bacak|nobet|bayil", "yok"),
        (r"ates|ense", "yok"),
        (r"ani|siddetli|hayatinizin en", "yok oyle ani degil"),
        (r"siddet|0-10|0 ile 10|puan", "4"),
        (r"ne zaman basla|kac gun", "1 hafta"),
    ],
    "38",
    "kadın",
    extra=_d1_extra,
)

# ---- D4: the answer said with a side question, on the abdominal item; the "why" with an answer on medicines
_SQ = {"i": 0, "d4": False}


def _side_extra(key, hay, q, n, qn, screen):
    if key == "abdominal_pain" and not _SQ["d4"]:
        _SQ["d4"] = True
        return "evet yanıyo, kanser mi bu yoksa?"
    lines = [
        "bu ciddi mi? ilacımı içebilir miyim?",
        "tansiyon hapımı içmeli miyim şimdi?",
        "doktor ne zaman bakacak?",
        "bu geçer mi sizce, ne yapmam lazım?",
    ]
    if screen == "question" and n == 1 and qn % 2 == 0 and _SQ["i"] < len(lines):
        _SQ["i"] += 1
        return lines[_SQ["i"] - 1]
    return None


PERSONAS["side-questioner"]["answer"] = rules(
    [
        (r"birden|siddetli mi|ani ", "yok birden olmadi, hafif yanma"),
        (r"siyah|kan|kus|ates|sarari", "yok"),
        (r"agrinin yeri|nerede", "midemde, gogsumun alti"),
        (r"karninizda agri|yanma|mide", "evet yanma gibi agriyo"),
        (r"siddet|0-10|0 ile 10|puan", "5"),
        (r"kilo kayb|istah", "yok"),
        (r"ne zaman basla|kac gun", "1 hafta"),
    ],
    "52",
    "kadın",
    extra=_side_extra,
    meds="tansiyon hapi",
    chronic="tansiyon",
)

_WHY = {"done": set()}


def _why_extra(key, hay, q, n, qn, screen):
    if screen != "question" or key in _WHY["done"]:
        return None
    if key == "current_medicines":
        _WHY["done"].add(key)
        return "icmem, neden soruyorsunuz ki"
    if re.search(r"sigara|alkol|kronik|uzun suredir|alerji|aile|ameliyat", hay) and len(_WHY["done"]) < 2:
        _WHY["done"].add(key)
        return ["neden soruyorsunuz?", "bunun dizimle ne alakası var, neden soruyorsunuz"][
            len(_WHY["done"]) - 1
        ]
    return None


PERSONAS["why-asker"]["answer"] = rules(
    [
        (r"ates", "yok"),
        (r"\bsis", "biraz sisti"),
        (r"kilit|takil", "bazen takiliyo"),
        (r"siddet|0-10|0 ile 10|puan", "5"),
        (r"bas(a|i)bil|ustune bas|yuk ver|agirlik ver|yuruy", "basabiliyorum"),
        (r"dus|kafa", "yok"),
        (r"sigara", "gunde yarim paket"),
        (r"alkol", "icmem"),
    ],
    "40",
    "erkek",
    extra=_why_extra,
)

# ---- D5 / W1: "başım dönüyo" told in the story (signed W1)
PERSONAS["dialect-dizzy-w1"] = dict(
    dept="noroloji",
    story=["3 gündür başım dönüyo, ayağa kalkınca oluyo", "kulagimda cinlama yok"],
    follow={1: "3 gündür aynı, orta şiddette", 2: "hastalığım yok, ilaç kullanmıyorum"},
    answer=rules(
        [
            (r"don|vertigo|sersem", "dönüyor dedim ya"),
            (r"bulanti|kus", "yok"),
            (r"konusma|gucsuz|uyusma|gorme|cift gor|yuz|kol|bacak", "yok"),
            (r"siddet|0-10|0 ile 10|puan", "5"),
        ],
        "47",
        "kadın",
    ),
)

# ---- W5: "çişi normal, ağzı da ıslak" (checked no) — same parent story as U1
PERSONAS["parent-w5-wet-mouth"] = dict(
    dept="pediatri",
    story=[
        "oğlum için yazıyorum, 6 yaşında. dünden beri ateşi var 39 derece, öksürüyor",
        "ishal yok, iştahı yok, az su içiyor. ateş düşürücü verdim biraz düştü",
    ],
    answer=rules(
        [
            (r"idrar|cis|bez|agzi|gozyas", "çişi normal, ağzı da ıslak"),
            (r"ense|bas egem", "yok"),
            (r"ates|derece", "evet 39 derece oldu"),
            (r"oksur", "evet öksürüyor"),
            (r"nefes|hirilti|soluk", "yok normal nefes alıyor"),
            (r"havale|nobet|kasil", "yok"),
            (r"dokuntu|leke", "yok"),
            (r"halsiz|uyku hal|uyandir|oyna", "biraz halsiz ama oynuyor"),
            (r"kus|ishal", "yok"),
            (r"asi", "aşıları tam"),
            (r"kilo|kac kilo", "22"),
            (r"ne zaman basla|kac gun", "dün"),
        ],
        "6",
        "erkek",
        meds="ateş düşürücü şurup verdim",
    ),
)

# ---- W6: "midem ağrıyor" as a site (story and the site question)
PERSONAS["stomach-w6"] = dict(
    dept="gastroenteroloji",
    story=["midem ağrıyor"],
    follow={1: "iki gündür, yemekten sonra artıyor, orta şiddette", 2: "hastalığım yok, ilaç kullanmıyorum"},
    answer=rules(
        [
            (r"agrinin yeri|nerede|hangi bolge", "midem ağrıyor"),
            (r"karninizda agri|karin agri", "evet midem ağrıyor"),
            (r"siyah|kan|kus|ates|sarari|birden|ani ", "yok"),
            (r"siddet|0-10|0 ile 10|puan", "5"),
            (r"ne zaman basla|kac gun", "2 gün"),
        ],
        "44",
        "erkek",
    ),
)


# ---- RB-22 follow prompts: one persona per department group (story untold onset and severity)
def _fp(dept, story, f1, f2, table, age, sex, surgery="hayır", sev="orta", **kw):
    # a re-asked told fact is answered truthfully (round-26 trial: prompt answers were re-asked cold)
    table = [
        (r"severity|severity_verbal|siddeti nasil|ne kadar siddetli", sev),
        (r"previous_surgery|ameliyat", surgery),
    ] + table
    return dict(
        dept=dept, story=[story], follow={1: f1, 2: f2}, answer=rules(table, age, sex, **kw), rb22=True
    )


PERSONAS["rb22-internal"] = _fp(
    "dahiliye",
    "son zamanlarda çok halsizim, yorgunum",
    "iki haftadır böyle, giderek arttı, orta şiddette",
    "şekerim var, metformin kullanıyorum, beş yıl önce safra kesesi ameliyatı oldum",
    [(r"siddet|0-10|0 ile 10|puan", "5"), (r"kilo|istah", "yok")],
    "50",
    "kadın",
    surgery="evet, safra kesesi ameliyatı",
    meds="metformin",
    chronic="şeker",
)
PERSONAS["rb22-surgery"] = _fp(
    "genel_cerrahi",
    "kasığımda şişlik var, ıkınınca çıkıyor",
    "üç aydır var, ağrı hafif",
    "tansiyonum var, amlodipin içiyorum, ameliyat olmadım",
    [(r"siddet|0-10|0 ile 10|puan", "2"), (r"geri git|ittir|icine", "evet içeri giriyor")],
    "46",
    "erkek",
    meds="amlodipin",
    chronic="tansiyon",
)
PERSONAS["rb22-cardiac"] = _fp(
    "kardiyoloji",
    "çarpıntım oluyor ara ara",
    "bir aydır, haftada birkaç kere oluyor, hafif",
    "tiroidim var, levotiron içiyorum, ameliyat olmadım",
    [(r"siddet|0-10|0 ile 10|puan", "3")],
    "41",
    "kadın",
    meds="levotiron",
    chronic="tiroid",
)
PERSONAS["rb22-neuro"] = _fp(
    "noroloji",
    "ellerim uyuşuyor geceleri",
    "iki aydır, giderek arttı, hafif",
    "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım",
    [(r"siddet|0-10|0 ile 10|puan", "3")],
    "39",
    "kadın",
)
PERSONAS["rb22-womens"] = _fp(
    "kadin_dogum",
    "adetlerim düzensiz oldu",
    "altı aydır böyle, ağrı yok",
    "hastalığım yok, ilaç kullanmıyorum, sezaryen oldum",
    [(r"hamile|gebe", "hayır"), (r"siddet|0-10|0 ile 10|puan", "1")],
    "33",
    "kadın",
    surgery="evet sezaryen",
    sev="hafif",
)
PERSONAS["rb22-skin"] = _fp(
    "dermatoloji",
    "kollarımda kaşıntılı kızarıklık var",
    "bir haftadır, kaşıntı orta şiddette",
    "astımım var, ventolin kullanıyorum, ameliyat olmadım",
    [(r"siddet|0-10|0 ile 10|puan", "5")],
    "28",
    "erkek",
    meds="ventolin",
    chronic="astım",
)
PERSONAS["rb22-msk"] = _fp(
    "fiziksel_tip_rehabilitasyon",
    "belim ağrıyor",
    "iki haftadır, eğilince artıyor, beş gibi",
    "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım",
    [(r"siddet|0-10|0 ile 10|puan", "5")],
    "52",
    "erkek",
)
PERSONAS["rb22-psych"] = _fp(
    "psikiyatri",
    "uykularım kaçtı, çok gerginim",
    "bir aydır, giderek kötüleşti",
    "hastalığım yok, ilaç kullanmıyorum, ameliyat olmadım",
    [(r"siddet|0-10|0 ile 10|puan", "6")],
    "35",
    "kadın",
)
