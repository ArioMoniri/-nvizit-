# ruff: noqa: E501  (the signed texts stay on one line each, word for word)
"""C-FLOW v1.0.1 proxy handover (owner "Sign as drafted", relayed by C-MED, 2026-12-29).

* (b) In a relative's visit the patient-only questions (``self_harm_thoughts``, ``harm_to_others``) come
  behind the ``handover`` screen, only there; accepted, the patient is asked the signed ``text_tr`` and the
  answers are ``by`` ``patient_direct``; the relative-facing payloads never show them, staff views do; the
  patient's «Evet» is RED as always; declined, the items stay unanswered (never RED) with the staff line.
* (c) A relative's «Bilmiyorum» to every first-tier red flag stays non-red and gives the staff line, beside
  the signed ``y_red_flag_unknown`` note where a rule names the item.
* Both lines are in the pod page's «Dikkat» (``previsit_html``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, handover, previsit, previsit_html
from onvizit_protocols.triage import evaluate_predicate

REPO_PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)

HANDOVER_TR = "Sıradaki soruyu hastanın kendisine sormamız gerekiyor. Lütfen cihazı hastaya verin ve mümkünse o yanıtlarken biraz uzaklaşın."
ACCEPT_TR = "Hasta şimdi yanıtlayacak"
DECLINE_TR = "Hasta şu anda yanıt veremiyor"
RETURN_TR = "Teşekkür ederiz. Lütfen cihazı yakınınıza geri verin."
UNASKED_TR = "{label}: Yakını yanıtladığı için bu soru hastaya cihazda sorulamadı. Lütfen hastaya yüz yüze, yalnızken sorun."
UNKNOWN_TR = "{label}: Yakını bilmediğini söyledi. Lütfen hastaya yüz yüze sorun."

PATIENT_ONLY = {"self_harm_thoughts", "harm_to_others"}
#: The packs whose items hold a patient-only question.
WITH_PRIVATE = sorted(
    d.code for d in REG.departments() if PATIENT_ONLY & set(REG.pack(d.code).items) and d.code != "pediatri"
)


def _start(dept: str, informant: str) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", informant=informant)
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    return log


def _safe(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][-1]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") or 1
    return "yok"


def _walk(
    dept: str, informant: str, choice: str = "accept", values: dict[str, Any] | None = None
) -> tuple[Log, list[tuple[str, Any]]]:
    """Answers every question safely (``values`` override) and takes ``choice`` at a handover; returns
    the log and the screens seen: ``("question", item_id)``, ``("handover", view)``, ``("return", view)``."""
    log, seen = _start(dept, informant), []
    for _ in range(120):
        state = ENGINE.replay(log.events)
        if state.screen == "handover":
            seen.append(("handover", state.handover))
            event = "handover_accepted" if choice == "accept" else "handover_declined"
            log.add(event, item_ids=state.handover["item_ids"])
            continue
        if state.screen == "handover_return":
            seen.append(("return", state.handover))
            log.add("handover_returned")
            continue
        if state.screen != "question":
            break
        q = state.question
        seen.append(("question", q["item_id"]))
        log.answer(q["item_id"], (values or {}).get(q["item_id"], _safe(q)))
    return log, seen


def _questions(seen: list[tuple[str, Any]]) -> list[str]:
    return [x for kind, x in seen if kind == "question"]


@pytest.mark.parametrize("dept", WITH_PRIVATE)
def test_a_relatives_visit_hands_the_patient_only_questions_to_the_patient(dept: str) -> None:
    log, seen = _walk(dept, "proxy")
    screens = [kind for kind, _ in seen]
    assert screens.count("handover") == 1 and screens.count("return") == 1, (dept, screens)
    at = screens.index("handover")
    view = seen[at][1]
    due = [i for i in REG.pack(dept).item_order if i in PATIENT_ONLY and i in view["item_ids"]]
    assert view["item_ids"] == due and set(due) <= PATIENT_ONLY, view
    assert (view["text_tr"], view["accept_tr"], view["decline_tr"]) == (HANDOVER_TR, ACCEPT_TR, DECLINE_TR)
    # Back to back right after the handover, then the return screen.
    assert [x for _, x in seen[at + 1 : at + 1 + len(due)]] == due
    assert seen[at + 1 + len(due)] == ("return", {**seen[at + 1 + len(due)][1], "text_tr": RETURN_TR})
    # Never before the handover, never after it.
    rest = _questions(seen[:at]) + _questions(seen[at + 1 + len(due) :])
    assert not PATIENT_ONLY & set(rest)
    state = ENGINE.replay(log.events)
    pack = REG.pack(dept)
    for item_id in due:
        assert state.answers[item_id]["by"] == handover.PATIENT_DIRECT
        # The signed first-person text, never a relative's wording (there is none).
        assert (
            ENGINE.question_for(log.events[: _presented(log, item_id)], item_id)["text_tr"]
            == pack.items[item_id].text_tr
        )
    assert state.handover["state"] == "returned" and state.handover["unasked"] == []


def _presented(log: Log, item_id: str) -> int:
    return next(
        n for n, e in enumerate(log.events) if e["type"] == "question_presented" and e["item_id"] == item_id
    )


@pytest.mark.parametrize("dept", ["genel", "psikiyatri", "dahiliye", "kardiyoloji"])
def test_a_patients_visit_never_shows_a_handover(dept: str) -> None:
    log, seen = _walk(dept, "patient")
    assert not [kind for kind, _ in seen if kind != "question"], seen
    state = ENGINE.replay(log.events)
    assert state.handover is None and "handover" not in state.model_dump()
    for item_id in PATIENT_ONLY & set(state.answers):
        assert state.answers[item_id].get("by") != handover.PATIENT_DIRECT


@pytest.mark.parametrize("dept", ["genel", "psikiyatri"])
def test_the_relative_never_sees_the_patients_answers_staff_do(dept: str) -> None:
    log, _ = _walk(dept, "proxy", values={"harm_to_others": "no", "self_harm_thoughts": "no"})
    state = ENGINE.replay(log.events)
    assert PATIENT_ONLY & set(state.answers)
    relative = [
        ENGINE.patient_summary(state),
        ENGINE.collected(state),
        state.panel_upcoming,
        state.pending_confirmations,
        state.model_dump().get("panel_snapshot"),
    ]
    for payload in relative:
        assert not any(i in str(payload) for i in PATIENT_ONLY), payload
    for item_id in PATIENT_ONLY & set(state.answers):
        label = REG.pack(dept).items[item_id].label_tr
        assert label not in str(ENGINE.patient_summary(state))
        assert item_id in str(ENGINE.staff_summary(state))


def test_the_patients_yes_on_the_device_is_red_as_always() -> None:
    log, seen = _walk("genel", "proxy", values={"self_harm_thoughts": "yes"})
    state = ENGINE.replay(log.events)
    assert state.triage["level"] == "RED"
    assert state.answers["self_harm_thoughts"] == {
        **state.answers["self_harm_thoughts"],
        "value": "yes",
        "by": "patient_direct",
    }
    assert "r_self_harm_thoughts" in str(state.triage)


@pytest.mark.parametrize("dept", WITH_PRIVATE)
def test_declined_the_items_stay_unanswered_never_red_and_staff_read_the_line(dept: str) -> None:
    log, seen = _walk(dept, "proxy", choice="decline")
    screens = [kind for kind, _ in seen]
    assert screens.count("handover") == 1 and "return" not in screens
    due = seen[screens.index("handover")][1]["item_ids"]
    state = ENGINE.replay(log.events)
    assert state.triage["level"] != "RED"
    assert not set(due) & set(state.answers) and set(due) <= set(state.skipped)
    assert not PATIENT_ONLY & set(_questions(seen))
    assert state.handover["state"] == "declined" and state.handover["unasked"] == due
    pack = REG.pack(dept)
    lines = handover.unasked_lines(pack, state.handover["unasked"])
    assert lines == [
        {
            "rule_id": f"proxy_unasked_{i}",
            "item_ids": [i],
            "text_tr": UNASKED_TR.format(label=pack.items[i].label_tr),
        }
        for i in due
    ]


def test_a_handover_event_out_of_turn_is_refused() -> None:
    # Not the items the screen carries; a patient's visit; a return before any handover.
    log = _start("genel", "proxy")
    log.add("handover_accepted", item_ids=["harm_to_others"])
    log.add("handover_returned")
    state = ENGINE.replay(log.events)
    assert [r["reason"] for r in state.rejected_events[-2:]] == ["handover_not_due", "handover_not_open"]
    assert state.screen == "handover" and state.handover["state"] is None
    patient = _start("genel", "patient")
    patient.add("handover_declined", item_ids=["self_harm_thoughts"])
    st = ENGINE.replay(patient.events)
    assert st.rejected_events[-1]["reason"] == "handover_not_due" and st.handover is None


# --------------------------------------------------------------------------- (c) «Bilmiyorum»

ADULT = [d.code for d in REG.departments() if d.code != "pediatri"]
UNKNOWN_CASES = [
    (d, i)
    for d in ADULT
    for i in REG.pack(d).item_order
    if REG.pack(d).items[i].tier == "T0" and REG.pack(d).items[i].red_flag and i not in PATIENT_ONLY
]


def _named_by_unknown_rule(pack: Any, item_id: str) -> bool:
    """A signed «Yanıtlanmadı: {yanitlar}» rule (``y_red_flag_unknown`` and its kin) names the item's
    «Bilmiyorum»."""
    return any(
        r.staff_note_tr
        and previsit.ANSWERS_SLOT_TR in r.staff_note_tr
        and evaluate_predicate(r.when, {item_id: "unknown"})
        for r in pack.yellow_rules
    )


#: Red flags no signed «Yanıtlanmadı» rule names (the gap pinned below), by department.
UNNAMED = [(d, i) for d, i in UNKNOWN_CASES if not _named_by_unknown_rule(REG.pack(d), i)]


@pytest.mark.parametrize(("dept", "item_id"), UNKNOWN_CASES)
def test_a_relatives_unknown_on_a_red_flag_is_not_red_and_staff_read_the_line(
    dept: str, item_id: str
) -> None:
    log = _start(dept, "proxy")
    log.answer(item_id, "unknown")
    state = ENGINE.replay(log.events)
    assert state.answers[item_id]["value"] == "unknown"
    assert state.triage["level"] != "RED"
    pack = REG.pack(dept)
    lines = handover.unknown_lines(pack, state.answers, state.informant)
    assert lines == [
        {
            "rule_id": f"proxy_unknown_{item_id}",
            "item_ids": [item_id],
            "text_tr": UNKNOWN_TR.format(label=pack.items[item_id].label_tr),
        }
    ]
    # The pair stands together: the signed "Yanıtlanmadı: <label> (bilinmiyor)" note where a rule names it.
    values = {k: v["value"] for k, v in state.answers.items()}
    unanswered = [x for x in previsit.unanswered_lines(pack, values, [item_id]) if item_id in x["item_ids"]]
    if (dept, item_id) in UNNAMED:
        assert not unanswered  # the known gap, pinned below
    else:
        assert unanswered and f"{pack.items[item_id].label_tr} (bilinmiyor)" in unanswered[0]["text_tr"]
    # The patient's own «Bilmiyorum» (a patient visit) gives no proxy line.
    patient = _start(dept, "patient")
    patient.answer(item_id, "unknown")
    st = ENGINE.replay(patient.events)
    assert handover.unknown_lines(pack, st.answers, st.informant) == []


def test_known_gap_red_flags_no_unknown_rule_names_have_no_yanitlanmadi_note() -> None:
    """GAP PIN (reported to C-FLOW): a red flag no signed «Yanıtlanmadı: {yanitlar}» rule names gets no
    such note for a «Bilmiyorum» (``previsit.unanswered_lines`` falls back to the signed note only for an
    open red flag with no value): the relative's «Bilmiyorum» there writes the proxy line alone. Today:
    ``coughing_blood`` and ``severe_bleeding`` where a pack carries them unnamed (genel has no such rule)."""
    assert {i for _, i in UNNAMED} == {"coughing_blood", "severe_bleeding"}, sorted(set(UNNAMED))
    assert len(UNNAMED) == 48
    for dept, item_id in UNNAMED:
        assert handover.unknown_lines(REG.pack(dept), {item_id: {"value": "unknown"}}, "proxy")


def test_the_pair_of_unanswered_lines_stands_together_on_the_pod_and_in_dikkat() -> None:
    """Declined: the signed «Yanıtlanmadı» note of the open red flag (decision 145) and the unasked line;
    a relative's «Bilmiyorum»: the ``y_red_flag_unknown`` note and the unknown line. The pod's «Dikkat»
    shows the two proxy lines beside the told-denied ones."""
    pack = REG.pack("genel")
    label = pack.items["self_harm_thoughts"].label_tr
    unasked = handover.unasked_lines(pack, ["self_harm_thoughts"])
    open_note = previsit.unanswered_lines(pack, {}, ["self_harm_thoughts"])
    assert any(
        "self_harm_thoughts" in x["item_ids"] and f"{label} (bilinmiyor)" in x["text_tr"] for x in open_note
    )
    dah, unknown_item = REG.pack("dahiliye"), "blood_vomit_stool"
    assert _named_by_unknown_rule(dah, unknown_item)
    unknown = handover.unknown_lines(dah, {unknown_item: {"value": "unknown", "by": None}}, "proxy")
    note = previsit.unanswered_lines(dah, {unknown_item: "unknown"})
    assert note and unknown
    staff_lines = [*open_note, *note, *unasked, *unknown]
    html = previsit_html._attention({"staff_lines": staff_lines})
    assert "Dikkat" in html
    assert UNASKED_TR.format(label=label) in html
    assert UNKNOWN_TR.format(label=dah.items[unknown_item].label_tr) in html
    assert "Yanıtlanmadı" not in html  # the signed notes keep their own place on the page


@pytest.mark.parametrize("settled", ["returned", "declined"])
def test_a_patient_only_item_due_after_the_handover_never_reaches_the_relative(settled: str) -> None:
    """Verifier finding (addendum 6): once the handover is settled (the device came back, or the relative
    declined), a patient-only item that becomes eligible only then is never on the relative's screen: it
    leaves the follow-up order and the ranker's slice, the visit can end without it, and the staff read the
    unasked line for it."""
    from dataclasses import replace

    from onvizit_protocols.engine import _Acc
    from onvizit_protocols.frontier import Frontier

    acc = _Acc(proxy=True, handover=settled, handover_items=("self_harm_thoughts",))
    if settled == "returned":
        acc.answers["self_harm_thoughts"] = "no"
    base = Frontier(
        active=("harm_to_others", "allergies"),
        covered=frozenset(),
        askable=("harm_to_others", "allergies"),
        eligible=("harm_to_others", "allergies"),
        required_pending=(),
        t2_allowed=True,
        stop=False,
        coverage={},
        candidates=("harm_to_others", "allergies"),
    )
    out = SessionEngine._handover_frontier(acc, base)
    assert out.eligible == ("allergies",) and out.candidates == ("allergies",) and not out.stop
    assert acc.handover_late == ["harm_to_others"] and acc.handover_due == ()
    # Only the patient-only item left: the questions end (never the relative's screen, never a handover).
    out = SessionEngine._handover_frontier(acc, replace(base, eligible=("harm_to_others",), candidates=()))
    assert out.eligible == () and out.stop and acc.handover_due == ()
    assert acc.handover_late == ["harm_to_others"]  # latched once
    view = SessionEngine._handover_view(acc, "done")
    assert view is not None and "harm_to_others" in view["unasked"]
    if settled == "declined":
        assert view["unasked"] == ["self_harm_thoughts", "harm_to_others"]


@pytest.mark.parametrize("dept", WITH_PRIVATE)
@pytest.mark.parametrize("choice", ["accept", "decline"])
def test_no_patient_only_question_on_the_relatives_screen_at_any_point(dept: str, choice: str) -> None:
    """Every screen of a relative's pod visit: a patient-only question is asked only while handed over."""
    log = _start(dept, "proxy")
    log.events[0]["flow"] = 2
    handed = False
    for _ in range(120):
        state = ENGINE.replay(log.events)
        if state.screen == "handover":
            if choice == "accept":
                log.add("handover_accepted", item_ids=state.handover["item_ids"])
                handed = True
            else:
                log.add("handover_declined", item_ids=state.handover["item_ids"])
            continue
        if state.screen == "handover_return":
            log.add("handover_returned")
            handed = False
            continue
        if state.screen != "question":
            break
        q = state.question
        assert q["item_id"] not in PATIENT_ONLY or handed, (dept, q["item_id"], state.handover)
        log.answer(q["item_id"], _safe(q))
    assert state.screen not in ("question", "handover"), state.screen


