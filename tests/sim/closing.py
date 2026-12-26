"""The signed closing line of the patient's read-back (owner sign-off 2026-12-24): a booth line with no facts
by design (no «Düzelt»), so the one story sentence that cites nothing."""

from __future__ import annotations

from onvizit_protocols.story import READBACK_CLOSING, READBACK_CLOSING_RELATIVE

READBACK_CLOSINGS = frozenset({*READBACK_CLOSING.values(), *READBACK_CLOSING_RELATIVE.values()})
