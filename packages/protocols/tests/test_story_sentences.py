"""RB-27: the story brief as fact-cited template sentences (``template_sentences``, ``sentence_for``).

The note and story lanes replace a rejected model sentence by the signed template sentence of the facts
it cited, so every template sentence must name the facts it states, and a negative or "don't know"
sentence states exactly one fact.
"""

from __future__ import annotations

import hashlib
from functools import cache
from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.story import (
    NOTE_HEADINGS,
    STEPS,
    TemplateSentence,
    cut_words,
    fact_sheet,
    note_text,
    sentence_for,
    sentence_record,
    story_text,
    template_sentences,
)
from onvizit_protocols.summary import build_patient_summary


@cache
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def a(value: Any) -> dict[str, Any]:
    return {"value": value, "evidence": [{"kind": "answer", "ref": "event:1"}]}


def rows_of(dept: str, answers: dict[str, Any]) -> list[dict[str, Any]]:
    summary = build_patient_summary(repo().pack(dept), list(answers), answers, [], set(), "GREEN")
    return [i for sec in summary["sections"] for i in sec["items"]]


HEADACHE = {
    "chief_complaint": a("başım zonklayarak ağrıyor"),
    "onset": a("few_days"),
    "onset_amount": a(3),
    "onset_unit": a("gun"),
    "severity": a(6),
    "pain_present": a("yes"),
    "pain_sites": a(["bas"]),
    "pain_qualities": a(["zonklayici"]),
    "severe_bleeding": a("no"),
    "worst_headache": a("no"),
    "allergies": a("yes"),
    "allergy_list": a("Yumuşatıcı (yumoş)"),
    "dizziness": a("yes"),
    "smoking_years": a(10),
    "smoking_per_day": a(20),
}


def sentences(voice: str = "patient") -> list[TemplateSentence]:
    pack = repo().pack("noroloji")
    return template_sentences(pack, rows_of("noroloji", HEADACHE), HEADACHE, voice=voice)


def test_every_shown_fact_is_cited_by_exactly_one_template_sentence() -> None:
    out = sentences()
    cited = [i for s in out for i in s.fact_ids]
    assert len(cited) == len(set(cited))
    rows = rows_of("noroloji", HEADACHE)
    shown = {str(r["item_id"]) for r in rows if r.get("status") in {"answered", "unknown"}}
    assert set(cited) == shown
    assert all(s.text.endswith(".") and s.step in {*STEPS, "unknown"} for s in out)


def test_a_negative_sentence_states_one_fact() -> None:
    negatives = [s for s in sentences() if s.polarity == "no"]
    assert {s.fact_ids for s in negatives} == {("severe_bleeding",), ("worst_headache",)}
    for s in negatives:
        assert s.text.endswith("olmadığını belirttiniz.")
        assert s.step == "negatives"


def test_facts_the_signed_template_reads_together_stay_in_one_sentence() -> None:
    by_ids = {s.fact_ids: s for s in sentences()}
    onset = next(s for ids, s in by_ids.items() if "onset" in ids)
    assert set(onset.fact_ids) == {"onset", "onset_amount", "onset_unit"}
    assert onset.text == "Şikâyetiniz 3 gün önce başladı."
    smoking = next(s for ids, s in by_ids.items() if "smoking_years" in ids)
    assert set(smoking.fact_ids) == {"smoking_years", "smoking_per_day"}
    assert "10" in smoking.text and "20" in smoking.text
    allergy = next(s for ids, s in by_ids.items() if "allergy_list" in ids)
    assert set(allergy.fact_ids) == {"allergies", "allergy_list"}
    assert allergy.text == "Şunlara alerjiniz olduğunu söylediniz: Yumuşatıcı (yumoş)."


def test_the_order_is_the_anamnez_order() -> None:
    steps = [s.step for s in sentences()]
    rank = {name: i for i, name in enumerate(("complaint", "symptoms", "negatives", "unknown", *STEPS[3:]))}
    assert [rank[s] for s in steps] == sorted(rank[s] for s in steps)
    assert steps[0] == "complaint"


