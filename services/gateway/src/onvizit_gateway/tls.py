"""The certificate of the HTTPS scheme, and the note printed at start.

Browsers open the microphone only on a secure page. So the default scheme is HTTPS with a certificate
that is either supplied by the hospital (put the two files at the configured paths; they are used as
they are and never replaced) or generated here on first start and reused from then on, so the kiosk
browser has to trust it once only. Plain HTTP is the other choice; the note then carries the kiosk
browser command that marks this one address as secure (docs/contracts/onprem-v1.md, section 2).
"""

from __future__ import annotations

import datetime as dt
import ipaddress
import os
import time
from collections.abc import Iterable
from pathlib import Path
from typing import Literal

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

PANEL_LABEL = {"booth": "Hasta kabini   ", "admin": "Yönetim paneli "}
HOST_PLACEHOLDER = "<pod-ip>"
ALWAYS = ("127.0.0.1", "localhost")
PAIR_WAIT_S = 5.0
_HALF = "{missing}: missing, but the other half of the pair exists; supply both files or remove both"


class TlsError(RuntimeError):
    """The certificate files cannot be used; the message says which file and why."""


def _names(hosts: Iterable[str]) -> list[x509.GeneralName]:
    names: list[x509.GeneralName] = []
    for host in dict.fromkeys([*[h for h in hosts if h], *ALWAYS]):
        try:
            names.append(x509.IPAddress(ipaddress.ip_address(host)))
        except ValueError:
            names.append(x509.DNSName(host))
    return names


def _check_pair(cert_path: Path, key_path: Path) -> None:
    try:
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
    except (OSError, ValueError):
        raise TlsError(f"{cert_path}: not a readable PEM certificate") from None
    try:
        key = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
    except (OSError, ValueError, TypeError):
        raise TlsError(f"{key_path}: not a readable PEM private key without a passphrase") from None
    public = serialization.PublicFormat.SubjectPublicKeyInfo
    der = serialization.Encoding.DER
    if cert.public_key().public_bytes(der, public) != key.public_key().public_bytes(der, public):
        raise TlsError(f"{key_path}: the key does not match the certificate {cert_path}")


def ensure_certificate(
    cert_path: Path, key_path: Path, *, hosts: Iterable[str], valid_days: int = 825
) -> Literal["created", "reused"]:
    """Uses the pair that is there, or creates a self-signed one. Never replaces an existing file."""
    have_cert, have_key = cert_path.exists(), key_path.exists()
    if have_cert and have_key:
        _check_pair(cert_path, key_path)
        return "reused"
    if have_key:
        # The key is written first, so this is either the other gateway mid-way or half a supplied pair.
        return _wait_for_pair(cert_path, key_path)
    if have_cert:
        raise TlsError(_HALF.format(missing=key_path))
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "onvizit-pod")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=valid_days))
        .add_extension(x509.SubjectAlternativeName(_names(hosts)), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_encipherment=False,
                content_commitment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=False,
                crl_sign=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .sign(key, hashes.SHA256())
    )
    for folder in {cert_path.parent, key_path.parent}:
        if not folder.exists():
            folder.mkdir(parents=True, mode=0o700)
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    # O_EXCL: two gateways starting together cannot both write; the loser reuses the winner's pair.
    try:
        fd = os.open(key_path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return _wait_for_pair(cert_path, key_path)
    with os.fdopen(fd, "wb") as handle:
        handle.write(pem)
    tmp = cert_path.with_name(cert_path.name + ".tmp")
    tmp.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    os.replace(tmp, cert_path)
    return "created"


def _wait_for_pair(cert_path: Path, key_path: Path) -> Literal["reused"]:
    deadline = time.monotonic() + PAIR_WAIT_S
    while True:
        try:
            if not cert_path.exists():
                raise TlsError(_HALF.format(missing=cert_path))
            _check_pair(cert_path, key_path)
            return "reused"
        except TlsError:
            if time.monotonic() >= deadline:
                raise
        time.sleep(0.05)


def access_note(*, panel: str, scheme: str, host: str, port: int) -> str:
    """The link of this panel and, for the booth, how the microphone gets opened (contract section 2)."""
    url = f"{scheme}://{host or HOST_PLACEHOLDER}:{port}"
    lines = [f"{PANEL_LABEL[panel]}: {url}"]
    if panel != "booth":
        return "\n".join(lines)
    if scheme == "https":
        lines.append(
            "Mikrofon       : sayfa güvenli (HTTPS). Kiosk tarayıcısında sertifikaya bir kez güvenin."
        )
    else:
        lines.append(
            "Mikrofon       : HTTP üzerinde mikrofon kapalıdır. Kiosk tarayıcısını şu komutla başlatın:"
        )
        lines.append(
            "chromium --kiosk --user-data-dir=<profile-dir> "
            f"--unsafely-treat-insecure-origin-as-secure={url} {url}"
        )
    return "\n".join(lines)
