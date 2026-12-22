"""Certificate expiry of the hospital's endpoints and the admin's pin past expiry, against a local TLS
server whose certificate has expired (the speech service's certificate runs out before the hospital
renews it)."""

from __future__ import annotations

import datetime as dt
import socket
import ssl
import threading
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

from onvizit_obs import tlspin

NOW = dt.datetime.now(dt.UTC)


def _ca(name: str) -> tuple[x509.Certificate, ec.EllipticCurvePrivateKey]:
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    usage = x509.KeyUsage(True, False, False, False, False, True, True, False, False)
    cert = (
        x509.CertificateBuilder().subject_name(subject).issuer_name(subject).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(NOW - dt.timedelta(days=400))
        .not_valid_after(NOW + dt.timedelta(days=400))
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(usage, critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    return cert, key


def _leaf(ca, *, expires_in_days: float, name: str = "localhost", key=None):
    ca_cert, ca_key = ca
    key = key or ec.generate_private_key(ec.SECP256R1())
    after = NOW + dt.timedelta(days=expires_in_days)
    cert = (
        x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
        .issuer_name(ca_cert.subject).public_key(key.public_key()).serial_number(x509.random_serial_number())
        .not_valid_before(min(after, NOW) - dt.timedelta(days=90)).not_valid_after(after)
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), False)
        .sign(ca_key, hashes.SHA256())
    )  # fmt: skip
    return cert, key


class Server:
    """An HTTPS server on loopback answering ``200 ok``; it records whether any request bytes arrived."""

    def __init__(self, folder: Path, cert: x509.Certificate, key: ec.EllipticCurvePrivateKey) -> None:
        (folder / "s.crt").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
        pem = key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
        (folder / "s.key").write_bytes(pem)
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(folder / "s.crt", folder / "s.key")
        self.listener = socket.create_server(("127.0.0.1", 0))
        self.port = self.listener.getsockname()[1]
        self.requests = 0
        self._stop = False
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        while not self._stop:
            try:
                conn, _ = self.listener.accept()
            except OSError:
                return
            try:
                with self.context.wrap_socket(conn, server_side=True) as tls:
                    data = tls.recv(65536)
                    if data:
                        self.requests += 1
                        tls.sendall(b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\nok")
            except (OSError, ssl.SSLError):
                pass

    def close(self) -> None:
        self._stop = True
        self.listener.close()


@pytest.fixture
def ca(tmp_path: Path):
    cert, key = _ca("Hospital test CA")
    (tmp_path / "ca.pem").write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    return cert, key


@pytest.fixture
def serve(tmp_path: Path) -> Iterator:
    made: list[Server] = []

    def start(cert, key) -> Server:
        server = Server(tmp_path, cert, key)
        made.append(server)
        return server

    yield start
    for server in made:
        server.close()


def _client(tmp_path: Path, pins: dict[str, str]) -> httpx.AsyncClient:
    trusted = lambda: ssl.create_default_context(cafile=str(tmp_path / "ca.pem"))  # noqa: E731
    return httpx.AsyncClient(transport=tlspin.PinnedTransport(lambda: pins, context=trusted), timeout=5)


def _pin(cert: x509.Certificate) -> str:
    return tlspin.spki_sha256(cert.public_bytes(serialization.Encoding.DER))


async def test_a_valid_certificate_is_used_with_or_without_a_pin(tmp_path, ca, serve) -> None:
    cert, key = _leaf(ca, expires_in_days=18)
    server = serve(cert, key)
    url = f"https://localhost:{server.port}/v1/audio/transcriptions"
    for pins in ({}, {f"localhost:{server.port}": "0" * 64}):
        async with _client(tmp_path, pins) as client:
            assert (await client.get(url)).text == "ok"


async def test_an_expired_certificate_fails_closed_without_a_pin(tmp_path, ca, serve) -> None:
    cert, key = _leaf(ca, expires_in_days=-3)
    server = serve(cert, key)
    async with _client(tmp_path, {}) as client:
        with pytest.raises(httpx.ConnectError, match="expired"):
            await client.get(f"https://localhost:{server.port}/")
    assert server.requests == 0


async def test_the_pinned_key_keeps_working_past_expiry(tmp_path, ca, serve) -> None:
    cert, key = _leaf(ca, expires_in_days=-3)
    server = serve(cert, key)
    async with _client(tmp_path, {f"localhost:{server.port}": _pin(cert)}) as client:
        assert (await client.post(f"https://localhost:{server.port}/stt", content=b"audio")).text == "ok"
    assert server.requests == 1


async def test_another_key_is_refused_before_anything_is_sent(tmp_path, ca, serve) -> None:
    cert, key = _leaf(ca, expires_in_days=-3)
    server = serve(cert, key)
    other, _ = _leaf(ca, expires_in_days=30)
    async with _client(tmp_path, {f"localhost:{server.port}": _pin(other)}) as client:
        with pytest.raises(httpx.ConnectError, match="tls_pin_mismatch"):
            await client.post(f"https://localhost:{server.port}/stt", content=b"audio")
    assert server.requests == 0, "no audio reaches a key that is not the pinned one"


async def test_the_name_and_the_chain_must_still_verify(tmp_path, ca, serve) -> None:
    # the pinned key, but presented for another name
    cert, key = _leaf(ca, expires_in_days=-3, name="other.example")
    server = serve(cert, key)
    async with _client(tmp_path, {f"localhost:{server.port}": _pin(cert)}) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get(f"https://localhost:{server.port}/")
    # the pinned key, signed by a CA that is not trusted
    stranger = _ca("Stranger CA")
    cert, key = _leaf(stranger, expires_in_days=-3)
    server = serve(cert, key)
    async with _client(tmp_path, {f"localhost:{server.port}": _pin(cert)}) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get(f"https://localhost:{server.port}/")
    assert server.requests == 0


async def test_inspect_reads_the_dates_and_the_key_and_expiry_grades_them(ca, serve) -> None:
    cert, key = _leaf(ca, expires_in_days=18.5)
    server = serve(cert, key)
    info = tlspin.inspect(f"https://localhost:{server.port}/x", timeout=3)
    assert info is not None and info.spki_sha256 == _pin(cert) and info.days_left() == 18
    assert tlspin.expiry(info) == ("warn", "expires_21d", 18)
    assert tlspin.inspect("http://localhost:1/") is None
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        free = closed.getsockname()[1]
    assert tlspin.inspect(f"https://localhost:{free}/", timeout=0.5) is None


@pytest.mark.parametrize(
    ("days", "pin", "graded"),
    [
        (40, "", ("ok", "valid")),
        (20.5, "", ("warn", "expires_21d")),
        (6.5, "", ("warn", "expires_7d")),
        (0.5, "", ("warn", "expires_1d")),
        (-2, "", ("fail", "expired")),
        (-2, "same", ("warn", "expired_pinned")),
        (-2, "f" * 64, ("fail", "pin_mismatch")),
    ],
)
def test_expiry_warns_21_7_and_1_days_before(days: float, pin: str, graded: tuple[str, str]) -> None:
    info = tlspin.CertInfo(NOW + dt.timedelta(days=days), "a" * 64)
    assert tlspin.expiry(info, "a" * 64 if pin == "same" else pin, now=NOW)[:2] == graded


def test_pin_key_is_host_and_port() -> None:
    assert tlspin.pin_key("https://STT.example/v1/audio") == "stt.example:443"
    assert tlspin.pin_key("https://10.0.0.5:8443") == "10.0.0.5:8443"
    assert tlspin.pin_key("http://10.0.0.5:8443") == ""
