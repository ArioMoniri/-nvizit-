"""A minimal Responses-style model server on loopback, for tests only.

It accepts ``POST <any path>/responses`` with ``{model, instructions, input}`` and answers from a
script of replies (then from ``default``). It records every request body and the highest number of
requests it served at the same time.
"""

from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class Reply:
    status: int = 200
    body: Any = None  # dict → JSON; str → sent as is (for malformed bodies)
    headers: dict[str, str] = field(default_factory=dict)
    delay_s: float = 0.0


def flat(text: str, **extra: Any) -> Reply:
    return Reply(body={"output_text": text, **extra})


def nested(*texts: str, **extra: Any) -> Reply:
    output: list[dict[str, Any]] = [{"type": "reasoning", "summary": [{"type": "summary_text", "text": "x"}]}]
    output.append(
        {"type": "message", "content": [{"type": "output_text", "text": t} for t in texts]},
    )
    return Reply(body={"output": output, **extra})


class FakeResponsesServer:
    def __init__(self) -> None:
        self.script: list[Reply] = []
        self.default: Reply = flat("ok")
        self.requests: list[dict[str, Any]] = []
        self.paths: list[str] = []
        self.max_in_flight = 0
        self._in_flight = 0
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # silence the default stderr access log
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("content-length") or 0)
                raw = self.rfile.read(length)
                with outer._lock:
                    outer._in_flight += 1
                    outer.max_in_flight = max(outer.max_in_flight, outer._in_flight)
                    outer.paths.append(self.path)
                    try:
                        outer.requests.append(json.loads(raw))
                    except ValueError:
                        outer.requests.append({"_unparsable": True})
                    reply = outer.script.pop(0) if outer.script else outer.default
                try:
                    if reply.delay_s:
                        time.sleep(reply.delay_s)
                    payload = (
                        reply.body.encode()
                        if isinstance(reply.body, str)
                        else json.dumps(reply.body).encode()
                    )
                    self.send_response(reply.status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(payload)))
                    for k, v in reply.headers.items():
                        self.send_header(k, v)
                    self.end_headers()
                    self.wfile.write(payload)
                except (BrokenPipeError, ConnectionResetError):
                    return  # the client gave up (timeout tests)
                finally:
                    with outer._lock:
                        outer._in_flight -= 1

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def start(self) -> FakeResponsesServer:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
