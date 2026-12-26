"""inference.log in the real launch mode (on-site report: no lines for an hour while the service was busy).

The pod runs the service as ``onvizitctl run`` does: the supervisor (``onvizit_ctl.supervisor``) starts
``python -m uvicorn onvizit_inference.app:create_app --factory`` with stdout and stderr piped into the
rotated ``<log>/inference.log``. Here the same supervisor starts the same command against a stand-in
model server; a model probe and a catalogue render must write their lines, formatted and filtered, into
that file. The modules' own loggers (``onvizit_inference.*``) used to reach only Python's last-resort
handler: no INFO line, and warnings bare, without time, level or redaction.
"""

from __future__ import annotations

import json
import socket
import sys
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

supervisor = pytest.importorskip("onvizit_ctl.supervisor")

TOKEN = "launch-test-token-api"  # noqa: S105


class _Model(BaseHTTPRequestHandler):
    """A chat-completions endpoint that answers every call with a small JSON object."""

    def do_POST(self) -> None:  # noqa: N802 - the http.server hook
        self.rfile.read(int(self.headers.get("content-length", 0)))
        body = json.dumps(
            {
                "id": "x",
                "model": "m",
                "choices": [{"index": 0, "message": {"role": "assistant", "content": '{"ok": true}'}}],
                "usage": {"completion_tokens": 3},
            }
        ).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_: object) -> None:
        return


def _port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _post(url: str, body: dict[str, object]) -> dict[str, object]:
    req = urllib.request.Request(  # noqa: S310 - a loopback address of this test
        url,
        method="POST",
        data=json.dumps(body).encode(),
        headers={"Authorization": f"Bearer {TOKEN}", "content-type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
        return json.loads(resp.read())


def test_a_model_call_and_a_render_write_their_lines_into_inference_log(tmp_path: Path) -> None:
    model = ThreadingHTTPServer(("127.0.0.1", 0), _Model)
    threading.Thread(target=model.serve_forever, daemon=True).start()
    port = _port()
    env = {
        "ONVIZIT_DEPLOYMENT": "onprem",
        "ONVIZIT_ENV": "dev",
        "ONVIZIT_INTERNAL_TOKEN": "out",
        "ONVIZIT_INTERNAL_TOKENS": f"api={TOKEN}",
        "ONVIZIT_API_BASE_URL": "http://127.0.0.1:9",
        "ONVIZIT_CLIP_STORE": "fs",
        "ONVIZIT_CLIP_FS_ROOT": str(tmp_path / "clips"),
        "ONVIZIT_GPU_STATE_PATH": str(tmp_path / "gpu-state.json"),
        "ONVIZIT_LLM_BASE_URL": f"http://127.0.0.1:{model.server_address[1]}",
        "ONVIZIT_LLM_PROVIDER": "openai_compatible",
        # No model name is built in (the model guard): without one the probe makes no call at all.
        "ONVIZIT_LLM_MODEL": "test-model-a",
        "ONVIZIT_TTS_ADAPTER": "fake",
        "ONVIZIT_STT_ADAPTER": "fake",
    }
    argv = (
        sys.executable, "-m", "uvicorn", "onvizit_inference.app:create_app", "--factory",
        "--host", "127.0.0.1", "--port", str(port),
        "--no-proxy-headers", "--no-server-header", "--no-access-log",
    )  # fmt: skip
    sup = supervisor.Supervisor(
        [supervisor.Program("inference", argv, env=env)], run_dir=tmp_path / "run", log_dir=tmp_path / "log"
    )
    runner = threading.Thread(target=sup.run, daemon=True)
    runner.start()
    base = f"http://127.0.0.1:{port}"
    try:
        for _ in range(200):
            try:
                urllib.request.urlopen(f"{base}/healthz", timeout=1)  # noqa: S310
                break
            except OSError:
                time.sleep(0.2)
        assert _post(f"{base}/internal/endpoint-probe/model", {})["ok"] is True
        render = {"kind": "voice", "provider": "on_prem", "text": "Merhaba", "language": "tr"}
        _post(f"{base}/internal/media/render", render)
        log = tmp_path / "log" / "inference.log"
        text = ""
        for _ in range(50):  # the supervisor's pump writes the piped lines as they come
            text = log.read_text(encoding="utf-8") if log.exists() else ""
            if "model_call" in text and "media_render" in text:
                break
            time.sleep(0.1)
    finally:
        sup.request_stop()
        runner.join(30)
        model.shutdown()
    lines = text.splitlines()
    call = next(line for line in lines if " model_call " in f"{line} ")
    assert " INFO onvizit.inference.model model_call " in call and "http_status=200" in call
    assert any(" onvizit.inference media_render " in line and "kind=voice" in line for line in lines)
    assert any(" endpoint_probe " in line and "target=model" in line for line in lines)
    # A module logger's line (the settings pull, with no api here) is formatted like every other line.
    pulled = [line for line in lines if "runtime_settings_pull_failed" in line]
    assert pulled and all(" onvizit_inference.runtime_settings " in line for line in pulled)
    assert "Merhaba" not in text
