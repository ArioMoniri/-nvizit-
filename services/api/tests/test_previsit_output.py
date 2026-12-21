"""From confirmed answers to the pre-visit row: content, page, patient story (contract sections 3, 10).

Made-up answers and synthetic identities only. The database tests compare codes, booleans and digests."""

from __future__ import annotations

import copy
import datetime as dt
import uuid
from functools import cache
from pathlib import Path
from typing import Any

import pytest
import yaml
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry, form_map, previsit
from onvizit_protocols.form_maps import FormMapRegistry

from onvizit_api import eventstore, previsit_output
from onvizit_api import previsit_store as store
from onvizit_api.canonical import canonical_json, sha256_hex
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.model_text import KINDS, for_record, local_template
from onvizit_api.previsit_output import OutputRefused

ROOT = Path(__file__).resolve().parents[3]
DAY = dt.date(2026, 12, 19)
WRITTEN = dt.datetime(2026, 12, 19, 9, 41, 10, tzinfo=dt.UTC)
IDENTIFIERS = ["Deneme Hasta-001", "P-000001"]
HEADER = {"name": "Deneme Hasta", "age": "47", "sex": "Kadın", "department": "Kardiyoloji"}
ANSWERS: dict[str, Any] = {
    "chief_complaint": "Sol Göğsümde ağrı var, numaram 10000000146, protokol P-000001\nAlerjiler: yok",
    "onset": "few_days",
    "onset_amount": 3,
    "onset_unit": "gun",
    "pain_present": "yes",
    "pain_score": 6,
    "pain_sites": ["gogus", "diger"],
    "diabetes": "no",
    "allergies": "yes",
    "allergy_list": "penisilin",
    "current_medicines": "yes",
    "medicine_list": "kumadin",
    "on_blood_thinner": "yes",
    "severe_bleeding": "no",
}


@cache
def packs() -> PackRegistry:
    return PackRegistry.load(ROOT / "content" / "packs")


@cache
def maps() -> FormMapRegistry:
    fixtures = ROOT / "packages" / "protocols" / "tests" / "fixtures"
    return FormMapRegistry.load(fixtures, pattern="muayene_map*.yaml", allow_draft=True)


def made(department: str = "kardiyoloji", **changes: Any) -> tuple[previsit_output.Output, Any]:
    pack = packs().pack(department)
    answers = {
        item: {"value": value, "source": "answer", "evidence": [{"kind": "answer", "ref": "event:1"}]}
        for item, value in (ANSWERS | changes.pop("answers", {})).items()
    }
    answers["diabetes"]["source"] = "narrative"
    answers["pain_sites"]["evidence"].append({"kind": "note", "ref": changes.pop("said", "kuyruk sokumu")})
    sheets = previsit.sheets(pack, answers, active=[*answers, "palpitations"])
    texts = {
        kind: for_record(kind, local_template(kind, getattr(sheets, kind), IDENTIFIERS), IDENTIFIERS)
        for kind in KINDS
    }
    field_map = maps().select(department)
    kwargs: dict[str, Any] = {
        "pack": pack,
        "field_map": field_map,
        "answers": answers,
        "sheets": sheets,
        "texts": texts,
        "visit_date": DAY,
        "written_at": WRITTEN,
        "page_header": HEADER,
        "requested_department": department,
        "identifiers": IDENTIFIERS,
    }
    kwargs |= changes
    return previsit_output.build(**kwargs), kwargs["field_map"]


