"""HTTP clients for Prometheus, Loki, Tempo, services/api and services/inference."""

from __future__ import annotations

import contextlib
import math
import re
from dataclasses import dataclass
from datetime import datetime
from typing import Any

import httpx

INTERNAL_TOKEN_HEADER = "X-Onvizit-Internal-Token"  # noqa: S105 - header name, not a secret
ACTOR_ROLE_HEADER = "X-Onvizit-Actor-Role"
# This service's caller name in services/inference's ONVIZIT_INTERNAL_TOKENS.
INFERENCE_CALLER = "metrics"


class UpstreamError(Exception):
    """An upstream call failed. ``code`` is stable; ``message_tr`` is shown to operators.

    ``source`` names the system that failed (prometheus, loki, tempo, api, inference, glitchtip, or the
    more specific source an internal service reported, e.g. keycloak_admin); ``reason`` is a short code
    such as ``http_503`` or ``unreachable``. Both are returned to the panel so an error box can say which
    source failed and why.
    """

    def __init__(
        self,
        code: str,
        message_tr: str,
        *,
        status: int = 502,
        retryable: bool = True,
        source: str | None = None,
        reason: str | None = None,
    ) -> None:
        super().__init__(code)
        self.code = code
        self.message_tr = message_tr
        self.status = status
        self.retryable = retryable
        self.source = source or code.split("_", 1)[0]
        self.reason = reason


_CODE = re.compile(r"^[a-z0-9_]{1,64}$")
_LABEL_TR = {
    "prometheus": "Prometheus",
    "loki": "Loki",
    "tempo": "Tempo",
    "api": "API",
    "inference": "Yapay zekâ servisi",
    "glitchtip": "GlitchTip",
    "build_info": "Derleme bilgisi",
}


def _http_error(name: str, r: httpx.Response) -> UpstreamError:
    """Keeps an internal service's own error code, message and source; otherwise names the service."""
    label = _LABEL_TR.get(name, name)
    code, message, source, reason = (
        f"{name}_http_{r.status_code}",
        f"{label} hata döndürdü ({r.status_code}).",
        name,
        f"http_{r.status_code}",
    )
    try:
        err = r.json().get("error") or {}
    except (ValueError, AttributeError):
        err = {}
    if isinstance(err, dict):
        if isinstance(err.get("code"), str) and _CODE.match(err["code"]):
            code = err["code"]
        if isinstance(err.get("message_tr"), str) and err["message_tr"].strip():
            message = err["message_tr"].strip()[:200]
        if isinstance(err.get("source"), str) and _CODE.match(err["source"]):
            source = err["source"]
        if isinstance(err.get("reason"), str) and _CODE.match(err["reason"]):
            reason = err["reason"]
    return UpstreamError(code, message, source=source, reason=reason)


def _num(raw: str) -> float | None:
    v = float(raw)
    return None if math.isnan(v) else v


@dataclass
class Sample:
    labels: dict[str, str]
    value: float | None


@dataclass
class Series:
    labels: dict[str, str]
    points: list[tuple[int, float]]


async def _get_json(client: httpx.AsyncClient, url: str, name: str, **kw: Any) -> Any:
    label = _LABEL_TR.get(name, name)
    try:
        r = await client.get(url, **kw)
    except httpx.HTTPError as exc:
        raise UpstreamError(
            f"{name}_unreachable", f"{label} kaynağına ulaşılamadı.", source=name, reason="unreachable"
        ) from exc
    if r.status_code >= 400:
        raise _http_error(name, r)
    try:
        return r.json()
    except ValueError as exc:
        raise UpstreamError(
            f"{name}_bad_json", f"{label} yanıtı okunamadı.", source=name, reason="bad_json"
        ) from exc


