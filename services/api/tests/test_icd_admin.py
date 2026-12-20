"""ICD tables in the admin panel (owner decision 65): the three uploads, the versions, activation and
roll-back, what the inference service fetches, and the gate on ``icd.enabled``.

Every list here is made up for the test (invented titles, a handful of codes): no licensed ICD-10 list
and no WHO map is in the repository. Accounts are work aliases; no patient data is involved.
"""

from __future__ import annotations

import asyncio
import hashlib
import io
import json
import logging
import zipfile
from contextlib import aclosing
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import asyncpg
import httpx
import pytest
from alembic import command
from onvizit_protocols import icd_import, icd_tables

from onvizit_api import icd_admin
from onvizit_api.db import alembic_config
from tests.conftest import INFERENCE_TOKEN, WEB_TOKEN, client_for
from tests.test_local_auth import (
    NEW_PASSWORD,
    ORIGIN,
    _code,
    _enrol,
    _login,
    _onprem_app,
    _provision,
    _rows,
    _session,
)

pytestmark = pytest.mark.integration
INFERENCE = {"Authorization": f"Bearer {INFERENCE_TOKEN}"}
URI = "http://id.who.int/icd/release/11/mms/"
NS = 'xmlns:x="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
TABLES = {"icd_table_versions", "icd_table_files", "icd_table_activations"}
STATEMENT = {
    "publisher": "Uydurma Yayıncı",
    "release": "deneme sürümü 2099",
    "licence": "yazılı izin: deneme, 2099-01-01",
    "supplied_by": "hospital_information_systems",
}
LIST11 = [
    ("MD12", "Uydurma öksürük", "Made-up cough", "", "21"),
    ("MD30", "Uydurma göğüs ağrısı", "Made-up chest pain", "", "21"),
    ("MD30.Z", "Uydurma göğüs ağrısı, tanımlanmamış", "Made-up chest pain, unspecified", "MD30", "21"),
    ("FA01", "Uydurma diz", "Made-up knee", "", "15"),
    ("FA01.Z", "Uydurma diz, tanımlanmamış", "Made-up knee, unspecified", "FA01", "15"),
]
ICD10_CSV = (
    "SIRA;ICD KODU;TANI\n"
    "1;R05;Uydurma öksürük\n"
    "2;R07;Uydurma boğaz ve göğüs ağrısı\n"
    "3;r074;Uydurma göğüs ağrısı, tanımlanmamış\n"
    "4;M17;Uydurma diz artrozu\n"
    "5;M17.9;Uydurma diz artrozu, tanımlanmamış\n"
    "6;R00-R09;Uydurma blok başlığı\n"
)
COLUMNS10 = json.dumps({"code": "ICD KODU", "title_tr": "TANI"})
MAP_CSV = "ICD10,ICD11\nR05,MD12\nR07.4,MD30.Z\nM17.9,FA01.Z\nA00,MD12\nR07,ZZZZ\n"
COLUMNS_MAP = json.dumps({"icd10": "ICD10", "icd11": "ICD11"})
WHO_MAP = [
    ["10ClassKind", "icd10Code", "icd10Title", "11ClassKind", "icd11Code"],
    ["block", "R00-R09", "Made-up block", "category", "MD12"],
    ["category", "R05", "Made-up cough", "category", "MD12"],
    ["category", "M17", "Made-up knee", "category", "FA01.Z"],
    ["category", "R07.4", "Made-up cluster", "category", "MD30.Z&XK9K"],
]
WHO_TABULATION = [
    ["Foundation URI", "Linearization URI", "Code", "TitleEN", "Title", "ClassKind", "ChapterNo",
     "Version:2099 Jan 01"],
    ["", "", "", "Made-up chapter", "Uydurma bölüm", "chapter", "21", ""],
    ["", URI + "901", "MD12", "- Made-up cough", "- Uydurma öksürük", "category", "21", ""],
    ["", URI + "902", "MD99", "- Made-up new sign", "- Uydurma yeni bulgu", "category", "21", ""],
    ["", URI + "903", "XK9K", "Right", "Sağ", "category", "X", ""],
]  # fmt: skip


