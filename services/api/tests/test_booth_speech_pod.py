"""The booth speaks on the pod (on-site report, kit gf29989b003: "no voice at all").

In the cloud the patient web server answers ``POST /api/v1/tts`` and ``GET /api/v1/clips/<sha>.mp3`` itself;
on the pod the booth is a static export and the gateway hands every ``/api/v1/**`` call to this api, which
had neither route. Three checks keep the two sides together:

- every address the booth's client (``apps/patient-web/src/lib/api.ts``) calls, and the clip addresses the
  services answer with, is a route of the api in the on-prem profile and passes the booth gateway;
- ``POST /api/v1/tts`` speaks for the session of the booth cookie and refuses without one;
- end to end: a question of a real visit is spoken by the real speech service through the hospital's own
  http text-to-speech endpoint (a stub here), and its clip is served to the booth through the api.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from onvizit_devtools.identities import IdentityGenerator

from tests.pod import PodInference, case

pytestmark = pytest.mark.integration

REPO = Path(__file__).resolve().parents[3]
CLIENT = REPO / "apps" / "patient-web" / "src" / "lib" / "api.ts"
#: Addresses the booth plays that come from the services' answers, not from the client file.
ANSWERED = [("GET", "/api/v1/clips/{x}"), ("GET", "/api/v1/booth/phrase-clips/{x}")]
_CALL = re.compile(r"(?:request\(fetcher,|fetcher\(apiUrl\(|wsUrl\()\s*`([^`]+)`")
_EXPR = re.compile(r"\$\{[^}]+\}")
_NEXT = re.compile(r"\n    (?:/\*\*|[A-Za-z]+: )")


def client_calls() -> list[tuple[str, str]]:
    """(method, path with ``{x}`` for every variable part) of each call in the booth's api client."""
    text = CLIENT.read_text(encoding="utf-8")
    found = list(_CALL.finditer(text))
    out: list[tuple[str, str]] = []
    for n, m in enumerate(found):
        end = found[n + 1].start() if n + 1 < len(found) else len(text)
        rest = text[m.end() : end]
        statement = _NEXT.split(rest, 1)[0]  # up to the next property of the client object
        template = m.group(1).replace("${API_PREFIX}", "/api/v1").replace("${s(id)}", "/api/v1/sessions/{x}")
        path = _EXPR.sub("{x}", template).split("?", 1)[0]
        if m.group(0).startswith("wsUrl"):
            method = "WS"
        elif 'method: "PUT"' in statement:
            method = "PUT"
        elif "post(" in statement or 'method: "POST"' in statement:
            method = "POST"
        else:
            method = "GET"
        out.append((method, path))
    return out


def _pattern(route_path: str) -> re.Pattern[str]:
    parts = [r"[^/]+" if p.startswith("{") else re.escape(p) for p in route_path.split("/")]
    return re.compile("^" + "/".join(parts) + "$")


def _walk(routes: Any, prefix: str = "") -> list[tuple[set[str], str]]:
    """(methods, full path) of every route, through included routers (``WS`` for a WebSocket)."""
    out: list[tuple[set[str], str]] = []
    for r in routes:
        if hasattr(r, "original_router"):  # an included router (FastAPI 0.12x)
            out += _walk(r.original_router.routes, prefix + r.include_context.prefix)
        elif hasattr(r, "path"):
            out.append((set(getattr(r, "methods", None) or {"WS"}), prefix + r.path))
    return out


def api_routes(app: Any) -> list[tuple[set[str], re.Pattern[str]]]:
    """The OpenAPI paths and methods of the app, and its WebSocket routes (which OpenAPI leaves out)."""
    routes = [({m.upper() for m in ops}, _pattern(path)) for path, ops in app.openapi()["paths"].items()]
    routes += [({"WS"}, _pattern(path)) for methods, path in _walk(app.routes) if methods == {"WS"}]
    return routes


def test_the_client_file_is_read():
    calls = client_calls()
    assert ("POST", "/api/v1/tts") in calls and ("WS", "/api/v1/sessions/{x}/stt") in calls
    assert ("PUT", "/api/v1/sessions/{x}/answers/{x}") in calls and (
        "GET",
        "/api/v1/booth/languages",
    ) in calls
    assert len(calls) > 30


