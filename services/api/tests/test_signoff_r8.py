"""Sign-off revision 8 (content/packs/SIGNOFF.md), round-4 row A14 option (a): on a RED from the dahiliye
or gastroenteroloji pack, the staff handoff carries the static prompt "Ayağa kalkınca baş dönmesi ya da
bayılma: hastaya sorun". Staff only, Turkish only, never shown or spoken to the patient, never part of the
patient summary or triage; nothing is asked of the patient before or after the RED (P10)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_staff_handoff import answer, at_narrative, fact, make_app, say  # noqa: F401

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]
PROMPT = "Ayağa kalkınca baş dönmesi ya da bayılma: hastaya sorun"


def test_the_prompt_is_the_signed_wording() -> None:
    from onvizit_api.staff_view import HAEMODYNAMIC_PROMPT_TR

    assert HAEMODYNAMIC_PROMPT_TR == PROMPT


def test_the_prompt_is_recorded_in_revision_8() -> None:
    signoff = (ROOT / "content" / "packs" / "SIGNOFF.md").read_text(encoding="utf-8")
    start = signoff.index("## Staff text and UI strings — revision 8")
    section = signoff[start:]
    assert f'`HAEMODYNAMIC_PROMPT_TR` "{PROMPT}"' in section
    assert "A14" in section and "Vivax Teknoloji" in section


@pytest.mark.parametrize(
    ("dept", "level", "shown"),
    [
        ("dahiliye", "RED", True),
        ("gastroenteroloji", "RED", True),
        ("dahiliye", "YELLOW", False),
        ("gastroenteroloji", "GREEN", False),
        ("kardiyoloji", "RED", False),
        ("noroloji", "RED", False),
        ("genel", "RED", False),
        ("", "RED", False),
    ],
)
def test_prompt_only_on_red_from_the_two_packs(dept: str, level: str, shown: bool) -> None:
    from onvizit_api.staff_view import staff_prompts

    got = staff_prompts(dept, level)
    assert got == ([{"code": "orthostatic", "text_tr": PROMPT}] if shown else [])


async def _melena_red(client, staff_headers, inference, dept: str) -> tuple[str, dict[str, Any]]:
    sid = await at_narrative(client, staff_headers, dept)
    inference.extract_facts = []
    state = await say(client, sid, "dışkım kömür gibi kapkaraydı")
    assert state["question"]["item_id"] == "blood_vomit_stool"
    state = await answer(client, sid, "blood_vomit_stool", "yes", "r1")
    assert state["screen"] == "red_core"
    return sid, state


@pytest.mark.parametrize("dept", ["dahiliye", "gastroenteroloji"])
async def test_red_handoff_carries_the_prompt(make_app, staff_headers, inference, dept: str):  # noqa: F811
    async with client_for(make_app()) as client:
        sid, state = await _melena_red(client, staff_headers, inference, dept)
        handoff = state["red"]["staff_handoff"]
        assert handoff["prompts"] == [{"code": "orthostatic", "text_tr": PROMPT}]
        # The patient's script, summary and triage are unchanged by it.
        assert PROMPT not in state["red"]["text_tr"]
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200 and r.json()["handoff"]["prompts"] == handoff["prompts"]
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        if r.status_code == 200:
            assert PROMPT not in r.text


async def test_handoff_before_red_has_no_prompt(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "gastroenteroloji")
        inference.extract_facts = [fact("current_medicines", "yes")]
        await say(client, sid, "her gün ilaç içiyorum")
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        assert r.json()["handoff"]["prompts"] == []
