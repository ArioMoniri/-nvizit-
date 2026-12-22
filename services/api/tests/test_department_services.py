"""The appointment service's department list, imported once (``onvizitctl department-route import``): each
department in use gets a route to its question pack, its numeric id and its imported examination form; the
dry run changes nothing; the real run is audited and shown on the panel's "Bölüm formları" page.

The list is made up ("Örnek Bölüm" and the like); the forms are the made-up export of the tests
(packages/protocols/tests/fixtures/ehr: services 33, 35 and A5, medical service ids 910-912)."""

from __future__ import annotations

import asyncio
import io
from pathlib import Path

import pytest
from onvizit_protocols.form_maps import FormMapRegistry
from sqlalchemy import func, select

from onvizit_api import department_routes as dr
from onvizit_api import department_services as ds
from onvizit_api import forms_admin
from onvizit_api.auth import Principal
from onvizit_api.cli import admin_main
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.models import AuditRecord, DepartmentFormRoute, DepartmentRouteAlias
from tests.test_icd_admin import _operator
from tests.test_local_auth import _onprem_app

ROOT = Path(__file__).resolve().parents[3]
EXPORT = (ROOT / "packages/protocols/tests/fixtures/ehr/departments_export.sample.json").read_bytes()
OPERATOR = Principal(sub="op-forms", realm="ops", roles=frozenset({"platform_operator"}))
PACKS = {
    "kardiyoloji": "Kardiyoloji",
    "dahiliye": "Dahiliye (İç Hastalıkları)",
    "pediatri": "Çocuk Sağlığı ve Hastalıkları (Pediatri)",
    "uroloji": "Üroloji",
    "genel": "Genel",
}
WHO = {"actor_sub": "installer", "actor_realm": "local-cli"}

LIST = """"SERVISKODU","ID","SERVISADI","AKTIF"
"01",45,Örnek Bölüm,1
"33",7140,Kardiyoloji Polikliniği,1
"45",7059,İç Hastalıkları,1
"46",7060,Çocuk Örnek Bölümü,1
"B9",911,Örnek İdrar Bölümü,1
"91",7135,Örnek Yönetim,0
"""


def _general():
    return FormMapRegistry.load(ROOT / "content" / "forms").general


async def _db(db_url: str):
    engine = make_engine(db_url, "null")
    return engine, make_sessionmaker(engine)


async def _forms(sessions) -> None:
    async with sessions() as db, db.begin():
        await forms_admin.import_export(
            db, OPERATOR, EXPORT, base=_general(), packs=PACKS, fallback="genel", activate_all=True
        )


async def _routes(db) -> dict[str, tuple[str, str | None, str | None]]:
    rows = (await db.execute(select(DepartmentFormRoute))).scalars()
    return {r.service_code: (r.department, r.service_id, r.form_code) for r in rows}


def test_the_list_is_read_with_its_own_columns_and_refused_when_it_is_not_one() -> None:
    columns = ds.parse_columns("")
    rows = ds.read(LIST.encode(), columns)
    assert [(r.code, r.service_id, r.active) for r in rows][:2] == [("01", "45", True), ("33", "7140", True)]
    assert rows[-1].active is False
    # A Turkish spreadsheet's semicolons and code page, other headers, and a pack column.
    other = "Kod;No;Ad;Durum;Set\r\nZ1;0007;Örnek  Bölüm;evet;genel\r\nZ2;;Başka Bölüm;1;\r\n"
    rows = ds.read(other.encode("cp1254"), ds.parse_columns("code=Kod,id=No,name=Ad,active=Durum"), "Set")
    assert [(r.code, r.service_id, r.name, r.pack, r.pack_given) for r in rows] == [
        ("Z1", "7", "Örnek Bölüm", "genel", True),
        ("Z2", "", "Başka Bölüm", None, False),
    ]
    refusals = {
        "a code twice": (LIST + '"33",9999,Örnek Bölüm 2,1\n', "listed twice"),
        "an id twice": (LIST + '"Z7",7140,Örnek Bölüm 2,1\n', "listed twice"),
        "a code that is not one": (LIST + '"A-1",9998,Örnek,1\n', "not 1-8 letters"),
        "an id that is not a number": (LIST + '"Z8",x1,Örnek,1\n', "not a number"),
        "an active flag that is neither": (LIST + '"Z9",9997,Örnek,belki\n', "neither 1 nor 0"),
    }
    for data, words in refusals.values():
        with pytest.raises(ds.ServiceListError, match=words):
            ds.read(data.encode(), columns)
    with pytest.raises(ds.ServiceListError, match="no column NO"):
        ds.read(LIST.encode(), ds.parse_columns("id=NO"))
    with pytest.raises(ds.ServiceListError, match="--columns"):
        ds.parse_columns("kod=SERVISKODU")


