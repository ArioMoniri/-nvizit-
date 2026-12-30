"""Pack revision 38 (signed by the owner in the clinician role, decision 201, 2026-12-23;
docs/review/signoff-r38.md): the reconciliation of the signed revisions 31 (decisions 134 and 143) and 33
(decision 160, with 36 and 37), drafted apart.

- No red flag is lost: every red-flag item, RED rule and YELLOW rule of each department in revision 31 and in
  revision 33 (snapshot ``fixtures/r38_signed_red_rules.json``, taken from the two signed branches) still
  exists, and an answer set that fires it there gives the same level here (a RED rule fires by its own id).
  Green vomit is asked once (decision 201): revision 31's ``child_bilious_vomit`` is retired into revision
  33's always-asked ``child_green_vomit``, so its answers fire ``r_child_green_vomit``.
- (1) The family counts follow decision 151 (``doctor_completes`` in ``common``, asked only where a
  department's ``tier_overrides`` asks them) and keep revision 31's D6 tier (T2) as the default.
- (2) ``child_dehydration`` is revision 31's split question, each half with its own signed told confirmation;
  the told cue "gozyasi yok" names ``child_dry_mouth`` (pediatri decision table 0.1.3).
- (3) fiziksel_tip_rehabilitasyon is the union of both back-pain screens: one module and one trigger that
  open on the back and on either leg, every red flag and rule of both once, one RED script.
- The revision is recorded as signed, every pack hash in the signed table, nothing pending.
"""

from __future__ import annotations

import json
import re
from itertools import product
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from test_signoff_r33 import CURRENT_VERSIONS, R37_NOROLOJI
from test_signoff_r33 import R38_VERSIONS as VERSIONS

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
#: Revision 38's 26 signed hashes (decision 201), as recorded; later revisions (40, 41) add rows after them.
R38_HASHES = {
    "beyin_cerrahisi": "5f339d0e012799ee15dec99245e8dfb44fd02a8e0e38b80f7aa83b6aea598192",
    "dahiliye": "2d3c5c0cde1736af48d0b6e24a365cbe12cb374f2beecd522513de67cd48e353",
    "dermatoloji": "369c95133f59a117f6ff4b12533f13992a7102935f748eec67981e5893bb699c",
    "dis_hekimligi": "3a3cc24697e0b381735195c88fb9dcf1aa2032c50c8f79ca484222554b720317",
    "endokrinoloji": "b32dd5f799ae8f48a3670ef9ae2610540649d503830e46eb7f5bb72fed178775",
    "enfeksiyon_hastaliklari": "35f055e2d051707289cf2fcd6f19d66aa3bd77da64c060d655100b866cf2bca1",
    "fiziksel_tip_rehabilitasyon": "74cc4cb1e966d0d6e60199fe40814a464cfeaae2fc2ed3a5a6538c2091a934b7",
    "gastroenteroloji": "478b9fd3e3388d63208b870d9527cd33cb6590fec7bce215e08464b840c75308",
    "genel": "231437b1c7e1992a0c5cc54a0bb61dffdfe6e244777b433d17764c939174044b",
    "genel_cerrahi": "093dbcbdeb214cac498ebfb81636db7e201e4bb347762a11549082b1950df239",
    "gogus_hastaliklari": "443e1a7f251a72b9ee7e75831aa51a0891e9c2c0bc743fc6a6b11bbaceb1e527",
    "goz_hastaliklari": "71b45a6f44d89530899af721ca9582562aa63dce2449e3f04585fd5ae96cb6f9",
    "hematoloji": "0328b441e804935cafd3b24d06a8aa36ebe7356d9b67410315a1e8b156fabc3f",
    "kadin_dogum": "c8ecf97f78dccff85b388ce5c6e61e35d05ced2807002e06a9d19f25ef394bc6",
    "kalp_damar_cerrahisi": "5f0d6405b32536a23555fd717301c15d94b5209bad447fc227f26564aac631ce",
    "kardiyoloji": "1b5a007c58951a545b140be2669d313502ee637ec9d841990d0ac44d5379315f",
    "kulak_burun_bogaz": "5044b0370befaadc2ae1aea2429e8c7cb7b846dda14400bbce82c071c52354c8",
    "nefroloji": "5e5d04d69fd1b6cf9abdc979566d836decea4454572a6673d24e98cd0b9ad018",
    "noroloji": "42671c00d63eafb8e773e2c377d2e6d87059f866ceb35e774b56f0df33cd788e",
    "ortopedi": "db3aa5e9a452bafe3e12aa88137026d1e6042e90d9e3083d70f5f467b1676cb4",
    "pediatri": "3fbfb38388ffed2ff95520009bc549479a55ca571232189958197b824650d7aa",
    "plastik_cerrahi": "282039726dddb3b5ad4b47ebda7f0ad839be2b52176954254484b1ff9ba0b456",
    "psikiyatri": "512d60efff66db12b7dbcc65f5ec5ef4e897b89127d76ad3eb9157adfc909b2c",
    "romatoloji": "e64d529ca8c28215cedaedaf4c50b6df5f4e8ad0fdb284cb1fa54be622b90c6a",
    "tibbi_onkoloji": "51cb0cb13f1994be088d3eeea825a2825e7beacddcb3d72a74687ece6b20b13f",
    "uroloji": "caccc96e64d86ecfcc8409b09a119876e47a200f5e4aa1babb0d92af31bbcb58",
}
#: Revision 38's pediatri hash (decision 201), before revision 40 (owner decision 212) changed the pack.
R38_PEDIATRI = "3fbfb38388ffed2ff95520009bc549479a55ca571232189958197b824650d7aa"
#: Revision 38's kadin_dogum hash, before the hospital line combined it with revisions 34 and 35.
R38_KADIN_DOGUM = "c8ecf97f78dccff85b388ce5c6e61e35d05ced2807002e06a9d19f25ef394bc6"
#: Decision 201: revision 31's after-belly-ache green-vomit question is retired into revision 33's
#: always-asked one.
RETIRED_ITEMS = {("pediatri", "child_bilious_vomit"): "child_green_vomit"}
RETIRED_RULES = {("pediatri", "r_child_bilious_vomit"): "r_child_green_vomit"}
#: Pack revision 44 (owner, 2026-12-26; C-MED (a): no RED rule reads it): severity is RED or not-red only.
#: Pack revision 44 (SIGNOFF.md row 44, owner 2026-12-26): retired since the snapshot, recorded in it.
RETIRED_YELLOW = {
    (d, r["id"]) for r in SNAPSHOT["retired"] if r["level"] == "YELLOW" for d in r["departments"]
}
#: The told confirmations of the split items (decision 201), word for word.
TOLD = {
    "child_dehydration": (
        "Çocuğunuzun her zamankinden çok daha az çiş yaptığını söylediniz. Doğru anladım mı?",
        "Çocuğun her zamankinden çok daha az çiş yaptığını söylediniz. Doğru anladım mı?",
    ),
    "child_dry_mouth": (
        "Çocuğunuzun ağzının çok kuru olduğunu ya da ağlarken gözyaşı gelmediğini söylediniz. "
        "Doğru anladım mı?",
        "Çocuğun ağzının çok kuru olduğunu ya da ağlarken gözyaşı gelmediğini söylediniz. Doğru anladım mı?",
    ),
}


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


