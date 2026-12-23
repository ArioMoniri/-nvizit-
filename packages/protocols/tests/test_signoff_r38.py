"""Pack revision 38 (DRAFT, pending the owner's sign-off; docs/review/signoff-r38.md): the reconciliation of
the signed revisions 31 (decisions 134 and 143) and 33 (decision 160, with 36 and 37), drafted apart.

- No red flag is lost: every red-flag item, RED rule and YELLOW rule of each department in revision 31 and in
  revision 33 (snapshot ``fixtures/r38_signed_red_rules.json``, taken from the two signed branches) still
  exists, and an answer set that fires it there gives the same level here (a RED rule fires by its own id).
- (1) The family counts follow decision 151 (``doctor_completes`` in ``common``, asked only where a
  department's ``tier_overrides`` asks them) and keep revision 31's D6 tier (T2) as the default.
- (2) ``child_dehydration`` is revision 31's split question; neither split item has a told confirmation until
  the owner signs the re-drafted lines, so a told "yes" gets the generic told check.
- (3) fiziksel_tip_rehabilitasyon is the union of both back-pain screens: one module and one trigger that
  open on the back and on either leg, every red flag and rule of both once, one RED script.
- The draft is recorded as pending, never as signed.
"""

from __future__ import annotations

import json
from itertools import product
from pathlib import Path
from typing import Any

import pytest
import r38_draft
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.dsl import Predicate
from onvizit_protocols.frontier import FrontierInput, compute_frontier
from onvizit_protocols.signoff import read_signoff_record, wording_status
from onvizit_protocols.triage import evaluate, evaluate_predicate

SNAPSHOT = json.loads((Path(__file__).parent / "fixtures" / "r38_signed_red_rules.json").read_text("utf-8"))
SIDES = ("revision_31", "revision_33")
RANK = {"GREEN": 0, "YELLOW": 1, "RED": 2}
FTR = "fiziksel_tip_rehabilitasyon"
FTR_ITEMS = (
    "bladder_bowel_change",
    "saddle_anaesthesia",
    "weakness_progressive",
    "leg_weakness",
    "leg_numbness",
)
FTR_RED = {
    "r_bladder_bowel_change": "bladder_bowel_change",
    "r_saddle_anaesthesia": "saddle_anaesthesia",
    "r_weakness_progressive": "weakness_progressive",
}
RED_TEXT = "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."
SPLIT = {
    "child_dehydration": ("Az çiş yapma", "Çocuğunuz her zamankinden çok daha az çiş yapıyor mu?"),
    "child_dry_mouth": (
        "Sıvı kaybı belirtileri",
        "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?",
    ),
}
D6 = ("siblings_sisters", "siblings_brothers", "children_any")


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _by_id(rows: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in rows or ()}


# --------------------------------------------------------------------------- answers that fire a rule


def _leaf(p: Predicate) -> list[dict[str, Any]]:
    assert p.item is not None
    if p.answered is not None:
        return [{p.item: "yes"}] if p.answered else [{}]
    if p.eq is not None:
        return [{p.item: p.eq}]
    if p.ne is not None:
        return [{p.item: "__other__"}]
    if p.in_ is not None:
        return [{p.item: v} for v in p.in_]
    if p.contains is not None:
        return [{p.item: [p.contains]}]
    for op, step in (("gte", 0), ("gt", 1), ("lte", 0), ("lt", -1)):
        bound = getattr(p, op)
        if bound is not None:
            return [{p.item: bound.value + step}]
    raise AssertionError(p)


def _candidates(p: Predicate) -> list[dict[str, Any]]:
    """Answer sets that may satisfy ``p`` (checked by the caller), a few per branch."""
    if p.any_ is not None:
        return [c for child in p.any_ for c in _candidates(child)]
    if p.all_ is not None:
        combos = product(*(_candidates(child)[:4] for child in p.all_))
        out = []
        for parts in combos:
            merged: dict[str, Any] = {}
            for part in parts:
                for k, v in part.items():
                    if isinstance(v, list) and isinstance(merged.get(k), list):
                        merged[k] = [*merged[k], *v]
                    else:
                        merged[k] = v
            out.append(merged)
            if len(out) >= 64:
                break
        return out
    if p.not_ is not None:
        return [{}]
    return _leaf(p)


