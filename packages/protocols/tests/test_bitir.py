"""C-MED rule 8030730655 (#271, v1.0.1): «Bitir». The first tap asks the red flags still due once, in pack
order, each skippable; «evet» is RED as usual; a second tap ends at once; nothing not asked is a "no".
No database: the engine alone (the API tests are services/api/tests/test_bitir.py)."""

from __future__ import annotations

from test_story_reopen_after_red_flags import Visit

from onvizit_protocols import bitir

STORY = "iki haftadır öksürüyorum"
TOLD = [("chief_complaint", STORY, STORY), ("cough_present", "yes", "öksürüyorum")]


def _visit() -> Visit:
    v = Visit("gogus_hastaliklari", STORY, TOLD)
    assert v.state().screen == "question"
    return v


def _red(v: Visit) -> set[str]:
    return {i for i, it in v.pack.items.items() if it.red_flag}


def test_first_bitir_asks_only_the_red_flags_due_once_then_ends() -> None:
    v = _visit()
    v.add("finish_early_requested", reason=bitir.REASON)
    st = v.state()
    assert st.bitir is not None and st.bitir["phase"] == "safety" and st.bitir["due"] >= 3, st.bitir
    asked = []
    for _ in range(20):
        st = v.state()
        if st.screen != "question":
            break
        q = st.question["item_id"]
        assert st.question["allow_skip"] is True, q
        asked.append(q)
        v.answer(q, v.safe(q))
    assert asked and set(asked) <= _red(v), asked
    assert len(asked) == len(set(asked))
    assert st.screen == "confirm", st.screen  # the told cough waits for the end check
    assert st.bitir == {"phase": "ended", "unasked": []}
    assert st.triage["level"] != "RED"


def test_yes_in_the_batch_is_red_as_usual() -> None:
    v = _visit()
    v.add("finish_early_requested", reason=bitir.REASON)
    q = v.state().question["item_id"]
    v.answer(q, "yes")
    st = v.state()
    assert st.triage["level"] == "RED" and st.screen in ("red", "red_core"), (st.screen, st.triage)
    assert st.bitir is None  # the RED screen, not the batch


def test_second_bitir_ends_at_once_and_nothing_unasked_is_a_no() -> None:
    v = _visit()
    v.add("finish_early_requested", reason=bitir.REASON)
    due = v.state().bitir["due"]
    first = v.state().question["item_id"]
    v.answer(first, "no")
    v.add("finish_early_requested", reason=bitir.REASON)  # the second tap
    st = v.state()
    assert st.screen != "question"
    unasked = st.bitir["unasked"]
    assert st.bitir["phase"] == "ended" and len(unasked) == due - 1, st.bitir
    assert set(unasked) <= _red(v) and first not in unasked
    assert not set(unasked) & set(st.answers), "an item not asked has no answer"
    assert st.triage["level"] != "RED"
    assert bitir.staff_line(len(unasked)) == (
        f"Erken bitirildi: {len(unasked)} güvenlik sorusu sorulmadı — yüz yüze sorun."
    )


def test_bitir_now_ends_at_once_with_every_due_flag_unasked() -> None:
    v = _visit()
    v.add("finish_early_requested", reason=bitir.REASON_NOW)
    st = v.state()
    assert st.screen == "confirm" and st.bitir["phase"] == "ended"
    assert len(st.bitir["unasked"]) >= 3 and not set(st.bitir["unasked"]) & set(st.answers)


def test_a_skip_in_the_batch_is_unasked_never_a_no() -> None:
    v = _visit()
    v.add("finish_early_requested", reason=bitir.REASON)
    q = v.state().question["item_id"]
    v.add("answer_recorded", item_id=q, value=None, skipped=True)
    st = v.state()
    assert q in st.skipped and q not in st.answers
    assert q in st.bitir["unasked"]


def test_the_told_symptom_survives_bitir() -> None:
    v = _visit()
    v.add("finish_early_requested", reason=bitir.REASON_NOW)
    st = v.state()
    told = {p["item_id"] for p in st.pending_confirmations}
    assert "cough_present" in told, st.pending_confirmations


def test_a_red_visit_is_not_changed_by_bitir() -> None:
    v = _visit()
    q = v.state().question["item_id"]
    v.answer(q, "yes")
    before = v.state()
    assert before.triage["level"] == "RED"
    v.add("finish_early_requested", reason=bitir.REASON)
    after = v.state()
    assert after.triage == before.triage and after.screen == before.screen and after.red == before.red
    assert after.bitir is None