def _today(dept: str, answers: dict[str, Any]) -> dict[str, Any]:
    """The same answers with a retired item's answer given to the item that asks it now."""
    return {RETIRED_ITEMS.get((dept, k), k): v for k, v in answers.items()}


def _rules(side: str, level: str) -> list[tuple[str, str, dict[str, Any]]]:
    rules = [r for r in SNAPSHOT[side]["rules"] if r["level"] == level]
    return [(d, r["id"], r["when"]) for r in rules for d in r["departments"]]


# --------------------------------------------------------------------------- no red flag lost


@pytest.mark.parametrize("side", SIDES)
def test_every_red_flag_of_both_revisions_is_still_a_red_flag(repo: PackRegistry, side: str) -> None:
    for flag, departments in SNAPSHOT[side]["red_flags"].items():
        for dept in departments:
            item_id = RETIRED_ITEMS.get((dept, flag), flag)
            if item_id != flag:
                assert flag not in repo.pack(dept).items, (dept, flag)
            item = repo.pack(dept).items.get(item_id)
            assert item is not None and item.red_flag, (side, dept, item_id)


@pytest.mark.parametrize("side", SIDES)
def test_every_red_rule_of_both_revisions_fires_on_the_same_answers(repo: PackRegistry, side: str) -> None:
    rules = _rules(side, "RED")
    assert len(rules) > 250
    for dept, old_id, when in rules:
        pack = repo.pack(dept)
        rule_id = RETIRED_RULES.get((dept, old_id), old_id)
        assert rule_id in {r.id for r in pack.red_rules}, (side, dept, rule_id)
        result = evaluate(pack, _today(dept, witness(when)))
        assert result.level == "RED" and rule_id in result.rules_fired, (side, dept, rule_id, result)


