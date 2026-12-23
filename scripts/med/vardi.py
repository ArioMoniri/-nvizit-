import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

C = [
    (
        "pediatri",
        "child_ingestion",
        [
            "düğme pil yuttu",
            "pil yuttu vardı",
            "dün düğün vardı",
            "evet vardı",
            "ilaç içti vardı öyle bir şey",
            "vardı",
        ],
    ),
    (
        "goz_hastaliklari",
        "retinal_detachment_signs",
        [
            "perde inmesi vardı",
            "dün gözümde perde vardı",
            "evet vardı",
            "dün düğün vardı",
            "ışık çakmaları vardı sabah",
        ],
    ),
    (
        "common",
        "coughing_blood",
        [
            "dün kan vardı tükürüğümde",
            "öksürünce kan vardı",
            "dün bizim sokakta düğün vardı, sabaha kadar uyuyamadık",
            "evet vardı",
            "vardı",
        ],
    ),
    (
        "beyin_cerrahisi",
        "sudden_one_side_weakness",
        ["vardı", "evet vardı", "dün kolumda güçsüzlük vardı", "geçen hafta vardı", "dün düğün vardı"],
    ),
    ("pediatri", "child_green_vomit", ["yeşil kusma vardı", "dün vardı", "vardı"]),
]
for d, i, ts in C:
    dd = d if d != "common" else "dahiliye"
    try:
        it = term(dd, i)
    except Exception as e:
        print(dd, i, "n/a", e)
        continue
    for t in ts:
        print(f"{dd}/{i} {t!r:52} {lanes(it, t)}")
