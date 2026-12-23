"""Extraction fan-out (RB-23): a long catalogue is read in parallel chunks behind the same gates."""

from __future__ import annotations

import asyncio
import json
import os
import time

import httpx
import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.lanes.catalogue import CatalogueItem
from onvizit_inference.lanes.extract import fanout_chunks, merge_chunks

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies, sent_schema

TEXT = "İki gündür göğsümde ağrı var. Babamın nefes darlığı vardı. Ağrıya 7 veririm. Ateşim yok."


def catalogue(n: int = 130) -> list[dict]:
    items = [
        {"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "kind": "yes_no", "red_flag": True},
        {"item_id": "dyspnea", "label_tr": "Nefes darlığı", "kind": "yes_no", "red_flag": True},
        {"item_id": "pain_severity", "label_tr": "Ağrının şiddeti", "kind": "scale"},
        {
            "item_id": "pain_character",
            "label_tr": "Ağrının niteliği",
            "kind": "single_choice",
            "options": [{"code": "pressing", "text_tr": "Baskı şeklinde"}],
        },
    ]
    filler = [
        {"item_id": f"filler_{i:03d}", "label_tr": f"Dolgu maddesi {i}", "kind": "yes_no"}
        for i in range(n - len(items) - 1)
    ]
    # The fever item sits at the very end, so it lands in the last chunk.
    last = {"item_id": "fever", "label_tr": "Ateş", "kind": "yes_no"}
    return [*items, *filler, last]


def body(**kw):
    out = {
        "session_id": "s-fan",
        "text": TEXT,
        "department": "kardiyoloji",
        "catalogue": catalogue(),
        "identifiers": [],
        "ai_processing_cross_border": True,
    }
    out.update(kw)
    return out


def scripted(by_item: dict[str, dict], delay: dict[str, float] | None = None, fail: set[str] | None = None):
    """A model that answers each chunk with the scripted facts whose item is in that chunk's list."""

    async def handler(request: httpx.Request) -> httpx.Response:
        sent = json.loads(json.loads(request.content)["messages"][1]["content"])
        ids = [c["item_id"] for c in sent["katalog"]]
        for item_id, seconds in (delay or {}).items():
            if item_id in ids:
                await asyncio.sleep(seconds)
        if any(item_id in ids for item_id in fail or ()):
            return httpx.Response(503)
        facts = [f for key, f in by_item.items() if key in ids]
        return chat_response(json.dumps({"facts": facts, "yellow_review_candidates": []}))

    return handler


GOOD = {
    "chest_pain": {"item_id": "chest_pain", "value": "yes", "quote": "göğsümde ağrı var"},
    "fever": {"item_id": "fever", "value": "no", "quote": "Ateşim yok"},
}


def test_chunks_are_balanced_and_keep_the_order():
    items = [CatalogueItem(item_id=f"i{n}") for n in range(130)]
    chunks = fanout_chunks(items, 60)
    assert [len(c) for c in chunks] == [44, 43, 43]
    assert [c.item_id for chunk in chunks for c in chunk] == [c.item_id for c in items]
    assert fanout_chunks(items, 0) == [items]  # switched off
    assert fanout_chunks(items[:60], 60) == [items[:60]]  # fits one call


def test_fanout_is_off_by_default_one_call_as_today(client, router):
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(GOOD))
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert resp.status_code == 200
    sent = llm_bodies(router)
    assert len(sent) == 1
    assert len(json.loads(sent[0]["messages"][1]["content"])["katalog"]) == 130
    assert "partial" not in resp.json()


def test_fanout_sends_short_catalogues_in_parallel_and_merges(make_client, router):
    client = make_client(extract_fanout_items=60)
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(GOOD))
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert resp.status_code == 200
    sent = [json.loads(b["messages"][1]["content"]) for b in llm_bodies(router)]
    assert len(sent) == 3
    assert all(len(s["katalog"]) <= 60 and s["metin"] == TEXT for s in sent)
    seen = [c["item_id"] for s in sent for c in s["katalog"]]
    assert sorted(seen) == sorted(c["item_id"] for c in catalogue())
    # Each chunk's schema lets the model name only the items it was shown.
    for b in llm_bodies(router):
        shown = [c["item_id"] for c in json.loads(b["messages"][1]["content"])["katalog"]]
        schema = sent_schema(b)
        assert schema["properties"]["facts"]["items"]["properties"]["item_id"]["enum"] == shown
    facts = {f["item_id"]: f for f in resp.json()["facts"]}
    assert set(facts) == {"chest_pain", "fever"}
    assert "partial" not in resp.json() and "degraded" not in resp.json()
    # One lane call, one MEDLOG record, whatever the number of chunks.
    records = medlog_bodies(router)
    assert len(records) == 1 and records[0]["outcome"] == "ok" and records[0]["lane"] == "extraction"


