"""C-MED re-ask ruling, flow 2 (the pod): every retold path's owner-approved staff line on the row the admin
panel's Records show, in ``_onvizit.staff_lines`` and in the told-denied «Dikkat» block of the card
(``row.html``), word for word; ``history`` stays data only (no line).

* Driven through the pod's API (noroloji, «Hayır» to the allergies with "kitap okuyordum, konuşamıyorum", the
  speech flag asked again): the patient leaves at the re-ask (``left``), the session goes quiet (the idle
  sweep, ``timeout``, «hasta ayrıldı» by owner ruling), the patient finishes early (``finished_early``).
* Every reason the engine gives, through the pod's own row writer: a real visit whose retold entry carries
  that status and reason (``staff_view.retold_entries`` set to it), the row and the card read back.
"""

from __future__ import annotations

import datetime as dt
import html
import json
from typing import Any

import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import staff_view
from onvizit_api.canonical import utcnow
from tests.pod import Pod, PodInference, case
from tests.test_previsit_partial import save_incomplete

pytestmark = pytest.mark.integration

SPEECH = "sudden_speech_difficulty"
WORDS = "Hayır. kitap okuyordum, konuşamıyorum"  # neutral filler (C-MED ruling R1, lexicon proposal)
HEAD = "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı: «{sözler}». "
#: The owner-approved wording (C-MED gate, 2026-12-27), written out here so a change to the constants fails.
UNANSWERED = {
    "finished_early": "hasta erken bitirdi",
    "left": "hasta ayrıldı",
    "timeout": "hasta ayrıldı",
    "card_rejected": "soru reddedildi",
    "safety_only": "hasta yanıtlamak istemedi",
    "end_check": "son kontrol başladı",
    "red": "bu sırada durum KIRMIZI oldu",
    "not_answered": "yanıt kaydedilemedi",
}
NOT_REASKED = {
    "red": "durum zaten KIRMIZI idi",
    "end_check": "son kontrol başlamıştı",
    "not_question_phase": "soru aşaması bitmişti",
    "not_own_answer": "«Hayır» yanıtı hastadan gelmedi",
    "on_screen": "soru o anda ekrandaydı",
    "waiting": "aynı bilgi zaten onay bekliyordu",
}


def expected(words: str, status: str, reason: str | None, answer: str | None = None) -> str:
    head = HEAD.replace("{sözler}", words)
    if status == "answered":
        return f"{head}Yeniden soruldu; yanıt: {answer}."
    if status == "unanswered" and reason == "answered_otherwise":
        # Gate ruling: the answer the item got (the patient's own), else the catch-all; no new wording.
        return f"{head}Yeniden soruldu; yanıt: {answer or 'yanıt alınamadı (yanıt kaydedilemedi)'}."
    if status == "unanswered":
        return f"{head}Yeniden soruldu; yanıt: yanıt alınamadı ({UNANSWERED[str(reason)]})."
    return f"{head}Yeniden sorulmadı ({NOT_REASKED[str(reason)]})."


def on_row(row: Any) -> tuple[dict[str, Any], list[str]]:
    """The row's retold entry and its retold staff lines' texts."""
    found = json.loads(row["content_json"])["_onvizit"]
    (entry,) = found["retold"]
    lines = [
        x["text_tr"] for x in found.get("staff_lines") or [] if str(x.get("rule_id")).startswith("retold_")
    ]
    return entry, lines


def in_dikkat(row: Any, text: str) -> bool:
    """The line is in the card's told-denied «Dikkat» block (fix B), not only in the JSON."""
    page = str(row["html"])
    start = page.find('<section class="att" data-block="told_denied"><h2>Dikkat</h2>')
    return start >= 0 and html.escape(text, quote=False) in page[start : page.index("</section>", start)]


async def at_re_ask(pod: Pod, tc: str) -> tuple[str, dict[str, Any]]:
    """noroloji up to the allergies, answered «Hayır» with the words: the speech flag asked again."""
    sid, state = await pod.begin(tc)
    state = await pod.narrate(sid, "Başım dönüyor.")
    state = await pod.drive(sid, state, until="allergies")
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": "allergies", "value": "no", "text": WORDS, "mode": "typed", "client_ts": "w1"},
    )
    assert r.status_code == 200, r.text
    state = r.json()
    assert state["screen"] == "question" and state["question"]["item_id"] == SPEECH, state.get("question")
    return sid, state


