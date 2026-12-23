"""The pod's speech path for the static e2e (#443): the real inference STT relay with the on-prem ``http``
adapter, in front of the loopback speech-to-text stand-in (``onvizit_devtools.stt``), as the pod runs it
(``stt.adapter = http``, ``stt.mode = buffered``, ``stt.wire = multipart``).

Run from the repository root: ``.venv/bin/python apps/patient-web/tests/static/onprem_stt.py <transcript>``.
Prints one JSON line ``{"relay": "ws://127.0.0.1:<port>/internal/stt", "token": ..., "stt": <base>}`` once
both listen, then serves until stdin closes. Every utterance the relay posts is answered with
``<transcript>``; ``GET <stt>/__received`` gives how many were posted. Loopback only, no outside service.
"""

from __future__ import annotations

import json
import socket
import sys
import tempfile
import threading
from dataclasses import replace

import onvizit_devtools.stt as stand_in
import uvicorn
from onvizit_devtools.server import StubServer
from onvizit_inference.app import create_app
from onvizit_inference.config import Settings
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.routing import Route

TOKEN = "e2e-internal-token-api"  # noqa: S105 (a loopback test token)


class PodStt(stand_in.SttStub):
    """The stand-in, plus the api's two internal routes the relay calls (MEDLOG, the model registry)."""

    def routes(self):  # type: ignore[no-untyped-def]
        async def medlog(_: Request) -> Response:
            return JSONResponse({"ok": True}, status_code=201)

        async def models(_: Request) -> Response:
            return JSONResponse({}, status_code=503)

        async def received(_: Request) -> Response:
            return JSONResponse({"posts": len(self.received)})

        return [
            *super().routes(),
            Route("/internal/medlog", medlog, methods=["POST"]),
            Route("/internal/models", models, methods=["GET"]),
            Route("/__received", received, methods=["GET"]),
        ]


def main() -> None:
    stand_in.DEFAULT_TRANSCRIPT = sys.argv[1] if len(sys.argv) > 1 else "evet"
    clips = tempfile.mkdtemp(prefix="onvizit-e2e-clips-")
    with StubServer(PodStt()) as stt:
        settings = Settings(
            llm_model="e2e-model",
            api_base_url=stt.base_url,
            internal_token="e2e-internal-token-inference",  # noqa: S106
            internal_tokens={"api": TOKEN},
            llm_base_url="http://127.0.0.1:9/v1",
            clip_store="fs",
            clip_fs_root=clips,
            gpu_state_path=f"{clips}/gpu-state.json",
        )
        settings = replace(
            settings,
            stt_adapter="http",
            stt_url=stt.base_url + stand_in.TRANSCRIPTIONS_PATH,
            stt_mode="buffered",
            stt_wire="multipart",
            stt_silence_commit_ms=700,
        )
        app = create_app(settings, run_gpu_loop=False)
        sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(uvicorn.Config(app, log_level="warning", access_log=False, ws="auto"))
        thread = threading.Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        while not server.started:
            threading.Event().wait(0.05)
        print(
            json.dumps({"relay": f"ws://127.0.0.1:{port}/internal/stt", "token": TOKEN, "stt": stt.base_url}),
            flush=True,
        )
        sys.stdin.read()
        server.should_exit = True
        thread.join(5)


if __name__ == "__main__":
    main()