def test_fanout_keeps_every_gate(make_client, router):
    """A bad span, an out-of-pack item, a disallowed value, a relative's symptom and one valid fact:
    only the valid one survives."""
    client = make_client(extract_fanout_items=60)
    script = {
        "chest_pain": {"item_id": "chest_pain", "value": "yes", "quote": "göğsümde ağrı var"},
        "pain_character": {"item_id": "pain_character", "value": "pressing", "quote": "bıçak gibi"},
        "pain_severity": {"item_id": "pain_severity", "value": "çok", "quote": "Ağrıya 7 veririm"},
        "dyspnea": {"item_id": "dyspnea", "value": "yes", "quote": "Babamın nefes darlığı vardı"},
        "filler_001": {"item_id": "not_in_pack", "value": "yes", "quote": "göğsümde ağrı var"},
    }
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(script))
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert [f["item_id"] for f in resp.json()["facts"]] == ["chest_pain"]
    span = resp.json()["facts"][0]["spans"][0]
    assert TEXT[span["start"] : span["end"]] == "göğsümde ağrı var"


def test_an_item_outside_the_chunk_that_was_shown_is_dropped(make_client, router):
    client = make_client(extract_fanout_items=60)
    # The last chunk (it holds "fever") names an item only the first chunk was shown.
    script = {"fever": {"item_id": "chest_pain", "value": "yes", "quote": "göğsümde ağrı var"}}
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(script))
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert resp.json()["facts"] == []
    assert medlog_bodies(router)[0]["schema_valid"] is False


def test_merge_drops_conflicting_values_and_keeps_agreeing_ones():
    a = [CatalogueItem(item_id="x"), CatalogueItem(item_id="y"), CatalogueItem(item_id="z")]
    b = [CatalogueItem(item_id="x"), CatalogueItem(item_id="y"), CatalogueItem(item_id="w")]
    out_a = {
        "facts": [
            {"item_id": "x", "value": "yes", "quote": "q1"},
            {"item_id": "y", "value": "yes", "quote": "q2"},
            {"item_id": "z", "value": "no", "quote": "q3"},
        ],
        "yellow_review_candidates": [{"quote": "q1"}],
    }
    out_b = {
        "facts": [
            {"item_id": "x", "value": "no", "quote": "q4"},
            {"item_id": "y", "value": "yes", "quote": "q5"},
            {"item_id": "nope", "value": "yes", "quote": "q6"},
        ],
        "yellow_review_candidates": [{"quote": "q4"}],
    }
    merged = merge_chunks([(a, out_a), (b, out_b), (b, None)])
    assert [(f["item_id"], f["quote"]) for f in merged.parsed["facts"]] == [("y", "q2"), ("z", "q3")]
    assert merged.dropped == {"chunk_conflict": 2, "unknown_item": 1, "unparseable": 1}
    assert merged.schema_valid is False
    assert [r["quote"] for r in merged.parsed["yellow_review_candidates"]] == ["q1", "q4"]
    clean = merge_chunks([(a, {"facts": [], "yellow_review_candidates": []})])
    assert clean.schema_valid and clean.dropped == {}


def test_a_slow_chunk_arrives_late_and_never_blocks(make_client, router):
    client = make_client(extract_fanout_items=60, extract_fanout_deadline_ms=300)
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(GOOD, delay={"fever": 3.0}))
    started = time.perf_counter()
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert time.perf_counter() - started < 2.0
    assert resp.status_code == 200
    assert [f["item_id"] for f in resp.json()["facts"]] == ["chest_pain"]
    assert resp.json()["partial"] is True
    assert medlog_bodies(router)[0]["outcome"] == "partial"


def test_one_failed_chunk_leaves_the_others(make_client, router):
    client = make_client(extract_fanout_items=60)
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(GOOD, fail={"fever"}))
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert [f["item_id"] for f in resp.json()["facts"]] == ["chest_pain"]
    assert resp.json()["partial"] is True


@pytest.mark.parametrize("fanout", [0, 60])
def test_model_down_gives_the_rules_only_result(make_client, router, fanout):
    client = make_client(extract_fanout_items=fanout)
    router.post(f"{LLM}/chat/completions").mock(return_value=httpx.Response(503))
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert resp.status_code == 200
    out = resp.json()
    assert out["facts"] == [] and out["yellow_review_candidates"] == [] and out["degraded"] is True
    assert medlog_bodies(router)[0]["outcome"] == "error"


