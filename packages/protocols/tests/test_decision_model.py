"""Bayesian expected-information-gain question selector over a hidden differential.

The decision model only ORDERS questions: its pick is always a member of the engine's candidate
slice (P3), red flags and urgent mentions come first, and it never touches triage (P1, P2).
"""

from __future__ import annotations

import copy
import math
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
import yaml
from hypothesis import given, settings
from hypothesis import strategies as st
from test_signoff_r33 import TABLE_VERSIONS as R33_TABLE_VERSIONS

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.decision_model import (
    STATUS,
    DecisionError,
    Evidence,
    choose,
    decide,
    entropy,
    expected_information_gain,
    load_tables,
    match_alerts,
    match_cues,
    parse_table,
    posterior,
    settled,
    validate_table,
)

REPO_PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
DECISION_DIR = REPO_PACKS.parent / "decision"
OWNER_NARRATIVE = "göğsümde yokuş çıkarken sıkışma oluyor, birkaç aydır, dinlenince geçiyor"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def tables() -> dict[str, Any]:
    return load_tables(DECISION_DIR)


def raw(dept: str = "kardiyoloji") -> dict[str, Any]:
    data: dict[str, Any] = yaml.safe_load((DECISION_DIR / f"{dept}.yaml").read_text(encoding="utf-8"))
    return copy.deepcopy(data)


# --------------------------------------------------------------------------- content


def test_every_department_has_a_valid_signed_table(repo, tables):
    codes = {d.code for d in repo.departments()}
    assert codes <= set(tables), sorted(codes - set(tables))
    for code, table in tables.items():
        assert table.status == STATUS == "signed", code
        assert table.sources, code
        assert len(table.hypotheses) >= 2, code
        assert math.isclose(sum(h.prior for h in table.hypotheses), 1.0, abs_tol=1e-6), code
        assert validate_table(table, repo.pack(code)) == [], code


#: Tables changed in pack revision 33 (decision 160): told-flag alert rows, the new items' likelihoods.
R33_TABLES = frozenset(R33_TABLE_VERSIONS)
#: Tables changed in pack revision 9 (2026-12-12): A1, A2, B3 kardiyoloji; R7-1, D1 noroloji; R7-2 ortopedi.
REVISION_9_TABLES = {"kardiyoloji", "noroloji", "ortopedi"}
#: Tables changed in pack revision 11 (2026-12-12, ddx-depth C12 covers and implies).
REVISION_11_TABLES = {"kardiyoloji", "dahiliye", "gastroenteroloji", "genel_cerrahi"}
#: Pack revision 13 (sim review r12 M7 and the joint-swelling item): likelihood rows added.
REVISION_13_TABLES = {"dermatoloji", "ortopedi"}