def test_the_row_block_and_its_schema() -> None:
    import jsonschema

    from onvizit_protocols.form_schema import EXTRAS_SCHEMA

    block = bitir.record({"coughing_blood": "Kanlı balgam"}, ["coughing_blood"])
    assert block == {
        "unasked": [{"item_id": "coughing_blood", "label_tr": "Kanlı balgam"}],
        "line_tr": "Erken bitirildi: 1 güvenlik sorusu sorulmadı — yüz yüze sorun.",
    }
    finished = EXTRAS_SCHEMA["properties"]["finished_early"]
    jsonschema.validate(block, finished)
    jsonschema.validate(bitir.record({}, []), finished)  # the mark with nothing unasked: no line
    assert bitir.record({}, [])["line_tr"] is None
    line = EXTRAS_SCHEMA["properties"]["staff_lines"]["items"]
    jsonschema.validate({"rule_id": "bitir_unasked", "item_ids": ["coughing_blood"], "text_tr": "x"}, line)


def test_a_red_in_the_batch_keeps_its_core_unskippable() -> None:
    """Verifier bug 1: after «evet» in the batch the RED core's questions are not skippable."""
    v = _visit()
    v.add("finish_early_requested", reason=bitir.REASON)
    v.answer(v.state().question["item_id"], "yes")
    st = v.state()
    noskip = [
        i for i, it in v.pack.items.items() if not it.allow_skip and not it.red_flag and i not in st.answers
    ]
    noskip = [i for i in noskip if v.pack.items[i].module is None][:2]
    v.add("red_core_started", slots=[[i] for i in noskip], max_questions=4)
    st = v.state()
    assert st.screen == "red_core" and st.question["allow_skip"] is False, st.question
    q = st.question["item_id"]
    v.add("answer_recorded", item_id=q, value=None, skipped=True)
    after = v.state()
    assert q not in after.skipped and after.rejected_events[-1]["reason"] == "skip_not_allowed"


def test_the_story_closed_by_a_told_flag_does_not_reopen_after_bitir() -> None:
    """Verifier bug 2: the told red flag answered «hayır» in the batch does not reopen the story."""
    from test_story_reopen_after_red_flags import STORY as RED_STORY
    from test_story_reopen_after_red_flags import TOLD as RED_TOLD

    v = Visit("gogus_hastaliklari", RED_STORY, RED_TOLD)
    v.add("finish_early_requested", reason=bitir.REASON)
    log = v.drive({"coughing_blood": "no"})
    st = v.state()
    assert "<reopen>" not in log, log
    assert (st.narrative or {}).get("story_reopen") is None
    assert st.screen != "narrative" and st.bitir["phase"] == "ended"


def test_a_check_closed_by_a_later_answer_is_not_left_unasked() -> None:
    """Verifier bug 3: kadın doğum, age 70 closes the pregnancy gate; «sex» is not a safety question left."""
    v = Visit("kadin_dogum", "ağrım var", [])
    v.add("finish_early_requested", reason=bitir.REASON)
    assert "sex" not in v.state().bitir["unasked"]  # a gate: never counted (C-MED ruling A)
    assert "preg_vaginal_bleeding" in v.state().bitir["unasked"]  # the flags behind it are
    v.drive({"age_years": 70})
    st = v.state()
    assert st.bitir == {"phase": "ended", "unasked": []}, st.bitir


def _unasked_after(answers: list[tuple[str, object]]) -> list[str]:
    v = Visit("kadin_dogum", "ağrım var", [])
    v.add("finish_early_requested", reason=bitir.REASON)
    for item_id, value in answers:
        q = v.state().question["item_id"]
        assert q == item_id, (q, item_id)
        v.answer(q, value)
    v.add("finish_early_requested", reason=bitir.REASON)  # the second tap: ends
    st = v.state()
    assert st.bitir["phase"] == "ended"
    return st.bitir["unasked"]


def test_the_staff_line_counts_the_red_flags_behind_an_open_gate_never_the_gate() -> None:
    """C-MED ruling A, refinement 2: «{n} güvenlik sorusu sorulmadı» lists red flags; the pregnancy gate
    left unanswered counts the pregnancy red flags behind it; a gate answered «hayır» (or closed by the
    sex or the age) counts nothing."""
    preg = {
        "preg_vaginal_bleeding",
        "preg_severe_abdominal_pain",
        "preg_reduced_movements",
        "preg_fluid_leak",
    }
    for answers in ([], [("age_years", 30)], [("age_years", 30), ("sex", "kadin")]):
        unasked = _unasked_after(answers)
        assert set(unasked) == preg, (answers, unasked)
    for answers in (
        [("age_years", 30), ("sex", "kadin"), ("pregnancy", "no")],
        [("age_years", 30), ("sex", "erkek")],
        [("age_years", 70)],
    ):
        assert _unasked_after(answers) == [], answers
    v = Visit("kadin_dogum", "ağrım var", [])
    red = {i for i, it in v.pack.items.items() if it.red_flag}
    assert set(_unasked_after([])) <= red
