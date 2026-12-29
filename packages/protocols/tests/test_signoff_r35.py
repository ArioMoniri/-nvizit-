"""Clinical sign-off revision 35 (owner decision 158, 2026-12-23, clinician role).

Extends revision 34 (decision 155): in ``kadin_dogum`` a pregnant patient who says yes to any of the signed
pre-eclampsia warning signs (``obs_severe_headache_vision``, ``obs_upper_abdominal_pain``,
``obs_sudden_swelling``; sudden swelling stays among them) and answers the week question ``gestation_weeks``
"Bilmiyorum" is RED, the same as from 20 weeks. Only a real "Bilmiyorum" counts: a week never asked (not
pregnant, or the question not reached) is no answer. Wording unchanged.

The booth flow over the API is in ``services/api/tests/test_preeclampsia_hotfix.py``.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, previsit
from onvizit_protocols.decision_model import parse_table, validate_table
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.frontier import red_rule_inputs
from onvizit_protocols.i18n import load_pending_proxy, load_translation, source_sha256, translation_problems
from onvizit_protocols.triage import evaluate

PENDING = load_pending_proxy(REPO_PACKS / "i18n_pending" / "proxy_drafts.yaml")

REG = PackRegistry.load(REPO_PACKS)
ENGINE = SessionEngine(REG)
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
DECISION = Path(__file__).resolve().parents[3] / "content" / "decision"
DEPT = "kadin_dogum"
RULES = {
    "r_obs_preeclampsia_headache_vision": "obs_severe_headache_vision",
    "r_obs_preeclampsia_upper_abdominal_pain": "obs_upper_abdominal_pain",
    "r_obs_preeclampsia_sudden_swelling": "obs_sudden_swelling",
}
LABELS = {
    "obs_severe_headache_vision": "Gebelikte şiddetli baş ağrısı ya da görme bozukluğu",
    "obs_upper_abdominal_pain": "Gebelikte mide üstünde ya da sağ üstte ağrı",
    "obs_sudden_swelling": "Gebelikte yüzde, elde ya da ayakta ani şişlik",
}
YELLOW = "y_obs_preeclampsia_symptom"
THRESHOLD = {"value": 20, "signoff": {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-22"}}
R34_HASH = "c4a0dcaee2413ad509d6d752ad340f23e09996527098db4acbd1f7d43bcabfde"
AT = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _pregnant(weeks: Any, **symptoms: str) -> dict[str, Any]:
    values: dict[str, Any] = {"sex": "kadin", "pregnancy": "yes"}
    if weeks is not None:
        values["gestation_weeks"] = weeks
    return values | {item: "no" for item in RULES.values()} | symptoms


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


# --------------------------------------------------------------------------- the pack


def test_each_rule_reads_the_signed_threshold_or_a_bilmiyorum_to_the_week() -> None:
    raw = _raw(DEPT)
    # 0.1.9: combined at integration with revision 33 (decision 160) on the hospital line, no wording change
    # 0.1.10: pack revision 45 (C-SIM verify-5 finding 10) asks the pre-eclampsia signs first, ordering only
    assert raw["version"] == "0.1.10"
    text = (REPO_PACKS / f"{DEPT}.yaml").read_text(encoding="utf-8")
    assert "Pack revision 35" in text and "decision 158" in text
    rules = {r["id"]: r for r in raw["red_rules"]}
    for rule_id, item in RULES.items():
        assert rules[rule_id] == {
            "id": rule_id,
            "when": {
                "all": [
                    {"item": item, "eq": "yes"},
                    {
                        "any": [
                            {"item": "gestation_weeks", "gte": THRESHOLD},
                            {"item": "gestation_weeks", "eq": "unknown"},
                        ]
                    },
                ]
            },
            "script_id": "s_red_kadin_dogum",
        }
    # The week question takes "Bilmiyorum" (the pack's default) and its wording is the signed one.
    week = REG.pack(DEPT).items["gestation_weeks"]
    assert week.allow_unknown and week.text_tr == "Kaç haftalık gebesiniz?"


# --------------------------------------------------------------------------- the levels


@pytest.mark.parametrize(("rule_id", "item_id"), sorted(RULES.items()))
def test_the_week_unknown_with_a_sign_is_red_with_the_20_week_label(rule_id: str, item_id: str) -> None:
    pack = REG.pack(DEPT)
    values = _pregnant("unknown", **{item_id: "yes"})
    result = evaluate(pack, values)
    assert result.level == "RED" and result.red_rule == rule_id
    assert result.red_script_id == "s_red_kadin_dogum"
    (source,) = previsit.red_sources(pack, values, AT)
    assert source["rule_id"] == rule_id
    # The same label as at 20 weeks and later (test_signoff_r34).
    assert source["label_tr"] == f"{LABELS[item_id]}, Gebelik haftası"
    at_24 = previsit.red_sources(pack, _pregnant(24, **{item_id: "yes"}), AT)
    assert [s["label_tr"] for s in at_24] == [source["label_tr"]]


def test_the_week_unknown_with_no_sign_is_not_red() -> None:
    result = evaluate(REG.pack(DEPT), _pregnant("unknown"))
    assert result.level != "RED" and not set(RULES) & set(result.rules_fired)


@pytest.mark.parametrize("weeks", [12, 19, None])
def test_before_20_weeks_or_with_the_week_never_asked_a_sign_stays_non_red(weeks: int | None) -> None:
    """A week never asked is no answer: only a real "Bilmiyorum" counts."""
    pack = REG.pack(DEPT)
    values = _pregnant(weeks, obs_sudden_swelling="yes")
    result = evaluate(pack, values)
    assert result.level == "YELLOW" and YELLOW in result.rules_fired, weeks
    assert not set(RULES) & set(result.rules_fired)
    assert previsit.red_sources(pack, values, AT) == []


def test_not_pregnant_or_pregnancy_unknown_never_reaches_the_week() -> None:
    pack = REG.pack(DEPT)
    for pregnancy in ("no", "unknown"):
        state = _flow2({"pregnancy": pregnancy})
        open_items = set(state.active_items) | set(state.eligible) | set(state.askable)
        assert not ({"gestation_weeks", *RULES.values()} & open_items), pregnancy
        assert state.staff_triage["clinical_severity"] == "non_red", pregnancy
        result = evaluate(pack, {"sex": "kadin", "pregnancy": pregnancy, "obs_sudden_swelling": "yes"})
        assert not set(RULES) & set(result.rules_fired), pregnancy


def test_on_the_pod_the_week_unknown_with_a_sign_is_red() -> None:
    red = _flow2({"pregnancy": "yes", "gestation_weeks": "unknown", "obs_sudden_swelling": "yes"})
    assert red.staff_triage["clinical_severity"] == "red"
    assert red.staff_triage["rules_fired"] == ["r_obs_preeclampsia_sudden_swelling"]
    (mark,) = red.red_marks
    assert mark["items"] == ["obs_sudden_swelling", "gestation_weeks"]
    assert red.triage["level"] is None and red.screen not in ("red", "red_core")
    # The "Bilmiyorum" told before the sign marks it red at the sign's answer.
    late = _flow2({"pregnancy": "yes", "obs_upper_abdominal_pain": "yes", "gestation_weeks": "unknown"})
    assert late.staff_triage["rules_fired"] == ["r_obs_preeclampsia_upper_abdominal_pain"]
    calm = _flow2({"pregnancy": "yes", "gestation_weeks": "unknown", "obs_sudden_swelling": "no"})
    assert calm.staff_triage["clinical_severity"] == "non_red" and calm.red_marks == []


def test_pregnancy_alone_is_still_refused_as_an_alert_row() -> None:
    """Sim review r23 C1: ``pregnancy`` is not a leaf of the rules, so an alert row on it alone alerts
    nobody and the decision-table check still refuses it."""
    pack = REG.pack(DEPT)
    reads = red_rule_inputs(pack)
    assert "pregnancy" not in reads and {"gestation_weeks", *RULES.values()} <= reads
    raw = yaml.safe_load((DECISION / f"{DEPT}.yaml").read_text(encoding="utf-8"))
    assert validate_table(parse_table(raw), pack) == []
    raw["alerts"] = [*raw["alerts"], {"cues": ["bebek kipirda"], "items": ["pregnancy"]}]
    errors = validate_table(parse_table(raw), pack)
    assert len(errors) == 1 and "names no red-flag item and no RED-rule input" in errors[0], errors


# --------------------------------------------------------------------------- the record


def test_translations_are_re_pinned_with_no_new_text() -> None:
    spec = PackSpec.model_validate(_raw(DEPT))
    for lang in ("en", "ar", "ru"):
        path = REPO_PACKS / "i18n" / lang / f"{DEPT}.yaml"
        raw = path.read_text(encoding="utf-8")
        assert "Re-pinned to pack revision 35 (owner decision 158, 2026-12-23)" in raw, lang
        tr = load_translation(path)
        assert tr.source_sha256 == source_sha256(spec), lang
        # C-MED ruling (i), 2026-12-29: the relative's lines listed as pending may be missing, nothing else.
        assert translation_problems(spec, tr, PENDING) == [], lang


def test_signoff_records_revision_35() -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text for n in (35, 36, 37, 38, 39, 40, 41)
    )  # or a later revision
    head = text.split("## Status", 1)[0]
    assert (
        "revision 35 (the pre-eclampsia warning signs red with the week unknown) by the clinician "
        "(role only), owner decision 158" in head
    )
    # With the later revisions of the day (33 and 36 to 39) on the hospital line: "revisions 33 and 35–39".
    assert any(d in head for d in ("2026-12-23 (revision 35)", "2026-12-23 (revisions 33 and 35–39)"))
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 35 "))
    assert "owner decision 158" in para and "no new patient-facing wording" in para
    assert "Bilmiyorum" in para and "a week never asked" in para
    for rule_id, item in RULES.items():
        assert f"`{rule_id}`" in para and f"`{item}`" in para
    row = next(line for line in text.splitlines() if line.startswith("| 35 |"))
    assert "decision 158" in row and row.endswith("| The clinician (role only), 2026-12-23, decision 158 |")
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    rows = re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M)
    # The new hash is the department's last row, from PackRegistry.pack_hash; the revision-34 row stays as
    # history (later revisions add other departments' rows after it).
    assert [r for r in rows if r[0] == DEPT][-1] == (DEPT, REG.pack_hash(DEPT))
    assert (DEPT, R34_HASH) in rows
    for dept in (d.code for d in REG.departments()):
        assert (dept, REG.pack_hash(dept)) in rows, dept
