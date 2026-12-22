"""Every department pack through the whole output chain: the form JSON and the page.

For each department two made-up interviews are built, every item answered, all positive and all
negative. The invariants below are what the pre-visit row promises the doctor and the owner's service
(docs/contracts/onprem-v1.md, sections 3.1 and 10)."""

from __future__ import annotations

import copy
import json
import re
from functools import cache
from pathlib import Path
from typing import Any

import pytest
from previsit_synthetic import DEPARTMENTS, HOSTILE, SHA, VISIT, Output, Page, maps, packs

from onvizit_protocols import form_maps, form_schema, previsit, previsit_html, triage
from onvizit_protocols.story import NOTE_HEADINGS, sheet_lines

REPO_ROOT = next(p for p in Path(__file__).resolve().parents if (p / "docs" / "contracts").is_dir())
SCHEMAS = REPO_ROOT / "docs" / "contracts" / "schemas"
CASES = [(department, kind) for department in DEPARTMENTS for kind in ("pos", "neg")]
ALLOWED_TAGS = {
    "html", "head", "meta", "title", "style", "body", "main", "section", "footer",
    "h2", "dl", "div", "dt", "dd", "p", "strong", "ul", "li", "span",
}  # fmt: skip
ALLOWED_ATTRS = {
    "lang", "dir", "charset", "name", "content", "class",
    "data-red", "data-rule", "data-block", "data-kind", "data-item", "data-source",
    "data-more", "data-language", "data-reason",
}  # fmt: skip
HEADINGS = list(dict.fromkeys(NOTE_HEADINGS.values()))


@cache
def output(department: str, kind: str, language: str = "tr") -> Output:
    return Output(department, kind, language)


@cache
def validator(version: str) -> Any:
    jsonschema = pytest.importorskip("jsonschema")
    referencing = pytest.importorskip("referencing")
    resources = [
        (schema["$id"], referencing.Resource.from_contents(schema))
        for schema in (json.loads(path.read_text(encoding="utf-8")) for path in SCHEMAS.glob("*.json"))
    ]
    registry = referencing.Registry().with_resources(resources)
    schema = form_schema.content_schema(maps().by_version(version))
    return jsonschema.Draft202012Validator(
        schema, registry=registry, format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER
    )


