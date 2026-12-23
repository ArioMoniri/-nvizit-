"""A one-request SNTP client (RFC 4330), standard library only: how far this machine's clock is from a
time server's, for the hourly refresh of the clock offset (:mod:`onvizit_api.clock_sync`). ``onvizitctl``
has the same client (``onvizit_ctl.sntp``, for ``auth clock-offset --from-ntp``): that package may not
import this one, and this one does not depend on it.

The answer is checked before it is believed: a server reply (mode 4) of a synchronised server (stratum
1-15, leap indicator not 3) that echoes our transmit time. Nothing else is read from the packet.
"""

from __future__ import annotations

import email.utils
import os
import re
import socket
import ssl
import struct
import time
import urllib.error
import urllib.request
from urllib.parse import urlsplit

__all__ = ["NTP_PORT", "SntpError", "check_server", "http_offset", "is_url", "offset", "split_host"]

NTP_PORT = 123
#: Seconds from 1900-01-01 (NTP's era 0) to 1970-01-01.
_EPOCH = 2_208_988_800
_PACKET = struct.Struct("!B B b b 11I")
_NAME = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9.-]{0,251}[A-Za-z0-9])?")
_V6 = re.compile(r"[0-9A-Fa-f:.]{2,45}")


class SntpError(Exception):
    """The server did not answer, or answered something that is not a usable time. The message is a
    closed reason (``unreachable``, ``timeout``, ``bad_answer``, ``unsynchronised``), never a packet."""


def split_host(text: str) -> tuple[str, int]:
    """``host``, ``host:port``, an IPv6 address, or ``[v6]:port`` -> (host, port). Raises ValueError."""
    text, port = text.strip(), str(NTP_PORT)
    bracketed = re.fullmatch(r"\[([0-9A-Fa-f:.]+)\](?::(\d{1,5}))?", text)
    if bracketed:
        host, port = bracketed.group(1), bracketed.group(2) or port
    elif text.count(":") == 1:
        host, port = text.split(":")
    else:
        host = text
    if not (_NAME.fullmatch(host) or (":" in host and _V6.fullmatch(host))) or not port.isdigit():
        raise ValueError("an NTP server is a host name or an address, optionally with :port")
    if not 0 < int(port) < 65536:
        raise ValueError("an NTP port is 1-65535")
    return host, int(port)


def is_url(server: str) -> bool:
    """True for an ``http(s)://`` address: its ``Date`` header is the time source (no UDP 123 needed)."""
    return server.strip().lower().startswith(("http://", "https://"))


def check_server(text: str) -> str:
    """A time source as configured: ``host``, ``host:port``, an address, or an ``http(s)://host[:port]``
    address whose ``Date`` header is read. Returns it trimmed; raises ValueError otherwise."""
    text = text.strip()
    if is_url(text):
        parts = urlsplit(text)
        try:
            port = parts.port
        except ValueError:
            raise ValueError("a time address is http(s)://host[:port]") from None
        if not parts.hostname or parts.username or parts.password or (port is not None and port <= 0):
            raise ValueError("a time address is http(s)://host[:port]")
        return text
    split_host(text)
    return text


def http_offset(url: str, *, timeout: float = 3.0, clock=time.time) -> float:
    """Seconds to add to this machine's clock to get the clock of an HTTP server, from the ``Date`` header
    (RFC 9110 section 6.6.1) of a ``HEAD /``: whole seconds, so good to about one second, which is far
    inside the one-time code window. Any answer carries the header, an error status too. Nothing is sent
    but the request line; the certificate is not checked (the header is all that is read, as an NTP
    answer is unauthenticated too) and no proxy is used: the server is on the hospital's network."""
    parts = urlsplit(url.strip())
    if parts.scheme not in ("http", "https") or not parts.hostname:
        raise ValueError("a time address is http(s)://host[:port]")
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    opener = urllib.request.build_opener(
        urllib.request.ProxyHandler({}), urllib.request.HTTPSHandler(context=context)
    )
    request = urllib.request.Request(f"{parts.scheme}://{parts.netloc}/", method="HEAD")  # noqa: S310
    sent = clock()
    try:
        with opener.open(request, timeout=timeout) as answer:
            date = answer.headers.get("Date")
    except urllib.error.HTTPError as exc:
        date = exc.headers.get("Date")
    except TimeoutError:
        raise SntpError("timeout") from None
    except (OSError, ValueError):
        raise SntpError("unreachable") from None
    received = clock()
    try:
        server = email.utils.parsedate_to_datetime(date or "").timestamp()
    except (TypeError, ValueError, IndexError):
        raise SntpError("bad_answer") from None
    # The header is cut to the second: the server's time was somewhere in [server, server + 1).
    return server + 0.5 - (sent + received) / 2


def _ntp(seconds: float) -> tuple[int, int]:
    whole = int(seconds) + _EPOCH
    return whole & 0xFFFFFFFF, int((seconds % 1) * 2**32) & 0xFFFFFFFF


def _unix(high: int, low: int) -> float:
    return high - _EPOCH + low / 2**32


def offset(server: str, *, timeout: float = 3.0, clock=time.time) -> float:
    """Seconds to add to this machine's clock to get the server's (positive: this clock is behind). An
    ``http(s)://`` address is read with :func:`http_offset` instead of SNTP."""
    if is_url(server):
        return http_offset(server, timeout=timeout, clock=clock)
    host, port = split_host(server)
    try:
        family, kind, proto, _, address = socket.getaddrinfo(host, port, type=socket.SOCK_DGRAM)[0]
    except (OSError, UnicodeError):
        raise SntpError("unreachable") from None
    # The transmit time we send is random in its low bits, so a reply must echo exactly this request.
    sent = clock()
    high, low = _ntp(sent)
    low ^= int.from_bytes(os.urandom(2), "big")
    request = _PACKET.pack(0b00_100_011, 0, 0, 0, *([0] * 9), high, low)  # LI 0, version 4, mode 3
    try:
        with socket.socket(family, kind, proto) as sock:
            sock.settimeout(timeout)
            sock.sendto(request, address)
            data, _ = sock.recvfrom(512)
            received = clock()
    except TimeoutError:
        raise SntpError("timeout") from None
    except OSError:
        raise SntpError("unreachable") from None
    if len(data) < _PACKET.size:
        raise SntpError("bad_answer")
    first, stratum, *_rest = _PACKET.unpack_from(data)
    words = _PACKET.unpack_from(data)[4:]
    origin, server_received, server_sent = words[5:7], words[7:9], words[9:11]
    if first & 0b111 != 4 or origin != (high, low):
        raise SntpError("bad_answer")
    if first >> 6 == 3 or not 1 <= stratum <= 15 or server_sent == (0, 0):
        raise SntpError("unsynchronised")
    t1, t4 = _unix(high, low), received
    t2, t3 = _unix(*server_received), _unix(*server_sent)
    return ((t2 - t1) + (t3 - t4)) / 2
