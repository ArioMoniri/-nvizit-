"""Content hashes used as MEDLOG references and clip keys. Hashes, never raw text, leave this service."""

from __future__ import annotations

import hashlib
import json
import unicodedata
from typing import Any


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_text(text: str) -> str:
    return sha256_bytes(text.encode("utf-8"))


def canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def sha256_json(value: Any) -> str:
    return sha256_text(canonical_json(value))


def normalise_for_hash(text: str) -> str:
    """Stable form for clip keys: NFC, collapsed whitespace, trimmed.

    Case is preserved because it can change prosody.
    """
    return " ".join(unicodedata.normalize("NFC", text).split())


def clip_key(spoken_text: str, language: str = "tr", speaker: str = "viva") -> str:
    """Turkish keys are sha256(spoken) (the signed manifest predates other languages); other languages
    are domain-separated, sha256("<lang>:" + spoken). Matches onvizit_protocols.clip_sha256. Vida's and
    Vela's own shipped clips (owner decisions 177, 181) are keyed apart, sha256("<speaker>:" + that same
    data), as onvizit_protocols.compiler.speaker_clip_sha256 (owner decision 202: Vida's live told
    confirmations)."""
    spoken = normalise_for_hash(spoken_text)
    data = spoken if language == "tr" else f"{language}:{spoken}"
    return sha256_text(f"{speaker}:{data}" if speaker in ("vida", "vela") else data)
