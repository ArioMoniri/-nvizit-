"""RB-38: the write-only secrets store, the endpoint probes, the endpoint telemetry, the access links and
the prompt versions of the admin panel. Keys and prompts here are made up for the tests."""

from __future__ import annotations

import json
from contextlib import aclosing
from typing import Any

import httpx
import pytest

from tests.conftest import INFERENCE_TOKEN, client_for
from tests.test_local_auth import _onprem_app, _rows
from tests.test_settings_api import _operator, _put

pytestmark = pytest.mark.integration
INFERENCE = {"Authorization": f"Bearer {INFERENCE_TOKEN}"}
KEY = "deneme-degeri"


@pytest.fixture
def pod(app_factory, tmp_path):
    links = tmp_path / "access-links.hosts.json"
    links.write_text(
        json.dumps(
            {
                "links": [
                    {"booth_url": "https://127.0.0.2:8443", "admin_url": "https://127.0.0.2:8444"},
                    {"booth_url": "https://127.0.0.3:8443", "admin_url": "https://127.0.0.3:8444"},
                ],
                "kiosk_command": "google-chrome --kiosk https://127.0.0.2:8443",
            }
        )
    )
    return _onprem_app(app_factory, access_links_file=str(links))


def _inference(app, routes: dict[str, Any]) -> list[httpx.Request]:
    """Serve ``routes`` (path -> (status, body)) from the inference double; returns the requests seen."""
    double, seen = app.state.test_inference, []
    original = double.handle

    async def handle(request: httpx.Request) -> httpx.Response:
        if request.url.path in routes:
            seen.append(request)
            status, body = routes[request.url.path]
            return httpx.Response(status, json=body)
        return await original(request)

    double.handle = handle
    return seen


# --- secrets ----------------------------------------------------------------------------------------------


async def test_a_secret_is_written_rotated_and_deleted_and_never_returned(pod, raw_dsn):
    app, _ = pod
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await c.put("/admin/v1/secrets/elevenlabs.api_key", json={"value": KEY}, headers=h)
        assert r.status_code == 200, r.text
        assert r.json()["set"] is True and r.json()["version"] == 1
        r = await c.put("/admin/v1/secrets/elevenlabs.api_key", json={"value": KEY + "x"}, headers=h)
        assert r.json()["version"] == 2
        listed = await c.get("/admin/v1/secrets")
        assert KEY not in listed.text
        item = next(i for i in listed.json()["items"] if i["name"] == "elevenlabs.api_key")
        assert item["set"] and len(item["fingerprint"]) == 8
        async with client_for(app) as svc:
            r = await svc.get("/internal/secrets", headers=INFERENCE)
        assert r.json()["values"] == {"elevenlabs.api_key": KEY + "x"}
        assert (await c.delete("/admin/v1/secrets/elevenlabs.api_key", headers=h)).status_code == 204
        async with client_for(app) as svc:
            assert (await svc.get("/internal/secrets", headers=INFERENCE)).json()["values"] == {}
    rows = await _rows(
        raw_dsn,
        "SELECT action, details::text AS d FROM audit_log WHERE action LIKE 'secret.%' ORDER BY id",
    )
    assert [r["action"] for r in rows] == ["secret.set", "secret.rotate", "secret.delete"]
    assert all(KEY not in r["d"] and "fingerprint" not in r["d"] for r in rows)
    stored = await _rows(raw_dsn, "SELECT count(*) AS n FROM runtime_secret")
    assert stored[0]["n"] == 0


async def test_secret_names_and_forms_are_closed(pod):
    c, h = await _operator(pod)
    async with aclosing(c):
        r = await c.put("/admin/v1/secrets/database.password", json={"value": KEY}, headers=h)
        assert r.status_code == 404
        r = await c.put("/admin/v1/secrets/higgsfield.api_key", json={"value": KEY}, headers=h)
        assert (r.status_code, r.json()["error"]["code"]) == (422, "secret_invalid")
        r = await c.put("/admin/v1/secrets/higgsfield.api_key", json={"value": "id-1:secret-2"}, headers=h)
        assert r.status_code == 200
        r = await c.put("/admin/v1/secrets/model.api_key", json={"value": "two words"}, headers=h)
        assert r.status_code == 422


