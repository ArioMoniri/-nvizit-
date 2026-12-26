"""Grounding of the note and story lanes after the 2026-12-24 demo visits (C-FORM, v1.0.1):

* "Hasta kadın olduğunu belirtiyor": the age and sex come from the appointment, never model-worded.
* "Hasta birkaç hafta önce olduğunu belirtiyor": the onset is read with its signed verb, never model-worded.
* The patient's story mixed "Hiç sigara içmediniz" with "Haftada birkaç kez alkol kullanıyorum": beside a
  signed template (second person) the model's first-person sentences give way to the template text.

No model is called; the sentences are simulated.
"""

from __future__ import annotations

import pytest
from onvizit_inference.lanes.grounding import (
    GroundFact,
    ModelSentence,
    TemplateLine,
    assemble,
    first_person,
    template_only_reason,
)


@pytest.mark.parametrize(
    ("fact_id", "value", "reason"),
    [
        ("age_years", "26 yaş", "number"),
        ("sex", "Kadın", "appointment"),
        ("onset", "birkaç hafta önce", "onset"),
        ("onset_weeks_count", "Bilmiyorum", "unknown"),
    ],
)
def test_age_sex_and_onset_are_never_model_worded(fact_id: str, value: str, reason: str) -> None:
    fact = GroundFact(
        id=fact_id, label_tr="x", value_tr=value, polarity="unknown" if reason == "unknown" else "value"
    )
    got = template_only_reason(fact)
    assert got is not None
    if fact_id == "age_years":
        assert got in ("appointment", "number")
    else:
        assert got == reason


FACTS = {
    "alcohol": GroundFact(id="alcohol", label_tr="Alkol kullanımı", value_tr="haftada birkaç kez"),
    "smoking": GroundFact(id="smoking", label_tr="Sigara", value_tr="Hiç içmedi", polarity="no"),
}
TEMPLATES = [
    TemplateLine(fact_ids=["alcohol"], step="social", text="Alkol kullanımı: haftada birkaç kez."),
    TemplateLine(fact_ids=["smoking"], step="social", text="Hiç sigara içmediniz."),
]


def test_a_first_person_model_sentence_beside_a_template_gives_the_template_story() -> None:
    model = [ModelSentence(text="Haftada birkaç kez alkol kullanıyorum.", fact_ids=["alcohol"])]
    out = assemble(model, FACTS, TEMPLATES, "patient")
    assert out.mode == "template", out
    assert [s["text"] for s in out.sentences] == [
        "Alkol kullanımı: haftada birkaç kez.",
        "Hiç sigara içmediniz.",
    ]


def test_a_second_person_model_sentence_still_mixes() -> None:
    model = [ModelSentence(text="Haftada birkaç kez alkol kullanıyorsunuz.", fact_ids=["alcohol"])]
    out = assemble(model, FACTS, TEMPLATES, "patient")
    assert out.mode == "mixed", out


def test_the_doctors_note_is_unchanged() -> None:
    model = [
        ModelSentence(text="Hasta haftada birkaç kez alkol kullandığını söylüyor.", fact_ids=["alcohol"])
    ]
    assert assemble(model, FACTS, TEMPLATES, "doctor").mode == "mixed"


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("Ağrım derin.", True),
        ("Ağrınız derin.", False),
        ("Uykudan uyandım.", True),
        ("Doğum sayısı: iki.", False),
        ("Durum değişmedi.", False),
        ("Kullanım sıklığı haftada birkaç kez.", False),
    ],
)
def test_first_person(text: str, want: bool) -> None:
    assert first_person(text) is want