def test_an_unknown_answer_is_its_own_sentence() -> None:
    answers = {"chief_complaint": a("öksürük"), "dizziness": a("unknown")}
    pack = repo().pack("noroloji")
    rows = rows_of("noroloji", answers)
    out = template_sentences(pack, rows, answers)
    unknown = [s for s in out if s.polarity == "unknown"]
    assert [s.fact_ids for s in unknown] == [("dizziness",)]
    assert unknown[0].text.startswith("Şu konularda bilmediğinizi söylediniz:")


def test_staff_voice_uses_the_staff_templates() -> None:
    staff = sentences("staff")
    assert staff[0].text.startswith("Hasta şikâyetini kendi sözleriyle şöyle anlatıyor:")
    assert all("belirttiniz" not in s.text for s in staff)
    assert [s.fact_ids for s in staff] == [s.fact_ids for s in sentences("patient")]


def test_sentence_for_is_the_signed_story_of_those_facts_only() -> None:
    pack = repo().pack("noroloji")
    rows = rows_of("noroloji", HEADACHE)
    assert sentence_for(pack, rows, HEADACHE, ["dizziness"]) == "Baş dönmesi olduğunu belirttiniz."
    assert (
        sentence_for(pack, rows, HEADACHE, ["dizziness"], voice="staff") == "Baş dönmesi olduğunu belirtiyor."
    )
    only = [r for r in rows if r["item_id"] in {"onset", "onset_amount", "onset_unit"}]
    assert sentence_for(pack, rows, HEADACHE, ["onset", "onset_amount", "onset_unit"]) == story_text(
        pack, only, HEADACHE
    )
    assert sentence_for(pack, rows, HEADACHE, ["not_an_item"]) == ""


def test_an_unknown_voice_is_refused() -> None:
    pack = repo().pack("noroloji")
    with pytest.raises(ValueError, match="unknown voice"):
        template_sentences(pack, rows_of("noroloji", HEADACHE), HEADACHE, voice="doctor")


def test_sentence_record_carries_the_hash_of_its_own_text() -> None:
    rec = sentence_record(3, "Baş dönmesi olduğunu belirttiniz.", ["dizziness"])
    assert rec == {
        "n": 3,
        "text": "Baş dönmesi olduğunu belirttiniz.",
        "text_sha256": hashlib.sha256("Baş dönmesi olduğunu belirttiniz.".encode()).hexdigest(),
        "origin": "template",
        "fact_ids": ["dizziness"],
        "recordable": True,
    }


def test_note_text_groups_sentences_under_the_fixed_headings_in_order() -> None:
    text = note_text(
        [
            ("medicines", "Düzenli olarak şu ilaçları kullanıyor: aspirin."),
            ("complaint", "Şikâyeti 3 gün önce başlamış."),
            ("symptoms", "Baş dönmesi tarif ediyor."),
            ("negatives", "Ateş olmadığını belirtiyor."),
            ("other", "Boy: 170."),
        ]
    )
    assert text == (
        "Şikâyet ve seyir: Şikâyeti 3 gün önce başlamış.\n"
        "Eşlik eden belirtiler: Baş dönmesi tarif ediyor. Ateş olmadığını belirtiyor.\n"
        "İlaçlar: Düzenli olarak şu ilaçları kullanıyor: aspirin.\n"
        "Beyan edilen ölçümler: Boy: 170."
    )
    assert list(dict.fromkeys(NOTE_HEADINGS.values())) == [
        "Şikâyet ve seyir",
        "Eşlik eden belirtiler",
        "Özgeçmiş",
        "İlaçlar",
        "Alerjiler",
        "Soygeçmiş",
        "Alışkanlıklar",
        "Beyan edilen ölçümler",
    ]
    assert note_text([]) == ""


