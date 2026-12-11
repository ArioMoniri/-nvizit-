"""Item mentions shared by the extraction guards and the API reply facts (round 2, R2-M2)."""

from __future__ import annotations

import pytest

from onvizit_protocols.answer_support import ItemTerms
from onvizit_protocols.item_mentions import term_score, tokens, told_positive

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
