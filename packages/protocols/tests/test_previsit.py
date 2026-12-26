"""The ``_onvizit`` block, the last check before a write, the page and the per-map schema."""

from __future__ import annotations

import copy
import dataclasses
import inspect
import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
from jsonschema import Draft202012Validator
from previsit_synthetic import SHA, VISIT, WRITTEN, Output, Page, maps, packs

from onvizit_protocols import form_map, form_schema, previsit, previsit_html
from onvizit_protocols.form_map import Problem

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs" / "contracts").is_dir())
CONTRACT = REPO_ROOT / "docs" / "contracts" / "schemas" / "previsit-content.schema.json"
STORY = ("frmnewcomplaint", "9900_TC")
COMPLAINT = ("frmnewcomplaint", "complaintdefination")


def a(value: Any, **more: Any) -> dict[str, Any]:
    return {"value": value, "source": "answer", "evidence": [{"kind": "answer", "ref": "event:1"}], **more}


def run() -> Output:
    return Output("genel", "neg")


def codes(content: dict[str, Any], **kwargs: Any) -> set[tuple[str, str]]:
    found = previsit.problems(content, maps().general, visit_date=VISIT, **kwargs)
    return {(p.code, p.path) for p in found}


# ---------------------------------------------------------------- the block


def test_the_block_has_every_key_the_contract_requires_and_validates() -> None:
    out = run()
    extras = out.content["_onvizit"]
    assert set(form_schema.EXTRAS_SCHEMA["required"]) <= set(extras)
    assert extras["red"] == {"value": False, "at": None, "sources": []}
    assert extras["icd_suggestions"] == {"status": "disabled", "kind": "suggestion", "items": []}
    assert extras["approval"] == {
        "story_approved": False,
        "approved_at": None,
        "story_sha256": None,
        "language": "tr",
        "note_sha256": None,
        "fact_ids": [],
    }
    assert extras["respondent"] == {"kind": "patient"} and extras["used_previous_context"] is False
    assert extras["written_at"] == "2026-12-19T09:41:10+00:00" and extras["language"] == "tr"
    assert "note" not in extras and "requested" not in extras["pack"]
    assert codes(out.content, pack=out.pack, red_column=False) == set()


def test_the_caller_supplied_parts_of_the_block_are_placed() -> None:
    out = run()
    approved = datetime(2026, 12, 19, 9, 40, 55, tzinfo=UTC)
    note = {"mode": "mixed", "prompt": "note.v1", "run_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e", "x": 1}
    icd = {"status": "ok", "kind": "suggestion", "items": []}
    content = previsit.content(
        out.build,
        pack=out.pack,
        language="en",
        written_at=WRITTEN,
        requested_department="agiz_dis",
        note=note,
        story_sha256="b" * 64,
        approved_at=approved,
        note_sha256="c" * 64,
        story_fact_ids=["onset", "chief_complaint", "onset"],
        respondent="relative",
        used_previous_context=True,
        followups=[{"id": "fu-1"}],
        icd_suggestions=icd,
        narrative_verbatim=["başım ağrıyor"],
    )
    extras = content["_onvizit"]
    assert extras["pack"] == {"department": "genel", "hash": out.pack.hash, "requested": "agiz_dis"}
    assert extras["note"] == {k: note[k] for k in ("mode", "prompt", "run_id")}
    assert extras["approval"] == {
        "story_approved": True,
        "approved_at": "2026-12-19T09:40:55+00:00",
        "story_sha256": "b" * 64,
        # The language of the version approved and the doctor's Turkish text of the same facts.
        "language": "en",
        "note_sha256": "c" * 64,
        "fact_ids": ["chief_complaint", "onset"],
    }
    assert (extras["respondent"], extras["used_previous_context"]) == ({"kind": "relative"}, True)
    assert (extras["followups"], extras["icd_suggestions"]) == ([{"id": "fu-1"}], icd)
    assert extras["narrative_verbatim"] == ["başım ağrıyor"] and extras["language"] == "en"
    assert extras["unfilled_required"] == out.build.content["_onvizit"]["unfilled_required"]
    assert out.build.content["_onvizit"].keys() == {"unfilled_required", "sources"}  # the build is untouched


