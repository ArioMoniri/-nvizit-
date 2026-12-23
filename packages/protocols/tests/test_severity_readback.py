"""N12 read-back words (owner decision 120): the one reader the API and the clip build share."""

from __future__ import annotations

from pathlib import Path

from onvizit_protocols import severity_readback as readback

FILE = Path(__file__).resolve().parents[3] / "content" / "overlays" / readback.FILE


def test_the_signed_file_fills_each_of_its_own_words():
    doc = readback.signed(readback.load(FILE))
    assert doc is not None and doc.approved_sha256 == readback.words_sha256(doc)
    lines = readback.filled_lines(doc, "tr")
    assert set(lines) == set(doc.words_tr) and not any(readback.SLOT in t for t in lines.values())
    assert readback.line_for(doc, "orta", "tr") == lines["orta"]
    # No words in a language: no line (the signed 0-10 question is asked in it), never the Turkish line.
    assert readback.line_for(doc, "orta", "xx") is None
    assert readback.line_for(doc, "unknown", "tr") is None and readback.line_for(doc, None, "tr") is None
    assert set(readback.filled_lines(doc, "en")) == set(doc.translations["en"].words)
    assert readback.filled_lines(doc, "xx") == {}


def test_edited_or_slotless_words_are_not_signed(tmp_path):
    doc = readback.load(FILE)
    assert doc is not None
    assert readback.signed(doc.model_copy(update={"line_tr": doc.line_tr + " "})) is None
    assert readback.signed(doc.model_copy(update={"approved": False})) is None
    assert readback.signed(None) is None
    bad = tmp_path / "x.yaml"
    bad.write_text("overlay_version: [", encoding="utf-8")
    assert readback.load(bad) is None and readback.load(tmp_path / "missing.yaml") is None
    slotless = doc.model_copy(update={"line_tr": "Sabit."})
    slotless = slotless.model_copy(update={"approved_sha256": readback.words_sha256(slotless)})
    assert readback.signed(slotless) is None
