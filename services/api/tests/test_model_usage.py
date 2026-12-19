"""Model usage rows (one per model call, from the inference model pool): numbers and closed-set words."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from typing import Any

import asyncpg
import pytest
from alembic import command

from tests.conftest import INFERENCE, INTERNAL
from tests.test_migrations import _column_names, alembic_config

NEW_COLUMNS = {"purpose", "queue_ms", "tokens_in", "tokens_out"}
# Synthetic canaries: a TC-shaped number from the reserved test range and a name-like token.
CANARY_NUMBER = "10000000146"
CANARY_WORD = "zzcanaryname"


def row(**over: Any) -> dict[str, Any]:
    base = {
        "line": "model",
        "purpose": "note",
        "outcome": "ok",
        "latency_ms": 840,
        "queue_ms": 12,
        "tokens_in": 310,
        "tokens_out": 95,
        "at": datetime.now(UTC).isoformat(),
    }
    return {k: v for k, v in {**base, **over}.items() if v is not ...}


async def _rows(dsn: str) -> list[asyncpg.Record]:
    conn = await asyncpg.connect(dsn)
    try:
        return await conn.fetch("SELECT * FROM usage_event ORDER BY id")
    finally:
        await conn.close()


async def test_model_usage_rows_are_stored_with_queue_time_and_tokens(client, raw_dsn):
    events = [
        row(),
        row(
            purpose="icd",
            outcome="queue_timeout",
            latency_ms=None,
            queue_ms=30000,
            tokens_in=None,
            tokens_out=None,
        ),
        row(
            purpose="extraction",
            outcome="breaker_open",
            latency_ms=None,
            queue_ms=0,
            tokens_in=None,
            tokens_out=None,
        ),
        {"line": "tts", "outcome": "ok", "latency_ms": 900, "characters": 42, "at": row()["at"]},
    ]
    r = await client.post("/internal/usage", json={"events": events}, headers=INFERENCE)
    assert r.status_code == 201 and r.json() == {"recorded": 4}
    stored = await _rows(raw_dsn)
    assert [(s["line"], s["purpose"], s["outcome"]) for s in stored] == [
        ("model", "note", "ok"),
        ("model", "icd", "queue_timeout"),
        ("model", "extraction", "breaker_open"),
        ("tts", None, "ok"),
    ]
    first = stored[0]
    assert (first["latency_ms"], first["queue_ms"], first["tokens_in"], first["tokens_out"]) == (
        840,
        12,
        310,
        95,
    )
    assert stored[1]["latency_ms"] is None and stored[1]["tokens_in"] is None
    assert stored[3]["characters"] == 42 and stored[3]["queue_ms"] is None


async def test_model_rows_do_not_change_the_panel_lines(client):
    """MEDLOG already counts the lanes; a model usage row must not be counted as a second call."""
    line = {
        "lane": "extraction",
        "provider": "openai_compatible",
        "endpoint_host": "llm.test.invalid",
        "model": "m",
        "timeout_ms": 20000,
        "enabled": True,
    }
    await client.post("/internal/models/lines", json={"lines": [line]}, headers=INFERENCE)
    await client.post("/internal/usage", json={"events": [row(purpose="extraction")] * 3}, headers=INFERENCE)
    data = (await client.get("/internal/ops/model-lines", headers=INTERNAL)).json()["data"]
    lines = {x["lane"]: x for x in data["lines"]}
    assert set(lines) == {"extraction"}
    assert lines["extraction"]["usage"]["7d"]["calls"] == 0


@pytest.mark.parametrize(
    "bad",
    [
        row(purpose=CANARY_WORD),  # not in the closed set of jobs
        row(purpose=CANARY_NUMBER),
        row(outcome=CANARY_WORD),  # not in the closed set of outcome codes
        row(outcome="http_429"),  # the pool reports classes (http_4xx), never an exact status
        row(purpose=...),  # a model row names its job
        row(characters=5),  # characters belong to text-to-speech
        row(queue_ms=-1),
        row(tokens_in=-1),
        row(tokens_out="many"),
        row(text="x"),  # no free field
        row(prompt=f"{CANARY_WORD} {CANARY_NUMBER}"),
        {"line": "tts", "purpose": "note", "outcome": "ok", "at": row()["at"]},
        {"line": "tts", "outcome": "ok", "tokens_in": 3, "at": row()["at"]},
        row(line="extraction"),
    ],
)
async def test_anything_outside_the_closed_shape_is_refused(client, raw_dsn, bad):
    r = await client.post("/internal/usage", json={"events": [bad]}, headers=INFERENCE)
    assert r.status_code == 422
    assert CANARY_WORD not in r.text and CANARY_NUMBER not in r.text
    assert await _rows(raw_dsn) == []


def test_usage_event_columns_round_trip(db_url, raw_dsn):
    assert NEW_COLUMNS <= asyncio.run(_column_names(raw_dsn, "usage_event"))
    cfg = alembic_config(db_url)
    command.downgrade(cfg, "0007")
    assert not NEW_COLUMNS & asyncio.run(_column_names(raw_dsn, "usage_event"))
    command.upgrade(cfg, "head")
    command.upgrade(cfg, "head")  # running it again changes nothing
    assert NEW_COLUMNS <= asyncio.run(_column_names(raw_dsn, "usage_event"))


def test_the_closed_sets_match_the_inference_service():
    """Both services hold the sets; a name only one side knows would make every usage batch fail."""
    from typing import get_args

    from onvizit_api.schemas import MODEL_OUTCOMES, ModelJob

    base = pytest.importorskip("onvizit_inference.model.base")
    assert set(get_args(ModelJob)) == set(base.JOBS)
    assert set(base.OUTCOMES) == MODEL_OUTCOMES
