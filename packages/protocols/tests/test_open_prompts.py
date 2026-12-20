"""RB-22 (owner decisions 97 and 99): the department's open opening prompt and the ask-direct list, with
their sign-off gate. The shipped file is checked as signed; the gate is checked with test overlays."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import open_prompts as op
from onvizit_protocols.overlay import text_sha256
from onvizit_protocols.registry import PackCompileError

SHIPPED = REPO_PACKS.parent / "overlays" / op.OPEN_PROMPTS_FILE
DEPT = "dahiliye"


def _doc(**changes: Any) -> op.OpenPromptsFile:
    doc = op.load_open_prompts(SHIPPED)
    assert doc is not None
    return doc.model_copy(update=changes)


def _signed(doc: op.OpenPromptsFile) -> op.OpenPromptsFile:
    """``doc`` signed again over its current words (what a new sign-off records)."""
    return doc.model_copy(update={"approved_sha256": op.approved_sha256(doc)})


@pytest.fixture(scope="module")
def shipped() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _opening(dept: str = DEPT) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    return log


def _told(item_id: str, value: Any, dept: str = DEPT) -> Log:
    log = _opening(dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add(
        "facts_extracted",
        facts=[{"fact_id": "f1", "item_id": item_id, "value": value, "spans": [{"start": 0, "end": 4}]}],
    )
    log.add("narrative_finished", reason="patient_done")
    return log


def test_the_shipped_file_is_signed_by_role_and_active_for_every_adult_department(shipped: PackRegistry):
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    assert raw["approved"] is True
    assert raw["signoff"] == {"role": "clinician", "at": "2026-12-20", "decision": 99}  # no person's name
    doc = op.load_open_prompts(SHIPPED)
    assert doc is not None and doc.approved_sha256 == op.approved_sha256(doc)
    active = shipped.open_prompts
    codes = {d.code for d in shipped.departments()}
    # Pediatri keeps its signed parent and child openings (RB-47).
    assert set(active.prompts) == codes - {"pediatri"}
    # Owner decision 111: the signed follow prompts are on, so their hash is part of the version.
    assert active.version == f"{doc.approved_sha256}+{op.follow_sha256(_follow_doc())}"
    for code, prompt in active.prompts.items():
        assert len(prompt) <= op.MAX_PROMPT_LENGTH and prompt.count("?") == 1
        assert active.covers[code][0] == op.OPENING_ITEM
        assert set(active.covers[code]) <= set(shipped.pack(code).items)
    assert doc.ask_direct == ("pregnancy", "allergies", "on_blood_thinner")


def test_the_open_prompt_is_the_opening_question_and_only_its_wording(shipped: PackRegistry):
    engine = SessionEngine(shipped)
    events = _opening().events
    q = engine.question_for(events, op.OPENING_ITEM)
    assert q["text_tr"] == shipped.open_prompts.prompts[DEPT]
    # Wording only: the pack, its hash and its rules are the signed ones.
    signed = PackRegistry.load(REPO_PACKS)
    signed.use_open_prompts(None)
    assert signed.pack(DEPT).hash == shipped.pack(DEPT).hash
    off = SessionEngine(signed).question_for(events, op.OPENING_ITEM)
    assert off["text_tr"] == shipped.pack(DEPT).items[op.OPENING_ITEM].text_tr != q["text_tr"]
    # The clip key follows the new words, so the old opening's audio is never played for it.
    assert shipped.localized(DEPT, "tr").clips[f"item:{op.OPENING_ITEM}:text"].text == q["text_tr"]


def test_a_told_ask_direct_item_is_asked_at_once_not_left_to_the_end_check(shipped: PackRegistry):
    state = SessionEngine(shipped).replay(_told("allergies", "yes").events)
    assert "allergies" not in state.deferred
    assert state.screen == "question" and state.question is not None
    assert state.question["item_id"] == "allergies"
    # Switched off: the told allergy waits for the batched check as before.
    off = PackRegistry.load(REPO_PACKS)
    off.use_open_prompts(None)
    state = SessionEngine(off).replay(_told("allergies", "yes").events)
    assert "allergies" in state.deferred


@pytest.mark.parametrize(
    "change",
    [
        {"approved": False, "signoff": None, "approved_sha256": None},
        # Words edited after the sign-off: the hash no longer matches.
        "edited",
    ],
)
def test_nothing_is_used_unless_the_words_are_exactly_the_signed_ones(change: Any):
    if change == "edited":
        doc = _doc()
        entry = doc.departments[DEPT].model_copy(update={"prompt_tr": "Sizi buraya ne getirdi?"})
        doc = doc.model_copy(update={"departments": {**doc.departments, DEPT: entry}})
    else:
        doc = _doc(**change)
    registry = PackRegistry.load(REPO_PACKS)
    registry.use_open_prompts(doc)
    assert registry.open_prompts == op.EMPTY_OPEN_PROMPTS
    assert registry.ask_direct(DEPT) == frozenset()


def test_a_stale_or_unknown_entry_is_passed_over_alone():
    doc = _doc()
    stale = doc.departments[DEPT].model_copy(update={"source_sha256": text_sha256("başka bir metin")})
    unknown = doc.departments["kardiyoloji"].model_copy(
        update={"covers": ("chief_complaint", "no_such_item")}
    )
    doc = _signed(
        doc.model_copy(update={"departments": {**doc.departments, DEPT: stale, "kardiyoloji": unknown}})
    )
    registry = PackRegistry.load(REPO_PACKS)
    registry.use_open_prompts(doc)
    assert DEPT not in registry.open_prompts.prompts and "kardiyoloji" not in registry.open_prompts.prompts
    assert "noroloji" in registry.open_prompts.prompts
    # The ask-direct list holds per pack, whatever the prompts.
    assert "allergies" in registry.ask_direct(DEPT)


def test_the_file_must_be_well_formed(tmp_path: Path):
    raw = yaml.safe_load(SHIPPED.read_text(encoding="utf-8"))
    for broken in (
        {**raw, "signoff": None},  # approved without a sign-off
        {**raw, "signoff": {"by": "a person", "role": "clinician", "at": "2026-12-20", "decision": 99}},
        {**raw, "departments": {DEPT: {**raw["departments"][DEPT], "prompt_tr": "Bir? İki?"}}},
        {**raw, "departments": {DEPT: {**raw["departments"][DEPT], "covers": ["onset"]}}},
    ):
        path = tmp_path / op.OPEN_PROMPTS_FILE
        path.write_text(yaml.safe_dump(broken, allow_unicode=True), encoding="utf-8")
        with pytest.raises(op.OpenPromptsError):
            op.load_open_prompts(path)
    assert op.load_open_prompts(tmp_path / "missing.yaml") is None


def test_a_malformed_file_stops_the_registry(tmp_path: Path):
    packs = tmp_path / "packs"
    packs.symlink_to(REPO_PACKS, target_is_directory=True)
    (tmp_path / "overlays").mkdir()
    (tmp_path / "overlays" / op.OPEN_PROMPTS_FILE).write_text("overlay_version: 2\n", encoding="utf-8")
    with pytest.raises(PackCompileError):
        PackRegistry.load(packs)


def test_the_sign_off_date_is_a_date():
    assert _doc().signoff == op.RoleSignOff(role="clinician", at=dt.date(2026, 12, 20), decision=99)


# ------------------------------------------------------------------------- RB-22 follow prompts
FOLLOW_SHIPPED = REPO_PACKS.parent / "overlays" / op.FOLLOW_PROMPTS_FILE


def _follow_doc(**changes: Any) -> op.FollowPromptsFile:
    doc = op.load_follow_prompts(FOLLOW_SHIPPED)
    assert doc is not None
    return doc.model_copy(update=changes)


def _follow_signed(doc: op.FollowPromptsFile, enabled: bool = True) -> op.FollowPromptsFile:
    """``doc`` as a clinician would sign it (role only) and switched on: what the gate needs."""
    signoff = op.RoleSignOff(role="clinician", at=dt.date(2026, 12, 20), decision=99)
    return doc.model_copy(
        update={
            "approved": True,
            "signoff": signoff,
            "approved_sha256": op.follow_sha256(doc),
            "follow": op.FollowSwitch(enabled=enabled),
        }
    )


@pytest.fixture(scope="module")
def followed() -> PackRegistry:
    registry = PackRegistry.load(REPO_PACKS)
    registry.use_open_prompts(op.load_open_prompts(SHIPPED), _follow_signed(_follow_doc()))
    return registry


def _fact(fid: str, item_id: str, value: Any) -> dict[str, Any]:
    return {"fact_id": fid, "item_id": item_id, "value": value, "spans": [{"start": 0, "end": 4}]}


def _turn(log: Log, n: int, facts: list[dict[str, Any]], follow: int | None = None) -> Log:
    extra: dict[str, Any] = {"max_turns": 4, "time_cap_s": 600} if n == 1 else {}
    if follow is not None:
        extra["follow_prompt"] = follow
    log.add("narrative_submitted", text_ref=f"narr-{n}", source="typed", **extra)
    log.add("facts_extracted", text_ref=f"narr-{n}", source="typed", facts=facts, yellow_review=[])
    return log


def _follow(registry: PackRegistry, log: Log) -> Any:
    return SessionEngine(registry).replay(log.events).narrative["follow_prompt"]


def test_the_shipped_follow_prompts_are_signed_by_role_and_switched_on(shipped: PackRegistry):
    """Owner decision 111 (2026-12-20): both follow prompts signed by role clinician, no name, and on."""
    raw = yaml.safe_load(FOLLOW_SHIPPED.read_text(encoding="utf-8"))
    assert raw["approved"] is True and raw["follow"] == {"enabled": True}
    assert raw["signoff"] == {"role": "clinician", "at": "2026-12-20", "decision": 111}
    doc = _follow_doc()
    assert raw["approved_sha256"] == op.follow_sha256(doc)
    assert shipped.open_prompts.follow != {}
    log = _turn(_opening(), 1, [_fact("f1", op.OPENING_ITEM, "ağrı")])
    assert _follow(shipped, log) is not None
    assert 1 <= len(doc.default) <= op.MAX_FOLLOW_PROMPTS
    # Owner decision 111: prompt 1 in the story, prompt 2 (background) after the red flags; en, ar, ru.
    assert [f.after_red_flags for f in doc.default] == [False, True]
    for f in doc.default:
        assert set(f.translations) == {"en", "ar", "ru"}
        for text in (f.prompt_tr, *f.translations.values()):
            assert len(text) <= op.MAX_PROMPT_LENGTH and sum(text.count(m) for m in "?؟") == 1


def _state(registry: PackRegistry, log: Log) -> Any:
    return SessionEngine(registry).replay(log.events)


def _answer_red_flags_no(registry: PackRegistry, log: Log) -> Any:
    """Answer every red-flag question that is due "no", as the booth asks them first."""
    engine = SessionEngine(registry)
    for _ in range(60):
        state = engine.replay(log.events)
        pack = registry.pack(DEPT)
        due = [i for i in state.eligible if pack.items[i].red_flag]
        if state.screen != "question" or not due:
            return state
        log.add("question_presented", item_id=due[0], chosen_by="static")
        log.add("answer_recorded", item_id=due[0], value="no", skipped=False)
    raise AssertionError("red flags never ran out")


def test_story_then_prompt_one_then_the_red_flags_then_prompt_two(followed: PackRegistry):
    log = _turn(_opening(), 1, [_fact("f1", op.OPENING_ITEM, "ağrı")])
    first = _follow(followed, log)
    assert first["n"] == 1 and first["text_tr"] == _follow_doc().default[0].prompt_tr
    _turn(log, 2, [], follow=1)
    assert _follow(followed, log) is None  # prompt 2 waits for the red flags
    log.add("narrative_finished", reason="patient_done")
    state = _state(followed, log)
    pack = followed.pack(DEPT)
    assert state.screen == "question" and any(pack.items[i].red_flag for i in state.eligible)
    assert state.narrative["follow_waiting"] is None  # a red-flag question is due
    state = _answer_red_flags_no(followed, log)
    assert state.narrative["follow_waiting"] == 2
    log.add("narrative_reopened", follow_prompt=2)
    state = _state(followed, log)
    assert state.screen == "narrative" and state.narrative["follow_prompt"]["n"] == 2
    _turn(log, 3, [], follow=2)
    state = _state(followed, log)
    assert state.narrative["follow_prompt"] is None
    log.add("narrative_finished", reason="patient_done")
    assert _state(followed, log).narrative["follow_waiting"] is None  # once per prompt
    log.add("narrative_reopened", follow_prompt=2)
    assert _state(followed, log).screen == "question"  # refused a second time


def test_a_prompt_whose_covers_the_story_told_is_skipped(followed: PackRegistry):
    told = [_fact("f1", op.OPENING_ITEM, "ağrı"), _fact("f2", "onset", "today"), _fact("f3", "severity", 6)]
    log = _turn(_opening(), 1, told)
    assert _follow(followed, log) is None  # prompt 1 told; prompt 2 waits for the red flags
    log.add("narrative_finished", reason="patient_done")
    assert _answer_red_flags_no(followed, log).narrative["follow_waiting"] == 2
    everything = [
        *told,
        _fact("f4", "chronic_illness", "no"),  # a told "no" is told
        _fact("f5", "previous_surgery", "yes"),
        _fact("f6", "current_medicines", "no"),
    ]
    log = _turn(_opening(), 1, everything)
    log.add("narrative_finished", reason="patient_done")
    assert _answer_red_flags_no(followed, log).narrative["follow_waiting"] is None


def test_prompts_go_in_order_and_never_back(followed: PackRegistry):
    log = _turn(_opening(), 1, [_fact("f1", op.OPENING_ITEM, "ağrı"), _fact("f2", "onset", "today")])
    _turn(log, 2, [], follow=2)
    assert _follow(followed, log) is None  # prompt 1 was passed over before: not asked after 2
    log.add("narrative_finished", reason="patient_done")
    assert _answer_red_flags_no(followed, log).narrative["follow_waiting"] is None


def test_no_follow_prompt_before_the_first_turn_or_after_the_story_and_each_language_its_own(
    followed: PackRegistry,
):
    assert _follow(followed, _opening()) is None
    log = _turn(_opening(), 1, [_fact("f1", op.OPENING_ITEM, "ağrı")])
    log.add("narrative_finished", reason="patient_done")
    assert _follow(followed, log) is None
    english = Log()
    english.add("session_started", department_booked=DEPT, language="en")
    english.add("consent_given", scopes=["care"], terms_version="v1")
    english.add("department_set", code=DEPT)
    offered = _follow(followed, _turn(english, 1, [_fact("f1", op.OPENING_ITEM, "pain")]))
    assert offered["text_tr"] == _follow_doc().default[0].translations["en"]


@pytest.mark.parametrize(
    "follow",
    [
        _follow_signed(_follow_doc(), enabled=False),
        _follow_doc(approved=False, signoff=None, approved_sha256=None),
        _follow_signed(_follow_doc()).model_copy(update={"approved_sha256": "0" * 64}),
    ],
    ids=["switched-off", "unsigned", "words-changed"],
)
def test_follow_prompts_need_the_switch_and_a_sign_off_over_exactly_their_words(follow: Any):
    registry = PackRegistry.load(REPO_PACKS)
    registry.use_open_prompts(op.load_open_prompts(SHIPPED), follow)
    assert registry.open_prompts.follow == {}


def test_follow_prompts_need_the_first_open_prompt_and_their_covers_in_the_pack():
    registry = PackRegistry.load(REPO_PACKS)
    stray = op.FollowPrompt(prompt_tr="Başka ne söylemek istersiniz?", covers=("not_an_item",))
    doc = _follow_signed(_follow_doc(departments={DEPT: (stray,)}))
    registry.use_open_prompts(op.load_open_prompts(SHIPPED), doc)
    assert DEPT not in registry.open_prompts.follow
    assert "pediatri" not in registry.open_prompts.follow  # keeps its signed openings (RB-47)
    registry.use_open_prompts(None, doc)
    assert registry.open_prompts.follow == {}


def test_a_follow_prompt_never_covers_the_opening_item():
    with pytest.raises(ValueError, match="chief_complaint"):
        op.FollowPrompt(prompt_tr="Anlatır mısınız?", covers=(op.OPENING_ITEM,))
    with pytest.raises(ValueError):
        op.FollowPromptsFile.model_validate(
            {
                "overlay_version": 1,
                "language": "tr",
                "approved": False,
                "default": [{"prompt_tr": "A?", "covers": ["onset"]}] * 3,
            }
        )
