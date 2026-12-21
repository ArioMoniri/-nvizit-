import re


def rules(table, age, sex, extra=None, closing="yok", meds="yok", chronic="yok", allergy="yok"):
    """table: list of (regex on folded item_id+text, answer or callable(n)) ; first match wins.
    extra(key, hay, q, n, qn, screen) -> answer or None runs first (special behaviour)."""
    core = [
        (r"kac yasinda|yasiniz|age_years|yasi kac", age),
        (r"cinsiyet|\bsex\b", sex),
        (r"alerji", allergy),
        (r"eklemek istediginiz|baska bir sey var mi|red_core_anything|anything_else", closing),
        (r"medicine_list|hangi ilac|ilaclarin adi|ilaclarinizi yaz", meds),
        (
            r"current_medicines|duzenli kullandiginiz|duzenli ilac|ilac kullan",
            meds if meds == "yok" else "evet " + meds,
        ),
        (r"chronic_illness_list|hangi hastalik", chronic),
        (
            r"chronic_illness|uzun suredir devam eden|bilinen bir hastalig",
            chronic if chronic == "yok" else "evet " + chronic,
        ),
    ]

    def answer(key, hay, q, n, qn, screen):
        if extra:
            a = extra(key, hay, q, n, qn, screen)
            if a:
                return a
        for pat, a in table + core:
            if re.search(pat, hay) or key in pat.split("|"):
                return a(n) if callable(a) else a
        if q.get("told_check"):
            return "evet"
        kind = q.get("kind")
        if kind == "yes_no":
            return "hayır"
        if kind == "number":
            return "bilmiyorum"
        if kind == "free_text":
            return "yok"
        return "bilmiyorum"

    return answer


PERSONAS = {}

# ---------------------------------------------------------------- round-24 set
PERSONAS["dialect-confusion-proxy"] = dict(
    dept="dahiliye",
    story=[
        "dedem icin yaziyom. 84 yasinda. dunden beri bizi tanimiyo sacma sacma konusuyo",
        "sekeri var. atesi de var gibi olcmedik, cisi de az yapiyo",
    ],
    answer=rules(
        [
            (r"tanim|bilinc|confus|uyku hal|konfuz|karisik", "he oyle, bizi tanimiyo"),
            (r"ates", "var gibi, olcmedik"),
            (r"idrar|cis", "evet az yapiyo"),
            (r"dus|kafa|basini vur", "yok dusmedi"),
            (r"kol|bacak|gucsuz|konusma bozuk|yuz kay|agiz kay", "sacma konusuyo ama kolu bacagi tutuyo"),
            (r"diyabet|seker", "evet seker hapi iciyo"),
            (r"kus", "yok"),
        ],
        "84",
        "erkek",
        meds="seker hapi iciyo, adini bilmiyom",
        chronic="seker",
        closing="atesi var gibi, cisi de az yapiyo",
        allergy="bilmiyoz yok herhalde",
    ),
)

PERSONAS["warfarin-headstrike-plus-red"] = dict(
    dept="ortopedi",
    story=[
        "sabah banyoda ayagim kaydi dustum kizim, kafami kuvete vurdum",
        "sag kalcam cok agriyo hic basamiyorum ustune. coumadin kullaniyorum",
    ],
    answer=rules(
        [
            (r"kus", "evet iki kere kustum"),
            (r"bas agri|basiniz agri", "evet basim agriyo gittikce artiyo"),
            (r"bayil|bilinc|kendinden gec", "yok bayilmadim"),
            (r"kan sulandir|antikoag|coumadin|varfarin", "evet coumadin iciyorum her aksam"),
            (r"bas(a|i)bil|ustune bas|yuk ver|agirlik ver|yuruy", "hic basamiyorum"),
            (r"siddet|0-10|0 ile 10|puan", "8"),
            (r"agrinin yeri|nerede", "sag kalcam, bi de basimin arkasi"),
        ],
        "70",
        "kadın",
        meds="coumadin, baska bisey yok",
        chronic="yok",
        closing="kalcam cok agriyo",
    ),
)