class Prometheus:
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._c = client
        self._base = base_url

    async def _call(self, path: str, params: dict[str, Any]) -> Any:
        body = await _get_json(self._c, f"{self._base}{path}", "prometheus", params=params)
        if body.get("status") != "success":
            raise UpstreamError(
                "prometheus_query_failed", "Prometheus sorgusu başarısız oldu.", reason="query_failed"
            )
        return body["data"]

    async def query(self, expr: str, at: datetime | None = None) -> list[Sample]:
        params: dict[str, Any] = {"query": expr}
        if at is not None:
            params["time"] = f"{at.timestamp():.3f}"
        data = await self._call("/api/v1/query", params)
        if data.get("resultType") == "scalar":
            return [Sample({}, _num(data["result"][1]))]
        return [Sample(r.get("metric", {}), _num(r["value"][1])) for r in data.get("result", [])]

    async def query_range(self, expr: str, start: datetime, end: datetime, step_s: int) -> list[Series]:
        params = {
            "query": expr,
            "start": f"{start.timestamp():.3f}",
            "end": f"{end.timestamp():.3f}",
            "step": step_s,
        }
        data = await self._call("/api/v1/query_range", params)
        out = []
        for r in data.get("result", []):
            pts = [(int(float(t)), v) for t, raw in r.get("values", []) if (v := _num(raw)) is not None]
            out.append(Series(r.get("metric", {}), pts))
        return out

    async def rules(self) -> list[dict]:
        data = await self._call("/api/v1/rules", {"type": "alert"})
        return [rule for g in data.get("groups", []) for rule in g.get("rules", [])]

    async def alerts(self) -> list[dict]:
        """Active (pending and firing) alerts with labels, annotations and activeAt."""
        data = await self._call("/api/v1/alerts", {})
        return [a for a in data.get("alerts", []) if isinstance(a, dict)]


class Loki:
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._c = client
        self._base = base_url

    async def query_range(
        self, logql: str, start: datetime, end: datetime, limit: int
    ) -> list[tuple[int, dict, str]]:
        params = {
            "query": logql,
            "start": str(int(start.timestamp() * 1e9)),
            "end": str(int(end.timestamp() * 1e9)),
            "limit": limit,
            "direction": "backward",
        }
        body = await _get_json(self._c, f"{self._base}/loki/api/v1/query_range", "loki", params=params)
        if body.get("status") != "success":
            raise UpstreamError("loki_query_failed", "Loki sorgusu başarısız oldu.")
        entries = []
        for stream in body["data"].get("result", []):
            labels = stream.get("stream", {})
            for ts, line in stream.get("values", []):
                entries.append((int(ts), labels, line))
        entries.sort(key=lambda e: e[0], reverse=True)
        return entries[:limit]


class Tempo:
    def __init__(self, client: httpx.AsyncClient, base_url: str) -> None:
        self._c = client
        self._base = base_url

    async def search(self, traceql: str, start: datetime, end: datetime, limit: int) -> list[dict]:
        params = {"q": traceql, "start": int(start.timestamp()), "end": int(end.timestamp()), "limit": limit}
        body = await _get_json(self._c, f"{self._base}/api/search", "tempo", params=params)
        return list(body.get("traces") or [])


