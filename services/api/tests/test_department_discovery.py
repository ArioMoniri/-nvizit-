"""Department discovery from the live appointment service: no list from the hospital IT.

A lookup's appointments record each department (code and name only), a suggestion by Turkish name
against the 26 question packs, an exact or alias suggestion applied as an automatic alias (audited,
reversible), and the panel's *Yeni görülen bölümler* with a one-click map.
"""

from __future__ import annotations

import dataclasses
from pathlib import Path

import pytest
from onvizit_protocols.registry import PackRegistry

from onvizit_api import department_discovery as dd
from onvizit_api import department_routes as dr
from onvizit_api.db import make_engine, make_sessionmaker
from tests.test_booth_lookup import Booth, booth_factory  # noqa: F401 - the fixture
from tests.test_icd_admin import _operator
from tests.test_local_auth import _onprem_app, _rows

PACKS_DIR = Path(__file__).resolve().parents[3] / "content" / "packs"
PACKS = {d.code: d.name_tr for d in PackRegistry.load(PACKS_DIR).departments()}


def test_the_26_department_packs_are_loaded() -> None:
    assert len(PACKS) == 26 and PACKS["dahiliye"] == "Dahiliye (İç Hastalıkları)"


@pytest.mark.parametrize(
    ("code", "name", "pack", "kind"),
    [
        (
            "0101",
            "İÇ HASTALIKLARI POLİKLİNİĞİ",
            "dahiliye",
            "exact",
        ),  # a part of "Dahiliye (İç Hastalıkları)"
        ("", "Dahiliye Kliniği", "dahiliye", "exact"),
        ("31", "Göğüs Hastalıkları", "gogus_hastaliklari", "exact"),
        ("", "GÖĞÜS HASTALIKLARI VE TÜBERKÜLOZ", "gogus_hastaliklari", "alias"),
        ("44", "Cildiye", "dermatoloji", "alias"),
        ("", "KBB Polikliniği", "kulak_burun_bogaz", "alias"),
        ("", "Ağız ve Diş Sağlığı", "dis_hekimligi", "exact"),
        ("", "Çocuk Sağlığı ve Hastalıkları", "pediatri", "exact"),
        ("", "Ruh Sağlığı ve Hastalıkları", "psikiyatri", "alias"),
        ("KARD", "Çocuk Kardiyolojisi", None, "none"),  # no word of a pack name, so nothing
        ("", "Girişimsel Radyoloji Nöroloji", "noroloji", "partial"),
        ("", "Çocuk Cerrahisi", None, "none"),  # "Çocuk" alone is too general
        ("777", "Uyku Laboratuvarı", None, "none"),
        ("12", "", None, "none"),  # a numeric code says nothing
    ],
)
def test_suggestion_by_folded_turkish_name(code: str, name: str, pack: str | None, kind: str) -> None:
    assert dd.suggest(code, name, PACKS) == (pack, kind)


async def _sessions(db_url: str):
    engine = make_engine(db_url, "null")
    return engine, make_sessionmaker(engine)


@pytest.mark.integration
async def test_record_counts_suggests_auto_applies_and_reverts(db_url, raw_dsn) -> None:
    engine, sessions = await _sessions(db_url)
    try:
        async with sessions() as db, db.begin():
            seen = [("0101", "İç Hastalıkları Polikliniği"), ("0101", "İç Hastalıkları Polikliniği"),
                    ("kardiyoloji", "Kardiyoloji"), ("777", "Uyku Laboratuvarı"),
                    ("88", "Girişimsel Nöroloji"), (None, None)]  # fmt: skip
            applied = await dd.record(db, seen, PACKS)
            assert applied == ["101"]  # once per lookup, even when two appointments name it
            assert (await dr.resolve(db, "0101", "x", PACKS)).pack == "dahiliye"
            await dd.record(db, [("0101", "İç Hastalıkları Polikliniği")], PACKS)
            listed = {d["match_key"]: d for d in await dd.listing(db, PACKS)}
            auto = listed["101"]
            assert (auto["count"], auto["state"], auto["routed_to"], auto["via"]) == (
                2,
                "auto",
                "dahiliye",
                "alias",
            )
            assert auto["first_seen"] == auto["last_seen"]
            assert (listed["kardiyoloji"]["state"], listed["kardiyoloji"]["routed_to"]) == (
                "routed",
                "kardiyoloji",
            )
            new = listed["777"]
            assert (new["state"], new["routed_to"], new["suggestion"]) == ("new", None, "none")
            partial = listed["88"]
            assert (partial["routed_to"], partial["suggested"], partial["suggestion"]) == (
                None,
                "noroloji",
                "partial",
            )
            # Until a route exists the patient gets the general pack.
            assert (await dr.resolve(db, "88", "Girişimsel Nöroloji", PACKS)).pack == "genel"
            aliases = {a["match_key"]: a for a in await dr.list_aliases(db)}
            assert aliases["101"]["source"] == "auto"

            # The admin takes the automatic route back: general pack, and it is never applied again.
            await dd.revert(db, "101", actor_sub="op", actor_realm="ops")
            assert (await dr.resolve(db, "0101", "İç Hastalıkları Polikliniği", PACKS)).pack == "genel"
            assert await dd.record(db, [("0101", "İç Hastalıkları Polikliniği")], PACKS) == []
            assert {d["match_key"]: d["state"] for d in await dd.listing(db, PACKS)}["101"] == "reverted"

            # One-click map of a new one: an admin alias of its code.
            await dd.map_to(db, "88", "noroloji", PACKS, actor_sub="op", actor_realm="ops")
            assert (await dr.resolve(db, "88", "", PACKS)).pack == "noroloji"
            assert {a["match_key"]: a["source"] for a in await dr.list_aliases(db)} == {"88": "admin"}
    finally:
        await engine.dispose()
    audit = await _rows(
        raw_dsn,
        "SELECT actor_sub, action, details FROM audit_log WHERE action LIKE 'forms.alias%' ORDER BY id",
    )
    assert [(a["actor_sub"], a["action"]) for a in audit] == [
        ("department-discovery", "forms.alias_auto"),
        ("op", "forms.alias_auto_reverted"),
        ("op", "forms.alias_set"),
    ]
    assert '"source": "auto"' in audit[0]["details"] or audit[0]["details"].get("source") == "auto"


