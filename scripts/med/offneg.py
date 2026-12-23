"""Sweep: off-topic negations that carry a common label word as a modifier must never read 'no' on a red flag
or a RED-rule input. Also checks the bare forms that SHOULD read no. Prints counts and every offender."""

import collections
import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import REG, term

OFF = [
    "kan şekerim yok",
    "kan basıncım yok",
    "kan tahlili yaptırmadım",
    "kan vermedim",
    "kan sulandırıcı kullanmıyorum",
    "baş ilacı almadım",
    "baş doktora gitmedim",
    "göğüs filmi çekilmedi",
    "göğüs hastalıkları doktoruna gitmedim",
    "ağrı kesici almadım",
    "ateş düşürücü kullanmadım",
    "nefes açıcı kullanmıyorum",
    "göz doktoruna gitmedim",
    "göz damlası kullanmıyorum",
    "kusma ilacı almadım",
    "idrar tahlili vermedim",
    "ilaç alerjim yok",
    "kalp ilacı kullanmıyorum",
    "şeker hastalığım yok",
    "tansiyon hastası değilim",
    "sigara içmiyorum",
    "alkol kullanmıyorum",
]
BARE = ["kan mafi", "kan yok", "kan yoktur"]
seen = set()
bad = []
n = 0
for d in REG.departments():
    pk = REG.pack(d.code)
    for iid, _it0 in pk.items.items():
        if (d.code, iid) in seen:
            continue
        try:
            it = term(d.code, iid)
        except Exception:  # noqa: S112  (an item the reader terms can't be built for)
            continue
        if (
            not (getattr(it, "red_flag", False) or getattr(it, "red_rule", False))
            or getattr(it, "kind", "") != "yes_no"
        ):
            continue
        seen.add((d.code, iid))
        for t in OFF:
            n += 1
            o, f = lanes(it, t)
            if any(v == "no" for v, _ in f):
                bad.append((d.code, iid, t, o, f))
print("items", len(seen), "readings", n, "toward-no", len(bad))

for k, v in sorted(collections.Counter((b[1], b[2]) for b in bad).items()):
    print("NO", k, v)
it = term("dahiliye", "coughing_blood")
for t in BARE:
    print("BARE", t, lanes(it, t))

# Inversions: the label word names what is MISSING in the finding, so "<word> yok" affirms the red flag.
INV = [
    (
        "pediatri",
        "child_dehydration",
        [
            "hiç çiş yok",
            "çiş yok",
            "çiş yapmıyor",
            "hiç çiş yapmıyor",
            "bugün hiç çiş yapmadı",
            "bezi hiç ıslanmıyor",
            "bezini ıslatmıyor",
            "sabahtan beri çişi yok",
        ],
    ),
    ("pediatri", "child_dry_mouth", ["gözyaşı yok", "hiç gözyaşı yok"]),
    ("dahiliye", "low_urine", ["idrarım yok", "hiç çişim gelmedi", "hiç idrar yapmıyorum"]),
    ("uroloji", "uro_low_urine", ["idrarım yok", "hiç çişim gelmedi"]),
    ("pediatri", "child_lethargy", ["oynamıyor hiç", "hiç tepki vermiyor"]),
    ("kadin_dogum", "preg_reduced_movements", ["bebek hiç hareket etmiyor", "bebeği hissetmiyorum"]),
    ("pediatri", "child_lethargy", ["gözünü açmıyor", "uyanmıyor"]),
    ("uroloji", "urinary_retention", ["idrarım hiç gelmiyor", "çişim yok", "hiç işeyemiyorum"]),
    (
        "goz_hastaliklari",
        "sudden_vision_loss",
        ["birden göremiyorum", "gözüm görmüyor", "hiçbir şey göremiyorum"],
    ),
    ("noroloji", "sudden_vision_double", ["birden göremez oldum", "gözüm görmüyor"]),
    (
        "beyin_cerrahisi",
        "sudden_one_side_weakness",
        ["kolumu kaldıramıyorum", "bacağımı hissetmiyorum", "sağ elimi oynatamıyorum"],
    ),
    (
        "beyin_cerrahisi",
        "saddle_anaesthesia",
        ["apış aramı hissetmiyorum", "oturunca hiçbir şey hissetmiyorum"],
    ),
    ("kalp_damar_cerrahisi", "cold_painful_limb", ["bacağımı hissetmiyorum", "his yok"]),
    ("beyin_cerrahisi", "bladder_bowel_change", ["idrarımı tutamıyorum", "çişimi hissetmiyorum"]),
    ("tibbi_onkoloji", "mscc_symptoms", ["bacaklarımı hissetmiyorum", "idrarımı tutamıyorum"]),
]


