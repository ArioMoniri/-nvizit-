"""Sim review r27 N12 (owner decision 2026-12-21, option b): the read-back line of a told verbal severity
before the 0-10 question. A draft until signed: off by default, and never used unsigned or with words other
than those signed (``approved_sha256``)."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest
import yaml

from onvizit_api import severity_readback as sr

SHIPPED = Path(__file__).resolve().parents[3] / "content" / "overlays" / sr.FILE


def _signed(tmp_path: Path, **changes: Any) -> Path:
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    raw |= {"approved": True, "signoff": {"role": "clinician", "at": "2026-12-21", "decision": 0}}
    raw["approved_sha256"] = sr.words_sha256(sr.ReadbackFile.model_validate(raw))
    raw |= changes
    path = tmp_path / sr.FILE
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return path


def _unsigned(tmp_path: Path) -> Path:
    """The shipped words with the signature taken away: an unsigned file is never used."""
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    raw |= {"approved": False, "signoff": None, "approved_sha256": None}
    path = tmp_path / "unsigned" / sr.FILE
    path.parent.mkdir()
    path.write_text(yaml.safe_dump(raw, allow_unicode=True), encoding="utf-8")
    return path


def _settings(path: Path, on: bool = True) -> Any:
    return SimpleNamespace(severity_readback=on, severity_readback_path=str(path), packs_dir="content/packs")


def test_the_shipped_file_is_signed_and_the_switch_is_on_by_default(tmp_path: Path) -> None:
    """Owner decision 120: the exact words are signed in the clinician role and switched on; the same words
    without the signature are never used."""
    from onvizit_api.config import Settings

    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    doc = sr.ReadbackFile.model_validate(raw)
    assert raw["approved"] is True and raw["signoff"]["role"] == "clinician"
    assert raw["signoff"]["decision"] == 120 and raw["signoff"]["at"] == "2026-12-21"
    assert raw["approved_sha256"] == sr.words_sha256(doc)
    assert Settings.model_fields["severity_readback"].default is True
    assert sr.active(_settings(SHIPPED)) is not None
    assert sr.active(_settings(SHIPPED, on=False)) is None
    assert sr.active(_settings(_unsigned(tmp_path))) is None  # on, but unsigned: never used
    assert set(doc.words_tr) == {"az", "orta", "cok"}
    assert set(doc.translations) == {"en", "ar", "ru"}
    for t in doc.translations.values():
        assert sr.SLOT in t.line and set(t.words) == set(doc.words_tr)


def test_signed_exactly_it_is_used_only_with_the_switch_on(tmp_path: Path) -> None:
    path = _signed(tmp_path)
    assert sr.active(_settings(path)) is not None
    assert sr.active(_settings(path, on=False)) is None


def test_words_changed_after_signing_are_never_used(tmp_path: Path) -> None:
    path = _signed(tmp_path, line_tr="Başka bir cümle {derece}.")
    assert sr.active(_settings(path)) is None


@pytest.mark.parametrize(
    ("told", "language", "want"),
    [
        ("orta", "tr", "Şikâyetinizin sizi orta derecede rahatsız ettiğini söylemiştiniz."),
        ("az", "tr", "Şikâyetinizin sizi az rahatsız ettiğini söylemiştiniz."),
        ("cok", "en", "You told us your complaint bothers you a lot."),
    ],
)
def test_the_told_word_fills_the_line(tmp_path: Path, told: str, language: str, want: str) -> None:
    doc = sr.active(_settings(_signed(tmp_path)))
    assert doc is not None
    words = sr.line_for(doc, told, language)
    assert words is not None and words.startswith(want) and "0" in words and "10" in words


def test_no_line_for_a_value_the_file_has_no_words_for(tmp_path: Path) -> None:
    doc = sr.active(_settings(_signed(tmp_path)))
    assert (
        doc is not None and sr.line_for(doc, "unknown", "tr") is None and sr.line_for(doc, None, "tr") is None
    )


def test_the_signed_line_is_static_speech_only_while_active(tmp_path: Path) -> None:
    """Without the AI consent only signed static texts are spoken: the read-back line, filled with its own
    words, once signed and on; never unsigned."""
    from onvizit_api import static_speech

    repo = SHIPPED.parents[1]
    path = _signed(tmp_path)
    on = SimpleNamespace(
        severity_readback=True,
        severity_readback_path=str(path),
        packs_dir=str(repo / "packs"),
        phrases_dir=str(repo / "phrases"),
    )
    doc = sr.active(on)
    assert doc is not None
    words = sr.line_for(doc, "orta", "tr")
    assert words is not None and static_speech.is_static(on, "tr", words)
    off = SimpleNamespace(**{**vars(on), "severity_readback_path": str(_unsigned(tmp_path))})
    assert not static_speech.is_static(off, "tr", words)