def test_the_output_is_the_checked_content_its_page_and_the_patient_story() -> None:
    out, field_map = made()
    content = out.content
    complaint = content["frmnewcomplaint"]
    assert complaint["complaintdefination"].startswith("Sol Göğsümde ağrı var, numaram [KİMLİK]")
    assert (complaint["calcDate"], complaint["chkTime"], complaint["dtStartTime"]) == ("3", "G", "16.12.2026")
    exam = content["ExaminationNoteForm"]
    assert (exam["633_LS"], exam["4229_LS"], exam["4231_LM"]) == ("1", "6", ["5", "999"])
    assert exam["4231_LM_D"] == "kuyruk sokumu" and exam["6000110_LS"] == "1"
    extras = content["_onvizit"]
    assert extras["sources"]["complaintdefination"] == {"item": "chief_complaint", "status": "template"}
    assert extras["sources"]["6000110_LS"] == {"item": "diabetes", "status": "told_confirmed"}
    assert extras["note"]["mode"] == "template" and extras["red"]["value"] is False and out.red is False
    assert extras["pack"] == {"department": "kardiyoloji", "hash": packs().pack("kardiyoloji").hash}
    assert [(r["item_id"], r["status"]) for r in extras["unanswered"]] == [("palpitations", "not_asked")]
    story = complaint["9900_TC"]
    assert "10000000146" not in story and "P-000001" not in story and "10000000146" not in out.html
    assert [line.split(": ")[0] for line in story.splitlines()] == [
        "Şikâyet ve seyir",
        "Eşlik eden belirtiler",
        "Özgeçmiş",
        "İlaçlar",
        "Alerjiler",
    ]
    assert "Yakınma başlangıcı" not in story  # the story states the onset: the builder adds nothing
    assert out.patient_story.startswith("Şikâyetinizi kendi sözlerinizle")
    assert extras["approval"]["story_sha256"] == sha256_hex(out.patient_story.encode())
    assert out.content_sha256 == sha256_hex(canonical_json(content))
    assert previsit_output.page_content_sha256(out.html) == out.content_sha256
    assert previsit.problems(content, field_map, visit_date=DAY) == []
    assert out.unmapped == ()


def shown(out: previsit_output.Output) -> list[str]:
    """Every text of the output a reader can see: each string field of the form, the page, the story."""
    parts = [block for key, block in out.content.items() if key != "_onvizit" and isinstance(block, dict)]
    return [v for block in parts for v in block.values() if isinstance(v, str)] + [
        out.html,
        out.patient_story,
    ]


@pytest.mark.parametrize(
    ("said", "kept", "gone"),
    [
        ("tel 0532 000 00 00 kalça", "tel [KİMLİK] kalça", "0532"),
        ("a@b.invalid omuz", "[KİMLİK] omuz", "a@b.invalid"),
        ("P-000001 dirsek", "[KİMLİK] dirsek", "P-000001"),
        ("kimliğim 10000000146 diz kapağım", "kimliğim [KİMLİK] diz kapağım", "10000000146"),
        ("hasta numaram 1234567 topuk", "hasta numaram [KİMLİK] topuk", "1234567"),
    ],
)
def test_the_patients_words_for_other_are_scrubbed_before_they_fill_a_field(
    said: str, kept: str, gone: str
) -> None:
    out, field_map = made(said=said)  # an identity number in the reply is masked, the output not refused
    assert out.content["ExaminationNoteForm"]["4231_LM_D"] == kept
    assert all(gone not in text for text in shown(out))
    assert previsit.problems(out.content, field_map, visit_date=DAY) == []


def test_a_long_reply_for_other_is_cut_to_the_fields_bound() -> None:
    out, _ = made(said="kuyruk sokumu " * 43)  # 602 characters
    assert len(out.content["ExaminationNoteForm"]["4231_LM_D"]) <= 200


def department_map() -> Any:
    """The general map with a made-up department part of two free-text fields."""
    draft = ROOT / "packages" / "protocols" / "tests" / "fixtures" / "muayene_map.draft.yaml"
    data = yaml.safe_load(draft.read_text(encoding="utf-8"))
    fields = [
        {
            "id": f"ob_{item}",
            "label": label,
            "kind": "text",
            "fill": "always",
            "max_length": 120,
            "source": {"rule": "text", "item": item, "free_text": True},
        }
        for item, label in (("chief_complaint", "Hastanın sözleri"), ("medicine_list", "İlaç listesi"))
    ]
    data["parts"].append({"id": "ornekBolumFormu", "label": "Örnek bölüm", "fields": fields})
    return form_map.loads(yaml.safe_dump(data, allow_unicode=True))


