"""The signed general form map (content/forms/). muayene-1 was the draft the owner approved (it stays under
the fixtures for the other tests); muayene-2 (decision 140) is muayene-1 with exactly the r31 rules, a
diff test_form_map_r31 keeps."""

from __future__ import annotations

from pathlib import Path

import yaml
from previsit_synthetic import DEPARTMENTS, FIXTURES

from onvizit_protocols.form_maps import FormMapRegistry

ROOT = next(p for p in Path(__file__).resolve().parents if (p / "content" / "packs").is_dir())
FORMS = ROOT / "content" / "forms"


def test_the_signed_map_is_muayene_2_and_the_fixture_keeps_the_muayene_1_rules() -> None:
    signed = yaml.safe_load((FORMS / "muayene.yaml").read_text(encoding="utf-8"))
    draft = yaml.safe_load((FIXTURES / "muayene_map.draft.yaml").read_text(encoding="utf-8"))
    assert (signed["version"], signed["status"]) == ("muayene-2", "signed")
    # The fixture carries the muayene-1 approval too (owner decision 68); it keeps its own version id.
    assert (draft["version"], draft["status"]) == ("muayene-draft-1", "signed")
    assert "history" in signed and "history" not in draft


def test_the_directory_loads_without_drafts_and_serves_every_department() -> None:
    maps = FormMapRegistry.load(FORMS)
    assert maps.versions() == ["muayene-2"] and maps.general.status == "signed"
    assert {maps.select(code).version for code in DEPARTMENTS} == {"muayene-2"}


def test_the_sign_off_is_recorded_by_role_only() -> None:
    record = (FORMS / "README.md").read_text(encoding="utf-8")
    assert "muayene-1" in record and "muayene-2" in record and "roles only" in record
    assert sorted(p.name for p in FORMS.iterdir()) == ["README.md", "muayene.yaml"]
