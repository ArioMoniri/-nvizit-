"""Certificate expiry of the hospital's endpoints in the admin panel, against a local TLS server, and the
appointment service's pin reaching the API's HTTP client."""

from __future__ import annotations

import datetime as dt
import socket
import ssl
import threading
from pathlib import Path

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID
from onvizit_obs import tlspin

from onvizit_api import endpoint_certs

NOW = dt.datetime.now(dt.UTC)


def _serve(folder: Path, days: float) -> tuple[int, str]:
    """A TLS listener on loopback whose self-made certificate ends in ``days``; (port, key pin)."""
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "localhost")])
    after = NOW + dt.timedelta(days=days)
    cert = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(x509.random_serial_number()).not_valid_before(min(after, NOW) - dt.timedelta(days=30))
        .not_valid_after(after).sign(key, hashes.SHA256())
    )  # fmt: skip
    crt, pem = folder / f"{days}.crt", folder / f"{days}.key"
    crt.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    pem.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(crt, pem)
    listener = socket.create_server(("127.0.0.1", 0))

    def accept() -> None:
        while True:
            try:
                conn, _ = listener.accept()
            except OSError:
                return
            try:
                with context.wrap_socket(conn, server_side=True):
                    pass
            except (OSError, ssl.SSLError):
                pass

    threading.Thread(target=accept, daemon=True).start()
    return listener.getsockname()[1], tlspin.spki_sha256(cert.public_bytes(serialization.Encoding.DER))


async def test_the_panel_report_warns_before_expiry_and_says_when_a_pin_keeps_it_in_use(tmp_path) -> None:
    soon, _ = _serve(tmp_path, 18.5)  # the speech service: about 18 days left
    gone, gone_pin = _serve(tmp_path, -2)
    values = {
        "stt.url": f"https://localhost:{soon}/v1/audio/transcriptions",
        "tts.url": f"https://localhost:{gone}/tts",
        "tts.tls_pin_sha256": gone_pin,
        "appointments.url": f"https://localhost:{gone}/lookup",
        "model.base_url": "http://127.0.0.1:9",  # not https: no certificate to read
    }
    doc = await endpoint_certs.report(values)
    by = {e["endpoint"]: e for e in doc["endpoints"]}
    assert doc["warn_days"] == [21, 7, 1] and set(by) == {"stt", "tts", "appointments"}
    assert (by["stt"]["status"], by["stt"]["code"], by["stt"]["days_left"]) == ("warn", "expires_21d", 18)
    assert (by["tts"]["status"], by["tts"]["code"], by["tts"]["pinned"]) == ("warn", "expired_pinned", True)
    assert (by["appointments"]["status"], by["appointments"]["code"]) == ("fail", "expired")
    assert by["appointments"]["spki_sha256"] == gone_pin, "shown so the admin can pin it"
    assert "localhost" not in repr(doc) and str(soon) not in repr(doc), "no address in the answer"
    with socket.socket() as closed:
        closed.bind(("127.0.0.1", 0))
        free = closed.getsockname()[1]
    doc = await endpoint_certs.report({"stt.url": f"https://localhost:{free}/"}, timeout=0.5)
    assert doc["endpoints"] == [
        {"endpoint": "stt", "pinned": False, "status": "unknown", "code": "unreachable"}
    ]


@pytest.mark.integration
async def test_the_appointment_pin_reaches_the_http_client(app_factory) -> None:
    from onvizit_api import settings_store
    from onvizit_api.auth import Principal

    app = app_factory()
    service = app.state.services.lookup
    who = Principal(sub="op", realm="ops", roles=frozenset({"platform_operator"}))
    for key, value in (
        ("appointments.adapter", "http"),
        ("appointments.url", "https://10.0.0.7:9443/lookup"),
        ("appointments.tls_pin_sha256", "c" * 64),
    ):
        async with app.state.services.sessionmaker() as db, db.begin():
            version = (await settings_store.snapshot(db)).version
            await settings_store.put(db, key, value, expected_version=version, actor=who)
    async with app.state.services.sessionmaker() as db, db.begin():
        await service._configure(db)
    assert service.pins == {"10.0.0.7:9443": "c" * 64}