class Internal:
    """services/api and services/inference internal endpoints.

    services/api: the internal token in ``X-Onvizit-Internal-Token``; the ops user's JWT is forwarded in
    ``Authorization`` for audit and four-eyes. services/inference (``actor_role`` set): the internal
    token in ``Authorization: Bearer``, as inference reads it, plus ``X-Onvizit-Actor-Role``; inference
    binds the role to the token, and the user's JWT is never sent there (the operator role is checked
    and audited here before the call).
    """

    def __init__(
        self, client: httpx.AsyncClient, base_url: str, token: str, name: str, actor_role: str | None = None
    ) -> None:
        self._c = client
        self._base = base_url
        self._token = token
        self._name = name
        self._actor_role = actor_role

    def _headers(self, user_token: str | None) -> dict[str, str]:
        if self._actor_role:
            return {"Authorization": f"Bearer {self._token}", ACTOR_ROLE_HEADER: self._actor_role}
        h = {INTERNAL_TOKEN_HEADER: self._token}
        if user_token:
            h["Authorization"] = f"Bearer {user_token}"
        return h

    async def get(self, path: str, *, params: dict | None = None, user_token: str | None = None) -> Any:
        return await _get_json(
            self._c, f"{self._base}{path}", self._name, params=params or {}, headers=self._headers(user_token)
        )

    async def get_text(self, path: str, *, user_token: str | None = None) -> str:
        try:
            r = await self._c.get(f"{self._base}{path}", headers=self._headers(user_token))
        except httpx.HTTPError as exc:
            raise UpstreamError(
                f"{self._name}_unreachable",
                f"{_LABEL_TR.get(self._name, self._name)} kaynağına ulaşılamadı.",
                source=self._name,
                reason="unreachable",
            ) from exc
        if r.status_code >= 400:
            raise _http_error(self._name, r)
        return r.text

    async def get_bytes(self, path: str, *, user_token: str | None = None) -> tuple[bytes, str]:
        """(body, content type) of a binary GET; refusals are raised like :meth:`send`'s."""
        try:
            r = await self._c.get(f"{self._base}{path}", headers=self._headers(user_token))
        except httpx.HTTPError as exc:
            raise UpstreamError(f"{self._name}_unreachable", f"{self._name} kaynağına ulaşılamadı.") from exc
        if r.status_code >= 400:
            raise _refusal(self._name, r)
        return r.content, r.headers.get("content-type", "application/octet-stream")

    async def post_stream(self, path: str, *, json: Any, user_token: str | None = None) -> httpx.Response:
        """A POST whose (large) answer is passed on as it arrives. Returns the open response: the caller
        iterates ``aiter_raw`` and closes it. Refusals are read whole and raised like :meth:`send`'s."""
        request = self._c.build_request(
            "POST", f"{self._base}{path}", json=json, headers=self._headers(user_token)
        )
        try:
            r = await self._c.send(request, stream=True)
        except httpx.HTTPError as exc:
            raise UpstreamError(f"{self._name}_unreachable", f"{self._name} kaynağına ulaşılamadı.") from exc
        if r.status_code >= 400:
            try:
                with contextlib.suppress(httpx.HTTPError):
                    await r.aread()  # the refusal's code and message
            finally:
                await r.aclose()
            raise _refusal(self._name, r)
        return r

    async def get_checked(self, path: str, *, user_token: str | None = None) -> Any:
        """A JSON GET whose refusal (4xx code and message) is passed on to the operator."""
        try:
            r = await self._c.get(f"{self._base}{path}", headers=self._headers(user_token))
        except httpx.HTTPError as exc:
            raise UpstreamError(f"{self._name}_unreachable", f"{self._name} kaynağına ulaşılamadı.") from exc
        if r.status_code >= 400:
            raise _refusal(self._name, r)
        try:
            return r.json()
        except ValueError as exc:
            raise UpstreamError(f"{self._name}_bad_json", f"{self._name} yanıtı okunamadı.") from exc

    async def send(self, method: str, path: str, *, json: Any = None, user_token: str | None = None) -> Any:
        try:
            r = await self._c.request(
                method, f"{self._base}{path}", json=json, headers=self._headers(user_token)
            )
        except httpx.HTTPError as exc:
            raise UpstreamError(
                f"{self._name}_unreachable",
                f"{_LABEL_TR.get(self._name, self._name)} kaynağına ulaşılamadı.",
                source=self._name,
                reason="unreachable",
            ) from exc
        if r.status_code >= 400:
            err = _http_error(self._name, r)
            if err.code == f"{self._name}_http_{r.status_code}":
                err.message_tr = f"{_LABEL_TR.get(self._name, self._name)} isteği reddetti ({r.status_code})."
            err.status = r.status_code if r.status_code < 500 else 502
            err.retryable = r.status_code >= 500
            raise err
        return r.json() if r.content else None


def _refusal(name: str, r: httpx.Response) -> UpstreamError:
    message = f"{name} isteği reddetti ({r.status_code})."
    try:
        err = r.json().get("error", {})
        message = err.get("message_tr") or message
    except (ValueError, AttributeError):
        err = {}
    return UpstreamError(
        err.get("code") or f"{name}_http_{r.status_code}",
        message,
        status=r.status_code if r.status_code < 500 else 502,
        retryable=r.status_code >= 500,
    )


async def fetch_build_info(client: httpx.AsyncClient, url: str) -> Any:
    if not url:
        return None
    return await _get_json(client, url, "build_info")