def xlsx(rows: list[list[str]], *, extra: dict[str, bytes] | None = None) -> bytes:
    """A workbook as a publisher writes one: shared strings, a prefixed namespace, one sheet."""
    strings: list[str] = []
    body = []
    for r, row in enumerate(rows, start=1):
        cells = []
        for c, value in enumerate(row):
            if value == "":
                continue
            if value not in strings:
                strings.append(value)
            cells.append(f'<x:c r="{chr(65 + c)}{r}" t="s"><x:v>{strings.index(value)}</x:v></x:c>')
        body.append(f'<x:row r="{r}">{"".join(cells)}</x:row>')
    sheet = f'<?xml version="1.0"?><x:worksheet {NS}><x:sheetData>{"".join(body)}</x:sheetData></x:worksheet>'
    shared = f'<?xml version="1.0"?><x:sst {NS}>' + "".join(
        f"<x:si><x:t>{escape(s)}</x:t></x:si>" for s in strings
    )
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as book:
        book.writestr("xl/sharedStrings.xml", shared + "</x:sst>")
        book.writestr("xl/worksheets/sheet1.xml", sheet)
        for name, data in (extra or {}).items():
            book.writestr(name, data)
    return out.getvalue()


def zipped(name: str, data: bytes) -> bytes:
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr(name, data)
    return out.getvalue()


def codes_dir(root: Path) -> Path:
    """A made-up copy of what ``knowledge/codes`` holds: the ICD-11 list with its record, and a side list."""
    who = root / icd_admin.WHO11_DIR
    who.mkdir(parents=True)
    listed = "".join("\t".join((*row, f"{URI}{n}")) + "\n" for n, row in enumerate(LIST11, start=1))
    text = "\t".join(icd_import.LIST11) + "\n" + listed
    (who / "icd11.list.tsv").write_text(text, encoding="utf-8")
    record = {
        "publisher": "World Health Organization",
        "work": "made-up list for a test",
        "release": "Version:2099 Jan 01",
        "url": "https://icdcdn.who.int/static/releasefiles/2099-01/made-up.zip",
        "source_sha256": "0" * 64,
        "fetched": "2099-01-02",
        "licence": icd_import.LICENCE11,
        "list": {"file": "icd11.list.tsv", "sha256": hashlib.sha256(text.encode()).hexdigest()},
        "counts": {"kept": len(LIST11)},
    }
    (who / "SOURCE.json").write_text(json.dumps(record), encoding="utf-8")
    (who / "NOTICE.md").write_text("made-up notice\n", encoding="utf-8")
    (who / "icd11-license.pdf").write_bytes(b"%PDF made up")
    side = root / icd_admin.SIDE_FILE
    side.parent.mkdir()
    side.write_text("\t".join(icd_import.SIDE_COLUMNS) + "\nM17\tA\t11\t10\n", encoding="utf-8")
    return root


@pytest.fixture
def pod(app_factory, tmp_path):
    icd_admin._builtin.cache_clear()
    return _onprem_app(app_factory, icd_codes_dir=str(codes_dir(tmp_path / "codes")))


class Inference:
    """What the inference service would answer; the tests set it."""

    def __init__(self, app: Any) -> None:
        self.status: dict[str, Any] | None = None
        self.check: dict[str, Any] | None = {"state": "passed", "code": None}
        self.checks = 0
        app.state.services.inference.icd_status = self._status
        app.state.services.inference.icd_self_check = self._check

    async def _status(self) -> dict[str, Any] | None:
        return self.status

    async def _check(self) -> dict[str, Any] | None:
        self.checks += 1
        return self.check


async def _operator(pod) -> tuple[httpx.AsyncClient, dict[str, str]]:
    app, clock = pod
    secret = await _enrol(app, clock)
    c, csrf = await _session(app, clock, secret)
    return c, {"Origin": ORIGIN, "X-CSRF": csrf}


async def _upload(c, h, kind: str, data: bytes, name: str, **fields: str) -> httpx.Response:
    return await c.post(
        f"/admin/v1/icd/{kind}", files={"file": (name, data)}, data={**STATEMENT, **fields}, headers=h
    )


async def _icd10(c, h, **fields: str) -> httpx.Response:
    fields = {"columns": COLUMNS10, "edition": "Deneme 10", **fields}
    return await _upload(c, h, "icd10", ICD10_CSV.encode(), "disa-aktarim.csv", **fields)


async def _map(c, h, **fields: str) -> httpx.Response:
    return await _upload(c, h, "map", MAP_CSV.encode(), "esleme.csv", columns=COLUMNS_MAP, **fields)


def _err(r: httpx.Response) -> tuple[int, str]:
    return r.status_code, r.json()["error"]["code"]


async def _tables(c: httpx.AsyncClient, tmp_path: Path) -> icd_tables.IcdTables:
    """Fetch the active version as the inference service does and load it."""
    active = (await c.get("/internal/icd/active", headers=INFERENCE)).json()
    out = tmp_path / f"fetched-{active['version_id']}"
    out.mkdir()
    for item in active["files"]:
        r = await c.get(f"/internal/icd/files/{active['version_id']}/{item['name']}", headers=INFERENCE)
        assert r.status_code == 200 and hashlib.sha256(r.content).hexdigest() == item["sha256"]
        assert len(r.content) == item["bytes"]
        (out / item["name"]).write_bytes(r.content)
    loaded = icd_tables.load(out)
    assert loaded.digest == active["manifest_sha256"]
    return loaded