def test_unanswered_questions_and_told_facts_are_listed_for_the_doctor() -> None:
    pack = packs().pack("genel")
    answers = {"chief_complaint": a("başım ağrıyor"), "allergies": a("yes")}
    sheets = previsit.sheets(
        pack,
        answers,
        active=["chief_complaint", "allergies", "allergy_list", "fever"],
        skipped=["allergy_list"],
        told={"diabetes": "yes"},
    )
    build = form_map.build_form({}, visit_date=VISIT, field_map=maps().general)
    extras = previsit.content(build, pack=pack, language="tr", written_at=WRITTEN, rows=sheets.rows)[
        "_onvizit"
    ]
    assert extras["unanswered"] == [
        {"item_id": "fever", "label_tr": pack.items["fever"].label_tr, "status": "not_asked"},
        {"item_id": "allergy_list", "label_tr": pack.items["allergy_list"].label_tr, "status": "skipped"},
    ]
    (told,) = extras["unconfirmed_told"]
    assert told["item_id"] == "diabetes" and told["value_tr"].endswith("Evet")
    # a fact that was told but not confirmed is never a fact of the note
    assert "diabetes" not in {f["id"] for f in sheets.note["facts"]}
    page = previsit_html.render(
        previsit.content(build, pack=pack, language="tr", written_at=WRITTEN, rows=sheets.rows),
        maps().general,
        content_sha256=SHA,
    )
    # The lists stay in the JSON (above); the doctor's hover card does not carry them (decision 115).
    assert not {"unanswered", "told", "owed"} & set(Page(page).order)
    assert "(Sorulmadı)" not in page and "(Atlandı)" not in page
    assert "header" not in Page(page).tags  # no identity line (owner decision 118)


def test_build_inputs_reads_how_an_answer_was_confirmed_and_the_patients_words_for_other() -> None:
    answers = {
        "diabetes": a("yes", source="narrative"),
        "pain_present": a("yes"),
        "pain_sites": {
            "value": ["diger"],
            "source": "answer",
            "evidence": [{"kind": "answer", "ref": "event:3"}, {"kind": "note", "ref": "kuyruk sokumu"}],
        },
        "pain_qualities": a(["diger"]),
        "family_history": {"value": ["diabetes"], "evidence": [{"kind": "note", "ref": "annem"}]},
    }
    inputs = previsit.build_inputs(answers)
    assert inputs.values == {
        "diabetes": "yes",
        "pain_present": "yes",
        "pain_sites": ["diger"],
        "pain_qualities": ["diger"],
        "family_history": ["diabetes"],
    }
    assert inputs.statuses == {"diabetes": "told_confirmed"}
    assert inputs.other_texts == {"pain_sites": "kuyruk sokumu"}
    built = form_map.build_form(
        inputs.values,
        visit_date=VISIT,
        field_map=maps().general,
        statuses=inputs.statuses,
        other_texts=inputs.other_texts,
    )
    assert built.content["ExaminationNoteForm"]["4231_LM_D"] == "kuyruk sokumu"
    assert built.content["_onvizit"]["sources"]["6000110_LS"]["status"] == "told_confirmed"


def test_red_sources_name_the_rule_and_the_answers_that_satisfied_it() -> None:
    pack = packs().pack("enfeksiyon_hastaliklari")
    values = {"fever_present": "yes", "fever_stiff_neck": "yes", "severe_bleeding": "no"}
    (source,) = previsit.red_sources(pack, values, WRITTEN)
    assert source["kind"] == "rule" and source["rule_id"] == "r_fever_stiff_neck"
    assert source["at"] == "2026-12-19T09:41:10+00:00"
    assert pack.items["fever_stiff_neck"].label_tr in source["label_tr"]
    assert previsit.red_sources(pack, {"fever_present": "yes", "fever_stiff_neck": "no"}, WRITTEN) == []
    # a rule that holds because something is absent names the rule alone
    absent = type(pack.red_rules[0].when).model_validate({"not": {"item": "fever_present", "eq": "yes"}})
    bare = pack.red_rules[0].model_copy(update={"id": "r_made_up", "when": absent})
    made = dataclasses.replace(pack, red_rules=(bare,))
    assert previsit.red_sources(made, {}, WRITTEN) == [
        {"kind": "rule", "rule_id": "r_made_up", "at": "2026-12-19T09:41:10+00:00"}
    ]


def test_a_medicine_or_allergy_fact_is_one_that_may_state_a_dose() -> None:
    assert previsit.states_a_dose(["medicine_list"]) and previsit.states_a_dose(["onset", "allergy_list"])
    assert previsit.states_a_dose(["current_medications"]) and previsit.states_a_dose(["allergies"])
    assert not previsit.states_a_dose(["chief_complaint", "pain_sites"]) and not previsit.states_a_dose([])


# ---------------------------------------------------------------- the last check


def _extras(key: str, value: Any) -> Any:
    def change(content: dict[str, Any]) -> None:
        if value is ...:
            del content["_onvizit"][key]
        else:
            content["_onvizit"][key] = value

    return change


def _text(part: str, field: str, value: str) -> Any:
    def change(content: dict[str, Any]) -> None:
        content[part][field] = value

    return change


RULE = {"kind": "rule", "rule_id": "r_x", "at": "2026-12-19T09:41:10+00:00"}
QUESTIONS_PATH = "_onvizit.patient_questions"


