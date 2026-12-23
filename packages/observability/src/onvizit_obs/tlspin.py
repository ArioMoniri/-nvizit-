"""Certificates of the hospital's HTTPS endpoints: how long they are valid, and the pin past expiry.

The hospital renews its certificates on its own schedule, not ours. So:

* :func:`inspect` reads an endpoint's certificate (a TLS handshake, nothing sent) and :func:`expiry` grades
  it: a warning 21, 7 and 1 days before it expires (``onvizitctl health``, the admin panel).
* An admin may set a per-endpoint pin (``<endpoint>.tls_pin_sha256``, the SHA-256 of the certificate's
  public key, audited like every setting). :class:`PinnedTransport` then keeps using **that exact key**
  once the certificate has expired: the chain must still verify against the trusted roots and the host
  name must still match; only the dates are no longer checked, and only for a key equal to the pin.
  Without a pin, or with another key, an expired certificate fails closed as before. A certificate that
  is still valid is used as always, pin or not.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import socket
import ssl
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpcore
import httpx

#: OpenSSL's X509_V_FLAG_NO_CHECK_TIME: verify the chain and the name, not the validity dates.
NO_CHECK_TIME = 0x200000
#: OpenSSL's X509_V_ERR_CERT_HAS_EXPIRED.
CERT_HAS_EXPIRED = 10
WARN_DAYS = (21, 7, 1)
PIN_LENGTH = 64


class PinMismatchError(httpcore.ConnectError):
    """The endpoint's certificate has expired and its key is not the pinned one."""


def spki_sha256(der: bytes) -> str:
    """SHA-256 (hex) of a DER certificate's SubjectPublicKeyInfo: what ``tls_pin_sha256`` holds."""
    from cryptography import x509
    from cryptography.hazmat.primitives import serialization

    key = x509.load_der_x509_certificate(der).public_key()
    spki = key.public_bytes(serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    return hashlib.sha256(spki).hexdigest()


def pin_key(url: str) -> str:
    """``host:port`` of an https URL (port 443 when none is written); empty for anything else."""
    parts = urlsplit(url)
    if parts.scheme != "https" or not parts.hostname:
        return ""
    try:
        port = parts.port or 443
    except ValueError:
        return ""
    return f"{parts.hostname.lower()}:{port}"


@dataclass(frozen=True)
class CertInfo:
    not_after: dt.datetime
    spki_sha256: str

    def days_left(self, now: dt.datetime | None = None) -> int:
        return (self.not_after - (now or dt.datetime.now(dt.UTC))).days


def inspect(url: str, timeout: float = 3.0) -> CertInfo | None:
    """The certificate an https endpoint presents (read without trusting it; nothing is sent). None when
    the URL is not https or the endpoint does not answer. No proxy: hospital endpoints only."""
    key = pin_key(url)
    if not key:
        return None
    host, port = key.rsplit(":", 1)
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE  # reading the dates and the key only
    try:
        with socket.create_connection((host, int(port)), timeout=timeout) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                der = tls.getpeercert(binary_form=True)
    except (OSError, ValueError):
        return None
    if not der:
        return None
    from cryptography import x509

    cert = x509.load_der_x509_certificate(der)
    return CertInfo(cert.not_valid_after_utc, spki_sha256(der))


def expiry(info: CertInfo, pin: str = "", now: dt.datetime | None = None) -> tuple[str, str, int]:
    """``(status, code, days_left)``: ``ok``; ``warn`` 21, 7 and 1 days before expiry (codes
    ``expires_21d``, ``expires_7d``, ``expires_1d``); expired, ``warn`` ``expired_pinned`` while the pin is
    the key it presents, else ``fail`` ``expired`` (or ``pin_mismatch``)."""
    days = info.days_left(now)
    if info.not_after <= (now or dt.datetime.now(dt.UTC)):
        if pin and pin == info.spki_sha256:
            return "warn", "expired_pinned", days
        return "fail", ("pin_mismatch" if pin else "expired"), days
    for limit in sorted(WARN_DAYS):
        if days < limit:
            return "warn", f"expires_{limit}d", days
    return "ok", "valid", days


def _expired(exc: BaseException) -> bool:
    seen: BaseException | None = exc
    while seen is not None:
        if isinstance(seen, ssl.SSLCertVerificationError):
            return seen.verify_code == CERT_HAS_EXPIRED
        seen = seen.__cause__ or seen.__context__
    return False


class _PinnedStream(httpcore.AsyncNetworkStream):
    """A TCP stream whose TLS handshake falls back to the pinned key when the certificate has expired."""

    def __init__(self, inner: httpcore.AsyncNetworkStream, backend: _PinnedBackend, connect: Any) -> None:
        self._inner, self._backend, self._connect = inner, backend, connect

    async def read(self, max_bytes: int, timeout: float | None = None) -> bytes:
        return await self._inner.read(max_bytes, timeout)

    async def write(self, buffer: bytes, timeout: float | None = None) -> None:
        await self._inner.write(buffer, timeout)

    async def aclose(self) -> None:
        await self._inner.aclose()

    def get_extra_info(self, info: str) -> Any:
        return self._inner.get_extra_info(info)

    async def start_tls(
        self, ssl_context: ssl.SSLContext, server_hostname: str | None = None, timeout: float | None = None
    ) -> httpcore.AsyncNetworkStream:
        host, port = self._connect["host"], self._connect["port"]
        pin = self._backend.pins().get(f"{str(host).lower()}:{port}", "")
        try:
            return await self._inner.start_tls(ssl_context, server_hostname, timeout)
        except httpcore.ConnectError as exc:
            if not pin or not _expired(exc):
                raise
        # Expired, and a pin is set: a new connection, the chain and name checked without the dates, and
        # the key it presents must be the pinned one before a byte of the request is sent.
        raw = await self._backend.inner.connect_tcp(**self._connect)
        tls = await raw.start_tls(self._backend.relaxed(ssl_context), server_hostname, timeout)
        ssl_object = tls.get_extra_info("ssl_object")
        der = ssl_object.getpeercert(binary_form=True) if ssl_object is not None else None
        if not der or spki_sha256(der) != pin:
            await tls.aclose()
            raise PinMismatchError("tls_pin_mismatch: the expired certificate's key is not the pinned one")
        return tls


class _PinnedBackend(httpcore.AsyncNetworkBackend):
    def __init__(
        self,
        pins: Callable[[], Mapping[str, str]],
        relaxed: Callable[[ssl.SSLContext], ssl.SSLContext],
        inner: httpcore.AsyncNetworkBackend | None = None,
    ) -> None:
        self.inner = inner or httpcore.AnyIOBackend()
        self.pins, self.relaxed = pins, relaxed

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Any = None,
    ) -> httpcore.AsyncNetworkStream:
        connect = {
            "host": host,
            "port": port,
            "timeout": timeout,
            "local_address": local_address,
            "socket_options": socket_options,
        }
        return _PinnedStream(await self.inner.connect_tcp(**connect), self, connect)

    async def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options: Any = None
    ) -> httpcore.AsyncNetworkStream:
        return await self.inner.connect_unix_socket(path, timeout, socket_options)

    async def sleep(self, seconds: float) -> None:
        await self.inner.sleep(seconds)