def witness(when: dict[str, Any]) -> dict[str, Any]:
    pred = Predicate.model_validate(when)
    for answers in _candidates(pred):
        if evaluate_predicate(pred, answers):
            return answers
    raise AssertionError(f"no answer set satisfies {when}")


def _rules(side: str, level: str) -> list[tuple[str, str, dict[str, Any]]]:
    rules = [r for r in SNAPSHOT[side]["rules"] if r["level"] == level]
    return [(d, r["id"], r["when"]) for r in rules for d in r["departments"]]


# --------------------------------------------------------------------------- no red flag lost


@pytest.mark.parametrize("side", SIDES)
def test_every_red_flag_of_both_revisions_is_still_a_red_flag(repo: PackRegistry, side: str) -> None:
    for item_id, departments in SNAPSHOT[side]["red_flags"].items():
        for dept in departments:
            item = repo.pack(dept).items.get(item_id)
            assert item is not None and item.red_flag, (side, dept, item_id)


@pytest.mark.parametrize("side", SIDES)
def test_every_red_rule_of_both_revisions_fires_on_the_same_answers(repo: PackRegistry, side: str) -> None:
    rules = _rules(side, "RED")
    assert len(rules) > 250
    for dept, rule_id, when in rules:
        pack = repo.pack(dept)
        assert rule_id in {r.id for r in pack.red_rules}, (side, dept, rule_id)
        result = evaluate(pack, witness(when))
        assert result.level == "RED" and rule_id in result.rules_fired, (side, dept, rule_id, result)


@pytest.mark.parametrize("side", SIDES)
def test_every_yellow_rule_of_both_revisions_gives_at_least_its_level(repo: PackRegistry, side: str) -> None:
    for dept, rule_id, when in _rules(side, "YELLOW"):
        pack = repo.pack(dept)
        assert rule_id in {r.id for r in pack.yellow_rules}, (side, dept, rule_id)
        result = evaluate(pack, witness(when))
        assert rule_id in result.rules_fired or result.level == "RED", (side, dept, rule_id, result)


def test_the_snapshot_holds_both_revisions_own_additions() -> None:
    r31, r33 = (SNAPSHOT[s] for s in SIDES)
    assert FTR in r31["red_flags"]["bladder_bowel_change"] and FTR in r33["red_flags"]["weakness_progressive"]
    assert FTR not in r31["red_flags"].get("weakness_progressive", [])
    assert "child_dry_mouth" in r31["red_flags"] and "child_dry_mouth" not in r33["red_flags"]
    assert "child_bilious_vomit" in r31["red_flags"] and "child_green_vomit" in r33["red_flags"]
    ids31 = {(r["id"], d) for r in r31["rules"] for d in r["departments"]}
    ids33 = {(r["id"], d) for r in r33["rules"] for d in r["departments"]}
    assert ("y_leg_weakness", FTR) in ids31 and ("y_leg_weakness", FTR) not in ids33
    assert ("r_weakness_progressive", FTR) in ids33 and ("r_weakness_progressive", FTR) not in ids31


# --------------------------------------------------------------------------- (3) fiziksel_tip_rehabilitasyon