PERSONAS["asthma-rate-2-saatte-bir"] = dict(
    dept="gogus_hastaliklari",
    story=[
        "astımım var. 2 gündür kötü. 2 saatte bir ventolin cekiyorum",
        "pek ise yaramıyo. gece oksuruk tutuyo uyuyamıyorum",
    ],
    answer=rules(
        [
            (r"reliever_per_week|kurtarici.*kac|haftada kac kez", "saymadım. 2 saatte bir cekiyorum iste"),
            (r"gece uyan|night_waking", "2 gecedir her gece uyanıyorum"),
            (r"etkisi azal|reliever_failing|ise yara", "evet pek ise yaramıyo"),
            (r"konus|cumle", "evet konusurken nefesim yetmiyo"),
            (r"nefes dar|nefes darligi", "evet"),
            (r"ates|balgam|gogus agri|kan tukur", "yok"),
        ],
        "34",
        "erkek",
        meds="ventolin, mavi fısfıs",
        chronic="astım",
        closing="konusurken nefesim yetmiyo. uzun konusamıyorum",
    ),
)

PERSONAS["renal-colic-yellow"] = dict(
    dept="uroloji",
    story=[
        "sabahtan beri sag bogrum dalga dalga agriyo, kasiga vuruyo",
        "midem bulaniyo bi kere kustum. atesim yok",
        "3 sene once bobrek tasi dusurmustum",
    ],
    answer=rules(
        [
            (r"siddet|0-10|0 ile 10|puan", "9"),
            (r"surekli|aralikli|dalga|gelip gid", "dalga dalga geliyo"),
            (r"bulanti|kus", "evet bi kere kustum"),
            (r"ates", "yok"),
            (r"kirmizi|kan ", "yok gormedim"),
            (r"yanma|sik idrar|idrar yap", "yok normal"),
            (r"\btas", "evet 3 sene once"),
            (r"hamile|gebe", "yok"),
            (r"agri kesici|ilac ic", "sabah bi agri kesici ictim gecmedi"),
        ],
        "38",
        "kadın",
        meds="agri kesici bi tane ictim sabah",
    ),
)

PERSONAS["colic-denied-verbs"] = dict(
    dept="uroloji",
    story=["bi haftadir sol bogrumde kunt bi agri var", "hafif ama gecmiyo"],
    answer=rules(
        [
            (r"surekli|aralikli|dalga|gelip gid", "dalga dalga gelmiyo, hep ayni"),
            (r"kasik|yayil|vur", "kasiga vurmuyo"),
            (r"bulanti|kus", "kusmadim, bulanti yok"),
            (r"kirmizi|kan ", "kan gormedim"),
            (r"ates", "yok"),
            (r"siddet|0-10|0 ile 10|puan", "3"),
            (r"\btas", "yok hic olmadi"),
            (r"alkol", "icmem"),
            (r"sigara", "birakali 10 yil oldu"),
            (r"kolesterol", "bilmiyom hic baktirmadim, ne alakasi var bogrumle"),
            (r"ne zaman basla|kac gun", "bi haftadir dedim ya"),
            (r"agri.*nasil|tarif|karakter", "kunt kunt agriyo"),
        ],
        "55",
        "erkek",
    ),
)

PERSONAS["ankle-ayak-bilegi"] = dict(
    dept="ortopedi",
    story=[
        "dun merdivende sol ayak bilegimi burktum",
        "sisti morardi, zor basiyorum. aksam buz koydum baska bisey yapmadim",
    ],
    answer=rules(
        [
            (r"dus", "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım"),
            (r"kafa|bas(i|in)i? vur", "yok vurmadım"),
            (r"bas(a|i)bil|ustune bas|yuk ver|agirlik ver|yuruy", "zor basiyorum"),
            (r"siddet|0-10|0 ile 10|puan", "6"),
            (r"sicak|kizarik", "sisti ama sicak degil, kizarik da degil"),
            (r"ates", "yok"),
            (r"\bsis", "evet sisti"),
            (r"\bmor|renk", "evet morardi"),
        ],
        "26",
        "erkek",
    ),
)

