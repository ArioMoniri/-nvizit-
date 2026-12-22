"""Simulation round 29 (rules only) over the API with the real engine and content/packs: the booth-level
regressions of the round's findings, replayed with the personas' own words (``personas27.py`` n2, the
RB-22 follow personas of ``personas.py``, ``personas28.py``).

- S1: a sprain told in the story, then "düşmedim" said again and again at its told-check: a fall denial is
  never read, and with ``booth_service.R29_TOLD_INJURY_KEPT`` (signed in revision 29, decision 130,
  docs/review/signoff-r29.md S1; shipped on) the closing "bilmiyorum" keeps the told injury, so the limb red
  flags follow; never after the injury itself is denied. The switch off (the revision-28 gating) is kept as
  a variant test: the unknown is the patient's own.
- S3: noroloji no longer asks the diabetes question after "no long-term illness" once both stroke red flags
  are answered "no" (the only rule that reads it can no longer fire); the r28 R1 guard still holds.
- N12: "orta" / "hafif" to a 0-10 question is read once, with the signed verbal severity words: the
  signed "Bilmiyorum", the word kept as the told verbal severity; never asked in a loop. The receipt and the
  end check show the told word ("Orta", the signed option label), the stored answer stays the unknown.
- R4: phone numbers, e-mail addresses and TC-like numbers said in the story or a reply are masked before
  anything is stored (the vault, the complaint, the staff story), the masked token kept.
"""

from __future__ import annotations

import uuid
from typing import Any

import pytest
from sqlalchemy import select

from onvizit_api import booth_service
from onvizit_api.models import Event, VaultRecord
from tests import test_confirm_redflag as redflag
from tests.conftest import client_for
from tests.replay_r21 import interpret, replay
from tests.test_confirm_redflag import at_narrative, confirm, confirm_all, say
from tests.test_medicine_clarify_api import staff

pytestmark = pytest.mark.integration
make_app = redflag.make_app

LIMB_FLAGS = ("limb_cold_numb", "severe_bleeding")


async def _story(client, staff_headers, dept: str, turns: list[str]) -> tuple[str, dict[str, Any]]:
    sid, state = await at_narrative(client, staff_headers, dept)
    for text in turns:
        if state["screen"] != "narrative":
            break
        state = await say(client, sid, text=text)
    if state["screen"] == "narrative":
        state = await say(client, sid, done=True)
    return sid, state


async def _finish(client, sid: str, state: dict[str, Any], staff_headers) -> dict[str, Any]:
    if state["screen"] == "confirm":
        r = await confirm(client, sid, confirm_all(state))
        assert r.status_code == 200, r.text
    return await staff(client, sid, staff_headers)


def _told(state: dict[str, Any]) -> dict[str, Any]:
    return {f["item_id"]: f["value"] for f in state.get("pending_confirmations") or []}


def _rows(summary: dict[str, Any]) -> dict[str, Any]:
    return {i["item_id"]: i for sec in summary["sections"] for i in sec["items"]}


async def _post(client, sid: str, item_id: str, value: Any, text: str, earlier: list[str], ts: str) -> Any:
    body = {"item_id": item_id, "value": value, "text": text, "mode": "typed", "client_ts": ts}
    if earlier:
        body["earlier_text"] = "\n".join(earlier)
    r = await client.post(f"/api/v1/sessions/{sid}/answers", json=body)
    assert r.status_code == 200, r.text
    return r.json()


async def _answer(client, sid: str, item_id: str) -> dict[str, Any]:
    """The last ``answer_recorded`` payload of ``item_id`` in the session's log."""
    svc = client._transport.app.state.services  # type: ignore[attr-defined]
    async with svc.sessionmaker() as db, db.begin():
        rows = (
            await db.execute(
                select(Event)
                .where(Event.session_id == uuid.UUID(sid), Event.type == "answer_recorded")
                .order_by(Event.seq)
            )
        ).scalars()
        found = [r.payload for r in rows if r.payload.get("item_id") == item_id]
    assert found, item_id
    return found[-1]


# ------------------------------------------------------------------ S1

#: P27 (``n2-knee-twist-no-faint``): the story, then "düşmedim" three times at the told-check.
N2 = ["halı sahada dizim burkuldu, şişti"]
DUSMEDIM = ["düşmedim", "düşmedim", "düşmedim"]


