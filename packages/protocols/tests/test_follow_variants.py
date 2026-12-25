"""C-SIM verify-5 finding 14 (owner sign-off 2026-12-26, relayed by the orchestrator).

Follow prompt 1 invites the course, the onset and the severity. After a story that told the onset it still
said «Ne zaman başladığını … anlatabilirsiniz». It now says the signed variant without the told clause: onset
told → «… Ne kadar şiddetli olduğunu da anlatabilirsiniz.»; severity told → «… Ne zaman başladığını da
anlatabilirsiniz.»; neither → the prompt's own words; both → no prompt (as before). Wording only.
"""

from __future__ import annotations

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from test_open_prompts import FOLLOW_SHIPPED, _fact, _follow, _opening, _turn

from onvizit_protocols import PackRegistry
from onvizit_protocols import open_prompts as op
from onvizit_protocols.overlay_texts import signed_overlay_texts

FULL = (
    "Şikâyetiniz başladığından beri nasıl seyretti? Ne zaman başladığını ve ne kadar şiddetli olduğunu da "
    "anlatabilirsiniz."
)
ONSET_TOLD = "Şikâyetiniz başladığından beri nasıl seyretti? Ne kadar şiddetli olduğunu da anlatabilirsiniz."
SEVERITY_TOLD = "Şikâyetiniz başladığından beri nasıl seyretti? Ne zaman başladığını da anlatabilirsiniz."


@pytest.fixture(scope="module")
def shipped() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _story(*facts: dict) -> list[dict]:
    return [_fact("f1", op.OPENING_ITEM, "ağrı"), *facts]


@pytest.mark.parametrize(
    ("facts", "text", "variant"),
    [
        ((), FULL, None),
        ((_fact("f2", "onset", "today"),), ONSET_TOLD, 1),
        ((_fact("f3", "severity", 6),), SEVERITY_TOLD, 2),
    ],
)
def test_prompt_one_leaves_out_what_the_story_told(shipped: PackRegistry, facts, text, variant) -> None:
    offered = _follow(shipped, _turn(_opening(), 1, _story(*facts)))
    assert offered["n"] == 1 and offered["text_tr"] == text
    assert offered.get("variant") == variant


def test_both_told_asks_no_prompt_one(shipped: PackRegistry) -> None:
    told = _story(_fact("f2", "onset", "today"), _fact("f3", "severity", 6))
    assert _follow(shipped, _turn(_opening(), 1, told)) is None


@pytest.mark.parametrize(("lang", "key"), [("en", "how severe"), ("ar", "بمدى شدتها"), ("ru", "насколько")])
def test_each_language_says_its_signed_variant(shipped: PackRegistry, lang: str, key: str) -> None:
    log = Log()
    log.add("session_started", department_booked="dahiliye", language=lang)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    offered = _follow(shipped, _turn(log, 1, _story(_fact("f2", "onset", "today"))))
    if offered is None:  # the department's opening prompt is not translated: no follow prompt either
        pytest.skip(f"no {lang} follow prompt in this department")
    assert key in offered["text_tr"] and offered.get("variant") == 1


def test_the_variants_are_signed_and_spoken() -> None:
    raw = yaml.safe_load(FOLLOW_SHIPPED.read_text(encoding="utf-8"))
    doc = op.FollowPromptsFile.model_validate(raw)
    assert raw["approved_sha256"] == op.follow_sha256(doc)
    first = doc.default[0]
    assert [v.prompt_tr for v in first.variants] == [ONSET_TOLD, SEVERITY_TOLD]
    assert [v.when_told for v in first.variants] == [("onset",), ("severity",)]
    for v in first.variants:
        assert set(v.translations) == {"en", "ar", "ru"}
        for text in (v.prompt_tr, *v.translations.values()):
            assert len(text) <= op.MAX_PROMPT_LENGTH and sum(text.count(m) for m in "?؟") == 1


def test_the_clip_list_names_each_variant(shipped: PackRegistry) -> None:
    texts = signed_overlay_texts(shipped)
    assert any(s.endswith(".1.v1") for s in texts[ONSET_TOLD])
    assert any(s.endswith(".1.v2") for s in texts[SEVERITY_TOLD])


def test_a_file_without_variants_keeps_its_hash() -> None:
    raw = yaml.safe_load(FOLLOW_SHIPPED.read_text(encoding="utf-8"))
    for entry in raw["default"]:
        entry.pop("variants", None)
    doc = op.FollowPromptsFile.model_validate(raw)
    # The hash signed in owner decision 111, before the variants.
    assert op.follow_sha256(doc) == "7c5d8fb0652c8d128f2272677419512fdbb2b0e4dfb7e584386eb96dbd6debf9"


def test_a_variant_must_leave_something_untold() -> None:
    with pytest.raises(ValueError):
        op.FollowPrompt.model_validate(
            {
                "prompt_tr": FULL,
                "covers": ["onset", "severity"],
                "variants": [{"when_told": ["onset", "severity"], "prompt_tr": ONSET_TOLD}],
            }
        )


def test_a_wrongly_read_onset_only_drops_the_invitation(shipped: PackRegistry) -> None:
    """C-MED: the variant is chosen from the story's told facts, still unchecked. A wrongly read onset
    shows the onset-told variant, but never answers the onset: the patient checks it at the end, and once
    rejected the onset is asked as a question."""
    from test_open_prompts import DEPT, _safe

    from onvizit_protocols import SessionEngine

    engine, pack = SessionEngine(shipped), shipped.pack(DEPT)
    log = _turn(_opening(), 1, _story(_fact("f2", "onset", "today")))
    offered = _follow(shipped, log)
    assert offered["text_tr"] == ONSET_TOLD and offered.get("variant") == 1
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    assert "onset" not in state.answers
    asked: list[str] = []
    rejected = False
    for _ in range(200):
        if state.screen == "confirm" and not rejected:
            # The end check: the misread onset is rejected, everything else confirmed.
            assert any(f["item_id"] == "onset" for f in state.pending_confirmations)
            for f in state.pending_confirmations:
                log.add(
                    "fact_decided",
                    fact_id=f["fact_id"],
                    decision="reject" if f["item_id"] == "onset" else "confirm",
                )
            rejected = True
        elif state.screen == "question" and state.question is not None:
            item = state.question["item_id"]
            asked.append(item)
            if item == "onset":
                break
            log.add("question_presented", item_id=item, chosen_by="static")
            log.add("answer_recorded", item_id=item, value=_safe(pack, item), skipped=False)
        elif state.screen == "narrative" and state.narrative.get("follow_waiting") is not None:
            log.add("narrative_finished", reason="patient_done")
        else:
            break
        state = engine.replay(log.events)
    assert rejected, (state.screen, asked)
    assert asked[-1:] == ["onset"], (state.screen, asked[-5:])