# --- a fresh install ----------------------------------------------------------------------------------


async def test_a_fresh_install_runs_on_the_who_icd11_list_alone(pod, tmp_path):
    app, _ = pod
    Inference(app)
    c, _h = await _operator(pod)
    async with aclosing(c):
        r = await c.get("/admin/v1/icd")
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["active"] == "builtin" and r.headers["cache-control"] == "no-store"
        (only,) = body["versions"]
        assert only["id"] == "builtin" and only["builtin"] and only["state"] == "active"
        assert only["synthetic"] is False  # a real table for ICD-11, not test data
        assert only["rows"] == {"icd11": 5} and only["editions"].keys() == {"icd11"}
        assert only["map"] is None and "icd10" not in only["parts"]
        assert only["parts"]["icd11"]["statement"]["publisher"] == "World Health Organization"
        assert "World Health Organization" in body["who"]["citation"]
        assert body["who"]["licence_url"] == "https://icd.who.int/en/docs/icd11-license.pdf"
        assert body["enabled"] is False and body["inference"]["can_enable"] is False
        loaded = await _tables(c, tmp_path)
    assert loaded.systems == ("icd11",) and loaded.synthetic is False
    entry = loaded.lookup("icd11", "MD30.Z")
    assert entry.uri == URI + "3" and entry.parent == "MD30" and entry.is_leaf
    assert not any(e.needs_side for e in loaded.entries("icd11"))


async def test_the_committed_who_list_is_the_built_in_default(app_factory, tmp_path):
    """With no directory configured the checkout's own list is used: 18,375 stem codes, each with a URI."""
    icd_admin._builtin.cache_clear()
    pod = _onprem_app(app_factory)
    c, _h = await _operator(pod)
    async with aclosing(c):
        only = (await c.get("/admin/v1/icd")).json()["versions"][-1]
        assert only["id"] == "builtin" and only["rows"] == {"icd11": 18375} and not only["synthetic"]
        assert "CC BY-ND 3.0 IGO" in only["parts"]["icd11"]["statement"]["licence"]
        loaded = await _tables(c, tmp_path)
    assert all(e.uri.startswith(URI) for e in loaded.entries("icd11"))
    icd_admin._builtin.cache_clear()


async def test_the_page_needs_a_signed_in_admin_and_only_an_operator_changes(pod, raw_dsn):
    app, clock = pod
    async with client_for(app) as c:
        assert (await c.get("/admin/v1/icd")).status_code == 401
        r = await _icd10(c, {"Origin": ORIGIN})
        assert r.status_code == 401
    one_time = await _provision(app, "denetci-a", ("auditor",))
    async with client_for(app) as c:
        r = await _login(c, "denetci-a", one_time)
        h = {"Origin": ORIGIN, "X-CSRF": r.json()["csrf_token"]}
        secret = (await c.post("/admin/v1/auth/first-login/begin", headers=h)).json()["totp_secret"]
        r = await c.post(
            "/admin/v1/auth/first-login/complete",
            json={"new_password": NEW_PASSWORD, "code": _code(secret, clock)},
            headers=h,
        )
        h["X-CSRF"] = r.json()["csrf_token"]
        Inference(app)
        assert (await c.get("/admin/v1/icd")).status_code == 200
        assert _err(await _icd10(c, h)) == (403, "forbidden")
        assert _err(await c.post("/admin/v1/icd/versions/builtin/activate", headers=h)) == (403, "forbidden")
        assert _err(await c.post("/admin/v1/icd/map/fetch", json={}, headers=h)) == (403, "forbidden")
        assert _err(await c.post("/admin/v1/icd/self-check", headers=h)) == (403, "forbidden")
    assert await _rows(raw_dsn, "SELECT 1 FROM icd_table_versions") == []


async def test_a_change_needs_the_panels_origin_and_its_csrf_header(pod):
    c, h = await _operator(pod)
    async with aclosing(c):
        assert _err(await _icd10(c, {"Origin": ORIGIN})) == (403, "csrf_failed")
        assert _err(await _icd10(c, {**h, "Origin": "http://elsewhere.test"})) == (403, "origin_mismatch")


# --- uploads ------------------------------------------------------------------------------------------


