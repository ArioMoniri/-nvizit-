"""Addresses on the pod's own network, by literal or by host name, checked when set and when connecting.

An endpoint address set in the admin panel (``*.url``) must stay on the hospital's own network: a typing
mistake, or a name that DNS later points elsewhere, must never send patient text off the pod.

* An **address literal** must be loopback or private (as before).
* A **host name** is taken when every address it resolves to is loopback, RFC 1918 (``10/8``,
  ``172.16/12``, ``192.168/16``) or a unique local IPv6 address (``fc00::/7``). Link-local addresses
  (``169.254/16``, ``fe80::/10``, where cloud metadata services live) are refused for a name unless the
  name is listed in ``[network] allowed_hosts`` of the bootstrap file. A public address is always refused.
* With ``[network] allowed_hosts`` set, only the names listed there (exact, case-insensitive) are taken.

The same rule is applied again **at connect time** (:class:`OnNetTransport`): the name is resolved, every
address is checked, and the connection goes to a checked address. TLS still verifies the certificate
against the host name and sends it as SNI, and the ``Host`` header is unchanged, so a virtual host behind
a public wildcard certificate works. Only names :meth:`OnNetGuard.require` was told about are checked this
way; every other outbound call is unchanged.
"""

from __future__ import annotations

import ipaddress
import socket
import threading
from collections.abc import Callable, Iterable
from typing import Any
from urllib.parse import urlsplit

import anyio
import httpcore
import httpx

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
#: Host name -> the addresses it resolves to now (an empty list or ``OSError`` when it does not resolve).
Resolver = Callable[[str], list[str]]

_PRIVATE_NETS = tuple(
    ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7")
)
_LINK_LOCAL_NETS = tuple(ipaddress.ip_network(n) for n in ("169.254.0.0/16", "fe80::/10"))


class OffNetError(httpx.ConnectError):
    """A host name resolved to an address off the pod network (or not at all) when connecting."""


def system_resolver(host: str) -> list[str]:
    """Every address ``host`` resolves to (A and AAAA), in the resolver's order."""
    infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    return list(dict.fromkeys(str(info[4][0]).split("%", 1)[0] for info in infos))


def _literal(host: str) -> Address | None:
    try:
        return ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return None


def literal_on_net(address: Address) -> bool:
    """An address typed as it is: loopback or private (Python's ``is_private``, as always)."""
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    return address.is_loopback or address.is_private


def resolved_on_net(address: Address, *, link_local: bool = False) -> bool:
    """An address a name resolved to: loopback, RFC 1918 or ULA; link-local only when ``link_local``."""
    mapped = getattr(address, "ipv4_mapped", None)
    if mapped is not None:
        address = mapped
    if address.is_loopback or any(address in net for net in _PRIVATE_NETS):
        return True
    return link_local and any(address in net for net in _LINK_LOCAL_NETS)


class OnNetGuard:
    """The process's rule for endpoint host names: the allow list, the resolver, and the names whose
    connections are checked (see the module text). Thread-safe."""

    def __init__(self, resolver: Resolver = system_resolver, allowed_hosts: Iterable[str] = ()) -> None:
        self.resolver = resolver
        self._allowed = frozenset(h.strip().lower().rstrip(".") for h in allowed_hosts if h.strip())
        self._required: set[str] = set()
        self._lock = threading.Lock()

    def configure(
        self, *, allowed_hosts: Iterable[str] | None = None, resolver: Resolver | None = None
    ) -> None:
        if allowed_hosts is not None:
            self._allowed = frozenset(h.strip().lower().rstrip(".") for h in allowed_hosts if h.strip())
        if resolver is not None:
            self.resolver = resolver

    @property
    def allowed_hosts(self) -> frozenset[str]:
        return self._allowed

    def name_admitted(self, host: str) -> bool:
        """A host name may be used at all: no allow list, or the name is on it."""
        return not self._allowed or host.lower().rstrip(".") in self._allowed

    def addresses(self, host: str) -> list[Address]:
        """The checked addresses of ``host``; :class:`OffNetError` when it does not resolve, or when any
        address it resolves to is off the pod network (one public answer refuses the name)."""
        literal = _literal(host)
        if literal is not None:
            if not literal_on_net(literal):
                raise OffNetError("address is not on the pod network")
            return [literal]
        name = host.lower().rstrip(".")
        if name == "localhost":
            return [ipaddress.ip_address("127.0.0.1")]
        if not self.name_admitted(name):
            raise OffNetError("host name is not in network.allowed_hosts")
        try:
            raw = self.resolver(name)
        except (OSError, UnicodeError) as exc:
            raise OffNetError("host name does not resolve") from exc
        found: list[Address] = []
        for item in raw:
            address = _literal(str(item))
            if address is None:
                raise OffNetError("host name resolved to something that is not an address")
            found.append(address)
        if not found:
            raise OffNetError("host name does not resolve")
        link_local = name in self._allowed
        if not all(resolved_on_net(a, link_local=link_local) for a in found):
            raise OffNetError("host name resolves to an address off the pod network")
        return found

    def url_on_net(self, url: str, *, resolve: bool = True) -> bool:
        """An ``http(s)`` address on loopback or a private range (literal or by name), with no user name or
        password in it; the empty string (not set) passes. Without ``resolve`` a host name is only checked
        for its shape and the allow list (a stored value read back; the connection checks it again)."""
        if url == "":
            return True
        try:
            parts = urlsplit(url)
            host = parts.hostname or ""
            parts.port  # noqa: B018 - raises on a port that is not a number
        except ValueError:
            return False
        if parts.scheme not in {"http", "https"} or not host or parts.username or parts.password:
            return False
        if _literal(host) is not None or host == "localhost":
            return self._ok(host)
        if not _hostname_shape(host) or not self.name_admitted(host):
            return False
        return self._ok(host) if resolve else True

    def _ok(self, host: str) -> bool:
        try:
            self.addresses(host)
        except OffNetError:
            return False
        return True

    # ---- the names whose connections are checked
    def require(self, url_or_host: str) -> None:
        """Check every later connection to this URL's host (a name; a literal is checked by its value)."""
        host = (urlsplit(url_or_host).hostname if "://" in url_or_host else url_or_host) or ""
        host = host.lower().rstrip(".")
        if host:
            with self._lock:
                self._required.add(host)

    def required(self, host: str) -> bool:
        host = host.lower().rstrip(".")
        with self._lock:
            return host in self._required

    def forget(self) -> None:
        with self._lock:
            self._required.clear()


