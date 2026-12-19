"""Contract kit for a text-to-speech adapter."""

from __future__ import annotations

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
)
from onvizit_devtools.tts import RATE_FIELDS, SPEECH_PATH, TtsStub

TEXT = "merhaba, bugün nasılsınız"
LONG_TEXT = "son üç gündür olanları baştan sona, acele etmeden anlatır mısınız lütfen"
TEXT_WITH_DIGIT = "saat 3 gibi başladı"


class TtsAdapterContract(ContractKit):
    """Subclass as ``Test…`` and implement :meth:`synthesize` and :meth:`error_code`."""

    url_env = "ONVIZIT_TEST_TTS_URL"
    voice_env = "ONVIZIT_TEST_TTS_VOICE"
    path = SPEECH_PATH

    # ── hooks ───────────────────────────────────────────────────────────────────────────────────────

    def synthesize(self, url: str, *, text: str, language: str, voice: str, timeout_s: float) -> Any:
        """Speech for ``text`` at natural speed. Returns an object with ``data`` (bytes) and ``mime``."""
        raise ContractNotWired("implement synthesize()")

    def error_code(self, exc: BaseException) -> str:
        raise ContractNotWired("implement error_code()")

    # ── plumbing ────────────────────────────────────────────────────────────────────────────────────

    def make_stub(self) -> TtsStub:
        return TtsStub()

    def call(self, url: str, *, text: str = TEXT, timeout_s: float | None = None) -> Any:
        voice = os.environ.get(self.voice_env, "kit-voice")
        return self.synthesize(
            url, text=text, language="tr", voice=voice, timeout_s=timeout_s or self.timeout_s
        )

    def code_of(self, url: str, *, text: str = TEXT, timeout_s: float | None = None) -> str:
        exc = self.failure(lambda: self.call(url, text=text, timeout_s=timeout_s))
        code = self.error_code(exc)
        assert code in ADAPTER_ERROR_CODES, f"error code {code!r} is outside the closed set"
        assert_no_payload(exc, text)
        return code

    # ── any endpoint ────────────────────────────────────────────────────────────────────────────────

    def test_returns_audio(self, target: Target) -> None:
        reply = run(self.call(target.url))
        assert isinstance(reply.data, bytes) and len(reply.data) > 0
        assert reply.mime.startswith("audio/")

    def test_closed_port_is_unreachable(self, target: Target) -> None:
        assert self.code_of(closed_port_url(self.path), timeout_s=2) == "unreachable"

    # ── stand-in only ───────────────────────────────────────────────────────────────────────────────

    def test_longer_text_gives_longer_audio(self, target: Target) -> None:
        target.require_stub()
        short, long = run(self.call(target.url)), run(self.call(target.url, text=LONG_TEXT))
        assert len(long.data) > len(short.data)

    def test_never_sends_a_speaking_rate(self, target: Target) -> None:
        stub = target.require_stub()
        self.attempt(lambda: self.call(target.url))  # refused or not: the request keys are checked
        assert stub.received, "no request reached the endpoint"
        sent = set(stub.received[-1]["keys"])
        assert not sent & set(RATE_FIELDS), "rate is a playback property, never a synthesis parameter"

    def test_text_with_a_digit_gives_an_error_and_no_audio(self, target: Target) -> None:
        stub = target.require_stub()
        self.code_of(target.url, text=TEXT_WITH_DIGIT)
        assert stub.served == 0

    def test_answer_that_is_not_audio_is_not_audio(self, target: Target) -> None:
        target.require_stub().faults.set("not_audio")
        assert self.code_of(target.url) == "not_audio"

    def test_server_error_is_http_5xx(self, target: Target) -> None:
        target.require_stub().faults.set("error")
        assert self.code_of(target.url) == "http_5xx"

    def test_slow_endpoint_is_timeout(self, target: Target) -> None:
        stub = target.require_stub()
        stub.faults.slow_s = 1.5
        stub.faults.set("slow")
        assert self.code_of(target.url, timeout_s=0.2) == "timeout"

    def test_over_ceiling_answer_is_a_closed_code(self, target: Target) -> None:
        target.require_stub().faults.set("over_ceiling")
        assert self.code_of(target.url) in {"quota", "http_4xx"}
