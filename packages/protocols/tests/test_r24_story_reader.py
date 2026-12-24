"""Simulation round 24 (rules only): story facts, alerts and the complaint. Each case replays a quoted
story turn of the round-24 transcripts, typed as the patient typed it, against the real packs, decision
tables and lexicons.

- S2: "kızım" / "oğlum" said to the listener at a clause's edge beside the patient's own first person
  names no child: the clause keeps its facts (P7 leg swelling, P2 the fall) and its told red flags in
  every department. The two first-person patterns of ``narrative_fill`` have names of their own, and no
  module-level name of ``narrative_fill`` is bound twice.
- S1: a fear word after a told symptom ("… bebek kıpırdamıyo çok korkuyorum") never suppresses the red
  flag or the complaint; a fear of what may come ("kıpırdamazsa diye korkuyorum", "felç olmaktan
  korkuyorum") still tells nothing.
- S5: "3 kilo aldım" stays in a later turn's complaint words beside the medicine clause.
- S8: "sağ kalçam çok ağrıyo hiç basamıyorum" tells the hip site and the weight bearing.
"""

from __future__ import annotations

import ast
import collections
from pathlib import Path

import pytest
from test_r22_story import TABLES, story_alert, told_story

from onvizit_protocols import narrative_fill as nf
from onvizit_protocols.decision_model import match_alerts
from onvizit_protocols.narrative_fill import complaint_from_narrative, story_symptom_fact

# --------------------------------------------------------------------------- S2


def test_s2_no_module_level_name_of_narrative_fill_is_bound_twice() -> None:
    tree = ast.parse(Path(nf.__file__).read_text(encoding="utf-8"))
    seen: collections.Counter[str] = collections.Counter()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            seen.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            seen[node.target.id] += 1
        elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            seen[node.name] += 1
    assert [name for name, n in seen.items() if n > 1] == []


@pytest.mark.parametrize(
    "words",
    [
        ["bacaklarim", "sisti", "kizim"],
        ["sabah", "banyoda", "ayagim", "kaydi", "dustum", "kizim"],
        ["karnim", "agriyor", "oglum"],
        ["kizim", "burda", "kaburgalarimin", "alti", "yaniyor"],
    ],
)
def test_s2_a_vocative_beside_the_own_first_person_names_no_child(words: list[str]) -> None:
    assert not nf._child_named(words)


@pytest.mark.parametrize(
    "words",
    [
        ["kizim", "ates", "yapti"],
        ["oglumun", "karni", "agriyor"],
        ["kizimin", "bacaklari", "sisti"],
    ],
)
def test_s2_a_child_whose_story_it_is_is_still_named(words: list[str]) -> None:
    assert nf._child_named(words)


@pytest.mark.parametrize(
    ("dept", "text", "item", "value"),
    [
        ("kardiyoloji", "bacaklarim sisti kizim. iki haftadir. ikisi de", "leg_swelling", "yes"),  # P7
        ("ortopedi", "sabah banyoda ayagim kaydi dustum kizim", "recent_injury", "yes"),  # P2
        ("dahiliye", "karnım ağrıyor oğlum", "abdominal_pain", "yes"),  # the docstring example
        ("dahiliye", "karnım ağrıyor oğlum", "pain_sites", ["karin"]),
    ],
)
def test_s2_the_vocative_clause_keeps_its_story_facts(dept: str, text: str, item: str, value: object) -> None:
    assert told_story(dept, [text], pediatric=False).get(item) == value


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        ("gogus_hastaliklari", "nefes alamiyorum kizim", "breathless_at_rest"),
        ("gastroenteroloji", "kizim kakam kapkara cikiyo", "blood_vomit_stool"),
        ("uroloji", "idrar yapamiyorum kizim", "urinary_retention"),
        ("noroloji", "dilim dolasti kizim", "sudden_speech_difficulty"),
        ("gogus_hastaliklari", "oglum nefes alamiyorum", "breathless_at_rest"),
    ],
)
def test_s2_a_vocative_never_suppresses_a_told_red_flag(dept: str, text: str, item: str) -> None:
    assert item in match_alerts(TABLES[dept], text)
    found = story_alert(dept, text, item, pediatric=False)
    assert found is not None and found[:2] == (item, "yes"), text


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        ("gogus_hastaliklari", "kizim nefes alamiyo", "breathless_at_rest"),
        ("uroloji", "oglum idrar yapamiyo", "urinary_retention"),
    ],
)
def test_s2_a_childs_red_flag_outside_pediatrics_is_still_not_the_patients(
    dept: str, text: str, item: str
) -> None:
    assert story_alert(dept, text, item, pediatric=False) is None