def test_there_are_packs_for_every_department() -> None:
    assert len(DEPARTMENTS) >= 26 and {"genel", "pediatri", "kadin_dogum", "kardiyoloji"} <= set(DEPARTMENTS)


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_the_form_json_may_be_written(department: str, kind: str) -> None:
    run = output(department, kind)
    assert (
        previsit.problems(run.content, run.map, visit_date=VISIT, pack=run.pack, red_column=bool(run.red))
        == []
    )
    assert sorted(e.message for e in validator(run.map.version).iter_errors(run.content)) == []
    assert run.build.unmapped == ()


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_the_department_uses_its_own_map_or_the_general_one(department: str, kind: str) -> None:
    run = output(department, kind)
    own = maps().departments().get(department)
    assert run.content["form_map_version"] == (own or maps().general.version)
    general_parts = [part.id for part in maps().general.parts]
    parts = [key for key in run.content if key not in ("schema", "form_map_version", "_onvizit")]
    assert parts == [part.id for part in run.map.parts] + [run.map.diagnosis.part]
    if own is None:
        assert parts[:-1] == general_parts  # no part of another department's form
    assert run.content["_onvizit"]["pack"] == {"department": department, "hash": run.pack.hash}


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_no_confirmed_answer_is_lost(department: str, kind: str) -> None:
    """Every confirmed answer is a sentence of the doctor's story field, whether or not the department
    has a map of its own; a field is an extra place for it, never the only one."""
    run = output(department, kind)
    lines = sheet_lines(run.sheets.note)
    cited = {item for line in lines for item in line["fact_ids"]}
    missing = set(run.answers) - cited
    # by design: a "no" to "do you take medicines" is not read once the medicine list is answered
    assert missing <= {"current_medicines"}, missing
    if missing:
        assert "medicine_list" in cited and run.answers["current_medicines"]["value"] == "no"
    assert {f["id"] for f in run.sheets.note["facts"]} == cited
    for line in lines:
        assert " ".join(line["text"].split()) in run.story, line["fact_ids"]
    # and nothing of another department: every fact, source and listed question is an item of this pack
    extras = run.content["_onvizit"]
    named = (
        cited | {s["item"] for s in extras["sources"].values()} | {r["item_id"] for r in extras["unanswered"]}
    )
    assert named <= set(run.pack.items)


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_the_story_field_is_one_line_per_fixed_heading_in_order(department: str, kind: str) -> None:
    run = output(department, kind)
    found = [line.split(": ", 1)[0] for line in run.story.splitlines()]
    assert found == [heading for heading in HEADINGS if heading in found]
    assert run.build.notes == ()  # the story states every fact: the builder had nothing to add
    declared = [line for line in run.story.splitlines() if line.startswith("Beyan edilen ölçümler: ")]
    for line in declared:
        assert not re.search(r"yaşında|Cinsiyet|Kan grubu|Düşme riski", line)


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_never_fill_fields_and_the_diagnosis_stay_empty(department: str, kind: str) -> None:
    run = output(department, kind)
    for part in run.map.parts:
        for field in part.fields:
            if field.fill == "never":
                assert run.content[part.id][field.id] in ("", []), field.id
    diagnosis = run.content[run.map.diagnosis.part]
    assert diagnosis[run.map.diagnosis.rows_field] == [] and diagnosis[run.map.diagnosis.code_field] == ""
    sex = run.inputs.values.get("sex")
    if sex == "erkek":
        assert all(
            run.content[p.id][f.id] in ("", [])
            for p in run.map.parts
            for f in p.fields
            if f.fill == "obstetric"
        )


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_red_comes_from_the_signed_rules_and_nothing_else(department: str, kind: str) -> None:
    run = output(department, kind)
    result = triage.evaluate(run.pack, run.inputs.values)
    fired = [rule.id for rule in run.pack.red_rules if rule.id in result.rules_fired]
    red = run.content["_onvizit"]["red"]
    assert red["value"] is (result.level == "RED")
    assert [source["rule_id"] for source in red["sources"]] == fired
    assert all(source["kind"] == "rule" for source in red["sources"])
    if kind == "neg":
        assert red == {"value": False, "at": None, "sources": []}
    else:
        assert red["value"] is True and all(source.get("label_tr") for source in red["sources"])


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_the_page_is_self_contained_and_escaped(department: str, kind: str) -> None:
    run = output(department, kind)
    content = copy.deepcopy(run.content)
    content["_onvizit"]["patient_questions"] = [{"source": "closing", "text": HOSTILE, "at": "x"}]
    complaint = _complaint_field(run)
    if complaint:
        content[complaint[0]][complaint[1]] = HOSTILE
    html = previsit_html.render(content, run.map, content_sha256=SHA)
    page = Page(html)
    assert html.startswith('<!DOCTYPE html>\n<html lang="tr" dir="ltr">')
    assert set(page.tags) <= ALLOWED_TAGS, set(page.tags) - ALLOWED_TAGS
    assert {name for _, name, _ in page.attrs} <= ALLOWED_ATTRS
    assert page.tags.count("html") == page.tags.count("body") == page.tags.count("style") == 1
    # The only url( in the page: the embedded font and the Vivax mark (data: URLs, nothing loaded).
    urls = re.findall(r"url\([^)]*\)", html)
    assert urls and all(u.startswith(previsit_html.DATA_URL_PREFIXES) for u in urls), urls
    lowered = re.sub(r"url\(data:[a-z0-9/+.-]+;base64,[A-Za-z0-9+/=]+\)", "", html).lower()
    for forbidden in (
        "<script",
        "javascript:",
        "://",
        "url(",
        "@import",
        " src=",
        " href=",
        " style=",
        " on",
    ):
        if forbidden == " on":
            assert not re.search(r"\son[a-z]+\s*=", html.split("<body>")[0])
            assert not any(name.startswith("on") for _, name, _ in page.attrs)
        elif forbidden in ("<script", "javascript:"):
            assert forbidden not in lowered.replace("&lt;script", "")
        else:
            assert forbidden not in lowered, forbidden
    # The patient's words, escaped wherever they come from.
    assert "&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt; &amp; &lt;b&gt;kalın&lt;/b&gt;" in html
    assert "<script>" not in html and "<b>" not in html
    assert page.questions == [("closing", HOSTILE)]
    if complaint:
        assert page.reason["chief_complaint"] == HOSTILE.strip()
        assert html.count("&lt;script&gt;alert(&#x27;x&#x27;)&lt;/script&gt;") == 2
    assert page.metas == {
        "onvizit-content-sha256": SHA,
        "onvizit-form-map": run.map.version,
    }


def _complaint_field(run: Output) -> tuple[str, str] | None:
    """(part, field) of the form field the booth item chief_complaint filled, per ``_onvizit.sources``."""
    sources = run.content["_onvizit"]["sources"]
    return next(
        (
            (part.id, field.id)
            for part in run.map.parts
            for field in part.fields
            if sources.get(field.id, {}).get("item") == "chief_complaint"
        ),
        None,
    )


