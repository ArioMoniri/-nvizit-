"""DRAFT (#445, owner decision 210; not signed, for the owner): the children questions on one screen. The gate
``children_any`` carries the page of the two counts; the items, ids, rules and records are unchanged."""

from __future__ import annotations

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.frontier import red_rule_inputs

PAGE = ("children_daughters", "children_sons")


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _log(language: str) -> Log:
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language=language)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kadin_dogum")
    return log


@pytest.mark.parametrize(
    ("language", "text", "labels"),
    [
        ("tr", "Kaç kız, kaç erkek?", ["Kız", "Erkek"]),
        ("en", "How many daughters, how many sons?", ["Daughters", "Sons"]),
        ("ar", "كم ابنةً وكم ابنًا؟", ["بنات", "أبناء"]),
        ("ru", "Сколько дочерей и сколько сыновей?", ["Дочери", "Сыновья"]),
    ],
)
def test_the_gate_carries_the_counts_page(
    repo: PackRegistry, language: str, text: str, labels: list[str]
) -> None:
    q = SessionEngine(repo).question_for(_log(language).events, "children_any")
    page = q["page"]
    assert page["id"] == "p_children" and page["text_tr"] == text
    assert [i["item_id"] for i in page["items"]] == list(PAGE)
    assert [i["label_tr"] for i in page["items"]] == labels


def test_the_items_rules_and_tiers_are_unchanged(repo: PackRegistry) -> None:
    pack = repo.pack("kadin_dogum")
    reads = red_rule_inputs(pack) | {
        i for r in pack.yellow_rules for i in str(r.when).split("'") if i in pack.items
    }
    for item_id in ("children_any", *PAGE):
        item = pack.items[item_id]
        assert item.tier == "T1" and not item.doctor_completes and not item.red_flag, item_id
        assert item_id not in reads, item_id
    assert pack.items["children_any"].kind == "yes_no"
    assert all(pack.items[i].kind == "number" for i in PAGE)


def test_no_page_on_a_question_that_is_not_a_gate(repo: PackRegistry) -> None:
    q = SessionEngine(repo).question_for(_log("tr").events, "children_daughters")
    assert "page" not in q


@pytest.mark.parametrize("text", ["bir kızım vardı, vefat etti", "bir cocugum vardi vefat etti"])
def test_a_child_who_died_keeps_todays_reading_on_the_page_gate(text: str) -> None:
    """The page changes no reading: a child who died is no "yes" to the gate (``_DIED``, past event)."""
    from test_r9_reader import term

    from onvizit_protocols.understand import understand

    got = understand(term("kadin_dogum", "children_any"), text)
    assert got.candidates == () and got.abstain == "past_event", text


@pytest.mark.parametrize(
    ("language", "patient", "relative"),
    [
        ("tr", "Kaç kız, kaç erkek?", "Kaç kız, kaç erkek?"),
        ("en", "How many daughters, how many sons?", "How many daughters, how many sons?"),
        ("ar", "كم ابنةً وكم ابنًا؟", "كم بنتًا وكم ولدًا لدى المريض؟"),
        ("ru", "Сколько дочерей и сколько сыновей?", "Сколько у пациента дочерей и сколько сыновей?"),
    ],
)
def test_the_relatives_line_is_an_option_in_ar_and_ru(
    repo: PackRegistry, language: str, patient: str, relative: str
) -> None:
    """Option for the owner: a relative's session reads the third-person line where a language has one."""
    log = _log(language)
    assert SessionEngine(repo).question_for(log.events, "children_any")["page"]["text_tr"] == patient
    log.add("narrative_submitted", text_ref="narr-1", source="typed", informant="proxy")
    assert SessionEngine(repo).question_for(log.events, "children_any")["page"]["text_tr"] == relative
