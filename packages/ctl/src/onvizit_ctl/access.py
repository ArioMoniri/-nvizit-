"""The two access links (contract section 2) and the kiosk browser's command line.

The pod's addresses are read from its network interfaces with an ``ioctl`` per interface: no packet is
sent. ``access.public_host`` wins when it is set, because the address seen from outside can differ.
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

from onvizit_ctl.config import Bootstrap

_SIOCGIFADDR = 0x8915
#: The kiosk browser is Chrome (owner decision 86.6); clips must play without a tap.
KIOSK_BROWSER = "google-chrome"
KIOSK_FLAGS = "--kiosk --autoplay-policy=no-user-gesture-required"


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
    """Where the panels are reached: the configured public host, else every interface address, else
    loopback (a machine with no network yet)."""
    if cfg.public_host:
        return [cfg.public_host]
    return detect() or ["127.0.0.1"]


def kiosk_command(cfg: Bootstrap, host: str) -> str:
    booth = f"{cfg.scheme}://{host}:{cfg.booth_port}"
    insecure = f" --unsafely-treat-insecure-origin-as-secure={booth}" if cfg.scheme == "http" else ""
    return f"{KIOSK_BROWSER} {KIOSK_FLAGS} --user-data-dir=<profile-dir>{insecure} {booth}"


def document(cfg: Bootstrap, host: str) -> dict[str, Any]:
    """The access-links document for one host (contract section 2)."""
    secure = cfg.scheme == "https"
    return {
        "scheme": cfg.scheme,
        "public_host": host,
        "booth_port": cfg.booth_port,
        "admin_port": cfg.admin_port,
        "booth_url": f"{cfg.scheme}://{host}:{cfg.booth_port}",
        "admin_url": f"{cfg.scheme}://{host}:{cfg.admin_port}",
        "microphone": "secure_context" if secure else "kiosk_flag_required",
        "kiosk_command": None if secure else kiosk_command(cfg, host),
    }


def text(cfg: Bootstrap, addresses: list[str]) -> str:
    lines = ["Önvizit kurulumu tamamlandı."]
    for host in addresses:
        doc = document(cfg, host)
        lines += [f"Hasta kabini   : {doc['booth_url']}", f"Yönetim paneli : {doc['admin_url']}"]
    if cfg.scheme == "https":
        lines.append(
            "Mikrofon       : sayfa güvenli (HTTPS). Kiosk tarayıcısında sertifikaya bir kez güvenin."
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
    every = {
        "links": [document(cfg, host) for host in addresses],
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
