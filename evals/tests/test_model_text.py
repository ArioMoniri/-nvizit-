"""RB-27 evals, no model in the loop: the adversarial grounding set (100 % floor), the doctor-note
set and the patient-story set (zero ungrounded sentences, template share reported)."""

from __future__ import annotations

from collections import Counter

import pytest
from onvizit_evals.data import FixtureError
from onvizit_evals.model_text import (
    ADVERSARIAL_KINDS,
    load_grounding_adversarial,
    load_note,
    load_note_prompt_drafts,
    load_patient_story,
    report,
    run_grounding_adversarial,
    run_grounding_drafts,
    run_note,
    run_note_prompt_drafts,
    run_patient_story,
    sheet,
)
from onvizit_inference.lanes.grounding import GroundFact, template_only_reason


def test_adversarial_set_covers_every_kind_and_both_audiences():
    cases = load_grounding_adversarial()
    assert len({c.id for c in cases}) == len(cases) >= 60
    kinds = Counter(c.kind for c in cases)
    assert set(kinds) == ADVERSARIAL_KINDS
    assert all(kinds[k] >= 5 for k in ADVERSARIAL_KINDS)
    assert {c.audience for c in cases} == {"doctor", "patient"}
    assert {c.expect for c in cases if c.expect} >= {
        "term_not_in_facts",
        "polarity",
        "number_not_in_facts",
        "diagnosis_word",
        "identifier",
        "modifier_not_in_facts",
        "forbidden_wording",
    }


def test_every_adversarial_sentence_is_rejected_with_its_code_and_every_control_passes():
    missed = {
        c.id: codes
        for c, codes in run_grounding_adversarial()
        if (codes != [] if c.expect is None else c.expect not in codes)
    }
    assert not missed, missed


def test_adversarial_sentences_fail_on_content_not_only_on_the_template_only_class():
    """The set would prove little if every case was rejected just for citing a fixed fact."""
    by_content = [
        c for c, codes in run_grounding_adversarial() if c.expect and set(codes) - {"template_only"}
    ]
    assert len(by_content) == sum(1 for c in load_grounding_adversarial() if c.expect)


def test_a_bad_adversarial_fixture_is_refused(tmp_path):
    path = tmp_path / "x.yaml"
    path.write_text(
        "fact_sets: {a: [{id: x, label_tr: X, value_tr: Evet}]}\n"
        'cases: [{id: a, kind: control, facts: a, fact_ids: [x], text: "X.", expect: polarity}]\n'
    )
    with pytest.raises(FixtureError):
        load_grounding_adversarial(path)


@pytest.mark.parametrize(
    ("load", "run", "voice"),
    [(load_note, run_note, "staff"), (load_patient_story, run_patient_story, "patient")],
)
def test_note_and_story_sets_hold(load, run, voice):
    cases = load()
    assert len({c.id for c in cases}) == len(cases) >= 8
    assert len({c.department for c in cases}) >= 3
    assert sum(c.model is None for c in cases) >= 3  # the model-down path, per department
    results = run()
    failures = {r.case.id: r.problems for r in results if r.problems}
    assert not failures, failures
    summary = report(results)
    assert summary["ungrounded"] == 0
    assert summary["modes"]["template"] >= 3
    if voice == "staff":
        assert 0 < summary["template_share"] < 1
        assert summary["modes"]["mixed"] >= 3
    else:
        # Owner pick (a), v1.0.1: the patient story is in one voice; with first-person model sentences
        # beside the signed second-person templates it is the template text (AI phrasing returns later).
        assert summary["modes"]["mixed"] == 0 and summary["template_share"] == 1.0
    for r in results:
        # every sentence cites facts; a negative, a "don't know" and every other fixed class is a
        # signed template sentence, never a model one
        request = sheet(r.case, voice)
        facts = {f["id"]: GroundFact(**f) for f in request["facts"]}
        signed = {t["text"] for t in request["templates"]}
        for s in r.built.sentences:
            assert s["fact_ids"], r.case.id
            if s["origin"] == "template":
                assert s["text"] in signed, (r.case.id, s["n"])
            else:
                assert not any(template_only_reason(facts[i]) for i in s["fact_ids"]), (r.case.id, s["n"])
        if r.case.model is None:
            assert r.built.mode == "template" and r.built.template_share == 1.0


@pytest.mark.parametrize("case_id", ["ps-nor-01", "ps-kar-01", "ps-dah-01", "ps-nor-04"])
def test_a_template_only_patient_story_keeps_every_answered_fact(case_id):
    """Owner pick (a), C-MED's condition: the one-voice fallback drops no fact. Every answered fact_id is
    in the story, each in a signed template sentence (the model's sentences were in the first person)."""
    (r,) = [r for r in run_patient_story() if r.case.id == case_id]
    assert r.case.model is not None and r.built.mode == "template", case_id
    request = sheet(r.case, "patient")
    answered = {f["id"] for f in request["facts"]}
    covered = {i for s in r.built.sentences for i in s["fact_ids"]}
    assert answered and answered <= covered, sorted(answered - covered)
    assert all(s["origin"] == "template" for s in r.built.sentences), case_id


def test_note_and_story_of_one_case_state_the_same_facts():
    notes = {r.case.id.split("-", 1)[1]: r for r in run_note()}
    stories = {r.case.id.split("-", 1)[1]: r for r in run_patient_story()}
    for key in ("nor-01", "kar-01", "dah-01"):
        assert notes[key].built.fact_polarity == stories[key].built.fact_polarity


def test_pod_style_drafts_keep_what_is_grounded_and_drop_what_the_guards_are_for():
    """Site retest (December 2026): the note and story came back all templates. Drafts in the pod model's
    style (``grounding_drafts.yaml``): every grounded one is kept (keep rate 6/15 before the fix: the
    role word "Hasta" matched the acceptance patient's surname, and "karnım"/"ağzım"/"omzum" did not ground
    "karın"/"ağız"/"omuz"), and every planted one is still dropped by the guard it names."""
    results, keep_rate = run_grounding_drafts()
    assert keep_rate == 1.0, [(c.id, codes) for c, codes in results if c.keep and codes]
    missed = {c.id: codes for c, codes in results if not c.keep and c.code not in codes}
    assert not missed, missed
    assert len(results) >= 20 and sum(1 for c, _ in results if not c.keep) >= 8


def test_note_prompt_drafts_keep_rate_and_the_r31_codes():
    """Sim review r31 F3: drafts written without the allowed words (note.v1, the live round) keep almost
    nothing and are dropped by the codes the pod logged; drafts that follow note.v2 (the exact fact words,
    every label word of a yes fact, short, the fixed facts never sent) keep at least half (the floor below
    which the note lane would skip the model by default). Every draft is dropped by the guard it names."""
    from onvizit_inference.lanes.grounding import template_only_reason

    results, rates = run_note_prompt_drafts()
    assert rates["v2"] >= 0.5 and rates["r31"] < 0.5, rates
    wrong = {c.id: codes for c, codes in results if c.keep == bool(codes) or (c.code and c.code not in codes)}
    assert not wrong, wrong
    live = {"identifier", "term_not_in_facts", "qualifier_dropped", "modifier_not_in_facts"}
    assert live <= {c.code for c, _ in results if c.style == "r31"}
    facts, _, cases = load_note_prompt_drafts()
    # note.v2 is sent only the facts a model sentence may state: its drafts never cite a fixed one.
    assert all(not template_only_reason(facts[i]) for c in cases if c.style == "v2" for i in c.fact_ids)
