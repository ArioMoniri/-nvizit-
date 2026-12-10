"""Narrative limits gate, done phrases and the state blocks rendered for the booth."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from onvizit_api.booth_service import is_done_phrase, narrative_limits, render_context, render_narrative

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


def settings(env: str, **kw: str) -> SimpleNamespace:
    return SimpleNamespace(env=env, packs_dir=str(PACKS), narrative_policy=kw.get("policy", ""))


def test_unsigned_limits_serve_outside_production_only() -> None:
    assert narrative_limits(settings("staging")) == {"max_turns": 4, "time_cap_s": 180}
    assert narrative_limits(settings("dev")) == {"max_turns": 4, "time_cap_s": 180}
    # Production keeps the signed single-turn narrative until the new numbers are signed.
    assert narrative_limits(settings("production")) is None


def test_signed_limits_serve_in_production(tmp_path: Path) -> None:
    from onvizit_protocols.narrative_policy import load_narrative_policy

    signoff = '{by: "dr", role: "clinician", at: "2026-12-11"}'
    policy = tmp_path / "narrative.yaml"
    policy.write_text(
        f"max_turns: {{value: 3, signoff: {signoff}}}\ntime_cap_s: {{value: 150, signoff: {signoff}}}\n",
        encoding="utf-8",
    )
    digest = load_narrative_policy(policy).hash
    assert narrative_limits(settings("production", policy=str(policy))) is None  # not in SIGNOFF.md
    (tmp_path / "SIGNOFF.md").write_text(
        f"## Signed policy hashes\n\n| Policy | SHA-256 |\n| --- | --- |\n| `narrative` | `{digest}` |\n",
        encoding="utf-8",
    )
    other = tmp_path / "copy" / "narrative.yaml"
    other.parent.mkdir()
    other.write_text(policy.read_text(encoding="utf-8"), encoding="utf-8")
    (other.parent / "SIGNOFF.md").write_text((tmp_path / "SIGNOFF.md").read_text(), encoding="utf-8")
    assert narrative_limits(settings("production", policy=str(other))) == {"max_turns": 3, "time_cap_s": 150}


def test_missing_policy_is_a_single_turn(tmp_path: Path) -> None:
    assert narrative_limits(settings("dev", policy=str(tmp_path / "none.yaml"))) is None


@pytest.mark.parametrize(
    ("text", "done"),
    [
        ("Hayır, başka yok.", True),
        ("BASKA YOK", True),
        ("Bu kadar", True),
        ("yok", True),
        ("Nothing else.", True),
        ("Нет", True),
        ("Başka yok ama dün ateşim vardı", False),
        ("Ağrım yok ama başım dönüyor", False),
    ],
)
def test_done_phrases(text: str, done: bool) -> None:
    assert is_done_phrase(text) is done


def test_render_blocks_keep_signed_labels_only() -> None:
    assert render_context({"about_item": "a", "about_label": "Ağrı", "free": "model text"}) == {
        "about_item": "a",
        "about_label": "Ağrı",
    }
    assert render_context(None) is None and render_context({"about_item": "a"}) is None
    block = render_narrative(None, "narrative")
    assert block == {
        "open": True,
        "turns": 0,
        "max_turns": 1,
        "time_left_s": None,
        "closed_reason": None,
        "covered": [],
    }
