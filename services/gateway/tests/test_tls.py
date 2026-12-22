from __future__ import annotations

import ipaddress
import os
import stat

import pytest
from cryptography import x509
from onvizit_gateway.tls import TlsError, access_note, ensure_certificate


def load(path) -> x509.Certificate:
    return x509.load_pem_x509_certificate(path.read_bytes())


def test_certificate_is_created_once_and_reused(tmp_path):
    cert, key = tmp_path / "tls" / "server.crt", tmp_path / "tls" / "server.key"
    assert ensure_certificate(cert, key, hosts=["192.0.2.10"]) == "created"
    first = (cert.read_bytes(), key.read_bytes())
    assert ensure_certificate(cert, key, hosts=["192.0.2.10"]) == "reused"
    assert (cert.read_bytes(), key.read_bytes()) == first
    assert stat.S_IMODE(os.stat(key).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(key.parent).st_mode) == 0o700


def test_certificate_names_the_address_and_loopback(tmp_path):
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    ensure_certificate(cert, key, hosts=["192.0.2.10", "kabin.example"])
    parsed = load(cert)
    san = parsed.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    assert ipaddress.ip_address("192.0.2.10") in san.get_values_for_type(x509.IPAddress)
    assert ipaddress.ip_address("127.0.0.1") in san.get_values_for_type(x509.IPAddress)
    assert set(san.get_values_for_type(x509.DNSName)) == {"kabin.example", "localhost"}
    assert parsed.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is False
    assert (parsed.not_valid_after_utc - parsed.not_valid_before_utc).days in (825, 826)


def test_a_supplied_certificate_is_never_overwritten(tmp_path):
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    ensure_certificate(cert, key, hosts=["192.0.2.10"])
    before = cert.read_bytes()
    assert ensure_certificate(cert, key, hosts=["198.51.100.1"]) == "reused"
    assert cert.read_bytes() == before


def test_half_a_pair_is_an_error_not_a_new_certificate(tmp_path):
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    cert.write_text("x")
    with pytest.raises(TlsError, match="server.key"):
        ensure_certificate(cert, key, hosts=["192.0.2.10"])
    assert cert.read_text() == "x"


def test_a_key_that_does_not_match_is_an_error(tmp_path):
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    other_cert, other_key = tmp_path / "o.crt", tmp_path / "o.key"
    ensure_certificate(cert, key, hosts=["192.0.2.10"])
    ensure_certificate(other_cert, other_key, hosts=["192.0.2.10"])
    with pytest.raises(TlsError, match="does not match"):
        ensure_certificate(cert, other_key, hosts=["192.0.2.10"])


def test_access_note_https():
    note = access_note(panel="booth", scheme="https", host="192.0.2.10", port=8443)
    assert note.splitlines() == [
        "Hasta kabini   : https://192.0.2.10:8443",
        "Mikrofon       : sayfa güvenli (HTTPS). Kiosk tarayıcısında sertifikaya bir kez güvenin.",
    ]


def test_access_note_http_prints_the_kiosk_flag():
    note = access_note(panel="booth", scheme="http", host="192.0.2.10", port=8443)
    assert note.splitlines() == [
        "Hasta kabini   : http://192.0.2.10:8443",
        "Mikrofon       : HTTP üzerinde mikrofon kapalıdır. Kiosk tarayıcısını şu komutla başlatın:",
        "chromium --kiosk --user-data-dir=<profile-dir> "
        "--unsafely-treat-insecure-origin-as-secure=http://192.0.2.10:8443 http://192.0.2.10:8443",
    ]


def test_access_note_admin_has_no_microphone_line():
    assert access_note(panel="admin", scheme="http", host="", port=8444).splitlines() == [
        "Yönetim paneli : http://<pod-ip>:8444"
    ]


def test_a_lone_key_waits_for_the_other_gateway_then_fails(tmp_path, monkeypatch):
    import threading

    from onvizit_gateway import tls

    made_cert, made_key = tmp_path / "made.crt", tmp_path / "made.key"
    ensure_certificate(made_cert, made_key, hosts=["192.0.2.10"])
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    key.write_bytes(made_key.read_bytes())
    # the other gateway finishes writing a moment later
    timer = threading.Timer(0.2, lambda: cert.write_bytes(made_cert.read_bytes()))
    timer.start()
    assert ensure_certificate(cert, key, hosts=["192.0.2.10"]) == "reused"
    timer.join()
    cert.unlink()
    monkeypatch.setattr(tls, "PAIR_WAIT_S", 0.1)
    with pytest.raises(TlsError, match="server.crt"):
        ensure_certificate(cert, key, hosts=["192.0.2.10"])


