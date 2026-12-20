"""P6 at the reply reader for the reliever question (pack revision 21, review of the build, N2): "Son günlerde
nefes açıcı (kurtarıcı) spreyinizin etkisi azaldı mı?" asks whether the reliever helps less, so a reply that
says a reliever-failing cue of the two signed rows ("yetmiyor", "hiç etki etmiyor", "işe yaramadı") is never
read as "no", whatever is said before or after it ("hayır işe yaramıyor"). The item feeds the RED rule
``r_reliever_failing_severe``. The reading is a checked yes, for the patient to confirm."""

from __future__ import annotations

from hypothesis import given, settings
from hypothesis import strategies as st

from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.decision_model import alert_rows, load_tables, table_terms
from onvizit_protocols.understand import understand
from properties.machine import REGISTRY, REPO_PACKS

DEPT, ITEM = "gogus_hastaliklari", "reliever_failing"
TABLE = load_tables(REPO_PACKS.parent / "decision")[DEPT]
CUES = sorted({" ".join(c) for row in alert_rows(TABLE, ITEM) for c in row.cues})
NAMES = ("nefes acici", "sprey", "ventolin", "fisfis", "pompa", "inhaler", "salbutamol")
# A cue stem as a whole word: a negated stem ("yetmi", "rahatlatmi") in the present, the rest as signed.
ENDINGS = {"mi": ("yor", "yo", "yor artık", "yo hiç"), "mu": ("yor", "yorum")}
BEFORE = ["", "hayır ", "hayir ", "yok ", "evet ", "dedim ya ", "valla ", "yok yani ", "hayır hayır "]
AFTER = [
    "",
    " artık",
    " dün gece",
    " eskisi gibi",
    ", ne yapayım",
    " ama yine de kullanıyorum",
    " doktor bey",
]


def _said(cue: str, with_name: bool, ending: int) -> str:
    words = cue.split()
    if not with_name:
        words = words[2:] if words[:2] == ["nefes", "acici"] else words[1:]
    last = words[-1]
    tails = next((t for stem, t in ENDINGS.items() if last.endswith(stem)), None)
    if tails is not None:
        words[-1] = last + tails[ending % len(tails)]
    return " ".join(words)


def _terms():
    """The item as the booth reads it (the table's terms beside the pack's)."""
    return table_terms(TABLE, item_terms(REGISTRY.pack(DEPT), ITEM, [REGISTRY.localized(DEPT, "tr")]))


def test_p06_the_reliever_cues_are_under_test() -> None:
    # Pack revision 22 (item P5 of the review of revision 21): 20 more cues on the second row (was 154).
    assert len(CUES) == 174 and all(c.startswith(tuple(n.split()[0] for n in NAMES)) for c in CUES)


@settings(max_examples=400, deadline=None)
@given(
    st.sampled_from(CUES),
    st.booleans(),
    st.integers(min_value=0, max_value=3),
    st.sampled_from(BEFORE),
    st.sampled_from(AFTER),
)
def test_p06_a_reliever_failing_reply_is_never_no(
    cue: str, with_name: bool, ending: int, before: str, after: str
) -> None:
    text = before + _said(cue, with_name, ending) + after
    got = understand(_terms(), text)
    values = [c.value for c in got.candidates]
    assert "no" not in values, (text, got)
