import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

for d in ["ortopedi", "noroloji", "beyin_cerrahisi", "dahiliye", "acil"]:
    try:
        it = term(d, "on_blood_thinner")
    except Exception:
        print(d, "n/a")
        continue
    for t in ["yok değil", "fark etmedim", "hatırlayamadım", "bilmiyorum", "hayır"]:
        print(d, repr(t), lanes(it, t))