@pytest.mark.integration
async def test_the_table_holds_no_patient_data(raw_dsn) -> None:
    columns = await _rows(
        raw_dsn,
        "SELECT column_name FROM information_schema.columns WHERE table_name = 'department_discovered'",
    )
    assert {c["column_name"] for c in columns} == {
        "match_key", "code", "name", "first_seen", "last_seen", "count", "suggested", "suggestion", "state",
    }  # fmt: skip
    kinds = await _rows(
        raw_dsn,
        "SELECT data_type FROM information_schema.columns WHERE table_name = 'department_discovered'"
        " AND column_name IN ('first_seen', 'last_seen')",
    )
    assert {k["data_type"] for k in kinds} == {"date"}, "the day only, never the time of a lookup"


@pytest.mark.integration
async def test_a_lookup_records_its_departments_and_nothing_of_the_patient(booth_factory, raw_dsn) -> None:  # noqa: F811
    booth: Booth = booth_factory()
    booth.service.packs = lambda: PACKS  # the 26 real packs (the app here has a registry double)
    case = booth.case("multiple")
    first, *rest = case.appointments
    renamed = dataclasses.replace(
        first, department_code="0101", department_name="İÇ HASTALIKLARI POLİKLİNİĞİ"
    )
    case = dataclasses.replace(case, appointments=(renamed, *rest))
    booth.stub._cases[case.person.tc] = case  # the service names this department in its answer
    r = await booth.lookup(case.person.tc)
    assert r.status_code == 200, r.text
    rows = await _rows(raw_dsn, "SELECT * FROM department_discovered ORDER BY match_key")
    assert {r["match_key"] for r in rows} >= {"101"}
    text = repr(rows)
    assert case.person.tc not in text and case.person.last_name not in text
    for appointment in case.appointments:
        assert appointment.appointment_id not in text and appointment.doctor_name not in text
    auto = next(r for r in rows if r["match_key"] == "101")
    assert (auto["state"], auto["suggested"], auto["count"]) == ("auto", "dahiliye", 1)


@pytest.fixture
def pod(app_factory):
    return _onprem_app(app_factory)


@pytest.mark.integration
async def test_the_panel_lists_new_departments_maps_and_reverts(pod, raw_dsn) -> None:
    app, _clock = pod
    async with app.state.services.sessionmaker() as db, db.begin():
        seen = [("4401", "Nükleer Tıp Polikliniği"), ("31", "Göğüs Hastalıkları ve Tüberküloz")]
        await dd.record(db, seen, PACKS)
    c, h = await _operator(pod)
    page = (await c.get("/admin/v1/forms")).json()
    found = {d["code"]: d for d in page["discovered"]}
    packs = {p["code"] for p in page["packs"]}
    assert found["4401"]["routed_to"] is None and found["4401"]["state"] == "new"
    if "gogus_hastaliklari" in packs:
        assert found["31"]["state"] == "auto" and found["31"]["routed_to"] == "gogus_hastaliklari"
        r = await c.post("/admin/v1/forms/discovered/revert", json={"match_key": "31"}, headers=h)
        assert r.status_code == 200, r.text
    target = sorted(packs)[0]
    r = await c.post(
        "/admin/v1/forms/discovered/map", json={"match_key": "4401", "department": target}, headers=h
    )
    assert r.status_code == 200, r.text
    assert (
        await c.post(
            "/admin/v1/forms/discovered/map", json={"match_key": "x", "department": target}, headers=h
        )
    ).status_code == 404
    assert (
        await c.post("/admin/v1/forms/discovered/revert", json={"match_key": "4401"}, headers=h)
    ).status_code == 404, "only an automatic route can be reverted"
    page = (await c.get("/admin/v1/forms")).json()
    assert {d["code"]: d["routed_to"] for d in page["discovered"]}["4401"] == target
    assert (
        await c.post("/admin/v1/forms/discovered/map", json={"match_key": "4401", "department": target})
    ).status_code == 403, "the panel's origin and CSRF header are required"
    await c.aclose()


@pytest.mark.integration
def test_the_admin_tool_lists_discovered_departments(db_url, capsys, monkeypatch) -> None:
    import asyncio
    import io

    from onvizit_api import cli

    monkeypatch.setattr(cli, "_pack_names", lambda: PACKS)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))

    def run() -> int:
        return cli.admin_main(["department-route", "discovered", "--database-url", db_url])

    assert run() == 0
    assert "none yet" in capsys.readouterr().out

    async def seen() -> None:
        engine, sessions = await _sessions(db_url)
        async with sessions() as db, db.begin():
            await dd.record(
                db, [("0101", "İç Hastalıkları"), ("777", "Uyku Laboratuvarı"), ("88", "Cildiye")], PACKS
            )
        await engine.dispose()

    asyncio.run(seen())
    assert run() == 0
    out = capsys.readouterr().out
    assert "0101" in out and "-> dahiliye (alias, auto)" in out
    assert "777" in out and "NEW, general pack" in out
    assert "-> dermatoloji (alias, auto)" in out