def _question(**entry: Any) -> Any:
    return _extras("patient_questions", [{"source": "side", "text": "x?", "at": RULE["at"], **entry}])


REFUSED = [
    ("missing_key", "_onvizit.language", _extras("language", ...)),
    ("missing_key", "_onvizit.written_at", _extras("written_at", ...)),
    ("missing_key", "_onvizit.approval", _extras("approval", ...)),
    ("bad_red", "_onvizit.red", _extras("red", ...)),
    ("bad_red", "_onvizit.red", _extras("red", {"value": "yes", "at": None, "sources": []})),
    ("bad_red", "_onvizit.red", _extras("red", {"value": True, "at": None, "sources": []})),
    ("bad_red", "_onvizit.red", _extras("red", {"value": False, "at": None, "sources": [RULE]})),
    ("bad_red", "_onvizit.red", _extras("red", {"value": True, "at": None, "sources": [RULE]})),
    ("bad_red", "_onvizit.red", _extras("red", {"value": False, "at": RULE["at"], "sources": []})),
    ("bad_red", "_onvizit.red", _extras("red", {"value": True, "at": RULE["at"], "sources": ["r_x"]})),
    (
        "bad_red",
        "_onvizit.red",
        _extras("red", {"value": True, "at": RULE["at"], "sources": [RULE | {"rule_id": ""}]}),
    ),
    (
        "bad_red",
        "_onvizit.red",
        _extras("red", {"value": True, "at": RULE["at"], "sources": [RULE | {"kind": "model"}]}),
    ),
    (
        "bad_red",
        "_onvizit.red",
        _extras("red", {"value": True, "at": RULE["at"], "sources": [RULE | {"at": "dün"}]}),
    ),
    (
        "bad_red",
        "_onvizit.red",
        _extras("red", {"value": True, "at": RULE["at"], "sources": [RULE | {"at": "2026-12-19T09:41:10"}]}),
    ),
    ("bad_red", "_onvizit.red", _extras("red", {"value": True, "at": RULE["at"], "sources": "r_x"})),
    ("bad_pack", "_onvizit.pack", _extras("pack", {"department": "genel", "hash": ""})),
    ("bad_pack", "_onvizit.pack", _extras("pack", "genel")),
    ("bad_pack", "_onvizit.pack", _extras("pack", {"department": "kardiyoloji", "hash": "x"})),
    ("bad_time", "_onvizit.written_at", _extras("written_at", "19.12.2026")),
    ("bad_time", "_onvizit.written_at", _extras("written_at", 5)),
    ("bad_language", "_onvizit.language", _extras("language", "de")),
    ("bad_patient_questions", QUESTIONS_PATH, _extras("patient_questions", "Bu ciddi mi?")),
    ("bad_patient_questions", QUESTIONS_PATH, _extras("patient_questions", [3])),
    ("bad_patient_questions", QUESTIONS_PATH, _question(text=" ")),
    ("bad_patient_questions", QUESTIONS_PATH, _question(text_tr="y?", machine_translated=False)),
    ("bad_patient_questions", QUESTIONS_PATH, _question(text_tr="y?")),
    ("bad_patient_questions", QUESTIONS_PATH, _question(machine_translated=True)),
    ("bad_patient_questions", QUESTIONS_PATH, _question(text_tr=" ", machine_translated=True)),
    ("bad_patient_questions", QUESTIONS_PATH, _question(machine_translated="yes")),
    ("identifier_in_text", "frmnewcomplaint.complaintdefination", _text(*COMPLAINT, "no 10000000146 ağrı")),
    ("identifier_in_text", "frmnewcomplaint.9900_TC", _text(*STORY, "Şikâyet ve seyir: TC 10000000146.")),
    ("identifier_in_text", "frmnewcomplaint.complaintdefination", _text(*COMPLAINT, "100 000 001 46 ağrı")),
    ("identifier_in_text", "frmnewcomplaint.9900_TC", _text(*STORY, "Alerjiler: 1 0 0 0 0 0 0 0 1 4 6.")),
    ("line_break", "frmnewcomplaint.complaintdefination", _text(*COMPLAINT, "baş\nağrısı")),
    ("story_headings", "frmnewcomplaint.9900_TC", _text(*STORY, "Alerjiler: yok.\nAlerjiler: penisilin.")),
    ("story_headings", "frmnewcomplaint.9900_TC", _text(*STORY, "Alerjiler: yok.\nŞikâyet ve seyir: ağrı.")),
    ("story_headings", "frmnewcomplaint.9900_TC", _text(*STORY, "Şikâyet ve seyir: ağrı.\nBaşlıksız satır.")),
    ("story_headings", "frmnewcomplaint.9900_TC", _text(*STORY, "Kendi başlığım: ağrı.")),
]  # fmt: skip


