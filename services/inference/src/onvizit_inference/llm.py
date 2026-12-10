"""OpenAI-compatible chat client (vLLM) with structured outputs.

Uses vLLM's ``structured_outputs`` extension: ``{"choice": [...]}`` for the ranker so it can only
emit one eligible id, ``{"json": schema}`` for extraction/planner/summary. Retries only on
connection failures and 502/503 (the request did not reach a model), never on timeouts.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any

import httpx

from onvizit_inference.registry import ResolvedLane


class LlmError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


@dataclass(frozen=True)
class LlmResult:
    text: str
    model: str
    finish_reason: str | None
    # Output tokens as the server counted them (vLLM ``usage.completion_tokens``), when reported.
    completion_tokens: int | None = None


class LlmClient:
    def __init__(self, client: httpx.AsyncClient) -> None:
        self._client = client

    async def chat(
        self,
        lane: ResolvedLane,
        messages: list[dict[str, str]],
        *,
        structured: dict[str, Any] | None = None,
        max_tokens: int = 512,
        timeout_s: float | None = None,
        retries: int = 1,
    ) -> LlmResult:
        body: dict[str, Any] = {
            "model": lane.config.model,
            "messages": messages,
            "temperature": 0.0,
            "max_tokens": max_tokens,
        }
        if structured is not None:
            body["structured_outputs"] = structured
        headers = {"Authorization": f"Bearer {lane.api_key}"} if lane.api_key else {}
        timeout = timeout_s if timeout_s is not None else lane.config.timeout_ms / 1000.0
        url = lane.base_url.rstrip("/") + "/chat/completions"
        attempt = 0
        while True:
            try:
                resp = await self._client.post(url, json=body, headers=headers, timeout=timeout)
            except httpx.TimeoutException as exc:
                raise LlmError("timeout") from exc
            except httpx.TransportError as exc:
                if attempt < retries:
                    attempt += 1
                    continue
                raise LlmError("unreachable") from exc
            if resp.status_code in (502, 503) and attempt < retries:
                attempt += 1
                continue
            break
        if resp.status_code != 200:
            raise LlmError(f"http_{resp.status_code}")
        try:
            data = resp.json()
            choice = data["choices"][0]
            usage = data.get("usage")
            tokens = usage.get("completion_tokens") if isinstance(usage, dict) else None
            return LlmResult(
                text=str(choice["message"]["content"] or ""),
                model=str(data.get("model", lane.config.model)),
                finish_reason=choice.get("finish_reason"),
                completion_tokens=tokens
                if isinstance(tokens, int) and not isinstance(tokens, bool)
                else None,
            )
        except (ValueError, KeyError, IndexError, TypeError) as exc:
            raise LlmError("bad_response") from exc


def parse_json_object(text: str) -> dict[str, Any] | None:
    try:
        value = json.loads(text)
    except ValueError:
        return None
    return value if isinstance(value, dict) else None
