"""RB-11: inference pulls the runtime settings from services/api and applies a change with no restart.
A failed pull or a value outside its bounds keeps what was in use."""

from __future__ import annotations

import logging
from types import SimpleNamespace
from typing import Any

import httpx
import respx
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.metrics import Metrics
from onvizit_inference.model.gateway import ModelGateway
from onvizit_inference.runtime_settings import KEYS, RuntimeSettings, apply_settings, parse
from onvizit_inference.voice.adapters.http_stt import HttpStt
from onvizit_inference.voice.adapters.http_tts import HttpTts

from tests.conftest import API, OUTBOUND_TOKEN

URL = f"{API}/internal/settings"


def _settings(**overrides: Any) -> Settings:
    return Settings(api_base_url=API, internal_token=OUTBOUND_TOKEN, deployment="onprem", **overrides)


def _payload(version: int, **values: Any) -> dict[str, Any]:
    """What services/api answers: every key in ``values``, the ones set from the panel in ``changed``."""
    named = {k.replace("__", "."): v for k, v in values.items()}
    return {"version": version, "values": named, "changed": sorted(named)}


def _targets(client: httpx.AsyncClient) -> SimpleNamespace:
    settings = _settings(llm_max_parallel=64, llm_background_reserve=16)
    return SimpleNamespace(
        gateway=ModelGateway(client, settings, Metrics()),
        relay=SimpleNamespace(
            silence_commit_ms=700, adapter=HttpStt(client, "http://127.0.0.1:9/stt", timeout_s=8.0)
        ),
        live=SimpleNamespace(
            voice="default",
            fmt="mp3",
            deadline_ms=2500,
            adapter=HttpTts(client, "http://127.0.0.1:9/tts", timeout_s=4.0),
        ),
    )


def _puller(client: httpx.AsyncClient, t: SimpleNamespace) -> RuntimeSettings:
    return RuntimeSettings(
        _settings(),
        client,
        lambda values: apply_settings(values, gateway=t.gateway, relay=t.relay, live=t.live),
    )


# --- parsing ------------------------------------------------------------------------------------------


def test_parse_keeps_what_fits_and_names_what_does_not():
    good, bad = parse(
        {
            "model.max_parallel": 128,
            "model.background_reserve": 999,  # above 64
            "model.breaker.open_s": "15",  # a string is not a number
            "model.retries.interactive": True,  # nor is a boolean
            "tts.format": "ogg",
            "tts.voice": "ses-2",
            "colleague.mode": "off",  # not this service's key: ignored, not an error
        }
    )
    assert good == {"model.max_parallel": 128, "tts.voice": "ses-2"}
    assert bad == [
        "model.background_reserve",
        "model.breaker.open_s",
        "model.retries.interactive",
        "tts.format",
    ]


def test_bounds_are_the_contract_bounds():
    assert KEYS["model.max_parallel"].low == 1 and KEYS["model.max_parallel"].high == 256
    for value in (0, 257, 8.5):
        assert parse({"model.max_parallel": value}) == ({}, ["model.max_parallel"])
    assert parse({"model.max_parallel": 256})[0] == {"model.max_parallel": 256}


# --- pulling ------------------------------------------------------------------------------------------


async def test_a_parallelism_change_applies_within_one_pull():
    with respx.mock() as router:
        route = router.get(URL).mock(return_value=httpx.Response(200, json=_payload(0)))
        async with httpx.AsyncClient() as client:
            t = _targets(client)
            puller = _puller(client, t)
            assert await puller.pull() is True
            assert t.gateway.max_parallel == 64  # nothing set from the panel: the start-up value stands
            route.mock(return_value=httpx.Response(200, json=_payload(1, model__max_parallel=200)))
            assert await puller.pull() is True
            assert t.gateway.max_parallel == 200
            assert t.gateway.live()["max_parallel"] == 200
            assert puller.version == 1
        assert route.calls.last.request.headers["authorization"] == f"Bearer {OUTBOUND_TOKEN}"