def _pod(pod_factory: Any, seed: int) -> tuple[Pod, Any]:
    one = case(IdentityGenerator(seed=seed), "noroloji", age=52, sex="M")
    return pod_factory(one, inference=PodInference(rank_status=503, rank_plan_status=503)), one


async def test_leaving_at_the_re_ask_writes_the_left_line(pod_factory) -> None:
    pod, one = _pod(pod_factory, 27201)
    await save_incomplete(pod)
    sid, _ = await at_re_ask(pod, one.person.tc)
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["item_id"], entry["status"], entry["reason"]) == (SPEECH, "unanswered", "left")
    assert lines == [expected(entry["words"], "unanswered", "left")]
    assert "konuşamıyorum" in entry["words"] and in_dikkat(row, lines[0])


async def test_a_session_gone_quiet_at_the_re_ask_writes_the_left_line(pod_factory) -> None:
    pod, one = _pod(pod_factory, 27202)
    await save_incomplete(pod)
    await at_re_ask(pod, one.person.tc)
    later = utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)
    assert await pod.services.previsit.sweep_idle(now=later) == 1
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["status"], entry["reason"]) == ("unanswered", "timeout")
    assert lines == [expected(entry["words"], "unanswered", "timeout")]
    assert lines[0].endswith("yanıt alınamadı (hasta ayrıldı).") and in_dikkat(row, lines[0])


async def test_finishing_early_at_the_re_ask_writes_the_finished_early_line(pod_factory) -> None:
    pod, one = _pod(pod_factory, 27203)
    await save_incomplete(pod)
    sid, _ = await at_re_ask(pod, one.person.tc)
    r = await pod.client.post(f"/api/v1/sessions/{sid}/finish-early", json={"reason": "tired"})
    assert r.status_code == 200, r.text
    state = await pod.drive(sid, r.json())
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["status"], entry["reason"]) == ("unanswered", "finished_early")
    assert lines == [expected(entry["words"], "unanswered", "finished_early")] and in_dikkat(row, lines[0])


CASES = (
    [("answered", None, "Evet")]
    + [("unanswered", r, None) for r in sorted(UNANSWERED)]
    + [("not_reasked", r, None) for r in sorted(NOT_REASKED)]
    + [("unanswered", "answered_otherwise", a) for a in ("Hayır", "Evet", None)]
)


@pytest.mark.parametrize(("status", "reason", "answer"), CASES)
async def test_every_reason_reaches_the_row_and_the_card(
    pod_factory, monkeypatch: pytest.MonkeyPatch, status: str, reason: str | None, answer: str | None
) -> None:
    pod, one = _pod(pod_factory, 27210 + CASES.index((status, reason, answer)))
    real = staff_view.retold_entries

    async def as_reason(svc: Any, db: Any, loaded: Any) -> list[dict[str, Any]]:
        out = await real(svc, db, loaded)
        return [{**e, "status": status, "reason": reason, "answer_tr": answer} for e in out]

    monkeypatch.setattr(staff_view, "retold_entries", as_reason)
    sid, state = await at_re_ask(pod, one.person.tc)
    state = await pod.drive(sid, state)
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["status"], entry["reason"]) == (status, reason)
    assert lines == [expected(entry["words"], status, reason, answer)]
    assert in_dikkat(row, lines[0])


async def test_history_words_have_no_line(pod_factory, monkeypatch: pytest.MonkeyPatch) -> None:
    pod, one = _pod(pod_factory, 27240)
    real = staff_view.retold_entries

    async def as_history(svc: Any, db: Any, loaded: Any) -> list[dict[str, Any]]:
        return [{**e, "status": "not_reasked", "reason": "history"} for e in await real(svc, db, loaded)]

    monkeypatch.setattr(staff_view, "retold_entries", as_history)
    sid, state = await at_re_ask(pod, one.person.tc)
    await pod.drive(sid, state)
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["status"], entry["reason"]) == ("not_reasked", "history")
    assert "konuşamıyorum" in entry["words"] and lines == []  # the words in the row's data, no staff line


