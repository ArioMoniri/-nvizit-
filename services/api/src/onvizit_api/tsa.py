"""RFC 3161 time-stamp client for the daily audit checkpoints (compliance review A18).

A qualified time-stamp from a Turkish electronic certificate service provider (ESHS, authorised by BTK)
anchors the day's chain heads outside the database: a later rewrite of a whole chain, even a consistent one
by a database superuser, no longer matches the time-stamped digest.

Configuration: ``ONVIZIT_TSA_URL`` (the provider's time-stamp endpoint) and, when the provider asks for it,
HTTP basic credentials ``ONVIZIT_TSA_USERNAME`` / ``ONVIZIT_TSA_PASSWORD`` (loaded from OpenBao
``secret/onvizit/tsa`` by the container shim). Without a URL time-stamping is off ("not configured").

What is checked here: the response status, that the token is CMS SignedData over a TSTInfo, that its
message imprint is SHA-256 of our digest, the nonce, the signed attributes (content type, message digest)
and the signature with the certificate the token carries. Whether that certificate chains to the
provider's root is checked against the provider's published root certificate when evidence is produced.
"""

from __future__ import annotations

import hashlib
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from asn1crypto import algos, cms, core, tsp, x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.x509 import load_der_x509_certificate

QUERY_TYPE = "application/timestamp-query"
REPLY_TYPE = "application/timestamp-reply"
_HASHES: dict[str, Any] = {"sha256": hashes.SHA256, "sha384": hashes.SHA384, "sha512": hashes.SHA512}


class TimeStampResp(core.Sequence):
    """RFC 3161 TimeStampResp. asn1crypto's own spec requires the token, which a refusal does not carry."""

    _fields = [  # noqa: RUF012 - asn1crypto class-level spec
        ("status", tsp.PKIStatusInfo),
        ("time_stamp_token", cms.ContentInfo, {"optional": True}),
    ]


class TsaError(Exception):
    """The time-stamp authority could not be reached or its answer was refused. Carries a short code only."""


@dataclass(frozen=True)
class TimestampToken:
    token: bytes
    gen_time: datetime
    serial: str


@dataclass(frozen=True)
class TsaConfig:
    url: str
    username: str = ""
    password: str = field(default="", repr=False)
    timeout_s: float = 20.0

    @property
    def host(self) -> str:
        return urlsplit(self.url).hostname or ""


def build_request(digest: bytes, nonce: int) -> bytes:
    """DER TimeStampReq (v1) over a SHA-256 digest, asking for the TSA certificate in the token."""
    if len(digest) != 32:
        raise ValueError("a SHA-256 digest is 32 bytes")
    req = tsp.TimeStampReq(
        {
            "version": "v1",
            "message_imprint": tsp.MessageImprint(
                {
                    "hash_algorithm": algos.DigestAlgorithm({"algorithm": "sha256"}),
                    "hashed_message": digest,
                }
            ),
            "nonce": nonce,
            "cert_req": True,
        }
    )
    return req.dump()


def parse_response(body: bytes, digest: bytes, nonce: int | None) -> TimestampToken:
    """Check a DER TimeStampResp and return its token (DER ContentInfo)."""
    try:
        resp = TimeStampResp.load(body)
        status = resp["status"]["status"].native
        token = resp["time_stamp_token"]
    except (ValueError, TypeError, KeyError):
        raise TsaError("bad_response") from None
    if status not in ("granted", "granted_with_mods"):
        raise TsaError(f"status_{status}")
    if not isinstance(token, cms.ContentInfo):
        raise TsaError("no_token")
    return verify_token(token.dump(), digest, nonce)


def _signer_certificate(signed: cms.SignedData, signer: cms.SignerInfo) -> x509.Certificate:
    sid = signer["sid"]
    for choice in signed["certificates"] or []:
        if choice.name != "certificate":
            continue
        cert = choice.chosen
        if sid.name == "issuer_and_serial_number":
            if (
                cert.issuer == sid.chosen["issuer"]
                and cert.serial_number == sid.chosen["serial_number"].native
            ):
                return cert
        elif cert.key_identifier == sid.chosen.native:
            return cert
    raise TsaError("signer_certificate_missing")