async def test_an_icd10_upload_becomes_a_version_that_is_not_active(pod, raw_dsn, tmp_path, caplog):
    app, _ = pod
    Inference(app)
    c, h = await _operator(pod)
    caplog.set_level(logging.DEBUG)
    async with aclosing(c):
        r = await _icd10(c, h)
        assert r.status_code == 201, r.text
        made = r.json()
        assert made["id"] == "v1" and made["state"] == "ready" and made["base"] == "builtin"
        assert made["changed"] == "icd10" and made["synthetic"] is False
        assert made["rows"] == {"icd10": 5, "icd11": 5}
        assert made["editions"] == {"icd10": "Deneme 10", "icd11": "ICD-11 MMS 2026-01 (WHO, Türkçe)"}
        assert made["parts"]["icd10"]["statement"] == STATEMENT
        assert made["parts"]["icd10"]["counts"] == {
            "rows": 6, "not_a_code": 1, "no_title": 0, "repeated": 0, "kept": 5
        }  # fmt: skip
        body = (await c.get("/admin/v1/icd")).json()
        assert body["active"] == "builtin"
        assert [(v["id"], v["state"]) for v in body["versions"]] == [("v1", "ready"), ("builtin", "active")]
        # What the inference service fetches is still the built-in set.
        assert (await _tables(c, tmp_path)).systems == ("icd11",)
        who = (await c.get("/admin/v1/auth/session")).json()["sub"]

    (version,) = await _rows(raw_dsn, "SELECT * FROM icd_table_versions")
    assert version["created_by"] == who and version["manifest_sha256"] == made["manifest_sha256"]
    files = await _rows(raw_dsn, "SELECT name FROM icd_table_files ORDER BY name")
    assert {f["name"] for f in files} >= {"MANIFEST.json", "icd10.tsv", "icd11.tsv", "icd11_uri.tsv"}
    (row,) = await _rows(raw_dsn, "SELECT * FROM audit_log WHERE action = 'icd.import'")
    details = json.loads(row["details"])
    assert row["actor_sub"] == who and row["target_id"] == "v1"
    assert details["changed"] == "icd10" and details["rows"] == {"icd10": 5, "icd11": 5}
    assert details["source"]["statement"]["supplied_by"] == "hospital_information_systems"
    # No title and no file name of the upload reaches a log line or the audit row.
    assert "Uydurma" not in caplog.text and "disa-aktarim" not in caplog.text
    assert "Uydurma diz" not in row["details"]


async def test_a_map_upload_reports_its_coverage_and_side_marks_follow_it(pod, tmp_path):
    app, _ = pod
    Inference(app)
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _icd10(c, h)).status_code == 201
        r = await _map(c, h)
        assert r.status_code == 201, r.text
        made = r.json()
        assert made["id"] == "v2" and made["base"] == "v1" and made["changed"] == "map"
        assert made["map"] == {
            "pairs": 4,
            "links": 3,
            "icd10_codes": 5,
            "icd10_codes_with_a_link": 3,
            "coverage": 0.6,
            "icd10_not_in_list": 1,
            "icd11_not_in_list": 0,
        }
        # Tier A of the side list, under the recorded review, and over the map to ICD-11.
        assert made["needs_side"] == {"icd10": 2, "icd11": 2} and made["synthetic"] is False
        r = await c.post("/admin/v1/icd/versions/v2/activate", headers=h)
        assert r.json() == {"active": "v2", "previous": "builtin", "enabled_switched_off": False}
        loaded = await _tables(c, tmp_path)
    assert loaded.systems == ("icd10", "icd11") and loaded.mapped("R07.4") == ("MD30.Z",)
    assert loaded.lookup("icd10", "M17.9").needs_side and loaded.lookup("icd11", "FA01.Z").needs_side
    assert loaded.lookup("icd10", "R07.4").title == "Uydurma göğüs ağrısı, tanımlanmamış"


async def test_a_map_uploaded_before_the_icd10_list_is_kept_and_applied_later(pod):
    app, _ = pod
    Inference(app)
    c, h = await _operator(pod)
    async with aclosing(c):
        first = (await _map(c, h)).json()
        assert first["map"]["pairs"] == 4 and first["map"]["links"] == 0 and first["rows"] == {"icd11": 5}
        second = (await _icd10(c, h)).json()  # built on the newest version: the one with the map
        assert second["base"] == "v1" and second["map"]["links"] == 3