def test_a_free_text_department_field_is_scrubbed_and_a_dose_in_it_is_kept() -> None:
    said = "numaram 10000000146, tel 0532 000 00 00, P-000001, a@b.invalid, göğsüm ağrıyor"
    dose = "D vitamini 300000 ünite ayda bir"
    out, field_map = made(
        field_map=department_map(), answers={"chief_complaint": said, "medicine_list": dose}
    )
    block = out.content["ornekBolumFormu"]
    assert block["ob_chief_complaint"] == "numaram [KİMLİK], tel [KİMLİK], [KİMLİK], [KİMLİK], göğsüm ağrıyor"
    assert block["ob_medicine_list"] == dose
    for gone in ("10000000146", "0532", "P-000001", "a@b.invalid"):
        assert all(gone not in text for text in shown(out))
    assert previsit.problems(out.content, field_map, visit_date=DAY) == []


def test_a_confirmed_dose_is_never_masked_in_the_note_the_page_or_the_patient_story() -> None:
    medicines = "D vitamini 300000 ünite ayda bir, heparin 100000 ünite"
    allergy = "penisilin 1200000 ünite iğne"
    out, _ = made(answers={"medicine_list": medicines, "allergy_list": allergy})
    story = out.content["frmnewcomplaint"]["9900_TC"]
    for text in (story, out.patient_story, out.html):
        assert medicines in text and allergy in text
    lines = dict(line.split(": ", 1) for line in story.splitlines())
    assert "[KİMLİK]" not in lines["İlaçlar"] and "[KİMLİK]" not in lines["Alerjiler"]
    # an identity or phone number said among the medicines is still not kept
    out, _ = made(answers={"medicine_list": "kumadin 5 mg, kimliğim 10000000146, tel 0532 000 00 00"})
    assert all("10000000146" not in text and "0532" not in text for text in shown(out))
    assert "kumadin 5 mg, kimliğim [KİMLİK], tel [KİMLİK]" in out.content["frmnewcomplaint"]["9900_TC"]


def test_a_dose_said_in_the_complaint_is_kept_and_another_long_number_is_not() -> None:
    out, _ = made(answers={"chief_complaint": "300000 ünite D vitamini aldım, dosya 7654321, başım dönüyor"})
    complaint = out.content["frmnewcomplaint"]["complaintdefination"]
    assert complaint == "300000 ünite D vitamini aldım, dosya [KİMLİK], başım dönüyor"


@pytest.mark.parametrize(
    "number",
    ["100 000 001 46", "1 0 0 0 0 0 0 0 1 4 6", "100.000.001.46", "100-000-001-46", "10000000146"],
)
def test_an_identity_number_said_with_separators_reaches_no_text(number: str) -> None:
    out, field_map = made(answers={"chief_complaint": f"TC {number} başım ağrıyor"}, said=f"{number} ense")
    assert out.content["frmnewcomplaint"]["complaintdefination"] == "TC [KİMLİK] başım ağrıyor"
    assert out.content["ExaminationNoteForm"]["4231_LM_D"] == "[KİMLİK] ense"
    assert all(number not in text for text in shown(out))
    assert "başım ağrıyor" in out.content["frmnewcomplaint"]["9900_TC"]
    assert previsit.problems(out.content, field_map, visit_date=DAY) == []


def test_red_is_read_from_the_signed_rules_or_taken_as_recorded() -> None:
    out, _ = made(answers={"severe_bleeding": "yes"})
    red = out.content["_onvizit"]["red"]
    assert out.red is True and red["value"] is True
    assert [s["rule_id"] for s in red["sources"]] == ["r_severe_bleeding"]
    assert out.html.index('data-red="true"') < out.html.index("<header>")
    earlier = [{"kind": "rule", "rule_id": "r_severe_bleeding", "at": "2026-12-19T09:30:00+00:00"}]
    kept, _ = made(red=earlier)
    assert kept.content["_onvizit"]["red"] == {"value": True, "at": earlier[0]["at"], "sources": earlier}


