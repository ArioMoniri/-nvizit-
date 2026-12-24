"""Owner decision 162 (2026-12-23, clinician role): Viva's hearing lines, signed as drafted.

Turkish as approved; English, Arabic (formal plural) and Russian on the AI-draft basis of decision 144. The
phrases are recorded in content/phrases/SIGNOFF.md; a changed wording is not signed, and the booth refuses it.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from onvizit_protocols.phrases import LANGUAGES, PhraseFileError, load_phrases

PHRASES = Path(__file__).resolve().parents[3] / "content" / "phrases"

SIGNED = {
    "hearing_far": {
        "tr": "Sizi tam duyamadım, biraz daha yakından konuşur musunuz?",
        "en": "I could not quite hear you. Could you speak a little closer, please?",
        "ar": "لم أسمعكم جيدًا. هل يمكنكم التحدث من مسافة أقرب قليلًا؟",
        "ru": "Я Вас не совсем расслышала. Не могли бы Вы говорить немного ближе?",
    },
    "hearing_close": {
        "tr": "Sesiniz biraz yüksek geliyor, biraz daha geriden konuşur musunuz?",
        "en": (
            "Your voice is coming through a little loud. Could you speak from a little further back, please?"
        ),
        "ar": "صوتكم يصل مرتفعًا قليلًا. هل يمكنكم التحدث من مسافة أبعد قليلًا؟",
        "ru": "Ваш голос звучит немного громко. Не могли бы Вы говорить чуть дальше от микрофона?",
    },
    "hearing_noisy": {
        "tr": "Ortam biraz gürültülü. Biraz daha yakından konuşur musunuz?",
        "en": "It is a little noisy here. Could you speak a little closer, please?",
        "ar": "المكان مزعج قليلًا. هل يمكنكم التحدث من مسافة أقرب قليلًا؟",
        "ru": "Здесь немного шумно. Не могли бы Вы говорить немного ближе?",
    },
    "hearing_unclear": {
        "tr": "Sizi tam anlayamadım, bir kez daha söyler misiniz?",
        "en": "I did not quite understand you. Could you say that once more, please?",
        "ar": "لم أفهمكم تمامًا. هل يمكنكم قول ذلك مرة أخرى؟",
        "ru": "Я Вас не совсем поняла. Не могли бы Вы повторить ещё раз?",
    },
}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_hearing_lines_are_the_signed_words_in_every_language(lang: str) -> None:
    phrases = {p.id: p for p in load_phrases(PHRASES, lang).phrases}
    for pid, texts in SIGNED.items():
        assert phrases[pid].text == texts[lang], (lang, pid)
        assert phrases[pid].kind == "clarify"
        assert not phrases[pid].template
        # Viva's clips are rendered (tr/en/ar/ru, content/clips/manifest.json): the clip gate's marker is
        # gone, so verify_manifest now requires a clip for each.
        assert not phrases[pid].pending_review


def test_signoff_records_decision_162_by_role_only() -> None:
    text = (PHRASES / "SIGNOFF.md").read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| 2026-12-23 | `hearing_far`"))
    assert "Owner decision 162" in row and "The clinician (role only), owner decision 162, 2026-12-23" in row
    for pid, texts in SIGNED.items():
        assert f"| `{pid}` | {texts['tr']} | {texts['en']} | {texts['ar']} | {texts['ru']} |" in text


def test_a_changed_hearing_line_is_not_signed_and_is_refused(tmp_path: Path) -> None:
    """A wording other than the signed one leaves every translation stale: the booth is never served it."""
    for name in ("ui_phrases_tr.yaml", "ui_phrases_en.yaml", "ui_phrases_ar.yaml", "ui_phrases_ru.yaml"):
        shutil.copy(PHRASES / name, tmp_path / name)
    for lang in ("en", "ar", "ru"):
        load_phrases(tmp_path, lang)
    tr = tmp_path / "ui_phrases_tr.yaml"
    signed = SIGNED["hearing_far"]["tr"]
    tr.write_text(
        tr.read_text(encoding="utf-8").replace(signed, "Sizi duyamadım, yaklaşın."), encoding="utf-8"
    )
    for lang in ("en", "ar", "ru"):
        with pytest.raises(PhraseFileError, match="stale"):
            load_phrases(tmp_path, lang)
