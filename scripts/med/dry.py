import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

for d, i in [
    ("pediatri", "child_dry_mouth"),
    ("pediatri", "child_dehydration"),
    ("pediatri", "child_green_vomit"),
]:
    try:
        it = term(d, i)
    except Exception as e:
        print(d, i, "ERR", e)
        continue
    for t in [
        "evet",
        "hayır",
        "gözyaşı geliyor",
        "gözyaşı gelmiyor",
        "ağzı kuru değil ama gözyaşı gelmiyor",
        "ağzı kuru ama gözyaşı geliyor",
        "ağlayınca gözyaşı akıyor",
        "ağzı kurumuş",
        "hayır ağlayınca gözü yaşarıyor",
        "az çiş yapıyor",
        "normal çiş yapıyor",
        "bezini az ıslatıyor",
        "sabah yeşil kustu şimdi kusmuyor",
        "bir kere yeşil kustu",
        "sarı kustu",
        "safra kustu",
        "yok değil",
    ]:
        print(i, repr(t), lanes(it, t))