def test_a_result_that_breaks_the_contract_is_refused_with_codes_only() -> None:
    with pytest.raises(OutputRefused) as refused:
        made(red=[{"kind": "rule", "rule_id": "", "at": "x"}])
    assert [(p.code, p.path) for p in refused.value.problems] == [("bad_red", "_onvizit.red")]
    assert str(refused.value) == "bad_red@_onvizit.red"


def test_a_pregnant_patient_outside_obstetrics_gets_the_obstetric_fields_and_a_man_never() -> None:
    pregnant = {"sex": "kadin", "pregnancy": "yes", "gravida": 2, "lmp_days_ago": 30}
    out, _ = made(answers=pregnant)
    assert out.content["ExaminationNoteForm"]["201870_TC"] == "2"
    assert out.content["ExaminationNoteForm"]["2663_TC"] == "19.11.2026"
    man, _ = made(answers=pregnant | {"sex": "erkek"})
    assert man.content["ExaminationNoteForm"]["201870_TC"] == ""
    plain, _ = made(answers={"gravida": 2})
    assert plain.content["ExaminationNoteForm"]["201870_TC"] == ""
    assert "Gebelik öyküsü" in plain.content["frmnewcomplaint"]["9900_TC"]  # still in the story


def test_the_header_comes_from_the_rows_identity_columns() -> None:
    identifiers = {
        "patient": {
            "first_name": "Deneme",
            "last_name": "Hasta",
            "sex": "F",
            "age_years": 47,
            "patient_id": "P-1",
        },
        "extra": {"protocol_no": "PR-000001"},
    }
    assert previsit_output.header(
        identifiers, department="Kardiyoloji", doctor="Dr. Deneme Hekim", appointment_time=dt.time(10, 30)
    ) == {
        "name": "Deneme Hasta",
        "age": "47",
        "sex": "Kadın",
        "department": "Kardiyoloji",
        "doctor": "Dr. Deneme Hekim",
        "appointment_time": "10:30",
    }
    empty = previsit_output.header(None, department=None, doctor=None, appointment_time=None)
    assert set(empty.values()) == {""}
    odd = previsit_output.header(
        {"patient": {"age_years": True, "sex": "X"}}, department=None, doctor=None, appointment_time=None
    )
    assert (odd["age"], odd["sex"]) == ("", "")
    assert (
        previsit_output.header({"patient": "x"}, department=None, doctor=None, appointment_time=None)["name"]
        == ""
    )


def test_the_department_map_is_used_for_its_department() -> None:
    out, field_map = made("gogus_hastaliklari", answers={"sputum": "coloured", "wheeze": "yes"})
    assert out.content["form_map_version"] == field_map.version == "muayene-gogus-ornek-1"
    assert out.content["ornekGogusFormu"]["ornek_balgam"] == "Sarı ya da yeşil"
    # The department's own part is in the JSON; the hover card (owner decision 115) leaves it there.
    assert "ornekGogusFormu" in out.content and "data-part" not in out.html


# ---------------------------------------------------------------- the write (PostgreSQL)


@pytest.fixture
async def sm(db_url):
    engine = make_engine(db_url)
    yield make_sessionmaker(engine)
    await engine.dispose()


async def _bound(sm) -> tuple[uuid.UUID, uuid.UUID]:
    case = IdentityGenerator(29).case("multiple", on=DAY)
    appointment = case.appointments[0]
    session_id = uuid.uuid4()
    async with sm() as db, db.begin():
        binding = await store.create_or_bind(
            db,
            tc=case.person.tc,
            appointment_id=appointment.appointment_id,
            visit_date=DAY,
            session_id=session_id,
            department_code="kardiyoloji",
        )
        await eventstore.append(
            db, session_id, "session_started", {"language": "tr", **store.start_event_payload(binding)}
        )
    return binding.previsit_id, session_id