@pytest.mark.parametrize(("code", "path", "change"), REFUSED)
def test_a_content_that_breaks_a_promise_is_refused(code: str, path: str, change: Any) -> None:
    out = run()
    content = copy.deepcopy(out.content)
    change(content)
    assert (code, path) in codes(content, pack=out.pack)


def test_the_red_block_must_agree_with_the_red_column() -> None:
    out = run()
    assert ("red_mismatch", "_onvizit.red.value") in codes(out.content, red_column=True)
    red = Output("genel", "pos")
    assert ("red_mismatch", "_onvizit.red.value") in codes(red.content, red_column=False)
    assert codes(red.content, red_column=True) == codes(red.content) == set()
    unconfirmed = copy.deepcopy(red.content)
    unconfirmed["_onvizit"]["red"]["sources"] = [
        {"kind": "model_unconfirmed", "item_id": "severe_bleeding", "at": RULE["at"]}
    ]
    assert codes(unconfirmed) == set()


def test_a_content_that_is_not_a_form_json_gets_the_form_problems_only() -> None:
    assert previsit.problems([], maps().general) == [Problem("not_an_object", "")]  # type: ignore[arg-type]
    out = run()
    content = {k: v for k, v in out.content.items() if k != "_onvizit"}
    assert codes(content) == {("missing_part", "_onvizit")}
    del content["frmnewcomplaint"]
    assert ("missing_part", "frmnewcomplaint") in codes(content | {"_onvizit": out.content["_onvizit"]})


# ---------------------------------------------------------------- the page


def test_the_page_refuses_a_content_built_with_another_map() -> None:
    out = run()
    with pytest.raises(ValueError, match="field map"):
        previsit_html.render(out.content, maps().select("gogus_hastaliklari"), content_sha256=SHA)


def test_the_card_says_when_it_was_written_and_when_the_session_was_not_in_turkish() -> None:
    out = run()
    plain = Page(previsit_html.render(out.content, out.map, content_sha256=SHA))
    # Türkiye time (UTC+3), as the doctor reads it; the exact timestamp is in the JSON
    assert plain.footer == "Yazılma zamanı: 19.12.2026 12:41"
    assert plain.order[-1] == "footer"
    content = previsit.content(
        out.build,
        pack=out.pack,
        language="ar",
        written_at=WRITTEN,
        note={"mode": "template", "prompt": "none", "run_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0e"},
        approved_at=WRITTEN,
        story_sha256="c" * 64,
    )
    page = previsit_html.render(content, out.map, content_sha256=SHA)
    assert '<span data-language="ar">. Görüşme dili: Arapça.' in page
    # How the text was made and the story's approval stay in the JSON, off the hover card.
    assert (
        content["_onvizit"]["note"]["mode"] == "template"
        and content["_onvizit"]["approval"]["story_approved"]
    )
    assert "Yakınma ve öykü metni" not in page and "öyküsünü onay" not in page and "Soru seti" not in page


def test_the_card_survives_a_bare_content_and_red_sources_without_labels() -> None:
    out = run()
    bare = {"form_map_version": out.map.version, "frmnewcomplaint": "x", "_onvizit": []}
    assert "<main></main>" in previsit_html.render(bare, out.map, content_sha256=SHA)
    broken = {"form_map_version": out.map.version, "_onvizit": {"important": "x", "patient_questions": 3}}
    assert "<main></main>" in previsit_html.render(broken, out.map, content_sha256=SHA)
    red = copy.deepcopy(out.content)
    red["_onvizit"]["red"] = {
        "value": True,
        "at": RULE["at"],
        "sources": [RULE, "x", {"kind": "model_unconfirmed", "item_id": "fever"}],
    }
    banner = previsit_html.render(red, out.map, content_sha256=SHA)
    assert '<li data-rule="r_x">r_x</li><li data-rule="fever">fever</li>' in banner
    # Owner decision 119: the red alert right under the reason for the visit, before everything else.
    assert (
        banner.index('<body><section class="why" data-block="reason">')
        < banner.index('</section><section class="red" data-red="true">')
        < banner.index("<main>")
    )


def _source(n: int) -> dict[str, str]:
    return {"kind": "rule", "rule_id": f"r_{n}", "at": RULE["at"], "label_tr": f"Bulgu {n}"}


def _entry(kind: str, n: int) -> dict[str, str]:
    return {"kind": kind, "item_id": f"{kind}_{n}", "label_tr": f"Madde {n}", "value_tr": f"değer {n} <b>"}


