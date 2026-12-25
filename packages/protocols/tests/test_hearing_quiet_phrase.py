"""Owner approval 2026-12-26 (v1.0.1): Viva's louder-speech line, ``hearing_quiet``.

Said when the speech relay heard a voice too quiet to transcribe (the hearing verdict's reason ``quiet``).
Turkish as the owner approved it; English, Arabic (formal plural) and Russian on the AI-draft basis of
decision 144. Recorded clips are the owner's choice: until they are rendered the line keeps
``review: pending``, so the clip gate waits for it rather than shipping it unspoken. Recorded in
content/phrases/SIGNOFF.md.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from onvizit_protocols.phrases import LANGUAGES, load_phrases

PHRASES = Path(__file__).resolve().parents[3] / "content" / "phrases"

APPROVED = {
    "tr": "Sizi duyamıyorum, biraz daha yüksek sesle konuşur musunuz?",
    "en": "I cannot hear you. Could you speak a little louder, please?",
    "ar": "لا أسمعكم. هل يمكنكم التحدث بصوت أعلى قليلًا؟",
    "ru": "Я Вас не слышу. Не могли бы Вы говорить немного громче?",
}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_louder_speech_line_is_the_approved_wording_in_every_language(lang: str) -> None:
    phrase = {p.id: p for p in load_phrases(PHRASES, lang).phrases}["hearing_quiet"]
    assert phrase.text == APPROVED[lang]
    assert phrase.kind == "clarify"
    assert not phrase.template
    # No clip yet: the clip gate's marker stays until the recorded clips are in content/clips/manifest.json.
    assert phrase.pending_review


def test_signoff_records_the_approval_and_the_wording() -> None:
    text = (PHRASES / "SIGNOFF.md").read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| 2026-12-26 | `hearing_quiet`"))
    assert "Owner approval 2026-12-26" in row and "decision 144" in row
    wording = next(line for line in text.splitlines() if line.startswith("| `hearing_quiet` |"))
    for lang in LANGUAGES:
        assert APPROVED[lang] in wording, lang
