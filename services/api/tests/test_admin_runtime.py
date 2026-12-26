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


async def test_test_et_asks_the_appointment_service_for_its_health_without_a_number_and_is_audited(
    db_url, tmp_path, issuer, inference, raw_dsn
):
    """Site N1: "Test et" asks the appointment service's GET /health (no T.C. number, no body); the
    lookups the booth makes in this process are on the api's "appointments" row of "Bağlantılar"; every
    probe writes an ``endpoint.probed`` audit row."""
    from onvizit_obs import SafeError

    from onvizit_api.app import create_app
    from tests.conftest import make_settings
    from tests.engine_double import ProtocolEngineDouble, RegistryDouble
    from tests.stubs import network
    from tests.test_local_auth import Clock

    seen: list[httpx.Request] = []
    net = network(issuer, inference)

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.port == 8090:
            seen.append(request)
            if request.url.path == "/health":
                return httpx.Response(200, json={"status": "ok"})
            return httpx.Response(404)  # no appointment for the number
        return await net._transport.handle_async_request(request)

    app = create_app(
        make_settings(db_url, tmp_path, deployment="onprem", keycloak_admin_client_id=""),
        engine=ProtocolEngineDouble(),
        registry=RegistryDouble(),
        http_transport=httpx.MockTransport(handler),
        telemetry=False,
    )
    app.state.test_inference = inference
    clock = Clock()
    app.state.services.local_auth.clock = clock
    app.state.services.local_auth.throttle.clock = clock
    pod = (app, clock)
    try:
        c, h = await _operator(pod)
        async with aclosing(c):
            version = (await c.get("/admin/v1/settings")).json()["version"]
            await _put(c, h, "appointments.adapter", "http", version)
            await _put(c, h, "appointments.url", "http://127.0.0.1:8090/lookup", version + 1)
            r = (await c.post("/admin/v1/probe/appointments", headers=h)).json()
            assert (r["ok"], r["code"], r["via"]) == (True, None, "health")
            assert [(q.method, q.url.path, q.content) for q in seen] == [("GET", "/health", b"")]
            # A booth lookup in this process: on the appointments row; the probe is not (an active
            # check is kept out of the traffic statistics).
            with pytest.raises(SafeError):  # no appointment: the route's closed "no result"
                await app.state.services.lookup.lookup("kiosk-1", "10000000146")
            rows = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()
    appt = next(e for e in rows if (e["service"], e["endpoint"]) == ("api", "appointments"))
    assert appt["calls_1h"] == 1 and {c["route"] for c in appt["recent"]} == {"POST /lookup"}
    assert "10000000146" not in json.dumps(appt)
    audited = await _rows(
        raw_dsn, "SELECT target_id, details::text AS d FROM audit_log WHERE action = 'endpoint.probed'"
    )
    assert [a["target_id"] for a in audited] == ["appointments"]
    assert json.loads(audited[0]["d"])["via"] == "health" and json.loads(audited[0]["d"])["ok"] is True


async def test_a_service_without_a_health_route_is_asked_the_lookup_without_a_number(pod):
    """The test network answers 404 to /health: the lookup request without a number decides."""
    c, h = await _operator(pod)
    async with aclosing(c):
        version = (await c.get("/admin/v1/settings")).json()["version"]
        await _put(c, h, "appointments.adapter", "http", version)
        await _put(c, h, "appointments.url", "http://127.0.0.1:8090/lookup", version + 1)
        r = (await c.post("/admin/v1/probe/appointments", headers=h)).json()
        assert (r["ok"], r["via"]) == (True, "lookup")
        ready = (await c.post("/admin/v1/probe/inference", headers=h)).json()
    assert ready["target"] == "inference" and ready["code"] in (None, "http_4xx")


async def test_the_home_page_reads_the_installed_version_and_nothing_else(pod):
    """Genel bakış (on-site spec C6): the release's version, its build and when this process started."""
    c, _ = await _operator(pod)
    async with aclosing(c):
        r = await c.get("/admin/v1/about")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    body = r.json()
    assert set(body) == {"version", "commit", "deployment", "started_at"}
    assert body["version"] and body["deployment"] == "onprem" and body["started_at"].endswith("Z")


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


