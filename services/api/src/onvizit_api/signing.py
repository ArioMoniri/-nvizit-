"""Ed25519 document signatures: OpenBao transit sign, or a local key in tests."""

from __future__ import annotations

import asyncio
import base64
from typing import Any, Protocol

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.serialization import Encoding, PublicFormat


class Signer(Protocol):
    async def sign(self, message: bytes) -> tuple[bytes, str]: ...

    async def public_key(self, key_id: str) -> Ed25519PublicKey: ...


def verify_ed25519(public_key: Ed25519PublicKey, message: bytes, signature: bytes) -> bool:
    try:
        public_key.verify(signature, message)
    except InvalidSignature:
        return False
    return True


class LocalEd25519Signer:
    def __init__(self, seed: bytes, key_id: str = "local-ed25519:v1") -> None:
        self._key = Ed25519PrivateKey.from_private_bytes(seed)
        self.key_id = key_id

    async def sign(self, message: bytes) -> tuple[bytes, str]:
        return self._key.sign(message), self.key_id

    async def public_key(self, key_id: str) -> Ed25519PublicKey:
        if key_id != self.key_id:
            raise KeyError(key_id)
        return self._key.public_key()

    def public_key_b64(self) -> str:
        return base64.b64encode(self._key.public_key().public_bytes(Encoding.Raw, PublicFormat.Raw)).decode()


class OpenBaoTransitSigner:
    """Signs with an ``ed25519`` transit key. Key ids look like ``openbao:<name>:v<version>``."""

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

    async def sign(self, message: bytes) -> tuple[bytes, str]:
        resp = await self._call(
            self._client.secrets.transit.sign_data,
            name=self._key,
            hash_input=base64.b64encode(message).decode(),
            mount_point=self._mount,
        )
        _, version, sig = resp["data"]["signature"].split(":", 2)
        return base64.b64decode(sig), f"openbao:{self._key}:{version}"

    async def public_key(self, key_id: str) -> Ed25519PublicKey:
        prefix, name, version = key_id.split(":", 2)
        if prefix != "openbao" or name != self._key or not version.startswith("v"):
            raise KeyError(key_id)
        resp = await self._call(
            self._client.secrets.transit.read_key, name=self._key, mount_point=self._mount
        )
        raw = resp["data"]["keys"][version[1:]]["public_key"]
        return Ed25519PublicKey.from_public_bytes(base64.b64decode(raw))
