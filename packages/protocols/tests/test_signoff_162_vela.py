"""Owner decision 162 (2026-12-23, clinician role): Vela's introduction, signed as drafted.

Turkish (formal "siz") as approved; English, Arabic (formal plural) and Russian (formal "Вы") on the AI-draft
basis of decision 144. Recorded in content/phrases/SIGNOFF.md; a changed wording is not signed and is refused.
"""

from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from onvizit_protocols.phrases import LANGUAGES, PhraseFileError, load_phrases

PHRASES = Path(__file__).resolve().parents[3] / "content" / "phrases"

SIGNED = {
    "tr": (
        "Ben de {name}. Beni ekranda görmezsiniz, yalnızca sesimi duyarsınız: önceden hazırlanmamış bir soru"
        " olduğunda onu ben sorarım."
    ),
    "en": (
        "And I am {name}. You will not see me on the screen, only hear my voice: when a question comes up"
        " that was not prepared in advance, I am the one who asks it."
    ),
    "ar": (
        "وأنا {name}. لن تروني على الشاشة، بل ستسمعون صوتي فقط: وإذا طُرح سؤال لم يُعَدّ مسبقًا"
        " فأنا من يطرحه عليكم."
    ),
    "ru": (
        "А я — {name}. Вы не увидите меня на экране, только услышите мой голос: если возникнет вопрос, не"
        " подготовленный заранее, его задам я."
    ),
}


@pytest.mark.parametrize("lang", LANGUAGES)
def test_vela_intro_is_the_signed_line_in_every_language(lang: str) -> None:
    phrase = {p.id: p for p in load_phrases(PHRASES, lang).phrases}["vela_intro"]
    assert phrase.text == SIGNED[lang]
    assert phrase.text.count("{name}") == 1
    # Said live by Vela with her name filled in: a template, never pre-rendered, carries no clip marker.
    assert phrase.template and not phrase.pending_review


def test_signoff_records_decision_162_by_role_only() -> None:
    text = (PHRASES / "SIGNOFF.md").read_text(encoding="utf-8")
    row = next(line for line in text.splitlines() if line.startswith("| 2026-12-23 | `vela_intro`"))
    assert "Owner decision 162" in row and "The clinician (role only), owner decision 162, 2026-12-23" in row
    assert f"| `vela_intro` | {SIGNED['tr']} | {SIGNED['en']} | {SIGNED['ar']} | {SIGNED['ru']} |" in text


def test_a_changed_vela_intro_is_not_signed_and_is_refused(tmp_path: Path) -> None:
    """Another Turkish wording leaves every translation stale: the booth is never served it."""
    for name in ("ui_phrases_tr.yaml", "ui_phrases_en.yaml", "ui_phrases_ar.yaml", "ui_phrases_ru.yaml"):
        shutil.copy(PHRASES / name, tmp_path / name)
    tr = tmp_path / "ui_phrases_tr.yaml"
    tr.write_text(tr.read_text(encoding="utf-8").replace(SIGNED["tr"], "Ben de {name}."), encoding="utf-8")
    for lang in ("en", "ar", "ru"):
        with pytest.raises(PhraseFileError, match="stale"):
            load_phrases(tmp_path, lang)
