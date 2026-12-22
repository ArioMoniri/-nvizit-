"""Endpoint addresses by host name: on the pod network only, when set and on every connection."""

from __future__ import annotations

import datetime as dt
import ipaddress
import ssl
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from onvizit_obs.onnet import OffNetError, OnNetGuard, OnNetTransport

NAMES = {
    "stt.pod.test": ["10.20.30.40"],
    "both.pod.test": ["192.168.1.9", "fd00::9"],
    "loop.pod.test": ["127.0.0.1", "::1"],
    "public.test": ["203.0.113.7"],
    "mixed.test": ["10.0.0.1", "8.8.8.8"],
    "meta.test": ["169.254.169.254"],
    "cgnat.test": ["100.64.0.1"],
}


def resolver(host: str) -> list[str]:
    if host not in NAMES:
        raise OSError("no such host")
    return NAMES[host]


@pytest.mark.parametrize(
    ("url", "ok"),
    [
        ("", True),
        ("https://stt.pod.test/v1/audio/transcriptions", True),
        ("https://both.pod.test:8443", True),
        ("http://loop.pod.test:8080", True),
        ("http://localhost:8790", True),
        ("http://10.1.2.3:80", True),
        ("http://[fd12::1]:80", True),
        ("https://public.test/v1", False),
        ("https://mixed.test/v1", False),
        ("https://meta.test/latest", False),
        ("https://cgnat.test", False),
        ("https://unknown.test", False),
        ("https://8.8.8.8", False),
        ("https://user:pw@stt.pod.test", False),
        ("ftp://stt.pod.test", False),
        ("https://stt.pod.test:notaport", False),
        ("https://bad_host!.test", False),
    ],
)
def test_a_name_is_taken_when_every_address_is_loopback_or_private(url, ok):
    assert OnNetGuard(resolver).url_on_net(url) is ok


def test_without_resolving_a_name_is_checked_for_its_shape_and_the_list_only():
    guard = OnNetGuard(resolver)
    assert guard.url_on_net("https://public.test", resolve=False)  # checked again when connecting
    assert not guard.url_on_net("https://8.8.8.8", resolve=False)
    listed = OnNetGuard(resolver, allowed_hosts=["stt.pod.test"])
    assert listed.url_on_net("https://STT.pod.test.", resolve=False)
    assert not listed.url_on_net("https://both.pod.test", resolve=False)


def test_the_allow_list_is_exact_and_lets_a_listed_name_be_link_local():
    guard = OnNetGuard(resolver, allowed_hosts=["stt.pod.test", "meta.test"])
    assert guard.url_on_net("https://stt.pod.test")
    assert not guard.url_on_net("https://both.pod.test"), "a name not on the list"
    assert guard.url_on_net("https://meta.test"), "listed: link-local allowed"
    assert not OnNetGuard(resolver, allowed_hosts=["public.test"]).url_on_net("https://public.test")
    assert guard.url_on_net("http://10.1.2.3"), "an address literal is not a name"


