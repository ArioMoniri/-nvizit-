"""C-MED rule 8030730655 (#271): the «Erken bitirildi» mark of the staff queue row (GET /admin/previsit), from
the row's ``_onvizit.finished_early`` block. No database."""

from __future__ import annotations

from types import SimpleNamespace

from onvizit_protocols import bitir

from onvizit_api.admin_previsit import _finished_early


def _row(block, approved=None):
    return SimpleNamespace(
        content_json={"_onvizit": {"finished_early": block}}, patient_story_approved_at=approved
    )


def test_the_queue_row_carries_the_line_labels_and_approval() -> None:
    block = bitir.record(
        {"coughing_blood": "Kanlı balgam", "chest_pain": "Göğüs ağrısı"}, ["coughing_blood", "chest_pain"]
    )
    early = _finished_early(_row(block))
    assert early == {
        "line_tr": "Erken bitirildi: 2 güvenlik sorusu sorulmadı — yüz yüze sorun.",
        "unasked": 2,
        "labels_tr": ["Kanlı balgam", "Göğüs ağrısı"],
        "story_unapproved": True,
    }
    assert _finished_early(_row(block, approved="2026-12-24T12:00:00Z"))["story_unapproved"] is False


def test_no_mark_without_bitir() -> None:
    assert (
        _finished_early(SimpleNamespace(content_json={"_onvizit": {}}, patient_story_approved_at=None))
        is None
    )


def test_the_queue_mark_fits_the_admin_list_schema() -> None:
    """C-UI (#271): the list row schema (additionalProperties false) carries finished_early."""
    import json
    from pathlib import Path

    import jsonschema

    schema = json.loads(
        (
            Path(__file__).resolve().parents[3] / "docs/contracts/schemas/admin-previsit-list.schema.json"
        ).read_text(encoding="utf-8")
    )
    part = schema["$defs"]["row"]["properties"]["finished_early"]
    for block in (bitir.record({"coughing_blood": "Kanlı balgam"}, ["coughing_blood"]), bitir.record({}, [])):
        jsonschema.validate(_finished_early(_row(block)), part)
