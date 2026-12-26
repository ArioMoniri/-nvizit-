"""v1.0.1 body-map spot over the API: ``AnswerBody.spot`` is optional and backward compatible, kept with the
answer (the raw dot for audit only), refused for a card not picked, and read by staff as the signed words
only, never the dot."""

from __future__ import annotations

import json
from typing import Any

import pytest

from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.test_answer_integrity import answer_until, reply, to_question
from tests.test_local_auth import _rows

pytestmark = pytest.mark.integration
make_app = redflag.make_app

BOX = [0.4, 0.4, 0.7, 0.7]
TAP = {"code": "karin", "leaf": "karin_alt_sol", "face": "front", "x": 0.5, "y": 0.5, "box": BOX}


async def _at_sites(client, staff_headers, inference) -> tuple[str, dict[str, Any]]:
    sid, state = await to_question(client, staff_headers, inference, "pain_present")
    state = await reply(client, sid, "pain_present", "yes", "evet", "p")
    return sid, await answer_until(client, sid, state, "pain_sites", "b")


def _body(value: Any, spot: Any = None, ts: str = "s1") -> dict[str, Any]:
    body = {"item_id": "pain_sites", "value": value, "mode": "typed", "client_ts": ts}
    return body if spot is None else {**body, "spot": spot}


async def test_a_spot_that_does_not_fit_is_dropped_and_the_answer_stands(
    make_app, staff_headers, inference, raw_dsn
) -> None:
    """C-MED gate: a spot is optional; a bad one (UI bug, atlas drift) never costs the answer its cards."""
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        good = {**TAP, "code": "alt_karin"}
        # karin_alt_sol rolls up to «Alt karın», not «Karın»: that entry is dropped, the other kept
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers", json=_body(["karin", "alt_karin"], [TAP, good])
        )
        assert r.status_code == 200, r.text
        assert "bölgeye ait değil" not in r.text  # no spot error reaches the patient
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        items = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        value = items["pain_sites"]["value_tr"]
        assert value.startswith("Karın") or "Karın" in value  # both cards recorded
        assert "Alt karın · işaretlenen yer (yaklaşık): sol iliak bölge (sol alt kadran)" in value
        assert "Karın · işaretlenen yer" not in value and "Karın · tam yer" not in value
    rows = await _rows(raw_dsn, "SELECT payload::text AS p FROM events WHERE type = 'answer_recorded'")
    stored = [json.loads(x["p"]) for x in rows if '"spot' in x["p"]]
    assert stored[-1]["value"] == ["karin", "alt_karin"]
    assert [e["code"] for e in stored[-1]["spot"]] == ["alt_karin"]
    assert stored[-1]["spot_dropped"] == [{"code": "karin", "reason": "spot_mismatch"}]
    audit = await _rows(
        raw_dsn, "SELECT details::text AS d FROM audit_log WHERE action = 'booth.spot_dropped'"
    )
    assert [json.loads(a["d"]) for a in audit] == [
        {"item_id": "pain_sites", "dropped": [{"code": "karin", "reason": "spot_mismatch"}]}
    ]
    assert all('"x"' not in a["d"] for a in audit)  # no dot in the audit


async def test_staff_read_the_signed_words_and_never_the_dot(make_app, staff_headers, inference) -> None:
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        spot = [
            {**TAP, "code": "alt_karin"},
            {"code": "bel", "skipped": True},  # «Sağ diz» has no entry: its spot step was not offered
        ]
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers", json=_body(["alt_karin", "bel", "sag_diz"], spot)
        )
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        assert r.status_code == 200, r.text
        items = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        value = items["pain_sites"]["value_tr"]
        assert "Alt karın · işaretlenen yer (yaklaşık): sol iliak bölge (sol alt kadran)" in value
        assert "Bel · tam yer belirtilmedi" in value
        assert "Sağ diz ·" not in value
        assert "karin_alt_sol" not in r.text and '"box"' not in r.text and "0.4" not in value


async def test_an_answer_without_a_spot_is_as_before(make_app, staff_headers, inference) -> None:
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=_body(["karin"]))
        assert r.status_code == 200, r.text
        r = await client.get(f"/api/v1/sessions/{sid}/staff-summary", headers=staff_headers)
        items = {i["item_id"]: i for s in r.json()["sections"] for i in s["items"]}
        assert "işaretlenen yer" not in items["pain_sites"]["value_tr"]
        assert "belirtilmedi" not in items["pain_sites"]["value_tr"]


async def test_junk_spots_and_a_failed_audit_never_cost_the_answer(
    make_app, staff_headers, inference, raw_dsn, monkeypatch
) -> None:
    """C-MED gate: malformed entries are dropped, not refused; the audit is best effort."""
    from onvizit_api import audit

    async def broken(*_: Any, **__: Any) -> None:
        raise RuntimeError("audit store down")

    junk = [
        None,
        "x",
        3,
        {"code": None},
        {"code": "karin", "x": "a", "box": "b"},
        {"code": "karin", "skipped": 1},
    ]
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        monkeypatch.setattr(audit, "write", broken)  # only for the answer with the junk spots
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=_body(["karin"], junk))
        monkeypatch.undo()
        assert r.status_code == 200, r.text
    rows = await _rows(raw_dsn, "SELECT payload::text AS p FROM events WHERE type = 'answer_recorded'")
    stored = [json.loads(x["p"]) for x in rows if "spot_dropped" in x["p"]]
    assert len(stored) == 1 and stored[0]["value"] == ["karin"] and "spot" not in stored[0]
    assert len(stored[0]["spot_dropped"]) == len(junk)
    assert {d["code"] for d in stored[0]["spot_dropped"]} <= {"", "karin"}


async def test_a_spot_that_is_not_a_list_is_no_spot(make_app, staff_headers, inference) -> None:
    async with client_for(make_app()) as client:
        sid, _ = await _at_sites(client, staff_headers, inference)
        r = await client.post(f"/api/v1/sessions/{sid}/answers", json=_body(["karin"], "not a list"))
        assert r.status_code == 200, r.text