def test_a_pack_comes_from_the_name_an_alias_or_a_part_of_a_pack_name() -> None:
    assert ds.auto_pack("KARDİYOLOJİ POLİKLİNİĞİ", PACKS) == ("kardiyoloji", "exact")
    assert ds.auto_pack("İç Hastalıkları", PACKS) == ("dahiliye", "alias")
    assert ds.auto_pack("Örnek Kalp Birimi", PACKS, {"ornek kalp": "kardiyoloji"}) == ("kardiyoloji", "alias")
    assert ds.auto_pack("Böbrek Örnek Merkezi - Üroloji", PACKS) == ("uroloji", "alias")
    assert ds.auto_pack("Çocuk Örnek Bölümü", PACKS) == ("pediatri", "partial")
    assert ds.auto_pack("Örnek Bölüm", PACKS) == (None, "none")


@pytest.mark.integration
async def test_the_dry_run_changes_nothing_and_the_real_run_routes_links_and_audits(db_url) -> None:
    engine, sessions = await _db(db_url)
    try:
        await _forms(sessions)
        async with sessions() as db, db.begin():
            before = await _routes(db)
            await dr.record_miss(db, "", "İç Hastalıkları")  # reached the general pack before the import
            planned = await ds.plan(db, ds.read(LIST.encode(), ds.parse_columns("")), PACKS, LIST.encode())
            table = "\n".join(ds.table(planned))
        async with sessions() as db:
            assert await _routes(db) == before  # the dry run wrote nothing
            assert (
                await db.execute(select(func.count()).select_from(DepartmentRouteAlias))
            ).scalar_one() == 0
        assert "33       7140   Kardiyoloji Polikliniği" in table
        assert "1 ids are also service codes" in table  # id 45 is also the code of another department
        assert "forms no department of the list names: A5 Uydurma Nakil Merkezi" in table
        by_code = {line.service.code: line for line in planned.lines}
        assert (by_code["33"].pack, by_code["33"].via, by_code["33"].form) == ("kardiyoloji", "exact", "33")
        assert (by_code["B9"].pack, by_code["B9"].form, by_code["B9"].form_by) == (None, "35", "id")
        assert (by_code["01"].action, by_code["91"].via) == ("skip", "inactive")

        async with sessions() as db, db.begin():
            summary = await ds.apply(db, planned, **WHO)
        async with sessions() as db:
            routes = await _routes(db)
            assert routes["33"] == ("kardiyoloji", "7140", "33")
            assert routes["45"] == ("dahiliye", "7059", None)
            assert routes["46"] == ("pediatri", "7060", None)
            assert routes["B9"] == ("genel", "911", "35")  # a form without a pack: the general pack
            assert "01" not in routes and "91" not in routes  # no pack and no form; not in use
            aliases = {a["match_key"]: a["department"] for a in await dr.list_aliases(db)}
            assert aliases == {
                "kardiyoloji": "kardiyoloji",
                "ic hastaliklari": "dahiliye",
                "cocuk ornek": "pediatri",
            }
            assert await dr.unmapped(db) == []  # mapping the name cleared its count
            # The id finds the department (never the code: id 45 is not the service code 45).
            found = await dr.resolve(db, None, None, PACKS, service_id="7140")
            assert (found.pack, found.via, found.service_code) == ("kardiyoloji", "route_id", "33")
            assert (await dr.resolve(db, "45", "", PACKS)).service_code == "45"
            # Id 45 is the unrouted department 01's: it never reaches the route of service code 45.
            assert (await dr.resolve(db, None, None, PACKS, service_id="0045")).via == "fallback"
            found = await dr.resolve(db, "", "", PACKS, service_id="911")
            assert (found.pack, found.service_code) == ("genel", "B9")
            # The linked form is the one the session writes with.
            forms = forms_admin.Forms(files=lambda: FormMapRegistry.load(ROOT / "content" / "forms"))
            assert (await forms.choose(db, "B9", "genel")).field_map.version == "form-35-1"
            assert (await forms.choose(db, "33", "kardiyoloji")).field_map.version == "form-33-1"
            audit = (
                (await db.execute(select(AuditRecord).where(AuditRecord.action == "forms.service_import")))
                .scalars()
                .all()
            )
            assert [(a.target_type, a.details["routes"], a.details["matched"]) for a in audit] == [
                ("department_service_import", 4, 2)
            ]
            last = await ds.last_import(db)
        assert last is not None and last["by"] == "installer"
        assert [m["code"] for m in summary["matched"]] == ["33", "B9"]
        assert [m["code"] for m in last["summary"]["without_pack"]] == ["01", "B9"]
        assert [m["code"] for m in last["summary"]["without_form"]] == ["01", "45", "46"]
        assert last["summary"]["forms_without_service"] == [{"code": "A5", "name": "Uydurma Nakil Merkezi"}]
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_the_pack_column_decides_and_an_automatic_pack_keeps_the_panels_choice(db_url) -> None:
    engine, sessions = await _db(db_url)
    try:
        await _forms(sessions)
        async with sessions() as db, db.begin():
            await forms_admin.set_route(db, OPERATOR, "33", "dahiliye", PACKS)  # the panel's choice
            planned = await ds.plan(db, ds.read(LIST.encode(), ds.parse_columns("")), PACKS, LIST.encode())
            line = next(x for x in planned.lines if x.service.code == "33")
            assert (line.pack, line.notes) == ("dahiliye", ["kept dahiliye (the panel's choice)"])
            # The file's own pack column decides; a form found by its name; an unknown pack is refused.
            decided = LIST.replace(
                '"SERVISKODU","ID","SERVISADI","AKTIF"', "SERVISKODU,ID,SERVISADI,AKTIF,pack"
            )
            decided = decided.replace("Polikliniği,1", "Polikliniği,1,kardiyoloji").replace(
                "Örnek Bölüm,1", "Örnek Bölüm,1,general"
            )
            decided += "C1,77,Uydurma Nakil Merkezi,1,uroloji\n"
            rows = ds.read(decided.encode(), ds.parse_columns(""), "pack")
            planned = await ds.plan(db, rows, PACKS, decided.encode())
            assert planned.errors == []
            await ds.apply(db, planned, **WHO)
            routes = await _routes(db)
            assert routes["33"] == ("kardiyoloji", "7140", "33")
            assert routes["01"] == ("genel", "45", None)
            assert routes["C1"] == ("uroloji", "77", "A5")
            wrong = decided.replace(
                "C1,77,Uydurma Nakil Merkezi,1,uroloji", "C1,77,Uydurma Nakil Merkezi,1,yok_boyle"
            )
            planned = await ds.plan(db, ds.read(wrong.encode(), ds.parse_columns(""), "pack"), PACKS, b"x")
            assert planned.errors == ["row 8: no question pack 'yok_boyle'"]
            with pytest.raises(ds.ServiceListError):
                await ds.apply(db, planned, **WHO)
    finally:
        await engine.dispose()


