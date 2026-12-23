"""Department examination forms in the admin panel (owner decisions 88, 89, 91), and a pre-visit row
written with one: import → versions and routes → activate / roll back → the interview at the API →
the row's JSON keyed as the department's form, valid against its generated schema, and its page with
the red banner on top.

The export is made up in the owner's exact shape (packages/protocols/tests/fixtures/ehr). Identities
are generated at run time; accounts are work aliases."""

from __future__ import annotations

import json
from contextlib import aclosing
from pathlib import Path
from typing import Any

import jsonschema
import pytest
import referencing
from onvizit_devtools.identities import IdentityGenerator, SyntheticCase
from onvizit_protocols import ehr_forms, form_schema, icd_import

from onvizit_api import forms_admin
from onvizit_api.auth import Principal
from tests.pod import SCHEMAS, PodInference, appointment, person
from tests.test_icd_admin import STATEMENT, _operator, codes_dir
from tests.test_local_auth import _onprem_app, _rows

pytestmark = pytest.mark.integration

ROOT = Path(__file__).resolve().parents[3]
EHR = ROOT / "packages" / "protocols" / "tests" / "fixtures" / "ehr"
EXPORT = (EHR / "departments_export.sample.json").read_bytes()
SOURCE_MARKERS = ("his.example.invalid", "/ornek/tani/ekle", "patientId", "ornekGizli1")
OPERATOR = Principal(sub="op-forms", realm="ops", roles=frozenset({"platform_operator"}))
RED_ITEM = "blood_vomit_stool"  # a red-flag question every dahiliye interview asks


@pytest.fixture
def pod(app_factory, tmp_path):
    return _onprem_app(
        app_factory,
        icd_codes_dir=str(codes_dir(tmp_path / "codes")),
        forms_dir=str(ROOT / "content" / "forms"),
    )


async def _import(c: Any, h: dict[str, str], data: bytes = EXPORT, **fields: str) -> Any:
    return await c.post(
        "/admin/v1/forms/import", files={"file": ("bolum-formlari.json", data)}, data=fields, headers=h
    )


async def test_an_export_becomes_versions_routes_and_active_forms(pod, raw_dsn):
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await _import(c, h, activate="true")
        assert r.status_code == 200, r.text
        made = r.json()
        assert (made["departments"], sorted(made["created"]), made["unchanged"]) == (
            3,
            ["form-33-1", "form-35-1", "form-a5-1"],
            0,
        )
        # The test registry knows two packs: the default route follows the service name, else general.
        assert {a["service_code"]: a["department"] for a in made["activated"]} == {
            "33": "kardiyoloji",
            "35": "genel",
            "A5": "genel",
        }
        assert all(m["kind"] in ("voice", "video") and m["state"] for m in made["media"])
        page = (await c.get("/admin/v1/forms")).json()
        by_code = {s["service_code"]: s for s in page["services"]}
        assert by_code["33"]["active"] == "form-33-1" and by_code["33"]["service_name"] == "Kardiyoloji"
        assert by_code["33"]["versions"][0]["summary"]["history_fields"] == 2
        assert by_code["33"]["versions"][0]["summary"]["diagnosis"] == "list"
        assert {p["code"] for p in page["packs"]} >= {"kardiyoloji", "noroloji"}

        # The same export again changes nothing; a changed department is a new version, not active.
        again = (await _import(c, h)).json()
        assert (again["created"], again["unchanged"], again["activated"]) == ([], 3, [])
        changed = json.loads(EXPORT)
        changed["departments"]["35"]["muayeneFormu"]["fields"]["ornekTasOyku"]["question"] = "Taş öyküsü (2)"
        newer = (await _import(c, h, json.dumps(changed).encode())).json()
        assert newer["created"] == ["form-35-2"]
        r = await c.post("/admin/v1/forms/35/activate", json={"version": "form-35-2"}, headers=h)
        assert r.status_code == 200 and (r.json()["active"], r.json()["previous"]) == (
            "form-35-2",
            "form-35-1",
        )
        r = await c.post("/admin/v1/forms/35/rollback", headers=h)
        assert (r.json()["active"], r.json()["previous"]) == ("form-35-1", "form-35-2")
        r = await c.post("/admin/v1/forms/35/activate", json={"version": "form-33-1"}, headers=h)
        assert r.status_code == 404  # a version of another service

        # The route of a service code is the panel's to change, to a pack that exists.
        r = await c.put("/admin/v1/forms/A5/route", json={"department": "noroloji"}, headers=h)
        assert r.status_code == 200 and r.json()["previous"] == "genel"
        r = await c.put("/admin/v1/forms/A5/route", json={"department": "yok_boyle"}, headers=h)
        assert r.status_code == 422

        schema = (await c.get("/admin/v1/forms/33/schema")).json()
        assert schema["properties"]["form_map_version"] == {"const": "form-33-1"}
        assert schema["properties"]["AddDiagnosis"]["properties"]["entries"]["items"]["properties"][
            "status"
        ] == {"const": "suggestion"}
        bad = await _import(c, h, b'{"schemaVersion": "1.1"}')
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "forms_refused"

    stored = json.dumps(
        [
            dict(r)
            for table in ("department_form_imports", "department_form_versions", "department_form_routes")
            for r in await _rows(raw_dsn, f"SELECT * FROM {table}")  # noqa: S608 - fixed names
        ],
        default=str,
        ensure_ascii=False,
    )
    assert not [m for m in SOURCE_MARKERS if m in stored]
    actions = [
        r["action"] for r in await _rows(raw_dsn, "SELECT action FROM audit_log WHERE action LIKE 'forms.%'")
    ]
    assert actions.count("forms.import") == 3 and "forms.rollback" in actions and "forms.route" in actions