@pytest.mark.parametrize("fanout", [0, 60])
def test_a_generated_tc_in_free_text_never_reaches_the_request_body(make_client, router, fanout):
    person = IdentityGenerator(2311).person()
    tc = person.tc
    text = (
        f"Ben {person.first_name} {person.last_name}, kimlik numaram {tc[:3]} {tc[3:6]} {tc[6:9]} {tc[9:]}, "
        f"yani {tc}. {TEXT}"
    )
    client = make_client(extract_fanout_items=fanout)
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(GOOD))
    resp = client.post(
        "/internal/extract",
        json=body(text=text, identifiers=[person.first_name, person.last_name, tc]),
        headers=AUTH,
    )
    assert {f["item_id"] for f in resp.json()["facts"]} == {"chest_pain", "fever"}
    for sent in llm_bodies(router):
        raw = json.dumps(sent, ensure_ascii=False)
        digits = "".join(ch for ch in raw if ch.isdigit())
        assert tc not in digits and tc[:6] not in raw
        assert person.first_name not in raw and person.last_name not in raw
        assert "[KİŞİSEL BİLGİ]" in raw  # the lookup's own identifiers, the number included
    assert tc not in json.dumps(medlog_bodies(router), ensure_ascii=False)


def test_fanout_is_off_in_the_cloud_profile_and_on_in_the_onprem_profile(monkeypatch):
    for name in list(os.environ):
        if name.startswith("ONVIZIT_"):
            monkeypatch.delenv(name)
    for settings in (Settings(), load_settings()):
        assert settings.extract_fanout_items == 0 and settings.extract_fanout_deadline_ms == 0
    monkeypatch.setenv("ONVIZIT_DEPLOYMENT", "onprem")
    onprem = load_settings()
    # No fixed fan-out deadline on the pod either: each chunk has the extraction timeout (the api waits for
    # it), so a model that serves a few calls at a time is never cut at 7 s.
    assert onprem.extract_fanout_items == 60 and onprem.extract_fanout_deadline_ms == 0
    monkeypatch.setenv("ONVIZIT_EXTRACT_FANOUT_ITEMS", "0")
    assert load_settings().extract_fanout_items == 0
    monkeypatch.setenv("ONVIZIT_EXTRACT_FANOUT_ITEMS", "9000")
    with pytest.raises(ValueError, match="ONVIZIT_EXTRACT_FANOUT_ITEMS"):
        load_settings()


@pytest.mark.parametrize(("parallel", "most"), [(2, 2), (1, 1), (0, 3)])
def test_at_most_the_set_number_of_chunks_are_asked_at_once(make_client, router, parallel, most):
    """Booth latency (site run 2026-12-22: parallel chunks queued behind each other on a busy server and
    came late): ``ONVIZIT_EXTRACT_FANOUT_PARALLEL`` caps the chunks of one reading in flight (0: no cap)."""
    client = make_client(extract_fanout_items=60, extract_fanout_parallel=parallel)
    now = {"in": 0, "most": 0}

    async def handler(request: httpx.Request) -> httpx.Response:
        now["in"] += 1
        now["most"] = max(now["most"], now["in"])
        try:
            await asyncio.sleep(0.1)
        finally:
            now["in"] -= 1
        return chat_response(json.dumps({"facts": [], "yellow_review_candidates": []}))

    router.post(f"{LLM}/chat/completions").mock(side_effect=handler)
    resp = client.post("/internal/extract", json=body(), headers=AUTH)
    assert resp.status_code == 200 and len(llm_bodies(router)) == 3
    assert now["most"] == most


@pytest.mark.parametrize("fanout", [0, 60])
def test_a_reply_reading_stops_at_the_callers_budget(make_client, router, fanout):
    """Cloud sims: the reading of a reply the next question waits on carries the booth's interactive budget
    (``deadline_ms``, services/api): a model still thinking then is cut and the rules read the reply; the
    story's reading sends none and keeps the lane's own timeout (owner decision 159)."""
    client = make_client(extract_fanout_items=fanout)
    slow = {c["item_id"]: 3.0 for c in catalogue()}  # every chunk thinks
    router.post(f"{LLM}/chat/completions").mock(side_effect=scripted(GOOD, delay=slow))
    started = time.perf_counter()
    resp = client.post("/internal/extract", json=body(deadline_ms=300), headers=AUTH)
    assert time.perf_counter() - started < 2.0
    assert resp.status_code == 200 and resp.json()["facts"] == [] and resp.json()["degraded"] is True
    assert medlog_bodies(router)[0]["outcome"] == "timeout"
