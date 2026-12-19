"""The contract kits: a correct client passes, an empty adapter is red, known mistakes are caught."""

from __future__ import annotations

import datetime as dt
from typing import Any

import httpx
import pytest
from onvizit_devtools.appointment import AppointmentStub
from onvizit_devtools.contracts import ADAPTER_ERROR_CODES, ContractNotWired, Target
from onvizit_devtools.contracts.appointment import AppointmentAdapterContract
from onvizit_devtools.contracts.model import ModelAdapterContract
from onvizit_devtools.contracts.stt import SttAdapterContract
from onvizit_devtools.contracts.tts import TtsAdapterContract
from onvizit_devtools.model import ModelStub
from onvizit_devtools.server import StubServer
from onvizit_devtools.stt import SttStub
from onvizit_devtools.tts import TtsStub

from tests import reference_adapters as ref

# ── a correct client passes every kit (these classes are collected and run) ──────────────────────────


class TestReferenceModel(ModelAdapterContract):
    async def complete(self, url: str, **kw: Any) -> ref.ModelReply:
        return await ref.model_complete(url, **kw)

    def error_code(self, exc: BaseException) -> str:
        return exc.code if isinstance(exc, ref.RefError) else "unexpected"


class TestReferenceStt(SttAdapterContract):
    def transcribe(self, url: str, **kw: Any) -> str:
        return ref.stt_transcribe(url, **kw)

    def error_code(self, exc: BaseException) -> str:
        return exc.code if isinstance(exc, ref.RefError) else "unexpected"


class TestReferenceTts(TtsAdapterContract):
    async def synthesize(self, url: str, **kw: Any) -> ref.SpeechReply:
        return await ref.tts_synthesize(url, **kw)

    def error_code(self, exc: BaseException) -> str:
        return exc.code if isinstance(exc, ref.RefError) else "unexpected"


class TestReferenceAppointment(AppointmentAdapterContract):
    def find(self, url: str, **kw: Any) -> ref.LookupReply:
        return ref.appointment_find(url, **kw)

    def outcome(self, exc: BaseException) -> str:
        return exc.code if isinstance(exc, ref.RefError) else "unexpected"


# ── an empty adapter is red on every kit test ────────────────────────────────────────────────────────

KITS = [
    (ModelAdapterContract, ModelStub),
    (SttAdapterContract, SttStub),
    (TtsAdapterContract, TtsStub),
    (AppointmentAdapterContract, AppointmentStub),
]


def kit_tests(kit: type) -> list[str]:
    return sorted(name for name in dir(kit) if name.startswith("test_"))


@pytest.mark.parametrize(("kit", "stub_type"), KITS, ids=lambda v: getattr(v, "__name__", ""))
def test_an_empty_adapter_fails_every_test_of_the_kit(kit: type, stub_type: type) -> None:
    class Empty(kit):  # type: ignore[misc, valid-type]
        """Hooks left as the kit ships them."""

    names = kit_tests(kit)
    assert len(names) >= 9
    for name in names:
        stub = Empty().make_stub()
        assert isinstance(stub, stub_type)
        with StubServer(stub) as server:
            target = Target(url=server.base_url + Empty.path, stub=stub)
            with pytest.raises(ContractNotWired):
                getattr(Empty(), name)(target)


def test_closed_code_set_is_the_documented_one() -> None:
    assert ADAPTER_ERROR_CODES == {
        "unreachable",
        "timeout",
        "http_4xx",
        "http_5xx",
        "not_audio",
        "bad_response",
        "language_unavailable",
        "quota",
    }


# ── known mistakes are caught ────────────────────────────────────────────────────────────────────────


def run_kit_test(kit_instance: Any, name: str) -> None:
    stub = kit_instance.make_stub()
    with StubServer(stub) as server:
        getattr(kit_instance, name)(Target(url=server.base_url + kit_instance.path, stub=stub))


def test_model_kit_catches_estimated_token_counts() -> None:
    class Estimates(TestReferenceModel):
        async def complete(self, url: str, **kw: Any) -> ref.ModelReply:
            reply = await ref.model_complete(url, **kw)
            reply.input_tokens = reply.input_tokens or len(kw["input_text"]) // 4
            return reply

    with pytest.raises(AssertionError):
        run_kit_test(Estimates(), "test_reports_tokens_unknown_when_usage_is_absent")


def test_model_kit_catches_an_error_that_carries_the_input() -> None:
    class Leaky(TestReferenceModel):
        async def complete(self, url: str, **kw: Any) -> ref.ModelReply:
            try:
                return await ref.model_complete(url, **kw)
            except ref.RefError as exc:
                leaked = ref.RefError(exc.code)
                leaked.args = (f"{exc.code}: failed for input {kw['input_text']}",)
                raise leaked from None

    with pytest.raises(AssertionError):
        run_kit_test(Leaky(), "test_errors_carry_a_code_and_no_payload")