async def _decide_told_card(pod_factory: Any, seed: int, decision: dict[str, Any]) -> tuple[Any, dict, list]:
    """At the re-ask, the told card of the speech flag decided on the confirmations endpoint instead of
    answering the question; the visit then runs to its end."""
    pod, one = _pod(pod_factory, seed)
    sid, state = await at_re_ask(pod, one.person.tc)
    told = state["question"]["told"]
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/confirmations",
        json={"decisions": [{"fact_id": told["fact_id"], **decision}]},
    )
    assert r.status_code == 200, r.text
    state = await pod.drive(sid, r.json())
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    return row, entry, lines


async def test_a_confirmed_told_card_at_the_re_ask_gives_evet_and_red(pod_factory) -> None:
    """Gate ruling (answered_otherwise): the patient confirmed the told card rather than answering the
    re-ask: the re-asked line with «Evet», and the row is red (today's RED path)."""
    row, entry, lines = await _decide_told_card(pod_factory, 27250, {"decision": "confirm"})
    assert (entry["status"], entry["reason"], entry["answer"]) == ("unanswered", "answered_otherwise", "Evet")
    assert lines == [expected(entry["words"], "unanswered", "answered_otherwise", "Evet")]
    assert in_dikkat(row, lines[0]) and row["red"] is True


@pytest.mark.parametrize(
    ("seed", "said", "label", "red"), [(27270, "Hayır", "Hayır", False), (27271, "Evet", "Evet", True)]
)
async def test_the_patients_own_edit_of_the_told_card_at_the_re_ask_is_their_answer(
    pod_factory, seed: int, said: str, label: str, red: bool
) -> None:
    """Owner ruling: the patient editing the told card on the confirm screen (``narrative_edit``, from the
    booth's confirmations endpoint) is their own answer: the re-asked line with it; «Evet» → the RED path."""
    row, entry, lines = await _decide_told_card(
        pod_factory, seed, {"decision": "edit", "value": {"text": said}}
    )
    assert (entry["status"], entry["reason"], entry["answer"]) == ("unanswered", "answered_otherwise", label)
    assert lines == [expected(entry["words"], "unanswered", "answered_otherwise", label)]
    assert in_dikkat(row, lines[0]) and row["red"] is red


async def test_an_unknown_stop_reason_still_writes_the_row_with_the_catch_all(
    pod_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier pass 3: a row write never fails on a retold line. A stop whose reason has no approved
    words (here the idle sweep's, mapped to an unknown one) writes the row with the approved catch-all."""
    monkeypatch.setattr(staff_view, "_STOP_REASON", {"abandoned": "left", "timeout": "power_cut"})
    pod, one = _pod(pod_factory, 27260)
    await save_incomplete(pod)
    await at_re_ask(pod, one.person.tc)
    later = utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)
    assert await pod.services.previsit.sweep_idle(now=later) == 1
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["status"], entry["reason"]) == ("unanswered", "power_cut")
    assert lines == [
        HEAD.replace("{sözler}", entry["words"])
        + "Yeniden soruldu; yanıt: yanıt alınamadı (yanıt kaydedilemedi)."
    ]
    assert in_dikkat(row, lines[0])


