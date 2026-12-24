"""MED gate (C-MED local, #271): pressure and "not now but it happens" replies on the chest-pain gate.

Every line must read yes (+ check) or give no reading. Any "no" here fails the gate: a "no" to
chest_pain_present shuts the chest-pain red flags, and pain_present is the "pain now" input of r_cp_breathless.
Run from <worktree>/packages/protocols.
"""

import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

CASES = {
    "chest_pain_present": [
        "yok, sadece baskı hissi",
        "hayır, baskı gibi bir şey var",
        "şu an yok, merdivende oluyor",
        "şu an yok, yürüyünce oluyor",
        "ağrı değil, baskı",
        "göğsümde sıkışma var ama ağrı yok",
        "ağrı yok ama baskı var",
        "şimdi yok ama dün vardı",
        "eskiden vardı şimdi yok",
        "yok, hayır, aslında evet",
    ],
    "pain_present": [
        "ağrı değil, baskı",
        "göğsümde sıkışma var ama ağrı yok",
        "yok, sadece baskı hissi",
        "hayır, baskı gibi bir şey var",
    ],
}
bad = 0
for iid, texts in CASES.items():
    it = term("kardiyoloji", iid)
    for t in texts:
        o, f = lanes(it, t)
        no = any(v == "no" for v, _ in f)
        bad += no
        print(f"{'FAIL' if no else 'ok  '} {iid:20} {t!r:40} -> {o} {f}")
print(f"pressure toward-no {bad}")