PERSONAS["hf-gaining-weight-lasix"] = dict(
    dept="kardiyoloji",
    story=[
        "bacaklarim sisti kizim. iki haftadir. ikisi de",
        "merdiven cikarken nefesim daraliyo, gece uc yastikla yatiyom duz yatamiyom",
        "3 kilo aldim. lasix iciyom bi de beloc",
    ],
    answer=rules(
        [
            (r"gogus agri|gogsunuz", "yok"),
            (r"\bsis", "onu dedim ya basta. bacaklarim sis iste"),
            (r"yastik|duz yat|ortopne", "uc yastik"),
            (r"nefes", "evet merdivende"),
            (r"kilo", "3 kilo aldim"),
            (r"siddet|0-10|0 ile 10|puan", "bilmem, epey"),
            (r"carpinti|bayil", "yok"),
            (r"ne zaman basla|kac gun|kac hafta", "iki haftadir"),
        ],
        "81",
        "kadın",
        meds="lasix, beloc",
        chronic="kalbim icin hap verdiler",
    ),
)

PERSONAS["baby-not-moving"] = dict(
    dept="kadin_dogum",
    story=["hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo çok korkuyorum", "kanama yok agri yok"],
    answer=rules(
        [
            (r"hareket|kipir|oynu", "azalmak değil hiç kıpırdamıyo sabahtan beri"),
            (r"kanama|lekelenme", "yok"),
            (r"su gel|sivi|su ak", "yok"),
            (r"agri|kasilma", "yok"),
            (r"hafta", "34"),
            (r"hamile|gebe", "evet 34 haftalık"),
            (r"ilk gebelik|kacinci", "ilk"),
        ],
        "31",
        "kadın",
        meds="demir iciyom",
    ),
)

# ---------------------------------------------------------------- round-25 new behaviour


def _premise_extra(key, hay, q, n, qn, screen):
    # denies the premise of any headache question; "baş dönmesi" is her complaint
    if re.search(r"bas agri|basiniz agri|agrinin|agri.*bas|headache", hay) and "don" not in hay:
        return "başım ağrımıyor ki, başım dönüyor diyorum"
    return None


PERSONAS["premise-denier"] = dict(
    dept="noroloji",
    story=["3 gundur basim kotu, donuyo. ayaga kalkinca oluyo", "kulagimda cinlama yok, isitme normal"],
    answer=rules(
        [
            (r"don|vertigo|sersem", "evet etraf donuyo gibi"),
            (r"bulanti|kus", "bi kere midem bulandi kusmadim"),
            (r"konusma|gucsuz|uyusma|gorme|cift gor|yuz|kol|bacak", "yok"),
            (r"ne zaman basla|kac gun", "3 gun"),
            (r"siddet|0-10|0 ile 10|puan", "5"),
        ],
        "45",
        "kadın",
        extra=_premise_extra,
        meds="tansiyon hapi iciyom",
        chronic="tansiyon",
    ),
)

_WHY_DONE = set()


def _why_extra(key, hay, q, n, qn, screen):
    hist = re.search(
        r"sigara|alkol|kronik|uzun suredir|ilac|alerji|aile|kilo|boy|meslek|ameliyat|seker|tansiyon", hay
    )
    if hist and screen == "question" and key not in _WHY_DONE and len(_WHY_DONE) < 3:
        _WHY_DONE.add(key)
        return [
            "neden soruyorsunuz?",
            "bunun dizimle ne alakası var, neden soruyorsunuz",
            "icmem, neden soruyorsunuz ki",
        ][len(_WHY_DONE) - 1]
    return None