def test_the_staff_lines_read_a_compiled_or_a_mapping_pack() -> None:
    """Addendum 8: the handover's staff lines read a pack through ``pack_access``, so a compiled pack and a
    mapping pack (``["items"]`` as a dict or a list) give the same lines and neither raises."""
    from onvizit_protocols import handover, pack_access

    pack = REG.pack("dahiliye")
    t0 = next(i for i in pack.item_order if pack.items[i].red_flag and pack.items[i].tier == "T0")
    other = next(i for i in pack.item_order if i != t0)
    answers = {t0: {"value": "unknown"}}
    spec = {i: {"label_tr": pack.items[i].label_tr, "red_flag": True, "tier": "T0"} for i in (t0, other)}
    shapes = [
        pack,
        {"items": spec, "item_order": [t0, other]},
        {"items": [{"id": i, **v} for i, v in spec.items()]},
    ]
    for shape in shapes:
        unasked = handover.unasked_lines(shape, [t0, "not_an_item"])
        assert [x["item_ids"] for x in unasked] == [[t0]]
        assert unasked[0]["text_tr"] == handover.unasked_line(pack.items[t0].label_tr)
        unknown = handover.unknown_lines(shape, answers, "proxy")
        assert [x["item_ids"] for x in unknown] == [[t0]]
    assert pack_access.item_ids(object()) == frozenset()
    assert pack_access.item_ids({"items": {}.items}) == frozenset()
    assert (
        handover.unasked_lines(object(), [t0]) == []
        and handover.unknown_lines(object(), answers, "proxy") == []
    )
