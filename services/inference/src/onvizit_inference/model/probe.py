"""Endpoint probe: is the model endpoint there, how fast is it, and what does it accept.

The probe sends a fixed canary with no patient-like text. Against an ``openai_responses`` endpoint
it also tries the optional request fields and records the result in the adapter, so later calls use
them only when the endpoint takes them.

Run by hand on the pod::

    onvizit-model-probe --endpoint http://127.0.0.1:8790/v1/responses --model <model-name>

When an allow list is set (``ONVIZIT_LLM_ALLOWED_NAMES``, as for the service) the name must be on it: any
other name is refused with ``model_not_allowed`` and nothing is sent. The thinking switch
(``ONVIZIT_LLM_THINKING``, ``off`` by default) is sent as the service sends it.

Without arguments the endpoint, model, provider and timeout come from the service settings
(``ONVIZIT_LLM_BASE_URL``, ``ONVIZIT_LLM_MODEL``, ``ONVIZIT_LLM_PROVIDER``, ``ONVIZIT_LLM_TIMEOUT_MS``).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
import time
from dataclasses import asdict, dataclass, replace

import httpx

from onvizit_inference.config import LLM_PROVIDERS, Settings, load_settings
from onvizit_inference.egress import EgressPolicy, guarded_client, host_of
from onvizit_inference.llm import LlmError
from onvizit_inference.metrics import Metrics
from onvizit_inference.model.base import ModelRequest
from onvizit_inference.model.gateway import ModelGateway
from onvizit_inference.model.jsonout import check, first_object, strip_reasoning
from onvizit_inference.model.responses import Capabilities, ResponsesAdapter
from onvizit_inference.registry import OPENAI_RESPONSES, LaneConfig, ResolvedLane

CANARY_INSTRUCTIONS = "Reply with the single word: ok"
CANARY_INPUT = "ping"
CANARY_JSON_INSTRUCTIONS = 'Reply with this JSON object: {"ok": true}'
CANARY_SCHEMA = {
    "type": "object",
    "properties": {"ok": {"type": "boolean"}},
    "required": ["ok"],
    "additionalProperties": False,
}


@dataclass(frozen=True)
class ProbeReport:
    ok: bool
    code: str  # "ok" or an error code
    latency_ms: int
    usage_reported: bool = False
    token_limit: bool = False  # max_output_tokens / temperature accepted
    structured: str = "prompt"  # "native": server-side JSON schema accepted; "prompt": schema in the prompt

    def lines(self) -> list[str]:
        yes_no = {True: "yes", False: "no"}
        return [
            f"ok: {yes_no[self.ok]}",
            f"code: {self.code}",
            f"latency_ms: {self.latency_ms}",
            f"usage_reported: {yes_no[self.usage_reported]}",
            f"token_limit: {yes_no[self.token_limit]}",
            f"structured: {self.structured}",
        ]


def _request(job: str, *, schema: dict | None = None, body_extra: dict | None = None) -> ModelRequest:
    return ModelRequest(
        body_extra=body_extra,
        job=job,
        instructions=CANARY_JSON_INSTRUCTIONS if schema else CANARY_INSTRUCTIONS,
        input=CANARY_INPUT,
        schema=schema,
        max_output_tokens=16,
        retries=0,
    )


async def probe_responses(
    adapter: ResponsesAdapter, lane: ResolvedLane, body_extra: dict | None = None
) -> ProbeReport:
    """Base call (latency, usage), then each optional field; the adapter keeps what was accepted.
    ``body_extra``: the model guard's fields, sent with every probe call as with every lane call."""
    job = lane.config.lane
    adapter.set_capabilities(lane.base_url, Capabilities())
    started = time.perf_counter()
    try:
        base = await adapter.send(lane, _request(job, body_extra=body_extra))
    except LlmError as exc:
        return ProbeReport(False, exc.code, int((time.perf_counter() - started) * 1000))
    latency_ms = int((time.perf_counter() - started) * 1000)

    async def accepted(caps: Capabilities, req: ModelRequest) -> bool:
        adapter.set_capabilities(lane.base_url, caps)
        try:
            out = await adapter.send(lane, req)
        except LlmError:
            return False
        if adapter.capabilities(lane.base_url) != caps:
            return False  # the endpoint answered 400 and the adapter dropped the field
        return req.schema is None or check(first_object(strip_reasoning(out.text)), req.schema) is None

    token_limit = await accepted(Capabilities(token_limit=True), _request(job, body_extra=body_extra))
    native = await accepted(
        Capabilities(token_limit=token_limit, native_schema=True),
        _request(job, schema=CANARY_SCHEMA, body_extra=body_extra),
    )
    adapter.set_capabilities(lane.base_url, Capabilities(token_limit=token_limit, native_schema=native))
    return ProbeReport(
        ok=True,
        code="ok",
        latency_ms=latency_ms,
        usage_reported=base.input_tokens is not None or base.output_tokens is not None,
        token_limit=token_limit,
        structured="native" if native else "prompt",
    )