def _active(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> set[str]:
    frontier = compute_frontier(
        repo.pack(dept),
        FrontierInput(
            answers=answers,
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=0,
            finish_early=False,
        ),
    )
    return set(frontier.active)


def test_ftr_has_one_module_one_trigger_and_one_red_script() -> None:
    raw = _raw(FTR)
    assert raw["version"] == r38_draft.VERSIONS[FTR] == "0.1.3"
    assert [m["id"] for m in raw["modules"]] == ["back_pain_screen"]
    assert [t["id"] for t in raw["triggers"]] == ["t_back_pain_screen"]
    assert [s["id"] for s in raw["red_scripts"]] == ["s_red_fiziksel_tip_rehabilitasyon"]
    assert raw["red_scripts"][0]["text_tr"] == RED_TEXT
    orto = _by_id(_raw("ortopedi")["red_scripts"])["s_red_ortho"]["text_tr"]
    assert orto == RED_TEXT  # revision 31's `s_red_ftr` was this text too: the same clip
    items = _by_id(raw["items"])
    assert tuple(items) == FTR_ITEMS
    assert all(items[i]["module"] == "back_pain_screen" for i in FTR_ITEMS)
    assert [i for i in FTR_ITEMS if items[i].get("red_flag")] == list(FTR_RED.values())


@pytest.mark.parametrize("site", ["bel", "sag_bacak", "sol_bacak"])
def test_ftr_screen_opens_on_the_back_and_on_either_leg(repo: PackRegistry, site: str) -> None:
    active = _active(repo, FTR, {"pain_sites": [site]})
    assert set(FTR_ITEMS) <= active, site


def test_ftr_screen_stays_shut_for_another_site(repo: PackRegistry) -> None:
    assert not set(FTR_ITEMS) & _active(repo, FTR, {"pain_sites": ["bas"]})


def test_ftr_each_rule_once_and_the_outcomes_of_both_revisions(repo: PackRegistry) -> None:
    raw = _raw(FTR)
    reds = [r["id"] for r in raw["red_rules"]]
    assert reds == list(FTR_RED) and len(set(reds)) == len(reds)
    assert all(r["script_id"] == "s_red_fiziksel_tip_rehabilitasyon" for r in raw["red_rules"])
    yellows = [r["id"] for r in raw["yellow_rules"]]
    assert yellows == ["y_leg_weakness", "y_red_flag_unknown"]
    pack = repo.pack(FTR)
    for rule_id, item_id in FTR_RED.items():
        result = evaluate(pack, {item_id: "yes", "severity": 3})
        assert (result.level, result.red_rule) == ("RED", rule_id), result
        unknown = evaluate(pack, {item_id: "unknown", "severity": 3})
        assert unknown.level == "YELLOW" and "y_red_flag_unknown" in unknown.rules_fired, unknown
    for item_id in ("leg_weakness", "leg_numbness"):
        result = evaluate(pack, {item_id: "yes", "severity": 3})
        assert result.level == "YELLOW" and "y_leg_weakness" in result.rules_fired, result


def test_ftr_keeps_both_revisions_wordings_and_translations(repo: PackRegistry) -> None:
    items = _by_id(_raw(FTR)["items"])
    orto = _by_id(_raw("ortopedi")["items"])
    for item_id in FTR_ITEMS:
        for key in ("label_tr", "text_tr", "tier", "kind"):
            assert items[item_id][key] == orto[item_id][key], (item_id, key)
    assert items["bladder_bowel_change"]["text_told_proxy_tr"].startswith("Hastanın bel ağrısıyla")
    clarify = {c["item_id"]: c["text_tr"] for c in _raw(FTR)["clarify_templates"]}
    assert clarify["bladder_bowel_change"].startswith("Bel ağrınız başladıktan sonra")
    for lang in ("en", "ar", "ru"):
        loc = repo.localized(FTR, lang)
        for key in ("item:weakness_progressive:told", "item:bladder_bowel_change:told_proxy"):
            assert key in loc.clips, (lang, key)


def test_a_told_child_belly_ache_is_still_checked_first(repo: PackRegistry) -> None:
    """Revision 33's always-asked child red flags fill the question budget; the told belly ache (revision 31,
    R3.1) is T1 so its check still comes first and opens the belly red flags before the bleeding screen."""
    assert repo.pack("pediatri").items["child_belly_pain"].tier == "T1"
    log = Log()
    log.add("session_started", department_booked="pediatri", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="pediatri")
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    told = {"child_belly_pain": "yes", "sex": "kadin"}
    facts = [
        {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
        for n, (i, v) in enumerate(told.items())
    ]
    log.add("facts_extracted", text_ref="t1", source="typed", facts=facts)
    state = SessionEngine(repo).replay(log.events)
    assert state.screen == "question" and state.question["item_id"] == "child_belly_pain", state.question


# ------------------------------------------------------------------------- (2) the split dehydration question


def test_the_split_question_of_revision_31_stays(repo: PackRegistry) -> None:
    pack = repo.pack("pediatri")
    for item_id, (label, text) in SPLIT.items():
        item = pack.items[item_id]
        assert (item.label_tr, item.text_tr, item.tier, item.red_flag) == (label, text, "T0", True), item_id
    raw = _by_id(_raw("common_cocuk")["red_rules"])
    assert raw["r_child_dehydration"]["script_id"] == raw["r_child_dry_mouth"]["script_id"] == "s_red_child"


def test_the_split_items_have_no_told_confirmation_until_signed(repo: PackRegistry) -> None:
    """Revision 33's confirmation was for the old two-part question; the re-drafted ones are not signed, so a
    told "yes" gets the generic told check (decision 152's fallback)."""
    pack = repo.pack("pediatri")
    for item_id in SPLIT:
        assert pack.items[item_id].text_told_tr is None and pack.items[item_id].text_told_proxy_tr is None
    old = "ağzının çok kuru olduğunu ve ağlarken gözyaşı gelmediğini"
    assert old not in (REPO_PACKS / "common_cocuk.yaml").read_text(encoding="utf-8")
    for lang in ("en", "ar", "ru"):
        loc = repo.localized("pediatri", lang)
        for item_id in SPLIT:
            assert f"item:{item_id}:told" not in loc.clips, (lang, item_id)
    review = (REPO_PACKS.parents[1] / "docs" / "review" / "signoff-r38.md").read_text(encoding="utf-8")
    assert "Çocuğunuzun her zamankinden çok daha az çiş yaptığını söylediniz. Doğru anladım mı?" in review
    assert "Çocuğunuzun ağzının çok kuru olduğunu ya da ağlarken gözyaşı gelmediğini söylediniz." in review


# --------------------------------------------------------------------------- (1) the family counts


def test_family_counts_follow_decision_151_with_revision_31s_tier() -> None:
    items = _by_id(_raw("common")["items"])
    for item_id in D6:
        assert items[item_id]["tier"] == "T2" and items[item_id]["doctor_completes"] is True, item_id
    block = _by_id(_raw("common")["order_last"])["ol_family_block"]["items"]
    assert set(D6) <= set(block)


def test_family_counts_are_asked_only_where_a_department_asks_them(repo: PackRegistry) -> None:
    for d in repo.departments():
        if d.code == "pediatri":
            continue
        pack = repo.pack(d.code)
        for item_id in ("siblings_sisters", "siblings_brothers"):
            assert pack.items[item_id].doctor_completes, (d.code, item_id)
        children = pack.items["children_any"]
        if d.code == "kadin_dogum":
            assert not children.doctor_completes and children.tier == "T1"
        else:
            assert children.doctor_completes, d.code


# --------------------------------------------------------------------------- the record


def test_revision_38_is_recorded_as_a_pending_draft(repo: PackRegistry) -> None:
    text = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    assert "**Signed (revision 37).**" in text
    assert "Revision 38 (2026-12-23, DRAFT) is **pending the owner's sign-off**" in text
    row = next(line for line in text.splitlines() if line.startswith("| 38 |"))
    assert "DRAFT, not signed" in row and row.endswith("| pending, not signed |")
    record = read_signoff_record(REPO_PACKS / "SIGNOFF.md")
    hashes = {d.code: repo.pack_hash(d.code) for d in repo.departments()}
    assert set(wording_status(hashes, record).values()) == {"pending"}
    assert r38_draft.pending_hashes() == set(hashes.items())
    for name, version in r38_draft.VERSIONS.items():
        raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
        assert yaml.safe_load(raw)["version"] == version, name
        assert "Pack revision 38 (DRAFT, pending the owner's sign-off" in raw, name
