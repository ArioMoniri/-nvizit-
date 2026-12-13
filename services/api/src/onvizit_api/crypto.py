"""Envelope encryption: AES-256-GCM data keys wrapped by OpenBao transit (or a local KEK in tests)."""

from __future__ import annotations

import asyncio
import base64
import os
from dataclasses import dataclass
from typing import Any, Protocol

from cryptography.hazmat.primitives.ciphers.aead import AESGCM


@dataclass(frozen=True)
class DataKey:
    plaintext: bytes
    wrapped: str
    key_id: str


class KeyProvider(Protocol):
    async def generate_data_key(self) -> DataKey: ...

    async def unwrap(self, wrapped: str, key_id: str) -> bytes: ...


class LocalKeyProvider:
    """Wraps data keys with a locally held KEK. Only constructed when settings allow test/dev keys."""

    def __init__(self, kek: bytes, key_id: str = "local:v1") -> None:
        if len(kek) != 32:
            raise ValueError("KEK must be 32 bytes")
        self._aead = AESGCM(kek)
        self.key_id = key_id

    async def generate_data_key(self) -> DataKey:
        dk = AESGCM.generate_key(bit_length=256)
        nonce = os.urandom(12)
        wrapped = base64.b64encode(nonce + self._aead.encrypt(nonce, dk, self.key_id.encode())).decode()
        return DataKey(dk, wrapped, self.key_id)

    async def unwrap(self, wrapped: str, key_id: str) -> bytes:
        raw = base64.b64decode(wrapped)
        return self._aead.decrypt(raw[:12], raw[12:], key_id.encode())


class OpenBaoKeyProvider:
    """Data keys from the OpenBao transit engine (``generate_data_key`` / ``decrypt``)."""

    def __init__(
        self, client: Any, key_name: str, mount_point: str = "transit", *, token: Any = None
    ) -> None:
        self._client = client
        self._key = key_name
        self._mount = mount_point
        # OpenBaoToken: re-reads a re-issued service token on 403 and retries once.
        self._token = token

    async def _call(self, fn: Any, /, **kwargs: Any) -> Any:
        if self._token is not None:
            return await self._token.call(fn, **kwargs)
        return await asyncio.to_thread(fn, **kwargs)

    async def generate_data_key(self) -> DataKey:
        resp = await self._call(
            self._client.secrets.transit.generate_data_key,
            name=self._key,
            key_type="plaintext",
            mount_point=self._mount,
        )
        data = resp["data"]
        version = data.get("key_version", 1)
        return DataKey(
            base64.b64decode(data["plaintext"]), data["ciphertext"], f"openbao:{self._key}:v{version}"
        )

    async def unwrap(self, wrapped: str, key_id: str) -> bytes:
        resp = await self._call(
            self._client.secrets.transit.decrypt_data,
            name=self._key,
            ciphertext=wrapped,
            mount_point=self._mount,
        )
        return base64.b64decode(resp["data"]["plaintext"])


@dataclass(frozen=True)
class Sealed:
    ciphertext: bytes
    nonce: bytes
    wrapped_key: str
    key_id: str


async def seal(provider: KeyProvider, plaintext: bytes, aad: bytes) -> Sealed:
    dk = await provider.generate_data_key()
    nonce = os.urandom(12)
    ct = AESGCM(dk.plaintext).encrypt(nonce, plaintext, aad)
    return Sealed(ct, nonce, dk.wrapped, dk.key_id)


async def open_sealed(provider: KeyProvider, sealed: Sealed, aad: bytes) -> bytes:
    dk = await provider.unwrap(sealed.wrapped_key, sealed.key_id)
    return AESGCM(dk).decrypt(sealed.nonce, sealed.ciphertext, aad)
