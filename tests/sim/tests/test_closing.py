"""C-MED condition (#271): the go-live acceptance walk keeps its own copy of the signed read-back closing
(onvizit_ctl has no protocols dependency); it must equal the signed lines, or a wording change would blind
the uncited-sentence check again."""

from __future__ import annotations

from onvizit_ctl import acceptance
from onvizit_protocols.story import READBACK_CLOSING, READBACK_CLOSING_RELATIVE

from sim.closing import READBACK_CLOSINGS


def test_the_acceptance_closings_are_the_signed_lines() -> None:
    signed = set(READBACK_CLOSING.values()) | set(READBACK_CLOSING_RELATIVE.values())
    assert acceptance.READBACK_CLOSINGS == signed
    assert READBACK_CLOSINGS == signed


def test_only_the_closing_is_exempt() -> None:
    sentences = [
        {"text": "Göğüs ağrısı var.", "fact_ids": ["chest_pain_present"]},
        {"text": "Bir cümle.", "fact_ids": []},
        {"text": "Bunları belirttiniz. Doğru mu?", "fact_ids": []},
    ]
    assert acceptance.uncited(sentences) == [sentences[1]]