async def test_the_who_map_is_fetched_with_its_pinned_hash(pod, monkeypatch):
    app, _ = pod
    Inference(app)
    data = zipped("10To11MapToOneCategory.xlsx", xlsx(WHO_MAP))
    seen: list[str] = []

    def fetch(kind: str) -> bytes:
        seen.append(kind)
        return data

    monkeypatch.setattr(icd_import, "fetch", fetch)
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _icd10(c, h)).status_code == 201
        r = await c.post("/admin/v1/icd/map/fetch", json={}, headers=h)
        assert r.status_code == 201, r.text
        made = r.json()
        assert seen == ["map"] and made["changed"] == "map"
        # R05 and M17 are linked; the joined target (two codes) is not one stem code and is left out.
        assert made["map"]["pairs"] == 2 and made["map"]["links"] == 2
        statement = made["parts"]["map"]["statement"]
        assert (
            statement["publisher"] == "World Health Organization" and statement["supplied_by"] == "publisher"
        )
        assert icd_import.WHO_FILES["map"]["sha256"] in statement["licence"]


async def test_a_fetch_that_fails_or_brings_another_file_changes_nothing(pod, monkeypatch, raw_dsn):
    app, _ = pod
    Inference(app)

    def unreachable(kind: str) -> bytes:
        raise icd_import.FetchError("download failed (URLError)")

    def changed(kind: str) -> bytes:
        raise icd_import.SourceError("sha256 is not the reviewed one")

    c, h = await _operator(pod)
    async with aclosing(c):
        monkeypatch.setattr(icd_import, "fetch", unreachable)
        assert _err(await c.post("/admin/v1/icd/map/fetch", json={}, headers=h)) == (502, "icd_fetch_failed")
        monkeypatch.setattr(icd_import, "fetch", changed)
        r = await c.post("/admin/v1/icd/map/fetch", json={}, headers=h)
        assert _err(r) == (422, "icd_source_refused") and "reviewed" in r.json()["error"]["reason"]
    assert await _rows(raw_dsn, "SELECT 1 FROM icd_table_versions") == []


def test_the_pinned_download_refuses_another_sha256(monkeypatch):
    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc: object) -> bool:
            return False

    monkeypatch.setattr(icd_import.urllib.request, "urlopen", lambda *a, **k: Response(b"another file"))
    with pytest.raises(icd_import.SourceError, match="not the reviewed one"):
        icd_import.fetch("map")


async def test_an_icd11_release_replaces_the_list_and_needs_its_uris(pod, tmp_path):
    app, _ = pod
    Inference(app)
    c, h = await _operator(pod)
    async with aclosing(c):
        data = zipped("SimpleTabulation-ICD-11-MMS-tr.xlsx", xlsx(WHO_TABULATION))
        r = await _upload(c, h, "icd11", data, "SimpleTabulation-ICD-11-MMS-tr.zip")
        assert r.status_code == 201, r.text
        made = r.json()
        assert (
            made["rows"] == {"icd11": 2} and made["editions"]["icd11"] == "ICD-11 MMS (Version:2099 Jan 01)"
        )
        assert made["parts"]["icd11"]["counts"]["not_stem"] == 1  # the extension code is no stem code
        await c.post("/admin/v1/icd/versions/v1/activate", headers=h)
        loaded = await _tables(c, tmp_path)
        assert loaded.lookup("icd11", "MD99").uri == URI + "902"
        # A plain list names its columns; a code without the WHO URI is refused (licence, 1.2.3).
        plain = "KOD;AD;ADRES\nMD12;Uydurma öksürük;" + URI + "901\nMD99;Uydurma bulgu;\n"
        columns = json.dumps({"code": "KOD", "title_tr": "AD", "uri": "ADRES"})
        r = await _upload(c, h, "icd11", plain.encode(), "liste.csv", columns=columns, edition="Deneme 11")
        assert _err(r) == (422, "icd_source_refused") and "icd11.csv:3" in r.json()["error"]["reason"]
        r = await _upload(
            c, h, "icd11", plain.replace(";\n", f";{URI}902\n").encode(), "liste.csv",
            columns=columns, edition="Deneme 11",
        )  # fmt: skip
        assert r.status_code == 201 and r.json()["rows"] == {"icd11": 2}


# --- what is refused ----------------------------------------------------------------------------------