class _Server:
    def __init__(self, context: ssl.SSLContext | None = None) -> None:
        hosts = self.hosts = []

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: object) -> None:
                return

            def do_GET(self) -> None:
                hosts.append(self.headers["host"])
                self.send_response(200)
                self.send_header("content-length", "2")
                self.end_headers()
                self.wfile.write(b"ok")

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        if context is not None:
            self.httpd.socket = context.wrap_socket(self.httpd.socket, server_side=True)
        self.port = self.httpd.server_address[1]
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def stop(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


async def test_a_required_name_connects_to_a_checked_address_and_keeps_its_host_header():
    server = _Server()
    guard = OnNetGuard(lambda host: ["127.0.0.1"])
    guard.require("http://svc.pod.test")
    async with httpx.AsyncClient(transport=OnNetTransport(guard)) as client:
        resp = await client.get(f"http://svc.pod.test:{server.port}/x")
    server.stop()
    assert resp.status_code == 200 and server.hosts == [f"svc.pod.test:{server.port}"]


@pytest.mark.parametrize("answer", [["203.0.113.7"], ["127.0.0.1", "8.8.8.8"], ["169.254.169.254"]])
async def test_a_required_name_that_dns_moved_off_the_pod_is_refused_before_connecting(answer):
    server = _Server()
    guard = OnNetGuard(lambda host: answer)
    guard.require("svc.pod.test")
    async with httpx.AsyncClient(transport=OnNetTransport(guard)) as client:
        with pytest.raises(OffNetError) as err:
            await client.get(f"http://svc.pod.test:{server.port}/x")
    server.stop()
    assert server.hosts == [] and err.value.request.url.host == "svc.pod.test"


async def test_a_name_nobody_required_is_connected_as_before():
    server = _Server()
    guard = OnNetGuard(lambda host: ["203.0.113.7"])  # would be refused, but is never asked
    async with httpx.AsyncClient(transport=OnNetTransport(guard)) as client:
        assert (await client.get(f"http://localhost:{server.port}/x")).status_code == 200


def _certificate(tmp_path: Path, name: str) -> tuple[Path, Path, Path]:
    """A CA and a server certificate for ``name`` (no IP address in it)."""
    pytest.importorskip("cryptography")
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    now = dt.datetime.now(dt.UTC)
    ca_key = ec.generate_private_key(ec.SECP256R1())
    ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "test ca")])
    ca = (
        x509.CertificateBuilder()
        .subject_name(ca_name)
        .issuer_name(ca_name)
        .public_key(ca_key.public_key())
        .serial_number(1)
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(hours=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                key_cert_sign=True,
                crl_sign=True,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(ca_key.public_key()), critical=False)
        .sign(ca_key, hashes.SHA256())
    )
    key = ec.generate_private_key(ec.SECP256R1())
    cert = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)]))
        .issuer_name(ca_name)
        .public_key(key.public_key())
        .serial_number(2)
        .not_valid_before(now - dt.timedelta(minutes=5))
        .not_valid_after(now + dt.timedelta(hours=1))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName(name)]), critical=False)
        .add_extension(
            x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False
        )
        .sign(ca_key, hashes.SHA256())
    )
    pem = serialization.Encoding.PEM
    paths = tmp_path / "ca.pem", tmp_path / "cert.pem", tmp_path / "key.pem"
    paths[0].write_bytes(ca.public_bytes(pem))
    paths[1].write_bytes(cert.public_bytes(pem))
    paths[2].write_bytes(
        key.private_bytes(pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    return paths


async def test_tls_is_verified_against_the_name_and_sends_it_as_sni(tmp_path):
    """A hospital service behind a certificate for its name, reached at a private address: the client
    connects to the address and still checks the certificate for the name (and sends it as SNI)."""
    ca, cert, key = _certificate(tmp_path, "svc.pod.test")
    seen_sni: list[str | None] = []
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(cert, key)
    context.sni_callback = lambda sock, name, ctx: seen_sni.append(name)
    server = _Server(context)
    guard = OnNetGuard(lambda host: ["127.0.0.1"])
    guard.require("svc.pod.test")
    verify = ssl.create_default_context(cafile=str(ca))
    async with httpx.AsyncClient(transport=OnNetTransport(guard, verify=verify)) as client:
        resp = await client.get(f"https://svc.pod.test:{server.port}/x")
        assert resp.status_code == 200
        # The same certificate does not pass for another name at the same address.
        other = OnNetGuard(lambda host: ["127.0.0.1"])
        other.require("other.pod.test")
    async with httpx.AsyncClient(transport=OnNetTransport(other, verify=verify)) as client:
        with pytest.raises(httpx.ConnectError):
            await client.get(f"https://other.pod.test:{server.port}/x")
    server.stop()
    assert seen_sni[0] == "svc.pod.test" and server.hosts == [f"svc.pod.test:{server.port}"]
    assert ipaddress.ip_address("127.0.0.1").is_loopback


async def test_the_name_check_and_the_tls_pin_compose_on_one_connection(tmp_path):
    """The api's and the speech service's client: a required name is resolved and its addresses checked
    (this module), the connection goes to a checked address, and TLS is verified for the name, with the
    endpoint's optional pin (onvizit_obs.tlspin) on top. A name that resolves off the pod never connects."""
    from onvizit_obs.onnet import pinned_transport

    ca, cert, key = _certificate(tmp_path, "svc.pod.test")
    context = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(cert, key)
    server = _Server(context)
    guard = OnNetGuard(lambda host: ["127.0.0.1"])
    guard.require("svc.pod.test")
    trusted = lambda: ssl.create_default_context(cafile=str(ca))  # noqa: E731
    async with httpx.AsyncClient(transport=pinned_transport(lambda: {}, guard, context=trusted)) as client:
        assert (await client.get(f"https://svc.pod.test:{server.port}/x")).status_code == 200
    moved = OnNetGuard(lambda host: ["203.0.113.7"])
    moved.require("svc.pod.test")
    async with httpx.AsyncClient(transport=pinned_transport(lambda: {}, moved, context=trusted)) as client:
        with pytest.raises(OffNetError) as err:
            await client.get(f"https://svc.pod.test:{server.port}/x")
    server.stop()
    assert err.value.request.url.host == "svc.pod.test" and server.hosts == [f"svc.pod.test:{server.port}"]