async def test_the_api_process_reads_its_key_from_the_store(pod):
    app, _ = pod
    c, h = await _operator(pod)
    async with aclosing(c):
        await c.put("/admin/v1/secrets/appointments.api_key", json={"value": KEY}, headers=h)
        await c.put("/admin/v1/secrets/stt.api_key", json={"value": "other"}, headers=h)
    secrets = app.state.services.secrets
    await secrets.refresh()
    assert secrets.get("appointments.api_key") == KEY
    assert secrets.get("stt.api_key") == ""  # read by the speech service only


# --- probes, telemetry, access ----------------------------------------------------------------------------


async def test_probes_answer_closed_codes(pod):
    app, _ = pod
    _inference(
        app, {"/internal/endpoint-probe/tts": (200, {"ok": False, "code": "unauthorized", "latency_ms": 7})}
    )
    c, h = await _operator(pod)
    async with aclosing(c):
        db = (await c.post("/admin/v1/probe/database", headers=h)).json()
        assert db["ok"] is True and db["code"] is None
        appt = (await c.post("/admin/v1/probe/appointments", headers=h)).json()
        assert (appt["ok"], appt["code"]) == (False, "not_configured")
        tts = (await c.post("/admin/v1/probe/tts", headers=h)).json()
        assert (tts["ok"], tts["code"], tts["latency_ms"]) == (False, "unauthorized", 7)
        stt = (await c.post("/admin/v1/probe/stt", headers=h)).json()
        assert (stt["ok"], stt["code"]) == (False, "bad_response")
        assert (await c.post("/admin/v1/probe/anything", headers=h)).status_code == 404


async def test_appointment_probe_follows_the_panel_settings_and_key(pod):
    app, _ = pod
    c, h = await _operator(pod)
    async with aclosing(c):
        version = (await c.get("/admin/v1/settings")).json()["version"]
        assert (await _put(c, h, "appointments.adapter", "http", version)).status_code == 200
        assert (
            await _put(c, h, "appointments.url", "http://127.0.0.1:8090/lookup", version + 1)
        ).status_code == 200
        await c.put("/admin/v1/secrets/appointments.api_key", json={"value": KEY}, headers=h)
        r = (await c.post("/admin/v1/probe/appointments", headers=h)).json()
    # The test network answers 404 to the address: reached, the key not refused.
    assert (r["ok"], r["code"]) == (True, None)


async def test_telemetry_lists_every_endpoint_of_both_services(pod):
    app, _ = pod
    app.state.services.telemetry.record("appointments", "POST /lookup", 503, 12)
    _inference(
        app,
        {
            "/internal/telemetry": (
                200,
                {"endpoints": [{"endpoint": "stt", "state": "up", "calls_1h": 3, "recent": []}]},
            )
        },
    )
    c, _ = await _operator(pod)
    async with aclosing(c):
        r = await c.get("/admin/v1/telemetry/endpoints")
    body = r.json()
    names = [(e["service"], e["endpoint"]) for e in body["endpoints"]]
    assert ("api", "appointments") in names and ("api", "database") in names and ("inference", "stt") in names
    appt = next(e for e in body["endpoints"] if e["endpoint"] == "appointments")
    assert appt["state"] == "down" and appt["last_error_code"] == "503"
    database = next(e for e in body["endpoints"] if e["endpoint"] == "database")
    assert database["calls_24h"] > 0 and all(c["route"].startswith("SQL ") for c in database["recent"])
    assert body["inference_reachable"] is True


async def test_telemetry_passes_on_the_model_endpoints_4xx_per_lane(pod):
    """Sim review r31 F6: the panel's Bağlantılar page names a lane whose model endpoint keeps refusing."""
    app, _ = pod
    refused = {"extraction": {"window": 5, "window_s": 300, "total": 9, "last": "http_402", "warning": True}}
    _inference(
        app,
        {
            "/internal/telemetry": (
                200,
                {
                    "endpoints": [],
                    "model": {"client_errors": refused, "warnings": ["client_errors:extraction"]},
                },
            )
        },
    )
    c, _ = await _operator(pod)
    async with aclosing(c):
        body = (await c.get("/admin/v1/telemetry/endpoints")).json()
        assert body["model"] == {"client_errors": refused, "warnings": ["client_errors:extraction"]}
        _inference(app, {"/internal/telemetry": (503, {})})
        body = (await c.get("/admin/v1/telemetry/endpoints")).json()
    assert body["model"] == {"client_errors": {}, "warnings": []}


