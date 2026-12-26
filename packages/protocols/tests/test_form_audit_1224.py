"""Pre-visit form audit 2026-12-24 (C-FORM): the stored muayene form JSON and staff card, read against the
signed map ``content/forms/muayene.yaml`` (muayene-2) on 7 simulated rows.

* 1: the pain site ``4231_LM`` was "Baş" for hip, flank, stomach and back pain: the reply reader took a
  denied site ("başım ağrımıyor, kalçam ağrıyor") as said. A denied site gives nothing; nothing is guessed.
* 3: ``_onvizit.patient_questions`` kept the queue, logistics, irritated answers, the onset question said
  back and repeats. Only the questions for the doctor stay, once each.
* 4: "az değil" was the verbal severity "Az"; ``4229_LS`` was empty beside a told 0-10 severity of a pain.
* 5: a staff line with no ``rule_id`` (a pack's signed pattern note) never reached the card.
* 6: ``allergy_more`` was typed a medicine; an onset count left unknown after the onset was known.

The quoted replies are simulated patients' words, as in the audit; no identifier is copied.
"""

from __future__ import annotations

from datetime import date
from pathlib import Path
from typing import Any

import pytest
from test_r9_reader import term

from onvizit_protocols import form_map, previsit, previsit_html, story
from onvizit_protocols.patient_questions import for_doctor, is_noise
from onvizit_protocols.understand import understand

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "content" / "packs").is_dir())
SIGNED = form_map.load(ROOT / "content" / "forms" / "muayene.yaml")
EXAM = "ExaminationNoteForm"


def _sites(dept: str, text: str) -> list[Any]:
    return [c.value for c in understand(term(dept, "pain_sites"), text).candidates]


# ---------------------------------------------------------------- 1 the pain site


@pytest.mark.parametrize(
    ("dept", "text", "want"),
    [
        ("ortopedi", "başım ağrımıyor, kalçam ağrıyor", []),
        ("ortopedi", "hayır başım ağrımıyor", []),
        ("ortopedi", "kalçam ağrıyor, başım değil", []),
        ("ortopedi", "başımda yok", []),
        ("uroloji", "sol böğrüm, başım değil", ["sol_yan"]),
        ("beyin_cerrahisi", "başım ağrımıyor, belim ağrıyor", ["bel"]),
        ("dahiliye", "başımda ağrı yok, belimde var", ["bel"]),
        ("ortopedi", "başım değil, sağ kalçam ağrıyor", ["sag_kalca"]),  # C-MED: both orders
        ("ortopedi", "sağ kalçam ağrıyor, başım değil", ["sag_kalca"]),
        ("ortopedi", "başım değil, kalçam ağrıyor", []),  # an unsided hip: nothing guessed
    ],
)
def test_1_a_denied_site_is_no_pain_site(dept: str, text: str, want: list[str]) -> None:
    assert _sites(dept, text) == want


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("başım ağrıyor, başka yerde yok", ["bas"]),
        ("başım ve belim ağrıyor", ["bas", "bel"]),
        ("belim ağrıyor", ["bel"]),
        ("sağ kalçam ağrıyor", ["sag_kalca"]),
    ],
)
def test_1_a_said_site_stands(text: str, want: list[str]) -> None:
    assert _sites("ortopedi", text) == want


def test_1_a_hip_is_other_with_its_words_never_the_head() -> None:
    got = form_map.build_form(
        {"pain_present": "yes", "pain_sites": ["sag_kalca"]},
        visit_date=date(2026, 12, 24),
        field_map=SIGNED,
        complaint="Kalçam ağrıyor",
    ).content[EXAM]
    assert got["4231_LM"] == ["999"] and got["4231_LM_D"] == "Sağ kalça"


# ---------------------------------------------------------------- 3 the patient's questions