def test_model_kit_catches_an_open_ended_error_code() -> None:
    class FreeText(TestReferenceModel):
        def error_code(self, exc: BaseException) -> str:
            return "server exploded"

    with pytest.raises(AssertionError):
        run_kit_test(FreeText(), "test_server_error_is_http_5xx")


def test_tts_kit_catches_a_speaking_rate_in_the_request() -> None:
    class SendsRate(TestReferenceTts):
        async def synthesize(self, url: str, *, text: str, **kw: Any) -> ref.SpeechReply:
            async with httpx.AsyncClient(timeout=5) as client:
                answer = await client.post(url, json={"input": text, "speed": 1.2})
            if answer.status_code != 200:
                raise ref.RefError("http_4xx")
            return ref.SpeechReply(answer.content, answer.headers["content-type"])

    with pytest.raises(AssertionError):
        run_kit_test(SendsRate(), "test_never_sends_a_speaking_rate")


def test_stt_kit_catches_a_made_up_transcript_on_silence() -> None:
    class Invents(TestReferenceStt):
        def transcribe(self, url: str, **kw: Any) -> str:
            return ref.stt_transcribe(url, **kw) or "evet"

    with pytest.raises(AssertionError):
        run_kit_test(Invents(), "test_silence_is_an_empty_text")


def test_appointment_kit_catches_the_number_in_the_url() -> None:
    class InUrl(TestReferenceAppointment):
        def find(self, url: str, *, tc: str, on: dt.date, timeout_s: float) -> ref.LookupReply:
            return ref.appointment_find(f"{url}?tc={tc}", tc=tc, on=on, timeout_s=timeout_s)

    with pytest.raises(AssertionError):
        run_kit_test(InUrl(), "test_the_number_travels_in_the_body_only")


def test_appointment_kit_catches_a_dropped_appointment() -> None:
    class FirstOnly(TestReferenceAppointment):
        def find(self, url: str, **kw: Any) -> ref.LookupReply:
            reply = ref.appointment_find(url, **kw)
            reply.appointments = reply.appointments[:1]
            return reply

    with pytest.raises(AssertionError):
        run_kit_test(FirstOnly(), "test_all_appointments_of_the_day_come_back_in_order")


def test_appointment_kit_catches_lost_identifiers() -> None:
    class DropsUnknownKeys(TestReferenceAppointment):
        def find(self, url: str, **kw: Any) -> ref.LookupReply:
            reply = ref.appointment_find(url, **kw)
            for appt in reply.appointments:
                appt.identifiers.pop("clinic_room", None)
            return reply

    with pytest.raises(AssertionError):
        run_kit_test(DropsUnknownKeys(), "test_identifiers_are_kept_whole")


# ── real-endpoint mode ───────────────────────────────────────────────────────────────────────────────


def test_with_a_real_url_tests_that_need_fault_injection_are_skipped(monkeypatch: pytest.MonkeyPatch) -> None:
    target = Target(url="http://127.0.0.1:9/v1/responses", stub=None)
    with pytest.raises(pytest.skip.Exception):
        target.require_stub()


def test_kit_target_comes_from_the_environment_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    stub = ModelStub()
    kit = TestReferenceModel()
    with StubServer(stub) as server:
        monkeypatch.setenv("ONVIZIT_TEST_MODEL_URL", f"{server.base_url}/v1/responses")
        with kit.open_target() as target:
            assert target.stub is None
            assert target.url == f"{server.base_url}/v1/responses"
            kit.test_answers_with_text(target)
            with pytest.raises(pytest.skip.Exception):
                kit.test_reads_the_nested_shape_and_skips_reasoning(target)
    assert stub.stats.requests == 1


def test_appointment_kit_never_sends_a_generated_number_to_a_real_service(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    stub = AppointmentStub()
    kit = TestReferenceAppointment()
    with StubServer(stub) as server:
        monkeypatch.setenv("ONVIZIT_TEST_APPOINTMENT_URL", f"{server.base_url}/v1/appointments/lookup")
        monkeypatch.delenv("ONVIZIT_TEST_APPOINTMENT_TC", raising=False)
        with kit.open_target() as target:
            for name in kit_tests(AppointmentAdapterContract):
                if name == "test_closed_port_is_unavailable":
                    continue
                with pytest.raises(pytest.skip.Exception):
                    getattr(kit, name)(target)
    assert stub.stats.requests == 0


# ── fixtures ─────────────────────────────────────────────────────────────────────────────────────────


def test_fixtures_start_the_four_stand_ins(
    model_stub, stt_stub, tts_stub, appointment_stub, identities
) -> None:
    for server, kind in (
        (model_stub, "model"),
        (stt_stub, "stt"),
        (tts_stub, "tts"),
        (appointment_stub, "appointment"),
    ):
        assert httpx.get(f"{server.base_url}/_stub", timeout=5).json()["stub"] == kind
    case = identities.case("single")
    appointment_stub.stub.register(case)
    assert appointment_stub.stub.lookups_for(case.person.tc) == 0
