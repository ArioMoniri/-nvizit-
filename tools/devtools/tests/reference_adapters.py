"""Smallest clients that satisfy the contract kits. They show the kits can be passed and give the
negative tests something to break; the real adapters live in the services."""

from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass, field
from typing import Any

import httpx


class RefError(Exception):
    def __init__(self, code: str) -> None:
        super().__init__(code)
        self.code = code


def _status_code(status: int) -> str | None:
    if status == 429:
        return "quota"
    if status >= 500:
        return "http_5xx"
    if status >= 400:
        return "http_4xx"
    return None


def _transport_code(exc: httpx.HTTPError) -> str:
    return "timeout" if isinstance(exc, httpx.TimeoutException) else "unreachable"


@dataclass
class ModelReply:
    text: str
    input_tokens: int | None
    output_tokens: int | None


async def model_complete(
    url: str, *, model: str, instructions: str, input_text: str, timeout_s: float
) -> ModelReply:
    body: dict[str, Any] = {"model": model, "instructions": instructions, "input": input_text}
    optional: dict[str, Any] = {"max_output_tokens": 64, "temperature": 0}
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        try:
            answer = await client.post(url, json={**body, **optional})
            if answer.status_code == 400:
                answer = await client.post(url, json=body)
        except httpx.HTTPError as exc:
            raise RefError(_transport_code(exc)) from None
    if code := _status_code(answer.status_code):
        raise RefError(code)
    try:
        data = answer.json()
    except ValueError:
        raise RefError("bad_response") from None
    text = data.get("output_text")
    if text is None:
        parts = [
            part.get("text", "")
            for item in data.get("output", [])
            if item.get("type") == "message"
            for part in item.get("content", [])
            if part.get("type") == "output_text"
        ]
        text = "".join(parts)
    text = re.sub(r"<think>.*?</think>\s*", "", text, flags=re.DOTALL)
    usage = data.get("usage") or {}
    return ModelReply(
        text=text, input_tokens=usage.get("input_tokens"), output_tokens=usage.get("output_tokens")
    )


def stt_transcribe(url: str, *, audio: bytes, language: str, timeout_s: float) -> str:
    try:
        answer = httpx.post(
            url,
            files={"file": ("utterance.wav", audio, "audio/wav")},
            data={"language": language},
            timeout=timeout_s,
        )
    except httpx.HTTPError as exc:
        raise RefError(_transport_code(exc)) from None
    if answer.status_code == 415:
        raise RefError("not_audio")
    if code := _status_code(answer.status_code):
        raise RefError(code)
    try:
        return str(answer.json()["text"])
    except (ValueError, KeyError):
        raise RefError("bad_response") from None


@dataclass
class SpeechReply:
    data: bytes
    mime: str


async def tts_synthesize(url: str, *, text: str, language: str, voice: str, timeout_s: float) -> SpeechReply:
    body = {"input": text, "voice": voice, "language": language, "response_format": "wav"}
    async with httpx.AsyncClient(timeout=timeout_s) as client:
        try:
            answer = await client.post(url, json=body)
        except httpx.HTTPError as exc:
            raise RefError(_transport_code(exc)) from None
    if code := _status_code(answer.status_code):
        raise RefError(code)
    mime = answer.headers.get("content-type", "")
    if not mime.startswith("audio/"):
        raise RefError("not_audio")
    return SpeechReply(data=answer.content, mime=mime)


@dataclass
class AppointmentReply:
    appointment_id: str
    starts_at: dt.datetime | None
    department_name: str
    doctor_name: str
    identifiers: dict[str, str] = field(default_factory=dict)
    previous_context: Any = None


@dataclass
class LookupReply:
    first_name: str
    last_name: str
    sex: str | None
    age_years: int | None
    appointments: list[AppointmentReply]


def appointment_find(url: str, *, tc: str, on: dt.date, timeout_s: float) -> LookupReply:
    try:
        answer = httpx.post(url, json={"tc": tc, "date": on.isoformat()}, timeout=timeout_s)
    except httpx.HTTPError:
        raise RefError("unavailable") from None
    if answer.status_code == 404:
        raise RefError("no_match")
    if answer.status_code != 200:
        raise RefError("unavailable")
    try:
        data = answer.json()
        appointments = [
            AppointmentReply(
                appointment_id=a["appointment_id"],
                starts_at=dt.datetime.fromisoformat(a["starts_at"]) if a.get("starts_at") else None,
                department_name=a["department_name"],
                doctor_name=a["doctor_name"],
                identifiers=dict(a.get("identifiers") or {}),
                previous_context=a.get("previous_context"),
            )
            for a in data["appointments"]
        ]
        reply = LookupReply(
            first_name=data["first_name"],
            last_name=data["last_name"],
            sex=data.get("sex"),
            age_years=data.get("age_years"),
            appointments=appointments,
        )
    except (ValueError, KeyError, TypeError):
        raise RefError("unavailable") from None
    if not reply.appointments:
        raise RefError("no_match")
    return reply