class PinnedTransport(httpx.AsyncHTTPTransport):
    """``httpx.AsyncHTTPTransport`` whose connections accept an expired certificate of a pinned key.

    ``pins`` gives ``host:port`` -> pin (see :func:`pin_key`), read at each new connection, so a pin set in
    the admin panel applies at once. ``context`` makes an ``ssl.SSLContext`` (default: httpx's own); the
    one for an expired, pinned key is the same with the dates left out. ``network_backend`` makes the TCP
    connections (default anyio's): ``onvizit_obs.onnet.OnNetBackend`` there checks a host name's addresses
    first, and the TLS checks (and the pin) still apply to the name.
    """

    def __init__(
        self,
        pins: Callable[[], Mapping[str, str]],
        *,
        context: Callable[[], ssl.SSLContext] | None = None,
        limits: httpx.Limits | None = None,
        network_backend: httpcore.AsyncNetworkBackend | None = None,
    ) -> None:
        make = context or httpx.create_ssl_context
        strict = make()
        super().__init__(verify=strict)
        undated = make()
        undated.verify_flags |= NO_CHECK_TIME
        limits = limits or httpx.Limits(
            max_connections=100, max_keepalive_connections=20, keepalive_expiry=5.0
        )
        # httpx builds its connection pool in __init__; the same pool, with the pinning network backend.
        self._pool = httpcore.AsyncConnectionPool(
            ssl_context=strict,
            max_connections=limits.max_connections,
            max_keepalive_connections=limits.max_keepalive_connections,
            keepalive_expiry=limits.keepalive_expiry,
            network_backend=_PinnedBackend(pins, lambda _strict: undated, network_backend),
        )