def test_unreadable_files_are_named(tmp_path):
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    ensure_certificate(cert, key, hosts=[])
    good = cert.read_bytes()
    cert.write_text("junk")
    with pytest.raises(TlsError, match="server.crt"):
        ensure_certificate(cert, key, hosts=[])
    cert.write_bytes(good)
    key.write_text("junk")
    with pytest.raises(TlsError, match="server.key"):
        ensure_certificate(cert, key, hosts=[])


# ---- the kit CA (owner: kiosks reach the pod by IP and port; they trust ca.crt once)


def _serve_once(cert, key):
    """A TLS listener on loopback that completes one handshake; returns its port."""
    import socket
    import ssl
    import threading

    server = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server.load_cert_chain(cert, key)
    listener = socket.socket()
    listener.bind(("127.0.0.1", 0))
    listener.listen(1)

    def accept():
        conn, _ = listener.accept()
        try:
            with server.wrap_socket(conn, server_side=True) as tls:
                tls.recv(1)
        except OSError:
            pass
        listener.close()

    threading.Thread(target=accept, daemon=True).start()
    return listener.getsockname()[1]


def _handshake(port, cafile, name):
    import socket
    import ssl

    context = ssl.create_default_context(cafile=str(cafile))  # strict X.509 checks of Python 3.13
    with socket.create_connection(("127.0.0.1", port), timeout=5) as raw:
        with context.wrap_socket(raw, server_hostname=name) as tls:
            return tls.version()


def test_the_server_certificate_is_issued_by_the_kit_ca_and_trusted_through_it(tmp_path):
    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    ensure_certificate(cert, key, hosts=["localhost"])
    ca = load(tmp_path / "ca.crt")
    assert ca.extensions.get_extension_for_class(x509.BasicConstraints).value.ca is True
    assert load(cert).issuer == ca.subject
    assert stat.S_IMODE(os.stat(tmp_path / "ca.key").st_mode) == 0o600
    assert _handshake(_serve_once(cert, key), tmp_path / "ca.crt", "localhost")


def test_the_installer_adds_the_kiosk_ip_without_a_new_ca(tmp_path):
    import ssl

    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    ensure_certificate(cert, key, hosts=["192.0.2.10"])
    ca_before = (tmp_path / "ca.crt").read_bytes()
    # a gateway at start never changes the pair
    assert ensure_certificate(cert, key, hosts=["127.0.0.1", "198.51.100.7"]) == "reused"
    port = _serve_once(cert, key)
    with pytest.raises(ssl.SSLCertVerificationError):
        _handshake(port, tmp_path / "ca.crt", "198.51.100.7")
    # install.sh --public-booth-url https://198.51.100.7:8443
    assert ensure_certificate(cert, key, hosts=["198.51.100.7"], add_names=True) == "reissued"
    assert (tmp_path / "ca.crt").read_bytes() == ca_before
    san = load(cert).extensions.get_extension_for_class(x509.SubjectAlternativeName).value
    ips = {str(a) for a in san.get_values_for_type(x509.IPAddress)}
    assert {"192.0.2.10", "198.51.100.7", "127.0.0.1"} <= ips
    assert ensure_certificate(cert, key, hosts=["198.51.100.7"], add_names=True) == "reused"
    assert _handshake(_serve_once(cert, key), tmp_path / "ca.crt", "198.51.100.7")


def test_an_older_self_signed_certificate_is_replaced_by_a_ca_issued_one(tmp_path):
    import datetime as dt

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    own = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "onvizit-pod")])
    now = dt.datetime.now(dt.UTC)
    legacy = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(own.public_key())
        .serial_number(1).not_valid_before(now).not_valid_after(now + dt.timedelta(days=30))
        .add_extension(x509.SubjectAlternativeName([x509.DNSName("localhost")]), critical=False)
        .sign(own, hashes.SHA256())
    )  # fmt: skip
    cert.write_bytes(legacy.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(
        own.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    assert ensure_certificate(cert, key, hosts=["localhost"], add_names=True) == "reissued", "no name missing"
    assert load(cert).issuer == load(tmp_path / "ca.crt").subject
    assert ensure_certificate(cert, key, hosts=["localhost"], add_names=True) == "reused"


def test_a_hospital_certificate_never_gets_names_added(tmp_path):
    import datetime as dt

    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cert, key = tmp_path / "server.crt", tmp_path / "server.key"
    own = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "kabin.example")])
    now = dt.datetime.now(dt.UTC)
    supplied = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(own.public_key())
        .serial_number(1).not_valid_before(now).not_valid_after(now + dt.timedelta(days=30))
        .sign(own, hashes.SHA256())
    )  # fmt: skip
    cert.write_bytes(supplied.public_bytes(serialization.Encoding.PEM))
    key.write_bytes(
        own.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    before = cert.read_bytes()
    assert ensure_certificate(cert, key, hosts=["192.0.2.10"], add_names=True) == "reused"
    assert cert.read_bytes() == before
    assert not (tmp_path / "ca.crt").exists()