@pytest.mark.integration
def test_the_admin_tool_imports_from_standard_input(db_url, capsys, monkeypatch) -> None:
    from onvizit_api import cli

    monkeypatch.setattr(cli, "_pack_names", lambda: PACKS)

    def run(*argv: str, data: str = LIST) -> int:
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(data.encode())))
        return admin_main(["department-route", "import", *argv, "--database-url", db_url])

    assert run("--dry-run") == 0
    out = capsys.readouterr().out
    assert "dry run: nothing was changed" in out and "İç Hastalıkları" in out

    async def count() -> int:
        engine, sessions = await _db(db_url)
        async with sessions() as db:
            n = (await db.execute(select(func.count()).select_from(DepartmentFormRoute))).scalar_one()
        await engine.dispose()
        return n

    assert asyncio.run(count()) == 0
    assert run() == 0
    assert "imported" in capsys.readouterr().out
    assert asyncio.run(count()) == 3  # 33, 45 and 46 have a pack; no form is imported here
    assert admin_main(["department-route", "list", "--database-url", db_url]) == 0
    assert "id 7140" in capsys.readouterr().out
    assert run("--columns", "code=KOD") == 2
    assert "no column KOD" in capsys.readouterr().err


@pytest.mark.integration
async def test_the_panel_shows_the_last_import(app_factory) -> None:
    pod = _onprem_app(app_factory)
    app, _clock = pod
    c, _h = await _operator(pod)
    assert (await c.get("/admin/v1/forms")).json()["service_import"] is None
    async with app.state.services.sessionmaker() as db, db.begin():
        planned = await ds.plan(db, ds.read(LIST.encode(), ds.parse_columns("")), PACKS, LIST.encode())
        await ds.apply(db, planned, **WHO)
    page = (await c.get("/admin/v1/forms")).json()
    await c.aclose()
    summary = page["service_import"]["summary"]
    assert (summary["rows"], summary["inactive"], summary["routes"]) == (6, 1, 3)
    assert [m["code"] for m in summary["without_pack"]] == ["01", "B9"]
    by_code = {s["service_code"]: s for s in page["services"]}
    assert (by_code["33"]["service_id"], by_code["33"]["form_code"]) == ("7140", None)