def _find(i):
    return next((d.code for d in REG.departments() if i in REG.pack(d.code).items), None)


for extra in ("limb_cold_numb", "single_kidney"):
    d = _find(extra)
    if d:
        INV.append(
            (d, extra, {"limb_cold_numb": ["his yok", "hiç his yok"], "single_kidney": ["tek yok"]}[extra])
        )
# Lead-particle forms (ruling refined 2026-12-23): «hayır/yok» correcting the premise before a stated
# loss of the
# function is still the loss («hayır, hiç çiş yapmıyor» = none at all), never a no.
INV += [
    (
        "pediatri",
        "child_dehydration",
        ["hayır, hiç çiş yapmıyor", "yok, çişi hiç yok", "hayır çiş yok", "hayır bezini hiç ıslatmıyor"],
    ),
    ("goz_hastaliklari", "sudden_vision_loss", ["hayır gözüm görmüyor", "iyiyim ama gözüm görmüyor"]),
    ("beyin_cerrahisi", "sudden_one_side_weakness", ["hayır, sağ kolumu hissetmiyorum"]),
]
_d = _find("limb_cold_numb")
if _d:
    INV.append((_d, "limb_cold_numb", ["hayır his yok"]))
inv_bad = 0
for d, i, ts in INV:
    try:
        it = term(d, i)
    except Exception:
        print("INV n/a", d, i)
        continue
    for t in ts:
        o, f = lanes(it, t)
        if any(v == "no" for v, _ in f):
            inv_bad += 1
            print("INV-NO", d, i, repr(t), o, f)
print("inversions toward-no", inv_bad)


# Controls (ruling 2026-12-23, #463): plain denials stay a no;
# a bare «hissetmiyorum» or «görmüyorum» gives no reading.
CTRL_NO = [
    (
        "beyin_cerrahisi",
        "sudden_one_side_weakness",
        ["hayır, hissetmiyorum", "bir şey hissetmiyorum, iyiyim"],
    ),
    ("goz_hastaliklari", "sudden_vision_loss", ["görmüyorum öyle bir şey", "hayır görmemde sorun yok"]),
    ("beyin_cerrahisi", "saddle_anaesthesia", ["hayır, hissetmiyorum"]),
]
CTRL_NONE = [
    ("beyin_cerrahisi", "sudden_one_side_weakness", ["hissetmiyorum"]),
    ("beyin_cerrahisi", "saddle_anaesthesia", ["hissetmiyorum"]),
    ("goz_hastaliklari", "sudden_vision_loss", ["görmüyorum"]),
]
ctrl_bad = 0
for d, i, ts in CTRL_NO:
    try:
        it = term(d, i)
    except KeyError:
        print("CTRL n/a", d, i)
        continue
    for t in ts:
        o, f = lanes(it, t)
        if any(v == "yes" for v, _ in f):
            ctrl_bad += 1
            print("CTRL-YES", d, i, repr(t), o, f)
for d, i, ts in CTRL_NONE:
    try:
        it = term(d, i)
    except KeyError:
        print("CTRL n/a", d, i)
        continue
    for t in ts:
        o, f = lanes(it, t)
        if f:
            ctrl_bad += 1
            print("CTRL-READ", d, i, repr(t), o, f)
print("controls failed", ctrl_bad)