async def test_only_an_operator_imports_and_the_upload_is_json(pod):
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await c.post("/admin/v1/forms/import", files={"file": ("x.csv", b"a,b")}, headers=h)
        assert r.status_code == 422 and r.json()["error"]["code"] == "forms_refused"
        r = await c.post("/admin/v1/forms/import", files={"file": ("x.json", EXPORT)})
        assert r.status_code in (401, 403)


async def test_the_icd_tables_take_the_hospitals_json_export(pod):
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await c.post(
            "/admin/v1/icd/icd10",
            files={"file": ("icd10.json", (EHR / "icd10_export.sample.json").read_bytes())},
            data={**STATEMENT, "edition": "Uydurma ICD-10"},
            headers=h,
        )
        assert r.status_code == 201, r.text
        made = r.json()
        assert made["rows"]["icd10"] == 4 and made["needs_side"]["icd10"] == 1
        r = await c.post(
            "/admin/v1/icd/map", files={"file": ("katalog.json", EXPORT)}, data=STATEMENT, headers={**h}
        )
        assert r.status_code == 201, r.text


# ---- end to end: import → interview → the row


def _validator(schema: dict[str, Any]) -> jsonschema.Draft202012Validator:
    resources = [
        (doc["$id"], referencing.Resource.from_contents(doc))
        for doc in (json.loads(p.read_text(encoding="utf-8")) for p in SCHEMAS.glob("*.json"))
    ]
    return jsonschema.Draft202012Validator(
        schema,
        registry=referencing.Registry().with_resources(resources),
        format_checker=jsonschema.Draft202012Validator.FORMAT_CHECKER,
    )


async def test_an_interview_writes_the_row_as_the_departments_form_takes_it(pod_factory) -> None:
    gen = IdentityGenerator(seed=1912)
    one = SyntheticCase(
        scenario="single",
        person=person(gen, age=52, sex="M"),
        appointments=(appointment(gen, "33", "Kardiyoloji"),),
    )
    pod = pod_factory(one, inference=PodInference(texts="lane"))
    await pod.enable_icd()
    flow = pod.services.previsit
    packs = {"kardiyoloji": "Kardiyoloji", "dahiliye": "Dahiliye (İç Hastalıkları)", "genel": "Genel"}
    async with pod.services.sessionmaker() as db, db.begin():
        await forms_admin.import_export(
            db, OPERATOR, EXPORT, base=flow.maps().general, packs=packs, fallback="genel", activate_all=True
        )
        # The route is the panel's: here service 33 is interviewed with the dahiliye pack.
        await forms_admin.set_route(db, OPERATOR, "33", "dahiliye", packs)

    sid, state = await pod.interview(one.person.tc, answers={RED_ITEM: "yes"})
    assert state["screen"] == "story"
    await pod.settle()
    row = await pod.row(one.person.tc)
    content = json.loads(row["content_json"])
    assert (row["department_code"], row["red"]) == ("dahiliye", True)
    assert content["form_map_version"] == "form-33-1"

    # Keyed exactly as the department's form: every field key of the export, no other.
    form = next(f for f in ehr_forms.parse(json.loads(EXPORT)) if f.service_code == "33")
    async with pod.services.sessionmaker() as db:
        await flow.forms.refresh(db)
    field_map = flow.forms.by_version("form-33-1")
    keys = {k for part in field_map.parts for k in content[part.id]}
    assert keys == {f.key for f in form.fields if f.type != ehr_forms.DIAGNOSIS_TYPE}
    assert content["frmnewcomplaint"]["complaintdefination"] and content["frmnewcomplaint"]["chkTime"] in (
        "",
        "G",
        "W",
        "M",
        "Y",
    )
    diagnosis = content["AddDiagnosis"]
    assert diagnosis["activeSystem"] == "ICD-10"
    entry = diagnosis["entries"][0]
    assert entry["status"] == "suggestion" and entry["icd10"]["code"] == "R07.4"
    assert entry["mapping"]["targetCode"] == entry["icd11"]["code"]
    extras = content["_onvizit"]
    assert set(extras["filler"]) == {f.key for f in form.fields}
    assert extras["filler"]["dtStartTime"]["dateFormat"] == "dd.mm.yyyy"
    assert any(e["kind"] == "red_flag" and e["item_id"] == RED_ITEM for e in extras["important"])
    errors = sorted(e.message for e in _validator(form_schema.content_schema(field_map)).iter_errors(content))
    assert errors == []

    # The doctor's hover card (owner decisions 115, 119): the reason for the visit, the red alert, then
    # the questions and must-know chips, no identity (decision 118); the form's parts, the ICD
    # suggestions and the red-flag answers (the red alert names them) stay in the JSON above.
    html = row["html"]
    assert html.index('data-block="reason"') < html.index('data-red="true"') < html.index("<main>")
    assert "<header" not in html and one.person.last_name not in html
    assert f'data-item="{RED_ITEM}"' not in html and html.index("</main>") < html.index("<footer>")
    assert "data-part" not in html and 'data-block="icd"' not in html and 'data-block="story"' not in html
    assert icd_import.WHO_CITATION not in html and one.person.tc not in html
    assert not [m for m in SOURCE_MARKERS if m in row["content_json"] + html]


