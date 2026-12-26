"""A loopback chat-completions server that behaves like the hospital's vLLM-style model server, for tests.

What it does, as the on-site team measured it on the pod:

* It speaks the OpenAI chat fields only, and ``chat_template_kwargs`` (the site measured on 2026-12-23 that
  its server takes ``{"enable_thinking": false}`` there). A request with any other top-level field
  (``structured_outputs``, ``guided_json``, ...) is refused with 400, as a server that forbids extra fields
  does; ``strict_openai=True`` refuses ``chat_template_kwargs`` too (a server that knows only OpenAI's).
* ``model`` must be the served model name (404 otherwise, as vLLM answers); ``messages`` must be there.
* ``response_format`` ``json_object`` and ``json_schema`` (strict or not) are accepted. A schema with a
  keyword its guided decoding cannot compile (``uniqueItems``, ``format``, ...; vLLM's xgrammar backend) is
  refused with 400. In ``json_schema`` mode the answer is the bare JSON and must satisfy the schema (guided
  decoding guarantees that; a test answer that does not is a mistake in the test, answered with 500).
* Without a JSON mode the answer is wrapped in a ```json fence, as the model does on its own.
* Every answer takes ``latency_s`` (6 s, the model's time on the pod; or a time per request), and with
  ``max_concurrent`` only that many are worked on at once (the rest wait their turn, as on the pod).
* With ``honour_max_tokens`` an answer longer than the request's ``max_tokens`` (counted as four characters
  a token) is cut there and ends with ``finish_reason: length``, as a server cuts a runaway answer.

The test gives ``answer(body) -> object``: a dict or list (sent as JSON), or a string (a closed choice,
sent as the bare word, or as ``{"answer": word}`` when the schema asks for that object).
"""

from __future__ import annotations

import json
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from jsonschema import Draft202012Validator

#: The OpenAI chat-completions request fields the server knows.
KNOWN_FIELDS = frozenset(
    {
        "model",
        "messages",
        "temperature",
        "top_p",
        "max_tokens",
        "max_completion_tokens",
        "n",
        "stop",
        "stream",
        "stream_options",
        "seed",
        "presence_penalty",
        "frequency_penalty",
        "logprobs",
        "top_logprobs",
        "user",
        "response_format",
        "tools",
        "tool_choice",
        "parallel_tool_calls",
    }
)
#: What a vLLM-style server takes beyond the OpenAI fields (unless ``strict_openai``).
TEMPLATE_FIELDS = frozenset({"chat_template_kwargs"})
#: Keywords the guided-decoding backend cannot compile (vLLM, xgrammar backend).
UNSUPPORTED_SCHEMA_KEYWORDS = frozenset(
    {"uniqueItems", "contains", "minContains", "maxContains", "format", "multipleOf", "patternProperties"}
)