async def test_what_is_off_on_this_install_says_so_on_the_api_rows(pod):
    """Site N5: the WHO map with ICD off, a time-stamping service never set and de-identification off
    are marked with a closed reason, never left as "Çağrı yok"."""
    _inference(pod[0], {"/internal/telemetry": (200, {"endpoints": []})})
    c, h = await _operator(pod)
    async with aclosing(c):
        rows = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
        notes = {e["endpoint"]: e.get("availability") for e in rows if e["service"] == "api"}
        assert notes["who_map"] == {"mode": "off", "reason": "icd_disabled"}
        assert notes["tsa"] == {"mode": "not_configured", "reason": "tsa_not_set"}
        assert notes["deid"] == {"mode": "off", "reason": "deid_off"}
        assert notes["appointments"] is None and notes["database"] is None
        version = (await c.get("/admin/v1/settings")).json()["version"]
        assert (
            await _put(c, h, "research.deid_url", "http://127.0.0.1:8095/deid", version)
        ).status_code == 200
        assert (await _put(c, h, "research.deid_mode", "json", version + 1)).status_code == 200
        rows = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
    assert next(e for e in rows if e["endpoint"] == "deid").get("availability") is None


async def test_a_core_endpoint_down_for_more_than_five_minutes_is_an_outage(pod):
    """Site N7: the hospital's model service refused connections for 45 minutes. Its row says since when
    and for how long; the alerts list it (the red banner of every page); a short failure is no outage."""
    app = pod[0]
    model = {
        "endpoint": "model",
        "state": "down",
        "down_since": "2026-12-22T23:56:36Z",
        "down_for_s": 2700,
        "down_code": "unreachable",
        "calls_1h": 59,
        "recent": [],
    }
    stt = {"endpoint": "stt", "state": "down", "down_since": "x", "down_for_s": 120, "down_code": "timeout"}
    hf = {"endpoint": "higgsfield", "state": "down", "down_for_s": 9000, "down_code": "denied"}
    _inference(app, {"/internal/telemetry": (200, {"endpoints": [model, stt, hf]})})
    c, _ = await _operator(pod)
    async with aclosing(c):
        rows = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
        alerts = (await c.get("/admin/v1/telemetry/alerts")).json()
    row = next(e for e in rows if e["endpoint"] == "model")
    assert (row["down_since"], row["down_for_s"], row["down_code"]) == (
        "2026-12-22T23:56:36Z",
        2700,
        "unreachable",
    )
    assert alerts == {
        "outages": [
            {"endpoint": "model", "code": "unreachable", "since": "2026-12-22T23:56:36Z", "for_s": 2700}
        ]
    }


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


async def test_the_backfill_progress_is_read_by_the_panel(pod):
    """Site N7: counts only; nothing waits on a fresh pod."""
    c, _ = await _operator(pod)
    async with aclosing(c):
        r = await c.get("/admin/v1/telemetry/backfill")
    assert r.status_code == 200 and r.headers["cache-control"] == "no-store"
    assert r.json() == {"pending": 0, "skipped": 0, "done": 0, "last_round_at": None, "last_outcome": "none"}


async def test_a_refused_health_route_falls_back_to_the_lookup_and_the_probe_is_not_traffic(
    db_url, tmp_path, issuer, inference
):
    """P0 (site, confirmed): the hospital's /health refused the key (401) while the lookups take it (a
    real lookup of a made-up number answered 404 "no result"). "Test et" asks the lookup without a number,
    reports ``health_status`` 401 beside its own result (the panel: the health path does not take the
    key), none of its calls is traffic, and the real lookup's 404 "no result" keeps the row healthy."""
    from onvizit_obs import SafeError

    from onvizit_api.app import create_app
    from tests.conftest import make_settings
    from tests.engine_double import ProtocolEngineDouble, RegistryDouble
    from tests.stubs import network
    from tests.test_local_auth import Clock

    seen: list[httpx.Request] = []
    net = network(issuer, inference)

    async def handler(request: httpx.Request) -> httpx.Response:
        if request.url.port == 8090:
            seen.append(request)
            return httpx.Response(401 if request.url.path == "/health" else 404)
        return await net._transport.handle_async_request(request)

    app = create_app(
        make_settings(db_url, tmp_path, deployment="onprem", keycloak_admin_client_id=""),
        engine=ProtocolEngineDouble(),
        registry=RegistryDouble(),
        http_transport=httpx.MockTransport(handler),
        telemetry=False,
    )
    app.state.test_inference = inference
    clock = Clock()
    app.state.services.local_auth.clock = clock
    app.state.services.local_auth.throttle.clock = clock
    try:
        c, h = await _operator((app, clock))
        async with aclosing(c):
            version = (await c.get("/admin/v1/settings")).json()["version"]
            await _put(c, h, "appointments.adapter", "http", version)
            await _put(c, h, "appointments.url", "http://127.0.0.1:8090/lookup", version + 1)
            r = (await c.post("/admin/v1/probe/appointments", headers=h)).json()
            probed = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
            with pytest.raises(SafeError) as no_result:  # a real lookup: no appointment for the number
                await app.state.services.lookup.lookup("kiosk-1", "10000000146")
            rows = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
    finally:
        await app.state.services.db_engine.dispose()
        await net.aclose()
    assert (r["ok"], r["code"], r["via"], r["health_status"]) == (True, None, "lookup", 401)
    assert [q.url.path for q in seen] == ["/health", "/lookup", "/lookup"]
    appt = next(e for e in probed if (e["service"], e["endpoint"]) == ("api", "appointments"))
    assert (appt["state"], appt["calls_24h"], appt["recent"]) == ("unknown", 0, [])
    assert appt["last_error_code"] is None
    assert no_result.value.code == "lookup_no_result"
    appt = next(e for e in rows if (e["service"], e["endpoint"]) == ("api", "appointments"))
    assert (appt["state"], appt["calls_24h"], appt["error_rate_24h"]) == ("up", 1, 0.0)
    assert appt["last_error_code"] is None and appt["recent"][0]["status"] == "404"


