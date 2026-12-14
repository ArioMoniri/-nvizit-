"""Keyed hashes of the patient's research withdrawal code (compliance review G6 / A14).

The 12-character code has about 58 bits. A plain sha256 of it could be brute-forced by anyone holding a copy
of the database, linking the consent ledger (session) to the anonymised research record. Codes are therefore
stored as HMAC-SHA256 under a key that never leaves OpenBao (transit ``hmac``; a locally derived key in
test/dev). Each use is domain-separated, so the ledger's and the record's hashes still cannot be joined.

Rows written before this change hold the old unkeyed hashes. They stay readable (dual read):

- ``consent_ledger`` is append-only (WORM), so its old rows keep their unkeyed hash for good;
- ``research_records`` rows are re-hashed with the code the next time it is used, and until then
  :func:`wrap_legacy` (run by the daily audit job) replaces the unkeyed hash with an HMAC of it, which
  needs no code. Once the record side is keyed, an unkeyed ledger hash alone no longer links the two.
"""

from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
from typing import Any, Protocol

from onvizit_api.canonical import sha256_hex

#: Transit key version every code hash is computed with: a rotated key must not change the hash, or
#: stored codes could no longer be found (the lookup is an equality match, not an OpenBao verify).
TRANSIT_KEY_VERSION = 1

CONSENT_DOMAIN = b"onvizit-consent-code\x00"
RECORD_DOMAIN = b"onvizit-research-record\x00"
WRAP_DOMAIN = b"onvizit-research-legacy\x00"

#: research_records.code_hash_scheme values.
SCHEME_SHA256 = "sha256"
SCHEME_HMAC = "hmac"
SCHEME_WRAPPED = "hmac_wrapped"


class CodeHasher(Protocol):
    async def digest(self, data: bytes) -> str:
        """HMAC-SHA256 of ``data`` as 64 lowercase hex characters."""
        ...


class LocalCodeHasher:
    """HMAC with a key derived from the local KEK. Only built when settings allow local keys (test/dev)."""

    def __init__(self, kek: bytes) -> None:
        if len(kek) != 32:
            raise ValueError("KEK must be 32 bytes")
        self._key = hmac.new(kek, b"onvizit-withdrawal-code-hmac", hashlib.sha256).digest()

    async def digest(self, data: bytes) -> str:
        return hmac.new(self._key, data, hashlib.sha256).hexdigest()


class OpenBaoCodeHasher:
    """HMAC from the OpenBao transit engine (``transit/hmac/<key>``), pinned to key version 1."""

    def __init__(
        self, client: Any, key_name: str, mount_point: str = "transit", *, token: Any = None
    ) -> None:
        self._client = client
        self._key = key_name
        self._mount = mount_point
        self._token = token

    async def _call(self, fn: Any, /, **kwargs: Any) -> Any:
        if self._token is not None:
            return await self._token.call(fn, **kwargs)
        return await asyncio.to_thread(fn, **kwargs)

    async def digest(self, data: bytes) -> str:
        resp = await self._call(
            self._client.secrets.transit.generate_hmac,
            name=self._key,
            hash_input=base64.b64encode(data).decode(),
            key_version=TRANSIT_KEY_VERSION,
            algorithm="sha2-256",
            mount_point=self._mount,
        )
        value = str(resp["data"]["hmac"])
        prefix, _, encoded = value.rpartition(":")
        if not prefix.endswith(f"v{TRANSIT_KEY_VERSION}"):
            raise ValueError("unexpected transit key version")
        raw = base64.b64decode(encoded)
        if len(raw) != 32:
            raise ValueError("unexpected hmac length")
        return raw.hex()


def normalise(code: str) -> bytes:
    return code.strip().upper().encode()


def legacy_consent_hash(code: str) -> str:
    """The unkeyed ledger hash written before G6 was fixed (read-only, for old rows)."""
    return sha256_hex(normalise(code))


def legacy_record_hash(code: str) -> str:
    """The unkeyed research record hash written before G6 was fixed (read-only, for old rows)."""
    return sha256_hex(RECORD_DOMAIN + normalise(code))


async def consent_hash(hasher: CodeHasher, code: str) -> str:
    return await hasher.digest(CONSENT_DOMAIN + normalise(code))


async def record_hash(hasher: CodeHasher, code: str) -> str:
    return await hasher.digest(RECORD_DOMAIN + normalise(code))


async def wrap_legacy(hasher: CodeHasher, legacy_hex: str) -> str:
    """Keyed replacement of an unkeyed record hash, computed without the code."""
    return await hasher.digest(WRAP_DOMAIN + bytes.fromhex(legacy_hex.strip()))


async def record_candidates(hasher: CodeHasher, code: str) -> dict[str, str]:
    """scheme → the hash a research record stored under that scheme would hold for ``code``."""
    legacy = legacy_record_hash(code)
    return {
        SCHEME_HMAC: await record_hash(hasher, code),
        SCHEME_SHA256: legacy,
        SCHEME_WRAPPED: await wrap_legacy(hasher, legacy),
    }
