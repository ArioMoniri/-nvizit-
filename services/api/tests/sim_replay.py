"""Replay a simulated patient's typed replies through the API the way apps/patient-web does (interpret,
then answer with the reading, a premise correction or nothing), for regression tests built from the
round transcripts. Only the rules read: the extraction stub reads nothing."""

from __future__ import annotations

from typing import Any

from tests.test_confirm_redflag import at_narrative, say
from tests.test_medicine_capture import interpret


async def answer(client, sid: str, body: dict[str, Any]) -> dict[str, Any]:
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


class Replay:
    """One booth session: ``story`` turns, then ``reply`` to whatever question is on screen."""

    def __init__(self, client, sid: str, state: dict[str, Any]) -> None:
        self.client, self.sid, self.state = client, sid, state
        self.n = 0
        self.log: list[dict[str, Any]] = []
        self.earlier: dict[str, list[str]] = {}

    @classmethod
    async def start(cls, client, staff_headers, dept: str, story: list[str]) -> Replay:
        sid, state = await at_narrative(client, staff_headers, dept)
        for text in story:
            state = await say(client, sid, text=text)
        state = await say(client, sid, done=True)
        return cls(client, sid, state)

    @property
    def item(self) -> str | None:
        q = self.state.get("question") if self.state.get("screen") == "question" else None
        return q["item_id"] if q else None

    async def reply(self, text: str) -> dict[str, Any]:
        """The patient's words to the question on screen; what the booth did with them."""
        q = self.state["question"]
        item = q["item_id"]
        self.n += 1
        body = await interpret(self.client, self.sid, item, text)
        cands = body.get("candidates") or []
        post: dict[str, Any] = {"item_id": item, "mode": "typed", "client_ts": f"r{self.n}", "text": text}
        if self.earlier.get(item):
            post["earlier_text"] = "\n".join(self.earlier[item])
        done = "asked_again"
        if body.get("intent") == "premise_denied" and body.get("premise"):
            post |= {"value": None, "premise": True}
            done = "premise"
        elif body.get("intent") == "why_asked" and len(cands) == 1:
            c = cands[0]
            value = c.get("code") if c.get("code") is not None else c.get("value")
            post["value"] = (body.get("yes_no") or value) if q["kind"] == "yes_no" else value
            done = "answered"
        elif body.get("intent") or body.get("abstain"):
            done = "asked_again"
        elif (
            q.get("told") is not None
            and q.get("confirm_tr")
            and q["kind"] != "yes_no"
            and body.get("yes_no") in ("yes", "no")
            and not cands
        ):
            if body["yes_no"] == "yes":
                post["value"] = q["told"].get("value")
                done = "answered"
        elif q["kind"] == "yes_no" and body.get("yes_no") in ("yes", "no", "unknown"):
            post["value"] = body["yes_no"]
            done = "answered"
        elif cands:
            c = cands[0]
            value = c.get("code") if c.get("code") is not None else c.get("value")
            if q["kind"] == "multi_choice":
                value = [x.get("code") for x in cands if x.get("code")] or [value]
            post["value"] = value
            done = "answered"
        elif q["kind"] == "free_text":
            post["value"] = text
            done = "answered"
        if "value" in post:
            self.state = await answer(self.client, self.sid, post)
        else:
            self.earlier.setdefault(item, []).append(text)
        entry = {"item": item, "text": text, "done": done, "value": post.get("value"), "interpret": body}
        self.log.append(entry)
        return entry

    async def safe(self) -> None:
        """The question on screen answered with its safe value (no words)."""
        from tests.test_confirm_redflag import safe_value

        self.n += 1
        q = self.state["question"]
        body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"s{self.n}"}
        self.state = await answer(self.client, self.sid, body)

    def pending(self) -> dict[str, Any]:
        return {f["item_id"]: f["value"] for f in self.state.get("pending_confirmations") or []}

    def deferred(self) -> list[str]:
        return list(self.state.get("deferred") or [])
