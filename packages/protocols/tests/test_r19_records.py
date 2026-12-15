"""Simulation round 19 (rules only), the records.

* m10: a fact read from a reply to another question ("sabahlari mide bulantisi oluyo" to the headache
  features question gave ``ha_nausea``) cites a ``reply_span``, never a ``narrative_span`` of the story; a
  story fact keeps its ``narrative_span``.
"""

from __future__ import annotations

from test_narrative_first import _fact, _in_questions, engine  # noqa: F401 (fixture)

from onvizit_protocols import SessionEngine


def _confirm_one(engine: SessionEngine, origin: str | None) -> dict:  # noqa: F811
    log, state = _in_questions(engine)
    log.add("answer_recorded", item_id="chief_complaint", value="ref:answer", skipped=False)
    extra = {"origin": origin} if origin else {}
    log.add(
        "facts_extracted", text_ref="r1", source="typed", facts=[_fact("r1", "palpitations", "yes")], **extra
    )
    state = engine.replay(log.events)
    while state.screen == "question":
        item = engine.static_next(state)
        assert item is not None
        log.answer(item, {"severity": 3, "sex": "erkek", "chest_pain_present": "no"}.get(item, "evet"))
        state = engine.replay(log.events)
    assert state.screen == "confirm"
    log.add("fact_decided", fact_id="r1", decision="confirm")
    return engine.replay(log.events).answers["palpitations"]


def test_m10_a_reply_fact_cites_a_reply_span(engine: SessionEngine) -> None:  # noqa: F811
    answer = _confirm_one(engine, "reply")
    assert answer["evidence"] == [{"kind": "reply_span", "ref": "r1#0-4"}], answer


def test_m10_the_evidence_kind_is_a_valid_schema_kind() -> None:
    from onvizit_schemas.models import Evidence

    assert Evidence(kind="reply_span", ref="r1#0-4").kind == "reply_span"
