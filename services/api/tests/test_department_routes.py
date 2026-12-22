"""Department routing from the appointment service (the "Bölüm formları" routing): Turkish-aware folding,
unit words left out, numeric codes, the admin aliases (panel and admin tool), and the unmapped codes of
the last 7 days that reached the general pack."""

from __future__ import annotations

import asyncio
import datetime as dt
import io

import pytest
from onvizit_obs import SafeError

from onvizit_api import department_routes as dr
from onvizit_api.canonical import utcnow
from onvizit_api.cli import admin_main
from onvizit_api.db import make_engine, make_sessionmaker
from onvizit_api.models import DepartmentFormRoute
from tests.test_icd_admin import _operator
from tests.test_local_auth import _onprem_app, _rows

PACKS = {
    "kardiyoloji": "Kardiyoloji",
    "genel_cerrahi": "Genel Cerrahi",
    "dahiliye": "Dahiliye",
    "genel": "Genel",
}


@pytest.mark.parametrize(
    ("text", "key"),
    [
        ("KARDİYOLOJİ", "kardiyoloji"),
        ("kardiyoloji", "kardiyoloji"),
        ("Kardiyoloji Polikliniği", "kardiyoloji"),
        ("KARDİYOLOJİ POLİKLİNİĞİ", "kardiyoloji"),
        ("Genel Cerrahi Kliniği", "genel cerrahi"),
        ("Dahiliye Bölümü", "dahiliye"),
        ("İç Hastalıkları Anabilim Dalı", "ic hastaliklari"),
        ("IĞDIR", "igdir"),
        ("0012", "12"),
        ("12", "12"),
        ("  ", ""),
    ],
)
def test_the_match_key_folds_turkish_case_unit_words_and_leading_zeros(text: str, key: str) -> None:
    assert dr.match_key(text) == key


@pytest.fixture
def pod(app_factory):
    return _onprem_app(app_factory)


async def _session(db_url: str):
    engine = make_engine(db_url, "null")
    return engine, make_sessionmaker(engine)


@pytest.mark.integration
async def test_resolution_order_and_the_unmapped_list(db_url) -> None:
    engine, sessions = await _session(db_url)
    try:
        async with sessions() as db, db.begin():
            # Packs by code or Turkish name, in the service's spelling.
            assert (await dr.resolve(db, "", "KARDİYOLOJİ POLİKLİNİĞİ", PACKS)).pack == "kardiyoloji"
            assert (await dr.resolve(db, "GENEL CERRAHİ", None, PACKS)).via == "pack"
            # An unknown numeric code with a known name: the name still matches (no early fallback).
            found = await dr.resolve(db, "0731", "Dahiliye Kliniği", PACKS)
            assert (found.pack, found.matched) == ("dahiliye", True)
            # A panel route of the service code wins, also when the code comes with leading zeros.
            route = {"service_name": "KARDİYOLOJİ", "department": "kardiyoloji", "updated_by": "t"}
            db.add(DepartmentFormRoute(service_code="12", updated_at=utcnow(), **route))
            await db.flush()
            assert (await dr.resolve(db, "12", "x", PACKS)).via == "route"
            assert (await dr.resolve(db, "0012", "x", PACKS)).via == "route_folded"
            # An admin alias of a name or a code.
            await dr.set_alias(
                db, "Kalp Damar Polikliniği", "kardiyoloji", PACKS, actor_sub="t", actor_realm="ops"
            )
            assert (await dr.resolve(db, "99", "KALP DAMAR", PACKS)).via == "alias"
            with pytest.raises(SafeError) as refused:
                await dr.set_alias(db, "x", "yok_boyle", PACKS, actor_sub="t", actor_realm="ops")
            assert refused.value.code == "invalid_field"
            # Nothing matches: the general pack, not matched; counted per day.
            miss = await dr.resolve(db, "777", "Uyku Laboratuvarı", PACKS)
            assert (miss.pack, miss.matched, miss.via) == ("genel", False, "fallback")
            today = utcnow().date()
            for _ in range(3):
                await dr.record_miss(db, "777", "Uyku Laboratuvarı")
            await dr.record_miss(db, "0777", "Uyku Laboratuvarı", on=today - dt.timedelta(days=2))
            await dr.record_miss(db, "555", "Eski", on=today - dt.timedelta(days=8))  # outside the window
            await dr.record_miss(db, "", "Göz")
            listed = await dr.unmapped(db)
            assert [(m["code"], m["count"]) for m in listed] == [("777", 4), ("", 1)]
            assert listed[1]["name"] == "Göz"
            # Mapping it clears its counts.
            await dr.set_alias(db, "777", "dahiliye", PACKS, actor_sub="t", actor_realm="ops")
            assert [m["name"] for m in await dr.unmapped(db)] == ["Göz"]
            assert (await dr.resolve(db, "777", "", PACKS)).pack == "dahiliye"
            assert await dr.remove_alias(db, "777", actor_sub="t", actor_realm="ops")
            assert not await dr.remove_alias(db, "777", actor_sub="t", actor_realm="ops")
    finally:
        await engine.dispose()


