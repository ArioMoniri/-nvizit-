from __future__ import annotations

import re
from collections import Counter

import pytest
from onvizit_evals.data import (
    FixtureError,
    load_answers,
    load_catalogues,
    load_extraction,
    load_ranker,
    load_summary,
    split,
)
from onvizit_inference.lanes.extract import normalise_value
from onvizit_inference.lanes.summarise import SummaryFact, template_summary, validate_sentences

DEPARTMENTS = {"kardiyoloji", "dahiliye", "noroloji", "gogus_hastaliklari", "ortopedi", "genel"}


def test_extraction_set_size_and_coverage():
    cases = load_extraction()
    assert len(cases) >= 60
    assert len({c.id for c in cases}) == len(cases)
    per_dept = Counter(c.department for c in cases)
    assert set(per_dept) == DEPARTMENTS and min(per_dept.values()) >= 10
    tags = Counter(t for c in cases for t in c.tags)
    assert tags["negation"] >= 8
    assert sum(v for k, v in tags.items() if k.startswith("hedge")) >= 4
    assert sum(v for k, v in tags.items() if k.startswith("numbers")) >= 8
    assert tags["typo"] >= 5 and tags["colloquial"] >= 6
    assert any(not c.expected for c in cases)
    values = [f.value for c in cases for f in c.expected]
    assert values.count("no") >= 15 and values.count("unknown") >= 5


def test_every_gold_fact_is_valid_against_its_catalogue():
    catalogues = load_catalogues()
    assert set(catalogues) == DEPARTMENTS
    for case in load_extraction():
        items = {i.item_id: i for i in catalogues[case.department]}
        for fact in case.expected:
            assert fact.item_id in items, (case.id, fact.item_id)
            assert case.text[fact.start : fact.end] == fact.quote
            assert normalise_value(items[fact.item_id], fact.value) is not None, (
                case.id,
                fact.item_id,
                fact.value,
            )
        assert len({f.item_id for f in case.expected}) == len(case.expected), case.id


def test_ranker_and_summary_sets():
    catalogues = load_catalogues()
    ranker = load_ranker()
    assert len(ranker) >= 15
    for case in ranker:
        ids = {i.item_id for i in catalogues[case.department]}
        assert set(case.eligible) <= ids and set(case.acceptable) <= set(case.eligible), case.id
        assert not set(case.context.get("answered", {})) & set(case.eligible), case.id
    for case in load_summary():
        facts = [SummaryFact(**f) for f in case.facts]
        # The deterministic template must always pass the validator line by line.
        for f in facts:
            line = f"{f.label_tr}: {f.value_tr}."
            assert validate_sentences([{"item_ids": [f.item_id], "text": line}], facts) == [], (case.id, line)
        assert template_summary(facts)


def test_bad_fixture_is_rejected(tmp_path):
    path = tmp_path / "x.yaml"
    path.write_text(
        "cases:\n"
        '  - {id: a, department: genel, text: "abc",\n'
        '     expected: [{item_id: fever, value: "yes", quote: "zzz"}]}\n'
    )
    with pytest.raises(FixtureError):
        load_extraction(path)


def test_split_is_deterministic_and_disjoint():
    ids = [c.id for c in load_extraction()]
    a = split(ids)
    assert a == split(ids)
    train, val = a
    assert not train & val and train | val == set(ids)
    assert 0.25 < len(val) / len(ids) < 0.55


def test_multilingual_set_covers_every_language_and_the_invented_value_regression():
    cases = [c for c in load_extraction() if c.id.startswith("ml-")]
    assert {c.language for c in cases} == {"tr", "en", "ar", "ru"}
    assert sum("regression_invented" in c.tags for c in cases) >= 5
    assert all(c.traps for c in cases)
    assert next(c for c in cases if c.text == "basim agriyo").expected[0].item_id == "main_complaint"


def test_gold_facts_are_supported_and_traps_are_not():
    """The answer-support check keeps every gold fact (no LLM involved)."""
    from onvizit_protocols.answer_support import supports

    catalogues = load_catalogues()
    for case in load_extraction():
        items = {i.item_id: i for i in catalogues[case.department]}
        for fact in case.expected:
            item = items[fact.item_id]
            value = normalise_value(item, fact.value)[0]
            assert supports(item.terms(), value, fact.quote, case.text) is not None, (case.id, fact.item_id)
        # Traps: see test_gold_facts_pass_the_lane_polarity_check_and_traps_never_survive.


