"""Contract kit for a speech-to-text adapter (one utterance in, its final text out)."""

from __future__ import annotations

from typing import Any

from onvizit_devtools.audio import tone_wav
from onvizit_devtools.contracts import (
    ADAPTER_ERROR_CODES,
    ContractKit,
    ContractNotWired,
    Target,
    assert_no_payload,
    closed_port_url,
    run,
)
from onvizit_devtools.stt import TRANSCRIPTIONS_PATH, SttStub

AUDIO = tone_wav(0.3)
TRANSCRIPT = "üç gündür başım ağrıyor, ışığa bakamıyorum"


class SttAdapterContract(ContractKit):
    """Subclass as ``Test…`` and implement :meth:`transcribe` and :meth:`error_code`.

    For a streaming adapter, ``transcribe`` drives one session (send, commit, read events) and returns
    the text of the final event.
    """

    url_env = "ONVIZIT_TEST_STT_URL"
    path = TRANSCRIPTIONS_PATH

    # ── hooks ───────────────────────────────────────────────────────────────────────────────────────

    def transcribe(self, url: str, *, audio: bytes, language: str, timeout_s: float) -> Any:
        """The final transcript of one utterance (16 kHz mono WAV), as a string."""
        raise ContractNotWired("implement transcribe()")

    def error_code(self, exc: BaseException) -> str:
        raise ContractNotWired("implement error_code()")

    # ── plumbing ────────────────────────────────────────────────────────────────────────────────────

    def make_stub(self) -> SttStub:
        stub = SttStub()
        stub.register(AUDIO, TRANSCRIPT)
        return stub

    def call(self, url: str, *, audio: bytes = AUDIO, timeout_s: float | None = None) -> Any:
        return self.transcribe(url, audio=audio, language="tr", timeout_s=timeout_s or self.timeout_s)

    def code_of(self, url: str, *, audio: bytes = AUDIO, timeout_s: float | None = None) -> str:
        exc = self.failure(lambda: self.call(url, audio=audio, timeout_s=timeout_s))
        code = self.error_code(exc)
        assert code in ADAPTER_ERROR_CODES, f"error code {code!r} is outside the closed set"
        assert_no_payload(exc, TRANSCRIPT)
        return code

    # ── any endpoint ────────────────────────────────────────────────────────────────────────────────

    def test_answers_with_a_string(self, target: Target) -> None:
        assert isinstance(run(self.call(target.url)), str)

    def test_closed_port_is_unreachable(self, target: Target) -> None:
        assert self.code_of(closed_port_url(self.path), timeout_s=2) == "unreachable"

    # ── stand-in only ───────────────────────────────────────────────────────────────────────────────

    def test_returns_the_transcript_with_turkish_letters_intact(self, target: Target) -> None:
        target.require_stub()
        assert run(self.call(target.url)) == TRANSCRIPT

    def test_sends_the_language(self, target: Target) -> None:
        stub = target.require_stub()
        run(self.call(target.url))
        assert stub.received[-1]["language"] == "tr"
        assert stub.received[-1]["bytes"] > 0

    def test_silence_is_an_empty_text(self, target: Target) -> None:
        target.require_stub().faults.set("silence")
        assert run(self.call(target.url)) == "", "nothing heard must stay empty, never a made-up word"

    def test_refused_audio_is_a_closed_code(self, target: Target) -> None:
        target.require_stub()
        assert self.code_of(target.url, audio=b"\x00") in {"not_audio", "http_4xx"}

    def test_server_error_is_http_5xx(self, target: Target) -> None:
        target.require_stub().faults.set("error")
        assert self.code_of(target.url) == "http_5xx"

    def test_slow_endpoint_is_timeout(self, target: Target) -> None:
        stub = target.require_stub()
        stub.faults.slow_s = 1.5
        stub.faults.set("slow")
        assert self.code_of(target.url, timeout_s=0.2) == "timeout"

    def test_malformed_body_is_bad_response(self, target: Target) -> None:
        target.require_stub().faults.set("malformed")
        assert self.code_of(target.url) == "bad_response"

    def test_over_ceiling_answer_is_a_closed_code(self, target: Target) -> None:
        target.require_stub().faults.set("over_ceiling")
        assert self.code_of(target.url) in {"quota", "http_4xx"}
