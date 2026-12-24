"""C-MED gate of «Bitir» (#271, 7d747a03): conditions 1 and 2, on the pod (Postgres: CI only).

1. The «Erken bitirildi» mark, its block and staff line are written whatever ``previsit.save_incomplete`` is.
2. The handoff's «Hasta öyküyü onaylamadı» follows the row's approval stamp (``patient_story_approved_at``,
   set only when the approval's ``story_sha256`` is the written story's): an older version's approval is
   not an approval."""

from __future__ import annotations

import json

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import bitir

from tests.pod import case
from tests.test_previsit_partial import part_way, save_incomplete

pytestmark = pytest.mark.integration


async def _ended_with_bitir(pod, tc: str) -> tuple[str, dict]:
    sid, _, _ = await part_way(pod, tc, answers=1)
    r = await pod.client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": bitir.REASON_NOW})
    assert r.status_code == 200, r.text
    assert r.json()["bitir"]["phase"] == "ended", r.json().get("bitir")
    return sid, await pod.drive(sid, r.json())


async def _prompts(pod, sid: str, staff_headers) -> list[dict]:
    r = await pod.client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
    assert r.status_code == 200, r.text
    return r.json()["handoff"].get("prompts") or []


@pytest.mark.parametrize("switch", [False, True])
async def test_the_bitir_mark_is_written_whatever_the_save_incomplete_switch(pod_factory, switch):
    one = case(IdentityGenerator(seed=6390 + int(switch)), "dahiliye", age=41, sex="M")
    pod = pod_factory(one)
    await save_incomplete(pod, on=switch)
    await _ended_with_bitir(pod, one.person.tc)
    row = await pod.row(one.person.tc)
    extras = json.loads(row["content_json"])["_onvizit"]
    assert row["completion"] == "incomplete"
    assert extras["completion"]["status"] == "incomplete" and extras["completion"]["reason"] == "finish_early"
    assert "Tamamlanmadı" in row["html"]
    early = extras["finished_early"]
    assert early["line_tr"] == bitir.staff_line(len(early["unasked"]))
    if early["line_tr"]:
        assert extras["staff_lines"][0]["rule_id"] == "bitir_unasked"


async def test_the_handoff_reads_the_rows_approval_stamp(pod_factory, staff_headers):
    one = case(IdentityGenerator(seed=6392), "dahiliye", age=52, sex="F")
    pod = pod_factory(one)
    sid, state = await _ended_with_bitir(pod, one.person.tc)
    assert state["screen"] == "story", state["screen"]
    assert any(p["code"] == "story_unapproved" for p in await _prompts(pod, sid, staff_headers))
    story = (await pod.story(sid)).json()
    # An approval of another version of the story is refused and stamps nothing.
    stale = await pod.decide(sid, "0" * 64)
    assert stale.status_code == 409, stale.text
    assert any(p["code"] == "story_unapproved" for p in await _prompts(pod, sid, staff_headers))
    r = await pod.decide(sid, story["story_sha256"])
    assert r.status_code == 200, r.text
    await pod.settle()
    assert (await pod.row(one.person.tc))["patient_story_approved_at"] is not None
    assert not any(p["code"] == "story_unapproved" for p in await _prompts(pod, sid, staff_headers))


@pytest.mark.parametrize("reason", ["tired", "other"])
async def test_tired_and_other_still_follow_the_switch(pod_factory, reason):
    """C-MED: ``early`` (the «Bitir» block) comes only from «Bitir»; another finish-early reason with the
    switch off keeps no completion mark and no «Erken bitirildi» block."""
    one = case(IdentityGenerator(seed=6393 + (reason == "other")), "dahiliye", age=33, sex="M")
    pod = pod_factory(one)
    await save_incomplete(pod, on=False)
    sid, _, _ = await part_way(pod, one.person.tc, answers=1)
    r = await pod.client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": reason})
    assert r.status_code == 200, r.text
    assert r.json().get("bitir") is None
    await pod.drive(sid, r.json())
    extras = json.loads((await pod.row(one.person.tc))["content_json"])["_onvizit"]
    assert "completion" not in extras and "finished_early" not in extras
    assert not any(line["rule_id"].startswith("bitir") for line in extras.get("staff_lines") or [])