def test_fact_sheet_holds_confirmed_facts_only_with_their_classes() -> None:
    pack = repo().pack("noroloji")
    rows = rows_of("noroloji", HEADACHE)
    # a fact the patient told but has not confirmed is a row of the summary, never a fact of the sheet
    rows.append(
        {
            "item_id": "seizure",
            "label_tr": "Nöbet",
            "value_tr": "Hasta anlattı: Evet",
            "status": "told_unconfirmed",
        }
    )
    sheet = fact_sheet(pack, rows, HEADACHE, voice="staff")
    facts = {f["id"]: f for f in sheet["facts"]}
    assert "seizure" not in facts
    assert set(facts) == set(HEADACHE)
    assert [t["fact_ids"] for t in sheet["templates"]] == [list(s.fact_ids) for s in sentences("staff")]
    assert facts["worst_headache"]["polarity"] == "no" and "red_flag" in facts["worst_headache"]["classes"]
    assert facts["severe_bleeding"]["polarity"] == "no"
    assert facts["dizziness"] == {
        "id": "dizziness",
        "label_tr": "Baş dönmesi",
        "value_tr": "Evet",
        "polarity": "yes",
        "classes": [c for c in ("red_rule_input",) if c in facts["dizziness"]["classes"]],
    }
    assert facts["allergy_list"]["classes"] == ["allergy"] and facts["allergies"]["classes"] == ["allergy"]
    assert facts["onset"]["polarity"] == "value" and facts["chief_complaint"]["classes"] == []


def test_cut_words_keeps_whole_words_within_the_limit() -> None:
    assert cut_words("  başım   dönüyor ", 200) == "başım dönüyor"
    assert cut_words("başım dönüyor, ayakta duramıyorum", 16) == "başım dönüyor"
    assert cut_words("a" * 30, 10) == "a" * 10


def test_a_none_of_these_answer_is_a_negative_and_a_denied_medicine_question_yields_to_its_list() -> None:
    answers = {
        "current_medicines": a("no"),
        "medicine_list": a("aspirin"),
        "digestive_symptoms": a(["none"]),
        "severity": a(4),
        "pain_score": a(4),
        "smoking": a("never"),
    }
    pack = repo().pack("dahiliye")
    out = {s.fact_ids: s for s in template_sentences(pack, rows_of("dahiliye", answers), answers)}
    assert out[("digestive_symptoms",)].polarity == "no" and out[("digestive_symptoms",)].step == "negatives"
    assert out[("smoking",)].polarity == "no"
    assert ("current_medicines",) not in out
    assert out[("medicine_list",)].text == "Kullandığınızı söylediğiniz ilaçlar: aspirin."
    # a pain score equal to the severity is said once, in the sentence both facts share
    assert out[("severity", "pain_score")].text == "Şikâyetinizin şiddetini 10 üzerinden 4 olarak verdiniz."


def test_a_fact_the_brief_does_not_read_has_no_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    """A group the templates give no text for is left out (never an empty sentence)."""
    from onvizit_protocols import story

    real = story.story_text

    def silent_on_dizziness(pack: Any, rows: Any, *args: Any, **kw: Any) -> str:
        rows = list(rows)
        return "" if [r["item_id"] for r in rows] == ["dizziness"] else real(pack, rows, *args, **kw)

    monkeypatch.setattr(story, "story_text", silent_on_dizziness)
    out = template_sentences(repo().pack("noroloji"), rows_of("noroloji", HEADACHE), HEADACHE)
    assert all("dizziness" not in s.fact_ids for s in out) and len(out) > 5


def test_a_family_history_fact_carries_its_template_only_class() -> None:
    """Review round 2: whose disease it is must not move, so a model never words the family history."""
    pack = repo().pack("noroloji")
    answers = {**HEADACHE, "family_history": a(["diabetes"])}
    sheet = fact_sheet(pack, rows_of("noroloji", answers), answers, voice="staff")
    facts = {f["id"]: f for f in sheet["facts"]}
    assert "family_history" in facts["family_history"]["classes"]
    assert all("family_history" not in f["classes"] for i, f in facts.items() if i != "family_history")