def _verify_signature(cert: x509.Certificate, signer: cms.SignerInfo, signed_attrs: bytes) -> None:
    hash_name = signer["digest_algorithm"]["algorithm"].native
    if hash_name not in _HASHES:
        raise TsaError("unsupported_digest")
    key = load_der_x509_certificate(cert.dump()).public_key()
    signature = signer["signature"].native
    algorithm = _HASHES[hash_name]()
    try:
        if isinstance(key, rsa.RSAPublicKey):
            if signer["signature_algorithm"].signature_algo == "rsassa_pss":
                pss = padding.PSS(mgf=padding.MGF1(algorithm), salt_length=padding.PSS.AUTO)
                key.verify(signature, signed_attrs, pss, algorithm)
            else:
                key.verify(signature, signed_attrs, padding.PKCS1v15(), algorithm)
        elif isinstance(key, ec.EllipticCurvePublicKey):
            key.verify(signature, signed_attrs, ec.ECDSA(algorithm))
        else:
            raise TsaError("unsupported_key")
    except InvalidSignature:
        raise TsaError("bad_signature") from None


def verify_token(token_der: bytes, digest: bytes, nonce: int | None = None) -> TimestampToken:
    """Check a stored token against the digest it must cover (and the nonce, when known)."""
    try:
        info = cms.ContentInfo.load(token_der)
        if info["content_type"].native != "signed_data":
            raise TsaError("not_signed_data")
        signed = info["content"]
        encap = signed["encap_content_info"]
        if encap["content_type"].native != "tst_info":
            raise TsaError("not_tst_info")
        tst_bytes = encap["content"].contents
        tst = tsp.TSTInfo.load(tst_bytes)
        imprint = tst["message_imprint"]
        if imprint["hash_algorithm"]["algorithm"].native != "sha256":
            raise TsaError("imprint_algorithm")
        if imprint["hashed_message"].native != digest:
            raise TsaError("imprint_mismatch")
        if nonce is not None and tst["nonce"].native != nonce:
            raise TsaError("nonce_mismatch")
        signers = signed["signer_infos"]
        if len(signers) != 1:
            raise TsaError("signer_count")
        signer = signers[0]
        attrs = signer["signed_attrs"]
        if not attrs:
            raise TsaError("signed_attrs_missing")
        found: dict[str, Any] = {a["type"].native: a["values"][0] for a in attrs}
        if found.get("content_type") is None or found["content_type"].native != "tst_info":
            raise TsaError("content_type_attr")
        hash_name = signer["digest_algorithm"]["algorithm"].native
        if hash_name not in _HASHES:
            raise TsaError("unsupported_digest")
        expected = hashlib.new(hash_name, tst_bytes).digest()
        if found.get("message_digest") is None or found["message_digest"].native != expected:
            raise TsaError("message_digest_attr")
        cert = _signer_certificate(signed, signer)
        # Signed attributes are signed as a SET OF (universal tag 0x31), not the [0] IMPLICIT field.
        _verify_signature(cert, signer, b"\x31" + attrs.dump()[1:])
        gen_time = tst["gen_time"].native
        serial = str(tst["serial_number"].native)
    except TsaError:
        raise
    except (ValueError, TypeError, KeyError, AttributeError, IndexError):
        raise TsaError("bad_token") from None
    if not isinstance(gen_time, datetime) or len(serial) > 64:
        raise TsaError("bad_token")
    return TimestampToken(token=token_der, gen_time=gen_time, serial=serial)


async def stamp(http: httpx.AsyncClient, config: TsaConfig, digest: bytes) -> TimestampToken:
    """Ask the TSA for a time-stamp over ``digest`` and check the answer."""
    nonce = secrets.randbits(63)
    auth = httpx.BasicAuth(config.username, config.password) if config.username else None
    try:
        resp = await http.post(
            config.url,
            content=build_request(digest, nonce),
            headers={"Content-Type": QUERY_TYPE, "Accept": REPLY_TYPE},
            auth=auth,
            timeout=config.timeout_s,
        )
    except httpx.HTTPError:
        raise TsaError("unreachable") from None
    if resp.status_code != 200:
        raise TsaError(f"http_{resp.status_code}")
    if resp.headers.get("content-type", "").split(";")[0].strip().lower() != REPLY_TYPE:
        raise TsaError("content_type")
    return parse_response(resp.content, digest, nonce)