def test_every_table_carries_the_clinician_signoff_of_revision_7(tables):
    """Signed by the clinician, recorded by Vivax Teknoloji on the clinical owner's instruction
    (content/packs/SIGNOFF.md, revision 7, or revision 9 for the tables it changed); no person's name is
    recorded on their behalf."""
    files = sorted(p.stem for p in DECISION_DIR.glob("*.yaml"))
    assert files == sorted(tables) and len(files) == 26
    for code, table in tables.items():
        r9 = code in REVISION_9_TABLES
        revision = 11 if code in REVISION_11_TABLES else 9 if r9 else 7
        revision = 13 if code in REVISION_13_TABLES else revision
        revision = 15 if code == "dermatoloji" else revision  # revision 15: skin_appearance split (item 20)
        # revision 16: implies (item 5) and gradual-onset deny cues (item 18)
        revision = 16 if code in {"dahiliye", "kardiyoloji", "noroloji", "beyin_cerrahisi"} else revision
        # revision 17: alert cues (items 3, 5, 6) and implies (item 16)
        r17 = {"dahiliye", "kardiyoloji", "noroloji", "kadin_dogum", "ortopedi"}
        revision = 17 if code in r17 else revision
        # revision 18: alert cues (item 2) and the limb question's yes codes (item 6)
        revision = 18 if code in {"kardiyoloji", "ortopedi"} else revision
        # revision 19: dialect alert cues (item 5), stone cues (item 4) and covers (item 11)
        revision = 19 if code in {"dahiliye", "ortopedi", "uroloji"} else revision
        # revision 20: the obstetric alert rows (item 1) and the reliever alert row (item 2)
        revision = 20 if code in {"kadin_dogum", "gogus_hastaliklari"} else revision
        # revision 21: fluid-leak cues and the movement row's story conditions; the second reliever row
        revision = 21 if code in {"kadin_dogum", "gogus_hastaliklari"} else revision
        # revision 22: the reduced-urine, speech-limiting breath and urology history rows; P1-P5 cues
        revision = 22 if code in {"dahiliye", "gogus_hastaliklari", "kadin_dogum", "uroloji"} else revision
        # revision 25: the uroloji cover of the pain score by the severity removed (decision 117)
        revision = 25 if code == "uroloji" else revision
        # revision 33: told-flag alert rows and the new items' likelihoods (decision 160; test_signoff_r33)
        revision = 33 if code in R33_TABLES else revision
        # revision 38: the tears cue names child_dry_mouth (decision 201; test_signoff_r38)
        revision = 38 if code == "pediatri" else revision
        # revision 39: the goz sudden vision loss cue "gorme kayb" (owner decision 195); the goz table of
        # revisions 33 and 39 combined at integration (0.1.3) carries revision 39's signature
        revision = 39 if code == "goz_hastaliklari" else revision
        want = {
            "role": "clinician",
            "recorded_by": "Vivax Teknoloji",
            "on_instruction_of": "clinical owner",
            "at": {
                7: "2026-12-11",
                13: "2026-12-13",
                15: "2026-12-14",
                16: "2026-12-15",
                17: "2026-12-15",
                18: "2026-12-16",
                19: "2026-12-18",
                20: "2026-12-19",
                21: "2026-12-19",
                22: "2026-12-19",
                25: "2026-12-21",
                33: "2026-12-23",
                38: "2026-12-23",
                39: "2026-12-23",
            }.get(revision, "2026-12-12"),
            "revision": revision,
        }
        if revision == 33:
            want["decision"] = 160
        if revision == 38:
            want["decision"] = 201
        if revision == 39:
            want["decision"] = 195
        assert table.signoff == want, code
        text = (DECISION_DIR / f"{code}.yaml").read_text(encoding="utf-8")
        assert "AWAIT" not in text and "DRAFT" not in text and "pending clinical review" not in text, code
    readme = (DECISION_DIR / "README.md").read_text(encoding="utf-8")
    assert "draft pending clinical review" not in readme and "revision 7" in readme


def test_the_named_departments_have_a_real_differential(tables):
    for code in ("kardiyoloji", "noroloji", "dahiliye", "genel_cerrahi", "kulak_burun_bogaz"):
        assert len(tables[code].hypotheses) >= 4, code
        assert len(tables[code].items) >= 6, code


def test_tables_never_carry_patient_text(tables):
    """Hypothesis ids are codes; nothing in a table is shown or spoken to the patient."""
    for table in tables.values():
        for h in table.hypotheses:
            assert h.id.isidentifier() and h.id.islower()


def test_validation_names_unknown_items_options_and_bad_probabilities(repo):
    data = raw()
    data["likelihoods"]["no_such_item"] = {"p_yes": {"default": 0.5}}
    data["likelihoods"]["cp_radiation"]["outcomes"] = [
        "left_arm",
        "right_arm",
        "both_arms",
        "elbow",
        "back",
        "none",
    ]
    data["likelihoods"]["palpitations"]["p_yes"]["arrhythmia"] = 1.4
    with pytest.raises(DecisionError, match="p_yes"):
        parse_table(data)
    data["likelihoods"]["palpitations"]["p_yes"]["arrhythmia"] = 0.8
    errors = validate_table(parse_table(data), repo.pack("kardiyoloji"))
    assert any("no_such_item" in e for e in errors)
    assert any("elbow" in e for e in errors)


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (lambda d: d.update(status="approved"), "status"),
        (lambda d: d.update(status="draft — pending clinical review"), "status"),
        (lambda d: d.pop("signoff"), "signoff"),
        (lambda d: d["signoff"].pop("role"), "signoff"),
        (lambda d: d["signoff"].update(at=""), "signoff"),
        (lambda d: d.update(sources=[]), "sources"),
        (lambda d: d["hypotheses"].append(dict(d["hypotheses"][0])), "duplicate"),
        (lambda d: d["hypotheses"][0].update(prior=0), "prior"),
        (lambda d: d["likelihoods"]["cp_trigger"]["p"].update(ghost=[0.25] * 4), "ghost"),
        (lambda d: d["likelihoods"]["cp_trigger"]["p"].pop("default"), "default"),
        (lambda d: d["likelihoods"]["cp_trigger"]["p"].update(default=[0.5, 0.5]), "length"),
        (lambda d: d["likelihoods"]["cp_trigger"].pop("outcomes"), "kind"),
    ],
)
def test_malformed_tables_are_refused(mutate, message):
    data = raw()
    mutate(data)
    with pytest.raises(DecisionError, match=message):
        parse_table(data)


