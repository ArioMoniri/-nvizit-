"""KNOWN GAP (C-MED ruling, C-FLOW v1.0.1; pinned as it is today, not a fix): on flow 2 (the pod) the words of
a reply the reader does not take are dropped from the staff record.

The booth keeps them: ``answer_recorded`` carries the vaulted ``residue`` (the words the answer did not use)
and an end-check edit that reads as the value already held is ``noted`` with its words. Flow 1's staff
summary shows both with their question under the signed label («Hastanın sözleri: …»; ``staff_view``:
``answer_residues`` and the ``note`` evidence). The pod's row writer (``previsit_flow.PrevisitFlow._write`` /
``_materials``, through ``previsit.sheets``) builds the Records row from the engine's answers only and never
reads either, so the words appear nowhere in the row (``content_json`` and ``html``).

When the owner calls the fix (every untaken reply's words go on the staff record with their question, as
flow 1 does), flip the ``…_known_gap`` pins: each word set should then be on the row with its question, as
the flow-1 pin at the end of this file shows it on the staff summary."""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols.understand import fold

from onvizit_api import eventstore
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.pod import PodInference, case
from tests.pod import safe_value as pod_safe_value
from tests.test_confirm_redflag import at_narrative, safe_value, say
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

WORDS = "Hayır. nefes alamıyorum"
#: Neutral words, one per answer kind, that no reader takes (no cue, no fact).
MARKS = {
    "yes_no": "kitap okuyordum",
    "single_choice": "bahçede yürüyordum",
    "multi_choice": "radyo dinliyordum",
    "scale": "televizyon izliyordum",
    "edit": "pencere açıktı",
}


async def _pod_visit(pod_factory: Any, seed: int, reply: Any, edit: Any = None) -> tuple[Any, str, list[Any]]:
    """kardiyoloji on the pod to its end: ``reply(question)`` gives the text sent with the safe value of a
    question (or None), ``edit(pending)`` the end-check edit (or None)."""
    one = case(IdentityGenerator(seed=seed), "kardiyoloji", age=52, sex="M")
    pod = pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503))
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Çarpıntım var.")
    for n in range(1, 250):
        if state["screen"] == "confirm":
            pending = state["pending_confirmations"]
            changed = edit(pending) if edit else None
            decisions = [
                changed
                if changed and changed["fact_id"] == f["fact_id"]
                else {"fact_id": f["fact_id"], "decision": "confirm"}
                for f in pending
            ]
            r = await pod.client.post(f"/api/v1/sessions/{sid}/confirmations", json={"decisions": decisions})
            assert r.status_code == 200, r.text
            state = r.json()
            continue
        if state["screen"] != "question":
            break
        assert not state.get("localise"), state["localise"]
        q = state["question"]
        body = {"item_id": q["item_id"], "value": pod_safe_value(q), "mode": "typed", "client_ts": f"w{n}"}
        text = reply(q)
        if text:
            body["text"] = text
        r = await pod.client.post(f"/api/v1/sessions/{sid}/answers", json=body)
        assert r.status_code == 200, r.text
        state = r.json()
    assert state["screen"] == "story", state["screen"]
    async with pod.services.sessionmaker() as db:
        log = list(await eventstore.load(db, uuid.UUID(sid)))
    return await pod.row(one.person.tc), sid, log


def _on_row(row: Any, words: str) -> bool:
    return fold(words) in fold(row["content_json"]) or fold(words) in fold(str(row["html"]))


def _kept(log: list[Any], item_id: str, key: str) -> bool:
    return any(
        e.type == "answer_recorded" and e.payload.get("item_id") == item_id and key in e.payload for e in log
    )


async def test_kardiyoloji_untaken_reply_words_dropped_on_the_pod_known_gap(pod_factory) -> None:
    """«Hayır. nefes alamıyorum» to syncope: the booth keeps the words (``residue``), the row has none of
    them; the syncope line is only «Bayılma olmadığını belirtiyor.». Flip: the words on the row with
    syncope."""
    row, _, log = await _pod_visit(pod_factory, 27500, lambda q: WORDS if q["item_id"] == "syncope" else None)
    assert _kept(log, "syncope", "residue")
    assert "Bayılma olmadığını belirtiyor." in row["content_json"]
    assert not _on_row(row, "nefes alamıyorum")  # KNOWN GAP (today)
    assert row["red"] is False


async def test_kardiyoloji_untaken_words_of_every_answer_kind_and_the_edit_dropped_on_the_pod_known_gap(
    pod_factory,
) -> None:
    """The same for the first yes/no, single-choice, multi-choice and 0-10 question answered with words the
    reader does not take, and for an end-check edit that is ``noted``: kept by the booth, none on the row."""
    used: dict[str, str] = {}

    def reply(q: dict[str, Any]) -> str | None:
        kind = q["kind"]
        if kind not in MARKS or kind in used:
            return None
        used[kind] = q["item_id"]
        lead = {"yes_no": "Hayır. ", "scale": f"{pod_safe_value(q)}. "}.get(kind, "")
        return lead + MARKS[kind]

    edited: dict[str, str] = {}

    def edit(pending: list[dict[str, Any]]) -> dict[str, Any] | None:
        if edited or not pending:
            return None
        f = next((x for x in pending if x["item_id"] == "syncope"), pending[0])
        edited["edit"] = f["item_id"]
        lead = "evet " if f.get("value") == "yes" else "hayır "
        return {"fact_id": f["fact_id"], "decision": "edit", "value": {"text": lead + MARKS["edit"]}}

    row, _, log = await _pod_visit(pod_factory, 27501, reply, edit)
    assert set(used) == {"yes_no", "single_choice", "multi_choice", "scale"}, used
    assert edited, "no end-check card"
    for kind, item_id in used.items():
        assert _kept(log, item_id, "residue"), kind
        assert not _on_row(row, MARKS[kind]), kind  # KNOWN GAP (today)
    assert not _on_row(row, MARKS["edit"])  # KNOWN GAP (today)


async def test_kardiyoloji_untaken_reply_words_kept_on_the_staff_summary_flow_1(
    make_app, staff_headers, inference
) -> None:
    """Flow 1, the comparison: the same reply's words stay on the staff summary with their question."""
    app = make_app()
    async with client_for(app) as client:
        sid, _ = await at_narrative(client, staff_headers, "kardiyoloji")
        inference.extract_facts = []
        state = await say(client, sid, text="Çarpıntım var.", done=True)
        for n in range(1, 120):
            if state["screen"] != "question":
                break
            q = state["question"]
            body = {"item_id": q["item_id"], "value": safe_value(q), "mode": "typed", "client_ts": f"f{n}"}
            if q["item_id"] == "syncope":
                body["text"] = WORDS
            r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
            assert r.status_code == 200, r.text
            state = r.json()
        summary = await staff(client, sid, staff_headers)
        rows = {i["item_id"]: i for s in summary["sections"] for i in s["items"]}
        assert rows["syncope"]["residue_tr"] == "nefes alamıyorum"
        assert rows["syncope"]["value_tr"] == "Hayır (Hastanın sözleri: nefes alamıyorum)"