@pytest.mark.parametrize("side", SIDES)
def test_every_yellow_rule_of_both_revisions_gives_at_least_its_level(repo: PackRegistry, side: str) -> None:
    for dept, rule_id, when in _rules(side, "YELLOW"):
        pack = repo.pack(dept)
        if (dept, rule_id) in RETIRED_YELLOW:
            assert rule_id not in {r.id for r in pack.yellow_rules}, (dept, rule_id)
            continue
        assert rule_id in {r.id for r in pack.yellow_rules}, (side, dept, rule_id)
        answers = witness(when)
        result = evaluate(pack, _today(dept, answers))
        moved = any((dept, k) in RETIRED_ITEMS for k in answers)  # its unknown is the kept item's rule
        fired = rule_id in result.rules_fired or result.level == "RED"
        assert fired or (moved and result.level == "YELLOW"), (side, dept, rule_id, result)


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
    assert raw["version"] == VERSIONS[FTR] == "0.1.3"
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


def test_each_split_item_has_its_own_signed_told_confirmation(repo: PackRegistry) -> None:
    """Revision 33's line for the old two-part question is gone; each half has its own (decision 201)."""
    pack = repo.pack("pediatri")
    for item_id, (told, proxy) in TOLD.items():
        assert (pack.items[item_id].text_told_tr, pack.items[item_id].text_told_proxy_tr) == (told, proxy)
    old = "ağzının çok kuru olduğunu ve ağlarken gözyaşı gelmediğini"
    assert old not in (REPO_PACKS / "common_cocuk.yaml").read_text(encoding="utf-8")
    for lang in ("en", "ar", "ru"):
        loc = repo.localized("pediatri", lang)
        for item_id in TOLD:
            for key in (f"item:{item_id}:told", f"item:{item_id}:told_proxy"):
                assert key in loc.clips, (lang, key)


def test_the_tears_cue_names_the_mouth_and_tears_item() -> None:
    path = REPO_PACKS.parents[1] / "content" / "decision" / "pediatri.yaml"
    table = yaml.safe_load(path.read_text(encoding="utf-8"))
    assert table["version"] == "0.1.3"
    assert table["signoff"] == {
        "role": "clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-23",
        "revision": 38,
        "decision": 201,
    }
    rows = {cue: row["items"] for row in table["alerts"] for cue in row["cues"]}
    assert rows["gozyasi yok"] == ["child_dry_mouth"]
    assert rows["bez kuru"] == rows["hic idrar yapm"] == ["child_dehydration"]
    assert rows["yesil kus"] == ["child_green_vomit"]


def test_green_vomit_is_asked_once(repo: PackRegistry) -> None:
    pack = repo.pack("pediatri")
    assert "child_bilious_vomit" not in pack.items
    assert "r_child_bilious_vomit" not in {r.id for r in pack.red_rules}
    kept = pack.items["child_green_vomit"]
    # Revision 40 (owner decision 212; test_signoff_r40): the past and the present.
    want = ("Çocuğunuz yeşil renkli kustu mu ya da kusuyor mu?", "T0", True, None)
    assert (kept.text_tr, kept.tier, kept.red_flag, kept.module) == want
    assert evaluate(pack, {"child_green_vomit": "yes", "severity": 3}).red_rule == "r_child_green_vomit"
    unknown = evaluate(pack, {"child_green_vomit": "unknown", "severity": 3})
    assert unknown.level == "YELLOW" and "y_child_r33_red_flag_unknown" in unknown.rules_fired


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


def test_revision_38_is_recorded_as_signed(repo: PackRegistry) -> None:
    text = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    assert any(f"**Signed (revision {n}).**" in status for n in (38, 39, 40, 41))  # 39: decision 195
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 38 "))
    assert "owner decision 201" in para and all(t in para for t, _ in TOLD.values())
    row = next(line for line in text.splitlines() if line.startswith("| 38 |"))
    assert row.endswith(
        "| The clinician (role only), 2026-12-23, decision 201; signed by the clinical owner |"
    )
    record = read_signoff_record(REPO_PACKS / "SIGNOFF.md")
    hashes = {d.code: repo.pack_hash(d.code) for d in repo.departments()}
    assert set(wording_status(hashes, record).values()) == {"signed"} and record.pending == {}
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M)
    # Revision 38's 26 rows follow revision 37's noroloji row; later revisions add rows after them.
    at = rows.index(("noroloji", R37_NOROLOJI)) + 1
    r38 = dict(rows[at : at + 26])
    assert sorted(r38) == sorted(hashes)
    # Revision 38's own hashes, by value: revision 40 changed pediatri, the hospital line combined
    # kadin_dogum at integration, and revision 41 (owner decision 214) every pack that includes common.
    assert r38 == R38_HASHES
    assert (r38["pediatri"], r38["kadin_dogum"]) == (R38_PEDIATRI, R38_KADIN_DOGUM)
    assert dict(rows) == {**dict(rows), **hashes}  # every current hash is its department's last row
    for name in VERSIONS:
        raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
        assert yaml.safe_load(raw)["version"] == CURRENT_VERSIONS[name], name
        assert "Pack revision 38 (signed, owner decision 201" in raw and "DRAFT" not in raw, name
