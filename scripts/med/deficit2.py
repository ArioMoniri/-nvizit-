import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

C = {
    ("kadin_dogum", "preg_reduced_movements"): [
        "bebek hiç hareket etmiyor",
        "hareket etmiyor",
        "bebeği hissetmiyorum",
        "hiç kıpırdamıyor",
        "dünden beri hareketini hissetmedim",
        "tekmelemiyor",
    ],
    ("dahiliye", "low_urine"): [
        "hiç idrar yapmıyorum",
        "idrar yapmadım bugün",
        "idrarım yok",
        "hiç çişim gelmedi",
    ],
    ("pediatri", "child_lethargy"): ["oynamıyor hiç", "hiç tepki vermiyor", "gözünü açmıyor"],
}
for (d, i), ts in C.items():
    t = term(d, i)
    for s in ts:
        print(f"{i:22} {s!r:36} {lanes(t, s)}")