def test_the_card_shows_the_first_entries_of_a_long_list_and_says_how_many_are_left() -> None:
    """Owner decisions 115 and 119: a hover window, no scrolling for a typical visit. A long list shows
    its first entries and "+N daha"; a must-know kind is one chip; what is left out stays in the JSON."""
    out = run()
    content = copy.deepcopy(out.content)
    extras = content["_onvizit"]
    extras["red"] = {"value": True, "at": RULE["at"], "sources": [_source(n) for n in range(7)]}
    extras["important"] = (
        [_entry("red_flag", 0), _entry("medicine", 0)]
        + [_entry("allergy", n) for n in range(5)]
        + [_entry("blood_thinner", 0)]
    )
    extras["patient_questions"] = [
        {"source": "side", "text": f"Soru {n}?", "at": RULE["at"]} for n in range(4)
    ]
    page = Page(previsit_html.render(content, out.map, content_sha256=SHA))
    assert page.order == ["reason", "red", "patient_questions", "important", "footer"]
    assert page.red == [(f"r_{n}", f"Bulgu {n}") for n in range(previsit_html.RED_SHOWN)]
    assert page.more == {
        "red": 7 - previsit_html.RED_SHOWN,
        "patient_questions": 4 - previsit_html.QUESTIONS_SHOWN,
    }
    # One chip per must-know kind, in the kinds' order: a long allergy list never hides the blood
    # thinner; the red-flag answers (the red alert names them) and the medicines stay in the JSON.
    assert list(page.important) == ["blood_thinner", "allergy"]
    assert page.important["blood_thinner"] == [("blood_thinner_0", "Madde 0", "değer 0 <b>")]
    assert page.important["allergy"] == [("allergy_0", "Madde 0", "değer 0 <b>")]
    assert page.questions == [("side", f"Soru {n}?") for n in range(previsit_html.QUESTIONS_SHOWN)]
    text = "".join(page.text)
    assert "+3 daha" in text and "+2 daha" in text
    # A list that fits shows no "+N daha".
    extras["red"]["sources"] = extras["red"]["sources"][: previsit_html.RED_SHOWN]
    extras["important"] = extras["important"][-1:]
    extras["patient_questions"] = extras["patient_questions"][:1]
    page = Page(previsit_html.render(content, out.map, content_sha256=SHA))
    assert page.more == {} and "daha" not in "".join(page.text)


def test_a_chip_shows_the_item_that_says_more_than_yes_or_no() -> None:
    """Owner decision 119: the allergy chip shows the allergy list, not the "Evet" before it; a kind
    whose items all say yes / no or a number shows its first item, so a "Hayır" is shown as it is."""
    out = run()
    content = copy.deepcopy(out.content)
    content["_onvizit"]["important"] = [
        {"kind": "allergy", "item_id": "allergies", "label_tr": "Alerji", "value_tr": "Evet"},
        {"kind": "allergy", "item_id": "allergy_list", "label_tr": "Alerjiler", "value_tr": "penisilin"},
        {"kind": "pregnancy", "item_id": "pregnancy", "label_tr": "Gebelik olasılığı", "value_tr": "Hayır"},
        {"kind": "pregnancy", "item_id": "gravida", "label_tr": "Gebelik sayısı", "value_tr": "2"},
    ]
    page = Page(previsit_html.render(content, out.map, content_sha256=SHA))
    assert page.important == {
        "allergy": [("allergy_list", "Alerjiler", "penisilin")],
        "pregnancy": [("pregnancy", "Gebelik olasılığı", "Hayır")],
    }


def test_the_card_leads_with_the_chief_complaint_and_its_onset() -> None:
    """Owner decision 119: why the patient came today, in their own words, and since when: the field
    the booth item chief_complaint filled and the fields the map's onset rule filled (via sources)."""
    out = run()
    page = Page(previsit_html.render(out.content, out.map, content_sha256=SHA))
    assert page.order[0] == "reason"
    assert page.reason["chief_complaint"] == out.content["frmnewcomplaint"]["complaintdefination"].strip()
    # No complaint, no reason block; a value that no booth item filled is never shown as the reason.
    unfilled = copy.deepcopy(out.content)
    unfilled["_onvizit"]["sources"] = {
        k: v for k, v in unfilled["_onvizit"]["sources"].items() if v.get("item") != "chief_complaint"
    }
    html = previsit_html.render(unfilled, out.map, content_sha256=SHA)
    assert 'data-block="reason"' not in html and "data-reason" not in html


def test_the_card_without_red_or_questions_shows_neither() -> None:
    out = run()
    page = Page(previsit_html.render(out.content, out.map, content_sha256=SHA))
    assert out.content["_onvizit"]["red"]["value"] is False
    assert page.red == [] and page.questions == [] and "red" not in page.order
    assert "patient_questions" not in page.order


def test_the_card_never_carries_what_the_appointment_service_passes() -> None:
    """Owner decision 118: name, age, sex and appointment time are in the EHR already; the card takes
    no identity at all, so none can reach it (and the TC never did)."""
    takes = list(inspect.signature(previsit_html.render).parameters)
    assert takes == ["content", "field_map", "content_sha256"]
    out = run()
    page = Page(previsit_html.render(out.content, out.map, content_sha256=SHA))
    assert "header" not in page.tags and "data-header" not in {name for _, name, _ in page.attrs}
    text = "".join(page.text)
    assert page.order[-1] == "footer" and "yaş" not in text and "Randevu" not in text


