"""C-MED re-ask ruling: the owner-approved staff lines of ``_onvizit.retold`` (``previsit.retold_lines``),
one per reason, word for word, and their place on the Records card (the told-denied «Dikkat» block). The
mapping is total: every reason the engine (or the row's stop write) can give has exactly one approved
string (``answered_otherwise``: the re-asked line with the answer the item got, or the catch-all), or is
``history``, data only by ruling. Every line has two forms: with the patient's words, and the
owner-approved words-unreadable form (``words`` null: the vault could not be read at the row write)."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from onvizit_protocols import previsit
from onvizit_protocols.previsit_html import _attention

ENGINE_SRC = (Path(previsit.__file__).parent / "engine.py").read_text(encoding="utf-8")
HEAD = "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: «kolum uyuştu»."
WORDS = "kolum uyuştu"
UNREADABLE = (
    "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı; sözleri şu anda kayıttan "
    "okunamıyor."
)
#: Both forms of every line: the words, and none (words null; "" is read the same).
FORMS = [pytest.param(WORDS, HEAD, id="words"), pytest.param(None, UNREADABLE, id="unreadable")]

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


def _entry(
    status: str, reason: str | None, answer: str | None = None, words: str | None = WORDS
) -> dict[str, object]:
    return {
        "item_id": "sudden_speech_difficulty",
        "words": words,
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
    # Owner ruling: every reason has a line in BOTH forms (words present, words null); history in neither.
    for words in (WORDS, None):
        for reason in not_reasked:
            lines = previsit.retold_lines([_entry("not_reasked", reason, words=words)])
            assert len(lines) == (reason not in previsit.RETOLD_NO_LINE), (reason, words)
        for reason in unanswered | {"timeout"}:
            assert len(previsit.retold_lines([_entry("unanswered", reason, words=words)])) == 1, (
                reason,
                words,
            )
        assert len(previsit.retold_lines([_entry("answered", None, "Evet", words=words)])) == 1


@pytest.mark.parametrize(("words", "head"), FORMS)
def test_an_unmapped_reason_never_fails_the_row(words: str | None, head: str) -> None:
    """Verifier pass 3: the row write never fails on a line. A reason with no approved words (the test
    above fails CI for any the engine gives) takes the approved catch-all when unanswered, and has no line
    (the data entry stays) when not re-asked."""
    [line] = previsit.retold_lines([_entry("unanswered", "power_cut", words=words)])
    assert line["text_tr"] == f"{head} Yeniden soruldu; yanıt: yanıt alınamadı (yanıt kaydedilemedi)."
    assert previsit.retold_lines([_entry("not_reasked", "new_reason", words=words)]) == []


@pytest.mark.parametrize("words", [None, ""])
def test_no_words_gives_the_words_unreadable_line(words: str | None) -> None:
    """Owner-approved: the reply's words could not be read back (``words`` null) → the words-unreadable
    form of the same line, character for character (no line before this ruling); the data entry stays."""
    [line] = previsit.retold_lines([_entry("answered", None, "Evet", words=words)])
    assert line["text_tr"] == f"{UNREADABLE} Yeniden soruldu; yanıt: Evet."
    assert line["text_tr"] == previsit.RETOLD_UNREADABLE_LINE_TR.replace("{yanıt}", "Evet")
    [line] = previsit.retold_lines([_entry("not_reasked", "on_screen", words=words)])
    assert line["text_tr"] == f"{UNREADABLE} Yeniden sorulmadı (soru o anda ekrandaydı)."
    assert "{" not in line["text_tr"]


@pytest.mark.parametrize(("words", "head"), FORMS)
def test_answered_line(words: str | None, head: str) -> None:
    [line] = previsit.retold_lines([_entry("answered", None, "Evet", words=words)])
    assert line["text_tr"] == f"{head} Yeniden soruldu; yanıt: Evet."
    assert line["rule_id"] == "retold_sudden_speech_difficulty"


@pytest.mark.parametrize(("words", "head"), FORMS)
@pytest.mark.parametrize(("reason", "neden"), sorted(UNANSWERED.items()))
def test_unanswered_line(reason: str, neden: str, words: str | None, head: str) -> None:
    [line] = previsit.retold_lines([_entry("unanswered", reason, words=words)])
    assert line["text_tr"] == f"{head} Yeniden soruldu; yanıt: yanıt alınamadı ({neden})."


@pytest.mark.parametrize(("words", "head"), FORMS)
@pytest.mark.parametrize(("reason", "neden"), sorted(NOT_REASKED.items()))
def test_not_reasked_line(reason: str, neden: str, words: str | None, head: str) -> None:
    [line] = previsit.retold_lines([_entry("not_reasked", reason, words=words)])
    assert line["text_tr"] == f"{head} Yeniden sorulmadı ({neden})."


@pytest.mark.parametrize(("words", "head"), FORMS)
@pytest.mark.parametrize(
    ("answer", "yanit"),
    [("Hayır", "Hayır"), ("Evet", "Evet"), (None, "yanıt alınamadı (yanıt kaydedilemedi)")],
)
def test_answered_otherwise_line(answer: str | None, yanit: str, words: str | None, head: str) -> None:
    """Gate ruling: the re-asked line with the answer the item got (the patient's own list «hiçbiri» or a
    told card they confirmed), else the catch-all; no new wording."""
    [line] = previsit.retold_lines([_entry("unanswered", "answered_otherwise", answer, words=words)])
    assert line["text_tr"] == f"{head} Yeniden soruldu; yanıt: {yanit}."


@pytest.mark.parametrize("words", [WORDS, None])
def test_no_line(words: str | None) -> None:
    """History stays data only in both forms; a re-ask still waiting has no line yet."""
    assert previsit.retold_lines([_entry("not_reasked", "history", words=words)]) == []
    assert previsit.retold_lines([_entry("reasked", None, words=words)]) == []


def test_the_lines_are_on_the_card_in_the_dikkat_block() -> None:
    """Fix B: the Records card shows each retold line in the told-denied «Dikkat» block, after them."""
    told = {"rule_id": "told_denied_x", "item_ids": ["x"], "text_tr": "çelişki"}
    lines = previsit.retold_lines(
        [
            _entry("unanswered", "left"),
            _entry("answered", None, "Evet"),
            _entry("not_reasked", "red", words=None),
        ]
    )
    html = _attention({"staff_lines": [told, *lines]})
    assert html.startswith('<section class="att" data-block="told_denied"><h2>Dikkat</h2>')
    assert html.index("çelişki") < html.index("yanıt alınamadı (hasta ayrıldı)") < html.index("yanıt: Evet.")
    assert html.index("yanıt: Evet.") < html.index("kayıttan okunamıyor")
