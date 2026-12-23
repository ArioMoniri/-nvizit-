import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import REG, term

pk = REG.pack("kadin_dogum")
rins = set()


def walk(w):
    if isinstance(w, dict):
        if "item" in w:
            rins.add(w["item"])
        for v in w.values():
            walk(v)
    elif isinstance(w, list):
        for v in w:
            walk(v)


for d in REG.departments():
    for _r in REG.pack(d.code).red_rules if hasattr(REG.pack(d.code), "red_rules") else []:
        pass
for i in [
    "obs_severe_headache_vision",
    "obs_sudden_swelling",
    "obs_upper_abdominal_pain",
    "on_blood_thinner",
    "cp_breathless",
]:
    dept = next((d.code for d in REG.departments() if i in REG.pack(d.code).items), None)
    if not dept:
        print("no", i)
        continue
    it = term(dept, i)
    for t in [
        "yok değil",
        "olmadı değil",
        "değil mi",
        "fark etmedim",
        "baş ağrısı. hayır",
        "hayır",
        "yok",
        "evet",
    ]:
        print(f"{i[:26]:26} red={it.red_flag!s:5} {t!r:22} {lanes(it, t)}")
