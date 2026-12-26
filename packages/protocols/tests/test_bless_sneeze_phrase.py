"""Owner decision 226 (2026-12-26): the sneeze blessing, said over the open question (`voice.bless_sneeze`).

Turkish approved by the owner; English, Arabic (the neutral form) and Russian signed the same day. A changed
wording leaves every translation stale, so the booth is never served it (`test_phrases`).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from onvizit_protocols.phrases import LANGUAGES, load_phrases

PHRASES = Path(__file__).resolve().parents[3] / "content" / "phrases"

SIGNED = {"tr": "Çok yaşayın!", "en": "Bless you!", "ar": "صحة!", "ru": "Будьте здоровы!"}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_blessing_is_the_signed_line_in_every_language(lang: str) -> None:
    phrase = {p.id: p for p in load_phrases(PHRASES, lang).phrases}["bless_sneeze"]
    assert phrase.text == SIGNED[lang]
    assert phrase.kind == "acknowledgement"
    assert not phrase.template
    # Spoken live until its clip is rendered: no clip is required for it yet.
    assert phrase.pending_review