async def test_access_links_come_from_the_installer_file(pod):
    c, _ = await _operator(pod)
    async with aclosing(c):
        r = await c.get("/admin/v1/access")
    assert [link["booth_url"] for link in r.json()["links"]] == [
        "https://127.0.0.2:8443",
        "https://127.0.0.3:8443",
    ]
    assert r.json()["kiosk_command"].startswith("google-chrome --kiosk")


async def test_access_links_wait_for_the_installer(app_factory):
    bare = _onprem_app(app_factory)
    c, _ = await _operator(bare)
    async with aclosing(c):
        r = await c.get("/admin/v1/access")
    assert (r.status_code, r.json()["error"]["code"]) == (503, "access_links_unavailable")


# --- prompts ----------------------------------------------------------------------------------------------

BASELINES = {
    "prompts": [
        {"id": "note", "kind": "lane", "version": 1, "text": "Doktor notu yaz."},
        {"id": "video_idle", "kind": "video", "version": 1, "text": "Bekleme planı."},
    ]
}


async def test_prompt_drafts_activate_and_roll_back_with_audit(pod, raw_dsn):
    app, _ = pod
    _inference(app, {"/internal/prompts": (200, BASELINES)})
    c, h = await _operator(pod)
    async with aclosing(c):
        items = (await c.get("/admin/v1/prompts")).json()["items"]
        assert [(i["id"], i["active_version"]) for i in items] == [("note", 1), ("video_idle", 1)]
        r = await c.post(
            "/admin/v1/prompts/note/drafts",
            json={"text": "Kısa doktor notu yaz.", "note": "kısalt"},
            headers=h,
        )
        assert (r.status_code, r.json()["version"], r.json()["status"]) == (201, 2, "draft")
        async with client_for(app) as svc:
            assert (await svc.get("/internal/prompts/active", headers=INFERENCE)).json()["prompts"] == {}
        r = await c.post("/admin/v1/prompts/note/activate", json={"version": 2}, headers=h)
        assert r.json()["active_version"] == 2
        async with client_for(app) as svc:
            active = (await svc.get("/internal/prompts/active", headers=INFERENCE)).json()["prompts"]
        assert active == {"note": {"version": 2, "text": "Kısa doktor notu yaz."}}
        r = await c.post("/admin/v1/prompts/note/activate", json={"version": 1}, headers=h)
        assert r.json()["active_version"] == 1
        detail = (await c.get("/admin/v1/prompts/note")).json()
        assert detail["active_version"] == 1 and detail["versions"][0]["status"] == "retired"
        assert (
            await c.post("/admin/v1/prompts/note/activate", json={"version": 9}, headers=h)
        ).status_code == 404
        r = await c.post("/admin/v1/prompts/note/drafts", json={"text": "x"}, headers=h)
        assert (
            await c.delete(f"/admin/v1/prompts/note/drafts/{r.json()['version']}", headers=h)
        ).status_code == 204
    rows = await _rows(
        raw_dsn, "SELECT action, details::text AS d FROM audit_log WHERE action LIKE 'prompt.%' ORDER BY id"
    )
    assert [r["action"] for r in rows] == [
        "prompt.draft",
        "prompt.activate",
        "prompt.rollback",
        "prompt.draft",
        "prompt.discard",
    ]
    assert all("doktor notu" not in r["d"] for r in rows)


async def test_prompts_need_the_inference_service(pod):
    app, _ = pod
    _inference(app, {"/internal/prompts": (503, {})})
    c, _ = await _operator(pod)
    async with aclosing(c):
        r = await c.get("/admin/v1/prompts")
    assert (r.status_code, r.json()["error"]["code"]) == (503, "inference_unavailable")


async def test_the_booth_lookup_follows_the_panel_settings_and_key(pod):
    from onvizit_api.appointments import HttpAppointmentLookup

    app, _ = pod
    lookup = app.state.services.lookup
    c, h = await _operator(pod)
    async with aclosing(c):
        version = (await c.get("/admin/v1/settings")).json()["version"]
        await _put(c, h, "appointments.adapter", "http", version)
        await _put(c, h, "appointments.url", "http://127.0.0.1:8090/lookup", version + 1)
        await c.put("/admin/v1/secrets/appointments.api_key", json={"value": KEY}, headers=h)
    async with app.state.services.sessionmaker() as db:
        await lookup._configure(db)
    assert isinstance(lookup.adapter, HttpAppointmentLookup)
    assert lookup.adapter._url == "http://127.0.0.1:8090/lookup" and lookup.adapter._api_key() == KEY


