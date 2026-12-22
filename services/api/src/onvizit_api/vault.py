"""PII vault: identifiers and free text stored AES-GCM encrypted; everything else holds a reference.

Also the write-only provider API key store (OpenBao KV v2, :class:`ProviderKeyStore`).
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
import uuid
from typing import Any

from onvizit_protocols.normalise_tr import dedupe_fragments
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.anonymise import mask_contacts
from onvizit_api.canonical import utcnow
from onvizit_api.crypto import KeyProvider, Sealed, open_sealed, seal
from onvizit_api.ids import uuid7
from onvizit_api.models import VaultRecord

TEXT_REF_PREFIX = "txt_"
#: Sim review r29 (R4): the vault kinds that hold the patient's own free words (the story, replies, answers
#: and their notes, the questions for the doctor), stored with contact details masked (``mask_contacts``).
PATIENT_TEXT_KINDS = frozenset(
    {
        "narrative",
        "reply",
        "answer_text",
        "answer_quote",
        "answer_note",
        "answer_residue",
        "edit_note",
        "patient_question",
        "followup_answer",
        "side_question",
    }
)
#: A text reference inside a longer string: story fragments of one item joined by the engine
#: ("txt_<uuid>, sağ bacağa vuruyor").
_UUID = r"[0-9a-fA-F]{8}-(?:[0-9a-fA-F]{4}-){3}[0-9a-fA-F]{12}"
_EMBEDDED_REF = re.compile(re.escape(TEXT_REF_PREFIX) + _UUID)
#: What the engine puts between two joined fragments (", " or " "), nothing else.
_SEPARATOR = re.compile(r"[\s,;]*")


def _aad(ref: uuid.UUID, session_id: uuid.UUID | None, kind: str) -> bytes:
    return f"{ref}|{session_id or '-'}|{kind}".encode()


def text_ref(ref: uuid.UUID) -> str:
    return f"{TEXT_REF_PREFIX}{ref}"


def parse_text_ref(value: Any) -> uuid.UUID | None:
    if isinstance(value, str) and value.startswith(TEXT_REF_PREFIX):
        try:
            return uuid.UUID(value[len(TEXT_REF_PREFIX) :])
        except ValueError:
            return None
    return None


def has_text_ref(value: Any) -> bool:
    """Whether ``value`` is, or contains, a vaulted text reference (never coded or shown as is)."""
    return isinstance(value, str) and _EMBEDDED_REF.search(value) is not None


class PiiVault:
    def __init__(self, provider: KeyProvider) -> None:
        self.provider = provider

    async def put(self, db: AsyncSession, session_id: uuid.UUID | None, kind: str, value: Any) -> uuid.UUID:
        ref = uuid7()
        plaintext = json.dumps(value, ensure_ascii=False).encode()
        sealed = await seal(self.provider, plaintext, _aad(ref, session_id, kind))
        db.add(
            VaultRecord(
                id=ref,
                session_id=session_id,
                kind=kind,
                ciphertext=sealed.ciphertext,
                nonce=sealed.nonce,
                wrapped_key=sealed.wrapped_key,
                key_id=sealed.key_id,
                created_at=utcnow(),
            )
        )
        await db.flush()
        return ref

    async def get(self, db: AsyncSession, ref: uuid.UUID) -> Any:
        row = (await db.execute(select(VaultRecord).where(VaultRecord.id == ref))).scalar_one()
        sealed = Sealed(row.ciphertext, row.nonce, row.wrapped_key, row.key_id)
        return json.loads(await open_sealed(self.provider, sealed, _aad(row.id, row.session_id, row.kind)))

    async def put_text(self, db: AsyncSession, session_id: uuid.UUID, kind: str, value: str) -> str:
        if kind in PATIENT_TEXT_KINDS:
            value = mask_contacts(value)  # sim review r29 (R4): no phone, e-mail or TC number kept
        return text_ref(await self.put(db, session_id, kind, value))

    async def resolve_refs(self, db: AsyncSession, obj: Any) -> Any:
        """Replace every ``txt_<uuid>`` string inside ``obj`` with its decrypted text, also a
        reference inside a longer string (joined story fragments; a near-duplicate fragment is
        dropped from the joined text, see :func:`~onvizit_protocols.normalise_tr.dedupe_fragments`)."""
        ref = parse_text_ref(obj)
        if ref is not None:
            return await self.get(db, ref)
        if has_text_ref(obj):
            literals: list[str] = []
            texts: list[str] = []
            last = 0
            for m in _EMBEDDED_REF.finditer(obj):
                ref_id = uuid.UUID(m.group()[len(TEXT_REF_PREFIX) :])
                literals.append(obj[last : m.start()])
                texts.append(str(await self.get(db, ref_id)))
                last = m.end()
            # A fragment repeating an earlier one ("başım çatlıyor" then "basim catliy") is left out of
            # the joined display value, with the separator the engine put before it. The vault keeps
            # every fragment verbatim and the event log keeps every reference (evidence, audit).
            keep = set(dedupe_fragments(texts))
            parts: list[str] = []
            for i, (literal, text) in enumerate(zip(literals, texts, strict=True)):
                if i in keep or not _SEPARATOR.fullmatch(literal):
                    parts += [literal, text]
            return "".join([*parts, obj[last:]])
        if isinstance(obj, dict):
            return {k: await self.resolve_refs(db, v) for k, v in obj.items()}
        if isinstance(obj, list):
            return [await self.resolve_refs(db, v) for v in obj]
        return obj


# ---------------------------------------------------------------- provider API keys (OpenBao KV v2)

#: Provider keys the services read, by panel name: (KV v2 path under the mount, field). The paths are
#: the ones infra/openbao/init.sh provisions and services/inference reads (OPENBAO_KV_ENV and the
#: runtime re-read in onvizit_inference.provider_keys).
PROVIDER_KEYS: dict[str, tuple[str, str]] = {
    "elevenlabs": ("onvizit/elevenlabs", "api_key"),
    "llm": ("onvizit/llm", "api_key"),
    "lambda": ("onvizit/lambda", "api_key"),
    "glitchtip": ("onvizit/glitchtip", "api_token"),
}
PENDING_PREFIX = "onvizit/pending/"


class SecretStoreError(Exception):
    """OpenBao refused or could not be reached. Carries no secret and no OpenBao message text."""


def fingerprint(value: str) -> str:
    """Short, non-reversible marker shown in the panel so operators can tell two keys apart."""
    return hashlib.sha256(value.encode()).hexdigest()[:8]


class ProviderKeyStore:
    """Write-only store for provider API keys in OpenBao KV v2.

    A key typed in the panel is staged under ``onvizit/pending/<action_id>`` until a second operator
    approves the four-eyes action; the approval copies it to the provider's path and destroys the
    staged copy. The key never reaches Postgres, logs, metrics or a response: only a fingerprint and
    the KV metadata (version, updated time) are ever read back for the panel.
    """

    def __init__(self, client: Any, *, mount: str = "secret", token: Any = None) -> None:
        self._client = client
        self._mount = mount
        self._token = token

    async def _call(self, fn: Any, /, **kwargs: Any) -> Any:
        try:
            if self._token is not None:
                return await self._token.call(fn, **kwargs)
            return await asyncio.to_thread(fn, **kwargs)
        except Exception as exc:  # noqa: BLE001 - hvac errors carry server text; never surfaced
            raise SecretStoreError(type(exc).__name__) from None

    @property
    def _kv(self) -> Any:
        return self._client.secrets.kv.v2

    async def stage(self, action_id: uuid.UUID, value: str) -> str:
        await self._call(
            self._kv.create_or_update_secret,
            path=f"{PENDING_PREFIX}{action_id}",
            secret={"value": value},
            mount_point=self._mount,
        )
        return fingerprint(value)

    async def promote(self, action_id: uuid.UUID, provider: str, expected_fingerprint: str) -> None:
        path, field = PROVIDER_KEYS[provider]
        staged = await self._call(
            self._kv.read_secret_version,
            path=f"{PENDING_PREFIX}{action_id}",
            mount_point=self._mount,
            raise_on_deleted_version=True,
        )
        value = str(((staged or {}).get("data") or {}).get("data", {}).get("value") or "")
        if not value or fingerprint(value) != expected_fingerprint:
            raise SecretStoreError("staged_key_mismatch")
        await self._call(
            self._kv.create_or_update_secret, path=path, secret={field: value}, mount_point=self._mount
        )
        await self._call(
            self._kv.update_metadata,
            path=path,
            custom_metadata={"fingerprint": expected_fingerprint, "action_id": str(action_id)},
            mount_point=self._mount,
        )
        await self.discard(action_id)

    async def discard(self, action_id: uuid.UUID) -> None:
        await self._call(
            self._kv.delete_metadata_and_all_versions,
            path=f"{PENDING_PREFIX}{action_id}",
            mount_point=self._mount,
        )

    async def status(self, provider: str) -> dict[str, Any]:
        """Set or not, KV version, updated time and fingerprint (metadata only, never the value)."""
        path, _ = PROVIDER_KEYS[provider]
        try:
            meta = await self._call(self._kv.read_secret_metadata, path=path, mount_point=self._mount)
        except SecretStoreError as exc:
            if str(exc) == "InvalidPath":
                return {"set": False, "version": None, "updated_at": None, "fingerprint": None}
            raise
        data = (meta or {}).get("data") or {}
        custom = data.get("custom_metadata") or {}
        return {
            "set": bool(data.get("current_version")),
            "version": data.get("current_version"),
            "updated_at": data.get("updated_time"),
            "fingerprint": custom.get("fingerprint"),
        }
