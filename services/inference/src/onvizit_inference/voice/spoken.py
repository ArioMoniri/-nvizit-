"""Spoken-form normaliser. The implementation lives in onvizit_protocols (number expanders, P12)."""

from __future__ import annotations

from collections.abc import Callable

SpokenFn = Callable[[str], str]


class SpokenNormaliserUnavailableError(RuntimeError):
    """onvizit_protocols.to_spoken_tr is not installed."""


def resolve_spoken(language: str = "tr") -> SpokenFn:
    name = "to_spoken_tr" if language == "tr" else "to_spoken"
    try:
        import onvizit_protocols

        fn = getattr(onvizit_protocols, name)
    except (ImportError, AttributeError) as exc:
        raise SpokenNormaliserUnavailableError(
            f"onvizit_protocols.{name} is required for TTS (install the protocols workspace package)"
        ) from exc
    if language == "tr":
        return fn
    return lambda text: fn(text, language)
