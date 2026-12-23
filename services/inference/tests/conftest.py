from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx
from fastapi.testclient import TestClient
from onvizit_inference.app import create_app
from onvizit_inference.config import Settings

FIXTURES = Path(__file__).parent / "fixtures"
API = "http://api.internal:8000"
LLM = "https://llm.test.invalid/v1"
# Per-caller internal tokens (ONVIZIT_INTERNAL_TOKENS): the caller, and so its role, comes from the token.
TOKEN = "test-internal-token-api"  # noqa: S105
BFF_TOKEN = "test-internal-token-booth-bff"  # noqa: S105
METRICS_TOKEN = "test-internal-token-metrics"  # noqa: S105
OUTBOUND_TOKEN = "test-internal-token-inference"  # noqa: S105
AUTH = {"Authorization": f"Bearer {TOKEN}"}
BFF_AUTH = {"Authorization": f"Bearer {BFF_TOKEN}"}
METRICS_AUTH = {"Authorization": f"Bearer {METRICS_TOKEN}"}

_DIGITS = {
    "0": "sıfır",
    "1": "bir",
    "2": "iki",
    "3": "üç",
    "4": "dört",
    "5": "beş",
    "6": "altı",
    "7": "yedi",
    "8": "sekiz",
    "9": "dokuz",
}


def spoken_double(text: str) -> str:
    """Test double for onvizit_protocols.to_spoken_tr: spells each digit out."""
    return " ".join("".join(f" {_DIGITS[c]} " if c in _DIGITS else c for c in text).split())


def load_fixture(name: str) -> Any:
    return json.loads((FIXTURES / name).read_text(encoding="utf-8"))


#: The stand-in model name of these tests (never a real model's).
TEST_MODEL = "test-model-a"
#: Stand-in checkpoints of the managed GPU (ONVIZIT_GPU_CHECKPOINTS; never a real checkpoint).
TEST_CHECKPOINTS = {
    "int4": "test-org/test-model-int4@" + "0" * 40,
    "fp8": "test-org/test-model-fp8@" + "1" * 40,
}


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(
        llm_model=TEST_MODEL,
        api_base_url=API,
        internal_token=OUTBOUND_TOKEN,
        internal_tokens={"api": TOKEN, "booth_bff": BFF_TOKEN, "metrics": METRICS_TOKEN},
        llm_base_url=LLM,
        llm_api_key="llm-key",
        elevenlabs_api_key="el-key",
        clip_store="fs",
        clip_fs_root=str(tmp_path / "clips"),
        gpu_state_path=str(tmp_path / "gpu-state.json"),
        gpu_checkpoints=TEST_CHECKPOINTS,
        registry_ttl_s=60.0,
        # The plain text-to-speech route the provider mocks answer; test_voice_alignment_clips.py turns the
        # letter timing (``/with-timestamps``) on.
        tts_timestamps=False,
    )


@pytest.fixture
def router() -> respx.MockRouter:
    with respx.mock(assert_all_called=False) as r:
        r.post(f"{API}/internal/medlog").mock(return_value=httpx.Response(201, json={"ok": True}))
        r.get(f"{API}/internal/models").mock(return_value=httpx.Response(503))
        yield r


@pytest.fixture
def make_client(settings: Settings, router: respx.MockRouter):
    clients: list[TestClient] = []

    def _make(**overrides: Any) -> TestClient:
        kwargs = {
            k: overrides.pop(k) for k in list(overrides) if k in {"clip_store", "stt_connector", "spoken"}
        }
        kwargs.setdefault("spoken", spoken_double)
        app = create_app(replace(settings, **overrides), run_gpu_loop=False, **kwargs)
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield _make
    for c in clients:
        c.__exit__(None, None, None)


@pytest.fixture
def client(make_client) -> TestClient:
    return make_client()


def chat_response(content: str, model: str = TEST_MODEL) -> httpx.Response:
    return httpx.Response(
        200,
        json={
            "id": "cmpl-1",
            "model": model,
            "choices": [
                {"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}
            ],
        },
    )


def medlog_bodies(router: respx.MockRouter) -> list[dict[str, Any]]:
    return [json.loads(c.request.content) for c in router.calls if c.request.url.path == "/internal/medlog"]


def sent_schema(body: dict[str, Any]) -> dict[str, Any]:
    """The JSON schema a chat_completions request asked for (``response_format`` json_schema)."""
    return body["response_format"]["json_schema"]["schema"]


def sent_choices(body: dict[str, Any]) -> list[str] | None:
    """The closed choice a request asked for (``{"answer": <one of these>}``), or None."""
    fmt = body.get("response_format") or {}
    schema = (fmt.get("json_schema") or {}).get("schema") or {}
    answer = (schema.get("properties") or {}).get("answer")
    return (
        answer.get("enum") if isinstance(answer, dict) and list(schema["properties"]) == ["answer"] else None
    )


def llm_bodies(router: respx.MockRouter) -> list[dict[str, Any]]:
    return [
        json.loads(c.request.content)
        for c in router.calls
        if c.request.url.path.endswith("/chat/completions")
    ]