def _polarity_ok(item, value, quote, language):
    from onvizit_inference.lanes.polarity import polarity_drop_reason

    return item.kind != "yes_no" or polarity_drop_reason(value, quote, language) is None


def _lane(case, catalogue, facts):
    from onvizit_inference.lanes.extract import validate_output
    from onvizit_inference.pii import scrub

    parsed = {"facts": [{"item_id": f.item_id, "value": f.value, "quote": f.quote} for f in facts]}
    return validate_output(
        parsed, catalogue, scrub(case.text, case.identifiers), case.language, case.department
    )


def test_gold_facts_pass_the_lane_checks_and_traps_never_survive():
    """Gold "no"/"unknown" quote a negation/hedge in the case language and pass every lane guard
    (together, so one span never backs two "no" facts); every trap fails the answer-support check,
    the polarity check or a guard (``lanes.guards``: item term, red flag, other person), or comes
    back with the patient's own words instead of the trap's free-text value."""
    catalogues = load_catalogues()
    for case in load_extraction():
        catalogue = catalogues[case.department]
        items = {i.item_id: i for i in catalogue}
        for fact in case.expected:
            item = items[fact.item_id]
            value = normalise_value(item, fact.value)[0]
            assert _polarity_ok(item, value, fact.quote, case.language), (case.id, fact.item_id)
        kept = _lane(case, catalogue, case.expected)
        assert len(kept.facts) == len(case.expected), (case.id, kept.dropped)
        for trap in case.traps:
            item = items[trap.item_id]
            value = normalise_value(item, trap.value)[0]
            out = _lane(case, catalogue, [trap]).facts
            assert not any(f["value"] == value for f in out), (case.id, trap.item_id)


def _gold(case_id):
    case = next(c for c in load_extraction() if c.id == case_id)
    return {f.item_id: f.value for f in case.expected}


def test_documented_rules_are_applied_to_the_gold_labels():
    # A specific pain also yields the generic `pain: yes` (genel catalogue), in every language.
    for case_id in ("ml-01", "ml-02", "ml-04", "ml-05", "ml-06", "ml-08", "ml-10"):
        assert _gold(case_id).get("pain") == "yes", case_id
    # main_complaint is the patient's stated reason for the visit.
    for case_id in ("gen-03", "gen-09", "ml-09"):
        assert "main_complaint" in _gold(case_id), case_id
    # "no" needs an explicit negation: quitting or "normal" is not one.
    assert "smoking" not in _gold("kar-08") and "vision_problem" not in _gold("nor-04")
    # Questions, hypotheticals and other people's symptoms stay empty.
    for case_id in ("neg-01", "neg-02", "neg-03", "neg-05", "neg-08", "neg-10"):
        assert _gold(case_id) == {}, case_id


def test_genel_cases_with_a_pain_carry_the_generic_pain_item():
    pain_words = ("agri", "agriyo", "hurt", "болит", "يؤلم")
    from onvizit_protocols.answer_support import fold

    for case in load_extraction():
        if case.department != "genel" or "pain" in {t.item_id for t in case.traps}:
            continue
        gold = {f.item_id: f.value for f in case.expected}
        if any(w in fold(case.text) for w in pain_words) and "main_complaint" in gold:
            assert gold.get("pain") in {"yes", "no"}, case.id


def test_hard_cases_cover_every_language():
    hard = [c for c in load_extraction() if c.id.startswith("hard-")]
    assert len(hard) >= 15
    assert {c.language for c in hard} == {"tr", "en", "ar", "ru"}
    tags = Counter(t for c in hard for t in c.tags)
    for tag in ("hypothetical", "third_person", "question", "denial_list", "uncertainty"):
        assert tags[tag] >= 2, tag
    assert any(not c.expected for c in hard) and any(c.expected for c in hard)


