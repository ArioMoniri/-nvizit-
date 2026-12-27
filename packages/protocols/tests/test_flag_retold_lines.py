"""C-MED re-ask ruling: the owner-approved staff lines of ``_onvizit.retold`` (``previsit.retold_lines``),
one per reason, word for word, and their place on the Records card (the told-denied «Dikkat» block). The
mapping is total: every reason the engine (or the row's stop write) can give has exactly one approved
string (``answered_otherwise``: the re-asked line with the answer the item got, or the catch-all), or is
``history``, data only by ruling."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from onvizit_protocols import previsit
from onvizit_protocols.previsit_html import _attention

ENGINE_SRC = (Path(previsit.__file__).parent / "engine.py").read_text(encoding="utf-8")
HEAD = "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: «kolum uyuştu»."
WORDS = "kolum uyuştu"

UNANSWERED = {
    "finished_early": "hasta erken bitirdi",
    "left": "hasta ayrıldı",
    "timeout": "hasta ayrıldı",
    "card_rejected": "soru reddedildi",
    "safety_only": "hasta yanıtlamak istemedi",
    "end_check": "son kontrol başladı",
    "red": "bu sırada durum KIRMIZI oldu",
    "not_answered": "yanıt kaydedilemedi",
}
NOT_REASKED = {
    "red": "durum zaten KIRMIZI idi",
    "end_check": "son kontrol başlamıştı",
    "not_question_phase": "soru aşaması bitmişti",
    "not_own_answer": "«Hayır» yanıtı hastadan gelmedi",
    "on_screen": "soru o anda ekrandaydı",
    "waiting": "aynı bilgi zaten onay bekliyordu",
}


def _entry(status: str, reason: str | None, answer: str | None = None) -> dict[str, object]:
    return {
        "item_id": "sudden_speech_difficulty",
        "words": WORDS,
        "status": status,
        "reason": reason,
        "answer": answer,
    }


def _engine_reasons() -> tuple[set[str], set[str]]:
    """The reasons the engine's code gives: ``_retold_open``'s returns (not re-asked) and ``_settle_retold``'s
    (unanswered), read from its source so a new one cannot slip past this test."""
    open_src = ENGINE_SRC[ENGINE_SRC.index("def _retold_open") : ENGINE_SRC.index("def _flag_retold")]
    flag_src = ENGINE_SRC[ENGINE_SRC.index("def _flag_retold") : ENGINE_SRC.index("def _settle_retold")]
    settle_src = ENGINE_SRC[ENGINE_SRC.index("def _settle_retold") : ENGINE_SRC.index("def _supersede")]
    not_reasked = set(re.findall(r'return "([a-z_]+)"', open_src)) | set(
        re.findall(r'asked_again else "([a-z_]+)"', flag_src)
    )
    unanswered = set(re.findall(r'reason = "([a-z_]+)"', settle_src)) | set(
        re.findall(r'"unanswered", "([a-z_]+)"', settle_src)
    )
    return not_reasked, unanswered


def test_the_mapping_is_total() -> None:
    not_reasked, unanswered = _engine_reasons()
    assert not_reasked == {*NOT_REASKED, "history"}
    assert unanswered | {"timeout"} == {*UNANSWERED, "answered_otherwise"}  # timeout: the row's stop write
    for reason in not_reasked - previsit.RETOLD_NO_LINE:
        assert reason in previsit.RETOLD_NOT_REASKED_REASON_TR, reason
    for reason in (unanswered | {"timeout", "left"}) - previsit.RETOLD_NO_LINE - {"answered_otherwise"}:
        assert reason in previsit.RETOLD_UNANSWERED_REASON_TR, reason
    assert previsit.RETOLD_NO_LINE == {"history"}
    assert previsit.RETOLD_ANSWERED_OTHERWISE == "answered_otherwise"  # the answer's label, or the catch-all


def test_an_unmapped_reason_never_fails_the_row() -> None:
    """Verifier pass 3: the row write never fails on a line. A reason with no approved words (the test
    above fails CI for any the engine gives) takes the approved catch-all when unanswered, and has no line
    (the data entry stays) when not re-asked."""
    [line] = previsit.retold_lines([_entry("unanswered", "power_cut")])
    assert line["text_tr"] == f"{HEAD} Yeniden soruldu; yanıt: yanıt alınamadı (yanıt kaydedilemedi)."
    assert previsit.retold_lines([_entry("not_reasked", "new_reason")]) == []


@pytest.mark.parametrize("words", [None, ""])
def test_no_words_no_line(words: str | None) -> None:
    """Current behaviour, pinned as is (the gate decides on any wording): the reply's words could not be
    read back (``words`` null): no line; the row's data entry stays."""
    assert previsit.retold_lines([{**_entry("answered", None, "Evet"), "words": words}]) == []


def test_answered_line() -> None:
    [line] = previsit.retold_lines([_entry("answered", None, "Evet")])
    assert line["text_tr"] == f"{HEAD} Yeniden soruldu; yanıt: Evet."
    assert line["rule_id"] == "retold_sudden_speech_difficulty"


@pytest.mark.parametrize(("reason", "neden"), sorted(UNANSWERED.items()))
def test_unanswered_line(reason: str, neden: str) -> None:
    [line] = previsit.retold_lines([_entry("unanswered", reason)])
    assert line["text_tr"] == f"{HEAD} Yeniden soruldu; yanıt: yanıt alınamadı ({neden})."


@pytest.mark.parametrize(("reason", "neden"), sorted(NOT_REASKED.items()))
def test_not_reasked_line(reason: str, neden: str) -> None:
    [line] = previsit.retold_lines([_entry("not_reasked", reason)])
    assert line["text_tr"] == f"{HEAD} Yeniden sorulmadı ({neden})."


@pytest.mark.parametrize(
    ("answer", "yanit"),
    [("Hayır", "Hayır"), ("Evet", "Evet"), (None, "yanıt alınamadı (yanıt kaydedilemedi)")],
)
def test_answered_otherwise_line(answer: str | None, yanit: str) -> None:
    """Gate ruling: the re-asked line with the answer the item got (the patient's own list «hiçbiri» or a
    told card they confirmed), else the catch-all; no new wording."""
    [line] = previsit.retold_lines([_entry("unanswered", "answered_otherwise", answer)])
    assert line["text_tr"] == f"{HEAD} Yeniden soruldu; yanıt: {yanit}."


@pytest.mark.parametrize(("status", "reason"), [("not_reasked", "history")])
def test_no_line(status: str, reason: str) -> None:
    assert previsit.retold_lines([_entry(status, reason)]) == []
    assert previsit.retold_lines([_entry("reasked", None)]) == []  # still waiting: no line yet


def test_the_lines_are_on_the_card_in_the_dikkat_block() -> None:
    """Fix B: the Records card shows each retold line in the told-denied «Dikkat» block, after them."""
    told = {"rule_id": "told_denied_x", "item_ids": ["x"], "text_tr": "çelişki"}
    lines = previsit.retold_lines([_entry("unanswered", "left"), _entry("answered", None, "Evet")])
    html = _attention({"staff_lines": [told, *lines]})
    assert html.startswith('<section class="att" data-block="told_denied"><h2>Dikkat</h2>')
    assert html.index("çelişki") < html.index("yanıt alınamadı (hasta ayrıldı)") < html.index("yanıt: Evet.")
