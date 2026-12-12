"""PII vault: identifiers and free text stored AES-GCM encrypted; everything else holds a reference."""

from __future__ import annotations

import json
import re
import uuid
from typing import Any

from onvizit_protocols.normalise_tr import dedupe_fragments
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from onvizit_api.canonical import utcnow
from onvizit_api.crypto import KeyProvider, Sealed, open_sealed, seal
from onvizit_api.ids import uuid7
from onvizit_api.models import VaultRecord

TEXT_REF_PREFIX = "txt_"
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