async def test_files_that_cannot_be_trusted_are_refused_and_nothing_is_kept(pod, raw_dsn):
    app, _ = pod
    Inference(app)
    c, h = await _operator(pod)
    book = [["ICD KODU", "TANI"], ["R05", "Uydurma öksürük"]]
    bomb = zipped("liste.xlsx", b"\0" * (4 << 20))
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("xl/worksheets/sheet1.xml", '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "b">]><x/>')
    doctype = out.getvalue()
    cases = [
        ("a workbook with macros", xlsx(book, extra={"xl/vbaProject.bin": b"x"}), "liste.xlsx", "macros"),
        ("a document type declaration", doctype, "liste.xlsx", "document type"),
        ("a zip that unpacks too large", bomb, "liste.zip", "larger than"),
        ("not a spreadsheet", b"MZ\x90\x00", "liste.xlsx", "not a readable"),
        ("an executable by name", b"MZ\x90\x00", "liste.exe", "xlsx, csv or tsv"),
        ("a macro workbook by name", xlsx(book), "liste.xlsm", "xlsx, csv or tsv"),
        ("a title that begins like a formula", b"ICD KODU;TANI\nR05;=1+1\n", "l.csv", "formula"),
        ("the same code twice", b"ICD KODU;TANI\nR05;a\nR05;b\n", "l.csv", "icd10.csv:3"),
        ("no code at all", b"ICD KODU;TANI\nx;y\n", "l.csv", "no ICD-10 code"),
        ("a wrong column mapping", b"KOD;AD\nR05;a\n", "l.csv", "no column"),
    ]
    async with aclosing(c):
        for label, data, name, reason in cases:
            r = await _upload(c, h, "icd10", data, name, columns=COLUMNS10, edition="Deneme 10")
            assert _err(r) == (422, "icd_source_refused"), label
            assert reason in r.json()["error"]["reason"], label
        # A source statement is part of every upload, and it names a role, not a person.
        r = await _icd10(c, h, supplied_by="Deneme Kişi")
        assert _err(r) == (422, "icd_source_refused") and "role" in r.json()["error"]["reason"]
        assert _err(await _icd10(c, h, licence=" ")) == (422, "icd_source_refused")
        assert _err(await _icd10(c, h, edition="")) == (422, "icd_source_refused")
        assert _err(await _icd10(c, h, columns='{"kod": "x"}')) == (422, "icd_form_invalid")
        assert _err(await _icd10(c, h, encoding="utf-7")) == (422, "icd_form_invalid")
        assert _err(await _icd10(c, h, base="v99")) == (404, "icd_version_not_found")
        r = await c.post("/admin/v1/icd/icd10", data=STATEMENT, headers=h)
        assert _err(r) == (422, "icd_form_invalid")
    assert await _rows(raw_dsn, "SELECT 1 FROM icd_table_versions") == []
    assert await _rows(raw_dsn, "SELECT 1 FROM icd_table_files") == []


async def test_an_upload_above_the_size_limit_is_refused(app_factory, tmp_path):
    icd_admin._builtin.cache_clear()
    pod = _onprem_app(
        app_factory, icd_codes_dir=str(codes_dir(tmp_path / "codes")), icd_upload_max_bytes=2048
    )
    c, h = await _operator(pod)
    async with aclosing(c):
        big = ICD10_CSV.encode() + b"7;R06;" + b"a" * (2 << 20) + b"\n"
        r = await _upload(c, h, "icd10", big, "l.csv", columns=COLUMNS10, edition="Deneme 10")
        assert _err(r) == (413, "file_too_large")
        # Inside the declared length but above the limit once read.
        padded = ICD10_CSV.encode() + b"\n" * 4096
        r = await _upload(c, h, "icd10", padded, "l.csv", columns=COLUMNS10, edition="Deneme 10")
        assert _err(r) == (413, "file_too_large")


async def test_a_list_above_the_row_limit_is_refused(pod, monkeypatch):
    monkeypatch.setattr(icd_import, "MAX_ROWS", 3)
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await _icd10(c, h)
        assert _err(r) == (422, "icd_source_refused") and "more rows" in r.json()["error"]["reason"]


# --- versions -----------------------------------------------------------------------------------------