# ---------------------------------------------------------------- the schema


def test_the_contract_schema_is_the_general_maps_schema() -> None:
    written = json.loads(CONTRACT.read_text(encoding="utf-8"))
    # The signed general map in use (muayene-2, decision 140); the fixtures keep the muayene-1 rules.
    general = form_map.load(REPO_ROOT / "content" / "forms" / "muayene.yaml")
    made = form_schema.content_schema(general)
    assert written["properties"]["_onvizit"] == form_schema.EXTRAS_SCHEMA
    assert set(written["properties"]) == set(made["properties"])
    assert set(written["required"]) == set(made["required"])
    for part in [p.id for p in general.parts] + [general.diagnosis.part]:
        ours, theirs = made["properties"][part], written["properties"][part]
        assert (
            set(ours["required"])
            == set(theirs["required"])
            == set(ours["properties"])
            == set(theirs["properties"])
        )
        assert ours["additionalProperties"] is theirs["additionalProperties"] is False
        for field_id, schema in ours["properties"].items():
            if schema == {"const": ""}:
                assert theirs["properties"][field_id] == {"const": ""}, field_id
            if "enum" in schema:
                assert sorted(schema["enum"]) == sorted(theirs["properties"][field_id]["enum"]), field_id


def test_a_department_maps_schema_has_the_departments_part_and_its_rules() -> None:
    jsonschema = pytest.importorskip("jsonschema")
    chest = maps().select("gogus_hastaliklari")
    schema = form_schema.content_schema(chest)
    part = schema["properties"]["ornekGogusFormu"]
    assert schema["properties"]["form_map_version"] == {"const": "muayene-gogus-ornek-1"}
    assert part["properties"]["ornek_sft"] == {"const": ""}
    assert part["properties"]["ornek_oskultasyon"] == {"const": ""}
    assert part["properties"]["ornek_oksuruk_hafta"] == {
        "type": "string",
        "maxLength": 3,
        "pattern": "^[0-9]*$",
    }
    assert part["properties"]["ornek_belirtiler"]["items"] == {"enum": ["1", "2", "3", "4"]}
    assert schema["properties"]["ExaminationNoteForm"]["properties"]["281008_LS"] == {"enum": ["", "1"]}
    assert schema["properties"]["frmnewcomplaint"]["properties"]["dtStartTime"]["pattern"].startswith("^(|")
    never_multi = chest.model_copy(
        update={
            "parts": [
                p.model_copy(
                    update={
                        "fields": [f.model_copy(update={"fill": "never", "source": None}) for f in p.fields]
                    }
                )
                for p in chest.parts
            ]
        }
    )
    made = form_schema.content_schema(never_multi)["properties"]["ornekGogusFormu"]["properties"]
    assert made["ornek_belirtiler"] == {"type": "array", "maxItems": 0}
    check = jsonschema.Draft202012Validator(part)
    good = Output("gogus_hastaliklari", "pos").content["ornekGogusFormu"]
    assert not list(check.iter_errors(good))
    assert list(check.iter_errors(good | {"ornek_sft": "FEV1"}))
    assert list(check.iter_errors(good | {"baska_alan": ""}))


# ---------------------------------------------------------------- the patient's questions (decision 106)

QUESTIONS = [
    {"source": "side", "text": "bu ciddi mi", "at": "2026-12-20T09:00:00+00:00"},
    {
        "source": "closing",
        "text": "Ameliyat gerekir mi?\nİlacımı bırakmalı mıyım?",
        "at": "2026-12-20T09:05:00+00:00",
    },
]


def test_the_patients_questions_open_the_record_and_follow_the_important_items_on_the_card() -> None:
    """Owner decision 106: "Hastanın doktora soruları" at the top of the JSON block; on the hover card
    (decisions 115, 119) after the reason and the red alert, before the must-know chips; omitted when
    there are none."""
    out = run()
    assert "patient_questions" not in out.content["_onvizit"]
    page = previsit_html.render(out.content, out.map, content_sha256=SHA)
    assert 'data-block="patient_questions"' not in page
    content = previsit.content(
        out.build, pack=out.pack, language="tr", written_at=WRITTEN, patient_questions=QUESTIONS
    )
    assert next(iter(content["_onvizit"])) == "patient_questions"
    assert content["_onvizit"]["patient_questions"] == QUESTIONS
    schema = form_schema.EXTRAS_SCHEMA["properties"]["patient_questions"]
    assert list(Draft202012Validator(schema).iter_errors(content["_onvizit"]["patient_questions"])) == []
    page = previsit_html.render(content, out.map, content_sha256=SHA)
    block = page.index('data-block="patient_questions"')
    assert page.index("<main>") < block < page.index("</main>")
    if 'data-block="important"' in page:
        assert block < page.index('data-block="important"')
    assert "Hastanın doktora soruları" in page and "bu ciddi mi" in page
    assert "Ameliyat gerekir mi?\nİlacımı bırakmalı mıyım?" in page  # shown on two lines (pre-line)
    assert '<li data-source="closing" dir="auto">' in page and '<li data-source="side" dir="auto">' in page