@pytest.mark.parametrize(
    ("text", "topic"),
    [
        ("Sira ne zaman gelecek abi?", "wait"),
        ("kızım dışarıda bekliyor, ona kim bakacak?", "doctor"),
        ("otobüs saatleri değişmiş, biliyor musunuz?", "doctor"),
        ("Önceki gelişimde de otopark doluydu, bir çözüm bulunmadı mı?", "doctor"),
        ("Önceki raporlarım nerede? Sizin sistemde yok mu?", "doctor"),
        ("Doktor bey nerede, ne zaman gelecek?", "doctor"),
        ("Su verir misin evladım?", "doctor"),
        ("Bunu kaç kere soracaksınız?", "doctor"),
        ("Yok yok yok, oldu mu?", "doctor"),
        ("Yok tabii, nereden çıktı bu?", "doctor"),
        ("Emin değilim, tamam mı?", "doctor"),
        ("ney kaç gün önce başladı?", "doctor"),
    ],
)
def test_3_noise_is_no_question_for_the_doctor(text: str, topic: str) -> None:
    assert is_noise(text, topic)


@pytest.mark.parametrize(
    "text",
    [
        "Ameliyat gerekir mi? İlacımı bırakmalı mıyım?",
        "Bu ilacı aç karnına mı içmeliyim?",
        "Kan sulandırıcıyı bırakmalı mıyım?",
        "Su içebilir miyim tahlilden önce?",
        "bu ciddi mi",
    ],
)
def test_3_a_real_question_stays(text: str) -> None:
    assert not is_noise(text, "doctor")
    assert for_doctor([{"source": "side", "text": text, "topic": "doctor"}]) == [
        {"source": "side", "text": text}
    ]


def test_3_repeats_go_and_the_closing_reply_always_stays() -> None:
    entries = [
        {"source": "side", "text": "otobüs saatleri değişmiş, biliyor musunuz?", "topic": "doctor"},
        {"source": "side", "text": "Ameliyat gerekir mi?", "topic": "doctor", "at": "t1"},
        {"source": "side", "text": "ameliyat gerekir mi", "topic": "doctor", "at": "t2"},
        {"source": "closing", "text": "Dün akşam da biraz kan gördüm.", "at": "t3"},
    ]
    assert for_doctor(entries) == [
        {"source": "side", "text": "Ameliyat gerekir mi?", "at": "t1"},
        {"source": "closing", "text": "Dün akşam da biraz kan gördüm.", "at": "t3"},
    ]


# ---------------------------------------------------------------- 4 severity


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("az değil, çok", ["cok"]),
        ("hiç az değil", []),
        ("az buz değil", []),
        ("az değil", []),
        ("fena değil", []),
        ("çok değil", ["az"]),  # the signed alias of "Az"
        ("çok şiddetli", ["cok"]),
        ("az", ["az"]),
    ],
)
def test_4_a_denied_severity_word_gives_no_option(text: str, want: list[str]) -> None:
    assert [c.value for c in understand(term("uroloji", "severity_verbal"), text).candidates] == want


def _exam(answers: dict[str, Any]) -> dict[str, Any]:
    return form_map.build_form(
        answers, visit_date=date(2026, 12, 24), field_map=SIGNED, complaint="başım ağrıyor"
    ).content[EXAM]


def test_4_the_pain_score_is_the_told_severity_of_a_pain() -> None:
    assert _exam({"pain_present": "yes", "headache_present": "yes", "severity": 5})["4229_LS"] == "5"


def test_4_no_pain_score_from_an_unconfirmed_severity_or_a_complaint_that_is_no_pain() -> None:
    answers = {"pain_present": "yes", "severity": 5}
    build = form_map.build_form(
        answers,
        visit_date=date(2026, 12, 24),
        field_map=SIGNED,
        complaint="başım ağrıyor",
        statuses={"severity": "told_pending"},
    )
    assert build.content[EXAM]["4229_LS"] == ""
    build = form_map.build_form(
        answers, visit_date=date(2026, 12, 24), field_map=SIGNED, complaint="gözüm bulanık görüyor"
    )
    assert build.content[EXAM]["4229_LS"] == ""


@pytest.mark.parametrize(
    "answers",
    [
        {"pain_present": "yes", "severity": 5, "pain_score": 7},  # its own score wins
        {"pain_present": "yes", "severity": "unknown"},
        {"pain_present": "yes", "severity": 5, "pain_score": "unknown"},
        {"pain_present": "no", "severity": 5},
        {"pain_present": "yes", "severity": 12},
    ],
)
def test_4_no_pain_score_is_made_up(answers: dict[str, Any]) -> None:
    got = _exam(answers)["4229_LS"]
    assert got == ("7" if answers.get("pain_score") == 7 else "")