def test_s2_the_own_movement_guard_of_the_fetal_story_still_holds() -> None:
    # The first-person verb ending (``_FIRST_PERSON_END``): the patient's own movement is no baby's.
    assert story_symptom_fact("hamileyim, yerimden kipirdamadim", "preg_reduced_movements") is None
    found = story_symptom_fact("hamileyim, bebek hic kipirdamadi", "preg_reduced_movements")
    assert found is not None and found[:2] == ("preg_reduced_movements", "yes")


# --------------------------------------------------------------------------- S1

P8 = "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo çok korkuyorum"


@pytest.mark.parametrize(
    "text",
    [
        P8,  # the exact typed sentence
        "hamileyim 34 haftalik. sabahtan beri bebek kipirdamiyo cok korkuyorum",
        "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo çok korkuyorum.",
        "hamileyim 34 haftalık sabahtan beri bebek kıpırdamıyo çok korkuyorum",
        "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo, çok korkuyorum",
        "hamileyim. bebek kıpırdamıyo çok endişeliyim",
        "hamileyim. bebek kıpırdamıyo endişeliyim",
        "hamileyim. bebek kıpırdamıyo panik oldum",
        "hamileyim. bebek kıpırdamıyo çok panik oldum!",
        "hamileyim. bebek kıpırdamıyo diye korkuyorum",
        "hamileyim. sabahtan beri bebek kıpırdamıyo çok korktum",
        "hamileyim. bebeğim hareket etmiyor çok endişeliyim",
        "hamileyim. bebek hiç kıpırdamıyo kaygılıyım",
    ],
)
def test_s1_a_fear_after_the_told_movement_keeps_the_red_flag(text: str) -> None:
    item = "preg_reduced_movements"
    assert item in match_alerts(TABLES["kadin_dogum"], text)
    found = story_alert("kadin_dogum", text, item, pediatric=False)
    assert found is not None and found[:2] == (item, "yes"), text
    said = text[found[2] : found[3]]
    assert "kıpırd" in said or "kipird" in said or "hareket" in said, said
    fact = story_symptom_fact(text, item)
    assert fact is not None and fact[:2] == (item, "yes"), text


@pytest.mark.parametrize(
    "text",
    [
        "hamileyim. bebek kıpırdamazsa diye korkuyorum",
        "hamileyim. bebeğim hareket etmiyor mu diye korkuyorum",
        "hamileyim. bebeğim çok hareketli ama düşük olmasından korkuyorum",
        "hamileyim. bebeğin kıpırdamamasından korkuyorum",
    ],
)
def test_s1_a_fear_of_what_may_come_still_tells_no_red_flag(text: str) -> None:
    assert story_alert("kadin_dogum", text, "preg_reduced_movements", pediatric=False) is None
    assert story_symptom_fact(text, "preg_reduced_movements") is None


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        ("noroloji", "felç olmaktan korkuyorum", "sudden_one_side_weakness"),
        ("noroloji", "felç mi bu diye korkuyorum", "sudden_one_side_weakness"),
    ],
)
def test_s1_the_r9_fear_clauses_still_tell_no_flag(dept: str, text: str, item: str) -> None:
    assert story_alert(dept, text, item, pediatric=False) is None


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        ("gogus_hastaliklari", "nefes alamiyorum cok korkuyorum", "breathless_at_rest"),
        ("gastroenteroloji", "sabah kan kustum cok korktum", "blood_vomit_stool"),
        ("uroloji", "sabahtan beri idrar yapamiyorum endiseliyim", "urinary_retention"),
        ("noroloji", "dilim dolasti panik oldum", "sudden_speech_difficulty"),
    ],
)
def test_s1_a_fear_tail_keeps_the_told_flag_in_every_department(dept: str, text: str, item: str) -> None:
    found = story_alert(dept, text, item, pediatric=False)
    assert found is not None and found[:2] == (item, "yes"), text


@pytest.mark.parametrize(
    "text",
    [
        P8,
        "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo, çok korkuyorum",
        "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo panik oldum",
        "hamileyim 34 haftalık. sabahtan beri bebek kıpırdamıyo endişeliyim",
    ],
)
def test_s1_the_complaint_keeps_the_movement_before_the_fear(text: str) -> None:
    found = complaint_from_narrative(text)
    assert found is not None
    assert "bebek kıpırdamıyo" in found[0], found
    assert "hamileyim 34 haftalık" in found[0], found


