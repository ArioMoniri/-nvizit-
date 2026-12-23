import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

C = {
    ("goz_hastaliklari", "sudden_vision_loss"): [
        "hayır",
        "yok",
        "görüyorum",
        "gayet iyi görüyorum",
        "hayır görmemde sorun yok",
        "gözlüksüz göremiyorum ama yeni değil",
        "annem göremiyor",
    ],
    ("beyin_cerrahisi", "sudden_one_side_weakness"): [
        "hayır",
        "hissediyorum",
        "bacağımı hissediyorum",
        "uyuşma yok",
        "annem bacağını hissetmiyor",
    ],
    ("pediatri", "child_dehydration"): [
        "hayır",
        "normal çiş yapıyor",
        "her zamanki gibi",
        "çişi normal",
        "bezi ıslak",
        "bezini ıslatıyor",
    ],
    ("pediatri", "child_lethargy"): ["hayır", "oynuyor", "normal oynuyor", "uyanık"],
    ("dahiliye", "low_urine"): ["hayır", "normal idrar yapıyorum", "idrarım normal"],
}
for (d, i), ts in C.items():
    t = term(d, i)
    for s in ts:
        print(f"{i:24} {s!r:40} {lanes(t, s)}")