async def test_activate_roll_back_and_delete(pod, raw_dsn):
    app, _ = pod
    Inference(app)
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _icd10(c, h)).status_code == 201
        assert (await _map(c, h)).status_code == 201
        assert _err(await c.post("/admin/v1/icd/rollback", headers=h)) == (409, "icd_nothing_to_roll_back")
        assert _err(await c.post("/admin/v1/icd/versions/v9/activate", headers=h)) == (
            404,
            "icd_version_not_found",
        )
        for path in ("../../etc", "builtin%2F..", "v1;drop"):
            r = await c.post(f"/admin/v1/icd/versions/{path}/activate", headers=h)
            assert r.status_code == 404
        assert (await c.post("/admin/v1/icd/versions/v1/activate", headers=h)).json()["active"] == "v1"
        assert (await c.post("/admin/v1/icd/versions/v2/activate", headers=h)).json()["previous"] == "v1"
        # Activating the active one again is no change and no audit row.
        again = await c.post("/admin/v1/icd/versions/v2/activate", headers=h)
        assert again.json() == {"active": "v2", "previous": "v2", "enabled_switched_off": False}
        # The active version and the built-in one stay; any other may go.
        assert _err(await c.delete("/admin/v1/icd/versions/v2", headers=h)) == (409, "icd_version_active")
        assert _err(await c.delete("/admin/v1/icd/versions/builtin", headers=h)) == (
            409,
            "icd_builtin_version",
        )
        r = await c.post("/admin/v1/icd/rollback", headers=h)
        assert r.json() == {"active": "v1", "previous": "v2", "enabled_switched_off": False}
        assert (await c.delete("/admin/v1/icd/versions/v2", headers=h)).status_code == 204
        assert _err(await c.delete("/admin/v1/icd/versions/v2", headers=h)) == (404, "icd_version_not_found")
        # v2 is gone, so the version before v1 is the built-in one.
        assert (await c.post("/admin/v1/icd/rollback", headers=h)).json()["active"] == "builtin"
        body = (await c.get("/admin/v1/icd")).json()
        assert [(v["id"], v["state"]) for v in body["versions"]] == [("v1", "ready"), ("builtin", "active")]
        # A deleted number is not given out again.
        assert (await _map(c, h)).json()["id"] == "v3"

    assert await _rows(raw_dsn, "SELECT 1 FROM icd_table_files WHERE version_seq = 2") == []
    actions = await _rows(
        raw_dsn, "SELECT action, target_id FROM audit_log WHERE action LIKE 'icd.%' ORDER BY id"
    )
    assert [(a["action"], a["target_id"]) for a in actions] == [
        ("icd.import", "v1"),
        ("icd.import", "v2"),
        ("icd.activate", "v1"),
        ("icd.activate", "v2"),
        ("icd.rollback", "v1"),
        ("icd.delete", "v2"),
        ("icd.rollback", "builtin"),
        ("icd.import", "v3"),
    ]
    history = await _rows(raw_dsn, "SELECT version, reason FROM icd_table_activations ORDER BY seq")
    assert [(r["version"], r["reason"]) for r in history] == [
        ("v1", "activate"),
        ("v2", "activate"),
        ("v1", "rollback"),
        ("builtin", "rollback"),
    ]


async def test_no_more_than_the_limit_of_versions_is_kept(pod, monkeypatch):
    app, _ = pod
    Inference(app)
    monkeypatch.setattr(icd_admin, "MAX_VERSIONS", 1)
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _icd10(c, h)).status_code == 201
        assert _err(await _map(c, h)) == (409, "icd_too_many_versions")


# --- the switch ---------------------------------------------------------------------------------------


async def _enable(c, h, value: bool = True) -> httpx.Response:
    version = (await c.get("/admin/v1/icd")).json()["settings_version"]
    return await c.put(
        "/admin/v1/settings/icd.enabled", json={"value": value}, headers={**h, "If-Match": str(version)}
    )


async def test_icd_is_switched_on_only_with_the_active_tables_loaded_and_checked(pod, raw_dsn):
    app, _ = pod
    inference = Inference(app)
    c, h = await _operator(pod)
    async with aclosing(c):
        manifest = (await c.get("/admin/v1/icd")).json()["active_manifest_sha256"]
        assert _err(await _enable(c, h)) == (409, "icd_not_ready")  # the inference service does not answer
        inference.status = {"manifest_sha256": manifest, "can_enable": False}
        assert _err(await _enable(c, h)) == (409, "icd_not_ready")  # no self-check yet
        inference.status = {"manifest_sha256": "f" * 64, "can_enable": True}
        assert _err(await _enable(c, h)) == (409, "icd_not_ready")  # checked, but other tables
        inference.status = {"manifest_sha256": manifest, "can_enable": True}
        body = (await c.get("/admin/v1/icd")).json()
        assert body["inference"] == {
            "reachable": True, "in_sync": True, "can_enable": True, "status": inference.status,
        }  # fmt: skip
        assert (await _enable(c, h)).status_code == 200
        assert (await c.get("/admin/v1/icd")).json()["enabled"] is True
        # Other tables: the self-check has to pass again, so the switch goes off with the activation.
        assert (await _icd10(c, h)).status_code == 201
        r = await c.post("/admin/v1/icd/versions/v1/activate", headers=h)
        assert r.json() == {"active": "v1", "previous": "builtin", "enabled_switched_off": True}
        body = (await c.get("/admin/v1/icd")).json()
        assert body["enabled"] is False and body["inference"]["can_enable"] is False
        assert _err(await _enable(c, h)) == (409, "icd_not_ready")
        # Switching off never needs anything.
        assert (await _enable(c, h, False)).status_code == 200
    changes = await _rows(raw_dsn, "SELECT new_value FROM runtime_settings_history ORDER BY version")
    assert [json.loads(r["new_value"]) for r in changes] == [True, False]


