"""A local RFC 3161 time-stamp authority for tests: builds signed TimeStampResp answers (no network)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime, timedelta

import httpx
from asn1crypto import algos, cms, core, tsp, x509
from cryptography import x509 as cx509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from onvizit_api.tsa import TimeStampResp

GEN_TIME = datetime(2026, 12, 14, 21, 0, 5, tzinfo=UTC)


class LocalTsa:
    def __init__(self, key_type: str = "rsa") -> None:
        if key_type == "rsa":
            self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        else:
            self.key = ec.generate_private_key(ec.SECP256R1())
        name = cx509.Name([cx509.NameAttribute(NameOID.COMMON_NAME, "Test TSA")])
        now = datetime.now(UTC)
        cert = (
            cx509.CertificateBuilder()
            .subject_name(name)
            .issuer_name(name)
            .public_key(self.key.public_key())
            .serial_number(4242)
            .not_valid_before(now - timedelta(days=1))
            .not_valid_after(now + timedelta(days=365))
            .add_extension(cx509.ExtendedKeyUsage([ExtendedKeyUsageOID.TIME_STAMPING]), critical=True)
            .sign(self.key, hashes.SHA256())
        )
        self.cert = x509.Certificate.load(cert.public_bytes(serialization.Encoding.DER))
        self.requests: list[httpx.Request] = []
        self.serial = 1000

    def _sign(self, data: bytes) -> bytes:
        if isinstance(self.key, rsa.RSAPrivateKey):
            return self.key.sign(data, padding.PKCS1v15(), hashes.SHA256())
        return self.key.sign(data, ec.ECDSA(hashes.SHA256()))

    def token(
        self,
        imprint: bytes,
        nonce: int | None,
        *,
        tamper_signature: bool = False,
        imprint_algorithm: str = "sha256",
    ) -> cms.ContentInfo:
        self.serial += 1
        tst = {
            "version": "v1",
            "policy": "1.2.3.4.1",
            "message_imprint": {
                "hash_algorithm": algos.DigestAlgorithm({"algorithm": imprint_algorithm}),
                "hashed_message": imprint,
            },
            "serial_number": self.serial,
            "gen_time": GEN_TIME,
        }
        if nonce is not None:
            tst["nonce"] = nonce
        tst_der = tsp.TSTInfo(tst).dump()
        attrs = cms.CMSAttributes(
            [
                cms.CMSAttribute({"type": "content_type", "values": ["tst_info"]}),
                cms.CMSAttribute({"type": "message_digest", "values": [hashlib.sha256(tst_der).digest()]}),
            ]
        )
        signature = self._sign(attrs.dump())
        if tamper_signature:
            signature = bytes([signature[0] ^ 1]) + signature[1:]
        sig_algo = "sha256_rsa" if isinstance(self.key, rsa.RSAPrivateKey) else "sha256_ecdsa"
        signer = cms.SignerInfo(
            {
                "version": "v1",
                "sid": cms.SignerIdentifier(
                    {
                        "issuer_and_serial_number": cms.IssuerAndSerialNumber(
                            {"issuer": self.cert.issuer, "serial_number": self.cert.serial_number}
                        )
                    }
                ),
                "digest_algorithm": algos.DigestAlgorithm({"algorithm": "sha256"}),
                "signed_attrs": attrs,
                "signature_algorithm": algos.SignedDigestAlgorithm({"algorithm": sig_algo}),
                "signature": signature,
            }
        )
        signed = cms.SignedData(
            {
                "version": "v3",
                "digest_algorithms": [algos.DigestAlgorithm({"algorithm": "sha256"})],
                "encap_content_info": {
                    "content_type": "tst_info",
                    "content": core.ParsableOctetString(tst_der),
                },
                "certificates": [self.cert],
                "signer_infos": [signer],
            }
        )
        return cms.ContentInfo({"content_type": "signed_data", "content": signed})

    def response(self, request_der: bytes, *, status: str = "granted", **kw) -> bytes:
        req = tsp.TimeStampReq.load(request_der)
        if status != "granted":
            return TimeStampResp({"status": {"status": status}}).dump()
        imprint = kw.pop("imprint", None) or req["message_imprint"]["hashed_message"].native
        nonce = kw.pop("nonce", req["nonce"].native)
        token = self.token(imprint, nonce, **kw)
        return TimeStampResp({"status": {"status": "granted"}, "time_stamp_token": token}).dump()

    def transport(self, **kw) -> httpx.MockTransport:
        """An httpx transport answering like a TSA (``status``, ``http_status`` and token options)."""
        http_status = kw.pop("http_status", 200)

        def handler(request: httpx.Request) -> httpx.Response:
            self.requests.append(request)
            if http_status != 200:
                return httpx.Response(http_status)
            body = self.response(request.content, **kw)
            return httpx.Response(200, content=body, headers={"Content-Type": "application/timestamp-reply"})

        return httpx.MockTransport(handler)
