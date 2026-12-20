"""The signed general form map (content/forms/) is the draft the owner approved, with a new version and
status and nothing else changed; the draft stays under the fixtures for the other tests."""

from __future__ import annotations

from pathlib import Path

import yaml
from previsit_synthetic import DEPARTMENTS, FIXTURES

from onvizit_protocols.form_maps import FormMapRegistry

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "content" / "packs").is_dir())
FORMS = ROOT / "content" / "forms"


def test_the_signed_map_is_the_approved_draft() -> None:
    signed = yaml.safe_load((FORMS / "muayene.yaml").read_text(encoding="utf-8"))
    draft = yaml.safe_load((FIXTURES / "muayene_map.draft.yaml").read_text(encoding="utf-8"))
    assert (signed.pop("version"), signed.pop("status")) == ("muayene-1", "signed")
    # The fixture carries the approval too (owner decision 68); it keeps its own version id.
    assert (draft.pop("version"), draft.pop("status")) == ("muayene-draft-1", "signed")
    assert signed == draft


def test_the_directory_loads_without_drafts_and_serves_every_department() -> None:
    maps = FormMapRegistry.load(FORMS)
    assert maps.versions() == ["muayene-1"] and maps.general.status == "signed"
    assert {maps.select(code).version for code in DEPARTMENTS} == {"muayene-1"}


def test_the_sign_off_is_recorded_by_role_only() -> None:
    record = (FORMS / "README.md").read_text(encoding="utf-8")
    assert "muayene-1" in record and "roles only" in record
    assert sorted(p.name for p in FORMS.iterdir()) == ["README.md", "muayene.yaml"]