def test_s1_the_fear_still_goes_to_the_concern_line() -> None:
    assert any("korkuyorum" in c for c in nf.concerns_from_narrative(P8))


# --------------------------------------------------------------------------- S5


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("3 kilo aldim. lasix iciyom bi de beloc", "3 kilo aldim"),  # P7 turn 3
        ("son bir ayda 5 kilo verdim. tansiyon hapi iciyorum", "5 kilo verdim"),
    ],
)
def test_s5_a_told_amount_stays_in_a_later_turns_complaint(text: str, kept: str) -> None:
    found = complaint_from_narrative(text, history_alone=False)
    assert found is not None and kept in found[0], found


def test_s5_the_weight_gain_is_still_told() -> None:
    assert (
        told_story("kardiyoloji", ["bacaklarim sisti", "3 kilo aldim. lasix iciyom bi de beloc"]).get(
            "weight_gain"
        )
        == "yes"
    )


# --------------------------------------------------------------------------- S8

P2 = "sabah banyoda ayagim kaydi dustum kizim, sag kalcam cok agriyo hic basamiyorum ustune"


@pytest.mark.parametrize(
    "text",
    [
        P2,
        "sag kalcam cok agriyo hic basamiyorum ustune",
        "sağ kalçam ağrıyo hiç basamıyorum",
    ],
)
def test_s8_the_hip_and_the_weight_bearing_are_both_told(text: str) -> None:
    found = told_story("ortopedi", [text], pediatric=False)
    assert found.get("pain_sites") == ["sag_kalca"], found
    assert found.get("cannot_bear_weight") == "hic", found


def test_s8_the_p2_turn_tells_the_fall_the_hip_and_the_weight_bearing() -> None:
    found = told_story("ortopedi", [P2], pediatric=False)
    assert found.get("recent_injury") == "yes", found
    assert found.get("pain_sites") == ["sag_kalca"], found
    assert found.get("cannot_bear_weight") == "hic", found


def test_s8_weight_bearing_alone_names_no_site() -> None:
    assert "pain_sites" not in told_story("ortopedi", ["hic basamiyorum"], pediatric=False)


def test_s8_a_denied_pain_beside_the_step_is_still_denied() -> None:
    assert "pain_sites" not in told_story(
        "ortopedi", ["sag kalcam agrimiyor hic basamiyorum"], pediatric=False
    )


def test_s8_a_told_red_rule_input_is_asked_before_the_told_site_check() -> None:
    """Sim review r24 S8 (ordering only): with the hip and the head strike told, the head strike (a RED-rule
    input) is the candidate; the told site's check (``pain_location``, a trigger input) waits behind it."""
    from test_r9_reader import REG

    from onvizit_protocols.frontier import FrontierInput, compute_frontier

    pack = REG.pack("ortopedi")
    told = {"recent_injury": "yes", "fall_head_strike": "yes", "pain_location": "hip"}
    inp = FrontierInput(
        answers={"recent_injury": "yes"},
        skipped=frozenset(),
        planner_added=(),
        elapsed_s=30,
        questions_answered=0,
        finish_early=False,
        urgent=frozenset({"fall_head_strike", "pain_location"}),
        told=told,
    )
    f = compute_frontier(pack, inp)
    # Pack revision 33 (on-site round 4, decision 160): the told site is itself a RED-rule input now
    # (`r_fall_hip_cannot_bear`: a fall, no weight bearing and a hip site), so both told RED-rule inputs
    # are the candidates, ahead of everything else.
    assert set(f.candidates) == {"fall_head_strike", "pain_location"}, f.candidates
    assert set(f.eligible[:2]) == {"fall_head_strike", "pain_location"}, f.eligible


def test_s8_a_told_opener_of_red_flags_keeps_its_place() -> None:
    """The reorder demotes only a told value that opens no red flag: a told chest pain (it opens the
    chest-pain red flags) is still among the first candidates (``test_r20_story_close`` C2)."""
    from test_r9_reader import REG

    from onvizit_protocols.frontier import FrontierInput, compute_frontier

    pack = REG.pack("kardiyoloji")
    told = {"chest_pain_present": "yes", "cp_breathless": "yes"}
    inp = FrontierInput(
        answers={},
        skipped=frozenset(),
        planner_added=(),
        elapsed_s=30,
        questions_answered=0,
        finish_early=False,
        urgent=frozenset(told),
        told=told,
    )
    f = compute_frontier(pack, inp)
    assert "chest_pain_present" in f.candidates, f.candidates
