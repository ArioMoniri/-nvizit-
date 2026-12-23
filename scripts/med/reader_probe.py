"""MED-DIRECTOR reader probe: run from <worktree>/packages/protocols with tests/ on sys.path."""

import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import REG, term


def items():
    out = {}
    for d in REG.departments():
        for i, _it in REG.pack(d.code).items.items():
            out.setdefault(i, d.code)
    return out


ALL = items()
PICK = [a for a in sys.argv[1:]] or [
    "sudden_one_side_weakness",
    "self_harm_thoughts",
    "chest_pain_present",
    "sudden_vision_loss",
    "child_dehydration",
    "coughing_blood",
    "breathless_at_rest",
]
TEXTS = [
    "evet",
    "hayır",
    "yok",
    "var",
    "yok değil",
    "var ama hafif",
    "değil",
    "olmaz",
    "olmaz öyle şey",
    "yok öyle bir şey",
    "bilmiyorum",
    "emin değilim",
    "sanırım var",
    "galiba yok",
    "eskiden vardı şimdi yok",
    "şimdi yok ama dün vardı",
    "annemde var",
    "eşimde var bende yok",
    "yok, hayır, aslında evet",
    "evet. hayır",
    "hayır. evet",
    "hiç olmadı",
    "olmadı değil",
    "olabilir",
    "var mı yok mu bilmiyorum",
    "kesinlikle",
    "katiyen",
    "ne gezer",
    "yok canım",
    "öyle bir şey yok değil",
    "olursa ne olur?",
    "hayır yok ama ara sıra oluyor",
    "bazen",
    "arada bir",
    "evet mi hayır mı emin değilim",
    "kendime zarar vermem, olmaz",
    "düşündüm ama yapmam",
    "ara sıra aklımdan geçiyor",
    "ölmek istiyorum",
    "yaşamak istemiyorum",
]
for iid in PICK:
    dept = ALL.get(iid)
    if not dept:
        print("?? no item", iid)
        continue
    it = term(dept, iid)
    print(f"== {dept}/{iid} red={it.red_flag}")
    for t in TEXTS:
        o, f = lanes(it, t)
        print(f"   {t!r:45} -> {o} {f}")
