"""Rank plan lane (POST /internal/rank/plan): the ranker.v2 differential off the deadline path.

Compact output (short hypothesis labels, items by index, one-digit values), a score for every
eligible item, a stable prompt prefix, and output token counts measured against the fake model.
"""

from __future__ import annotations

import asyncio
import json
import math
import re

import httpx
import pytest
from onvizit_inference.lanes import rank_plan as rp
from onvizit_inference.prompts import load_prompt

from tests.conftest import AUTH, LLM, chat_response, llm_bodies, medlog_bodies

ELIGIBLE = ["chest_pain_onset", "chest_pain_radiation", "dyspnea", "smoking"]
LABELS = {
    "chest_pain_onset": "Ağrı ne zaman başladı",
    "chest_pain_radiation": "Ağrı sol kola yayılıyor mu",
    "dyspnea": "Nefes darlığı",
    "smoking": "Sigara",
}


def plan_body(**kw):
    body = {
        "session_id": "s-1",
        "eligible": ELIGIBLE,
        "candidates": [
            {"item_id": i, "label_tr": LABELS[i], "precedence": 0 if n < 2 else 2}
            for n, i in enumerate(ELIGIBLE)
        ],
        "context": {
            "department": "kardiyoloji",
            "answers": [{"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "value": "yes"}],
            "asked": ["chest_pain"],
        },
        "ai_processing_cross_border": True,
    }
    body.update(kw)
    return body


def compact(h=None, s=None) -> str:
    return json.dumps(
        {
            "h": h if h is not None else ["akut koroner sendrom", "reflü", "kas-iskelet"],
            "s": s
            if s is not None
            else [
                {"i": 0, "v": 4, "d": [2]},
                {"i": 1, "v": 9, "d": [0, 2]},
                {"i": 2, "v": 6, "d": [0]},
                {"i": 3, "v": 1, "d": []},
            ],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def usage_response(content: str) -> httpx.Response:
    resp = chat_response(content)
    data = resp.json()
    data["usage"] = {"prompt_tokens": 900, "completion_tokens": approx_tokens(content)}
    return httpx.Response(200, json=data)


# ------------------------------------------------------------------ token accounting (fake model)

_TOKEN = re.compile(r"\d|[^\W\d_]+|\s+|[^\w\s]+")


def approx_tokens(text: str) -> int:
    """A pessimistic stand-in for the Qwen tokenizer: every digit is a token (as in Qwen), every run
    of punctuation one token per two characters, words one token per three characters."""
    n = 0
    for piece in _TOKEN.findall(text):
        if piece.isspace():
            continue
        if piece[0].isdigit():
            n += 1
        elif piece[0].isalpha():
            n += math.ceil(len(piece) / 3)
        else:
            n += math.ceil(len(piece) / 2)
    return n


def worst_case_plan(n_items: int) -> str:
    """The longest output the schema allows: five maximum-length labels, every hypothesis split by
    every item, two-digit indices."""
    return json.dumps(
        {
            "h": ["ğ" * rp.LABEL_MAX_CHARS] * rp.MAX_HYPOTHESES,
            "s": [{"i": 10 + (k % 90), "v": 9, "d": [0, 1, 2, 3, 4]} for k in range(n_items)],
        },
        ensure_ascii=False,
        separators=(",", ":"),
    )


def v2_style(n_items: int) -> str:
    """The same information in the ranker.v2 output format."""
    return json.dumps(
        {
            "hypotheses": [{"label": "akut koroner sendrom", "why_item_ids": ["chest_pain", "pain_present"]}]
            * 3,
            "candidates": [
                {"item_id": f"chest_pain_item_{k}", "discriminates": [0, 2], "value": 0.75}
                for k in range(n_items)
            ],
            "pick": "chest_pain_item_0",
        },
        ensure_ascii=False,
    )


@pytest.mark.parametrize("n", [1, 5, 12, 40])
def test_max_tokens_cover_the_longest_valid_output(n):
    assert approx_tokens(worst_case_plan(n)) <= rp.max_tokens_for(n)


def test_max_tokens_are_tight():
    # Tuned, not generous: about the worst case, never far above it.
    for n in (5, 12, 40):
        assert rp.max_tokens_for(n) <= 1.25 * approx_tokens(worst_case_plan(n))
    assert rp.max_tokens_for(500) == rp.max_tokens_for(rp.MAX_PLAN_ITEMS)


def test_compact_output_is_well_under_the_v2_format():
    typical = compact()  # 3 hypotheses, 4 items
    assert approx_tokens(typical) <= 100
    for n in (5, 20, 40):
        ours = approx_tokens(
            json.dumps(
                {
                    "h": ["akut koroner sendrom", "reflü", "kas-iskelet"],
                    "s": [{"i": k, "v": 7, "d": [0, 2]} for k in range(n)],
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
        )
        assert ours <= 0.5 * approx_tokens(v2_style(n)), (n, ours)


# ------------------------------------------------------------------ the endpoint


def test_plan_scores_every_eligible_item(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=usage_response(compact()))
    resp = client.post("/internal/rank/plan", json=plan_body(), headers=AUTH)
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert set(body) == {"hypotheses", "scores", "completion_tokens", "run_id"}
    assert body["hypotheses"] == ["akut koroner sendrom", "reflü", "kas-iskelet"]
    assert [s["item_id"] for s in body["scores"]] == ELIGIBLE  # every item, follow-up order
    by = {s["item_id"]: s for s in body["scores"]}
    assert by["chest_pain_radiation"] == {
        "item_id": "chest_pain_radiation",
        "value": 1.0,
        "discriminates": [0, 2],
    }
    assert by["smoking"]["value"] == round(1 / 9, 3) and by["smoking"]["discriminates"] == []
    assert body["completion_tokens"] == approx_tokens(compact())
    record = medlog_bodies(router)[0]
    assert record["lane"] == "ranker" and record["outcome"] == "ok" and record["schema_valid"] is True
    assert "+prompt:rank_plan.v1:" in record["model_version"]
    assert "koroner" not in json.dumps(record)
    assert "koroner" not in client.get("/metrics").text


def test_request_is_compact_and_has_a_stable_prefix(client, router):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(compact()))
    client.post("/internal/rank/plan", json=plan_body(), headers=AUTH)
    later = plan_body(
        eligible=ELIGIBLE[1:],
        candidates=plan_body()["candidates"][1:],
        context={
            "department": "kardiyoloji",
            "answers": [
                {"item_id": "chest_pain", "label_tr": "Göğüs ağrısı", "value": "yes"},
                {"item_id": "chest_pain_onset", "label_tr": "Başlangıç", "value": "today"},
            ],
            "asked": ["chest_pain", "chest_pain_onset"],
        },
    )
    client.post("/internal/rank/plan", json=later, headers=AUTH)
    first, second = llm_bodies(router)
    # The system prompt is the same file every time and the user message starts with the slowest-
    # changing parts (department, then the append-only answers), so vLLM reuses the cached prefix.
    assert first["messages"][0] == second["messages"][0]
    assert first["messages"][0]["content"] == load_prompt("rank_plan").text
    u1, u2 = first["messages"][1]["content"], second["messages"][1]["content"]
    assert u1.startswith('{"baglam":{"department":"kardiyoloji","answers":[')
    shared = 0
    while shared < min(len(u1), len(u2)) and u1[shared] == u2[shared]:
        shared += 1
    assert u1[:shared].endswith('"value":"yes"}')  # diverges only where the new answer is appended
    user = json.loads(u1)
    assert list(user) == ["baglam", "uygun_sorular"]
    assert user["uygun_sorular"][1] == {
        "i": 1,
        "item_id": "chest_pain_radiation",
        "label_tr": LABELS["chest_pain_radiation"],
    }
    schema = first["structured_outputs"]["json"]
    assert schema["properties"]["h"]["maxItems"] == rp.MAX_HYPOTHESES
    assert schema["properties"]["h"]["items"]["maxLength"] == rp.LABEL_MAX_CHARS
    item = schema["properties"]["s"]["items"]["properties"]
    assert item["i"]["maximum"] == len(ELIGIBLE) - 1 and item["v"] == {
        "type": "integer",
        "minimum": 0,
        "maximum": 9,
    }
    assert schema["properties"]["s"]["minItems"] == schema["properties"]["s"]["maxItems"] == len(ELIGIBLE)
    assert first["max_tokens"] == rp.max_tokens_for(len(ELIGIBLE))
    assert first["temperature"] == 0.0


def test_answered_and_asked_items_are_not_scored(client, router):
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(compact(s=[{"i": 0, "v": 9, "d": [0]}, {"i": 1, "v": 3, "d": []}]))
    )
    ctx = {"department": "kardiyoloji", "answered": ["dyspnea"], "asked": ["smoking"]}
    body = client.post("/internal/rank/plan", json=plan_body(context=ctx), headers=AUTH).json()
    assert [s["item_id"] for s in body["scores"]] == ["chest_pain_onset", "chest_pain_radiation"]


def test_items_beyond_the_cap_and_omitted_items_score_zero(client, router):
    eligible = [f"item_{k}" for k in range(rp.MAX_PLAN_ITEMS + 3)]
    router.post(f"{LLM}/chat/completions").mock(
        return_value=chat_response(compact(s=[{"i": 2, "v": 9, "d": [0]}, {"i": 2, "v": 1, "d": []}]))
    )
    resp = client.post("/internal/rank/plan", json=plan_body(eligible=eligible, candidates=[]), headers=AUTH)
    assert resp.status_code == 200
    scores = resp.json()["scores"]
    assert [s["item_id"] for s in scores] == eligible
    assert scores[2] == {"item_id": "item_2", "value": 1.0, "discriminates": [0]}  # first entry counts
    assert all(s["value"] == 0.0 for k, s in enumerate(scores) if k != 2)
    offered = json.loads(llm_bodies(router)[0]["messages"][1]["content"])["uygun_sorular"]
    assert len(offered) == rp.MAX_PLAN_ITEMS
    # A partial or duplicated answer still plans, but is recorded as not schema-valid.
    assert medlog_bodies(router)[0]["schema_valid"] is False


def test_out_of_range_entries_are_dropped(client, router):
    out = compact(
        h=["  a  ", "", "b"],
        s=[{"i": 9, "v": 9, "d": [0]}, {"i": 0, "v": 12, "d": [0]}, {"i": 1, "v": 5, "d": [0, 7, 2, 2]}],
    )
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(out))
    body = client.post("/internal/rank/plan", json=plan_body(), headers=AUTH).json()
    assert body["hypotheses"] == ["a", "b"]
    by = {s["item_id"]: s for s in body["scores"]}
    assert by["chest_pain_onset"]["value"] == 0.0
    # Hypothesis indices refer to the cleaned list; unknown indices are dropped.
    assert by["chest_pain_radiation"]["discriminates"] == [0, 1]


@pytest.mark.parametrize(
    "raw", ["not json", "{}", json.dumps({"h": [], "s": [{"i": 0, "v": 9, "d": []}]}), compact(s=[])]
)
def test_unusable_output_is_502(client, router, raw):
    router.post(f"{LLM}/chat/completions").mock(return_value=chat_response(raw))
    resp = client.post("/internal/rank/plan", json=plan_body(), headers=AUTH)
    assert resp.status_code == 502 and resp.json()["error"]["code"] == "invalid_plan"
    assert medlog_bodies(router)[0]["schema_valid"] is False


def test_the_plan_has_a_generous_deadline_of_its_own(client, router):
    seen = {}

    async def slow(request):
        seen["timeout"] = request.extensions["timeout"]["read"]
        await asyncio.sleep(0.3)
        return chat_response(compact())

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    # 300 ms is far beyond the question-time ranker deadline (800 ms default would also pass, but
    # the registry's ranker timeout no longer caps the plan).
    router.get("http://api.internal:8000/internal/models").mock(
        return_value=httpx.Response(200, json={"ranker": {"timeout_ms": 100}})
    )
    resp = client.post("/internal/rank/plan", json=plan_body(), headers=AUTH)
    assert resp.status_code == 200
    assert seen["timeout"] > 10  # the default 15 s plan deadline, not the ranker's 100 ms
    resp = client.post("/internal/rank/plan", json=plan_body(deadline_ms=1000), headers=AUTH)
    assert resp.status_code == 200
    assert (
        client.post("/internal/rank/plan", json=plan_body(deadline_ms=60000), headers=AUTH).status_code == 422
    )


def test_plan_deadline_returns_504(client, router):
    async def slow(request):
        await asyncio.sleep(1.5)
        return chat_response(compact())

    router.post(f"{LLM}/chat/completions").mock(side_effect=slow)
    resp = client.post("/internal/rank/plan", json=plan_body(deadline_ms=1000), headers=AUTH)
    assert resp.status_code == 504
    assert medlog_bodies(router)[0]["outcome"] == "timeout"


def test_single_item_short_circuits_and_consent_is_required(client, router):
    resp = client.post("/internal/rank/plan", json=plan_body(eligible=["only"], candidates=[]), headers=AUTH)
    assert resp.status_code == 200
    assert resp.json()["scores"] == [{"item_id": "only", "value": 1.0, "discriminates": []}]
    resp = client.post("/internal/rank/plan", json=plan_body(ai_processing_cross_border=False), headers=AUTH)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "no_consent"
    ctx = {"answered": ELIGIBLE}
    assert client.post("/internal/rank/plan", json=plan_body(context=ctx), headers=AUTH).status_code == 409
    assert llm_bodies(router) == []


def test_plan_respects_the_ranker_lane_switch_and_auth(client, router):
    assert client.post("/internal/rank/plan", json=plan_body()).status_code == 401
    router.get("http://api.internal:8000/internal/models").mock(
        return_value=httpx.Response(200, json={"ranker": {"enabled": False}})
    )
    resp = client.post("/internal/rank/plan", json=plan_body(), headers=AUTH)
    assert resp.status_code == 503 and resp.json()["error"]["code"] == "lane_disabled"


def test_prompt_is_compact_and_internal_only():
    text = load_prompt("rank_plan").text
    for phrase in ('"h"', '"s"', '"i"', '"v"', '"d"', "en çok 5", "aciliyet", "Tanı koyma"):
        assert phrase in text, phrase
    assert "/internal/rank/plan" in (rp.__doc__ or "")