def test_a_table_for_another_department_or_kind_mismatch_fails_validation(repo):
    table = parse_table(raw())
    assert any("department" in e for e in validate_table(table, repo.pack("noroloji")))
    data = raw()
    data["likelihoods"]["severity"] = {"p_yes": {"default": 0.5}}  # severity is a scale, not yes/no
    assert any("severity" in e for e in validate_table(parse_table(data), repo.pack("kardiyoloji")))


def test_load_tables_refuses_a_file_whose_name_is_not_its_department(tmp_path):
    data = raw()
    (tmp_path / "other.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    with pytest.raises(DecisionError, match="file name"):
        load_tables(tmp_path)
    assert load_tables(tmp_path / "missing") == {}


# --------------------------------------------------------------------------- inference


def test_entropy_and_posterior_are_proper(tables):
    t = tables["kardiyoloji"]
    prior = posterior(t, Evidence())
    assert math.isclose(sum(prior.values()), 1.0)
    assert entropy({"a": 1.0}) == 0.0
    assert math.isclose(entropy({"a": 0.5, "b": 0.5}), 1.0)


def test_answers_move_the_differential_the_clinically_expected_way(tables):
    t = tables["kardiyoloji"]
    base = posterior(t, Evidence(answers={"chest_pain_present": "yes"}))
    exertional = posterior(t, Evidence(answers={"chest_pain_present": "yes", "cp_trigger": "exertion"}))
    at_rest = posterior(t, Evidence(answers={"chest_pain_present": "yes", "cp_rest_20min": "yes"}))
    assert exertional["stable_angina"] > base["stable_angina"]
    assert at_rest["acs"] > base["acs"]
    # Unknown, not understood, malformed and free-text values never update anything.
    same = posterior(
        t, Evidence(answers={"syncope": "unknown", "age_years": "x", "chief_complaint": "ağrı", "nope": 1})
    )
    assert same == posterior(t, Evidence())


def test_every_likelihood_kind_updates(tables):
    t = tables["kardiyoloji"]
    prior = posterior(t, Evidence())
    for answers in (
        {"age_years": 72},
        {"cp_character": ["pressure"]},
        {"cp_character": ["none"]},
        {"heart_history": ["heart_attack", "diabetes"]},
        {"smoking": "current"},
    ):
        assert posterior(t, Evidence(answers=answers)) != prior, answers


def test_pending_facts_count_as_evidence_for_ordering_only(tables):
    t = tables["kardiyoloji"]
    with_fact = posterior(t, Evidence(facts={"cp_trigger": "exertion"}))
    assert with_fact == posterior(t, Evidence(answers={"cp_trigger": "exertion"}))


def test_information_gain_is_nonnegative_and_zero_for_unmodelled_items(tables):
    t = tables["kardiyoloji"]
    post = posterior(t, Evidence(answers={"chest_pain_present": "yes"}))
    for item in t.items:
        assert expected_information_gain(t, post, item) >= 0.0
    assert expected_information_gain(t, post, "blood_group") == 0.0
    assert expected_information_gain(t, {"stable_angina": 1.0}, "cp_trigger") == 0.0


def test_narrative_cues_and_negation():
    t = parse_table(raw())
    assert "stable_angina" in match_cues(t, OWNER_NARRATIVE)
    assert match_cues(t, "") == frozenset()
    assert "arrhythmia" in match_cues(t, "kalbim çok hızlı çarpıyor")
    assert "arrhythmia" not in match_cues(t, "çarpıntı yok")


def test_plan_hypotheses_boost_known_ids_and_ignore_unknown_ones(tables):
    t = tables["kardiyoloji"]
    plain = posterior(t, Evidence())
    boosted = posterior(t, Evidence(plan_hypotheses=("Stabil angina pektoris", "uydurma hipotez")))
    assert boosted["stable_angina"] > plain["stable_angina"]
    assert posterior(t, Evidence(plan_hypotheses=("uydurma hipotez", 7))) == plain  # type: ignore[arg-type]


# --------------------------------------------------------------------------- choice


def test_the_pick_is_always_in_the_slice_and_red_flags_come_first(tables, repo):
    t = tables["kardiyoloji"]
    pack = repo.pack("kardiyoloji")
    slice_ids = ["severe_bleeding", "cp_rest_20min", "cp_cold_sweat", "syncope", "age_years", "sex"]
    ev = Evidence(answers={"chest_pain_present": "yes"}, text=OWNER_NARRATIVE)
    choice = choose(t, slice_ids, ev, priority=frozenset(i for i in slice_ids if pack.items[i].red_flag))
    assert choice.item_id in {"cp_rest_20min", "cp_cold_sweat", "cp_breathless", "cp_crescendo"}
    assert [r.item_id for r in choice.ranked[:3]] != ["severe_bleeding"] * 3
    assert {r.item_id for r in choice.ranked[:4]} == {
        "severe_bleeding",
        "cp_rest_20min",
        "cp_cold_sweat",
        "syncope",
    }
    # Owner decision 2026-12-12 ("the DDx must never be shown"): the stored trace names the model and
    # the signed table only; never a hypothesis, posterior or information gain.
    assert choice.trace() == {"model": "decision.v1", "table": t.ref}


def test_no_informative_candidate_defers_to_the_next_lane(tables):
    t = tables["kardiyoloji"]
    choice = choose(t, ["allergies", "current_medicines"], Evidence())
    assert choice.item_id is None
    assert choose(t, [], Evidence()).item_id is None
    # A red flag is always picked by the decision model, informative or not.
    assert choose(t, ["severe_bleeding"], Evidence(), priority=frozenset({"severe_bleeding"})).item_id == (
        "severe_bleeding"
    )


def test_cost_penalty_breaks_near_ties_towards_cheaper_questions(tables):
    t = tables["kardiyoloji"]
    ev = Evidence(answers={"chest_pain_present": "yes"})
    cheap = choose(
        t, ["cp_radiation", "cp_character"], ev, costs={"cp_radiation": 12.0, "cp_character": 600.0}
    )
    assert cheap.item_id == "cp_radiation"


@settings(max_examples=60, deadline=None)
@given(st.lists(st.sampled_from(sorted(parse_table(raw()).items) + ["blood_group", "ghost"]), unique=True))
def test_property_pick_is_a_member_of_the_slice(slice_ids):
    t = parse_table(raw())
    choice = choose(t, slice_ids, Evidence(answers={"chest_pain_present": "yes"}))
    assert choice.item_id is None or choice.item_id in slice_ids
    again = choose(t, slice_ids, Evidence(answers={"chest_pain_present": "yes"}))
    assert again == choice  # deterministic


def test_selection_is_fast(tables):
    t = tables["kardiyoloji"]
    slice_ids = sorted(t.items)
    ev = Evidence(answers={"chest_pain_present": "yes", "age_years": 61}, text=OWNER_NARRATIVE)
    choose(t, slice_ids, ev)
    started = time.perf_counter()
    for _ in range(20):
        choose(t, slice_ids, ev)
    assert (time.perf_counter() - started) / 20 < 0.005


# --------------------------------------------------------------------------- engine state


T0 = datetime(2026, 12, 11, 9, 0, tzinfo=UTC)


def log(*events: dict[str, Any]) -> list[dict[str, Any]]:
    out = []
    for n, e in enumerate(events, start=1):
        out.append({"seq": n, "at": (T0 + timedelta(seconds=10 * n)).isoformat(), **e})
    return out


def owner_session(*extra: dict[str, Any]) -> list[dict[str, Any]]:
    facts = [
        {"fact_id": "f1", "item_id": "chest_pain_present", "value": "yes"},
        {"fact_id": "f2", "item_id": "onset", "value": "months"},
        {"fact_id": "f3", "item_id": "cp_trigger", "value": "exertion"},
    ]
    return log(
        {"type": "session_started", "language": "tr"},
        {"type": "consent_given", "scopes": ["health_data_processing", "care"], "terms_version": "t"},
        {"type": "department_set", "code": "kardiyoloji"},
        {"type": "narrative_submitted", "text_ref": "n1", "source": "typed"},
        {"type": "facts_extracted", "facts": facts, "text_ref": "n1"},
        *extra,
    )


def test_decide_on_the_owner_story_asks_chest_pain_follow_ups_not_onset(tables, repo):
    engine = SessionEngine(repo)
    t, pack = tables["kardiyoloji"], repo.pack("kardiyoloji")
    state = engine.replay(owner_session())
    first = decide(t, pack, state, text=OWNER_NARRATIVE)
    assert first.item_id == "chest_pain_present"  # the urgent mention is asked directly, first
    state = engine.replay(
        owner_session(
            {"type": "question_presented", "item_id": "chest_pain_present"},
            {"type": "answer_recorded", "item_id": "chest_pain_present", "value": "yes"},
        )
    )
    choice = decide(t, pack, state, text=OWNER_NARRATIVE)
    assert choice.item_id in {"cp_rest_20min", "cp_cold_sweat", "cp_breathless", "cp_crescendo"}
    top3 = [r.item_id for r in choice.ranked[:3]]
    assert "onset" not in top3 and "severe_bleeding" not in top3
    assert "onset" in state.deferred  # given in the story: never asked again


def test_settled_only_drops_t2_items_no_rule_reads(tables, repo):
    engine = SessionEngine(repo)
    t, pack = tables["kardiyoloji"], repo.pack("kardiyoloji")
    state = engine.replay(owner_session())
    assert not settled(t, pack, state)  # T0/T1 items are still eligible
    assert not settled(t, pack, state.model_copy(update={"eligible": []}))
    # alcohol_use is T1 since pack revision 32 (decision 140): high_cholesterol is the T2 item here.
    only_t2 = state.model_copy(update={"eligible": ["high_cholesterol", "smoking_years"]})
    assert settled(t, pack, only_t2)
    # cp_trigger is read by a YELLOW rule: never dropped by the decision model.
    assert not settled(t, pack, state.model_copy(update={"eligible": ["blood_group", "cp_trigger"]}))
    informative = state.model_copy(update={"eligible": ["cp_radiation", "cp_character"]})
    assert not settled(t, pack, informative, text="")


def test_alerts_match_red_flag_mentions_only(tables, repo):
    t = tables["kardiyoloji"]
    assert match_alerts(t, OWNER_NARRATIVE) == ()
    hits = match_alerts(t, "Göğsüm sıkışıyor, soğuk soğuk terliyorum")
    # Pack revision 18 (sign-off item 2): the cold sweat names its own red flag (test_signoff_r18).
    assert "cp_cold_sweat" in hits
    engine = SessionEngine(repo)
    for table in tables.values():
        urgent = engine.urgent_items(repo.pack(table.department))
        for alert in table.alerts:
            assert set(alert.items) <= urgent, (table.department, alert.items)


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        # Melena in the patient's words (sim review 2026-12-11, C5).
        ("gastroenteroloji", "dışkım kömür gibi kapkaraydı", "blood_vomit_stool"),
        ("gastroenteroloji", "kara dışkı yaptım", "blood_vomit_stool"),
        ("gastroenteroloji", "simsiyah oldu tuvaletim", "blood_vomit_stool"),
        ("gastroenteroloji", "siyah kaka yapıyorum", "blood_vomit_stool"),
        ("dahiliye", "kapkara bir dışkı", "blood_vomit_stool"),
        ("dahiliye", "komur gibi kara", "blood_vomit_stool"),
        ("dahiliye", "kara diski var", "blood_vomit_stool"),
        ("dahiliye", "simsiyah", "blood_vomit_stool"),
        ("dahiliye", "siyah kaka", "blood_vomit_stool"),
        # One-sided weakness, told in the past tense.
        ("noroloji", "sabah sağ elim tutmadı", "sudden_one_side_weakness"),
        ("noroloji", "kolumu kaldıramadım tutamadım", "sudden_one_side_weakness"),
        ("noroloji", "bardağı düşürdüm", "sudden_one_side_weakness"),
        ("noroloji", "yüzüm kaydı gibi oldu", "sudden_one_side_weakness"),
        # Speech.
        ("noroloji", "peltek konuşuyordum", "sudden_speech_difficulty"),
        ("noroloji", "dilim ağırlaştı", "sudden_speech_difficulty"),
        ("noroloji", "konuşmam bozuldu", "sudden_speech_difficulty"),
    ],
)
def test_story_red_flag_cues_in_the_patients_words(tables, dept, text, item):
    assert item in match_alerts(tables[dept], text)


def test_decision_tables_live_beside_the_packs():
    assert Path(DECISION_DIR).is_dir()