@pytest.mark.integration
async def test_an_imported_route_wins_over_discovery_and_discovery_never_overrides_the_import(db_url) -> None:
    from onvizit_api import department_discovery as dd
    from onvizit_api.models import DepartmentDiscovered

    engine, sessions = await _db(db_url)
    try:
        async with sessions() as db, db.begin():
            # Discovery saw two departments first and routed both by itself (automatic aliases).
            applied = await dd.record(db, [("45", "Genel Dahiliye"), (None, "Kalp Hastalıkları")], PACKS)
            assert sorted(applied) == ["45", "kalp hastaliklari"]
            # The list decides otherwise for 45, by its pack column.
            decided = "SERVISKODU,ID,SERVISADI,AKTIF,pack\n45,7059,Genel Dahiliye,1,kardiyoloji\n"
            decided += "Z1,7140,Kalp Hastalıkları,1,\n46,7060,Çocuk Örnek Bölümü,1,pediatri\n"
            rows = ds.read(decided.encode(), ds.parse_columns(""), "pack")
            await ds.apply(db, await ds.plan(db, rows, PACKS, decided.encode()), **WHO)
        async with sessions() as db, db.begin():
            found = await dr.resolve(db, "45", "Genel Dahiliye", PACKS)
            assert (found.pack, found.via) == ("kardiyoloji", "route")
            found = await dr.resolve(db, None, "Genel Dahiliye", PACKS)  # the name alias is the list's now
            assert (found.pack, found.via) == ("kardiyoloji", "alias")
            aliases = {a.match_key: a for a in (await db.execute(select(DepartmentRouteAlias))).scalars()}
            assert (aliases["genel dahiliye"].department, aliases["genel dahiliye"].source) == (
                "kardiyoloji",
                "admin",
            )
            assert (aliases["kalp hastaliklari"].department, aliases["kalp hastaliklari"].source) == (
                "kardiyoloji",
                "admin",
            )  # the list's alias replaced the automatic one
            states = {
                r.match_key: r.state for r in (await db.execute(select(DepartmentDiscovered))).scalars()
            }
            assert states == {"45": "routed", "kalp hastaliklari": "routed"}
            assert [d["match_key"] for d in await dd.listing(db, PACKS) if d["state"] == "auto"] == []
            # Seen after the import, by its code or only by its id: routed by the list, no automatic alias.
            assert await dd.record(db, [("46", "Çocuk Örnek Bölümü")], PACKS) == []
            assert await dd.record(db, [(None, "Örnek Merkez", "7140")], PACKS) == []
            states = {
                r.match_key: r.state for r in (await db.execute(select(DepartmentDiscovered))).scalars()
            }
            assert (states["46"], states["ornek merkez"]) == ("routed", "routed")
            auto = (
                (await db.execute(select(DepartmentRouteAlias).where(DepartmentRouteAlias.source == "auto")))
                .scalars()
                .all()
            )
            assert auto == []
    finally:
        await engine.dispose()
