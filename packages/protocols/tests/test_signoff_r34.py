"""Clinical sign-off revision 34 (hotfix, owner decision 155, 2026-12-22, clinician role; red-flag audit
item 1).

In ``kadin_dogum`` the signed pre-eclampsia warning-sign items of ``ddx_obgyn``
(``obs_severe_headache_vision``, ``obs_upper_abdominal_pain``, ``obs_sudden_swelling``; wording unchanged)
make the visit RED from 20 weeks of pregnancy (the signed week question ``gestation_weeks`` >= 20, asked once
``pregnancy`` is yes). Before 20 weeks, or with the week not answered, the signed YELLOW rule
``y_obs_preeclampsia_symptom`` still applies (non-red on the pod, owner decision 145). A woman who is not
pregnant is unchanged.

The booth flow over the API is in ``services/api/tests/test_preeclampsia_hotfix.py``.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, previsit
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.frontier import red_rule_inputs
from onvizit_protocols.i18n import load_pending_proxy, load_translation, source_sha256, translation_problems
from onvizit_protocols.triage import evaluate

PENDING = load_pending_proxy(REPO_PACKS / "i18n_pending" / "proxy_drafts.yaml")

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
DEPT = "kadin_dogum"
THRESHOLD = {"value": 20, "signoff": {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-22"}}
RED_TEXT = "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."
#: rule id -> the signed ddx_obgyn item it reads
RULES = {
    "r_obs_preeclampsia_headache_vision": "obs_severe_headache_vision",
    "r_obs_preeclampsia_upper_abdominal_pain": "obs_upper_abdominal_pain",
    "r_obs_preeclampsia_sudden_swelling": "obs_sudden_swelling",
}
#: The signed words of revision 11, unchanged by revision 34.
SIGNED_ITEMS = {
    "obs_severe_headache_vision": (
        "Gebelikte şiddetli baş ağrısı ya da görme bozukluğu",
        "Şiddetli bir baş ağrınız ya da gözünüzün önünde ışık çakması, bulanık görme gibi bir değişiklik "
        "var mı?",
    ),
    "obs_upper_abdominal_pain": (
        "Gebelikte mide üstünde ya da sağ üstte ağrı",
        "Mide çukurunuzda ya da karnınızın sağ üst tarafında ağrı var mı?",
    ),
    "obs_sudden_swelling": (
        "Gebelikte yüzde, elde ya da ayakta ani şişlik",
        "Son günlerde yüzünüzde, ellerinizde ya da ayaklarınızda birden artan bir şişlik oldu mu?",
    ),
}
YELLOW = "y_obs_preeclampsia_symptom"
AT = datetime(2026, 12, 22, 12, 0, tzinfo=UTC)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _by_id(rows: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in rows or ()}


def _pregnant(weeks: int | None, **symptoms: str) -> dict[str, Any]:
    values: dict[str, Any] = {"sex": "kadin", "pregnancy": "yes"}
    if weeks is not None:
        values["gestation_weeks"] = weeks
    return values | {item: "no" for item in RULES.values()} | symptoms


# --------------------------------------------------------------------------- the pack


def test_the_rules_read_the_signed_items_gated_at_20_weeks_with_the_signed_red_script() -> None:
    raw = _raw(DEPT)
    # pack revision 35 (decision 158; test_signoff_r35) bumped it again; 0.1.9: combined at integration with
    # revision 33 (decision 160) on the hospital line, no wording change
    assert raw["version"] == "0.1.9"
    text = (REPO_PACKS / f"{DEPT}.yaml").read_text(encoding="utf-8")
    assert "Pack revision 34" in text and "decision 155" in text
    rules = _by_id(raw["red_rules"])
    for rule_id, item in RULES.items():
        assert rules[rule_id] == {
            "id": rule_id,
            "when": {
                "all": [
                    {"item": item, "eq": "yes"},
                    {
                        "any": [
                            {"item": "gestation_weeks", "gte": THRESHOLD},
                            # Pack revision 35 (owner decision 158): a "Bilmiyorum" to the week, too.
                            {"item": "gestation_weeks", "eq": "unknown"},
                        ]
                    },
                ]
            },
            "script_id": "s_red_kadin_dogum",
        }
    assert _by_id(raw["red_scripts"])["s_red_kadin_dogum"]["text_tr"] == RED_TEXT


def test_the_obstetric_red_flags_come_before_the_signs_and_the_week() -> None:
    """Ordering only (sim review r26 N1): the RED-rule inputs of revision 34 never jump ahead of a told
    obstetric red flag."""
    edges = {(e["before"], e["after"]) for e in _raw(DEPT)["precedence"]}
    flags = (
        "preg_vaginal_bleeding",
        "preg_severe_abdominal_pain",
        "preg_reduced_movements",
        "preg_fluid_leak",
    )
    for flag in flags:
        for later in (*RULES.values(), "gestation_weeks"):
            assert (flag, later) in edges, (flag, later)
    nxt = ENGINE.static_next(_flow2({"pregnancy": "yes"}))
    assert (nxt if isinstance(nxt, str) else nxt["item_id"]) in flags, nxt


def test_the_signed_wording_and_the_yellow_rule_are_unchanged() -> None:
    raw = _raw("ddx_obgyn")
    assert raw["version"] == "0.1.0"
    items = _by_id(raw["items"])
    for item_id, (label, text) in SIGNED_ITEMS.items():
        item = items[item_id]
        assert (item["label_tr"], item["text_tr"], item["tier"], item["module"]) == (
            label,
            text,
            "T1",
            "obs_pregnant",
        )
        assert "red_flag" not in item, item_id
    yellow = _by_id(raw["yellow_rules"])[YELLOW]
    assert yellow["when"] == {"any": [{"item": i, "eq": "yes"} for i in SIGNED_ITEMS]}
    assert yellow["staff_note_tr"] == (
        "Gebelikte baş ağrısı, görme, epigastrik ağrı ya da ani ödem: tansiyon ölçümü ve hekime bildirin"
    )
    # The week question the gate reads is the signed common item, asked once a pregnancy is said.
    week = _by_id(_raw("common")["items"])["gestation_weeks"]
    assert (week["text_tr"], week["tier"], week["min"], week["max"]) == (
        "Kaç haftalık gebesiniz?",
        "T1",
        1,
        42,
    )


def test_only_kadin_dogum_has_the_rules() -> None:
    for dept in (d.code for d in REG.departments()):
        ids = {r.id for r in REG.pack(dept).red_rules}
        assert bool(ids & set(RULES)) == (dept == DEPT), dept


# --------------------------------------------------------------------------- the levels


def test_24_weeks_with_a_severe_headache_and_visual_disturbance_is_red_with_labelled_sources() -> None:
    pack = REG.pack(DEPT)
    values = _pregnant(24, obs_severe_headache_vision="yes")
    result = evaluate(pack, values)
    assert result.level == "RED" and result.red_rule == "r_obs_preeclampsia_headache_vision"
    assert result.red_script_id == "s_red_kadin_dogum"
    assert YELLOW in result.rules_fired  # the signed staff note is kept next to the red
    (source,) = previsit.red_sources(pack, values, AT)
    assert source["rule_id"] == "r_obs_preeclampsia_headache_vision"
    # The reason is the signed item label first, then the pregnancy facts that gate it.
    assert source["label_tr"] == ("Gebelikte şiddetli baş ağrısı ya da görme bozukluğu, Gebelik haftası")


@pytest.mark.parametrize(("rule_id", "item_id"), sorted(RULES.items()))
def test_each_sign_from_20_weeks_is_red(rule_id: str, item_id: str) -> None:
    pack = REG.pack(DEPT)
    for weeks in (20, 24, 36, 42):
        result = evaluate(pack, _pregnant(weeks, **{item_id: "yes"}))
        assert result.level == "RED" and result.red_rule == rule_id, weeks
        (source,) = previsit.red_sources(pack, _pregnant(weeks, **{item_id: "yes"}), AT)
        assert source["label_tr"].startswith(SIGNED_ITEMS[item_id][0] + ", "), source


@pytest.mark.parametrize("weeks", [1, 12, 19, None])
def test_before_20_weeks_or_with_no_week_the_existing_yellow_rule_applies(weeks: int | None) -> None:
    pack = REG.pack(DEPT)
    values = _pregnant(weeks, obs_severe_headache_vision="yes", obs_upper_abdominal_pain="yes")
    result = evaluate(pack, values)
    assert result.level == "YELLOW" and YELLOW in result.rules_fired, weeks
    assert not set(RULES) & set(result.rules_fired)
    assert previsit.red_sources(pack, values, AT) == []


def test_a_woman_who_is_not_pregnant_is_unchanged() -> None:
    """The warning signs and the week question are asked only once the pregnancy is "yes": a woman who
    says "no" or "Bilmiyorum" is never asked them, and no new rule reads her answers."""
    pack = REG.pack(DEPT)
    for pregnancy in ("no", "unknown"):
        state = _flow2({"pregnancy": pregnancy})
        open_items = set(state.active_items) | set(state.eligible) | set(state.askable)
        assert not ({"gestation_weeks", *RULES.values()} & open_items), pregnancy
        assert state.staff_triage["clinical_severity"] == "non_red" and state.red_marks == [], pregnancy
        result = evaluate(pack, {"sex": "kadin", "pregnancy": pregnancy})
        assert not set(RULES) & set(result.rules_fired), pregnancy


def test_pregnancy_itself_is_not_a_red_rule_input() -> None:
    """Sim review r23 C1: an alert row on ``pregnancy`` alone still alerts nobody and is refused."""
    reads = red_rule_inputs(REG.pack(DEPT))
    assert "pregnancy" not in reads
    assert {"gestation_weeks", *RULES.values()} <= reads


# --------------------------------------------------------------------------- the pod (flow 2)


def _flow2(answers: dict[str, Any]) -> Any:
    log = Log()
    log.add("session_started", department_booked=DEPT, language="tr", flow=2)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=DEPT)
    log.add("identity_verified", age_years=31, sex="kadin")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    for item_id, value in answers.items():
        log.answer(item_id, value)
    return ENGINE.replay(log.events)


def test_on_the_pod_24_weeks_is_red_and_12_weeks_non_red() -> None:
    red = _flow2({"pregnancy": "yes", "gestation_weeks": 24, "obs_severe_headache_vision": "yes"})
    assert red.staff_triage["clinical_severity"] == "red"
    assert red.staff_triage["rules_fired"] == ["r_obs_preeclampsia_headache_vision"]
    (mark,) = red.red_marks
    assert mark["items"] == ["obs_severe_headache_vision", "gestation_weeks"]
    assert red.triage["level"] is None and red.screen not in ("red", "red_core")
    early = _flow2({"pregnancy": "yes", "gestation_weeks": 12, "obs_severe_headache_vision": "yes"})
    assert early.staff_triage["clinical_severity"] == "non_red" and early.red_marks == []
    # The week told after the symptom marks it red at that answer.
    late = _flow2({"pregnancy": "yes", "obs_upper_abdominal_pain": "yes", "gestation_weeks": 28})
    assert late.staff_triage["rules_fired"] == ["r_obs_preeclampsia_upper_abdominal_pain"]


# --------------------------------------------------------------------------- the record


def test_translations_are_re_pinned_with_no_new_text() -> None:
    spec = PackSpec.model_validate(_raw(DEPT))
    for lang in ("en", "ar", "ru"):
        path = REPO_PACKS / "i18n" / lang / f"{DEPT}.yaml"
        raw = path.read_text(encoding="utf-8")
        assert "Re-pinned to pack revision 34 (owner decision 155, 2026-12-22)" in raw, lang
        tr = load_translation(path)
        assert tr.source_sha256 == source_sha256(spec), lang
        # C-MED ruling (i), 2026-12-29: the relative's lines listed as pending may be missing, nothing else.
        assert translation_problems(spec, tr, PENDING) == [], lang


def test_signoff_records_revision_34() -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text for n in (34, 35, 36, 37, 38, 39, 40, 41)
    )  # 35: the week unknown; later revisions
    head = text.split("## Status", 1)[0]
    assert (
        "revision 34 (hotfix: the pre-eclampsia warning signs red from 20 weeks) by the clinician "
        "(role only), recorded by Vivax Teknoloji on the clinical owner's instruction" in head
    )
    # With revision 31 (decision 134) on the hospital line: "28–31 and 34".
    assert any(f"2026-12-22 (revisions 28–{n} and 34)" in head for n in (30, 31))
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 34 "))
    assert "owner decision 155" in para and "no new patient-facing wording" in para
    for rule_id, item in RULES.items():
        assert f"`{rule_id}`" in para and f"`{item}`" in para
    row = next(line for line in text.splitlines() if line.startswith("| 34 |"))
    assert "decision 155" in row and row.endswith(
        "| The clinician (role only), 2026-12-22, decision 155; recorded by `Vivax Teknoloji` on the "
        "clinical owner's instruction |"
    )
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M)
    # The revision-34 hash stays as history after revision 35; the current hash is the department's last row
    # (later revisions add other departments' rows after it).
    assert (DEPT, "c4a0dcaee2413ad509d6d752ad340f23e09996527098db4acbd1f7d43bcabfde") in rows
    assert [r for r in rows if r[0] == DEPT][-1] == (DEPT, REG.pack_hash(DEPT))
    assert (DEPT, "a527eb50fae0b38c4ff3b2d92777df0da4ba490338b292d88d7ac480f7065abf") in rows
    for dept in (d.code for d in REG.departments()):
        assert (dept, REG.pack_hash(dept)) in rows, dept
