"""The two access links (contract section 2) and the kiosk browser's command line.

The pod's addresses are read from its network interfaces with an ``ioctl`` per interface: no packet is
sent. ``access.public_host`` wins when it is set, because the address seen from outside can differ. In a
container the platform may map the panels' ports to another address and port altogether:
``access.public_booth_url`` and ``access.public_admin_url`` are then the links, and the inner addresses
are printed beside them for use on the machine itself (or through an SSH tunnel).
The links are printed at the end of setup and written to ``var/access-links.txt`` and
``var/access-links.json`` (the JSON follows ``docs/contracts/schemas/access-links.schema.json``).
"""

from __future__ import annotations

import fcntl
import ipaddress
import json
import os
import socket
import struct
from collections.abc import Callable
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from onvizit_ctl.config import Bootstrap, ConfigError, is_loopback

_SIOCGIFADDR = 0x8915
#: The kiosk browser is Chrome (owner decision 86.6); clips must play without a tap.
KIOSK_BROWSER = "google-chrome"
KIOSK_FLAGS = "--kiosk --autoplay-policy=no-user-gesture-required"


def kit_ca(cfg: Bootstrap) -> tuple[str, str]:
    """The kit CA's certificate (PEM, never its key) and its SHA-256 fingerprint as Windows, macOS and
    ChromeOS show it (``AA:BB:...``), for trusting it on a kiosk."""
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes

    path = cfg.tls_cert.parent / "ca.crt"
    try:
        pem = path.read_text(encoding="ascii")
        cert = x509.load_pem_x509_certificate(pem.encode())
    except (OSError, ValueError):
        raise ConfigError(
            "etc/tls/ca.crt: no kit CA here (a certificate supplied with --tls-cert, or an older kit: "
            "run the installer again to issue one)"
        ) from None
    return pem, cert.fingerprint(hashes.SHA256()).hex(":").upper()


def interface_addresses() -> list[str]:
    """IPv4 addresses of this machine's interfaces, without loopback and link-local ones."""
    found: set[str] = set()
    for _index, name in socket.if_nameindex():
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            try:
                packed = fcntl.ioctl(sock.fileno(), _SIOCGIFADDR, struct.pack("256s", name[:15].encode()))
            except OSError:
                continue  # no IPv4 address on this interface
        address = ipaddress.ip_address(socket.inet_ntoa(packed[20:24]))
        if not (address.is_loopback or address.is_link_local or address.is_unspecified):
            found.add(str(address))
    return sorted(found, key=ipaddress.ip_address)


def hosts(cfg: Bootstrap, detect: Callable[[], list[str]] = interface_addresses) -> list[str]:
    """Where the panels are reached: the configured public host, else the one listen address
    (``gateway.bind``), else every interface address, else loopback (a machine with no network yet)."""
    if cfg.public_host:
        return [cfg.public_host]
    if cfg.bind != "0.0.0.0":  # noqa: S104 - the panels listen on one address only
        return [cfg.bind]
    return detect() or ["127.0.0.1"]


_DEFAULT_PORTS = {"https": 443, "http": 80}


def with_port(url: str) -> str:
    """``scheme://host:port`` with the port always written (contract section 2), the path dropped."""
    parts = urlsplit(url)
    port = parts.port or _DEFAULT_PORTS[parts.scheme]
    return f"{parts.scheme}://{parts.hostname}:{port}"


def inner_urls(cfg: Bootstrap, host: str) -> tuple[str, str]:
    """The booth and admin addresses on this machine's own interfaces (the ports the gateways bind)."""
    return f"{cfg.scheme}://{host}:{cfg.booth_port}", f"{cfg.scheme}://{host}:{cfg.admin_port}"


def outside(cfg: Bootstrap) -> bool:
    """True when the platform maps a panel to another address (a public URL is set)."""
    return bool(cfg.public_booth_url or cfg.public_admin_url)


def secure_page(url: str) -> bool:
    """True when a browser opens the microphone on ``url`` without any flag: HTTPS, or plain HTTP on
    ``localhost``/a loopback address (the kiosk tunnel), which every browser treats as a secure context."""
    parts = urlsplit(url)
    return parts.scheme == "https" or is_loopback(parts.hostname or "")


def direct_flag_needed(url: str) -> bool:
    """True for a plain-HTTP link a kiosk opens on a direct port (not the tunnel's ``localhost``): the
    browser needs ``--unsafely-treat-insecure-origin-as-secure``. A loopback address keeps the hint too,
    since it stands for the pod's address as a kiosk on the network would type it."""
    parts = urlsplit(url)
    return parts.scheme == "http" and (parts.hostname or "") != "localhost"