TRANSLATED = [
    {
        "source": "side",
        "text": "هل هذا خطير؟",
        "text_tr": "Bu ciddi mi?",
        "machine_translated": True,
        "at": "2026-12-20T09:00:00+00:00",
    },
    {
        "source": "closing",
        "text": "Нужна ли операция?",
        "machine_translated": False,
        "at": "2026-12-20T09:05:00+00:00",
    },
]


def test_the_patients_questions_are_in_turkish_with_their_own_words_beside() -> None:
    """Owner decision 118: a session in another language shows the machine translation, the patient's
    own words in small muted text below it and "makine çevirisi"; without a translation the patient's
    words and "Türkçe çevirisi yok". A Turkish session's questions are as they were."""
    out = run()
    content = previsit.content(
        out.build, pack=out.pack, language="ar", written_at=WRITTEN, patient_questions=TRANSLATED
    )
    assert content["_onvizit"]["patient_questions"] == TRANSLATED
    assert not [c for c in codes(content, pack=out.pack) if c[0] == "bad_patient_questions"]
    schema = form_schema.EXTRAS_SCHEMA["properties"]["patient_questions"]
    assert list(Draft202012Validator(schema).iter_errors(TRANSLATED)) == []
    html = previsit_html.render(content, out.map, content_sha256=SHA)
    page = Page(html)
    assert page.questions == [("side", "Bu ciddi mi?"), ("closing", "Нужна ли операция?")]
    assert page.originals == [("هل هذا خطير؟", "makine çevirisi"), ("", "Türkçe çevirisi yok")]
    assert '<span class="orig" dir="auto">هل هذا خطير؟</span>' in html
    assert (
        '<span dir="auto">Bu ciddi mi?</span>' in html
        and '<span dir="auto">Нужна ли операция?</span>' in html
    )
    # A translation is never claimed without its mark, and the mark never without a translation.
    validator = Draft202012Validator(schema)
    unmarked = [{**TRANSLATED[0], "machine_translated": False}]
    bare = [{k: v for k, v in TRANSLATED[0].items() if k != "machine_translated"}]
    empty = [{**TRANSLATED[0], "text_tr": ""}]
    claimed = [{**TRANSLATED[1], "machine_translated": True}]
    for bad in (unmarked, bare, empty, claimed):
        assert list(validator.iter_errors(bad)), bad
    # An entry the schema refuses shows the patient's words only, never a translation that is not marked.
    loose = copy.deepcopy(content)
    loose["_onvizit"]["patient_questions"] = unmarked
    assert Page(previsit_html.render(loose, out.map, content_sha256=SHA)).questions == [
        ("side", "هل هذا خطير؟")
    ]
    turkish = previsit.content(
        out.build, pack=out.pack, language="tr", written_at=WRITTEN, patient_questions=QUESTIONS
    )
    plain = Page(previsit_html.render(turkish, out.map, content_sha256=SHA))
    assert plain.originals == [("", ""), ("", "")] and "çeviri" not in "".join(plain.text)


# ---------------------------------------------------------------- RB-63: a pre-visit stopped before its end


def test_the_completion_status_of_decision_221_is_checked_and_marks_the_card_unless_complete() -> None:
    """Owner decision 221: ``complete`` (no stop reason), ``ended_early`` and ``abandoned`` (a stop reason),
    with machine-only id lists; the card's mark for anything but complete, never a list of items."""
    out = run()
    lists = {
        "presented_unanswered": ["fever"],
        "not_reached": ["cough"],
        "skipped_by_patient": [],
        "not_asked_by_design": ["smoking"],
        "covered_by": {"duration": "onset"},
    }
    for status, reason, marked in (
        ("complete", None, False),
        ("ended_early", "finish_early", True),
        ("abandoned", "timeout", True),
    ):
        block = {"status": status, **({"reason": reason} if reason else {}), **lists}
        content = previsit.content(
            out.build, pack=out.pack, language="tr", written_at=WRITTEN, completion=block
        )
        assert not [p for p in previsit.problems(content, out.map) if p.code == "bad_completion"], status
        html = previsit_html.render(content, out.map, content_sha256=SHA)
        assert ('data-completion="incomplete"' in html) is marked, status
        assert "presented_unanswered" not in html and "not_asked_by_design" not in html  # never shown
    for broken in (
        {"status": "complete", "reason": "abandoned"},
        {"status": "abandoned"},
        {"status": "done", "reason": "abandoned"},
        {"status": "abandoned", "reason": "abandoned", "not_reached": "cough"},
        {"status": "abandoned", "reason": "abandoned", "covered_by": {"a": 1}},
    ):
        content = previsit.content(
            out.build, pack=out.pack, language="tr", written_at=WRITTEN, completion=broken
        )
        assert [p for p in previsit.problems(content, out.map) if p.code == "bad_completion"], broken


