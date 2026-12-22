"""The certificate of the HTTPS scheme, and the note printed at start.

Browsers open the microphone only on a secure page. So the default scheme is HTTPS with a certificate
that is either supplied by the hospital (put the two files at the configured paths; they are used as
they are and never replaced) or issued here by the kit's own certificate authority (``ca.crt`` and
``ca.key`` beside the server pair, made once). A kiosk trusts ``ca.crt`` once; the installer can then
issue the server certificate again for a new address (``--public-booth-url https://<ip>:<port>``,
``--bind``) without the kiosks noticing. A server certificate of an older kit (self-signed, no CA) is
replaced by a CA-issued one at the installer's next run, and the kiosks then trust ``ca.crt`` instead.
Plain HTTP is the other choice; the note then carries the kiosk browser command that marks this one
address as secure (docs/contracts/onprem-v1.md, section 2).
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
#: The common name of a server certificate made here (by the kit CA, or self-signed by an older kit).
SERVER_CN = "onvizit-pod"
CA_CN = "Onvizit kit CA"
CA_DAYS = 3650
CA_CERT, CA_KEY = "ca.crt", "ca.key"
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


def _write_key(path: Path, key: ec.EllipticCurvePrivateKey, *, exclusive: bool) -> bool:
    """Writes the key owner-only; False when ``exclusive`` and the file appeared meanwhile."""
    pem = key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    if not exclusive:
        tmp = path.with_name(path.name + ".tmp")
        fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as handle:
            handle.write(pem)
        os.replace(tmp, path)
        return True
    # O_EXCL: two gateways starting together cannot both write; the loser reuses the winner's pair.
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    except FileExistsError:
        return False
    with os.fdopen(fd, "wb") as handle:
        handle.write(pem)
    return True


def _write_cert(path: Path, cert: x509.Certificate, issuer: x509.Certificate | None = None) -> None:
    """The certificate, followed by its issuer's when given: the server then sends the whole chain, so a
    client that trusts either the kit CA or this file (an older kiosk setup) verifies it."""
    tmp = path.with_name(path.name + ".tmp")
    pem = cert.public_bytes(serialization.Encoding.PEM)
    if issuer is not None:
        pem += issuer.public_bytes(serialization.Encoding.PEM)
    tmp.write_bytes(pem)
    os.replace(tmp, path)


def _usage(*, ca: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=True,
        key_encipherment=False,
        content_commitment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=ca,
        crl_sign=ca,
        encipher_only=False,
        decipher_only=False,
    )


def ensure_ca(folder: Path) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    """The kit's certificate authority in ``folder`` (``ca.crt``, ``ca.key``), made once. Kiosks trust
    ``ca.crt``; its key never leaves the pod."""
    cert_path, key_path = folder / CA_CERT, folder / CA_KEY
    if not folder.exists():
        folder.mkdir(parents=True, mode=0o700)
    key = ec.generate_private_key(ec.SECP256R1())
    if key_path.exists() or not _write_key(key_path, key, exclusive=True):
        # Made before, or by the other gateway just now: wait for its certificate.
        deadline = time.monotonic() + PAIR_WAIT_S
        while not cert_path.exists() and time.monotonic() < deadline:
            time.sleep(0.05)
        try:
            cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
            loaded = serialization.load_pem_private_key(key_path.read_bytes(), password=None)
        except (OSError, ValueError, TypeError):
            raise TlsError(f"{cert_path}: the kit CA cannot be read") from None
        if not isinstance(loaded, ec.EllipticCurvePrivateKey):
            raise TlsError(f"{key_path}: not the kit CA's key")
        return cert, loaded
    # A random suffix: two pods never share a CA name, so a kiosk can trust both.
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, f"{CA_CN} {os.urandom(4).hex()}")])
    now = dt.datetime.now(dt.UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=CA_DAYS))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(_usage(ca=True), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    _write_cert(cert_path, cert)
    return cert, key


def _server_cert(
    key: ec.EllipticCurvePrivateKey,
    hosts: Iterable[str],
    valid_days: int,
    ca: tuple[x509.Certificate, ec.EllipticCurvePrivateKey],
) -> x509.Certificate:
    ca_cert, ca_key = ca
    now = dt.datetime.now(dt.UTC)
    return (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, SERVER_CN)]))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(days=valid_days))
        .add_extension(x509.SubjectAlternativeName(_names(hosts)), critical=False)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(_usage(ca=False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )


def names_of(cert: x509.Certificate) -> set[str]:
    """The DNS names and IP addresses a certificate is valid for."""
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    except x509.ExtensionNotFound:
        return set()
    return {
        *san.get_values_for_type(x509.DNSName),
        *(str(a) for a in san.get_values_for_type(x509.IPAddress)),
    }


def _made_here(cert: x509.Certificate, folder: Path) -> bool:
    """A server certificate of this kit: issued by the kit CA in ``folder``, or self-signed by an older
    kit. A certificate the hospital supplied is neither."""
    subject = cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)
    if not subject or subject[0].value != SERVER_CN:
        return False
    if cert.issuer == cert.subject:
        return True
    ca_path = folder / CA_CERT
    if not ca_path.exists():
        return False
    return x509.load_pem_x509_certificate(ca_path.read_bytes()).subject == cert.issuer


def ensure_certificate(
    cert_path: Path,
    key_path: Path,
    *,
    hosts: Iterable[str],
    valid_days: int = 825,
    add_names: bool = False,
) -> Literal["created", "reused", "reissued"]:
    """Uses the pair that is there, or issues one from the kit CA. A supplied pair is never replaced.
    With ``add_names`` (the installer) a pair made here that lacks one of ``hosts``, or was self-signed by
    an older kit, is issued again by the kit CA with the names it had and the new ones; a gateway at
    start never does that."""
    hosts = [h for h in hosts if h]
    have_cert, have_key = cert_path.exists(), key_path.exists()
    if have_cert and have_key:
        _check_pair(cert_path, key_path)
        if not add_names:
            return "reused"
        cert = x509.load_pem_x509_certificate(cert_path.read_bytes())
        wanted = {str(n.value) for n in _names(hosts)}
        legacy = cert.issuer == cert.subject  # self-signed by an older kit: moved to the kit CA once
        if not _made_here(cert, cert_path.parent) or (wanted <= names_of(cert) and not legacy):
            return "reused"
        ca = ensure_ca(cert_path.parent)
        key = ec.generate_private_key(ec.SECP256R1())
        renewed = _server_cert(key, [*sorted(names_of(cert)), *hosts], valid_days, ca)
        _write_key(key_path, key, exclusive=False)
        _write_cert(cert_path, renewed, ca[0])
        return "reissued"
    if have_key:
        # The key is written first, so this is either the other gateway mid-way or half a supplied pair.
        return _wait_for_pair(cert_path, key_path)
    if have_cert:
        raise TlsError(_HALF.format(missing=key_path))
    for folder in {cert_path.parent, key_path.parent}:
        if not folder.exists():
            folder.mkdir(parents=True, mode=0o700)
    ca = ensure_ca(cert_path.parent)
    key = ec.generate_private_key(ec.SECP256R1())
    if not _write_key(key_path, key, exclusive=True):
        return _wait_for_pair(cert_path, key_path)
    _write_cert(cert_path, _server_cert(key, hosts, valid_days, ca), ca[0])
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
