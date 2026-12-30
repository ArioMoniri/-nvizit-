"""C-FLOW v1.0.1 child wording (C-MED draft 3, signed by the owner "Sign as drafted", 2026-12-29).

* ``child_face_swelling``, ``child_testicular_pain`` and ``child_ingestion`` have signed child forms in the
  shipped overlay; a child hears them word for word, a parent the signed pack text.
* ``child_colour`` (the owner's option (a)): always asked of the parent with the signed text, even in child
  mode; a child never sees it in child wording.
* ``child_ingestion`` answered by a child always goes back to the parent (``parent_check_items``).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import answerer as an

REPO_PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"

#: Draft 3's table, column "DRAFT child_tr", word for word.
CHILD_TR = {
    "child_face_swelling": "Yüzün, dudakların ya da dilin birden şişti mi?",
    "child_testicular_pain": "Pipinin altındaki torbada birden başlayan, çok kötü bir ağrı var mı?",
    "child_ingestion": (
        "Bir ilaç, temizlik malzemesi gibi bir şey ya da küçük yuvarlak bir pil yuttun mu, ya da yutmuş "
        "olabilir misin?"
    ),
}


@pytest.fixture(scope="module")
def shipped() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _visit(answerer: str) -> Log:
    log = Log()
    log.add("session_started", department_booked="pediatri", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="pediatri")
    log.add("answerer_set", answerer=answerer, reason="start")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    return log


def _ask(engine: SessionEngine, log: Log, item_id: str) -> dict[str, Any]:
    if item_id == "child_testicular_pain":
        log.answer("sex", "erkek")  # asked of a boy only
    log.add("question_presented", item_id=item_id, chosen_by="static")
    question = engine.replay(log.events).question
    assert question is not None and question["item_id"] == item_id
    return question


@pytest.mark.parametrize("item_id", sorted(CHILD_TR))
def test_a_child_hears_the_signed_child_form_word_for_word(shipped: PackRegistry, item_id: str) -> None:
    engine = SessionEngine(shipped)
    child = _ask(engine, _visit("child"), item_id)
    assert child["text_tr"] == CHILD_TR[item_id]
    assert (child["audience"], child["wording"]) == ("child", "child")
    parent = _ask(engine, _visit("parent"), item_id)
    assert parent["text_tr"] == shipped.pack("pediatri").items[item_id].text_tr
    assert parent["audience"] == "parent"


def test_a_child_never_sees_child_colour_the_parent_gets_the_signed_text(shipped: PackRegistry) -> None:
    engine = SessionEngine(shipped)
    signed = shipped.pack("pediatri").items["child_colour"].text_tr
    assert "child_colour" in an.PARENT_ONLY_ITEMS
    assert "child_colour" not in shipped.answerer_wordings.child
    for who in ("child", "parent"):
        question = _ask(engine, _visit(who), "child_colour")
        assert question["text_tr"] == signed, who
        assert question["audience"] == "parent", who
        assert question["wording"] == "signed", who
    # The seam itself, whatever the engine asks: a child answerer on child_colour is the parent's question.
    loc = engine._localized("pediatri", "tr")
    worded = an.select_wording(
        loc, "child_colour", "item:child_colour:text", "child", shipped.answerer_wordings
    )
    assert (worded.text, worded.audience) == (signed, "parent")


def test_child_ingestion_answered_by_a_child_always_goes_back_to_the_parent(shipped: PackRegistry) -> None:
    engine = SessionEngine(shipped)
    pack = shipped.pack("pediatri")
    for value in ("yes", "no", "unknown"):
        log = _visit("child").answer("child_ingestion", value)
        answers = engine.replay(log.events).answers
        assert answers["child_ingestion"]["by"] == "child"
        assert "child_ingestion" in an.parent_check_items(pack, answers), value
    # A parent's own answer is not checked again.
    parent = engine.replay(_visit("parent").answer("child_ingestion", "no").events).answers
    assert "child_ingestion" not in an.parent_check_items(pack, parent)
