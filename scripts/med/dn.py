import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

for d, i in [
    ("beyin_cerrahisi", "sudden_one_side_weakness"),
    ("endokrinoloji", "self_harm_thoughts"),
    ("gogus_hastaliklari", "coughing_blood"),
]:
    it = term(d, i)
    for t in [
        "yok değil",
        "yok da değil",
        "olmadı değil",
        "olmuyor değil",
        "öyle bir şey yok değil",
        "var",
        "yok sayılmaz",
        "hiç yok değil",
        "kanama yok değil",
        "güçsüzlük yok değil",
        "yok değil var",
        "yok değil, var",
    ]:
        print(i, repr(t), lanes(it, t))
