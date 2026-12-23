import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

cases = [
    (
        "noroloji",
        "on_blood_thinner",
        [
            "fark etmedim",
            "hatırlayamadım",
            "hatırlamıyorum",
            "dikkat etmedim",
            "hayır",
            "yok değil",
            "bakmadım",
        ],
    ),
    (
        "kardiyoloji",
        "chest_pain_present",
        [
            "hayır ama göğüs ağrısı oldu",
            "hayır ama dün göğsüm sıkıştı",
            "hayır ama başım ağrıdı",
            "hayır, ama oldu",
            "hayır",
        ],
    ),
    (
        "beyin_cerrahisi",
        "sudden_one_side_weakness",
        ["hayır ama kolum uyuştu", "hayır ama annemde oldu", "fark etmedim", "hayır"],
    ),
]
for d, i, ts in cases:
    try:
        it = term(d, i)
    except Exception as e:
        print(d, i, "n/a", e)
        continue
    for t in ts:
        print(f"{d}/{i} {t!r:34} {lanes(it, t)}")
