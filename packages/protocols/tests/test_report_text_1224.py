"""Doctor-report text of the 2026-12-24 demo visits (C-FORM, v1.0.1; kit/demo-1224/REPORT.md, local only).

* A raw "unknown" in the allergies ("Şunlara alerjisi olduğunu söylüyor: unknown, Gluten").
* Internal labels in the note: "En kötü anındaki şiddet (sorulan): 8 / 10", "Şikâyetin şiddeti (sözle): Orta".
* Age and sex the appointment gave read as told ("Cinsiyet olarak erkek belirtiyor").
* "Başka bir şey yok" kept in the chief complaint.
* A known onset beside "bilmediğini: başlayalı geçen hafta" in the note's sentences.

The answers are simulated; no identifier is copied.
"""

from __future__ import annotations

from typing import Any

import pytest
from test_story import a, repo

from onvizit_protocols import story
from onvizit_protocols.narrative_fill import complaint_from_narrative
from onvizit_protocols.summary import build_patient_summary, render_value


def _rows(dept: str, answers: dict[str, Any], voice: str) -> list[dict[str, Any]]:
    reg = repo()
    summary = build_patient_summary(
        reg.pack(dept), list(answers), answers, [], set(), "GREEN", None, voice=voice
    )
    return [i for sec in summary["sections"] for i in sec["items"]]


def staff(dept: str, answers: dict[str, Any]) -> str:
    rows = _rows(dept, answers, "staff")
    return story.story_text(repo().pack(dept), rows, answers, "tr", voice="staff")


def patient(dept: str, answers: dict[str, Any]) -> str:
    rows = _rows(dept, answers, "patient")
    return story.story_text(repo().pack(dept), rows, answers, "tr")


def note_sentences(dept: str, answers: dict[str, Any]) -> list[str]:
    rows = _rows(dept, answers, "staff")
    return [s.text for s in story.template_sentences(repo().pack(dept), rows, answers, "tr", voice="staff")]


def appointment(value: Any) -> dict[str, Any]:
    return {"value": value, "source": "appointment", "evidence": [{"kind": "answer", "ref": "event:2"}]}


BASE = {"chief_complaint": a("merdiven çıkınca göğsümde baskı oluyor")}


# ---------------------------------------------------------------- the raw "unknown"


def test_an_unknown_list_answer_added_to_never_shows_the_code() -> None:
    item = repo().pack("ortopedi").items["allergy_list"]
    assert render_value(item, "unknown, Gluten") == "Gluten"
    assert render_value(item, "Gluten, unknown") == "Gluten"
    assert render_value(item, "unknown") == "Bilmiyorum"
    assert render_value(item, "kedi tüyü, toz") == "kedi tüyü, toz"
    text = staff("ortopedi", {**BASE, "allergies": a("yes"), "allergy_list": a("unknown, Gluten")})
    assert "unknown" not in text and "Gluten" in text, text


# ---------------------------------------------------------------- internal labels


def test_the_verbal_and_the_asked_worst_severity_read_without_internal_labels() -> None:
    answers = {**BASE, "severity": a("unknown"), "severity_verbal": a("orta"), "severity_worst": a(8)}
    text = staff("kardiyoloji", answers)
    assert "(sözle)" not in text and "(sorulan)" not in text, text
    assert "Şikâyetinin şiddetini sözle şöyle anlatıyor: orta." in text, text
    assert "En kötü anında şiddetini 10 üzerinden 8 olarak veriyor." in text, text
    told = patient("kardiyoloji", answers)
    assert "(sözle)" not in told and "(sorulan)" not in told, told
    assert "Şikâyetinizin şiddetini sözle şöyle anlattınız: orta." in told, told


# ---------------------------------------------------------------- age and sex from the appointment


def test_age_and_sex_from_the_appointment_read_as_the_appointments() -> None:
    answers = {**BASE, "age_years": appointment(61), "sex": appointment("erkek")}
    text = staff("kardiyoloji", answers)
    assert "Randevu bilgisine göre: 61 yaş, erkek." in text, text
    assert "belirtiyor" not in text.split("Randevu bilgisine göre")[1], text
    assert "Cinsiyet olarak" not in text and "Hasta 61 yaşında" not in text, text
    assert "Randevu bilginize göre: 61 yaş, erkek." in patient("kardiyoloji", answers)
    # One sentence in the note's sentences too, stating both facts.
    lines = [s for s in note_sentences("kardiyoloji", answers) if "Randevu" in s]
    assert lines == ["Randevu bilgisine göre: 61 yaş, erkek."], lines