def test_ascii_turkish_cases_have_gold_values_in_proper_orthography():
    cases = [c for c in load_extraction() if "ascii_turkish" in c.tags]
    assert len(cases) >= 4
    catalogues = load_catalogues()
    turkish_letters = set("çğıöşüÇĞİÖŞÜ")
    for case in cases:
        assert case.language == "tr" and not set(case.text) & turkish_letters, case.id
        kinds = {i.item_id: i.kind for i in catalogues[case.department]}
        free = [f for f in case.expected if kinds[f.item_id] == "free_text"]
        assert free, case.id
        for fact in free:
            assert set(fact.value) & turkish_letters, (case.id, fact.value)


def test_simulation_negative_cases_cover_every_guard():
    """sim-review 2026-12-11: invented "no" from a hedge or a reply, an untermed "yes", another
    person's condition and free-text rewrites; and no gold red-flag "no" anywhere (G2)."""
    sim = {c.id: c for c in load_extraction() if c.id.startswith("sim-")}
    assert len(sim) >= 7 and all(c.traps for c in sim.values())
    tags = Counter(t for c in sim.values() for t in c.tags)
    for tag in ("invented_no", "invented_yes", "reply", "third_person", "free_text_rewrite", "red_flag"):
        assert tags[tag] >= 1, tag
    catalogues = load_catalogues()
    for case in load_extraction():
        items = {i.item_id: i for i in catalogues[case.department]}
        assert not [f for f in case.expected if f.value == "no" and items[f.item_id].red_flag], case.id


def test_every_gold_change_is_documented():
    from pathlib import Path

    changes = (Path(__file__).resolve().parents[1] / "datasets" / "CHANGES.md").read_text(encoding="utf-8")
    # Ids named in CHANGES.md may belong to any dataset (answers_tr.yaml has its own sim-* cases).
    from onvizit_evals.data import load_medicine_clarify

    ids = {c.id for c in load_extraction()} | {c.id for c in load_ranker()} | {c.id for c in load_answers()}
    ids |= {c.id for c in load_medicine_clarify()}
    from onvizit_evals.data import load_localise

    ids |= {c.id for c in load_localise()}
    listed = set(
        re.findall(r"`((?:kar|dah|nor|gog|ort|gen|neg|ml|hard|asc|sim|rk|mc|r10|loc)-[a-z0-9-]+)`", changes)
    )
    assert listed and listed <= ids, listed - ids
    for case_id in ("ml-01", "gen-03", "gen-09", "ml-09", "kar-08", "nor-04", "kar-02", "hard-17", "sim-05"):
        assert case_id in listed, case_id


NEW_RANKER = {
    "rk-kar-05",
    "rk-kar-06",
    "rk-kar-07",
    "rk-kar-08",
    "rk-dah-04",
    "rk-dah-05",
    "rk-dah-06",
    "rk-nor-04",
    "rk-nor-05",
    "rk-nor-06",
    "rk-gog-04",
    "rk-gog-05",
    "rk-gog-06",
    "rk-ort-03",
    "rk-ort-04",
    "rk-ort-05",
    "rk-gen-03",
    "rk-gen-04",
}


def test_ranker_set_for_the_hypothesis_driven_ranker():
    cases = load_ranker()
    ids = {c.id for c in cases}
    assert len(ids) == len(cases) and NEW_RANKER <= ids
    assert len({c.department for c in cases if c.id in NEW_RANKER}) >= 5
    # The eval double finds a case by its eligible list: each list is unique.
    assert len({c.eligible for c in cases}) == len(cases)
    for case in cases:
        assert set(case.acceptable) <= set(case.informative) <= set(case.eligible), case.id
    # Form-filling is never top-1 in the new cases: lifestyle/history items are not acceptable.
    lifestyle = {"smoking", "smoking_years", "cigarettes_per_day", "current_medications", "allergies"}
    for case in cases:
        if case.id in NEW_RANKER:
            assert not set(case.acceptable) & lifestyle, case.id