async def test_every_address_the_booth_calls_is_an_api_route_on_the_pod(app_factory):
    from onvizit_gateway.config import DEFAULT_PREFIXES
    from onvizit_gateway.proxy import forwardable_path

    app = app_factory(deployment="onprem", keycloak_admin_client_id="")
    routes = api_routes(app)
    sample = "s0"
    missing = []
    for method, path in [*client_calls(), *ANSWERED]:
        concrete = path.replace("{x}", sample)
        assert any(concrete.startswith(p) for p in DEFAULT_PREFIXES["booth"]), path
        assert forwardable_path(concrete), path
        if not any(method in methods and pattern.match(concrete) for methods, pattern in routes):
            missing.append(f"{method} {path}")
    assert missing == [], f"the booth calls addresses the pod's api does not answer: {missing}"


# --- the routes ---------------------------------------------------------------------------------------------


async def test_booth_tts_speaks_for_the_cookie_session_and_refuses_without_one(pod_factory):
    pod = pod_factory(case(IdentityGenerator(seed=7), "dahiliye", age=40, sex="K"))
    anonymous = httpx.AsyncClient(transport=pod.client._transport, base_url=str(pod.client.base_url))
    async with anonymous:
        r = await anonymous.post("/api/v1/tts", json={"text_tr": "Merhaba"})
        assert r.status_code == 401
        assert (await anonymous.get(f"/api/v1/clips/{'a' * 64}.mp3")).status_code == 401
    sid, _ = await pod.begin(pod.stub.cases[0].person.tc)
    text = _question_text(await pod.narrate(sid))
    r = await pod.client.post("/api/v1/tts", json={"text_tr": text})
    assert r.status_code == 200, r.text
    assert r.json()["clip_url"].startswith("/api/v1/clips/")
    assert pod.app.state.test_inference.tts_requests[-1]["text_tr"] == text
    assert (await pod.client.get("/api/v1/clips/not-a-clip.mp3")).status_code == 404
    assert sid


def _question_text(state: dict[str, Any]) -> str:
    question = state.get("question") or {}
    text = question.get("text_tr") or question.get("text")
    assert isinstance(text, str) and text, state.get("question")
    return text


# --- end to end with the real speech service ----------------------------------------------------------------

TTS_STUB = "http://127.0.0.1:8792/v1/audio/speech"
MP3 = b"ID3\x04\x00" + b"\x00" * 64
TOKEN = "inf"


class RealSpeech(PodInference):
    """The pod's inference double, except that speech goes to the real speech service (services/inference
    built with ``tts.adapter = http``), which calls the hospital's endpoint (a stub)."""

    speech: Any = None

    async def handle(self, request: httpx.Request) -> httpx.Response:
        if request.url.path == "/tts" or request.url.path.startswith("/clips/"):
            transport = httpx.ASGITransport(app=self.speech)
            async with httpx.AsyncClient(transport=transport, base_url="http://inference.test") as c:
                return await c.request(
                    request.method,
                    request.url.path,
                    content=request.content,
                    headers={k: v for k, v in request.headers.items() if k.lower() != "host"},
                )
        return await super().handle(request)


def _speech_service(tmp_path: Path, **extra: Any) -> Any:
    from onvizit_inference.app import create_app as speech_app
    from onvizit_inference.config import Settings as SpeechSettings

    settings = SpeechSettings(
        deployment="onprem",
        api_base_url="http://127.0.0.1:9",
        internal_token="out",
        internal_tokens={"api": TOKEN},
        elevenlabs_api_key="",
        tts_adapter="http",
        tts_url=TTS_STUB,
        tts_wire="audio_speech",
        clip_store="fs",
        clip_fs_root=str(tmp_path / "speech-clips"),
        gpu_state_path=str(tmp_path / "gpu-state.json"),
        **extra,
    )
    return speech_app(settings, run_gpu_loop=False, spoken=lambda text: text)


