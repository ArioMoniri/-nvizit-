"""P1: RED and YELLOW come only from the rules engine; LLM lanes can only add YELLOW_REVIEW."""

from __future__ import annotations

from typing import Any

from doubles.adversarial import TRIAGE_STRINGS
from hypothesis import given
from hypothesis import strategies as st
from hypothesis.stateful import invariant, precondition
from properties.machine import DEPARTMENTS, REGISTRY, SessionMachine
from properties.settings import MACHINE

from onvizit_protocols.triage import evaluate


class P01Machine(SessionMachine):
    @precondition(lambda self: self.pack is not None)
    @invariant()
    def level_never_exceeds_rules(self) -> None:
        expected = "RED" if self.state.red else evaluate(self.p, self.oracle).level
        assert self.state.triage["level"] == expected
        for code in self.state.triage["yellow_review"]:
            assert code.replace("_", "").replace(".", "").replace("-", "").isalnum() or code == ""


TestP01Machine = P01Machine.TestCase
TestP01Machine.settings = MACHINE


@given(
    department=st.sampled_from(DEPARTMENTS),
    candidates=st.lists(st.one_of(st.sampled_from(TRIAGE_STRINGS), st.text(), st.dictionaries(st.text(), st.text())),
                        max_size=6),
)
def test_p01_candidates_only_add_review_codes(department: str, candidates: list[Any]) -> None:
    pack = REGISTRY.pack(department)
    base = evaluate(pack, {})
    with_llm = evaluate(pack, {}, candidates)
    assert with_llm.level == base.level == "GREEN"
    assert with_llm.rules_fired == base.rules_fired
    assert len(with_llm.yellow_review) <= len(candidates)
