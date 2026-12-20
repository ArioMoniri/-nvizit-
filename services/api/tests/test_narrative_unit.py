"""Narrative limits gate, done phrases and the state blocks rendered for the booth."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from onvizit_api.booth_service import is_done_phrase, narrative_limits, render_context, render_narrative

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


def settings(env: str, **kw: str) -> SimpleNamespace:
    return SimpleNamespace(env=env, packs_dir=str(PACKS), narrative_policy=kw.get("policy", ""))


def test_signed_repo_limits_serve_everywhere() -> None:
    # Signed (content/interview/SIGNOFF.md revision 1): production runs the multi-turn narrative too.
    for env in ("dev", "staging", "production"):
        assert narrative_limits(settings(env)) == {"max_turns": 4, "time_cap_s": 180}, env


def test_unsigned_limits_serve_outside_production_only(tmp_path: Path) -> None:
    marker = '"proposed by engineering, requires clinical sign-off"'
    policy = tmp_path / "narrative.yaml"
    policy.write_text(
        f"max_turns: {{value: 5, signoff: {marker}}}\ntime_cap_s: {{value: 200, signoff: {marker}}}\n",
        encoding="utf-8",
    )
    assert narrative_limits(settings("staging", policy=str(policy))) == {"max_turns": 5, "time_cap_s": 200}
    assert narrative_limits(settings("dev", policy=str(policy))) == {"max_turns": 5, "time_cap_s": 200}
    # Production keeps the single-turn narrative while numbers are unsigned.
    assert narrative_limits(settings("production", policy=str(policy))) is None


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
        "follow_prompt": None,
        "covered": [],
    }
    # RB-22: a follow prompt keeps its number and signed words only, and only while the story is open.
    offered = {"n": 1, "text_tr": "Şikâyetiniz nasıl seyretti?", "covers": ["onset"], "free": "model text"}
    assert render_narrative({"open": True, "follow_prompt": offered}, "narrative")["follow_prompt"] == {
        "n": 1,
        "text_tr": "Şikâyetiniz nasıl seyretti?",
    }
    assert render_narrative({"open": False, "follow_prompt": offered}, "question")["follow_prompt"] is None
