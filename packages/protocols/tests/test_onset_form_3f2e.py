"""Kit 3f.2e (owner test): the one onset answer, read by the deterministic reader, fills the signed form
map's three onset fields (muayene-2, frmnewcomplaint): ``calcDate`` (count), ``chkTime`` (G/W/M/Y only)
and ``dtStartTime`` (dd.MM.yyyy, the visit date minus the duration). There is no hour unit: an answer in
hours is today (the map's ``today`` convention: the visit date, no count), its words go to the story."""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, form_map
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.understand import understand

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "content" / "forms").is_dir())
MAP = form_map.load(REPO_ROOT / "content" / "forms" / "muayene.yaml")
VISIT = date(2026, 12, 24)


@pytest.fixture(scope="module")
def onset_terms() -> Any:
    return item_terms(PackRegistry.load(REPO_PACKS).pack("kardiyoloji"), "onset")


def _answers(terms: Any, said: str) -> dict[str, Any]:
    u = understand(terms, said)
    assert u.candidates, said
    top = u.candidates[0]
    return {"onset": top.value, **dict(top.related)}


@pytest.mark.parametrize(
    ("said", "count", "unit", "start"),
    [
        ("3 saat önce", "", "", "24.12.2026"),  # no hour unit: today, the visit date
        ("bu sabah", "", "", "24.12.2026"),
        ("dün", "1", "G", "23.12.2026"),
        ("dün akşam", "1", "G", "23.12.2026"),
        ("3 gündür", "3", "G", "21.12.2026"),
        ("üç gün önce başladı", "3", "G", "21.12.2026"),
        ("2 haftadır", "2", "W", "10.12.2026"),
        ("geçen hafta", "1", "W", "17.12.2026"),
        ("4 ay önce", "4", "M", "24.08.2026"),
        ("2 yıldır", "2", "Y", "24.12.2024"),
    ],
)
def test_one_onset_answer_fills_count_unit_and_start(
    onset_terms: Any, said: str, count: str, unit: str, start: str
) -> None:
    content = form_map.build_form(_answers(onset_terms, said), visit_date=VISIT, field_map=MAP).content
    block = content["frmnewcomplaint"]
    assert (block["calcDate"], block["chkTime"], block["dtStartTime"]) == (count, unit, start), said
    assert block["chkTime"] in ("", "G", "W", "M", "Y")


def test_years_without_a_number_leave_no_invented_date(onset_terms: Any) -> None:
    content = form_map.build_form(
        _answers(onset_terms, "yıllardır"), visit_date=VISIT, field_map=MAP, story="Şikâyet: yıllardır."
    ).content
    block = content["frmnewcomplaint"]
    assert block["calcDate"] == "" and block["dtStartTime"] == ""  # never invented


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        ("başım ağrıyor, Dün başladı, artarak devam etti", "başım ağrıyor"),  # the owner's record
        ("karnım ağrıyor, bulantı var, 2 gündür", "karnım ağrıyor, bulantı var"),
        ("Üç gündür göğüs ağrısı", "Üç gündür göğüs ağrısı"),  # one clause: as written
        ("göğüs ağrısı, sol kola yayılıyor", "göğüs ağrısı, sol kola yayılıyor"),
    ],
)
def test_the_complaint_field_holds_the_complaint_not_its_onset_or_course(said: str, kept: str) -> None:
    content = form_map.build_form({}, visit_date=VISIT, field_map=MAP, complaint=said).content
    assert content["frmnewcomplaint"]["complaintdefination"] == kept


def _html(answers: dict[str, Any], story: str) -> str:
    from onvizit_protocols import previsit_html

    content = form_map.build_form(
        answers, visit_date=VISIT, field_map=MAP, complaint="Göğüs ağrısı", story=story
    ).content
    return previsit_html.render(content, MAP, content_sha256="a" * 64)


def test_the_staff_html_says_hours_from_the_story_words(onset_terms: Any) -> None:
    html = _html(_answers(onset_terms, "3 saat önce"), "Şikâyet ve seyir: 3 saat önce başlayan göğüs ağrısı.")
    assert "Başlangıç: 3 saat önce (bugün) · 24.12.2026" in html


def test_the_staff_html_says_days_from_the_form_fields(onset_terms: Any) -> None:
    html = _html(_answers(onset_terms, "3 gündür"), "Şikâyet ve seyir: 3 gündür göğüs ağrısı.")
    assert "Başlangıç: 3 gün önce · 21.12.2026" in html


def test_the_staff_html_says_this_morning(onset_terms: Any) -> None:
    html = _html(_answers(onset_terms, "bu sabah"), "Şikâyet ve seyir: bu sabah başladı.")
    assert "Başlangıç: bu sabah (bugün) · 24.12.2026" in html


@pytest.mark.parametrize(
    ("said", "amount"), [("3 saat önce", 3.0), ("yarım saat önce", 0.5), ("bu sabah", None)]
)
def test_hours_are_read_as_hours_and_kept_as_the_today_option(
    onset_terms: Any, said: str, amount: Any
) -> None:
    """C-MED condition: «3 saat önce» is read as 3 hours; the form keeps the option «Bugün» (no hour unit)."""
    u = understand(onset_terms, said)
    assert [c.value for c in u.candidates] == ["today"]
    assert u.duration is not None and (u.duration.unit, u.duration.amount) == ("hour", amount)


def test_the_staff_html_says_half_an_hour(onset_terms: Any) -> None:
    html = _html(_answers(onset_terms, "yarım saat önce"), "Şikâyet ve seyir: yarım saat önce başladı.")
    assert "Başlangıç: yarım saat önce (bugün) · 24.12.2026" in html