async def test_a_bad_value_keeps_the_old_one_and_the_rest_still_applies(caplog):
    with respx.mock() as router:
        route = router.get(URL).mock(
            return_value=httpx.Response(200, json=_payload(1, model__max_parallel=32))
        )
        async with httpx.AsyncClient() as client:
            t = _targets(client)
            puller = _puller(client, t)
            await puller.pull()
            assert t.gateway.max_parallel == 32
            route.mock(
                return_value=httpx.Response(
                    200, json=_payload(2, model__max_parallel=100000, model__breaker__failures=9)
                )
            )
            with caplog.at_level(logging.WARNING):
                assert await puller.pull() is True
            assert t.gateway.max_parallel == 32
            assert puller.values["model.max_parallel"] == 32
            assert t.gateway._template.breaker.failures == 9
    assert any("model.max_parallel" in str(r.__dict__) for r in caplog.records)
    assert "100000" not in caplog.text


async def test_a_failed_pull_keeps_the_last_good_settings():
    with respx.mock() as router:
        route = router.get(URL).mock(
            return_value=httpx.Response(200, json=_payload(3, model__max_parallel=48))
        )
        async with httpx.AsyncClient() as client:
            t = _targets(client)
            puller = _puller(client, t)
            assert await puller.pull() is True
            for broken in (
                httpx.Response(503),
                httpx.Response(200, text="not json"),
                httpx.Response(200, json=["a list"]),
                httpx.Response(200, json={"version": 4}),
                httpx.ConnectError("down"),
            ):
                route.mock(side_effect=broken) if isinstance(broken, Exception) else route.mock(
                    return_value=broken, side_effect=None
                )
                assert await puller.pull() is False
                assert t.gateway.max_parallel == 48
                assert (puller.version, puller.values["model.max_parallel"]) == (3, 48)


async def test_every_pool_setter_and_the_speech_settings_are_wired():
    payload = _payload(
        5,
        model__max_parallel=120,
        model__background_reserve=30,
        model__queue_timeout_ms__interactive=900,
        model__queue_timeout_ms__background=20000,
        model__breaker__failures=7,
        model__breaker__open_s=40,
        model__retries__interactive=2,
        model__retries__background=3,
        stt__silence_commit_ms=900,
        stt__timeout_ms=6000,
        tts__voice="ses-2",
        tts__format="wav",
        tts__timeout_ms=3000,
        tts__live_deadline_ms=1800,
    )
    with respx.mock() as router:
        router.get(URL).mock(return_value=httpx.Response(200, json=payload))
        async with httpx.AsyncClient() as client:
            t = _targets(client)
            assert await _puller(client, t).pull() is True
            pool = t.gateway._template
            assert (pool.max_parallel, pool.reserve) == (120, 30)
            assert pool.queue_timeout_ms == {"interactive": 900, "background": 20000}
            assert (pool.breaker.failures, pool.breaker.open_s) == (7, 40)
            assert (t.gateway.responses.retries, t.gateway.retries_background) == (2, 3)
            assert t.relay.silence_commit_ms == 900
            assert t.relay.adapter.timeout_s == 6.0
            assert (t.live.voice, t.live.fmt, t.live.deadline_ms) == ("ses-2", "wav", 1800)
            assert t.live.adapter.timeout_s == 3.0


async def test_only_keys_set_from_the_panel_are_applied():
    """A fresh install answers with every default; what the process was started with stays until
    someone changes the key in the panel."""
    body = {"version": 0, "values": {"model.max_parallel": 64, "tts.voice": "default"}, "changed": []}
    with respx.mock() as router:
        router.get(URL).mock(return_value=httpx.Response(200, json=body))
        async with httpx.AsyncClient() as client:
            t = _targets(client)
            t.gateway.set_max_parallel(12)
            t.live.voice = "kurulum-sesi"
            assert await _puller(client, t).pull() is True
            assert t.gateway.max_parallel == 12
            assert t.live.voice == "kurulum-sesi"


async def test_an_applier_that_fails_does_not_stop_the_loop(caplog):
    calls: list[dict[str, Any]] = []

    def boom(values: dict[str, Any]) -> None:
        calls.append(values)
        raise RuntimeError("applier")

    with respx.mock() as router:
        router.get(URL).mock(return_value=httpx.Response(200, json=_payload(1, model__max_parallel=9)))
        async with httpx.AsyncClient() as client:
            puller = RuntimeSettings(_settings(), client, boom)
            assert await puller.pull() is False
            assert calls == [{"model.max_parallel": 9}]


