"""Booth phrases (content/phrases): every language has every id, translations are current and signed."""

from __future__ import annotations

import re
import shutil
from pathlib import Path

import pytest

from onvizit_protocols.phrases import (
    LANGUAGES,
    PhraseFileError,
    cached_phrases,
    load_phrases,
    phrases_dir_for,
)

PHRASES = Path(__file__).resolve().parents[3] / "content" / "phrases"
# The chat-style booth UI reads these keys (GET /api/v1/booth/phrases).
UI_KEYS = {
    "greeting",
    "how_it_works",
    "voice_or_type",
    "narrative_prompt",
    "ack_short_1",
    "ack_short_2",
    "ack_short_3",
    "transition_questions",
    "clarify",
    "confirm_prefix",
    "closing",
    "summary_intro",
    "fatigue_ok",
    "staff_coming",
    # Live booth correction (2026-12-12): "Haklısınız, kusura bakmayın. …".
    "correction_ack",
    "correction_noted",
    "correction_skip",
    "correction_still_ask",
}
INFORMAL_RU = re.compile(r"(?<![А-Яа-яЁё])(ты|тебя|тебе|твой|твоя)(?![А-Яа-яЁё])", re.I)


def test_phrases_dir_sits_beside_the_packs():
    assert phrases_dir_for(PHRASES.parent / "packs") == PHRASES


@pytest.mark.parametrize("lang", LANGUAGES)
def test_phrase_files_are_complete_current_and_speakable(lang):
    found = cached_phrases(PHRASES, lang)
    turkish = load_phrases(PHRASES, "tr")
    assert [p.id for p in found.phrases] == [p.id for p in turkish.phrases]
    assert UI_KEYS <= {p.id for p in found.phrases}
    assert found.draft is False  # translations signed off in SIGNOFF.md revision 5
    for p in found.phrases:
        assert p.text.strip() and not re.search(r"[0-9٠-٩]", p.text), p.id
        assert p.text.count("?") + p.text.count("؟") <= 1, p.id
        assert not INFORMAL_RU.search(p.text), p.id


def test_turkish_assistant_lines_are_awaiting_review():
    phrases = {p.id: p for p in load_phrases(PHRASES, "tr").phrases}
    assert phrases["ack_short_1"].text == "Anladım, teşekkürler."
    assert phrases["confirm_prefix"].text == "Yani"
    # A template is never pre-rendered: signed (content/phrases/SIGNOFF.md), it carries no marker.
    assert all(phrases[k].pending_review for k in UI_KEYS if k != "correction_noted")
    assert not phrases["correction_noted"].pending_review
    assert not phrases["welcome"].pending_review  # wording that already has a clip


def test_stale_mismatched_or_malformed_translation_is_refused(tmp_path):
    for name in ("ui_phrases_tr.yaml", "ui_phrases_en.yaml", "ui_phrases_ru.yaml"):
        shutil.copy(PHRASES / name, tmp_path / name)
    load_phrases(tmp_path, "en")
    ru = (tmp_path / "ui_phrases_ru.yaml").read_text(encoding="utf-8")
    (tmp_path / "ui_phrases_ru.yaml").write_text(ru.replace("language: ru", "language: en"), encoding="utf-8")
    with pytest.raises(PhraseFileError, match="language"):
        load_phrases(tmp_path, "ru")
    (tmp_path / "ui_phrases_ru.yaml").write_text(ru.replace("draft: false", "draft: true"), encoding="utf-8")
    with pytest.raises(PhraseFileError, match="draft"):
        load_phrases(tmp_path, "ru")
    (tmp_path / "ui_phrases_ru.yaml").write_text(
        ru.replace("  - id: greeting\n", "  - id: hello\n"), encoding="utf-8"
    )
    with pytest.raises(PhraseFileError, match="ids"):
        load_phrases(tmp_path, "ru")
    tr = (tmp_path / "ui_phrases_tr.yaml").read_text(encoding="utf-8")
    (tmp_path / "ui_phrases_tr.yaml").write_text(tr.replace("Merhaba,", "Selam,"), encoding="utf-8")
    with pytest.raises(PhraseFileError, match="stale"):
        load_phrases(tmp_path, "en")
    with pytest.raises(PhraseFileError, match="missing"):
        load_phrases(tmp_path, "ar")
    with pytest.raises(PhraseFileError, match="unknown"):
        load_phrases(tmp_path, "de")
    (tmp_path / "ui_phrases_tr.yaml").write_text("phrases: nope\n", encoding="utf-8")
    with pytest.raises(PhraseFileError, match="no phrases"):
        load_phrases(tmp_path, "tr")
    (tmp_path / "ui_phrases_tr.yaml").write_text(tr + tr[tr.index("  - id: greeting") :], encoding="utf-8")
    with pytest.raises(PhraseFileError, match="duplicate"):
        load_phrases(tmp_path, "tr")