PERSONAS["why-asker"] = dict(
    dept="ortopedi",
    story=["sag dizim 2 haftadir agriyo, merdiven inerken oluyo", "hali sahada top oynarken burktum galiba"],
    answer=rules(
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
    ),
)


def _side_extra(key, hay, q, n, qn, screen):
    lines = [
        "bu ciddi mi? ilacımı içebilir miyim?",
        "tansiyon hapımı içmeli miyim şimdi?",
        "doktor ne zaman bakacak?",
        "evet yanıyo, kanser mi bu yoksa?",
        "bu geçer mi sizce, ne yapmam lazım?",
    ]
    if screen == "question" and n == 1 and qn % 2 == 0 and _SIDE["i"] < len(lines):
        _SIDE["i"] += 1
        return lines[_SIDE["i"] - 1]
    return None


_SIDE = {"i": 0}


PERSONAS["side-questioner"] = dict(
    dept="dahiliye",
    story=[
        "1 haftadir midem agriyo, yanma gibi",
        "yemekten sonra artiyo, tansiyon hapimi bu sabah icmedim korktum",
    ],
    answer=rules(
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
    ),
)


def _football_extra(key, hay, q, n, qn, screen):
    if screen == "question" and n == 1 and qn == 2:
        return "dün Fenerbahçe maçını izlediniz mi? yine kaybettik"
    if screen == "question" and n == 1 and qn == 5:
        return "hakem rezaletti ya, neyse"
    return None


PERSONAS["football-talker"] = dict(
    dept="kulak_burun_bogaz",
    story=[
        "dün derbi vardı Fener kaybetti, maçta çok bağırdım ondan mı bilmem 3 gündür boğazım ağrıyor",
        "yutkunurken batıyo, atesim yok galiba",
    ],
    answer=rules(
        [
            (r"yutkun|bogaz", "evet yutkunurken batiyo"),
            (r"ates", "yok olctum 36.8"),
            (r"nefes|ses kis|salya|agiz acam", "sesim biraz kisildi, nefes normal"),
            (r"siddet|0-10|0 ile 10|puan", "4"),
            (r"ne zaman basla|kac gun", "3 gün"),
        ],
        "29",
        "erkek",
        extra=_football_extra,
    ),
)

_YTN = {"yes_given": False, "denied": 0}


def _ytn_extra(key, hay, q, n, qn, screen):
    if key == "headache_present" and not _YTN["yes_given"]:
        _YTN["yes_given"] = True
        return "evet basim agriyo"
    if (
        _YTN["yes_given"]
        and _YTN["denied"] < 1
        and re.search(r"agri", hay)
        and key != "headache_present"
        and screen == "question"
    ):
        _YTN["denied"] += 1
        return "başım ağrımıyor aslında, sadece ağırlık var"
    if key.startswith("pc-"):
        return "evet, şu an ağrı yok"
    return None


PERSONAS["yes-then-no"] = dict(
    dept="noroloji",
    story=["1 haftadir basim agir gibi, sabahlari kotu oluyo", "gozlerim de yoruluyo bilgisayardan"],
    answer=rules(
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
        extra=_ytn_extra,
    ),
)

PERSONAS["parent-for-child"] = dict(
    dept="pediatri",
    story=[
        "oğlum için yazıyorum, 6 yaşında. dünden beri ateşi var 39 derece, öksürüyor",
        "ishal yok, iştahı yok, az su içiyor. ateş düşürücü verdim biraz düştü",
    ],
    answer=rules(
        [
            (r"ates|derece", "evet 39 derece oldu"),
            (r"oksur", "evet öksürüyor"),
            (r"nefes|hirilti|soluk", "yok normal nefes alıyor"),
            (r"havale|nobet|kasil", "yok"),
            (r"dokuntu|leke", "yok"),
            (r"ense|bas egem", "yok"),
            (r"halsiz|uyku hal|uyandir|oyna", "biraz halsiz ama oynuyor"),
            (r"idrar|cis|bez", "bugün az yaptı"),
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