async def test_words_unreadable_at_the_write_then_the_words_line_once_readable(
    pod_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Owner ruling: the reply's stored text cannot be read back at the write (the vault read of that reply
    fails): the row is still written, ``words`` null, with the owner-approved words-unreadable line on the
    row and in the «Dikkat» block. The next write with the vault readable (here a background write of the
    finished visit, as the late ICD or model note make) has the normal line with the words."""
    import uuid

    from onvizit_api import eventstore
    from onvizit_api.booth_service import BoothService
    from onvizit_api.vault import parse_text_ref

    pod, one = _pod(pod_factory, 27261)
    sid, state = await at_re_ask(pod, one.person.tc)
    async with pod.services.sessionmaker() as db:
        log = await eventstore.load(db, uuid.UUID(sid))
    (said,) = [
        f["source_text_ref"]
        for e in log
        if e.type == "facts_extracted"
        for f in e.payload.get("facts") or []
        if f.get("retold")
    ]
    lost = parse_text_ref(said)
    vault = pod.services.vault
    real_get = vault.get

    async def get(db: Any, ref: Any) -> Any:
        if ref == lost:
            raise RuntimeError("vault read failed")
        return await real_get(db, ref)

    monkeypatch.setattr(vault, "get", get)
    state = await pod.drive(sid, state)
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert entry["item_id"] == SPEECH and entry["words"] is None and entry["status"] == "answered"
    unreadable = (
        "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı; sözleri şu anda "
        f"kayıttan okunamıyor. Yeniden soruldu; yanıt: {entry['answer']}."
    )
    assert lines == [unreadable] and in_dikkat(row, unreadable)
    before = len(await pod.revisions(one.person.tc))

    monkeypatch.setattr(vault, "get", real_get)  # the vault reads again
    flow, svc = pod.services.previsit, BoothService(pod.services)
    async with pod.services.sessionmaker() as db, db.begin():
        assert await flow.checkpoint(svc, db, await svc.load(db, uuid.UUID(sid))) is True
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert entry["words"] and lines == [expected(entry["words"], "answered", None, entry["answer"])]
    assert in_dikkat(row, lines[0]) and not in_dikkat(row, unreadable)
    assert len(await pod.revisions(one.person.tc)) == before + 1


async def test_a_corrected_no_is_re_asked_with_the_approved_line(pod_factory) -> None:
    """Gate ruling on 8dc34bb33: a «Hayır» set by the patient's own correction in the question phase
    (``summary_edited``, source ``edit``) is their own: their words take it back, the flag is asked again
    with its signed told text, and «Evet» gives the approved re-asked line on the row (red)."""
    pod, one = _pod(pod_factory, 27272)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Başım dönüyor.")
    state = await pod.drive(sid, state, until="allergies")
    r = await pod.client.put(
        f"/api/v1/sessions/{sid}/answers/{SPEECH}", json={"value": "no", "mode": "typed", "client_ts": "fix1"}
    )
    assert r.status_code == 200, r.text
    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={"item_id": "allergies", "value": "no", "text": WORDS, "mode": "typed", "client_ts": "w1"},
    )
    assert r.status_code == 200, r.text
    state = r.json()
    q = state["question"]
    assert state["screen"] == "question" and q["item_id"] == SPEECH and q["told"]["value"] == "yes", q
    state = await pod.answer(sid, SPEECH, "yes", 900)
    state = await pod.drive(sid, state)
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["status"], entry["answer"]) == ("answered", "Evet")
    assert lines == [expected(entry["words"], "answered", None, "Evet")]
    assert in_dikkat(row, lines[0]) and row["red"] is True


def _dikkat(row: Any) -> str:
    """The card's told-denied «Dikkat» block, as written."""
    page = str(row["html"])
    start = page.find('<section class="att" data-block="told_denied"><h2>Dikkat</h2>')
    return page[start : page.index("</section>", start)] if start >= 0 else ""