def _hostname_shape(host: str) -> bool:
    labels = host.rstrip(".").split(".")
    return len(host) <= 253 and all(
        0 < len(label) <= 63
        and label[0] != "-"
        and label[-1] != "-"
        and all(c.isalnum() or c in "-_" for c in label)
        and label.isascii()
        for label in labels
    )


#: The process-wide guard: the api and the speech service configure it at start from the bootstrap file.
GUARD = OnNetGuard()


class OnNetBackend(httpcore.AsyncNetworkBackend):
    """Connects to a checked address of a required host name; any other host as the inner backend does.
    The TLS layer above still gets the host name (SNI and certificate check), so nothing else changes."""

    def __init__(self, inner: httpcore.AsyncNetworkBackend, guard: OnNetGuard) -> None:
        self._inner = inner
        self._guard = guard

    async def connect_tcp(
        self,
        host: str,
        port: int,
        timeout: float | None = None,
        local_address: str | None = None,
        socket_options: Iterable[Any] | None = None,
    ) -> httpcore.AsyncNetworkStream:
        if not self._guard.required(host) or _literal(host) is not None:
            return await self._inner.connect_tcp(
                host, port, timeout=timeout, local_address=local_address, socket_options=socket_options
            )
        addresses = await anyio.to_thread.run_sync(self._guard.addresses, host)
        last: Exception | None = None
        for address in addresses:
            try:
                return await self._inner.connect_tcp(
                    str(address),
                    port,
                    timeout=timeout,
                    local_address=local_address,
                    socket_options=socket_options,
                )
            except (httpcore.ConnectError, httpcore.ConnectTimeout, OSError) as exc:
                last = exc
        assert last is not None  # noqa: S101 - addresses is never empty
        raise last

    async def connect_unix_socket(
        self, path: str, timeout: float | None = None, socket_options: Iterable[Any] | None = None
    ) -> httpcore.AsyncNetworkStream:
        return await self._inner.connect_unix_socket(path, timeout=timeout, socket_options=socket_options)

    async def sleep(self, seconds: float) -> None:
        await self._inner.sleep(seconds)


class OnNetTransport(httpx.AsyncHTTPTransport):
    """``httpx.AsyncHTTPTransport`` whose connections to required host names go through
    :class:`OnNetBackend` (no proxy: a pod address is never sent through an egress proxy)."""

    def __init__(self, guard: OnNetGuard | None = None, **kwargs: Any) -> None:
        kwargs.pop("proxy", None)
        super().__init__(**kwargs)
        pool = self._pool
        inner = getattr(pool, "_network_backend", None)
        if inner is None:  # pragma: no cover - an httpcore without the attribute
            raise RuntimeError("httpcore connection pool without a network backend")
        pool._network_backend = OnNetBackend(inner, guard or GUARD)  # type: ignore[union-attr]

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            return await super().handle_async_request(request)
        except OffNetError as exc:  # raised by the backend without the request: attach it
            raise OffNetError(str(exc), request=request) from exc


def pinned_transport(
    pins: Callable[[], Any],
    guard: OnNetGuard | None = None,
    **kwargs: Any,
) -> httpx.AsyncBaseTransport:
    """Both checks on one connection: a required host name resolved and every address checked (this
    module), the connection made to a checked address, then TLS verified against the name with the
    endpoint's optional key pin past expiry (``onvizit_obs.tlspin``). No proxy."""
    from onvizit_obs.tlspin import PinnedTransport

    return _OffNetRequest(
        PinnedTransport(pins, network_backend=OnNetBackend(httpcore.AnyIOBackend(), guard or GUARD), **kwargs)
    )


class _OffNetRequest(httpx.AsyncBaseTransport):
    """Attaches the request to an :class:`OffNetError` the network backend raised without one."""

    def __init__(self, inner: httpx.AsyncBaseTransport) -> None:
        self.inner = inner

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        try:
            return await self.inner.handle_async_request(request)
        except OffNetError as exc:
            raise OffNetError(str(exc), request=request) from exc

    async def aclose(self) -> None:
        await self.inner.aclose()