async def _dusmedim_then(client, staff_headers, last: str, earlier: list[str]) -> tuple[str, dict[str, Any]]:
    """P27 at the injury told-check: each earlier reply is not read (asked again), then ``last``
    ("bilmiyorum", the driver's loop guard) is posted as the patient's unknown with the unread replies."""
    sid, state = await _story(client, staff_headers, "ortopedi", N2)
    assert _told(state).get("recent_injury") == "yes", _told(state)
    state, before = await replay(client, sid, state, {}, stop="recent_injury", limit=40)
    assert state["question"]["item_id"] == "recent_injury", before
    for text in earlier:
        body = await interpret(client, sid, "recent_injury", text)
        assert body["candidates"] == [], body  # a fall denial never resolves the told sprain (r28)
    body = await interpret(client, sid, "recent_injury", last)
    assert [c.get("code") for c in body["candidates"]] == ["unknown"], body
    return sid, await _post(client, sid, "recent_injury", "unknown", last, earlier, "s1-unknown")


def test_s1_the_told_injury_kept_is_on_signed_in_revision_29():
    assert booth_service.R29_TOLD_INJURY_KEPT is True


async def test_s1_switch_off_the_patients_unknown_after_dusmedim_is_recorded_as_said(
    make_app, staff_headers, inference, monkeypatch
):
    """The switch off (the revision-28 gating, live P27 before revision 29): the unknown is the patient's
    own."""
    monkeypatch.setattr(booth_service, "R29_TOLD_INJURY_KEPT", False)
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _dusmedim_then(client, staff_headers, "bilmiyorum", DUSMEDIM)
        assert (await _answer(client, sid, "recent_injury"))["value"] == "unknown"
        state, asked = await replay(client, sid, state, {}, limit=60)
        assert not set(LIMB_FLAGS) & set(asked), asked


