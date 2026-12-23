"""Site N2: the api never calls a model lane the speech service has switched off.

On the pod the ranker lane is off by design (``ranker_enabled = not onprem``), yet the api called it on
every turn: 243 answers of 503 ``lane_disabled`` in one round, every one counted as an error on the
"Bağlantılar" page and a round trip per turn. The api now reads the lane list once (at the first lane call
after start: the boot calls nothing but the database) and again after a setting changes, skips a lane
that is off, and learns from a ``lane_disabled`` answer."""

from __future__ import annotations

import uuid
from typing import Any

import httpx
from onvizit_obs.endpoints import DELIBERATE_HEADER, EndpointTelemetry, TelemetryTransport

from onvizit_api.inference import LANES_RETRY_S, LANES_SETTLE_S, InferenceClient


class Speech:
    """The speech service: its lane list and the ranker's answer while the lane is off."""

    def __init__(self, ranker: bool = False, up: bool = True) -> None:
        self.ranker, self.up = ranker, up
        self.paths: list[str] = []

    def __call__(self, request: httpx.Request) -> httpx.Response:
        self.paths.append(request.url.path)
        if not self.up:
            raise httpx.ConnectError("refused", request=request)
        if request.url.path == "/internal/models":
            lanes = [{"lane": "ranker", "enabled": self.ranker}, {"lane": "summary", "enabled": True}]
            return httpx.Response(200, json={"lanes": lanes})
        if request.url.path.startswith("/internal/rank") and not self.ranker:
            return httpx.Response(
                503,
                headers={DELIBERATE_HEADER: "disabled"},
                json={"error": {"code": "lane_disabled", "retryable": False}},
            )
        return httpx.Response(200, json={"item_id": "b"})


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def _client(speech: Speech, telemetry: EndpointTelemetry | None = None) -> tuple[InferenceClient, Clock]:
    transport: Any = httpx.MockTransport(speech)
    if telemetry is not None:
        transport = TelemetryTransport(transport, telemetry, {"inference.internal:8001": "inference"})
    client = InferenceClient("http://inference.internal:8001", "t", httpx.AsyncClient(transport=transport))
    clock = Clock()
    client.clock = clock
    return client, clock


async def _rank(client: InferenceClient) -> Any:
    return await client.rank(uuid.uuid4(), ["a", "b"], {})


async def test_a_lane_switched_off_is_read_once_and_never_called():
    speech = Speech(ranker=False)
    client, _ = _client(speech)
    for _ in range(5):
        res = await _rank(client)
        assert res.ok is False and res.outcome == "disabled" and res.latency_ms == 0
        assert (await client.rank_plan(uuid.uuid4(), ["a", "b"], {}, ["a", "b"])).outcome == "disabled"
    assert speech.paths == ["/internal/models"], "one read at the first call, no ranker call, no re-read"


async def test_a_setting_change_reads_the_list_again_and_a_lane_switched_on_is_called():
    speech = Speech(ranker=False)
    client, clock = _client(speech)
    await client.refresh_lanes()
    speech.ranker = True
    assert (await _rank(client)).outcome == "disabled"  # no setting changed: the list read at start stands
    client.forget_lanes()
    res = await _rank(client)
    assert res.ok is True and res.body == {"item_id": "b"}
    assert speech.paths == ["/internal/models", "/internal/models", "/internal/rank"]
    # And once more after the speech service applied the panel's settings on its own pull.
    speech.ranker = False
    clock.now += LANES_SETTLE_S + 1
    assert (await _rank(client)).outcome == "disabled"
    assert speech.paths[-1] == "/internal/models"
    clock.now += 3600
    await _rank(client)
    assert speech.paths.count("/internal/models") == 3, "no periodic re-read once the list is known"


async def test_a_list_unknown_at_start_is_asked_again_at_most_every_minute():
    speech = Speech(ranker=False, up=False)
    client, clock = _client(speech)
    assert await client.refresh_lanes() is False
    speech.up = True
    # Not known yet: the call is made, its lane_disabled answer is learnt; the lane is not called again.
    assert (await _rank(client)).outcome == "disabled"
    assert (await _rank(client)).outcome == "disabled"
    assert speech.paths.count("/internal/rank") == 1
    clock.now += LANES_RETRY_S + 1
    await _rank(client)
    assert speech.paths.count("/internal/models") == 2 and speech.paths.count("/internal/rank") == 1


async def test_a_lane_disabled_answer_is_never_an_error_on_the_connections_page():
    speech = Speech(ranker=False)
    telemetry = EndpointTelemetry()
    client, _ = _client(speech, telemetry)
    # The list could not tell (it named no ranker): the one call that reaches the lane is no error.
    speech.paths.clear()
    client._lanes = {}
    client._lanes_at = client.clock()
    res = await _rank(client)
    assert res.outcome == "disabled"
    await _rank(client)
    row = telemetry.summary("inference")
    assert row["error_rate_1h"] is None and row["last_error_code"] is None  # nothing that counts
    assert [c["status"] for c in row["recent"]] == ["disabled"]
