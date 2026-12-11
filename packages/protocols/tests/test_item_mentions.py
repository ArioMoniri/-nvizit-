"""Item mentions shared by the extraction guards and the API reply facts (round 2, R2-M2)."""

from __future__ import annotations

import pytest

from onvizit_protocols.answer_support import ItemTerms
from onvizit_protocols.item_mentions import (
    is_unknown_value,
    reply_fact_drop,
    term_score,
    tokens,
    told_positive,
)

URINATION = ItemTerms(item_id="urination_change", kind="yes_no", labels=("İdrarda değişiklik",))
DIABETES = ItemTerms(item_id="diabetes", kind="yes_no", labels=("Diyabet (şeker hastalığı)",))


@pytest.mark.parametrize(
    ("item", "text", "told"),
    [
        (URINATION, "bir de tuvalet çok gitmek. gece de kalkmak 3 4 defa", True),
        (URINATION, "tuvalet sorunum yok", False),
        (URINATION, "tuvalet bilmiyorum", False),
        (URINATION, "ben 2 ay çok su içmek", False),
        (DIABETES, "babam şeker hastası var", True),  # the subject is the guards' business
        (DIABETES, "şeker yok galiba", False),
    ],
)
def test_told_positive(item: ItemTerms, text: str, told: bool) -> None:
    assert told_positive(item, text) is told


def test_term_score_uses_labels_and_synonyms() -> None:
    assert term_score(URINATION, tokens("idrarda değişiklik var")) > term_score(URINATION, tokens("tuvalet"))
    assert term_score(URINATION, tokens("tuvalet")) > 0
    assert term_score(URINATION, tokens("su içmek")) == 0


# ------------------------------------------------------------------ round 3 (M1): the answer turn's scope

BLOOD_GROUP = ItemTerms(
    item_id="blood_group",
    kind="single_choice",
    labels=("Kan grubu",),
    options={"a_rh_pozitif": ("A Rh pozitif",), "bilmiyorum": ("Bilmiyorum",)},
)
HEIGHT = ItemTerms(item_id="height_cm", kind="number", labels=("Boy (beyan)",), unit="cm")
WEIGHT = ItemTerms(item_id="weight_kg", kind="number", labels=("Kilo (beyan)",), unit="kg")
MEDICINES = ItemTerms(item_id="medicine_list", kind="free_text", labels=("Kullanılan ilaçlar",))
ALLERGIES = ItemTerms(item_id="allergies", kind="yes_no", labels=("Alerji",))
HYPERTENSION = ItemTerms(item_id="hypertension", kind="yes_no", labels=("Yüksek tansiyon",))
MEDICINE_REPLY = "tansiyon hapi. adini bilmeyrum dedim. beyaz kucuk bi hap sabahlari"


@pytest.mark.parametrize(
    ("item", "value", "text", "current", "related", "reason"),
    [
        (BLOOD_GROUP, "bilmiyorum", MEDICINE_REPLY, MEDICINES, False, "unknown_not_named"),
        (BLOOD_GROUP, "bilmiyorum", "alerji yok bilmemek", ALLERGIES, False, "unknown_not_named"),
        (BLOOD_GROUP, "bilmiyorum", "kan grubumu bilmiyorum", MEDICINES, False, None),
        (BLOOD_GROUP, "a_rh_pozitif", "A Rh pozitif", MEDICINES, False, "not_named"),
        (WEIGHT, 75, "bir yetmiş beş", HEIGHT, False, "not_named"),
        (WEIGHT, 75, "bir yetmiş beş, kilomu bilmem", HEIGHT, False, "number_used"),
        (WEIGHT, 75, "bir yetmiş beş kilo", HEIGHT, False, None),  # "about 75 kilos": its own word
        (WEIGHT, 80, "boyum 175, kilom 80", HEIGHT, False, None),
        (HYPERTENSION, "yes", MEDICINE_REPLY, MEDICINES, False, None),  # named: "tansiyon"
        (ALLERGIES, "unknown", MEDICINE_REPLY, MEDICINES, True, "unknown_not_named"),
        (ALLERGIES, "yes", MEDICINE_REPLY, MEDICINES, True, None),  # related: same module
    ],
)
def test_reply_fact_drop(item, value, text, current, related, reason) -> None:
    assert reply_fact_drop(item, value, text, current, related) == reason


def test_unknown_options() -> None:
    assert is_unknown_value(BLOOD_GROUP, "bilmiyorum") and is_unknown_value(HYPERTENSION, "unknown")
    assert not is_unknown_value(BLOOD_GROUP, "a_rh_pozitif") and not is_unknown_value(HYPERTENSION, "no")
