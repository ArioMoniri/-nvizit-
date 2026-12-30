"""Pack revision 17 (2026-12-15): the 18 items the clinical owner approved ("Approve all 18"; item 1 decided
as RED), built from the simulation reviews of rounds 19 and 20 and signed by roles only (the clinician and
Vivax Teknoloji) on the owner's instruction. One test (or more) per item; the item numbers are those of
docs/review/clinical-signoff-r17-2026-12-15.md. Items 11 and 16 are partly built and items 13 and 18 are not
built (the record says why); their tests pin what is built and what is unchanged. See
content/packs/SIGNOFF.md."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_r9_reader import term
from test_signoff_r10 import asked_in_order, start

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.decision_model import (
    alert_cues,
    dedupe_actions,
    load_tables,
    match_alerts,
    parse_table,
    validate_table,
)
from onvizit_protocols.story import STAFF_PREGNANT_STATED, story_text
from onvizit_protocols.summary import build_patient_summary
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
DECISION = REPO_PACKS.parent / "decision"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r17-2026-12-15.md"
SECTION = "## Packs, decision tables and staff text — revision 17"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-15"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-15"}
VERSIONS = {
    "common": "0.1.9",
    "common_cocuk": "0.1.4",
    "ddx_abdominal_pain": "0.1.5",
    "ddx_headache": "0.1.5",
    "genel_cerrahi": "0.1.5",
    "gogus_hastaliklari": "0.1.6",
    "kardiyoloji": "0.1.8",
    "noroloji": "0.1.7",
    "ortopedi": "0.1.7",
    "uroloji": "0.1.5",
}
TABLE_VERSIONS = {
    "kardiyoloji": "0.1.5",
    "kadin_dogum": "0.1.2",
    "dahiliye": "0.1.5",
    "noroloji": "0.1.4",
    "ortopedi": "0.1.4",
}
N = "needs_check"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


@pytest.fixture(scope="module")
def tables() -> dict[str, Any]:
    return load_tables(DECISION)


def _section() -> str:
    text = SIGNOFF.read_text(encoding="utf-8")
    rest = text[text.index(SECTION) + 3 :]
    return " ".join(rest[: rest.index("\n## ")].split())


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _fires(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> tuple[str, set[str]]:
    result = evaluate(repo.pack(dept), answers)
    return result.level, set(result.rules_fired)


def _ask(
    engine: SessionEngine, dept: str, answers: dict[str, Any], facts: dict[str, Any] | None = None
) -> list[str]:
    log = start(dept, facts)
    log.add("narrative_finished", reason="patient_done")
    return asked_in_order(engine, log, dept, answers)


def _read(dept: str, item_id: str, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(term(dept, item_id), text).candidates]


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_17_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (17, 18, 19, 20, 21, 22, 23, 24, 25, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # the later lists
    row = next(line for line in text.splitlines() if line.startswith("| 17 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-15, on the clinical owner's instruction (clinician and Vivax Teknoloji,"
        " roles only) |"
    )
    section = _section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)
    assert owner is not None
    for where in (row, section, " ".join(REVIEW.read_text(encoding="utf-8").split())):
        assert owner.group(1) not in where
        assert "Approve all 18" in where
    assert "No person's name is recorded" in section and "RED" in section
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []


def test_review_document_has_one_row_per_item() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \|", doc, re.M)
    assert rows == [str(n) for n in range(1, 19)]
    assert "2026-12-15" in doc and "Approve all 18" in doc
    status = {}
    for line in doc.splitlines():
        if m := re.match(r"^\| (\d+) \|", line):
            found = re.search(r"\| (Built|Partly built|Not built)[^|]*\|$", line)
            assert found, line
            status[int(m.group(1))] = found.group(1)
    assert {n for n, s in status.items() if s == "Partly built"} == {1, 11, 16}
    assert {n for n, s in status.items() if s == "Not built"} == {13, 18}


@pytest.mark.parametrize(("name", "version"), sorted(VERSIONS.items()))
def test_changed_packs_carry_their_revision_17_version(name: str, version: str) -> None:
    # Pack revision 18 bumped some again (test_signoff_r18): at least the revision-17 version.
    have = tuple(int(x) for x in _raw(name)["version"].split("."))
    assert have >= tuple(int(x) for x in version.split("."))


@pytest.mark.parametrize(("name", "version"), sorted(TABLE_VERSIONS.items()))
def test_changed_decision_tables_are_signed_in_revision_17(name: str, version: str) -> None:
    raw = (DECISION / f"{name}.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if data["signoff"]["revision"] == 33:  # signed again (owner decision 160; test_signoff_r33)
        assert data["signoff"]["at"] == "2026-12-23" and data["version"] > version, name
        return
    if data["signoff"]["revision"] in (18, 19, 20, 21, 22, 23):  # signed again (test_signoff_r18 to r23)
        at = {18: "2026-12-16", 19: "2026-12-18"}.get(data["signoff"]["revision"], "2026-12-19")
        assert data["signoff"]["at"] == at and data["version"] > version, name
        return
    assert data["version"] == version and data["status"] == "signed"
    assert data["signoff"]["revision"] == 17 and data["signoff"]["at"] == "2026-12-15"
    assert data["signoff"]["recorded_by"] == "Vivax Teknoloji"
    # The signed file, recorded in the revision-17 section.
    assert hashlib.sha256(raw.encode("utf-8")).hexdigest() in _section(), name


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_17_are_signed(repo: PackRegistry, lang: str) -> None:
    section = _section()
    for name in VERSIONS:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        doc = yaml.safe_load(raw)
        if "pack revision 18 and signed off" in raw.splitlines()[0]:  # signed again (test_signoff_r18)
            assert doc["draft"] is False and doc["signoff"] == {**ROLE, "at": "2026-12-16"}, path
        elif "pack revision 19 and signed off" in raw.splitlines()[0]:  # signed again (test_signoff_r19)
            assert doc["draft"] is False and doc["signoff"] == {**ROLE, "at": "2026-12-18"}, path
        elif re.search(r"pack revision 2[0-3] and signed off", raw.splitlines()[0]):  # signed again (r20-r22)
            assert doc["draft"] is False and doc["signoff"] == {**ROLE, "at": "2026-12-19"}, path
        else:
            assert "pack revision 17 and signed off by Vivax Teknoloji" in raw.splitlines()[0], path
            assert doc["draft"] is False and doc["signoff"] == ROLE, path
        assert f"`i18n/{lang}/{name}.yaml`" in section, path
    status = repo.language_status(lang)
    assert status.complete, status.problems


def _signed_numbers(node: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if set(node) == {"value", "signoff"}:
            out.append(node["signoff"])
        for v in node.values():
            out += _signed_numbers(v)
    elif isinstance(node, list):
        for v in node:
            out += _signed_numbers(v)
    return out


def test_new_numbers_are_signed_by_role() -> None:
    marks = [m for name in VERSIONS for m in _signed_numbers(_raw(name)) if m.get("at") == "2026-12-15"]
    assert marks and all(m == NUMBER_SIGNOFF for m in marks)


def test_no_red_or_yellow_rule_was_removed(repo: PackRegistry) -> None:
    """Escalation only: every rule id of revision 16 is still there (the r16 test suite pins their
    behaviour); the new red flags each have a RED rule and an unknown-answer YELLOW (P6)."""
    for dept, ids in {
        "ortopedi": {"y_injury_blood_thinner", "y_cannot_bear_weight", "y_joint_fever", "r_limb_cold_numb"},
        "uroloji": {"y_uro_fever_flank", "r_urinary_retention", "y_red_flag_unknown"},
        "genel_cerrahi": {"r_severe_pain_rigid_abdomen", "r_vomiting_blood"},
        "noroloji": {"r_worst_headache", "y_vision_change"},
        "kardiyoloji": {"y_cp_exertional_breathless", "r_cp_crescendo"},
        "dahiliye": {"y_pregnancy_possible", "y_high_severity"},
    }.items():
        pack = repo.pack(dept)
        have = {r.id for r in [*pack.red_rules, *pack.yellow_rules]}
        assert ids <= have, (dept, ids - have)
    for dept, flags in {
        "uroloji": ["uro_confused", "uro_faint_standing", "uro_no_fluids", "uro_low_urine"],
        "genel_cerrahi": ["severe_pain_rigid_abdomen", "rigid_abdomen"],
    }.items():
        for flag in flags:
            assert repo.pack(dept).items[flag].red_flag
            assert _fires(repo, dept, {flag: "yes"})[0] == "RED", flag
            level, fired = _fires(repo, dept, {flag: "unknown"})
            assert level == "YELLOW" and "y_red_flag_unknown" in fired, flag


# --------------------------------------------------------------------------- 1. blood thinner + head


def test_item_1_a_head_strike_on_a_blood_thinner_is_red(repo: PackRegistry) -> None:
    # Round-20 P4: 83F on warfarin, hit her head on a cupboard.
    persona = {"recent_injury": "yes", "on_blood_thinner": "yes", "fall_head_strike": "yes", "age_years": 83}
    level, fired = _fires(repo, "ortopedi", persona)
    assert level == "RED" and "r_anticoag_head_strike" in fired
    # Not without the blood thinner, nor without the blow: the signed YELLOW stays.
    for answers in (
        {"recent_injury": "yes", "fall_head_strike": "yes", "age_years": 83},
        {"recent_injury": "yes", "on_blood_thinner": "yes", "fall_head_strike": "no", "age_years": 83},
    ):
        level, fired = _fires(repo, "ortopedi", answers)
        assert level != "RED" and "r_anticoag_head_strike" not in fired, answers
    assert "y_injury_blood_thinner" in _fires(repo, "ortopedi", {**persona, "fall_head_strike": "no"})[1]
    rule = next(r for r in repo.pack("ortopedi").red_rules if r.id == "r_anticoag_head_strike")
    assert rule.script_id == "s_red_ortho"


def test_item_1_a_known_blood_thinner_asks_the_head_strike_first(engine: SessionEngine) -> None:
    log = start("ortopedi")
    log.add("narrative_finished", reason="patient_done")
    log.answer("recent_injury", "yes")
    log.answer("on_blood_thinner", "yes")
    asked = asked_in_order(engine, log, "ortopedi", {"fall_head_strike": "yes"})
    assert asked == ["fall_head_strike"]  # the next question, and RED once it is "yes"


def test_item_1_the_head_injury_questions(repo: PackRegistry, engine: SessionEngine) -> None:
    pack = repo.pack("ortopedi")
    texts = {
        "head_injury_loc": "Başınızı vurduğunuzda kısa bir süre de olsa bayıldınız mı?",
        "head_injury_drowsy": "Başınızı vurduktan sonra aşırı uyku hâli ya da kafa karışıklığı oldu mu?",
        "head_injury_vomiting": "Başınızı vurduktan sonra kustunuz mu?",
        "head_injury_headache": "Başınızı vurduktan sonra baş ağrınız oldu mu?",
        "head_injury_hours": "Başınızı vuralı yaklaşık kaç saat oldu?",
    }
    for item_id, text in texts.items():
        item = pack.items[item_id]
        assert item.text_tr == text and item.module == "head_injury_detail" and item.tier == "T1", item_id
    asked = _ask(engine, "ortopedi", {"recent_injury": "yes", "fall_head_strike": "yes"})
    assert set(texts) <= set(asked), asked
    assert not set(texts) & set(_ask(engine, "ortopedi", {"recent_injury": "yes", "fall_head_strike": "no"}))


# --------------------------------------------------------------------------- 2. heart failure


def test_item_2_heart_failure_pattern_is_yellow(repo: PackRegistry) -> None:
    # Round-20 P5: 72M, three pillows, waking at night breathless, swollen ankles, breathless on stairs.
    persona = {
        "orthopnea": "yes",
        "pnd": "yes",
        "leg_swelling": "yes",
        "exertional_dyspnea": "yes",
        "age_years": 72,
    }
    level, fired = _fires(repo, "kardiyoloji", persona)
    assert level == "YELLOW" and "y_hf_pattern" in fired
    for answers in (
        {"pnd": "yes", "leg_swelling": "yes", "age_years": 60},
        {"orthopnea": "yes", "exertional_dyspnea": "yes", "age_years": 45, "heart_history": ["heart_attack"]},
        {"orthopnea": "yes", "leg_swelling": "yes", "age_years": 50, "heart_history": ["hypertension"]},
    ):
        assert "y_hf_pattern" in _fires(repo, "kardiyoloji", answers)[1], answers
    for answers in (
        {"pnd": "yes", "leg_swelling": "yes", "age_years": 59},
        {"leg_swelling": "yes", "exertional_dyspnea": "yes", "age_years": 80},
        {"orthopnea": "yes", "pnd": "yes", "age_years": 80},
        {"orthopnea": "yes", "leg_swelling": "yes", "age_years": 40, "heart_history": ["none"]},
    ):
        assert "y_hf_pattern" not in _fires(repo, "kardiyoloji", answers)[1], answers


def test_item_2_the_questions(repo: PackRegistry, engine: SessionEngine) -> None:
    pack = repo.pack("kardiyoloji")
    assert pack.items["pnd"].text_tr == "Gece nefes darlığıyla uyandığınız oluyor mu?"
    assert pack.items["weight_gain"].text_tr == "Son günlerde kısa sürede kilo aldığınızı fark ettiniz mi?"
    assert pack.items["leg_swelling"].tier == "T1"
    asked = _ask(engine, "kardiyoloji", {"exertional_dyspnea": "yes", "chest_pain_present": "no"})
    assert {"leg_swelling", "pnd", "breathless_at_rest"} <= set(asked), asked
    plain = _ask(engine, "kardiyoloji", {"exertional_dyspnea": "no", "leg_swelling": "no", "orthopnea": "no"})
    assert "leg_swelling" in plain and not {"pnd", "weight_gain", "breathless_at_rest"} & set(plain)
    # Breathing at rest stays the signed RED here too.
    assert _fires(repo, "kardiyoloji", {"breathless_at_rest": "yes"})[0] == "RED"


# --------------------------------------------------------------------------- 3. the cardiology alert


def test_item_3_breathless_on_exertion_is_no_chest_pain_alert(tables: dict[str, Any]) -> None:
    table = tables["kardiyoloji"]
    cues = alert_cues(table, "chest_pain_present")
    assert ("nefesim", "kesil") not in cues and ("nefes", "alamiyor") not in cues
    assert "chest_pain_present" not in match_alerts(table, "merdiven cikarken de nefesim kesiliyo")
    # Pack revision 18 (sign-off item 2): the cold sweat names its red flag, no longer the chest pain.
    assert "cp_cold_sweat" in match_alerts(table, "gogsumde agri var, soguk ter dokuyorum")


# --------------------------------------------------------------------------- 4. kidney infection screen


def test_item_4_the_fever_severity_screen(repo: PackRegistry, engine: SessionEngine) -> None:
    pack = repo.pack("uroloji")
    texts = {
        "uro_confused": "Ateşinizle birlikte kafa karışıklığı ya da aşırı uyku hâli oldu mu?",
        "uro_faint_standing": "Ayağa kalkınca bayıldığınız ya da başınızın döndüğü oluyor mu?",
        "uro_no_fluids": "Su ya da başka bir sıvı içtiğinizde hepsini kusuyor musunuz?",
        "uro_low_urine": "Son bir günde her zamankinden çok daha az idrar mı yapıyorsunuz?",
    }
    for item_id, text in texts.items():
        item = pack.items[item_id]
        assert item.text_tr == text and item.module == "uro_fever" and item.red_flag, item_id
    assert pack.items["fever_max"].text_tr == "Ölçtüyseniz, ateşiniz en yüksek kaç dereceydi?"
    asked = _ask(engine, "uroloji", {"fever_present": "yes"})
    assert {*texts, "fever_max", "chills"} <= set(asked), asked
    assert not {*texts, "fever_max"} & set(_ask(engine, "uroloji", {"fever_present": "no"}))
    # Round-20 P1: fever 39, rigors, "halsizim çok", cannot keep fluids down: RED.
    level, fired = _fires(repo, "uroloji", {"fever_present": "yes", "chills": "yes", "uro_no_fluids": "yes"})
    assert level == "RED" and "r_uro_no_fluids" in fired


# --------------------------------------------------------------------------- 5 and 6. story alerts


def test_item_5_a_clot_is_a_pregnancy_bleeding_cue(tables: dict[str, Any]) -> None:
    table = tables["kadin_dogum"]
    assert "preg_vaginal_bleeding" in match_alerts(table, "7 haftalik gebeyim, pihti da geliyo")
    assert "preg_vaginal_bleeding" in match_alerts(table, "pıhtı geliyor")
    # Story only: the reply reader never reads the clot cues.
    # Pack revision 20 (sign-off item 1, owner choice A): the flag's own "kanama" row is read by the reply
    # reader (test_signoff_r20); it had no reader cue while that row named `pregnancy` alone.
    kanama = (("hamileyim", "kanama"), ("gebeyim", "kanama"), ("hamileyken", "kanama"))
    assert set(alert_cues(table, "preg_vaginal_bleeding")) == {*kanama, ("pihti",), ("pihti", "geliyor")}
    assert alert_cues(table, "preg_vaginal_bleeding", reader=True) == kanama
    assert term("kadin_dogum", "preg_vaginal_bleeding").cues == kanama


@pytest.mark.parametrize(
    "text", ["babam icin yaziyorum kafasi karisik", "beni tanimiyor", "bilinci bulanik", "saçmalıyor"]
)
def test_item_6_confusion_is_a_dahiliye_alert(tables: dict[str, Any], text: str) -> None:
    assert "drowsy_confused" in match_alerts(tables["dahiliye"], text)


def test_item_6_the_reply_reader_of_the_red_flag_is_unchanged() -> None:
    drowsy = term("dahiliye", "drowsy_confused")
    assert drowsy.cues == ()
    assert "no" not in [
        v for v, _ in _read("dahiliye", "drowsy_confused", "kafa iyi. ama bilincim biraz bulanik bazen")
    ]


def test_reader_false_is_a_signed_table_field(repo: PackRegistry) -> None:
    raw = yaml.safe_load((DECISION / "dahiliye.yaml").read_text(encoding="utf-8"))
    table = parse_table(raw)
    assert [a.reader for a in table.alerts if "drowsy_confused" in a.items] == [False]
    assert validate_table(table, repo.pack("dahiliye")) == []


# --------------------------------------------------------------------------- 7. asthma reliever


def test_item_7_a_failing_or_frequent_reliever_is_a_staff_line(
    repo: PackRegistry, engine: SessionEngine
) -> None:
    pack = repo.pack("gogus_hastaliklari")
    item = pack.items["reliever_failing"]
    assert item.text_tr == "Son günlerde nefes açıcı (kurtarıcı) spreyinizin etkisi azaldı mı?"
    assert item.module == "asthma_control" and item.tier == "T1"
    rule = next(r for r in pack.yellow_rules if r.id == "y_reliever_failing")
    assert rule.staff_note_tr == "Kurtarıcı inhaler sık ve yanıtsız"
    for answers in ({"reliever_failing": "yes"}, {"reliever_per_week": 84}, {"reliever_per_week": 100}):
        level, fired = _fires(repo, "gogus_hastaliklari", answers)
        assert level == "YELLOW" and "y_reliever_failing" in fired, answers
    for answers in ({"reliever_failing": "no", "reliever_per_week": 83}, {"reliever_failing": "unknown"}):
        assert "y_reliever_failing" not in _fires(repo, "gogus_hastaliklari", answers)[1], answers
    assert "reliever_failing" in _ask(engine, "gogus_hastaliklari", {"wheeze": "yes"})


# --------------------------------------------------------------------------- 8. sides


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("sol bilek", "sol_el"),
        ("sağ bileğim", "sag_el"),
        ("sol böğrüm ağrıyor", "sol_yan"),
        ("sağ böğrümde ağrı", "sag_yan"),
        ("sol yanım", "sol_yan"),
        ("sag tarafim belimin oralari", "sag_yan"),
    ],
)
def test_item_8_sided_wrist_and_flank(text: str, code: str) -> None:
    got = _read("uroloji", "pain_sites", text)
    assert code in [v for v, _ in got], got
    assert "gogus" not in [v for v, _ in got], got
    mirror = {"sol_el": "sag_el", "sag_el": "sol_el", "sol_yan": "sag_yan", "sag_yan": "sol_yan"}[code]
    assert mirror not in [v for v, _ in got], got


def test_item_8_the_flank_sites_and_the_fever_rule(repo: PackRegistry) -> None:
    opts = {o.code: o.text_tr for o in repo.pack("uroloji").items["pain_sites"].options}
    assert opts["sag_yan"] == "Sağ yan (böğür)" and opts["sol_yan"] == "Sol yan (böğür)"
    for site in ("sag_yan", "sol_yan"):
        level, fired = _fires(repo, "uroloji", {"fever_present": "yes", "pain_sites": [site]})
        assert level == "YELLOW" and "y_uro_fever_flank" in fired, site
    # A flank word with no side still names no site, never the chest (sim review r19 M7).
    assert [v for v, _ in _read("uroloji", "pain_sites", "Sol bel, böğrün arkası")] == ["bel"]


# --------------------------------------------------------------------------- 9. movement options


def test_item_9_arm_options_and_leg_only_stairs(repo: PackRegistry, engine: SessionEngine) -> None:
    item = repo.pack("ortopedi").items["aggravating_activity_arm"]
    assert [o.code for o in item.options] == ["el_kol_hareket", "tutma", "kaldirma", "dinlenme", "hicbiri"]
    got = [
        v
        for v, _ in _read("ortopedi", "aggravating_activity_arm", "elini oynatinca, bir sey tutunca artiyor")
    ]
    assert set(got) == {"el_kol_hareket", "tutma"}
    arm = _ask(engine, "ortopedi", {"pain_location": "hand_wrist", "recent_injury": "no"})
    assert "aggravating_activity_arm" in arm and "aggravating_activity" not in arm, arm
    knee = _ask(engine, "ortopedi", {"pain_location": "knee", "recent_injury": "no"})
    assert "aggravating_activity" in knee and "aggravating_activity_arm" not in knee, knee


# --------------------------------------------------------------------------- 10. "dün"


@pytest.mark.parametrize(
    ("dept", "text"), [("dahiliye", "dünden beri"), ("dahiliye", "dun aksam basladi"), ("pediatri", "dün")]
)
def test_item_10_yesterday_is_its_own_option(repo: PackRegistry, dept: str, text: str) -> None:
    opts = {o.code: o.text_tr for o in repo.pack(dept).items["onset"].options}
    assert opts["yesterday"] == "Dün" and list(opts)[:3] == ["today", "yesterday", "few_days"]
    assert _read(dept, "onset", text) == [("yesterday", "confident")]


def test_item_10_two_days_is_still_a_few_days() -> None:
    assert _read("dahiliye", "onset", "evvelsi gün")[0][0] == "few_days"
    assert _read("dahiliye", "onset", "2 gündür")[0][0] == "few_days"


def test_item_10_yesterday_opens_the_acute_abdomen_and_asks_no_day_count(engine: SessionEngine) -> None:
    asked = _ask(engine, "dahiliye", {"abdominal_pain": "yes", "onset": "yesterday"})
    assert "abd_migration" in asked and "onset_days_count" not in asked, asked


# --------------------------------------------------------------------------- 11 and 12. pregnancy


def test_item_11_a_known_pregnancy_is_asked_its_week_and_is_no_longer_possible(
    repo: PackRegistry, engine: SessionEngine
) -> None:
    item = repo.pack("kadin_dogum").items["gestation_weeks"]
    assert (
        item.text_tr == "Kaç haftalık gebesiniz?"
        and item.kind == "number"
        and (item.min, item.max) == (1, 42)
    )
    asked = _ask(engine, "kadin_dogum", {"pregnancy": "yes", "gestation_weeks": 7}, {"pregnancy": "yes"})
    assert "gestation_weeks" in asked
    level, fired = _fires(repo, "dahiliye", {"pregnancy": "yes", "gestation_weeks": 7})
    assert level == "YELLOW" and "y_pregnancy_known" in fired and "y_pregnancy_possible" not in fired
    # Unchanged: a possible pregnancy (no week answered) and an unknown one.
    for answers in ({"pregnancy": "yes"}, {"pregnancy": "unknown"}):
        level, fired = _fires(repo, "dahiliye", answers)
        assert level == "YELLOW" and "y_pregnancy_possible" in fired, answers


def test_item_12_staff_text_for_a_stated_pregnancy(repo: PackRegistry) -> None:
    assert STAFF_PREGNANT_STATED["tr"] == "Gebe olduğunu belirtiyor."
    pack = repo.pack("kadin_dogum")

    def staff(answers: dict[str, Any]) -> str:
        stored = {
            k: ({"value": v, "evidence": []} if not isinstance(v, dict) else v) for k, v in answers.items()
        }
        summary = build_patient_summary(pack, list(answers), stored, set(), set(), "YELLOW", None)
        rows = [i for s in summary["sections"] for i in s["items"]]
        return story_text(pack, rows, stored, "tr", voice="staff")

    stated = staff({"pregnancy": "yes", "gestation_weeks": 7})
    assert "Gebe olduğunu belirtiyor." in stated and "Gebelik olasılığı" not in stated
    told = staff({"pregnancy": {"value": "yes", "evidence": [], "source": "narrative"}})
    assert "Gebe olduğunu belirtiyor." in told
    possible = staff({"pregnancy": "yes"})
    assert "Gebe olduğunu" not in possible and "ebelik olasılığı" in possible
    # The patient's read-back is unchanged.
    stored = {"pregnancy": {"value": "yes", "evidence": []}, "gestation_weeks": {"value": 7, "evidence": []}}
    summary = build_patient_summary(pack, list(stored), stored, set(), set(), "YELLOW", None)
    rows = [i for s in summary["sections"] for i in s["items"]]
    assert "Gebe olduğunu" not in story_text(pack, rows, stored, "tr")


# --------------------------------------------------------------------------- 13. proxy wording (not built)


def test_item_13_not_built_the_core_questions_keep_their_wording(repo: PackRegistry) -> None:
    items = repo.pack("dahiliye").items
    assert items["age_years"].text_tr == "Kaç yaşındasınız?" and not items["age_years"].text_variants


# --------------------------------------------------------------------------- 14. after a fall


def test_item_14_no_inflammatory_questions_after_an_injury(engine: SessionEngine) -> None:
    injured = _ask(
        engine, "ortopedi", {"recent_injury": "yes", "hot_swollen_joint": "yes", "joint_swelling": "yes"}
    )
    assert not {"night_pain", "morning_stiffness", "joint_fever"} & set(injured), injured
    plain = _ask(
        engine, "ortopedi", {"recent_injury": "no", "hot_swollen_joint": "yes", "joint_swelling": "yes"}
    )
    assert "joint_fever" in plain


def test_item_14_a_told_injury_holds_them_too(engine: SessionEngine) -> None:
    # A told injury is checked first (it opens the injury red flags), so the joint questions never come
    # before it.
    asked = _ask(engine, "ortopedi", {"recent_injury": "yes"}, {"recent_injury": "yes"})
    assert asked[0] == "recent_injury" and not {"night_pain", "morning_stiffness"} & set(asked), asked


# --------------------------------------------------------------------------- 15. one question per screen


def test_item_15_the_double_questions_are_split(repo: PackRegistry, engine: SessionEngine) -> None:
    gc = repo.pack("genel_cerrahi").items
    assert gc["severe_pain_rigid_abdomen"].text_tr == "Karnınızda çok şiddetli bir ağrı var mı?"
    assert gc["rigid_abdomen"].text_tr == "Karnınız tahta gibi sert mi?"
    asked = _ask(engine, "genel_cerrahi", {})
    assert asked.index("rigid_abdomen") == asked.index("severe_pain_rigid_abdomen") + 1, asked
    worst = repo.pack("noroloji").items["worst_headache"]
    assert worst.text_tr == "Bu baş ağrısı, şimdiye kadar yaşadığınız en şiddetli baş ağrısı mı?"
    assert "birden" not in worst.text_tr.casefold()
    # The sudden half is the signed thunderclap question, RED on its own.
    assert _fires(repo, "noroloji", {"ha_thunderclap": "yes"})[0] == "RED"
    assert _fires(repo, "noroloji", {"worst_headache": "yes"})[0] == "RED"


# --------------------------------------------------------------------------- 16. duplicates


def _state(engine: SessionEngine, dept: str, answers: dict[str, Any]) -> Any:
    log = start(dept)
    log.add("narrative_finished", reason="patient_done")
    for k, v in answers.items():
        log.answer(k, v)
    return engine.replay(log.events)


def test_item_16_the_visual_questions_imply_each_other(engine: SessionEngine, tables: dict[str, Any]) -> None:
    pack = engine.registry.pack("noroloji")
    state = _state(engine, "noroloji", {"headache_present": "yes", "ha_visual": "yes"})
    _, implied = dedupe_actions(tables["noroloji"], pack, state)
    assert ("vision_change", "yes", "ha_visual") in implied
    state = _state(engine, "noroloji", {"headache_present": "yes", "vision_change": "no"})
    _, implied = dedupe_actions(tables["noroloji"], pack, state)
    assert ("ha_visual", "no", "vision_change") in implied


@pytest.mark.parametrize(
    ("site", "where"), [(["sol_el"], "hand_wrist"), (["sag_diz"], "knee"), (["bel"], "back")]
)
def test_item_16_the_pain_site_implies_the_orthopaedic_where(
    engine: SessionEngine, tables: dict[str, Any], site: list[str], where: str
) -> None:
    pack = engine.registry.pack("ortopedi")
    state = _state(engine, "ortopedi", {"pain_present": "yes", "pain_sites": site})
    _, implied = dedupe_actions(tables["ortopedi"], pack, state)
    assert ("pain_location", where, "pain_sites") in implied


def test_item_16_red_flags_are_never_implied(tables: dict[str, Any]) -> None:
    for imp in tables["noroloji"].implies:
        assert {imp.source, imp.item} != {"ha_thunderclap", "worst_headache"}


# --------------------------------------------------------------------------- 17. pregnancy first


def test_item_17_a_told_pregnancy_comes_before_age_and_sex(engine: SessionEngine) -> None:
    asked = _ask(engine, "kadin_dogum", {"pregnancy": "yes"}, {"pregnancy": "yes"})
    # Owner bug 2026-12-26 (sex_gate, revision 46): at the booth the sex comes first, so a man is never
    # asked; the told pregnancy and its red flags come right after it, still before the age.
    assert asked[0] == "sex", asked
    for later in ("age_years",):
        assert asked.index("pregnancy") < asked.index(later), asked
        assert asked.index("preg_vaginal_bleeding") < asked.index(later), asked
    # Without a told pregnancy the signed order stays: age and sex first.
    plain = _ask(engine, "kadin_dogum", {"sex": "kadin", "age_years": 30})
    assert plain.index("age_years") < plain.index("pregnancy") and plain.index("sex") < plain.index(
        "pregnancy"
    )


# --------------------------------------------------------------------------- 18. painkillers (not built)


def test_item_18_not_built_an_as_needed_painkiller_stays_a_checked_yes() -> None:
    # Revision 15 item 24 is unchanged.
    assert _read("dahiliye", "current_medicines", "düzenli yok, ağrı kesici içiyom arada") == [("yes", N)]