async def probe_lane(gateway: ModelGateway, lane: ResolvedLane) -> ProbeReport:
    # A probe is a model call like any other: never for an empty name, or one off a set allow list.
    refused = gateway.guard.refusal(lane.config.model)
    if refused is not None:
        return ProbeReport(False, refused, 0)
    if lane.config.provider == OPENAI_RESPONSES:
        return await probe_responses(gateway.responses, lane, gateway.guard.body_extra("probe"))
    started = time.perf_counter()
    try:
        result = await gateway.complete(lane, _request(lane.config.lane))
    except LlmError as exc:
        return ProbeReport(False, exc.code, int((time.perf_counter() - started) * 1000))
    return ProbeReport(
        True, "ok", result.upstream_ms, usage_reported=result.output_tokens is not None, structured="native"
    )


async def run(settings: Settings, client: httpx.AsyncClient) -> ProbeReport:
    cfg = LaneConfig(
        "probe", settings.llm_provider, settings.llm_base_url, settings.llm_model, settings.llm_timeout_ms
    )
    lane = ResolvedLane(cfg, settings.llm_base_url.rstrip("/"), settings.llm_api_key, managed=False)
    return await probe_lane(ModelGateway(client, settings, Metrics()), lane)


def main(argv: list[str] | None = None, client: httpx.AsyncClient | None = None) -> int:
    parser = argparse.ArgumentParser(prog="onvizit-model-probe", description=__doc__.split("\n\n")[0])
    parser.add_argument("--endpoint", help="e.g. http://127.0.0.1:8790/v1/responses")
    parser.add_argument("--model", help="model name the endpoint expects")
    parser.add_argument("--provider", choices=LLM_PROVIDERS)
    parser.add_argument("--timeout-ms", type=int)
    parser.add_argument("--json", action="store_true", help="print one JSON object")
    args = parser.parse_args(argv)
    settings = load_settings()
    settings = replace(
        settings,
        llm_base_url=args.endpoint or settings.llm_base_url,
        llm_model=args.model or settings.llm_model,
        llm_provider=args.provider or (OPENAI_RESPONSES if args.endpoint else settings.llm_provider),
        llm_timeout_ms=args.timeout_ms or settings.llm_timeout_ms,
    )
    if not settings.llm_base_url:
        print("no endpoint: pass --endpoint or set ONVIZIT_LLM_BASE_URL", file=sys.stderr)
        return 2

    async def go() -> ProbeReport:
        if client is not None:
            return await run(settings, client)
        # Only the probed host is reachable from this command.
        async with guarded_client(EgressPolicy([host_of(settings.llm_base_url)]), timeout=60.0) as own:
            return await run(settings, own)

    report = asyncio.run(go())
    if args.json:
        print(json.dumps(asdict(report)))
    else:
        print("\n".join(report.lines()))
    return 0 if report.ok else 1


if __name__ == "__main__":
    sys.exit(main())