async def test_run_pulls_until_cancelled():
    sleeps: list[float] = []

    async def sleep(seconds: float) -> None:
        sleeps.append(seconds)
        if len(sleeps) == 3:
            raise RuntimeError("stop")

    with respx.mock() as router:
        route = router.get(URL).mock(return_value=httpx.Response(200, json=_payload(0)))
        async with httpx.AsyncClient() as client:
            puller = RuntimeSettings(_settings(), client, lambda _: None, interval_s=15.0, sleep=sleep)
            try:
                await puller.run()
            except RuntimeError:
                pass
        assert route.call_count == 3
        assert sleeps == [15.0, 15.0, 15.0]


# --- the service --------------------------------------------------------------------------------------


def test_the_puller_runs_only_in_the_onprem_profile(make_client, monkeypatch):
    assert make_client().app.state.services.runtime is None  # cloud: today's deployment is unchanged
    svc = make_client(deployment="onprem").app.state.services
    svc.runtime.apply({"model.max_parallel": 7, "tts.live_deadline_ms": 900})
    assert svc.deps.llm.max_parallel == 7
    assert svc.live.deadline_ms == 900
    monkeypatch.setenv("ONVIZIT_DEPLOYMENT", "onprem")
    assert load_settings().runtime_settings_interval_s == 15.0


# --- the ICD lane -------------------------------------------------------------------------------------


def test_the_icd_keys_are_applied_to_the_lane_and_checked_against_their_bounds():
    good, bad = parse(
        {
            "icd.enabled": True,
            "icd.seats": 5,
            "icd.quorum": 1,
            "icd.max_suggestions": "3",
            "tts.format": "mp3",
        }
    )
    assert good == {"icd.enabled": True, "icd.seats": 5, "tts.format": "mp3"}
    assert sorted(bad) == ["icd.max_suggestions", "icd.quorum"]
    assert parse({"icd.enabled": 1})[1] == ["icd.enabled"]  # a number is not a switch
    lane = SimpleNamespace(live={})
    gateway = SimpleNamespace(set_queue_timeouts=lambda **kw: None)
    apply_settings(good, gateway=gateway, relay=SimpleNamespace(), live=SimpleNamespace(), icd=lane)
    assert lane.live == {"icd.enabled": True, "icd.seats": 5}
    apply_settings({}, gateway=gateway, relay=SimpleNamespace(), live=SimpleNamespace(), icd=lane)
    assert lane.live == {}


def test_the_speech_shape_keys_are_checked_like_the_panel_checks_them():
    good, bad = parse(
        {
            "stt.wire": "raw",
            "stt.text_path": "segments[].text",
            "stt.form_fields": {"task": "transcribe"},
            "stt.auth_header": "X-Api-Key",
            "tts.body_template": {"text": "{text}", "speed": 1.0, "denoise": True},
            "tts.file_root": "/srv/speech-out",
            "tts.secondary_url": "http://127.0.0.1:9000/synthesize",
            # refused:
            "stt.audio_format": "aiff",
            "tts.audio_path": "a..b",
            "stt.content_type": "not a type",
            "tts.secondary_body_template": {"text": ["{text}"]},
            "tts.auth_header": "Bad Header",
        }
    )
    assert set(good) == {
        "stt.wire",
        "stt.text_path",
        "stt.form_fields",
        "stt.auth_header",
        "tts.body_template",
        "tts.file_root",
        "tts.secondary_url",
    }
    assert sorted(bad) == sorted(
        [
            "stt.audio_format",
            "tts.audio_path",
            "stt.content_type",
            "tts.secondary_body_template",
            "tts.auth_header",
        ]
    )
    assert parse({"stt.form_fields": {"n": 1}})[1] == ["stt.form_fields"], "extra form fields are strings"
    assert parse({"tts.file_root": "relative/dir"})[1] == ["tts.file_root"]
