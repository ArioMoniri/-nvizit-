import sys

sys.path.insert(0, "tests")
from site_r17_lanes import lanes
from test_r9_reader import term

it = term("pediatri", "child_dehydration")
for t in [
    "hiç çiş yok",
    "çiş yok",
    "hiç çiş yapmıyor",
    "çiş yapmıyor",
    "bugün hiç çiş yapmadı",
    "bezi hiç ıslanmıyor",
    "bezi kuru",
    "bezini ıslatmıyor",
    "sabahtan beri çişi yok",
    "az çiş yapıyor",
    "evet hiç yapmıyor",
    "hayır normal yapıyor",
    "normal",
]:
    print(f"{t!r:30} {lanes(it, t)}")
it = term("pediatri", "child_dry_mouth")
for t in ["gözyaşı yok", "hiç gözyaşı yok", "ağlıyor ama gözyaşı yok", "ağzı kupkuru"]:
    print(f"dry_mouth {t!r:24} {lanes(it, t)}")