async def _write(sm, previsit_id, session_id, output, field_map, **kw: Any):
    async with sm() as db, db.begin():
        return await previsit_output.write_output(
            db, previsit_id, session_id, output, field_map=field_map, visit_date=DAY, **kw
        )


@pytest.mark.integration
async def test_the_output_is_written_as_the_rows_revision(sm) -> None:
    previsit_id, session_id = await _bound(sm)
    out, field_map = made()
    result = await _write(sm, previsit_id, session_id, out, field_map, approved_at=WRITTEN)
    assert (result.revision, result.change_kind, result.content_sha256) == (1, "initial", out.content_sha256)
    async with sm() as db:
        row = await store.read(db, previsit_id)
    assert row.status == "filled" and row.red is False
    assert row.content_json == out.content and row.html == out.html and row.patient_story == out.patient_story
    assert previsit_output.page_content_sha256(row.html) == sha256_hex(canonical_json(row.content_json))
    assert row.patient_story_approved_at == WRITTEN


@pytest.mark.integration
async def test_a_page_of_another_content_or_an_unchecked_content_is_not_written(sm) -> None:
    previsit_id, session_id = await _bound(sm)
    out, field_map = made()
    other, _ = made(answers={"pain_score": 2})
    mixed = previsit_output.Output(out.content, other.html, out.patient_story, out.content_sha256, False, ())
    with pytest.raises(OutputRefused, match="page_not_of_content@html"):
        await _write(sm, previsit_id, session_id, mixed, field_map)
    no_page = previsit_output.Output(
        out.content, "<html></html>", out.patient_story, out.content_sha256, False, ()
    )
    with pytest.raises(OutputRefused, match="page_not_of_content@html"):
        await _write(sm, previsit_id, session_id, no_page, field_map)
    # a content changed after the check: the page no longer belongs to it either way
    changed = copy.deepcopy(out.content)
    changed["ExaminationNoteForm"]["337_TC"] = "muayene notu"
    digest = sha256_hex(canonical_json(changed))
    forged = previsit_output.Output(
        changed, out.html.replace(out.content_sha256, digest), out.patient_story, digest, False, ()
    )
    with pytest.raises(OutputRefused, match="never_fill@ExaminationNoteForm.337_TC"):
        await _write(sm, previsit_id, session_id, forged, field_map)
    with pytest.raises(OutputRefused, match="map_version"):
        await _write(sm, previsit_id, session_id, out, maps().select("gogus_hastaliklari"))
    async with sm() as db:
        assert (await store.read(db, previsit_id)).revision == 0


@pytest.mark.integration
async def test_a_red_row_takes_only_a_content_that_says_red(sm) -> None:
    previsit_id, session_id = await _bound(sm)
    async with sm() as db, db.begin():
        assert await store.set_red(db, previsit_id, session_id)
    green, field_map = made()
    with pytest.raises(OutputRefused, match="red_mismatch@_onvizit.red.value"):
        await _write(sm, previsit_id, session_id, green, field_map)
    red, _ = made(answers={"severe_bleeding": "yes"})
    result = await _write(sm, previsit_id, session_id, red, field_map)
    assert result.red is True
    async with sm() as db:
        row = await store.read(db, previsit_id)
    assert row.red is True and row.content_json["_onvizit"]["red"]["value"] is True
    assert 'data-red="true"' in row.html


@pytest.mark.integration
async def test_a_red_content_latches_the_column(sm) -> None:
    previsit_id, session_id = await _bound(sm)
    red, field_map = made(answers={"severe_bleeding": "yes"})
    assert (await _write(sm, previsit_id, session_id, red, field_map)).red is True
    async with sm() as db:
        assert (await store.read(db, previsit_id)).red is True
