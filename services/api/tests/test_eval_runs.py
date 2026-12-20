"""RB-40: ``onvizitctl eval`` stores its runs through the admin tool; the admin panel reads the latest run of
each lane. Names and numbers only: free text is refused, so no dataset text or model name is stored."""

from __future__ import annotations

import asyncio
import copy
import io
import json
from contextlib import aclosing
from typing import Any

import pytest

from onvizit_api import eval_runs
from onvizit_api.cli import admin_main
from tests.test_admin_accounts import _operator
from tests.test_local_auth import _onprem_app, _rows

pytestmark = pytest.mark.integration
PATH = "/admin/v1/eval-runs"


def _doc(passed: bool = True, value: float = 0.81) -> dict[str, Any]:
    return {
        "schema": eval_runs.SCHEMA,
        "runs": [
            {
                "lane": "extraction",
                "passed": passed,
                "metrics": [
                    {"metric": "item_f1", "value": value, "op": "min", "bound": 0.75, "passed": passed},
                    {"metric": "trap_hits", "value": 0, "op": "max", "bound": 0, "passed": True},
                ],
                "telemetry": {
                    "cases": 80,
                    "errors": 0,
                    "latency_p95_ms": 900.5,
                    "duration_ms": 41000,
                    "endpoint_host": "10.0.0.5",
                },
            }
        ],
    }


def _record(url: str, doc: Any, monkeypatch: pytest.MonkeyPatch) -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(doc)))
    return admin_main(["eval", "record", "--database-url", url])


@pytest.mark.parametrize(
    "change",
    [
        lambda d: d.update(schema="other"),
        lambda d: d["runs"][0].update(lane="ranker"),
        lambda d: d["runs"][0]["metrics"][0].update(metric="Bu ciddi mi?"),
        lambda d: d["runs"][0]["metrics"][0].update(value="Halsizlik"),
    ],
)
def test_anything_but_names_and_numbers_is_refused(change):
    doc = _doc()
    change(doc)
    with pytest.raises(ValueError):
        eval_runs.clean(doc)


def test_free_text_in_the_telemetry_is_dropped():
    doc = _doc()
    doc["runs"][0]["telemetry"] |= {"model": "a-model-name", "endpoint_host": "not a host!"}
    (run,) = eval_runs.clean(doc)
    assert "model" not in run["telemetry"] and "endpoint_host" not in run["telemetry"]


async def test_the_panel_reads_the_latest_run_of_each_lane(app_factory, raw_dsn, monkeypatch):
    app, clock = _onprem_app(app_factory)
    url = app.state.services.settings.database_url
    c, h, _ = await _operator(app, clock)
    async with aclosing(c):
        empty = (await c.get(PATH)).json()
        assert empty == {"lanes": list(eval_runs.LANES), "runs": []}
        assert await asyncio.to_thread(_record, url, _doc(False, 0.5), monkeypatch) == 0
        assert await asyncio.to_thread(_record, url, _doc(True, 0.81), monkeypatch) == 0
        bad = copy.deepcopy(_doc())
        bad["runs"][0]["lane"] = "nope"
        assert await asyncio.to_thread(_record, url, bad, monkeypatch) == 2
        r = await c.get(PATH)
        assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
        (run,) = r.json()["runs"]
        assert run["lane"] == "extraction" and run["passed"] is True
        assert run["metrics"][0] == {
            "metric": "item_f1",
            "value": 0.81,
            "op": "min",
            "bound": 0.75,
            "passed": True,
        }
        assert run["telemetry"]["cases"] == 80 and run["telemetry"]["endpoint_host"] == "10.0.0.5"
    assert len(await _rows(raw_dsn, "SELECT id FROM eval_run")) == 2