def _keywords(schema: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(schema, dict):
        for key, value in schema.items():
            if key == "properties" and isinstance(value, dict):
                for sub in value.values():
                    found |= _keywords(sub)
                continue
            found.add(key)
            found |= _keywords(value)
    elif isinstance(schema, list):
        for item in schema:
            found |= _keywords(item)
    return found


def _without(schema: Any, keywords: frozenset[str]) -> Any:
    if isinstance(schema, list):
        return [_without(item, keywords) for item in schema]
    if not isinstance(schema, dict):
        return schema
    out: dict[str, Any] = {}
    for key, value in schema.items():
        if key == "properties" and isinstance(value, dict):
            out[key] = {name: _without(sub, keywords) for name, sub in value.items()}
        elif key not in keywords:
            out[key] = _without(value, keywords)
    return out


def fence(text: str) -> str:
    return f"```json\n{text}\n```"


class VllmLikeServer:
    def __init__(
        self,
        answer: Callable[[dict[str, Any]], Any],
        *,
        model: str = "served-model",
        latency_s: float | Callable[[dict[str, Any]], float] = 6.0,
        max_concurrent: int | None = None,
        unenforced: frozenset[str] = frozenset(),
        honour_max_tokens: bool = False,
        strict_openai: bool = False,
    ) -> None:
        self.answer = answer
        self.known = KNOWN_FIELDS if strict_openai else KNOWN_FIELDS | TEMPLATE_FIELDS
        self.model = model
        #: Seconds per answer, or a function of the request (a lane's own time).
        self.latency_s = latency_s
        #: Answers worked on at once (a server with few slots queues the rest), None = no limit.
        self._slots = threading.BoundedSemaphore(max_concurrent) if max_concurrent else None
        #: Schema keywords its guided decoding takes but does not hold (``maxLength`` on some backends).
        self.unenforced = unenforced
        self.honour_max_tokens = honour_max_tokens
        self.requests: list[dict[str, Any]] = []
        self.statuses: list[int] = []
        self._lock = threading.Lock()
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:
                return

            def do_POST(self) -> None:
                raw = self.rfile.read(int(self.headers.get("content-length") or 0))
                try:
                    body = json.loads(raw)
                except ValueError:
                    body = None
                status, payload = outer.respond(self.path, body)
                with outer._lock:
                    outer.requests.append(body if isinstance(body, dict) else {})
                    outer.statuses.append(status)
                data = json.dumps(payload).encode()
                try:
                    self.send_response(status)
                    self.send_header("content-type", "application/json")
                    self.send_header("content-length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                except (BrokenPipeError, ConnectionResetError):
                    return

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._server.daemon_threads = True
        self._thread = threading.Thread(
            target=self._server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        )

    # ---- what the server answers
    def respond(self, path: str, body: Any) -> tuple[int, dict[str, Any]]:
        def error(status: int, message: str) -> tuple[int, dict[str, Any]]:
            return status, {"object": "error", "message": message, "type": "BadRequestError", "code": status}

        if not path.endswith("/chat/completions"):
            return error(404, "not found")
        if not isinstance(body, dict):
            return error(400, "body is not JSON")
        extra = sorted(set(body) - self.known)
        if extra:
            return error(400, f"Extra inputs are not permitted: {extra}")
        if body.get("model") != self.model:
            return error(404, "The model does not exist.")
        if not isinstance(body.get("messages"), list) or not body["messages"]:
            return error(400, "messages is required")
        fmt = body.get("response_format")
        schema: dict[str, Any] | None = None
        mode = "off"
        if fmt is not None:
            mode = fmt.get("type") if isinstance(fmt, dict) else None
            if mode == "json_schema":
                spec = fmt.get("json_schema") or {}
                schema = spec.get("schema")
                if not isinstance(schema, dict) or not spec.get("name"):
                    return error(400, "json_schema needs a name and a schema")
                if _keywords(schema) & UNSUPPORTED_SCHEMA_KEYWORDS:
                    return error(400, "The provided JSON schema contains features not supported by xgrammar.")
            elif mode not in ("json_object", "text"):
                return error(400, "unknown response_format type")
        delay = self.latency_s(body) if callable(self.latency_s) else self.latency_s
        if self._slots is not None:
            with self._slots:
                time.sleep(delay)
        else:
            time.sleep(delay)
        value = self.answer(body)
        if schema is not None and isinstance(value, str):
            props = list(schema.get("properties") or {})
            if len(props) == 1:
                value = {props[0]: value}
        text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
        budget = body.get("max_tokens")
        cut = self.honour_max_tokens and isinstance(budget, int) and len(text) > 4 * budget
        held = _without(schema, self.unenforced) if schema is not None else None
        if held is not None and not cut and not Draft202012Validator(held).is_valid(value):
            return error(500, "test answer does not satisfy the schema the request asked for")
        if cut:
            text = text[: 4 * budget]
        if mode in ("off", "text") and not isinstance(value, str) and not cut:
            text = fence(text)
        tokens = budget if cut else max(1, len(text) // 4)
        return 200, {
            "id": "cmpl-1",
            "object": "chat.completion",
            "model": self.model,
            "choices": [
                {
                    "index": 0,
                    "message": {"role": "assistant", "content": text},
                    "finish_reason": "length" if cut else "stop",
                }
            ],
            "usage": {"prompt_tokens": 100, "completion_tokens": tokens, "total_tokens": 100 + tokens},
        }

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def start(self) -> VllmLikeServer:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()
        self._thread.join(timeout=5)