# ---------------------------------------------------------------- 5 a staff line with no rule id


def test_5_a_signed_note_with_no_rule_id_reaches_the_card() -> None:
    note = "Kafa içi basınç artışı bulguları: Önceki baş ağrılarından farklı, Uykudan uyandıran"
    extras = {
        "staff_lines": [
            {"rule_id": "told_denied_x", "item_ids": ["x"], "text_tr": "Şikâyette anlatıldı: X."},
            {"item_ids": ["ha_pattern_change", "ha_wakes_from_sleep"], "text_tr": note},
        ]
    }
    html = previsit_html._doctor_attention(extras)
    assert note in html and 'data-block="doctor_attention"' in html
    assert "Şikâyette anlatıldı" not in html  # the told-denied lines keep their own block


# ---------------------------------------------------------------- 6 smaller


def test_6_another_allergy_is_an_allergy_never_a_medicine() -> None:
    got = previsit.important(
        [
            {
                "id": "allergy_more",
                "classes": ["medicine_dose"],
                "polarity": "yes",
                "label_tr": "Başka alerjiler",
                "value_tr": "Domates.",
            }
        ]
    )
    assert [e["kind"] for e in got] == ["allergy"]


def _row(item_id: str, status: str, value_tr: str = "") -> dict[str, Any]:
    return {"item_id": item_id, "status": status, "value_tr": value_tr}


def test_6_an_unknown_onset_count_is_not_read_once_the_onset_is_known() -> None:
    by_id = {
        "onset": _row("onset", "answered", "dün"),
        "onset_days_count": _row("onset_days_count", "unknown"),
        "onset_weeks_count": _row("onset_weeks_count", "unknown"),
    }
    _, skip = story._onset_of(by_id, {"onset": {"value": "yesterday"}}, "tr")
    assert {"onset_days_count", "onset_weeks_count"} <= skip
    # With no onset at all, "doesn't know" is still read.
    _, skip = story._onset_of({"onset_days_count": by_id["onset_days_count"]}, {}, "tr")
    assert "onset_days_count" not in skip


# ---------------------------------------------------------------- 2 a symptom told at the closing question


def test_2_a_symptom_told_at_the_closing_question_goes_into_the_oyku() -> None:
    from onvizit_protocols.patient_questions import split_closing, with_closing

    entries = [
        {"source": "side", "text": "bu ciddi mi", "at": "t1"},
        {"source": "closing", "text": "Dün akşam da biraz kan gördüm.", "at": "t2"},
    ]
    kept, told = split_closing(entries)
    assert kept == [entries[0]] and told == "Dün akşam da biraz kan gördüm."
    oyku = with_closing("Şikâyet ve seyir: Düştüm, kalçam çok ağrıyor.", told)
    assert oyku.endswith("Görüşmenin sonunda şunu da ekledi: «Dün akşam da biraz kan gördüm.»")
    assert with_closing("Öykü.", "") == "Öykü."


@pytest.mark.parametrize(
    "text", ["Ameliyat gerekir mi? İlacımı bırakmalı mıyım?", "bu ciddi mi", "Ne zaman iyileşirim"]
)
def test_2_a_closing_question_stays_a_question(text: str) -> None:
    from onvizit_protocols.patient_questions import split_closing

    entries = [{"source": "closing", "text": text, "at": "t"}]
    assert split_closing(entries) == (entries, "")


@pytest.mark.parametrize(
    "text",
    ["kan gördüm, bu önemli mi?", "idrarımda kan gördüm", "öksürünce kan geldi", "Dün bayıldım, normal mi?"],
)
def test_2_a_symptom_with_a_question_is_told_too(text: str) -> None:
    from onvizit_protocols.patient_questions import split_closing

    kept, told = split_closing([{"source": "closing", "text": text, "at": "t"}])
    assert kept == [] and told == text
