"""Replay helper for the round-21 transcripts (rules only)."""

from __future__ import annotations

from typing import Any

from tests.test_confirm_redflag import safe_value


async def interpret(client, sid: str, item_id: str, text: str) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers/{item_id}/interpret", json={"text": text})
    assert r.status_code == 200, r.text
    return r.json()


def _value(c: dict[str, Any]) -> Any:
    return c["code"] if c.get("code") is not None else c.get("value")


async def answer_text(client, sid: str, q: dict[str, Any], text: str, ts: str) -> tuple[dict[str, Any], Any]:
    """What the booth does with a typed reply: the reader's single reading (checked inline when it asks)."""
    body = await interpret(client, sid, q["item_id"], text)
    cands = body.get("candidates") or []
    if q["kind"] == "multi_choice" and cands:
        value: Any = [_value(c) for c in cands if _value(c) is not None]
        if len(value) == 1 and isinstance(value[0], list):
            value = value[0]
    elif cands:
        value = _value(cands[0])
    else:
        return {}, None
    r = await client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": q["item_id"], "value": value, "text": text, "mode": "typed", "client_ts": ts},
    )
    assert r.status_code == 200, r.text
    return r.json(), value


async def replay(
    client, sid: str, state: dict[str, Any], replies: dict[str, str], stop: str | None = None, limit: int = 60
) -> tuple[dict[str, Any], list[str]]:
    """Answer each question with the patient's words when the transcript has them, else a safe value.
    Returns the last state and the item ids asked, in order. Stops before asking ``stop``."""
    asked: list[str] = []
    n = 0
    while state.get("screen") in ("question", "red_core") and state.get("question") and n < limit:
        n += 1
        q = state["question"]
        if stop is not None and q["item_id"] == stop:
            break
        asked.append(q["item_id"])
        text = replies.get(q["item_id"])
        if text is not None:
            new, value = await answer_text(client, sid, q, text, f"r{n}")
            if new:
                state = new
                continue
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"s{n}"},
        )
        assert r.status_code == 200, r.text
        state = r.json()
    return state, asked
