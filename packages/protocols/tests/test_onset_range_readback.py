"""C-TRAIN test_m3 (v1.0.0 hotfix): an onset said as a range reads back as told, display only."""

from __future__ import annotations

import pytest

from onvizit_protocols.story import onset_range_said, with_onset_range

BUCKET = "Birkaç ay önce ya da daha da önce"
READBACK = "Ağrının yeri: göğüs. Şikâyetiniz birkaç ay önce ya da daha da önce başladı."
STORY = "merhaba. 4 5 aydir merdiven cikarken bogrum sikisiyi, durunca geciyi"


def _row(*evidence: dict, value_tr: str = BUCKET) -> dict:
    return {"item_id": "onset", "status": "answered", "value_tr": value_tr, "evidence": list(evidence)}


@pytest.mark.parametrize(
    "text,found",
    [
        ("4 5 aydir", (4, 5, "ay")),
        ("4-5 ay oldu", (4, 5, "ay")),
        ("4 ile 5 ay önce", (4, 5, "ay")),
        ("3 4 haftadır", (3, 4, "hafta")),
        ("5 aydır", None),
        ("birkaç aydır", None),
        ("2 9 aydır", None),
    ],
)
def test_the_range_said(text: str, found: tuple | None) -> None:
    assert onset_range_said(text) == found


def test_a_range_told_in_the_story_reads_back_as_told() -> None:
    row = _row({"kind": "narrative_span", "ref": f"{STORY}#9-52"})
    out = with_onset_range(READBACK, [row], {"onset": {"value": "months"}}, "tr")
    assert out == "Ağrının yeri: göğüs. Şikâyetiniz 4-5 ay önce başladı."


def test_a_range_said_to_the_onset_question_reads_back_as_told() -> None:
    row = _row(
        {"kind": "answer", "ref": "event:22"},
        {"kind": "note", "ref": "4 5 ay oldi"},
        value_tr=f"{BUCKET} (4 5 ay oldu)",
    )
    out = with_onset_range(READBACK, [row], {"onset": {"value": "months"}}, "tr")
    assert "Şikâyetiniz 4-5 ay önce başladı." in out


@pytest.mark.parametrize(
    "said,code",
    [
        ("birkac aydur", "months"),  # no number: the signed bucket stays
        ("5 aydir", "months"),  # one number: not a range (its own path)
        ("3 4 haftadir", "months"),  # a range of another bucket: never read over the stored one
    ],
)
def test_otherwise_the_signed_bucket_stays(said: str, code: str) -> None:
    row = _row({"kind": "narrative_span", "ref": f"{said}#0-{len(said)}"})
    assert with_onset_range(READBACK, [row], {"onset": {"value": code}}, "tr") == READBACK


def test_the_patients_quoted_complaint_is_never_rewritten() -> None:
    """Verifier: only the onset sentence carries the range; the same words in the quote stay as said."""
    quote = "Şikâyetinizi kendi sözlerinizle şöyle anlattınız: birkaç gün önce başladı 2 3 gündür."
    text = f"{quote} Şikâyetiniz birkaç gün önce başladı."
    row = _row({"kind": "note", "ref": "2 3 gündür"}, value_tr="Birkaç gün önce")
    out = with_onset_range(text, [row], {"onset": {"value": "few_days"}}, "tr")
    assert out == f"{quote} Şikâyetiniz 2-3 gün önce başladı."


def test_a_garbled_span_reads_nothing() -> None:
    row = _row({"kind": "narrative_span", "ref": f"{STORY}#52-9"})
    assert with_onset_range(READBACK, [row], {"onset": {"value": "months"}}, "tr") == READBACK