async def test_a_department_of_the_service_list_writes_with_the_form_linked_to_it(pod_factory) -> None:
    """The appointment service's department list links service B9 to the form of service 35 (by its
    medical service id): a B9 appointment is written with form-35-1."""
    from onvizit_api import department_services as ds

    gen = IdentityGenerator(seed=1913)
    one = SyntheticCase(
        scenario="single",
        person=person(gen, age=52, sex="M"),
        appointments=(appointment(gen, "B9", "Örnek Bölüm"),),
    )
    pod = pod_factory(one, inference=PodInference(texts="lane"))
    flow = pod.services.previsit
    packs = {"kardiyoloji": "Kardiyoloji", "dahiliye": "Dahiliye (İç Hastalıkları)", "genel": "Genel"}
    listing = b"SERVISKODU,ID,SERVISADI,AKTIF,pack\nB9,911,\xc3\x96rnek B\xc3\xb6l\xc3\xbcm,1,dahiliye\n"
    async with pod.services.sessionmaker() as db, db.begin():
        await forms_admin.import_export(
            db, OPERATOR, EXPORT, base=flow.maps().general, packs=packs, fallback="genel", activate_all=True
        )
        planned = await ds.plan(db, ds.read(listing, ds.parse_columns(""), "pack"), packs, listing)
        assert [(x.form, x.form_by) for x in planned.lines] == [("35", "id")]
        await ds.apply(db, planned, actor_sub="installer", actor_realm="local-cli")

    _sid, state = await pod.interview(one.person.tc)
    assert state["screen"] == "story"
    await pod.settle()
    row = await pod.row(one.person.tc)
    assert row["department_code"] == "dahiliye"
    assert json.loads(row["content_json"])["form_map_version"] == "form-35-1"


@pytest.mark.parametrize("where", ["cloud", "on_prem"])
async def test_activating_a_form_plans_the_missing_clips_without_spending(
    pod_factory, raw_dsn, where
) -> None:
    from tests.test_catalogue_media import CLOUD_VOICE, ON_PREM_ONLY, FakeBackend
    from tests.test_local_auth import Clock

    pod = pod_factory()
    pod.services.media.backend = FakeBackend(status=CLOUD_VOICE if where == "cloud" else ON_PREM_ONLY)
    await pod.execute(  # room under the day's cap for a whole department's lines
        "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
        " VALUES ('media.daily_cap.voice_chars', '1000000'::jsonb, 1, now(), 'test')"
    )
    clock = Clock()
    pod.services.local_auth.clock = clock
    pod.services.local_auth.throttle.clock = clock
    c, h = await _operator((pod.app, clock))
    async with aclosing(c):
        made = (await _import(c, h, activate="true")).json()
    await pod.services.media.wait()
    planned = {(m["department"], m["kind"]): m for m in made["media"]}
    assert {d for d, _ in planned} == {a["department"] for a in made["activated"]}
    voice = planned[("kardiyoloji", "voice")]
    if where == "cloud":
        # A paid provider on the pod (on-site P0: the pod buys nothing): no quote is made or kept, the plan
        # says so, and nothing is queued or spent.
        assert voice["state"] == "cloud_media_off" and "quote" not in voice
        assert planned[("kardiyoloji", "video")]["state"] == "provider_unavailable"
        assert await _rows(raw_dsn, "SELECT 1 FROM media_job") == []
        assert await _rows(raw_dsn, "SELECT 1 FROM media_quote") == []
    else:
        # A free (on-prem) provider: the job is queued at once.
        assert voice["state"] == "queued" and voice["job"]["paid"] is False
        assert await _rows(raw_dsn, "SELECT 1 FROM media_job WHERE paid") == []