def kiosk_command(cfg: Bootstrap, host: str) -> str:
    booth = with_port(cfg.public_booth_url) if cfg.public_booth_url else inner_urls(cfg, host)[0]
    insecure = f" --unsafely-treat-insecure-origin-as-secure={booth}" if direct_flag_needed(booth) else ""
    return f"{KIOSK_BROWSER} {KIOSK_FLAGS} --user-data-dir=<profile-dir>{insecure} {booth}"


def tunnel_url(cfg: Bootstrap) -> str:
    """The booth as a kiosk opens it through the SSH tunnel; empty when the tunnel listener is off."""
    return f"http://localhost:{cfg.booth_loopback_port}" if cfg.booth_loopback_port else ""


def document(cfg: Bootstrap, host: str) -> dict[str, Any]:
    """The access-links document for one host (contract section 2). A public URL, when set, is the link
    of its panel; ``booth_port``/``admin_port`` stay the ports the gateways bind inside."""
    inner_booth, inner_admin = inner_urls(cfg, host)
    booth = with_port(cfg.public_booth_url) if cfg.public_booth_url else inner_booth
    admin = with_port(cfg.public_admin_url) if cfg.public_admin_url else inner_admin
    shown = urlsplit(booth if cfg.public_booth_url else admin).hostname if outside(cfg) else host
    secure = secure_page(booth)
    return {
        "scheme": cfg.scheme,
        "public_host": shown or host,
        "booth_port": cfg.booth_port,
        "admin_port": cfg.admin_port,
        "booth_url": booth,
        "admin_url": admin,
        "microphone": "secure_context" if secure else "kiosk_flag_required",
        "kiosk_command": None if secure else kiosk_command(cfg, host),
    }


def text(cfg: Bootstrap, addresses: list[str]) -> str:
    lines = ["Önvizit kurulumu tamamlandı."]
    if outside(cfg):
        doc = document(cfg, addresses[0])
        lines += [f"Hasta kabini   : {doc['booth_url']}", f"Yönetim paneli : {doc['admin_url']}"]
        lines.append("Bu makinede    : (iç adresler; dışarıdan yalnızca platformun eşlediği adresler açılır)")
        for host in addresses:
            booth, admin = inner_urls(cfg, host)
            lines += [f"  kabin (iç)   : {booth}", f"  panel (iç)   : {admin}"]
    else:
        for host in addresses:
            doc = document(cfg, host)
            lines += [f"Hasta kabini   : {doc['booth_url']}", f"Yönetim paneli : {doc['admin_url']}"]
    if tunnel_url(cfg):
        lines.append(
            f"Kiosk tüneli   : {tunnel_url(cfg)} (SSH tüneliyle, sertifika gerekmez: "
            "scripts/kiosk/setup-kiosk, onvizitctl kiosk add)"
        )
    if not direct_flag_needed(document(cfg, addresses[0])["booth_url"]):
        lines.append(
            "Mikrofon       : sayfa güvenli. SSH tünelinde (localhost) sertifika gerekmez; doğrudan "
            "HTTPS adresinde kiosk tarayıcısında sertifikaya bir kez güvenin."
        )
    else:
        lines.append(
            "Mikrofon       : HTTP üzerinde mikrofon kapalıdır. Kiosk tarayıcısını şu komutla başlatın:"
        )
    lines.append(f"Kiosk (Chrome) : {kiosk_command(cfg, addresses[0])}")
    return "\n".join(lines) + "\n"


def write(cfg: Bootstrap, addresses: list[str]) -> Path:
    """Writes ``var/access-links.txt`` and ``.json`` beside the run folder, and ``access-links.hosts.json``
    (the links of every address and the kiosk line, for the admin panel's Erişim page); returns the text
    file."""
    folder = cfg.run_dir.parent
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / "access-links.txt"
    # With a public URL every address would repeat the same outside link: one entry is enough.
    shown = addresses[:1] if outside(cfg) else addresses
    every = {
        "links": [document(cfg, host) for host in shown],
        "kiosk_command": kiosk_command(cfg, addresses[0]),
    }
    for path, body in (
        (target, text(cfg, addresses)),
        (folder / "access-links.json", json.dumps(document(cfg, addresses[0]), indent=1) + "\n"),
        (folder / "access-links.hosts.json", json.dumps(every, indent=1) + "\n"),
    ):
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(body, encoding="utf-8")
        os.replace(tmp, path)
    return target
