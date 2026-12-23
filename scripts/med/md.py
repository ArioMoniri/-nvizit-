import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

for d in ["beyin_cerrahisi", "ortopedi", "noroloji"]:
    it = term(d, "on_blood_thinner")
    for t in [
        "ilacımı almadım",
        "ilaçlarımı almadım bugün",
        "ilacımı içmedim daha",
        "hayır kullanmıyorum",
        "hayır",
        "kullanmıyorum, bıraktım",
        "bıraktım",
    ]:
        print(d, repr(t), lanes(it, t))