@pytest.mark.parametrize(("department", "kind"), CASES)
def test_the_card_leads_with_the_reason_and_the_red_alert_then_the_must_know_chips(
    department: str, kind: str
) -> None:
    """Owner decision 119: the hover card says why the patient came today (the chief complaint in the
    patient's words, with its onset) and what is red, then one chip per must-know kind; each value the
    JSON's own, the rest in the JSON. Owner decision 118: no identity line."""
    run = output(department, kind)
    page = Page(run.html)
    extras = run.content["_onvizit"]
    red = extras["red"]
    field = _complaint_field(run)
    complaint = str(run.content[field[0]][field[1]]).strip() if field else ""
    assert complaint, "every department's map has a field for the chief complaint"
    chips = [k for k in previsit_html.CHIP_KINDS if any(e["kind"] == k for e in extras["important"])]
    assert page.order == ["reason"] + (["red"] if red["value"] else []) + (["important"] if chips else []) + [
        "footer"
    ]
    assert page.reason["chief_complaint"] == complaint
    onset = page.reason.get("onset", "")
    for part in run.map.parts:
        for f in part.fields:
            value = run.content[part.id][f.id]
            if f.source and f.source.rule == "onset" and f.id in extras["sources"] and value:
                shown = next((o.label.lower() for o in f.options if o.value == value), str(value))
                assert shown in onset, (f.id, value, onset)
    sources = red["sources"] if red["value"] else []
    shown_red = sources[: previsit_html.RED_SHOWN]
    assert page.red == [
        (s.get("rule_id") or s.get("item_id"), s.get("label_tr") or s["rule_id"]) for s in shown_red
    ]
    assert page.more.get("red", 0) == len(sources) - len(shown_red)
    assert list(page.important) == chips
    for kind_, found in page.important.items():
        entries = [
            (e["item_id"], e["label_tr"], e["value_tr"]) for e in extras["important"] if e["kind"] == kind_
        ]
        assert len(found) == 1 and found[0] in entries
        assert kind_ not in page.more
    if kind == "pos":
        assert red["value"] and "red_flag" in {e["kind"] for e in extras["important"]}
    assert "header" not in page.tags
    assert "data-field" not in run.html and "data-part" not in run.html  # the form stays in the JSON
    assert run.content["frmnewcomplaint"]["9900_TC"] not in run.html
    text = " ".join(page.text)
    assert not re.search(r"(?<![0-9])[1-9][0-9]{10}(?![0-9])", text)  # nothing shaped like a TC number


@pytest.mark.parametrize("department", DEPARTMENTS)
@pytest.mark.parametrize("language", ["en", "ar"])
def test_the_doctors_output_is_turkish_whatever_language_the_session_ran_in(
    department: str, language: str
) -> None:
    if not packs().language_status(language).complete:
        pytest.skip(f"{language}: no complete translation")
    turkish, other = output(department, "pos"), output(department, "pos", language)
    # The note is the Turkish one word for word, but for the mark after the patient's own free-text words.
    mark = f" ({previsit.OWN_LANGUAGE_TR})"

    def unmarked(doc: Any) -> Any:
        return json.loads(json.dumps(doc, ensure_ascii=False).replace(mark, ""))

    free = {i for i, item in other.pack.items.items() if item.kind == "free_text"}
    assert any(set(t["fact_ids"]) & free and mark in t["text"] for t in other.sheets.note["templates"])
    assert mark not in json.dumps(turkish.content, ensure_ascii=False)
    assert unmarked(other.sheets.note) == turkish.sheets.note
    assert other.sheets.story != turkish.sheets.story  # the patient's own story is in their language
    expected = json.loads(json.dumps(turkish.content))
    expected["_onvizit"]["language"] = language
    expected["_onvizit"]["approval"]["language"] = language
    assert unmarked(other.content) == expected
    assert '<html lang="tr" dir="ltr">' in other.html
    assert f'data-language="{language}"' in other.html and "data-language" not in turkish.html


def test_a_reply_cannot_forge_a_heading_line_or_markup() -> None:
    run = output("genel", "pos")
    first = run.story.splitlines()[0]
    assert first.startswith("Şikâyet ve seyir: ") and " ".join(HOSTILE.split()) in first
    assert run.story.count("\nAlerjiler: ") == 1 and run.story.count("\nİlaçlar: ") == 1
    assert "\n" not in run.content["frmnewcomplaint"]["complaintdefination"]


def test_the_made_up_department_map_gives_its_department_structured_fields() -> None:
    run = output("gogus_hastaliklari", "pos")
    assert run.content["ornekGogusFormu"]["ornek_balgam"] == "Balgam yok"
    assert run.content["ornekGogusFormu"]["ornek_belirtiler"] == ["1", "2", "3", "4"]
    assert run.content["ornekGogusFormu"]["ornek_sft"] == ""
    report = form_maps.coverage(run.map, run.pack.items)
    assert "sputum" in report.placed and "sputum" not in report.text_only
    assert "ornekGogusFormu" not in output("kardiyoloji", "pos").content


def test_a_department_without_a_map_keeps_its_own_items_as_story_sentences() -> None:
    run = output("kardiyoloji", "pos")
    report = form_maps.coverage(run.map, run.pack.items)
    own = [item for item in ("palpitations", "orthopnea", "leg_swelling") if item in run.pack.items]
    assert own and set(own) <= set(report.text_only)
    lines = {tuple(line["fact_ids"]): line["text"] for line in sheet_lines(run.sheets.note)}
    for item in own:
        text = next(text for ids, text in lines.items() if item in ids)
        assert text in run.story