async def test_the_booth_lookup_takes_the_wire_settings_and_keeps_its_start_address(pod):
    """Only the key header and the body template are set in the panel: the address the process was
    started with stays, and a template the lookup could not use is refused when it is set."""
    from onvizit_api.appointments import HttpAppointmentLookup

    app, _ = pod
    lookup = app.state.services.lookup
    lookup.settings = lookup.settings.model_copy(
        update={"appointments_adapter": "http", "appointments_url": "http://127.0.0.1:8090/lookup"}
    )
    c, h = await _operator(pod)
    async with aclosing(c):
        version = (await c.get("/admin/v1/settings")).json()["version"]
        assert (await _put(c, h, "appointments.auth_header", "X-Gecit-Anahtar", version)).status_code == 200
        template = {"sorgu": {"no": "{tc}", "gun": "{date_fmt:%d.%m.%Y}"}}
        assert (await _put(c, h, "appointments.request_template", template, version + 1)).status_code == 200
        refused = await _put(c, h, "appointments.request_template", {"sorgu": "{hasta}"}, version + 2)
        assert (refused.status_code, refused.json()["error"]["code"]) == (422, "out_of_bounds")
    async with app.state.services.sessionmaker() as db:
        await lookup._configure(db)
    assert isinstance(lookup.adapter, HttpAppointmentLookup)
    assert lookup.adapter._url == "http://127.0.0.1:8090/lookup"
    assert lookup.adapter.wire.auth_header == "X-Gecit-Anahtar"
    assert lookup.adapter.wire.request_template == template


async def test_research_capture_follows_the_panel_switch(pod):
    from onvizit_api.booth_service import BoothService

    app, _ = pod
    booth = BoothService(app.state.services)
    assert await booth._research() == (False, 3650)
    c, h = await _operator(pod)
    async with aclosing(c):
        version = (await c.get("/admin/v1/settings")).json()["version"]
        assert (await _put(c, h, "research.enabled", True, version)).status_code == 200
    app.state.services.live._values = None  # the next read is at most 15 s later; the test does not wait
    assert await booth._research() == (True, 3650)


async def test_speech_probes_pass_on_what_they_found(pod):
    app, _ = pod
    detail = {
        "request": {"wire": "template", "fields": ["text"]},
        "response": {
            "status": 200,
            "content_type": "application/json",
            "kind": "base64",
            "audio_path": "audio",
        },
        "audio": {"format": "wav", "bytes": 32044, "duration_ms": 1000, "output": "mp3"},
    }
    _inference(
        app,
        {
            "/internal/endpoint-probe/tts_secondary": (
                200,
                {"ok": True, "code": None, "latency_ms": 9, "detail": detail},
            ),
            "/internal/endpoint-probe/stt": (
                200,
                {"ok": True, "code": None, "latency_ms": 5, "detail": "x" * 10},
            ),
        },
    )
    c, h = await _operator(pod)
    async with aclosing(c):
        second = (await c.post("/admin/v1/probe/tts_secondary", headers=h)).json()
        stt = (await c.post("/admin/v1/probe/stt", headers=h)).json()
    assert (second["target"], second["ok"], second["detail"]) == ("tts_secondary", True, detail)
    assert stt["ok"] and "detail" not in stt, "only an object is passed on"


async def test_the_deid_probe_follows_the_panel_settings(pod):
    app, _ = pod
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"deidentified_text": "Merhaba"})

    app.state.services.http = httpx.AsyncClient(transport=httpx.MockTransport(handle))
    c, h = await _operator(pod)
    async with aclosing(c):
        off = (await c.post("/admin/v1/probe/deid", headers=h)).json()
        assert (off["ok"], off["code"]) == (False, "not_configured") and not seen
        version = (await c.get("/admin/v1/settings")).json()["version"]
        url = "http://127.0.0.1:9100/deidentify"
        assert (await _put(c, h, "research.deid_url", url, version)).status_code == 200
        assert (await _put(c, h, "research.deid_mode", "json", version + 1)).status_code == 200
        on = (await c.post("/admin/v1/probe/deid", headers=h)).json()
    assert (on["ok"], on["detail"]["response"]["text_path"]) == (True, "deidentified_text")
    assert str(seen[0].url) == url
