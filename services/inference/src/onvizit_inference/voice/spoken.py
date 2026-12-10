"""Spoken-form normaliser. The implementation lives in onvizit_protocols (Turkish number expander, P12)."""

from __future__ import annotations

from collections.abc import Callable

SpokenFn = Callable[[str], str]


class SpokenNormaliserUnavailableError(RuntimeError):
    """onvizit_protocols.to_spoken_tr is not installed."""


def resolve_spoken() -> SpokenFn:
    try:
        from onvizit_protocols import to_spoken_tr
    except ImportError as exc:
        raise SpokenNormaliserUnavailableError(
            "onvizit_protocols.to_spoken_tr is required for TTS (install the protocols workspace package)"
        ) from exc
    return to_spoken_tr