async def test_the_self_check_is_run_from_the_panel_and_recorded(pod, raw_dsn):
    app, _ = pod
    inference = Inference(app)
    c, h = await _operator(pod)
    async with aclosing(c):
        manifest = (await c.get("/admin/v1/icd")).json()["active_manifest_sha256"]
        inference.status = {"manifest_sha256": manifest, "can_enable": True}
        r = await c.post("/admin/v1/icd/self-check", headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["self_check"] == {"state": "passed", "code": None}
        assert r.json()["inference"]["can_enable"] is True and inference.checks == 1
        inference.check = None
        assert _err(await c.post("/admin/v1/icd/self-check", headers=h)) == (502, "inference_unreachable")
    (row,) = await _rows(raw_dsn, "SELECT * FROM audit_log WHERE action = 'icd.self_check'")
    assert row["target_id"] == "builtin" and json.loads(row["details"])["state"] == "passed"


# --- the other readers --------------------------------------------------------------------------------


async def test_the_table_files_are_served_to_the_inference_service_only(pod):
    app, _ = pod
    async with client_for(app) as c:
        assert (await c.get("/internal/icd/active")).status_code == 401
        web = {"Authorization": f"Bearer {WEB_TOKEN}"}
        assert (await c.get("/internal/icd/active", headers=web)).status_code == 403
        assert (await c.get("/internal/icd/files/builtin/MANIFEST.json", headers=web)).status_code == 403
        active = (await c.get("/internal/icd/active", headers=INFERENCE)).json()
        assert active["version_id"] == "builtin" and "MANIFEST.json" in {f["name"] for f in active["files"]}
        for path in ("builtin/none.tsv", "v1/MANIFEST.json", "x/MANIFEST.json", "builtin/..%2F..%2Fetc"):
            assert (await c.get(f"/internal/icd/files/{path}", headers=INFERENCE)).status_code == 404


async def test_without_the_committed_list_there_is_no_table_set_until_one_is_uploaded(app_factory, tmp_path):
    icd_admin._builtin.cache_clear()
    (tmp_path / "empty").mkdir()
    pod = _onprem_app(app_factory, icd_codes_dir=str(tmp_path / "empty"))
    Inference(pod[0])
    c, h = await _operator(pod)
    async with aclosing(c):
        body = (await c.get("/admin/v1/icd")).json()
        assert body["active"] is None and body["versions"] == []
        active = (await c.get("/internal/icd/active", headers=INFERENCE)).json()
        assert active == {"version_id": None, "manifest_sha256": None, "files": []}
        r = await _icd10(c, h)
        assert _err(r) == (422, "icd_source_refused") and "ICD-11 list is needed first" in r.text
        data = zipped("SimpleTabulation-ICD-11-MMS-tr.xlsx", xlsx(WHO_TABULATION))
        r = await _upload(c, h, "icd11", data, "SimpleTabulation-ICD-11-MMS-tr.zip")
        assert r.status_code == 201 and r.json()["base"] is None


async def test_the_cloud_profile_has_no_icd_page(app_factory):
    app = app_factory()
    async with client_for(app) as c:
        assert (await c.get("/admin/v1/icd")).status_code == 404


# --- migration ----------------------------------------------------------------------------------------


def test_0012_round_trip_leaves_the_other_tables_alone(db_url, raw_dsn):
    def tables() -> set[str]:
        rows = asyncio.run(_rows(raw_dsn, "SELECT tablename FROM pg_tables WHERE schemaname='public'"))
        return {r["tablename"] for r in rows}

    cfg = alembic_config(db_url)
    command.downgrade(cfg, "0012_icd_tables")  # this test is about this revision alone
    before = tables()
    assert TABLES <= before
    command.downgrade(cfg, "0011_runtime_settings")
    assert tables() == before - TABLES
    command.upgrade(cfg, "0012_icd_tables")
    assert tables() == before
    command.upgrade(cfg, "head")
    assert TABLES <= tables()


async def test_the_activation_history_is_write_once(pod, raw_dsn):
    app, _ = pod
    Inference(app)
    c, h = await _operator(pod)
    async with aclosing(c):
        assert (await _icd10(c, h)).status_code == 201
        assert (await c.post("/admin/v1/icd/versions/v1/activate", headers=h)).status_code == 200
    conn = await asyncpg.connect(raw_dsn)
    try:
        for sql in (
            "UPDATE icd_table_activations SET version = 'builtin'",
            "DELETE FROM icd_table_activations",
            "TRUNCATE icd_table_activations",
        ):
            with pytest.raises(asyncpg.PostgresError):
                await conn.execute(sql)
    finally:
        await conn.close()