@pytest.mark.integration
async def test_the_panel_lists_and_edits_aliases_and_shows_unmapped_codes(pod, raw_dsn) -> None:
    app, _clock = pod
    async with app.state.services.sessionmaker() as db, db.begin():
        await dr.record_miss(db, "4401", "Nükleer Tıp Polikliniği")
    c, h = await _operator(pod)
    page = (await c.get("/admin/v1/forms")).json()
    assert page["aliases"] == []
    assert [(m["code"], m["count"]) for m in page["unmapped"]] == [("4401", 1)]
    packs = [p["code"] for p in page["packs"]]
    target = packs[0]
    r = await c.put("/admin/v1/forms/aliases", json={"label": "4401", "department": target}, headers=h)
    assert r.status_code == 200, r.text
    assert (
        await c.put("/admin/v1/forms/aliases", json={"label": "x", "department": "yok"}, headers=h)
    ).status_code == 422
    page = (await c.get("/admin/v1/forms")).json()
    assert [(a["label"], a["department"]) for a in page["aliases"]] == [("4401", target)]
    assert page["unmapped"] == []
    assert (
        await c.post("/admin/v1/forms/aliases/remove", json={"label": "4401"}, headers=h)
    ).status_code == 200
    assert (
        await c.post("/admin/v1/forms/aliases/remove", json={"label": "4401"}, headers=h)
    ).status_code == 404
    await c.aclose()
    audit = await _rows(raw_dsn, "SELECT action FROM audit_log WHERE action LIKE 'forms.alias%'")
    assert [a["action"] for a in audit] == ["forms.alias_set", "forms.alias_removed"]


@pytest.mark.integration
def test_the_admin_tool_sets_lists_and_removes_routes(db_url, capsys, monkeypatch) -> None:
    from onvizit_api import cli

    monkeypatch.setattr(cli, "_pack_names", lambda: PACKS)
    monkeypatch.setattr("sys.stdin", io.StringIO(""))

    def run(*argv: str) -> int:
        return admin_main(["department-route", *argv, "--database-url", db_url])

    async def miss() -> None:
        engine, sessions = await _session(db_url)
        async with sessions() as db, db.begin():
            await dr.record_miss(db, "88", "KBB Polikliniği")
        await engine.dispose()

    asyncio.run(miss())
    assert run("list") == 0
    out = capsys.readouterr().out
    assert "unmapped in the last 7 days" in out and "88" in out and "1x" in out
    assert run("set", "--match", "KBB POLİKLİNİĞİ", "--pack", "dahiliye") == 0
    assert "-> dahiliye (match key 'kbb')" in capsys.readouterr().out
    assert run("set", "--match", "x", "--pack", "yok_boyle") == 2
    assert "invalid_field (department)" in capsys.readouterr().err
    assert run("list") == 0
    out = capsys.readouterr().out
    assert "KBB POLİKLİNİĞİ" in out and "-> dahiliye" in out
    assert run("remove", "--match", "kbb") == 0 and run("remove", "--match", "kbb") == 2