def test_a_told_age_keeps_its_own_sentence() -> None:
    text = staff("kardiyoloji", {**BASE, "age_years": a(61)})
    assert "Hasta 61 yaşında." in text and "Randevu" not in text, text


def test_only_the_appointments_part_is_read_as_the_appointments() -> None:
    text = staff("kardiyoloji", {**BASE, "age_years": appointment(61), "sex": a("erkek")})
    assert "Randevu bilgisine göre: 61 yaş." in text and "Cinsiyet olarak erkek belirtiyor." in text, text


# ---------------------------------------------------------------- the chief complaint


@pytest.mark.parametrize(
    ("text", "want"),
    [
        (
            "merdiven çıkınca göğsümde baskı oluyor, Başka bir şey yok",
            "merdiven çıkınca göğsümde baskı oluyor",
        ),
        ("başım ağrıyor, başka şikayetim yok", "başım ağrıyor"),
        ("göğsümde baskı var, hepsi bu kadar", "göğsümde baskı var"),
        # A denied place is the patient's words, never a closing.
        ("başım ağrıyor, başka bir yerde yok", "başım ağrıyor, başka bir yerde yok"),
    ],
)
def test_a_closing_clause_is_not_part_of_the_complaint(text: str, want: str) -> None:
    got = complaint_from_narrative(text)
    assert got is not None and got[0] == want


@pytest.mark.parametrize("text", ["Başka bir şey yok", "başka yok", "yok, bu kadar"])
def test_a_closing_turn_gives_no_complaint(text: str) -> None:
    assert complaint_from_narrative(text, history_alone=False) is None


# ---------------------------------------------------------------- the onset


def test_a_known_onset_is_not_read_beside_an_unknown_onset_count() -> None:
    answers = {**BASE, "onset": a("few_days"), "onset_days_count": a(2), "onset_weeks_count": a("unknown")}
    lines = note_sentences("kardiyoloji", answers)
    assert "Şikâyeti 2 gün önce başlamış." in lines, lines
    assert not any("bilmediğini" in s for s in lines), lines
    assert "bilmediğini" not in staff("kardiyoloji", answers)


def test_a_told_onset_count_alone_drops_the_unknown_ones_too() -> None:
    lines = note_sentences(
        "kardiyoloji", {**BASE, "onset_days_count": a(2), "onset_weeks_count": a("unknown")}
    )
    assert any("2 gün" in s for s in lines) and not any("bilmediğini" in s for s in lines), lines


def test_an_unknown_onset_count_alone_is_still_read() -> None:
    lines = note_sentences("kardiyoloji", {**BASE, "onset_weeks_count": a("unknown")})
    assert any("bilmediğini" in s for s in lines), lines


@pytest.mark.parametrize(
    ("lang", "want"),
    [
        ("en", "From your appointment: age 61, male."),
        ("ar", "حسب بيانات موعدكم: العمر 61، ذكر."),
        ("ru", "По данным Вашей записи: возраст 61, мужской."),
    ],
)
def test_the_appointments_age_is_said_in_the_booth_language(lang: str, want: str) -> None:
    reg = repo()
    answers = {**BASE, "age_years": appointment(61), "sex": appointment("erkek")}
    localized = reg.localized("kardiyoloji", lang)
    summary = build_patient_summary(
        reg.pack("kardiyoloji"), list(answers), answers, [], set(), "GREEN", localized, voice="patient"
    )
    rows = [i for sec in summary["sections"] for i in sec["items"]]
    text = story.story_text(reg.pack("kardiyoloji"), rows, answers, lang, localized=localized)
    assert want in text and "yaş" not in text, text


@pytest.mark.parametrize(("code", "want"), [("az", "mild"), ("orta", "moderate"), ("cok", "severe")])
def test_the_verbal_severity_in_english_is_an_adjective(code: str, want: str) -> None:
    """Owner sign-off 2026-12-26: "moderate", never the option's adverbial "moderately"."""
    reg = repo()
    answers = {**BASE, "severity": a("unknown"), "severity_verbal": a(code)}
    localized = reg.localized("kardiyoloji", "en")
    summary = build_patient_summary(
        reg.pack("kardiyoloji"), list(answers), answers, [], set(), "GREEN", localized, voice="patient"
    )
    rows = [i for sec in summary["sections"] for i in sec["items"]]
    text = story.story_text(reg.pack("kardiyoloji"), rows, answers, "en", localized=localized)
    assert f"In words, you described the severity as: {want}." in text, text