async def test_the_endpoint_history_survives_a_restart_with_its_outage_start(pod, raw_dsn):
    """The model has refused connections since 02:56. After a restart (a new run, nothing in memory) the
    row keeps its last success, its outage start and the 24 hourly bars from the store; the outage log
    lists it; the first success after it closes it."""
    from datetime import UTC, datetime, timedelta

    from onvizit_api import endpoint_history

    app = pod[0]
    now = datetime.now(UTC).replace(microsecond=0)
    hour = now.replace(minute=0, second=0)
    since = now - timedelta(hours=6, minutes=54)
    ok_at = since - timedelta(minutes=1)
    model = {
        "endpoint": "model",
        "state": "down",
        "down_since": endpoint_history.iso(since),
        "down_for_s": int((now - since).total_seconds()),
        "down_code": "denied",
        "last_success_at": endpoint_history.iso(ok_at),
        "last_error_at": endpoint_history.iso(now),
        "last_error_code": "denied",
        "calls_1h": 40,
        "calls_24h": 300,
        "recent": [],
        "hourly": [
            {"hour": endpoint_history.iso(hour - timedelta(hours=2)), "ok": 0, "bad": 30, "client_error": 0},
            {"hour": endpoint_history.iso(hour), "ok": 0, "bad": 40, "client_error": 0, "disabled": 0},
        ],
    }
    _inference(app, {"/internal/telemetry": (200, {"endpoints": [model], "boot": "run1", "started_at": 1})})
    c, _ = await _operator(pod)
    async with aclosing(c):
        first = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
        # A restart of the speech service: a new run, nothing in memory yet.
        fresh = {"endpoint": "model", "state": "unknown", "calls_1h": 0, "calls_24h": 0, "recent": []}
        fresh["hourly"] = [{"hour": endpoint_history.iso(hour), "ok": 0, "bad": 5, "client_error": 0}]
        _inference(app, {"/internal/telemetry": (200, {"endpoints": [fresh], "boot": "run2"})})
        after = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
        log = (await c.get("/admin/v1/telemetry/incidents")).json()["incidents"]
        # The model answers again.
        back = fresh | {"state": "up", "last_success_at": endpoint_history.iso(now), "hourly": []}
        _inference(app, {"/internal/telemetry": (200, {"endpoints": [back], "boot": "run2"})})
        healed = (await c.get("/admin/v1/telemetry/endpoints")).json()["endpoints"]
        closed = (await c.get("/admin/v1/telemetry/incidents")).json()["incidents"]
    row = next(e for e in first if e["endpoint"] == "model")
    assert len(row["hours"]) == 24 and row["hours"][-1]["bad"] == 40 and row["hours"][-3]["bad"] == 30
    assert row["hours"][0]["ok"] == row["hours"][0]["bad"] == 0  # no calls: the grey bar
    row = next(e for e in after if e["endpoint"] == "model")
    assert row["down_since"] == endpoint_history.iso(since) and row["down_code"] == "denied"
    assert row["last_success_at"] == endpoint_history.iso(ok_at)
    assert row["hours"][-1]["bad"] == 45 and row["calls_24h"] == 75  # both runs of the hour add up
    assert row["error_rate_24h"] == 1.0
    assert log == [
        {"service": "inference", "endpoint": "model", "started_at": endpoint_history.iso(since),
         "ended_at": None, "code": "denied"}
    ]  # fmt: skip
    row = next(e for e in healed if e["endpoint"] == "model")
    assert row["down_since"] is None and row["last_success_at"] == endpoint_history.iso(now)
    assert closed[0]["ended_at"] == endpoint_history.iso(now)
    stored = await _rows(
        raw_dsn, "SELECT endpoint, down_since FROM endpoint_state WHERE endpoint = 'inference:model'"
    )
    assert stored[0]["down_since"] is None