def test_answer_set_reads_with_the_rules_and_leaves_the_rest_to_the_model():
    """Short replies: `rules` cases are read with no model (GPU cold); `model` cases return nothing from
    the rules, so only the interpret lane's enum classification can read them."""
    from pathlib import Path

    from onvizit_evals.data import ANSWER_INTENTS, load_answers
    from onvizit_protocols import PackRegistry
    from onvizit_protocols.answer_support import item_terms
    from onvizit_protocols.decision_model import load_tables, table_terms
    from onvizit_protocols.understand import understand

    reg = PackRegistry.load(Path(__file__).resolve().parents[2] / "content" / "packs")
    # The red-flag alert cues of the department's decision table, as the booth reads a reply (R5-C1).
    tables = load_tables(Path(__file__).resolve().parents[2] / "content" / "decision")
    cases = load_answers()
    assert len({c.id for c in cases}) == len(cases) >= 40
    intents = Counter(c.intent for c in cases if c.intent)
    assert set(intents) == ANSWER_INTENTS and min(intents.values()) >= 2
    assert sum("ascii" in c.tags for c in cases) >= 10
    for case in cases:
        locs = [reg.localized(case.department, lang) for lang in ("tr", "en", "ar", "ru")]
        terms = item_terms(reg.pack(case.department), case.item_id, locs)
        if terms.red_flag and case.department in tables:
            terms = table_terms(tables[case.department], terms)
        got = understand(terms, case.text)
        if case.abstain:
            assert got.abstain == case.abstain, case.id
            assert got.intent is None and not got.candidates, case.id
        elif case.layer == "model":
            assert got.intent is None and not got.candidates and got.abstain is None, case.id
        elif case.or_no_reading and not got.candidates:
            # C-MED ruling on #271 (8015390773): no reading is safe (the item is asked again); never a yes.
            assert got.intent is None, case.id
        elif case.intent and not case.values:
            assert got.intent == case.intent and not got.candidates, case.id
        else:
            assert got.intent == case.intent, case.id
            assert [c.value for c in got.candidates] == list(case.values), case.id
            assert {c.confidence for c in got.candidates} == {case.confidence}, case.id


def test_normalise_set_is_read_without_a_model():
    """Turkish free text typed without Turkish letters / in spoken forms → standard spelling
    (onvizit_protocols.normalise_tr), deterministic: the gate on the authored table."""
    from onvizit_evals.data import load_normalise, run_normalise
    from onvizit_evals.metrics import score_normalise

    cases = load_normalise()
    assert len({c.id for c in cases}) == len(cases) >= 60
    assert sum(c.text == c.expected for c in cases) >= 15  # negative rows: must stay unchanged
    score = score_normalise(run_normalise(cases))
    assert score["word_accuracy"] >= 0.95 and score["kept"] == 1.0, score


def test_bad_normalise_fixture_is_rejected(tmp_path):
    from onvizit_evals.data import load_normalise

    bad = tmp_path / "n.yaml"
    bad.write_text("cases:\n  - {id: x, text: 1, expected: a}\n", encoding="utf-8")
    with pytest.raises(FixtureError):
        load_normalise(bad)


def test_medicine_set_is_read_without_a_model():
    """Medicine, drug-allergy and condition lists (onvizit_protocols.medicines over the draft
    lexicons), deterministic: a name the reader is unsure of is never stored as "ok" (wrong_ok)."""
    from onvizit_evals.data import load_medicines, run_medicines
    from onvizit_evals.metrics import score_medicines

    cases = load_medicines()
    assert len({c.id for c in cases}) == len(cases) >= 40
    tags = {t for c in cases for t in c.tags}
    assert {
        "live",
        "stt",
        "dose",
        "freq",
        "class_only",
        "no_name",
        "allergy",
        "condition",
        "negative",
    } <= tags
    assert any("metformin kullanıyom" in c.text for c in cases)  # the live quote
    # A name as the yes/no reply (owner report: "metoklioprit"): every such case read exactly, every
    # denial among them read as nothing (never yes plus entries).
    replies = [c for c in cases if c.reply_to]
    assert len(replies) >= 20 and any(c.text == "metoklioprit" for c in replies)
    assert any(not c.expected for c in replies) and any("icd" in c.tags for c in replies)
    assert score_medicines(run_medicines(replies))["wrong"] == []
    score = score_medicines(run_medicines(cases))
    assert score["wrong_ok"] == 0 and score["extra"] == 0, score
    assert score["entry_accuracy"] >= 0.95 and score["name_accuracy"] >= 0.95, score
    assert score["dose_accuracy"] >= 0.95 and score["frequency_accuracy"] >= 0.9, score
    # Brand and product names (allergen lexicon v1.1.0; live bug "yumos"): every s10a case holds, and
    # every part no entry names is kept for staff exactly as typed.
    brands = [c for c in cases if c.id.startswith("s10a-")]
    assert len(brands) >= 7 and all(re.fullmatch(r"s10a-\d{2}", c.id) for c in brands)
    assert {"yumos", "vernel", "omo ve ariel", "ace", "domestos", "yumoşa alerjim yok"} <= {
        c.text for c in brands
    }
    assert any(c.as_told and not c.expected for c in brands)  # an unknown brand stays as typed
    brand_score = score_medicines(run_medicines(brands))
    assert brand_score["wrong"] == [] and brand_score["as_told_accuracy"] == 1.0, brand_score
    assert score["as_told_accuracy"] == 1.0, score
    # Sim review r17 C1: the family doctor's medicine is the patient's own; every case holds.
    family = [c for c in cases if c.id.startswith("r17-med-")]
    assert len(family) >= 5 and score_medicines(run_medicines(family))["wrong"] == []