async def test_a_question_is_spoken_by_the_hospital_endpoint_and_played_through_the_api(
    pod_factory, tmp_path
):
    double = RealSpeech()
    double.speech = _speech_service(tmp_path)
    pod = pod_factory(case(IdentityGenerator(seed=11), "dahiliye", age=52, sex="M"), inference=double)
    with respx.mock(assert_all_called=False) as router:
        hospital = router.post(TTS_STUB).mock(
            return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        )
        elevenlabs = router.route(host="api.elevenlabs.io").mock(return_value=httpx.Response(500))
        # The speech service asks the api for its model registry: not there in this test (it falls back).
        router.route(host="127.0.0.1", port=9).mock(return_value=httpx.Response(503))
        sid, _ = await pod.begin(pod.stub.cases[0].person.tc)
        text = _question_text(await pod.narrate(sid))
        r = await pod.client.post(f"/api/v1/sessions/{sid}/tts", json={"text_tr": text})
        assert r.status_code == 200, r.text
        booth = await pod.client.post("/api/v1/tts", json={"text_tr": text})
        assert booth.status_code == 200 and booth.json()["clip_url"] == r.json()["clip_url"]
        clip = await pod.client.get(r.json()["clip_url"])
        assert clip.status_code == 200, clip.text
        assert clip.content == MP3 and clip.headers["content-type"] == "audio/mpeg"
        # WebKit (Safari, iOS) plays an audio element only from a server that answers Range with 206.
        assert clip.headers["accept-ranges"] == "bytes"
        assert clip.headers["content-length"] == str(len(MP3))
        part = await pod.client.get(r.json()["clip_url"], headers={"Range": "bytes=0-1"})
        assert part.status_code == 206 and part.content == MP3[:2]
        assert part.headers["content-range"] == f"bytes 0-1/{len(MP3)}"
        assert part.headers["content-length"] == "2"
        open_end = await pod.client.get(r.json()["clip_url"], headers={"Range": "bytes=10-"})
        assert open_end.status_code == 206 and open_end.content == MP3[10:]
        suffix = await pod.client.get(r.json()["clip_url"], headers={"Range": "bytes=-4"})
        assert suffix.status_code == 206 and suffix.content == MP3[-4:]
        past = await pod.client.get(r.json()["clip_url"], headers={"Range": f"bytes={len(MP3)}-"})
        assert past.status_code == 416 and past.headers["content-range"] == f"bytes */{len(MP3)}"
        missing = await pod.client.get(f"/api/v1/clips/{'b' * 64}.mp3")
        assert missing.status_code == 404 and "clip_not_found" in missing.text
        assert hospital.call_count == 1 and elevenlabs.call_count == 0
        sent = hospital.calls[0].request
        assert sent.content and b'"input"' in sent.content


async def test_vivas_live_line_on_the_pod_is_hers_in_her_female_voice_through_the_api(pod_factory, tmp_path):
    """The booth's own speech path on the pod (the gateway hands ``/api/v1/**`` to this api): ``POST
    /api/v1/tts`` -> the speech service's ``/tts`` -> the hospital's endpoint. Owner decision 183: a host line
    with no clip is said in Viva's own female on-prem voice, and the booth is told it is hers; a voice the pod
    lists as male is never used for her (decision 164), and the line is then Vela's."""
    double = RealSpeech()
    double.speech = _speech_service(tmp_path, tts_voice_viva="viva-f")
    pod = pod_factory(case(IdentityGenerator(seed=13), "dahiliye", age=47, sex="K"), inference=double)
    with respx.mock(assert_all_called=False) as router:
        hospital = router.post(TTS_STUB).mock(
            return_value=httpx.Response(200, content=MP3, headers={"content-type": "audio/mpeg"})
        )
        router.route(host="api.elevenlabs.io").mock(return_value=httpx.Response(500))
        router.route(host="127.0.0.1", port=9).mock(return_value=httpx.Response(503))
        sid, _ = await pod.begin(pod.stub.cases[0].person.tc)
        text = _question_text(await pod.narrate(sid))
        said = await pod.client.post("/api/v1/tts", json={"text_tr": text})
        assert said.status_code == 200, said.text
        assert said.json()["speaker"] == "viva"
        assert json.loads(hospital.calls[-1].request.content)["voice"] == "viva-f"
        clip = await pod.client.get(said.json()["clip_url"])
        assert clip.status_code == 200 and clip.content == MP3
        # The pod lists her voice as male: it is refused for her, and the line is Vela's.
        double.speech.state.services.characters.apply(
            {"voices.on_prem_sexes": {"erkek-1": "male"}, "voices.viva.on_prem_voice": "erkek-1"}
        )
        other = await pod.client.post("/api/v1/tts", json={"text_tr": text + " Lütfen."})
        assert other.status_code == 200, other.text
        assert other.json()["speaker"] == "vela"
        # tts.strict_fields (on by default) sends no voice at all for the service's default one (Vela's here).
    assert all(json.loads(c.request.content).get("voice") != "erkek-1" for c in hospital.calls)
