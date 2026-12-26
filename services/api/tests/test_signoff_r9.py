"""Sign-off revision 9 (content/packs/SIGNOFF.md, 2026-12-12): staff-only Turkish lines of the handoff.
A13 the staff note of a fired YELLOW rule, B9 a home glucose reading below 70 or from 300, B4 pack-years,
P1/S4 bleeding-risk medicines on every RED, S3 age and sex not asked before a RED. None is shown or
spoken to the patient and none changes triage."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from tests.conftest import client_for
from tests.test_staff_handoff import answer, at_narrative, fact, make_app, say  # noqa: F401

protocols = pytest.importorskip("onvizit_protocols")
pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[3]


@pytest.fixture(scope="module")
def repo():
    from onvizit_protocols import PackRegistry

    return PackRegistry.load(ROOT / "content" / "packs")


def _notes(
    repo, dept: str, answers: dict[str, Any], fired=(), level=None, bleeding=None
) -> list[dict[str, str]]:
    from onvizit_api.staff_view import staff_notes

    return staff_notes(repo.pack(dept), {k: {"value": v} for k, v in answers.items()}, fired, level, bleeding)


def test_the_staff_texts_are_the_signed_wording() -> None:
    from onvizit_api import staff_view as sv

    assert sv.NOT_ASKED_TR == ""  # owner decision 221: an unasked item is empty for staff
    assert sv.BLEEDING_RISK_TR == "Kanama riskini artırabilecek ilaç (doğrulanmadı)"
    assert sv.GLUCOSE_PROMPT_TR == "Ev şeker ölçümü: {value} mg/dL — hastaya sorun"
    signoff = (ROOT / "content" / "packs" / "SIGNOFF.md").read_text(encoding="utf-8")
    section = signoff[signoff.index("## Lexicons, decision tables, staff text and UI strings — revision 9") :]
    for text in (sv.NOT_ASKED_TR, sv.BLEEDING_RISK_TR, "Kapiller kan şekeri", "Paket-yıl"):
        assert text in section, text


def test_a13_note_of_a_fired_yellow_rule(repo) -> None:
    got = _notes(repo, "dahiliye", {}, fired=["y_hyperglycaemia_pattern"], level="YELLOW")
    assert got == [{"code": "rule_note", "text_tr": "Kapiller kan şekeri"}]
    assert _notes(repo, "dahiliye", {}, fired=["y_high_fever"], level="YELLOW") == []


@pytest.mark.parametrize(
    ("value", "shown"),
    [(69, True), (70, False), (299, False), (300, True), (20, True), (600, True), (150, False)],
)
def test_b9_glucose_prompt_below_70_or_from_300(repo, value: int, shown: bool) -> None:
    got = _notes(repo, "dahiliye", {"known_glucose": value})
    want = [{"code": "glucose", "text_tr": f"Ev şeker ölçümü: {value} mg/dL — hastaya sorun"}]
    assert got == (want if shown else [])


def test_b9_unknown_glucose_gives_no_prompt(repo) -> None:
    assert _notes(repo, "dahiliye", {"known_glucose": "unknown"}) == []


def test_b4_pack_years(repo) -> None:
    got = _notes(repo, "kardiyoloji", {"smoking_years": 30, "smoking_per_day": 10})
    assert got == [{"code": "pack_years", "text_tr": "Paket-yıl (hastanın yanıtlarından): 15"}]
    got = _notes(repo, "kardiyoloji", {"smoking_years": 5, "smoking_per_day": 15})
    assert got[0]["text_tr"].endswith(": 3,8")
    assert _notes(repo, "kardiyoloji", {"smoking_years": 30}) == []


def test_s4_bleeding_risk_on_red_only(repo) -> None:
    got = _notes(repo, "dahiliye", {}, level="RED", bleeding=["Coraspin", "Coraspin", "Coumadin"])
    assert got == [
        {
            "code": "bleeding_risk",
            "text_tr": "Kanama riskini artırabilecek ilaç (doğrulanmadı): Coraspin, Coumadin",
        }
    ]
    assert _notes(repo, "dahiliye", {}, level="YELLOW", bleeding=["Coraspin"]) == []
    assert _notes(repo, "dahiliye", {}, level="RED", bleeding=[]) == []


async def test_s3_red_handoff_names_age_and_sex_not_asked(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "dahiliye")
        inference.extract_facts = []
        state = await say(client, sid, "dışkım kömür gibi kapkaraydı")
        state = await answer(client, sid, "blood_vomit_stool", "yes", "r1")
        assert state["screen"] == "red_core"
        handoff = state["red"]["staff_handoff"]
        for key in ("age", "sex"):
            # Owner decision 221 (ruling of 2026-12-26): empty, its machine status still not_asked.
            assert handoff[key]["value_tr"] == "" and handoff[key]["status"] == "not_asked", key
        assert "Sorulmadı" not in state["red"]["text_tr"]


async def test_s3_not_shown_before_red(make_app, staff_headers, inference):  # noqa: F811
    async with client_for(make_app()) as client:
        sid = await at_narrative(client, staff_headers, "gastroenteroloji")
        inference.extract_facts = [fact("current_medicines", "yes")]
        await say(client, sid, "her gün ilaç içiyorum")
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        assert r.json()["handoff"]["age"] is None and r.json()["handoff"]["sex"] is None
