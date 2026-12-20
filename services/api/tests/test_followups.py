"""RB-41 on the pod: model-phrased follow-up questions, guarded, within budget, spoken by the colleague,
recorded in ``_onvizit.followups``, never in place of a signed question and never setting red."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Any

import httpx
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import PodInference, case

QUESTION = "Bu ağrınız günün hangi saatinde artıyor?"


@dataclass
class FollowupInference(PodInference):
    proposal: str | None = QUESTION
    followup_requests: list[dict[str, Any]] = field(default_factory=list)

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/internal/followup":
            body = json.loads(request.content)
            self.followup_requests.append(body)
            cites = [body["facts"][0]["id"]] if body["facts"] else []
            return httpx.Response(
                200,
                json={
                    "question": self.proposal,
                    "fact_ids": cites,
                    "validator": "followup-guard.v1",
                    "rejected": [],
                    "run_id": body["run_id"],
                },
            )
        return await super().handle(request)


async def _settings(pod: Any, **values: Any) -> None:
    for key, value in values.items():
        await pod.execute(
            "INSERT INTO runtime_settings (key, value, version, updated_at, updated_by)"
            " VALUES ($1, $2::jsonb, 1, now(), 'test')",
            key,
            json.dumps(value),
        )


async def _interview(pod: Any, tc: str) -> tuple[str, list[dict[str, Any]]]:
    """The whole interview, keeping every state the booth was shown."""
    sid, state = await pod.begin(tc)
    shown = [await pod.narrate(sid)]
    from tests.pod import safe_value

    for n in range(200):
        state = shown[-1]
        if state["screen"] == "confirm":
            decisions = [
                {"fact_id": f["fact_id"], "decision": "confirm"} for f in state["pending_confirmations"]
            ]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
        elif state["screen"] == "question":
            q = state["question"]
            value = safe_value(q)
            words = {"no": "hayır, öyle bir şey yok"}.get(value) if isinstance(value, str) else None
            body = {
                "item_id": q["item_id"],
                "value": value,
                "mode": "typed",
                "client_ts": f"t{n}",
                "text": words,
            }
            r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        else:
            break
        assert r.status_code == 200, r.text
        shown.append(r.json())
    return sid, shown


async def test_switched_off_no_model_call_and_no_follow_up(pod_factory) -> None:
    one = case(IdentityGenerator(seed=41), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=FollowupInference())
    sid, shown = await _interview(pod, one.person.tc)
    assert shown[-1]["screen"] == "story"
    assert pod.inference.followup_requests == []
    assert not any(s.get("utterance") for s in shown)
    assert await pod.fetch("SELECT 1 FROM events WHERE session_id = $1 AND type LIKE 'followup_%'", sid) == []


async def test_follow_ups_are_spoken_by_the_colleague_within_budget_and_recorded(pod_factory) -> None:
    one = case(IdentityGenerator(seed=42), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=FollowupInference())
    await _settings(pod, **{"followup.enabled": True, "followup.max_per_session": 2})
    sid, shown = await _interview(pod, one.person.tc)
    asked = [s for s in shown if (s.get("utterance") or {}).get("source") == "followup"]
    assert 1 <= len({s["question"]["item_id"] for s in asked}) <= 2
    first = asked[0]
    assert first["question"]["text_tr"] == QUESTION and first["question"]["item_id"] == "fu-1"
    assert first["utterance"]["speaker"] == "colleague"
    assert first["utterance"]["mascot"] == {"state": "checking_notes", "video_url": None}
    # The identifiers travel for the scrub only; the model never gets the previous-visit context.
    assert all("context" not in json.dumps(b) for b in pod.inference.followup_requests)
    assert shown[-1]["screen"] == "story"
    await pod.settle()
    row = await pod.row(one.person.tc)
    content = (
        row["content_json"] if isinstance(row["content_json"], dict) else json.loads(row["content_json"])
    )
    records = content["_onvizit"]["followups"]
    assert [r["id"] for r in records][:1] == ["fu-1"] and records[0]["validator"] == "followup-guard.v1"
    assert records[0]["text"] == QUESTION and records[0]["fact_ids"]
    # A follow-up's answer never sets red by itself.
    assert row["red"] is False
    # Its words never sit in an event in the clear: a vault reference and a hash.
    events = await pod.fetch(
        "SELECT payload FROM events WHERE session_id = $1 AND type = 'followup_asked'", sid
    )
    assert events and all(QUESTION not in str(e["payload"]) for e in events)


async def test_a_proposal_the_guard_refuses_is_never_shown(pod_factory) -> None:
    one = case(IdentityGenerator(seed=43), "dahiliye", age=45, sex="F")
    pod = pod_factory(one, inference=FollowupInference(proposal="Migreniniz ne zamandır var?"))
    await _settings(pod, **{"followup.enabled": True})
    _, shown = await _interview(pod, one.person.tc)
    assert pod.inference.followup_requests
    assert not any(s.get("utterance") for s in shown)
    assert shown[-1]["screen"] == "story"