async def _break_reply_reads(pod: Pod, sid: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """From now on the vault read of the retold reply's stored text fails (a transient outage)."""
    import uuid

    from onvizit_api import eventstore
    from onvizit_api.vault import parse_text_ref

    async with pod.services.sessionmaker() as db:
        log = await eventstore.load(db, uuid.UUID(sid))
    (said,) = [
        f["source_text_ref"]
        for e in log
        if e.type == "facts_extracted"
        for f in e.payload.get("facts") or []
        if f.get("retold")
    ]
    lost = parse_text_ref(said)
    vault = pod.services.vault
    real_get = vault.get

    async def get(db: Any, ref: Any) -> Any:
        if ref == lost:
            raise RuntimeError("vault read failed")
        return await real_get(db, ref)

    monkeypatch.setattr(vault, "get", get)


async def test_words_already_on_the_row_survive_a_read_failure_on_the_stop_write(
    pod_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier pass 4 (gate ruling): the row already holds the words (an earlier stop write, the idle
    sweep); the vault read fails on the last write (the close's stop write): the final row keeps the words
    and the normal line, and the «Dikkat» block is unchanged."""
    pod, one = _pod(pod_factory, 27275)
    await save_incomplete(pod)
    sid, state = await at_re_ask(pod, one.person.tc)
    state = await pod.answer(sid, SPEECH, "no", 901)  # the re-ask answered: «Hayır» again
    later = utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)
    assert await pod.services.previsit.sweep_idle(now=later) == 1
    first = await pod.row(one.person.tc)
    entry, lines = on_row(first)
    assert (
        entry["words"]
        and entry["status"] == "answered"
        and lines == [expected(entry["words"], "answered", None, "Hayır")]
    )
    revisions = len(await pod.revisions(one.person.tc))
    q = state["question"]
    from tests.pod import safe_value

    await pod.answer(sid, q["item_id"], safe_value(q), 902)  # answered since: the close writes again
    await _break_reply_reads(pod, sid, monkeypatch)
    assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
    row = await pod.row(one.person.tc)
    assert len(await pod.revisions(one.person.tc)) == revisions + 1  # the stop write did happen
    again, kept = on_row(row)
    assert again["words"] == entry["words"] and kept == lines
    assert _dikkat(row) == _dikkat(first) and in_dikkat(row, lines[0])


async def test_no_earlier_words_and_a_read_failure_on_the_stop_write_gives_the_unreadable_line(
    pod_factory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Verifier pass 4: with no earlier revision holding the words, a read failure on the stop write gives
    the owner-approved words-unreadable line, as before."""
    pod, one = _pod(pod_factory, 27276)
    await save_incomplete(pod)
    sid, _ = await at_re_ask(pod, one.person.tc)
    await _break_reply_reads(pod, sid, monkeypatch)
    later = utcnow() + dt.timedelta(minutes=pod.services.settings.idle_minutes + 1)
    assert await pod.services.previsit.sweep_idle(now=later) == 1
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert entry["words"] is None and (entry["status"], entry["reason"]) == ("unanswered", "timeout")
    assert lines == [
        "Hasta önce «Hayır» dediği alarm belirtisini sonradan kendi sözleriyle anlattı; sözleri şu anda "
        "kayıttan okunamıyor. Yeniden soruldu; yanıt: yanıt alınamadı (hasta ayrıldı)."
    ]
    assert in_dikkat(row, lines[0])


async def test_a_story_screen_edit_no_then_words_after_the_end_check_gives_the_not_reasked_line(
    pod_factory,
) -> None:
    """Gate ruling: a «Hayır» set by an edit after the questions (``summary_edited``, source ``edit``, the
    flow-2 story screen's correction), then words describing it in a reply after the end check began (an
    allergy list the corrected allergies opened): the words are kept, nothing is asked again
    (``not_reasked`` / ``end_check``), with the approved line «… Yeniden sorulmadı (son kontrol başlamıştı).»
    on the row and in «Dikkat»."""
    pod, one = _pod(pod_factory, 27277)
    sid, state = await pod.begin(one.person.tc)
    state = await pod.narrate(sid, "Başım dönüyor.")
    state = await pod.drive(sid, state)
    assert state["screen"] == "story", state["screen"]
    for item, value, ts in ((SPEECH, "no", "e1"), ("allergies", "yes", "e2")):
        r = await pod.client.put(
            f"/api/v1/sessions/{sid}/answers/{item}", json={"value": value, "mode": "typed", "client_ts": ts}
        )
        assert r.status_code == 200, r.text
        state = r.json()
    q = state["question"]
    assert state["screen"] == "question" and q["item_id"] == "allergy_list", (state["screen"], q)
    from tests.pod import safe_value

    r = await pod.client.post(
        f"/api/v1/sessions/{sid}/answers",
        json={
            "item_id": q["item_id"],
            "value": safe_value(q),
            "text": WORDS,
            "mode": "typed",
            "client_ts": "w9",
        },
    )
    assert r.status_code == 200, r.text
    state = await pod.drive(sid, r.json())
    assert state["screen"] == "story", state["screen"]
    row = await pod.row(one.person.tc)
    entry, lines = on_row(row)
    assert (entry["item_id"], entry["status"], entry["reason"]) == (SPEECH, "not_reasked", "end_check")
    assert lines == [expected(entry["words"], "not_reasked", "end_check")]
    assert lines[0].endswith("Yeniden sorulmadı (son kontrol başlamıştı).") and in_dikkat(row, lines[0])
