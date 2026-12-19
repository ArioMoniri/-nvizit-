"""The ICD tables activated in the admin panel reach the lane with no restart: fetched from services/api,
checked file by file, and never used when a check fails. The tables here are made up for the test."""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import httpx
import respx
from onvizit_inference.config import Settings
from onvizit_inference.icd_sync import IcdSync
from onvizit_inference.lanes.icd import IcdRuntime
from onvizit_protocols import icd_import, icd_tables

from tests.conftest import API, OUTBOUND_TOKEN

BASE = f"{API}/internal/icd"
WHO = "http://id.who.int/icd/release/11/mms/"


def built(out: Path, extra: str = "") -> dict[str, bytes]:
    rows = [
        ["MD30", "Uydurma göğüs ağrısı", "Made-up chest pain", "", "21", WHO + "1"],
        ["MB48.0", "Uydurma baş dönmesi" + extra, "Made-up vertigo", "", "21", WHO + "3"],
    ]
    statement = icd_import.Statement("made up", "for a test", "none needed: made up", "publisher")
    icd_import.compose(out, icd11=icd_import.Part("icd11", rows, statement, "Deneme 11"))
    return {p.name: p.read_bytes() for p in out.iterdir()}


def serve(router: respx.MockRouter, version: str | None, held: dict[str, bytes], **change: Any) -> None:
    """``change`` overrides fields of the answer (a wrong hash, another file list)."""
    listed = [
        {"name": name, "sha256": hashlib.sha256(data).hexdigest(), "bytes": len(data)}
        for name, data in held.items()
    ]
    digest = hashlib.sha256(held["MANIFEST.json"]).hexdigest() if held else None
    body = {"version_id": version, "manifest_sha256": digest, "files": listed, **change}
    router.get(f"{BASE}/active").mock(return_value=httpx.Response(200, json=body))
    for name, data in held.items():
        router.get(f"{BASE}/files/{version}/{name}").mock(return_value=httpx.Response(200, content=data))


def sync(client: httpx.AsyncClient, tmp_path: Path) -> tuple[IcdSync, IcdRuntime]:
    runtime = IcdRuntime("")
    settings = Settings(
        api_base_url=API,
        internal_token=OUTBOUND_TOKEN,
        deployment="onprem",
        icd_cache_dir=str(tmp_path / "cache"),
    )
    return IcdSync(settings, client, runtime), runtime


async def test_the_active_version_is_fetched_checked_and_used(tmp_path):
    files = built(tmp_path / "v1")
    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        serve(router, "v1", files)
        puller, runtime = sync(client, tmp_path)
        assert runtime.status()["tables"] == "missing"
        assert await puller.pull() is True
        status = runtime.status()
        assert (status["tables"], status["version"], status["rows"]) == ("ready", "v1", {"icd11": 2})
        assert status["manifest_sha256"] == hashlib.sha256(files["MANIFEST.json"]).hexdigest()
        assert router.calls[0].request.headers["authorization"] == f"Bearer {OUTBOUND_TOKEN}"
        calls = len(router.calls)
        assert await puller.pull() is True  # nothing new: one question, no download
        assert len(router.calls) == calls + 1

        # Another version is activated in the panel: fetched and used; the old directory goes.
        serve(router, "v2", built(tmp_path / "v2", " (yeni)"))
        assert await puller.pull() is True
        assert runtime.status()["version"] == "v2"
        assert runtime.tables()[0].lookup("icd11", "MB48.0").title_tr.endswith("(yeni)")
        assert [p.name[:3] for p in (tmp_path / "cache").iterdir()] == ["v2-"]

        # Nothing active any more (no list installed): the lane has no tables.
        serve(router, None, {})
        assert await puller.pull() is True and runtime.status()["tables"] == "missing"


async def test_a_download_that_fails_a_check_is_thrown_away_and_the_tables_in_use_stay(tmp_path):
    files = built(tmp_path / "v1")
    async with httpx.AsyncClient() as client, respx.mock(assert_all_called=False) as router:
        serve(router, "v1", files)
        puller, runtime = sync(client, tmp_path)
        assert await puller.pull() is True
        good = built(tmp_path / "v2", " (yeni)")

        def refused(**problem: Any) -> None:
            router.reset()
            router.clear()
            tampered = dict(good)
            listed_as = problem.pop("served", None)
            serve(router, problem.pop("version", "v2"), tampered, **problem)
            if listed_as:
                name, data = listed_as
                router.get(f"{BASE}/files/v2/{name}").mock(return_value=httpx.Response(200, content=data))

        cases: list[dict[str, Any]] = [
            {"served": ("icd11.tsv", good["icd11.tsv"] + b"MD99\tx\ty\t\t1\t21\t0\n")},  # another file
            {"manifest_sha256": "0" * 64},  # not the manifest that was announced
            {"version": "../v2"},  # a name that is no version
            {"files": [{"name": "../../x", "sha256": "0" * 64, "bytes": 1}]},  # a name that is no file
            {"files": []},
        ]
        for problem in cases:
            refused(**problem)
            assert await puller.pull() is False, problem
            assert runtime.status()["version"] == "v1" and runtime.status()["tables"] == "ready"
        assert sorted(p.name[:3] for p in (tmp_path / "cache").iterdir()) == ["v1-"]
        assert not list(tmp_path.glob("x")) and not list((tmp_path / "cache").glob(".fetch-*"))

        router.reset()
        router.clear()
        router.get(f"{BASE}/active").mock(side_effect=httpx.ConnectError("down"))
        assert await puller.pull() is False and runtime.status()["version"] == "v1"


def test_the_fetched_files_load_as_the_tables_the_panel_built(tmp_path):
    files = built(tmp_path / "v1")
    loaded = icd_tables.load(tmp_path / "v1")
    assert loaded.digest == hashlib.sha256(files["MANIFEST.json"]).hexdigest()
    assert loaded.synthetic is False and loaded.lookup("icd11", "MD30").uri == WHO + "1"
