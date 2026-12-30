"""Pack revision 11 (2026-12-12): the ddx-depth proposal signed on the clinical owner's explicit instruction
("sign all as before"; roles only), the shortened core (C1-C13), the hidden DDx scorer on, and the owner's
two follow-up decisions: the bladder/bowel red flag in beyin_cerrahisi "only with back pain", and the
complaint sets "follow the complaint" into every adult department. See content/packs/SIGNOFF.md."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, ddx
from onvizit_protocols.decision_model import decide, load_tables
from onvizit_protocols.frontier import HISTORY_BLOCK
from onvizit_protocols.narrative_fill import cue_facts_from_narrative, onset_facts_from_narrative
from onvizit_protocols.normalise_tr import normalise_tr

REPO = REPO_PACKS.parent.parent
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
WEIGHTS = REPO / "content" / "ddx" / "weights.yaml"
DDX_PACKS = ("ddx_chest_pain", "ddx_headache", "ddx_abdominal_pain", "ddx_obgyn")
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-12"}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_11(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert re.search(
        r"^\| 11 \| .*`Vivax Teknoloji`, 2026-12-12, on the clinical owner's explicit instruction", text, re.M
    )
    assert re.search(
        r"\*\*Signed \(revision (1[1-9]|2[0-589]|3[0-9]|4[01])\)\.\*\*", text
    )  # revisions 12 to 14 signed on top of it
    section = text[
        text.index("## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 11") :
    ]
    for words in ("only with back pain", "follow the complaint", "question bank", "never shown"):
        assert words in section, words
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    # Roles only: nobody is named for revision 11.
    row = next(line for line in text.splitlines() if line.startswith("| 11 |"))
    assert "ArioMoniri" not in row and "ArioMoniri" not in section


def test_the_proposal_is_signed_and_moved(repo: PackRegistry) -> None:
    assert not (REPO / "content" / "proposals" / "ddx-depth").exists()
    assert repo.unsigned_values() == []
    for name in DDX_PACKS:
        raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
        assert "DRAFT" not in raw and "requires clinical sign-off" not in raw, name
        assert "revision 11" in raw.splitlines()[0], name
    weights = yaml.safe_load(WEIGHTS.read_text(encoding="utf-8"))
    assert weights["status"] == "signed" and weights["signoff"]["revision"] in (11, 12, 13, 23)
    assert weights["signoff"]["on_instruction_of"] == "clinical owner"


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_11_are_signed(repo: PackRegistry, lang: str) -> None:
    section = SIGNOFF.read_text(encoding="utf-8")
    section = section[
        section.index("## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 11") :
    ]
    for path in sorted((REPO_PACKS / "i18n" / lang).glob("*.yaml")):
        raw = path.read_text(encoding="utf-8")
        if "pack revision 11" not in raw.splitlines()[0]:
            continue
        doc = yaml.safe_load(raw)
        assert doc["draft"] is False and doc["signoff"] == ROLE, path
        assert f"`i18n/{lang}/{path.name}`" in section, path
    for name in DDX_PACKS:
        assert (REPO_PACKS / "i18n" / lang / f"{name}.yaml").is_file()
    assert repo.language_status(lang).complete


# --------------------------------------------------------------------------- C12: a shorter core


def test_c12_core_tiers(repo: PackRegistry) -> None:
    pack = repo.pack("dahiliye")
    for item in ("onset_days_count", "pregnancy_confirmed"):
        assert pack.items[item].tier == "T1", item
    for item in ("pain_frequency", "pain_qualities", "high_cholesterol"):
        assert pack.items[item].tier == "T2", item
    # Pack revision 32 (decision 140, P2; test_signoff_r32): alcohol use is asked of every adult.
    assert pack.items["alcohol_use"].tier == "T1"
    assert repo.pack("noroloji").items["dizziness"].tier == "T2"


#: "Shorten the core" (coordinator relay of the owner decision, 2026-12-12): examination-page fields the
#: doctor or nurse fills at the visit, never asked by the booth.
DOCTOR_COMPLETES = (
    # "fall_risk": asked of every adult since pack revision 32 (decision 140, P3; test_signoff_r32).
    "height_cm",
    "weight_kg",
    "blood_group",
    # "family_history": asked since pack revision 23 (sign-off item H7; test_signoff_r23).
    "smoking_years",
    "smoking_per_day",
    "father_blood_group",
    "dc_count",
    "ectopic_count",
    "living_children",
)
SMOKING_ASKED = {"kardiyoloji", "gogus_hastaliklari", "kalp_damar_cerrahisi"}


def test_doctor_completes_fields_are_never_asked(repo: PackRegistry) -> None:
    for dept in repo.departments():
        pack = repo.pack(dept.code)
        for item_id in DOCTOR_COMPLETES:
            if item_id in pack.items:
                assert pack.items[item_id].doctor_completes, (dept.code, item_id)
        if "smoking" in pack.items:
            # Pack revision 32 (decision 140, P1): asked of every adult, not only in SMOKING_ASKED.
            assert not pack.items["smoking"].doctor_completes, dept.code


def test_complaint_discriminators_are_optional(repo: PackRegistry) -> None:
    """The DDx discriminators are optional (asked by the hidden DDx inside the budget); red flags and
    triage-rule inputs keep their tier."""
    pack = repo.pack("kardiyoloji")
    for item_id in (
        "cp_onset_speed",
        "cp_pleuritic",
        "cp_character",
        "cp_radiation",
        "cp_duration",
        "heart_history",
    ):
        assert pack.items[item_id].tier == "T2", item_id
    assert pack.items["cp_trigger"].tier == "T1"  # a YELLOW-rule input
    nor = repo.pack("noroloji")
    for item_id in ("ha_head_injury", "headache_side", "headache_features"):
        assert nor.items[item_id].tier == "T2", item_id
    assert nor.items["ha_progressive"].tier == "T1"  # pack revision 13 (sim review r12 C3 (ii))
    dah = repo.pack("dahiliye")
    for item_id in ("abd_location", "abd_migration", "abd_jaundice"):
        assert dah.items[item_id].tier == "T2", item_id
    for item_id in ("abd_vomiting", "abd_no_stool_gas"):  # YELLOW-rule inputs
        assert dah.items[item_id].tier == "T1", item_id


def test_question_budgets_are_signed(repo: PackRegistry) -> None:
    for dept in repo.departments():
        budget = repo.pack(dept.code).budget
        assert budget.max_questions_plain is not None and budget.max_questions_plain.value == 20
        assert budget.max_questions_complaint is not None and budget.max_questions_complaint.value == 25


# --------------------------------------------------------------------------- owner decision: back pain


def test_bladder_bowel_red_flag_only_with_back_or_leg_pain(repo: PackRegistry) -> None:
    for dept in ("beyin_cerrahisi", "ortopedi"):
        item = repo.pack(dept).items["bladder_bowel_change"]
        assert item.red_flag and item.module is not None, dept
        rules = {r.id for r in repo.pack(dept).red_rules}
        assert "r_bladder_bowel_change" in rules
    opener = next(t for t in repo.pack("beyin_cerrahisi").triggers if t.id == "t_back_pain_screen")
    assert {p.contains for p in opener.when.any_ or []} == {"bel", "sag_bacak", "sol_bacak"}
    back = next(t for t in repo.pack("ortopedi").triggers if t.id == "t_back_pain")
    assert {(p.item, p.eq or p.contains) for p in back.when.any_ or []} == {
        ("pain_location", "back"),
        ("pain_sites", "bel"),
    }


# --------------------------------------------------------------------------- owner decision: complaints


def test_complaint_items_live_in_their_sets_and_are_asked_at_home(repo: PackRegistry) -> None:
    home = {
        "chest_pain_present": {"kardiyoloji"},
        "headache_present": {"noroloji"},
        "abdominal_pain": {"dahiliye", "gastroenteroloji", "genel_cerrahi"},
    }
    for d in repo.departments():
        if d.code == "pediatri":
            continue
        pack = repo.pack(d.code)
        for item, where in home.items():
            assert pack.items[item].tier == "T0"
            assert (pack.items[item].module is None) == (d.code in where), (d.code, item)


def _specs(pack: Any) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
            "kind": it.kind,
        }
        for i, it in pack.items.items()
    ]


def _session(
    engine: SessionEngine, dept: str, story: str, answers: dict[str, Any], steps: int = 40
) -> tuple[list[str], Any]:
    """The booth's lanes on a typed story: the rules-only story fill, the DDx scorer, then the decision
    model, every told fact confirmed at the end check."""
    pack = engine.registry.pack(dept)
    table = load_tables(REPO / "content" / "decision")[dept]
    model = ddx.load_model(WEIGHTS)
    text = normalise_tr(story)
    found = [
        f
        for f in cue_facts_from_narrative(text, _specs(pack)) + onset_facts_from_narrative(text)
        if f[0] in pack.items
    ]
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": a, "end": b}]}
            for n, (i, v, a, b) in enumerate(found)
        ],
    )
    asked: list[str] = []
    for _ in range(200):
        state = engine.replay(log.events)
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
            continue
        if state.screen != "question" or len(asked) >= steps:
            return asked, state
        # The booth's DDx log steps (BoothService.ddx_steps).
        told = ddx.told_to_check(model, pack, state)
        if told is not None:
            log.add("told_check_requested", item_id=told)
            continue
        if not state.finish_early and ddx.settled(model, pack, state):
            log.add("finish_early_requested", reason="ddx")
            continue
        pick = ddx.choose(model, pack, state) or decide(table, pack, state, text=text).item_id
        item = engine.choose_next(state, pick)
        assert item is not None
        asked.append(item)
        it = pack.items[item]
        default = {"yes_no": "no", "number": it.min or 1, "scale": it.min or 1}.get(it.kind)
        if default is None:
            default = (
                [it.options[-1].code]
                if it.kind == "multi_choice"
                else (it.options[0].code if it.options else "metin")
            )
        told = {f["item_id"]: f["value"] for f in state.pending_confirmations}
        if item in told:  # a told fact put as a check: the patient confirms what they told
            default = told[item]
        log.answer(item, answers.get(item, {"age_years": 45, "sex": "erkek"}.get(item, default)))
    return asked, engine.replay(log.events)


def test_owner_story_basim_catliyo_in_beyin_cerrahisi(engine: SessionEngine) -> None:
    """The live-booth case: "basim catliyo" in beyin_cerrahisi opened no headache question and was asked
    the back-pain bladder/bowel red flag. Now the told headache is checked first, its red flags follow,
    the hidden differential picks the headache questions, and the back-pain red flag is never asked."""
    asked, state = _session(
        engine, "beyin_cerrahisi", "basim catliyo, 3 gündür, ateşim de var", {"headache_present": "yes"}
    )
    # (Since the body-site reader, "çatlıyor" also tells the head as the pain site, checked first too.)
    assert "headache_present" in asked[:2]
    assert {"ha_thunderclap", "ha_fever_stiff_neck"} <= set(asked[:7])
    assert "bladder_bowel_change" not in asked and "bladder_bowel_change" not in state.active_items
    # The optional room inside the 25-question budget goes to the headache discriminators.
    assert sum(i.startswith("ha_") for i in asked[:25]) >= 8
    told = {f["item_id"] for f in state.pending_confirmations}
    assert "ha_fever" in told or state.answers.get("ha_fever", {}).get("value") == "yes"


def test_back_pain_in_beyin_cerrahisi_still_asks_the_red_flag(engine: SessionEngine) -> None:
    asked, state = _session(
        engine,
        "beyin_cerrahisi",
        "belim çok ağrıyor, bacağıma vuruyor",
        {"pain_present": "yes", "pain_sites": ["bel"]},
    )
    assert "bladder_bowel_change" in asked
    assert asked.index("bladder_bowel_change") < asked.index("previous_surgery")


def test_a_chest_pain_story_in_dermatoloji_opens_the_chest_pain_red_flags(engine: SessionEngine) -> None:
    asked, _ = _session(engine, "dermatoloji", "göğsüm sıkışıyor", {"chest_pain_present": "yes"}, steps=8)
    assert asked[0] == "chest_pain_present" and "cp_abrupt_tearing" in asked


def test_the_scorer_picks_across_tiers_after_red_flags(engine: SessionEngine, repo: PackRegistry) -> None:
    asked, _ = _session(engine, "dahiliye", "karnım ağrıyor, iki gündür", {"abdominal_pain": "yes"})
    pack = repo.pack("dahiliye")
    flags = [i for i in asked if pack.items[i].red_flag]
    first_targeted = next(i for i in asked if i.startswith("abd_") and not pack.items[i].red_flag)
    assert all(asked.index(f) < asked.index(first_targeted) for f in flags)
    # A T2 discriminator comes before a remaining T1 core question.
    t2_before = [i for i in asked[: asked.index("previous_surgery")] if pack.items[i].tier == "T2"]
    assert t2_before


def test_unasked_items_never_count_and_replay_is_equal(engine: SessionEngine) -> None:
    """P9: an item not asked adds nothing to the differential; P15: the same log replays the same."""
    model = ddx.load_model(WEIGHTS)
    assert ddx.scores(model, {"chest_pain_present": "yes"}) == ddx.scores(
        model, {"chest_pain_present": "yes", "cp_pleuritic": "unknown"}
    )
    _, a = _session(
        engine, "kardiyoloji", "merdiven çıkarken göğsüm sıkışıyor", {"chest_pain_present": "yes"}
    )
    _, b = _session(
        engine, "kardiyoloji", "merdiven çıkarken göğsüm sıkışıyor", {"chest_pain_present": "yes"}
    )
    assert a.answers == b.answers


def test_weights_hash_is_stable(repo: PackRegistry) -> None:
    raw = Path(WEIGHTS).read_bytes()
    import hashlib

    assert ddx.load_model(WEIGHTS).sha256 == hashlib.sha256(raw).hexdigest()


# --------------------------------------------------------------------------- shorten the core (budget)

EXERTIONAL = "merdiven çıkarken göğsüm sıkışıyor, dinlenince geçiyor"


@pytest.mark.parametrize(
    ("dept", "story", "answers"),
    [
        (
            "beyin_cerrahisi",
            "basim catliyo, 3 gündür, ateşim de var",
            {"headache_present": "yes", "ha_fever": "yes"},
        ),
        ("kardiyoloji", EXERTIONAL, {"chest_pain_present": "yes"}),
        ("dahiliye", "karnım ağrıyor, iki gündür, sağ altta", {"abdominal_pain": "yes"}),
        ("noroloji", "basim agriyor, bir haftadir", {"headache_present": "yes"}),
    ],
)
def test_complaint_sessions_stay_within_the_budget(
    engine: SessionEngine, dept: str, story: str, answers: dict
) -> None:
    asked, state = _session(engine, dept, story, answers, steps=60)
    assert state.screen in {"summary", "red"}
    # Pack revision 12: a told fact put as a check is not a question against the budget (it was before).
    # Pack revision 23: the family block is asked last, on top of the budget (``HISTORY_BLOCK``).
    block = sum(1 for i in asked if i in HISTORY_BLOCK)
    assert state.questions_answered - block <= 25, asked
    assert len(asked) - block <= 25 + len(state.answers) - state.questions_answered, asked


def test_a_told_fact_the_ddx_needs_is_checked_at_once(engine: SessionEngine) -> None:
    """ "merdiven çıkarken ... dinlenince geçiyor": the told trigger and relief are put to the patient as a
    check right after the red flags and core, not held to the end check; they count once confirmed."""
    asked, state = _session(engine, "kardiyoloji", EXERTIONAL, {"chest_pain_present": "yes"}, steps=60)
    assert "cp_trigger" in asked and asked.index("cp_trigger") < 15
    assert state.answers["cp_trigger"]["value"] == "exertion"


def test_the_settled_differential_ends_the_optional_questions(engine: SessionEngine) -> None:
    """Exertional pain relieved by rest, confirmed: stable angina leads well; the optional
    discriminators stop and only the required questions follow (T0/T1 and red flags still asked)."""
    pack = engine.registry.pack("kardiyoloji")
    # Sim review r16 M7: an episode of minutes (a fleeting pain of seconds moves the differential away).
    # Decision 218: an old pain ("months"): an exertional pain begun in the last days is RED by itself.
    answers = {"chest_pain_present": "yes", "cp_duration": 5, "cp_radiation": "none", "onset": "months"}
    asked, state = _session(engine, "kardiyoloji", EXERTIONAL, answers, steps=60)
    # Settled (finish_early by the scorer) or the budget left no optional question: either way none.
    after_trigger = asked[asked.index("cp_relief_rest") + 1 :]
    # Sim review r16 M7: except the core descriptors of exertional pain relieved by rest (where the pain
    # goes, how long an episode lasts), asked before the stop. Pack revision 15: they are protected for this
    # pattern (item 3), and the worst severity is an asked item of its own (item 12).
    core = {"cp_radiation", "cp_duration"}
    kept = core | {"severity_worst"}
    assert core <= set(after_trigger), after_trigger
    assert all(pack.items[i].tier != "T2" or pack.items[i].red_flag or i in kept for i in after_trigger), (
        after_trigger
    )
    for flag in ("cp_rest_20min", "cp_cold_sweat", "cp_abrupt_tearing", "cp_crescendo", "syncope"):
        assert flag in asked


def test_settled_never_while_a_red_flag_is_open(engine: SessionEngine) -> None:
    model = ddx.load_model(WEIGHTS)
    pack = engine.registry.pack("kardiyoloji")
    log = Log()
    log.add("session_started", department_booked="kardiyoloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kardiyoloji")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add("facts_extracted", text_ref="t1", source="typed", facts=[])
    log.add("narrative_finished", reason="patient_done")
    for item, value in (("chest_pain_present", "yes"), ("cp_trigger", "exertion"), ("cp_relief_rest", "yes")):
        log.answer(item, value)
    state = engine.replay(log.events)
    assert any(pack.items[i].red_flag for i in state.eligible)
    assert not ddx.settled(model, pack, state)
    assert ddx.told_to_check(model, pack, state) is None


def test_settled_once_the_differential_is_separated(engine: SessionEngine) -> None:
    """The adaptive stop itself: confirmed exertional pain relieved by rest, with room for optional
    questions, settles the differential (an optional item still eligible)."""
    model = ddx.load_model(WEIGHTS)
    pack = engine.registry.pack("kardiyoloji")
    log = Log()
    log.add("session_started", department_booked="kardiyoloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kardiyoloji")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    told = [("chief_complaint", "merdivende göğsüm sıkışıyor"), ("onset", "months")]
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 5}]}
            for n, (i, v) in enumerate(told)
        ],
    )
    log.add("narrative_finished", reason="patient_done")
    no = ("cp_rest_20min", "cp_cold_sweat", "syncope", "cp_abrupt_tearing", "cp_crescendo", "cp_breathless")
    for item, value in [
        ("chest_pain_present", "yes"),
        *((i, "no") for i in no),
        ("severe_bleeding", "no"),
        ("cp_trigger", "exertion"),
        ("cp_relief_rest", "yes"),
        ("age_years", 58),
        ("sex", "erkek"),
        ("severity", 5),
        ("allergies", "no"),
        ("current_medicines", "no"),
    ]:
        log.answer(item, value)
    state = engine.replay(log.events)
    assert not any(pack.items[i].red_flag for i in state.eligible)
    assert any(pack.items[i].tier == "T2" for i in state.eligible)
    # Sim review r16 M7: not before the core descriptors of exertional pain relieved by rest.
    assert not ddx.settled(model, pack, state)
    # Once they are answered the optional questions end: settled, or (as here, at the 25-question
    # budget) no optional question is left to stop.
    log.answer("cp_radiation", "none")
    log.answer("cp_duration", 5)
    state = engine.replay(log.events)
    optional = [i for i in state.eligible if pack.items[i].tier == "T2"]
    assert not optional or ddx.settled(model, pack, state), optional
    # The adaptive stop itself, where the core rule does not apply (exertion and rest both):
    log = Log()
    log.add("session_started", department_booked="kardiyoloji", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kardiyoloji")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 5}]}
            for n, (i, v) in enumerate(told)
        ],
    )
    log.add("narrative_finished", reason="patient_done")
    for item, value in [
        ("chest_pain_present", "yes"),
        *((i, "no") for i in no),
        # Pack revision 15 (item 4): no bleeding question without a context.
        ("cp_trigger", "both"),
        ("cp_relief_rest", "yes"),
        # Pack revision 17 (item 2): leg swelling is required (T1) in cardiology.
        ("leg_swelling", "no"),
        ("age_years", 58),
        ("sex", "erkek"),
        ("severity", 5),
        # Pack revision 15 (item 12): the worst severity is a follow-up, asked before the stop.
        ("severity_worst", 6),
        ("allergies", "no"),
        ("current_medicines", "no"),
    ]:
        log.answer(item, value)
    state = engine.replay(log.events)
    # Pack revision 17 (item 2) took the 25-question budget with leg swelling (T1); pack revision 32 (decision
    # 141) moved smoking, asked here, outside the budget, so the room is back: optional questions are eligible
    # and the adaptive stop settles them, as before revision 17.
    assert any(pack.items[i].tier == "T2" for i in state.eligible)
    assert ddx.settled(model, pack, state)
