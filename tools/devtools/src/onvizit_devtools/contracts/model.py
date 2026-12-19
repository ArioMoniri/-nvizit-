"""Contract kit for a Responses-style model adapter."""

from __future__ import annotations

import inspect
import os
from typing import Any

from onvizit_devtools.contracts import (
    ADAPTER_ERROR_CODES,
    ContractKit,
    ContractNotWired,
    Target,
    assert_no_payload,
    closed_port_url,
    run,
    run_many,
)
from onvizit_devtools.model import OPTIONAL_FIELDS, RESPONSES_PATH, ModelStub

# Harmless, not patient-like; also used as canaries that must not show up in an error.
INSTRUCTIONS = "contract-kit lane kit.v1: answer with the single word tamam"
INPUT_TEXT = '{"kit": "canary-input-7c1e"}'


class ModelAdapterContract(ContractKit):
    """Subclass as ``Test…`` and implement :meth:`complete` and :meth:`error_code`."""

    url_env = "ONVIZIT_TEST_MODEL_URL"
    model_env = "ONVIZIT_TEST_MODEL_NAME"
    path = RESPONSES_PATH

    # ── hooks ───────────────────────────────────────────────────────────────────────────────────────

    def complete(self, url: str, *, model: str, instructions: str, input_text: str, timeout_s: float) -> Any:
        """One completion. Returns an object with ``text``, ``input_tokens`` and ``output_tokens``."""
        raise ContractNotWired("implement complete()")

    def error_code(self, exc: BaseException) -> str:
        """The closed code of an error raised by :meth:`complete`."""
        raise ContractNotWired("implement error_code()")

    # ── plumbing ────────────────────────────────────────────────────────────────────────────────────

    def make_stub(self) -> ModelStub:
        return ModelStub(canned={"kit.v1": "tamam"})

    @property
    def model(self) -> str:
        return os.environ.get(self.model_env, "kit-model")

    def call(self, url: str, *, timeout_s: float | None = None, input_text: str = INPUT_TEXT) -> Any:
        return self.complete(
            url,
            model=self.model,
            instructions=INSTRUCTIONS,
            input_text=input_text,
            timeout_s=timeout_s or self.timeout_s,
        )

    def code_of(self, url: str, *, timeout_s: float | None = None) -> str:
        exc = self.failure(lambda: self.call(url, timeout_s=timeout_s))
        code = self.error_code(exc)
        assert code in ADAPTER_ERROR_CODES, f"error code {code!r} is outside the closed set"
        assert_no_payload(exc, INPUT_TEXT, INSTRUCTIONS)
        return code

    # ── any endpoint ────────────────────────────────────────────────────────────────────────────────

    def test_answers_with_text(self, target: Target) -> None:
        reply = run(self.call(target.url))
        assert isinstance(reply.text, str) and reply.text.strip()
        assert "<think>" not in reply.text

    def test_closed_port_is_unreachable(self, target: Target) -> None:
        assert self.code_of(closed_port_url(self.path), timeout_s=2) == "unreachable"

    # ── stand-in only ───────────────────────────────────────────────────────────────────────────────

    def test_sends_model_instructions_and_input(self, target: Target) -> None:
        stub = target.require_stub()
        run(self.call(target.url))
        sent = stub.received[-1]
        assert sent["model"] == self.model
        assert sent["instructions"] == INSTRUCTIONS
        assert sent["input"] == INPUT_TEXT

    def test_reads_the_flat_shape(self, target: Target) -> None:
        target.require_stub().shape = "flat"
        assert run(self.call(target.url)).text == "tamam"

    def test_reads_the_nested_shape_and_skips_reasoning(self, target: Target) -> None:
        target.require_stub().shape = "nested"
        assert run(self.call(target.url)).text == "tamam"

    def test_strips_a_think_block(self, target: Target) -> None:
        target.require_stub().faults.set("think")
        assert run(self.call(target.url)).text.strip() == "tamam"

    def test_reads_usage_when_present(self, target: Target) -> None:
        target.require_stub().usage = True
        reply = run(self.call(target.url))
        assert isinstance(reply.input_tokens, int) and reply.input_tokens > 0
        assert isinstance(reply.output_tokens, int) and reply.output_tokens > 0

    def test_reports_tokens_unknown_when_usage_is_absent(self, target: Target) -> None:
        target.require_stub().usage = False
        reply = run(self.call(target.url))
        assert reply.input_tokens is None and reply.output_tokens is None, "tokens must not be estimated"

    def test_refused_optional_fields_are_dropped_and_the_call_succeeds(self, target: Target) -> None:
        stub = target.require_stub()
        stub.faults.set("reject_optional")
        assert run(self.call(target.url)).text == "tamam"
        assert len(stub.received) <= 2, "one downgrade, then the plain request"
        assert not set(stub.received[-1]) & set(OPTIONAL_FIELDS)

    def test_server_error_is_http_5xx(self, target: Target) -> None:
        target.require_stub().faults.set("error")
        assert self.code_of(target.url) == "http_5xx"

    def test_over_ceiling_answer_is_a_closed_code(self, target: Target) -> None:
        target.require_stub().faults.set("over_ceiling")
        assert self.code_of(target.url) in {"quota", "http_4xx"}

    def test_slow_endpoint_is_timeout(self, target: Target) -> None:
        stub = target.require_stub()
        stub.faults.slow_s = 1.5
        stub.faults.set("slow")
        assert self.code_of(target.url, timeout_s=0.2) == "timeout"

    def test_malformed_body_is_bad_response(self, target: Target) -> None:
        target.require_stub().faults.set("malformed")
        assert self.code_of(target.url) == "bad_response"

    def test_errors_carry_a_code_and_no_payload(self, target: Target) -> None:
        stub = target.require_stub()
        for behaviour in ("error", "malformed", "over_ceiling"):
            stub.faults.set(behaviour)
            self.code_of(target.url)

    def test_parallel_calls_all_answer_under_the_ceiling(self, target: Target) -> None:
        stub = target.require_stub()
        stub.faults.latency_s = 0.05
        replies = run_many(
            lambda: self.call(target.url), 32, is_async=inspect.iscoroutinefunction(self.complete)
        )
        for reply in replies:
            if isinstance(reply, ContractNotWired):
                raise reply
        assert [getattr(r, "text", r) for r in replies] == ["tamam"] * 32
        stub.assert_ceiling_respected()
