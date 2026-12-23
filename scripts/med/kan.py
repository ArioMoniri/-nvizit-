import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

C = [("dahiliye", "coughing_blood"), ("noroloji", "ha_thunderclap")]
T = [
    "kan şekerim yok",
    "kan basıncım yok",
    "kan tahlili yaptırmadım",
    "kan vermedim",
    "kan sulandırıcı kullanmıyorum",
    "baş ilacı almadım",
    "kan mafi",
    "kan yok",
    "kan yoktur",
]
for d, i in C:
    try:
        it = term(d, i)
    except Exception:
        print(d, i, "n/a")
        continue
    for t in T:
        print(f"{i:16} {t!r:34} {lanes(it, t)}")