def test_a_stopped_previsit_carries_its_completion_and_the_card_a_small_mark() -> None:
    out = run()
    stopped = {
        "status": "incomplete",
        "reason": "abandoned",
        "screen": "question",
        "item_id": "fever",
        "minute": 4.5,
        "asked": 6,
        "answered": 5,
    }
    content = previsit.content(
        out.build, pack=out.pack, language="tr", written_at=WRITTEN, completion=stopped
    )
    assert content["_onvizit"]["completion"] == stopped
    assert not [p for p in previsit.problems(content, out.map) if p.code == "bad_completion"]
    html = previsit_html.render(content, out.map, content_sha256=SHA)
    # The doctor-facing mark (new wording awaiting sign-off), after the reason and before the red alert.
    assert '<p class="inc" data-completion="incomplete">Tamamlanmadı</p>' in html
    assert html.index('data-completion="incomplete"') > html.index('data-block="reason"')
    # A whole pre-visit has no completion block and no mark.
    assert "completion" not in out.content["_onvizit"]
    assert "Tamamlanmadı" not in previsit_html.render(out.content, out.map, content_sha256=SHA)
    for broken in (
        {**stopped, "status": "complete"},
        {**stopped, "reason": "tired"},
        {**stopped, "asked": -1},
        {**stopped, "minute": "4"},
        "incomplete",
    ):
        bad = copy.deepcopy(content)
        bad["_onvizit"]["completion"] = broken
        assert [p.code for p in previsit.problems(bad, out.map) if p.code == "bad_completion"] == [
            "bad_completion"
        ], broken


def test_a_visit_without_the_model_is_marked_and_its_card_line_is_signed_and_shown() -> None:
    """Site N7: ``_onvizit.degraded.model`` in the JSON; the doctor's line, signed under owner decision 162,
    shown above the reason block only when the model was down."""
    out = run()

    def built(degraded: dict[str, object] | None) -> dict[str, object]:
        return previsit.content(
            out.build,
            pack=out.pack,
            language="tr",
            written_at=WRITTEN,
            red=out.red,
            rows=out.sheets.rows,
            degraded=degraded,
            narrative_verbatim=["başım ağrıyor"],
        )

    content = built({"model": True})
    assert content["_onvizit"]["degraded"] == {"model": True}
    assert content["_onvizit"]["narrative_verbatim"] == ["başım ağrıyor"]
    assert codes(content, pack=out.pack, red_column=False) == set()  # the contract's checks, schema included
    assert previsit_html.DEGRADED_MODEL_NOTICE_SIGNED is True
    # The signed wording, byte for byte.
    assert previsit_html.DEGRADED_MODEL_NOTICE == (
        "Bu görüşme model olmadan tamamlandı: şikâyet özeti yok, hastanın kendi sözleri aşağıda."
    )
    page = previsit_html.render(content, out.map, content_sha256=SHA)
    line = f'<p class="inc" data-degraded="model">{previsit_html.DEGRADED_MODEL_NOTICE}</p>'
    assert page.count(line) == 1
    assert page.index('data-degraded="model"') < page.index('data-block="reason"')
    # Only when the model was down: not for a normal visit, nor for any other degraded value.
    assert "degraded" not in out.content["_onvizit"]
    assert 'data-degraded="model"' not in previsit_html.render(out.content, out.map, content_sha256=SHA)
    for other in ({"model": False}, {}):
        page = previsit_html.render(built(other), out.map, content_sha256=SHA)
        assert 'data-degraded="model"' not in page
        assert previsit_html.DEGRADED_MODEL_NOTICE not in page


def test_the_model_down_line_is_refused_while_unsigned(monkeypatch) -> None:
    """With the switch off the card shows no line, even for a visit without the model."""
    out = run()
    content = previsit.content(
        out.build,
        pack=out.pack,
        language="tr",
        written_at=WRITTEN,
        red=out.red,
        rows=out.sheets.rows,
        degraded={"model": True},
        narrative_verbatim=["başım ağrıyor"],
    )
    monkeypatch.setattr(previsit_html, "DEGRADED_MODEL_NOTICE_SIGNED", False)
    page = previsit_html.render(content, out.map, content_sha256=SHA)
    assert 'data-degraded="model"' not in page
    assert previsit_html.DEGRADED_MODEL_NOTICE not in page
