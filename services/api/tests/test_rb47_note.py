"""RB-47: the doctor note marks what a child reported, and the ``child.*`` settings."""

from __future__ import annotations

import uuid
from functools import cache
from pathlib import Path
from typing import Any

import httpx
import pytest
from onvizit_protocols import PackRegistry
from onvizit_protocols.story import fact_sheet
from onvizit_protocols.summary import build_patient_summary

from onvizit_api import settings_registry as reg
from onvizit_api.inference import InferenceClient
from onvizit_api.model_text import MemoryTextStore, child_reported_note, note_and_story, text_key

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
ANSWERS = {
    "chief_complaint": ("öksürük", "parent"),
    "cough": ("yes", "child"),
    "allergies": ("no", "child"),
    "severe_bleeding": ("no", "child"),
    "child_lethargy": ("no", "parent"),
    "severity": (4, "child"),
}


@cache
def registry() -> PackRegistry:
    return PackRegistry.load(PACKS)


def sheets(by: bool = True) -> dict[str, dict[str, Any]]:
    pack = registry().pack("pediatri")
    answers: dict[str, dict[str, Any]] = {}
    for item_id, (value, who) in ANSWERS.items():
        answers[item_id] = {"value": value, "evidence": [{"kind": "answer", "ref": "event:1"}]}
        if by:
            answers[item_id]["by"] = who
    out = {}
    for kind, voice in (("note", "staff"), ("story", "patient")):
        summary = build_patient_summary(pack, list(answers), answers, [], set(), "GREEN", voice=voice)
        rows = [i for sec in summary["sections"] for i in sec["items"]]
        out[kind] = fact_sheet(pack, rows, answers, voice=voice)
    return out


def test_fact_sheet_marks_only_what_a_child_reported_and_matters():
    facts = {f["id"]: f for f in sheets()["note"]["facts"]}
    assert {i for i, f in facts.items() if f.get("reported_by") == "child"} == {
        "allergies",
        "severe_bleeding",
        "severity",
    }
    # The cough is the child's too, but it is no red flag, medicine, allergy, dose or number.
    assert "reported_by" not in facts["cough"] and "reported_by" not in facts["child_lethargy"]
    # With no answerer in the session the sheet is as before (same text key).
    plain = sheets(by=False)
    assert all("reported_by" not in f for f in plain["note"]["facts"])
    assert text_key("note", plain["note"]) != text_key("note", sheets()["note"])


def test_child_reported_note_line():
    note = child_reported_note(sheets()["note"])
    assert note is not None and set(note["fact_ids"]) == {"allergies", "severe_bleeding", "severity"}
    assert note["text"].startswith("Çocuk bildirdi: ") and note["text"].endswith(".")
    assert child_reported_note(sheets(by=False)["note"]) is None


async def test_the_note_is_stored_with_the_child_reported_line():
    def refuse(request: httpx.Request) -> httpx.Response:
        return httpx.Response(503)  # the model is away: the signed templates

    async with httpx.AsyncClient(transport=httpx.MockTransport(refuse)) as http:
        client = InferenceClient("http://inference.test", "token", http)
        got = await note_and_story(MemoryTextStore(), client, uuid.uuid4(), sheets(), [])
        plain = await note_and_story(MemoryTextStore(), client, uuid.uuid4(), sheets(by=False), [])
    assert got["note"]["child_reported"]["text"].startswith("Çocuk bildirdi: ")
    assert "child_reported" not in got["story"]  # the patient's own story carries no staff mark
    assert "child_reported" not in plain["note"]


# --- settings -----------------------------------------------------------------------------------------


def test_child_settings_defaults_are_off_and_bounded():
    d = reg.defaults()
    assert reg.child_settings(d) == {
        "enabled": False,
        "min_age": 6,
        "playful_max_age": 12,
        "confirm_with_parent": True,
        "voice_rate": 1.0,
    }
    for key in (
        "child.mode_enabled",
        "child.min_age",
        "child.playful_max_age",
        "child.confirm_with_parent",
        "child.voice_rate",
    ):
        spec = reg.REGISTRY[key]
        assert (spec.page, spec.takes_effect, spec.applied_by) == ("Settings › Children", "live", "api")
    assert d["child.voice_rate"] < d["voice.rate_default"]  # slower than the adult default


def test_child_age_bounds_span_keys():
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate("child.min_age", 10, current={"child.playful_max_age": 8})
    assert (refused.value.code, refused.value.key) == ("out_of_bounds", "child.min_age")
    assert reg.validate("child.min_age", 8, current={"child.playful_max_age": 8}) == 8
    with pytest.raises(reg.SettingRefused):
        reg.validate("child.playful_max_age", 6, current={"child.min_age": 7})
    for key, bad in (("child.min_age", 2), ("child.playful_max_age", 18), ("child.voice_rate", 2.5)):
        with pytest.raises(reg.SettingRefused):
            reg.validate(key, bad)


def test_a_registry_without_compiled_packs_has_no_child_packs():
    """The answerer code never breaks a session of a registry facade that serves plain packs."""
    from types import SimpleNamespace

    from onvizit_api import answerer

    services = SimpleNamespace(registry=SimpleNamespace(pack=lambda dept: {"items": {}}))
    loaded = SimpleNamespace(state={"department": "kardiyoloji"}, events=[])
    assert answerer.pack_of(SimpleNamespace(s=services), loaded) is None
    assert answerer.pack_of(SimpleNamespace(s=SimpleNamespace(registry=object())), loaded) is None