async def test_s1_shipped_the_told_sprain_stays_and_the_limb_red_flags_follow(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _dusmedim_then(client, staff_headers, "bilmiyorum", DUSMEDIM)
        answer = await _answer(client, sid, "recent_injury")
        assert answer["value"] == "yes" and answer["told_kept"] and answer["check"], answer
        replies = {"limb_cold_numb": "yok", "severe_bleeding": "yok", "fall_head_strike": "hayır"}
        state, asked = await replay(client, sid, state, replies, limit=60)
        assert set(LIMB_FLAGS) <= set(asked), asked
        # The kept answer waits in the end check too (``check``): the patient can still correct it.
        assert _told(state).get("recent_injury") == "yes", _told(state)
        summary = await _finish(client, sid, state, staff_headers)
        assert str(_rows(summary)["recent_injury"]["value_tr"]).startswith("Evet"), _rows(summary)


@pytest.mark.parametrize("denial", ["burkmadım", "dizim incinmedi"])
async def test_s1_shipped_an_injury_denied_with_a_signed_verb_is_never_kept(
    make_app, staff_headers, inference, denial
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", N2)
        state, _ = await replay(client, sid, state, {}, stop="recent_injury", limit=40)
        assert (await interpret(client, sid, "recent_injury", "düşmedim"))["candidates"] == []
        state = await _post(
            client, sid, "recent_injury", "unknown", "bilmiyorum", ["düşmedim", denial], "s1-d"
        )
        assert (await _answer(client, sid, "recent_injury"))["value"] == "unknown"


async def test_s1_shipped_an_unknown_without_a_fall_denial_is_the_patients_own(
    make_app, staff_headers, inference
):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "ortopedi", N2)
        state, _ = await replay(client, sid, state, {}, stop="recent_injury", limit=40)
        state = await _post(client, sid, "recent_injury", "unknown", "bilmiyorum", [], "s1-u")
        assert (await _answer(client, sid, "recent_injury"))["value"] == "unknown"


# ------------------------------------------------------------------ S3

NO_ILLNESS = {"chronic_illness": "yok öyle bir hastalığım yok"}


async def test_s3_noroloji_does_not_ask_diabetes_after_no_long_term_illness(
    make_app, staff_headers, inference
):
    """P15 (W1 "3 gündür başım dönüyo"): both stroke red flags "no", then "no long-term illness": the
    diabetes question is not asked again (a pending implied "no", checked at the end)."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "noroloji", ["3 gündür başım dönüyo"])
        state, asked = await replay(client, sid, state, NO_ILLNESS, limit=80)
        assert {"sudden_one_side_weakness", "sudden_speech_difficulty", "chronic_illness"} <= set(asked)
        assert "diabetes" not in asked, asked
        told = {f["item_id"]: f for f in state.get("pending_confirmations") or []}
        assert told["diabetes"]["value"] == "no" and told["diabetes"]["origin"] == "implied", told
        summary = await _finish(client, sid, state, staff_headers)
        assert _rows(summary)["diabetes"]["value_tr"] == "Hayır", _rows(summary)["diabetes"]


async def test_s3_urology_still_asks_the_pain_score_after_a_numeric_severity(
    make_app, staff_headers, inference
):
    """The r28 R1 guard: a number is never copied into a triage input, even with the colic rule settled
    (no nausea): the pain score is asked."""
    async with client_for(make_app(decision_model=True)) as client:
        story = ["dünden beri sağ böğrümde ağrı var, ara ara geliyor"]
        sid, state = await _story(client, staff_headers, "uroloji", story)
        replies = {"uro_nausea": "yok bulantım yok", "severity": "7", "pain_score": "7", **NO_ILLNESS}
        state, asked = await replay(client, sid, state, replies, limit=60)
        assert "severity" in asked and "pain_score" in asked, asked
        assert "pain_score" not in _told(state), _told(state)


# ------------------------------------------------------------------ N12

#: P18 (RB-22 internal, dahiliye): "orta" to every severity question.
INTERNAL = ["son zamanlarda çok halsizim, yorgunum. iki haftadır böyle"]


async def test_n12_a_verbal_severity_to_the_0_10_question_is_read_once(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        state, _ = await replay(client, sid, state, {}, stop="severity", limit=40)
        body = await interpret(client, sid, "severity", "orta")
        assert [c.get("code") for c in body["candidates"]] == ["unknown"], body  # live: unread ×4
        replies = {"severity": "orta", "severity_worst": "hafif"}
        state, asked = await replay(client, sid, state, replies, limit=80)
        assert asked.count("severity") == 1 and asked.count("severity_worst") == 1, asked
        # The word is the told verbal severity: its question is not asked cold.
        assert "severity_verbal" not in asked, asked
        assert _told(state).get("severity_verbal") == "orta", _told(state)
        rows = _rows(await _finish(client, sid, state, staff_headers))
        assert rows["severity"]["status"] == "unknown" and rows["severity"]["residue_tr"] == "orta", rows
        assert rows["severity_verbal"]["value_tr"] == "Orta", rows["severity_verbal"]


async def test_n12_the_receipt_and_the_end_check_show_the_told_word(make_app, staff_headers, inference):
    """The patient said "orta": the receipt under their reply and the end check (the summary they read and
    sign) show the signed option label of the verbal severity ("Orta"), not "Bilmiyorum". Display only: the
    stored answer stays the signed unknown, and staff see it as that with the words kept."""
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        state, _ = await replay(client, sid, state, {}, stop="severity", limit=40)
        body = await interpret(client, sid, "severity", "orta")
        # The receipt ("Not aldım: …") is the candidate's label; its code is still the signed unknown.
        assert [(c.get("code"), c.get("label")) for c in body["candidates"]] == [("unknown", "Orta")], body
        replies = {"severity": "orta", "severity_worst": "hafif"}
        state, _ = await replay(client, sid, state, replies, limit=80)
        assert (await _answer(client, sid, "severity"))["value"] == "unknown"
        assert (await _answer(client, sid, "severity_worst"))["value"] == "unknown"
        assert state["screen"] == "confirm", state["screen"]
        r = await client.get(f"/api/v1/sessions/{sid}/summary")
        assert r.status_code == 200, r.text
        rows = _rows(r.json())
        assert rows["severity"]["status"] == "unknown" and rows["severity"]["value_tr"] == "Orta", rows[
            "severity"
        ]
        assert rows["severity_worst"]["value_tr"] == "Az", rows["severity_worst"]
        staff_rows = _rows(await _finish(client, sid, state, staff_headers))
        assert staff_rows["severity"]["status"] == "unknown", staff_rows["severity"]
        assert staff_rows["severity"]["value_tr"].startswith("Bilmiyorum"), staff_rows["severity"]


async def test_n12_a_plain_unknown_still_reads_bilmiyorum(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        state, _ = await replay(client, sid, state, {"severity": "bilmiyorum"}, limit=80)
        assert state["screen"] == "confirm", state["screen"]
        rows = _rows((await client.get(f"/api/v1/sessions/{sid}/summary")).json())
        assert rows["severity"]["status"] == "unknown" and rows["severity"]["value_tr"] == "Bilmiyorum"


@pytest.mark.parametrize("text", ["5", "orta, 5 diyelim", "beş"])
async def test_n12_a_number_is_still_the_answer(make_app, staff_headers, inference, text):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        state, _ = await replay(client, sid, state, {}, stop="severity", limit=40)
        body = await interpret(client, sid, "severity", text)
        assert "unknown" not in [c.get("code") for c in body["candidates"]], body
        assert 5 in [c.get("value") for c in body["candidates"]], body


@pytest.mark.parametrize("text", ["bilmiyorum", "ağrım yok", "nasıl yani"])
async def test_n12_other_replies_are_not_a_verbal_severity(make_app, staff_headers, inference, text):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", INTERNAL)
        state, _ = await replay(client, sid, state, {}, stop="severity", limit=40)
        r = await client.post(
            f"/api/v1/sessions/{sid}/answers",
            json={
                "item_id": "severity",
                "value": "unknown",
                "text": text,
                "mode": "typed",
                "client_ts": "n12",
            },
        )
        assert r.status_code == 200, r.text
        assert "severity_verbal" not in _told(r.json()), _told(r.json())


# ------------------------------------------------------------------ R4, contact details

PHONE = "0500 000 00 00"
MAIL = "hasta.ornek@example.com"
TC_LIKE = "10000000146"
CONTACT = f"karnım ağrıyor. bana {PHONE} numarasından ulaşabilirsiniz, mail {MAIL}, tc {TC_LIKE}"
SECRETS = (PHONE, PHONE.replace(" ", ""), MAIL, TC_LIKE)


async def _vault_texts(client, sid: str) -> list[str]:
    svc = client._transport.app.state.services  # type: ignore[attr-defined]
    async with svc.sessionmaker() as db, db.begin():
        rows = (
            await db.execute(select(VaultRecord).where(VaultRecord.session_id == uuid.UUID(sid)))
        ).scalars()
        return [str(await svc.vault.get(db, r.id)) for r in rows]


async def test_r4_contact_details_are_masked_before_anything_is_stored(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", [CONTACT])
        told = _told(state)
        # Sim review r30 (T3): the masked contact and the request to use it are no complaint; the story
        # keeps the masked token (vault, below).
        assert str(told.get("chief_complaint")).startswith("karnım ağrıyor"), told
        assert "[KİMLİK]" not in str(told.get("chief_complaint")), told
        # A reply says one more: a free-text answer, its quote and note.
        q = state["question"]
        await interpret(client, sid, q["item_id"], f"bilmiyorum, beni {PHONE} arayın")
        state, _ = await replay(client, sid, state, {}, limit=80)
        summary = await _finish(client, sid, state, staff_headers)
        texts = await _vault_texts(client, sid)
        dump = str(summary) + " ".join(texts)
        assert texts and not [s for s in SECRETS if s in dump], [s for s in SECRETS if s in dump]
        assert "[KİMLİK]" in dump
        assert "karnım ağrıyor" in dump  # clinical words kept


async def test_r4_a_free_text_answer_is_stored_masked(make_app, staff_headers, inference):
    async with client_for(make_app(decision_model=True)) as client:
        sid, state = await _story(client, staff_headers, "dahiliye", ["karnım ağrıyor"])
        replies = {"current_medicines": "evet"}
        state, asked = await replay(client, sid, state, replies, stop="medicine_list", limit=60)
        q = state["question"]
        assert q is not None and q["kind"] == "free_text", asked
        said = f"coraspin, {MAIL} adresine yazabilirsiniz"
        await _post(client, sid, q["item_id"], said, said, [f"tel {PHONE}"], "r4-free")
        texts = await _vault_texts(client, sid)
        assert not [s for s in SECRETS if s in " ".join(texts)]
        assert any("[KİMLİK] adresine yazabilirsiniz" in t for t in texts), texts


@pytest.mark.parametrize(
    ("said", "kept"),
    [
        (f"bana {PHONE} numarasından ulaşın", "bana [KİMLİK] numarasından ulaşın"),
        ("telefonum +90 532 412 33 21", "telefonum [KİMLİK]"),
        (f"mailim {MAIL} olur", "mailim [KİMLİK] olur"),
        (f"tc {TC_LIKE}", "tc [KİMLİK]"),
        ("tc 1 0 0 0 0 0 0 0 1 4 6", "tc [KİMLİK]"),
    ],
)
def test_r4_the_canary_contacts_are_masked_and_the_token_kept(said: str, kept: str) -> None:
    from onvizit_api import traces
    from onvizit_api.anonymise import mask_contacts

    assert mask_contacts(said) == kept
    assert "[KİMLİK]" in traces.deidentify(said)
    assert not [s for s in (*SECRETS, "532 412 33 21") if s in traces.deidentify(said)]


@pytest.mark.parametrize(
    "said",
    ["2 gündür 38.5 ateş", "tansiyonum 140/90", "300000 ünite", "05.03.2021'den beri", "günde 2 kez 500 mg"],
)
def test_r4_clinical_numbers_are_kept(said: str) -> None:
    from onvizit_api.anonymise import mask_contacts

    assert mask_contacts(said) == said