def test_medicine_clarify_set_holds_without_a_model():
    """Medicine clarification (onvizit_protocols.medicine_clarify over content/lexicon): every mc-NN case
    holds: options for a misspelt or partial name, the "what is it for?" check, re-ranking, the cap,
    "Bilmiyorum", the unconfirmed line and mismatch note for staff, and the staff-only allergy checks."""
    from onvizit_evals.data import load_medicine_clarify, run_medicine_clarify

    cases = load_medicine_clarify()
    assert len({c.id for c in cases}) == len(cases) >= 15
    assert all(re.fullmatch(r"mc-\d{2}", c.id) for c in cases)
    wrong = [(c.id, w) for c, w in run_medicine_clarify(cases) if w]
    assert wrong == []
    # deterministic (P15): the same run twice gives the same result
    assert run_medicine_clarify(cases) == run_medicine_clarify(cases)


def test_bad_medicine_clarify_fixture_is_rejected(tmp_path):
    from onvizit_evals.data import load_medicine_clarify

    bad = tmp_path / "bad.yaml"
    bad.write_text("cases:\n  - {id: x, text: a, taps: [{fly: 1}], expect: {}}\n", encoding="utf-8")
    with pytest.raises(FixtureError):
        load_medicine_clarify(bad)
    bad.write_text("cases:\n  - {id: x, text: a, expect: {nope: 1}}\n", encoding="utf-8")
    with pytest.raises(FixtureError):
        load_medicine_clarify(bad)


def test_bad_medicine_fixture_is_rejected(tmp_path):
    from onvizit_evals.data import load_medicines

    bad = tmp_path / "m.yaml"
    bad.write_text("cases:\n  - {id: x, list: medicines, text: a, expected: [{nope: 1}]}\n", encoding="utf-8")
    with pytest.raises(FixtureError):
        load_medicines(bad)


def test_localise_set_holds_without_a_model():
    """Localising a complaint told without a site (live bug 2026-12-12, sim round 10 C2/M1/M5/m7): every
    loc-NN case holds with the draft body-site table and the story and reply rules; deterministic."""
    from collections import Counter

    from onvizit_evals.data import load_localise, run_localise

    cases = load_localise()
    assert len(cases) >= 16
    tags = Counter(t for c in cases for t in c.tags)
    for tag in ("vague", "later", "same_sentence", "correction", "restatement", "colloquial"):
        assert tags[tag] >= 1, tag
    openers = {c.turns[0] for c in cases if c.turns and "vague" in c.tags}
    assert {"ağrım var", "kızarıklık var", "şişlik var", "uyuşma var"} <= openers
    wrong = [(c.id, w) for c, w in run_localise(cases) if w]
    assert wrong == []
    assert run_localise(cases) == run_localise(cases)


def test_bad_localise_fixture_is_rejected(tmp_path):
    from onvizit_evals.data import FixtureError, load_localise

    bad = tmp_path / "bad.yaml"
    bad.write_text("cases:\n  - {id: loc-x, department: dahiliye, expect: {told: {}}}\n", encoding="utf-8")
    with pytest.raises(FixtureError):
        load_localise(bad)
    bad.write_text(
        "cases:\n  - {id: loc-x, department: dahiliye, turns: [a], expect: {nope: 1}}\n", encoding="utf-8"
    )
    with pytest.raises(FixtureError):
        load_localise(bad)
