"""The consent texts the booth shows, by their sha256 (content/consent/text_sha256.json).

The booth hashes the exact text a patient is shown for each consent scope (apps/patient-web
``lib/consentText.ts``: the aydınlatma metni plus that checkbox's label and hint, in the session language and
the deployment's variant) and sends the hashes with the consent. The api keeps the hash as the record of which
text was consented to, so a hash that is no text the booth shows records nothing true: since the 12-24 review
the consent is refused with it (``consent_text_unknown``). The file is made from the booth's own texts and the
booth's unit test ``tests/unit/consentHashes.test.ts`` fails when a text changes without it.

``{"terms_version": "kvkk-aydinlatma-v2", "texts": {deployment: {lang: {scope: sha256}}}}``.
"""

from __future__ import annotations

import json
import logging
from functools import cache
from pathlib import Path
from typing import Any

FILE = Path("consent") / "text_sha256.json"
logger = logging.getLogger("onvizit.api.consent_texts")


class ConsentTextsMissing(RuntimeError):
    """A production api without its consent texts: it takes no consent, so it does not start."""


class ConsentTextsUnavailable(Exception):
    """The consent texts cannot be read now: no consent is taken, and the booth sends the patient to staff."""


def path(settings: Any) -> Path:
    """Next to the packs, like the phrases: ``<content>/consent/text_sha256.json``."""
    return Path(settings.packs_dir).parent / FILE


@cache
def _load(file: Path) -> dict[str, Any]:
    doc = json.loads(file.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("texts"), dict):
        raise ValueError("consent text hashes: no texts")
    return doc


def shown(settings: Any, lang: str) -> dict[str, Any]:
    """``{"terms_version": <the version the booth sends for lang>, "text_sha256": {scope: sha256}}``: the
    texts this deployment's booth shows in ``lang``. Raises OSError or ValueError when the file cannot be
    read."""
    doc = _load(path(settings))
    texts = doc["texts"].get(settings.deployment, {}).get(lang) or {}
    base = str(doc.get("terms_version") or "")
    return {"terms_version": base if lang == "tr" else f"{base}:{lang}", "text_sha256": dict(texts)}


def unknown(
    settings: Any,
    lang: str,
    text_sha256: dict[str, str],
    scopes: list[str],
    terms_version: str | None = None,
) -> list[str]:
    """The scopes whose hash is not the text the booth shows for that scope in ``lang`` (empty when every
    one is). With ``terms_version``, a version other than the one shown refuses every scope: an earlier
    text's consent is never taken once a new one is shown. An unreadable file raises
    :class:`ConsentTextsUnavailable`: a consent is never recorded against a text unchecked, and the caller
    sends the patient to staff rather than back to a consent screen that cannot succeed."""
    try:
        now = shown(settings, lang)
    except (OSError, ValueError) as exc:
        raise ConsentTextsUnavailable(str(path(settings))) from exc
    if terms_version is not None and terms_version != now["terms_version"]:
        return list(scopes)
    texts = now["text_sha256"]
    return [s for s in scopes if not texts.get(s) or texts.get(s) != text_sha256.get(s)]


def check_startup(settings: Any) -> None:
    """The consent texts are read once at start. In production an api that cannot read them refuses to start
    (:class:`ConsentTextsMissing`): it would refuse every patient's consent, so no patient ever meets that pod
    (the installer's start check and ``onvizitctl health`` see it first). Elsewhere it is logged."""
    try:
        shown(settings, "tr")
    except (OSError, ValueError) as exc:
        if getattr(settings, "env", "") == "production":
            raise ConsentTextsMissing(
                f"consent texts unreadable: {path(settings)} ({type(exc).__name__})"
            ) from exc
        logger.warning("consent_texts_unreadable file=%s error=%s", path(settings), type(exc).__name__)
