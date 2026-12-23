"""Site walkthrough 2026-12-22 (kit gf29989b003), item 2: the extraction lane over a vLLM-style server, as on
the pod, for a cardiology complaint of the walkthrough's pattern (made-up wording, no patient's): two weeks,
pressure in the chest on the stairs, gone after a rest. The model's answer is shaped as the pod's model
answers (one JSON object, every fact with a quote).

The lane's own guards drop two weeks said as minutes for one episode's length (a number its quote does not
say) and keep the five minutes said. It also keeps the free text the model put in the RED core's closing
item ("Hastanın eklediği"), which fits the item's kind and which no story may tell. That fact reaches the
api, whose engine refused the whole event for it, at the time and again at the late read.
``services/api/tests/test_site_late_facts.py`` replays these lane facts through the booth and checks that
the engine refuses that fact alone.
"""

from __future__ import annotations

import json
import uuid
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
from onvizit_inference.app import create_app
from onvizit_inference.config import Settings
from onvizit_inference.runtime_settings import apply_settings

from tests.conftest import TOKEN
from tests.fakes.chat_server import VllmLikeServer

api_inference = pytest.importorskip("onvizit_api.inference")
engine_adapter = pytest.importorskip("onvizit_api.engine_adapter")

REPO = Path(__file__).resolve().parents[3]
TEXT = (
    "iki haftadır merdiven çıkınca göğsüme bir ağırlık çöküyor, beş dakika kadar sürüyor, "
    "biraz durup dinlenince geçiyor"
)
#: The model's answer: ``(item_id, value, quote)``.
ANSWER = [
    (
        "chief_complaint",
        "merdiven çıkınca göğse ağırlık çökmesi",
        "merdiven çıkınca göğsüme bir ağırlık çöküyor",
    ),
    ("onset", "weeks", "iki haftadır"),
    ("cp_trigger", "exertion", "merdiven çıkınca"),
    ("cp_relief_rest", "yes", "durup dinlenince geçiyor"),
    ("cp_duration", 20160, "iki haftadır"),  # two weeks as minutes: its quote says no such number
    ("cp_duration", 5, "beş dakika kadar sürüyor"),
    ("red_core_anything_else", "biraz durup dinlenince geçiyor", "biraz durup dinlenince geçiyor"),
]
#: The items the lane hands the api (the api test replays these facts).
KEPT = ["chief_complaint", "onset", "cp_trigger", "cp_relief_rest", "cp_duration", "red_core_anything_else"]


def _answer(body: dict[str, Any]) -> Any:
    schema = body["response_format"]["json_schema"]["schema"]
    allowed = set(schema["properties"]["facts"]["items"]["properties"]["item_id"]["enum"])
    facts = [{"item_id": i, "value": v, "quote": q} for i, v, q in ANSWER if i in allowed]
    return {"facts": facts, "yellow_review_candidates": []}


@pytest.fixture
def extract(settings: Settings):
    model = VllmLikeServer(_answer, latency_s=0.0).start()
    s = replace(
        settings,
        deployment="onprem",
        llm_base_url=model.base_url,
        llm_model=model.model,
        llm_provider="openai_compatible",
    )
    app = create_app(s, run_gpu_loop=False)
    svc = app.state.services
    apply_settings({"model.json_mode": "json_schema"}, gateway=svc.deps.llm, relay=svc.relay, live=svc.live)
    http = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://inference")
    client = api_inference.InferenceClient("http://inference", TOKEN, http)
    yield client
    model.stop()


async def test_the_lane_hands_on_facts_the_engine_must_refuse_one_by_one(extract) -> None:
    from onvizit_protocols import PackRegistry

    registry = PackRegistry.load(REPO / "content" / "packs")
    specs = [c for c in engine_adapter.catalogue(registry, "kardiyoloji", []) if not c.get("derived_from")]
    res = await extract.extract(uuid.uuid4(), TEXT, "kardiyoloji", specs, [])
    assert res.ok, res.outcome
    facts = res.body["facts"]
    assert [f["item_id"] for f in facts] == KEPT, json.dumps(facts, ensure_ascii=False)
    told = {f["item_id"]: f["value"] for f in facts}
    assert (told["onset"], told["cp_trigger"], told["cp_relief_rest"], told["cp_duration"]) == (
        "weeks",
        "exertion",
        "yes",
        5,
    )
    assert told["red_core_anything_else"] == "biraz durup dinlenince geçiyor"
