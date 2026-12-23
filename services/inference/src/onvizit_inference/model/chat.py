"""Provider ``openai_compatible`` behind the seam: the existing chat client, used as it is."""

from __future__ import annotations

from typing import Any

from onvizit_inference.llm import LlmClient
from onvizit_inference.model.base import ModelRequest, RetryHook, Upstream
from onvizit_inference.model.jsonout import repair_hint
from onvizit_inference.registry import ResolvedLane


class ChatAdapter:
    def __init__(self, client: LlmClient, *, retries: int = 1) -> None:
        self.client = client
        self.retries = retries

    async def send(
        self,
        lane: ResolvedLane,
        req: ModelRequest,
        *,
        reject: str | None = None,
        on_retry: RetryHook | None = None,
    ) -> Upstream:
        structured: dict[str, Any] | None = None
        if req.schema is not None:
            structured = {"json": req.schema}
        elif req.choices is not None:
            structured = {"choice": list(req.choices)}
        system = req.instructions + (repair_hint(reject) if reject is not None else "")
        result = await self.client.chat(
            lane,
            [{"role": "system", "content": system}, {"role": "user", "content": req.input}],
            structured=structured,
            max_tokens=req.max_output_tokens,
            timeout_s=req.timeout_s,
            retries=self.retries if req.retries is None else req.retries,
            job=req.job,
            body_extra=req.body_extra,
        )
        return Upstream(
            result.text,
            result.model,
            None,
            result.completion_tokens,
            reasoning_tokens=result.reasoning_tokens,
            finish_reason=result.finish_reason,
        )
