"""Pack revision 16 (2026-12-15): the 18 items the clinical owner approved ("Approve all 18"), built from
the simulation reviews of rounds 17 and 18 and signed by roles only (the clinician, the pharmacist for
the medicine items and Vivax Teknoloji) on the owner's instruction. One test (or more) per item; the
item numbers are those of docs/review/clinical-signoff-r16-2026-12-15.md. The round-18 personas P2
(progressive headache), P5 (fall on warfarin, 81), P6 (fever and flank pain in urology) and P7 (pain
moving to the lower right) are YELLOW; the round-17 asthma persona gets the asthma rule and its staff
pointer. See content/packs/SIGNOFF.md."""

from __future__ import annotations

import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_dedupe import _booth, _story
from test_r9_reader import term
from test_signoff_r10 import asked_in_order, start

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols.decision_model import deny_cues, load_tables
from onvizit_protocols.frontier import protected_items
from onvizit_protocols.medicines import load_lexicons, parse_medicines
from onvizit_protocols.triage import evaluate, matched_items
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
DECISION = REPO_PACKS.parent / "decision"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r16-2026-12-15.md"
SECTION = "## Packs, lexicons, decision tables and staff text — revision 16"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-15"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-15"}
VERSIONS = {
    "common": "0.1.8",
    "dahiliye": "0.1.7",
    "ddx_abdominal_pain": "0.1.4",
    "ddx_headache": "0.1.4",
    "dermatoloji": "0.1.6",
    "gogus_hastaliklari": "0.1.5",
    "kardiyoloji": "0.1.7",
    "kulak_burun_bogaz": "0.1.4",
    "ortopedi": "0.1.6",
    "uroloji": "0.1.4",
}
TABLE_VERSIONS = {
    "dahiliye": "0.1.4",
    "kardiyoloji": "0.1.4",
    "noroloji": "0.1.3",
    "beyin_cerrahisi": "0.1.2",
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


def _yellow(repo: PackRegistry, dept: str, rule_id: str) -> Any:
    return next(r for r in repo.pack(dept).yellow_rules if r.id == rule_id)


def _ask(
    engine: SessionEngine, dept: str, answers: dict[str, Any], facts: dict[str, Any] | None = None
) -> list[str]:
    log = start(dept, facts)
    for item, value in answers.items():
        log.answer(item, value)
    return asked_in_order(engine, log, dept, {})


def _read(dept: str, item_id: str, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(term(dept, item_id), text).candidates]


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_16_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (
            16,
            17,
            18,
            19,
            20,
            21,
            22,
            23,
            24,
            25,
            28,
            29,
            30,
            31,
            32,
            33,
            34,
            35,
            36,
            37,
            38,
            39,
            40,
            41,
        )
    )  # 17: the second 2026-12-15 list
    row = next(line for line in text.splitlines() if line.startswith("| 16 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-15, on the clinical owner's instruction (clinician, pharmacist and"
        " Vivax Teknoloji, roles only) |"
    )
    section = _section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)
    assert owner is not None
    for where in (row, section, " ".join(REVIEW.read_text(encoding="utf-8").split())):
        assert owner.group(1) not in where
        assert "Approve all 18" in where
    assert "No person's name is recorded" in section and "pharmacist" in section
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []


def test_review_document_has_one_row_per_item() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+[ab]?) \|", doc, re.M)
    assert rows == [*(str(n) for n in range(1, 9)), "9a", "9b", *(str(n) for n in range(10, 19))]
    assert "2026-12-15" in doc and "Approve all 18" in doc
    for line in doc.splitlines():
        if re.match(r"^\| \d+[ab]? \|", line):
            assert re.search(r"\| (Built|Partly built|No change)[^|]*\|$", line), line


@pytest.mark.parametrize(("name", "version"), sorted(VERSIONS.items()))
def test_changed_packs_carry_their_revision_16_version(name: str, version: str) -> None:
    # Pack revision 17 bumped some again (test_signoff_r17): at least the revision-16 version.
    have = tuple(int(x) for x in _raw(name)["version"].split("."))
    assert have >= tuple(int(x) for x in version.split("."))


@pytest.mark.parametrize(("name", "version"), sorted(TABLE_VERSIONS.items()))
def test_changed_decision_tables_are_signed_in_revision_16(name: str, version: str) -> None:
    data = yaml.safe_load((DECISION / f"{name}.yaml").read_text(encoding="utf-8"))
    # Pack revision 17 signed some again (test_signoff_r17): at least the revision-16 version.
    have = tuple(int(x) for x in data["version"].split("."))
    assert have >= tuple(int(x) for x in version.split(".")) and data["status"] == "signed"
    assert (data["signoff"]["revision"], data["signoff"]["at"]) in {
        (16, "2026-12-15"),
        (17, "2026-12-15"),
        (18, "2026-12-16"),
        (19, "2026-12-18"),
        (22, "2026-12-19"),  # pack revision 22 (test_signoff_r22)
        (33, "2026-12-23"),  # pack revision 33 (decision 160; test_signoff_r33)
    }
    assert data["signoff"]["recorded_by"] == "Vivax Teknoloji"


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_16_are_signed(repo: PackRegistry, lang: str) -> None:
    section = _section()
    for name in VERSIONS:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        assert re.search(
            r"pack revision (1[6-9]|2[0-3]) and signed off by Vivax Teknoloji", raw.splitlines()[0]
        ), path
        doc = yaml.safe_load(raw)
        # Pack revision 18 signed some again (test_signoff_r18), dated 2026-12-16.
        assert doc["draft"] is False and doc["signoff"] in (
            ROLE,
            {**ROLE, "at": "2026-12-16"},
            {**ROLE, "at": "2026-12-18"},
            {**ROLE, "at": "2026-12-19"},
        ), path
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


# --------------------------------------------------------------------------- 1. asthma control


def test_item_1_uncontrolled_asthma_is_yellow_with_the_gina_pointer(repo: PackRegistry) -> None:
    rule = _yellow(repo, "gogus_hastaliklari", "y_asthma_uncontrolled")
    assert rule.staff_note_tr == "Kontrolsüz astım bulguları (GINA)"
    # The round-17 asthma persona: reliever 5 a week, 3 nights, no controller.
    persona = {
        "wheeze": "yes",
        "reliever_per_week": 5,
        "night_waking_per_week": 3,
        "controller_inhaler": "no",
    }
    level, fired = _fires(repo, "gogus_hastaliklari", persona)
    assert level == "YELLOW" and "y_asthma_uncontrolled" in fired
    for answers in (
        {"controller_inhaler": "no", "reliever_per_week": 3, "night_waking_per_week": 0},
        {"controller_inhaler": "no", "reliever_per_week": 0, "night_waking_per_week": 1},
    ):
        assert "y_asthma_uncontrolled" in _fires(repo, "gogus_hastaliklari", answers)[1], answers
    for answers in (
        {"controller_inhaler": "no", "reliever_per_week": 2, "night_waking_per_week": 0},
        # As approved: the rule needs no controller (the owner's GINA choice is recorded, not built).
        {"controller_inhaler": "yes", "reliever_per_week": 5, "night_waking_per_week": 3},
    ):
        assert "y_asthma_uncontrolled" not in _fires(repo, "gogus_hastaliklari", answers)[1], answers


def test_item_1_the_asthma_history_is_protected_with_a_wheeze_or_tightness(repo: PackRegistry) -> None:
    pack = repo.pack("gogus_hastaliklari")
    for gate in ("wheeze", "chest_tightness"):
        got = protected_items(pack, {gate: "yes"})
        assert {"asthma_ed_visits_12m", "oral_steroid_12m"} <= got, gate
    assert "oral_steroid_12m" not in protected_items(pack, {"wheeze": "no", "chest_tightness": "no"})


def test_item_1_the_asthma_persona_is_asked_the_history(engine: SessionEngine) -> None:
    asked = _ask(
        engine, "gogus_hastaliklari", {"wheeze": "yes", "chest_tightness": "yes", "cough_present": "yes"}
    )
    assert {"asthma_ed_visits_12m", "oral_steroid_12m"} <= set(asked), asked


# --------------------------------------------------------------------------- 2 and 10. headache


def test_item_2_nausea_joins_the_raised_pressure_set(repo: PackRegistry) -> None:
    pack = repo.pack("noroloji")
    assert "ha_nausea" in protected_items(pack, {"ha_progressive": "yes"})
    for value in ("yes", "unknown"):
        level, fired = _fires(repo, "noroloji", {"ha_pattern_change": "yes", "ha_nausea": value})
        assert level == "YELLOW" and "y_ha_new_pattern_raised_pressure" in fired, value
    assert (
        "y_ha_new_pattern_raised_pressure"
        not in _fires(repo, "noroloji", {"ha_pattern_change": "yes", "ha_nausea": "no"})[1]
    )


def test_item_2_the_staff_note_names_the_answers(repo: PackRegistry) -> None:
    pack = repo.pack("noroloji")
    rule = _yellow(repo, "noroloji", "y_ha_new_pattern_raised_pressure")
    assert rule.staff_note_tr == "Kafa içi basınç artışı bulguları: {yanitlar}"
    answers = {
        "ha_progressive": "yes",
        "ha_morning_worse": "yes",
        "ha_nausea": "unknown",
        "ha_valsalva": "no",
    }
    got = matched_items(rule.when, answers)
    assert got == [("ha_progressive", "yes"), ("ha_morning_worse", "yes"), ("ha_nausea", "unknown")]
    assert all(i in pack.items for i, _ in got)


def test_item_10_round_18_p2_progressive_headache_is_yellow(repo: PackRegistry) -> None:
    # P2: 38M, 10 days, worse in the morning and on bending; the T2 pattern-change question never asked.
    persona = {
        "headache_present": "yes",
        "ha_progressive": "yes",
        "ha_morning_worse": "yes",
        "ha_valsalva": "yes",
        "ha_duration": "surekli",
    }
    for dept in ("noroloji", "beyin_cerrahisi", "dahiliye"):
        level, fired = _fires(repo, dept, persona)
        assert level == "YELLOW" and "y_ha_new_pattern_raised_pressure" in fired, dept
    # The existing reading stays: a changed headache with a raised-pressure answer.
    assert (
        "y_ha_new_pattern_raised_pressure"
        in _fires(repo, "noroloji", {"ha_pattern_change": "yes", "ha_visual": "yes"})[1]
    )
    # Neither gate: no rule.
    assert "y_ha_new_pattern_raised_pressure" not in _fires(repo, "noroloji", {"ha_morning_worse": "yes"})[1]


# --------------------------------------------------------------------------- 3. GI bleed x medicine


def test_item_3_gi_bleeding_with_a_bleeding_risk_medicine_is_a_staff_line() -> None:
    lex = load_lexicons()
    checks = mc.load_checks(lex)
    # Pack revision 20 (sign-off item 9) signed the file again as 1.3.0 with a second symptom check
    # (test_signoff_r20, where its hash is recorded); this check is unchanged.
    assert checks.version == "1.3.0" and checks.signoff is not None
    assert checks.signoff["revision"] == 20 and checks.signoff["at"] == "2026-12-19"
    assert "`content/lexicon/medicine_checks_tr.yaml` v1.2.0" in _section()  # the revision-16 file
    (check,) = [c for c in checks.symptom_checks if c.id == "gi_bleed_bleeding_risk"]
    assert check.classes == frozenset({"antiplatelet", "nsaid", "anticoagulant"})
    assert {"blood_vomit_stool", "vomiting_blood"} <= check.items
    meds = [
        mc.Named(str(e.ingredient), str(e.name), True)
        for e in parse_medicines("Coraspin ve Arveles kullanıyorum", lex)
        if e.ingredient
    ]
    assert len(meds) == 2
    symptom = mc.Named("blood_vomit_stool", "Kusmukta kan / dışkıda kan", True)
    lines = mc.staff_checks(meds, [], [], lex, checks, [symptom])
    line = next(t for t in lines if "GİS kanama" in t)
    assert line.startswith("Doktor dikkatine: GİS kanama + kanama riskini artıran ilaç: ")
    assert "Coraspin" in line and "Arveles" in line and "doğrulanmadı" not in line
    told = mc.staff_checks(meds, [], [], lex, checks, [mc.Named("blood_vomit_stool", "x", False)])
    assert any("GİS kanama" in t and "doğrulanmadı" in t for t in told)
    # No bleeding answer, or no such medicine: no line.
    assert not any("GİS kanama" in t for t in mc.staff_checks(meds, [], [], lex, checks, []))
    parol = [
        mc.Named(str(e.ingredient), str(e.name), True) for e in parse_medicines("Parol", lex) if e.ingredient
    ]
    assert not any("GİS kanama" in t for t in mc.staff_checks(parol, [], [], lex, checks, [symptom]))


def test_item_3_the_symptom_checks_name_pack_red_flags(repo: PackRegistry) -> None:
    checks = mc.load_checks(load_lexicons())
    for c in checks.symptom_checks:
        for item_id in c.items:
            found = [d.code for d in repo.departments() if item_id in repo.pack(d.code).items]
            assert found, item_id
            assert all(repo.pack(d).items[item_id].kind == "yes_no" for d in found), item_id


# --------------------------------------------------------------------------- 4. septic joint


def test_item_4_joint_fever_is_asked_with_a_swollen_joint_and_is_yellow(
    repo: PackRegistry, engine: SessionEngine
) -> None:
    pack = repo.pack("ortopedi")
    item = pack.items["joint_fever"]
    assert item.kind == "yes_no" and item.module == "joint_fever"
    assert item.text_tr == "Eklem şişliğinizle birlikte ateşiniz var mı, ya da son günlerde ateşlendiniz mi?"
    for gate in ("joint_swelling", "hot_swollen_joint"):
        assert "joint_fever" in _ask(engine, "ortopedi", {gate: "yes"}), gate
    assert "joint_fever" not in _ask(engine, "ortopedi", {"joint_swelling": "no", "hot_swollen_joint": "no"})
    for value in ("yes", "unknown"):
        level, fired = _fires(repo, "ortopedi", {"joint_swelling": "yes", "joint_fever": value})
        assert level == "YELLOW" and "y_joint_fever" in fired, value
    assert "y_joint_fever" not in _fires(repo, "ortopedi", {"joint_swelling": "yes", "joint_fever": "no"})[1]


# --------------------------------------------------------------------------- 5. history lists


@pytest.mark.parametrize(
    ("dept", "target"), [("kardiyoloji", "heart_history"), ("dahiliye", "chronic_conditions")]
)
def test_item_5_hypertension_and_diabetes_fill_the_history_list(
    engine: SessionEngine, tables: dict[str, Any], dept: str, target: str
) -> None:
    table = tables[dept]
    rules = {(i.source, i.equals, i.item, tuple(i.value)) for i in table.implies}
    assert ("hypertension", "yes", target, ("hypertension",)) in rules
    assert ("diabetes", "yes", target, ("diabetes",)) in rules
    log = _story(dept, {"hypertension": "yes", "diabetes": "yes"})
    state = _booth(engine, table, log, "tansiyonum ve şekerim var")
    pending = [f for f in state.pending_confirmations if f["item_id"] == target]
    assert pending and set(pending[0]["value"]) == {"hypertension", "diabetes"}
    assert pending[0]["origin"] == "implied"


# --------------------------------------------------------------------------- 6. options


def test_item_6_aching_is_its_own_option(repo: PackRegistry) -> None:
    item = repo.pack("dahiliye").items["pain_qualities"]
    opts = {o.code: o for o in item.options}
    assert opts["sizlayici"].text_tr == "Sızlayıcı"
    assert set(opts["sizlayici"].aliases_tr or ()) >= {"sızlama", "sızlıyor", "sızlıyo"}
    assert not set(opts["diger"].aliases_tr or ()) & {"sızlama", "sızlıyor", "sızlıyo"}
    got = [
        c.value for c in understand(term("ortopedi", "pain_qualities"), "sızlama, bazen zonklama").candidates
    ]
    assert set(got) == {"sizlayici", "zonklayici"}


def test_item_6_stairs_aliases(repo: PackRegistry) -> None:
    opt = next(o for o in repo.pack("ortopedi").items["aggravating_activity"].options if o.code == "merdiven")
    assert set(opt.aliases_tr or ()) >= {"merdiven", "merdivende", "basamak"}
    got = [
        c.value for c in understand(term("ortopedi", "aggravating_activity"), "merdiven, yururken").candidates
    ]
    assert set(got) == {"merdiven", "yurume"}


# --------------------------------------------------------------------------- 7. labels


def test_item_7_labels_and_the_exertional_note(repo: PackRegistry) -> None:
    pack = repo.pack("noroloji")
    assert pack.items["ha_progressive"].label_tr == "Son günlerde/haftalarda artan baş ağrısı"
    note = _yellow(repo, "kardiyoloji", "y_cp_exertional_breathless").staff_note_tr
    assert note == "Efor dispnesi, istirahatle geçiyor: kardiyoloji değerlendirmesi önerilir"
    assert "acil" not in note.casefold()
    faint = repo.pack("gastroenteroloji").items["abd_faint"]
    assert faint.label_tr == "Karın ağrısıyla bayılma ya da ayağa kalkınca bayılacak gibi olma"
    # The rule is unchanged: still RED.
    assert _fires(repo, "gastroenteroloji", {"abd_faint": "yes"})[0] == "RED"


# --------------------------------------------------------------------------- 8. decision table items


def test_item_8_atopy_is_kept_for_a_hand_dermatitis(repo: PackRegistry) -> None:
    pack = repo.pack("dermatoloji")
    for site in ("sag_el", "sol_el", "parmak_arasi"):
        assert "atopy_history" in protected_items(pack, {"skin_sites": [site]}), site
    assert "atopy_history" not in protected_items(pack, {"skin_sites": ["yuz"]})


def test_item_8_the_migration_question_only_for_pain_under_72_hours(engine: SessionEngine) -> None:
    acute = {"abdominal_pain": "yes", "onset": "today"}
    assert "abd_migration" in _ask(engine, "dahiliye", acute)
    assert "abd_migration" in _ask(
        engine, "dahiliye", {"abdominal_pain": "yes", "onset": "few_days", "onset_days_count": 2}
    )
    for late in (
        {"abdominal_pain": "yes", "onset": "months"},
        {"abdominal_pain": "yes", "onset": "weeks"},
        {"abdominal_pain": "yes", "onset": "few_days", "onset_days_count": 5},
    ):
        assert "abd_migration" not in _ask(engine, "dahiliye", late), late


def test_item_8_the_fever_half_is_skipped_once_fever_is_no(engine: SessionEngine, repo: PackRegistry) -> None:
    item = repo.pack("noroloji").items["ha_fever_stiff_neck"]
    (variant,) = item.text_variants or ()
    assert variant.text_tr == "Başınızı öne eğerken enseniz sert ya da çok ağrılı mı?"
    log = start("noroloji")
    log.answer("headache_present", "yes")
    log.answer("ha_fever", "no")
    state = engine.replay(log.events)
    for _ in range(60):
        if state.question is None or state.question["item_id"] == "ha_fever_stiff_neck":
            break
        log.answer(state.question["item_id"], "no")
        state = engine.replay(log.events)
    assert state.question is not None and state.question["text_tr"] == variant.text_tr
    # A told "no fever" (the story) shows it too: wording only, the triage reads confirmed answers.
    log = start("noroloji", {"ha_fever": "no"})
    log.answer("headache_present", "yes")
    state = engine.replay(log.events)
    for _ in range(60):
        if state.question is None or state.question["item_id"] == "ha_fever_stiff_neck":
            break
        log.answer(state.question["item_id"], "no")
        state = engine.replay(log.events)
    assert state.question is not None and state.question["text_tr"] == variant.text_tr


# --------------------------------------------------------------------------- 9. owner decisions (no change)


def test_item_9_owner_decisions_keep_the_current_readings() -> None:
    # 9a: "yok, bilmiyorum öyle bir şey" to the allergy question stays unknown.
    got = _read("dahiliye", "allergies", "yok bilmiyrum oyle bisey")
    assert ("no", "confident") not in got


# --------------------------------------------------------------------------- 11. urology fever


def test_item_11_urology_asks_fever_and_chills(repo: PackRegistry, engine: SessionEngine) -> None:
    pack = repo.pack("uroloji")
    assert pack.items["fever_present"].text_tr == "Ateşiniz var mı, ya da son günlerde ateşlendiniz mi?"
    assert pack.items["chills"].text_tr == "Ateşinizle birlikte üşüme ve titreme oluyor mu?"
    assert pack.items["chills"].module == "uro_fever"
    assert "fever_present" in _ask(engine, "uroloji", {})
    assert "chills" in _ask(engine, "uroloji", {"fever_present": "yes"})
    assert "chills" not in _ask(engine, "uroloji", {"fever_present": "no"})


def test_item_11_round_18_p6_fever_and_flank_pain_is_yellow(repo: PackRegistry) -> None:
    # P6: 45F, 38.5 fever, rigors, right flank pain after a urinary infection.
    persona = {"fever_present": "yes", "chills": "yes", "pain_present": "yes", "pain_sites": ["bel"]}
    level, fired = _fires(repo, "uroloji", persona)
    # Pack revision 33 (on-site round 4, signed in decision 160; test_signoff_r33): fever with rigors and
    # flank pain is RED.
    assert "y_uro_fever_flank" in fired and "r_uro_fever_colic" in fired and level == "RED"
    for answers in (
        {"fever_present": "yes", "chills": "yes"},
        {"fever_present": "yes", "pain_sites": ["bel"]},
        {"fever_present": "yes", "abd_location": ["yan_bel"]},
    ):
        assert "y_uro_fever_flank" in _fires(repo, "uroloji", answers)[1], answers
    assert "y_uro_fever_flank" not in _fires(repo, "uroloji", {"fever_present": "yes", "chills": "no"})[1]
    assert (
        "y_uro_fever_flank" not in _fires(repo, "uroloji", {"fever_present": "no", "pain_sites": ["bel"]})[1]
    )
    assert _yellow(repo, "uroloji", "y_uro_fever_flank").staff_note_tr


# --------------------------------------------------------------------------- 12. appendicitis pattern


def test_item_12_round_18_p7_pain_moving_to_the_lower_right_is_yellow(repo: PackRegistry) -> None:
    # P7: 16M, pain moved from the navel to the lower right, vomiting, 37.8, under 24 hours.
    persona = {
        "abdominal_pain": "yes",
        "abd_migration": "yes",
        "abd_location": ["sag_alt"],
        "abd_vomiting": "yes",
        "fever_present": "yes",
        "fever_max": 37.8,
        "onset": "today",
    }
    level, fired = _fires(repo, "dahiliye", persona)
    assert level == "YELLOW" and "y_abd_rlq_pattern" in fired
    for dept in ("genel_cerrahi", "gastroenteroloji", "ortopedi"):
        assert "y_abd_rlq_pattern" in _fires(repo, dept, {"abd_migration": "yes"})[1], dept
    for answers in (
        {"abd_location": ["sag_alt"], "abd_vomiting": "yes"},
        {"abd_location": ["sag_alt"], "abd_anorexia": "yes"},
    ):
        assert "y_abd_rlq_pattern" in _fires(repo, "dahiliye", answers)[1], answers
    assert (
        "y_abd_rlq_fever"
        in _fires(repo, "dahiliye", {"abd_location": ["sag_alt"], "fever_present": "yes"})[1]
    )
    for answers in (
        {"abd_location": ["sag_alt"]},
        {"abd_location": ["sol_alt"], "abd_vomiting": "yes"},
        {"abd_migration": "no", "abd_vomiting": "yes"},
    ):
        level, fired = _fires(repo, "dahiliye", answers)
        assert not {"y_abd_rlq_pattern", "y_abd_rlq_fever"} & fired, answers


# --------------------------------------------------------------------------- 13 and 14. falls


def test_item_13_round_18_p5_fall_on_warfarin_at_81_is_yellow(repo: PackRegistry) -> None:
    persona = {"recent_injury": "yes", "on_blood_thinner": "yes", "age_years": 81, "pain_location": "hip"}
    level, fired = _fires(repo, "ortopedi", persona)
    assert level == "YELLOW" and "y_injury_blood_thinner" in fired
    young_head = {
        "recent_injury": "yes",
        "on_blood_thinner": "yes",
        "age_years": 40,
        "fall_head_strike": "yes",
    }
    assert "y_injury_blood_thinner" in _fires(repo, "ortopedi", young_head)[1]
    for answers in (
        {"recent_injury": "yes", "on_blood_thinner": "yes", "age_years": 64},
        {"recent_injury": "yes", "age_years": 81},
        {"recent_injury": "no", "on_blood_thinner": "yes", "age_years": 81},
    ):
        assert "y_injury_blood_thinner" not in _fires(repo, "ortopedi", answers)[1], answers
    assert _yellow(repo, "ortopedi", "y_injury_blood_thinner").staff_note_tr


def test_item_13_the_fall_questions(repo: PackRegistry, engine: SessionEngine) -> None:
    pack = repo.pack("ortopedi")
    assert pack.items["fall_head_strike"].text_tr == "Düşerken ya da çarparken başınızı bir yere vurdunuz mu?"
    assert pack.items["fall_fainted"].text_tr == "Düşmeden hemen önce bayıldınız mı, ya da başınız döndü mü?"
    asked = _ask(engine, "ortopedi", {"recent_injury": "yes"})
    assert {"fall_head_strike", "fall_fainted"} <= set(asked), asked
    assert "fall_head_strike" not in _ask(engine, "ortopedi", {"recent_injury": "no"})


@pytest.mark.parametrize(
    "text",
    [
        "yardımla basabiliyorum",
        "zor yuruyorum, tutunarak",
        "ancak biri tutunca basabiliyorum",
        "bastonla basıyorum",
    ],
)
def test_item_13_only_with_help_is_not_bearing_weight(text: str) -> None:
    # Pack revision 18 (sign-off item 6): the "no" is the option "Hiç basamıyorum ya da kullanamıyorum".
    assert _read("ortopedi", "cannot_bear_weight", text) == [("hic", N)]


@pytest.mark.parametrize("text", ["basabiliyorum", "evet yardımsız basabiliyorum"])
def test_item_13_bearing_weight_unaided_stays_yes(text: str) -> None:
    # Pack revision 18 (sign-off item 6): a "can" is never the "not at all" option (the patient picks
    # "Normal" or "Zor ama …" where the words do not say which).
    assert "hic" not in [v for v, _ in _read("ortopedi", "cannot_bear_weight", text)]


def test_item_13_without_holding_on_is_never_the_aided_no() -> None:
    assert "hic" not in [v for v, _ in _read("ortopedi", "cannot_bear_weight", "tutunmadan yürüyorum")]


def test_item_13_the_help_line_and_the_no_still_fires(repo: PackRegistry) -> None:
    item = repo.pack("ortopedi").items["cannot_bear_weight"]
    # Pack revision 18 (sign-off item 6): the help line names the option that was "Hayır".
    assert item.help_tr == (
        "Yalnızca birinin yardımıyla ya da bir yere tutunarak basabiliyorsanız, Hiç basamıyorum ya da "
        "kullanamıyorum deyin."
    )
    assert "y_cannot_bear_weight" in _fires(repo, "ortopedi", {"cannot_bear_weight": "hic"})[1]


def test_item_14_the_weight_bearing_label_matches_its_question(repo: PackRegistry) -> None:
    item = repo.pack("ortopedi").items["cannot_bear_weight"]
    # Pack revision 18 (sign-off item 6): a positive label for the three-option question.
    assert item.label_tr == "Yaralı bölgeyi kullanabilme"
    assert item.text_tr == "Yaralanan bacağınıza basabiliyor ya da kolunuzu kullanabiliyor musunuz?"


# --------------------------------------------------------------------------- 15. allergy reaction


def test_item_15_the_clash_asks_about_a_reaction_and_a_yes_is_a_priority(
    repo: PackRegistry, engine: SessionEngine
) -> None:
    pack = repo.pack("dahiliye")
    item = pack.items["allergy_drug_reaction"]
    assert item.text_tr == "İlacı başladıktan sonra kaşıntı, döküntü ya da şişlik oldu mu?"
    assert item.module == "allergy_reaction" and not item.red_flag
    assert "allergy_drug_reaction" in _ask(engine, "dahiliye", {"allergy_group_clash": "yes"})
    assert "allergy_drug_reaction" not in _ask(engine, "dahiliye", {})
    level, fired = _fires(repo, "dahiliye", {"allergy_group_clash": "yes", "allergy_drug_reaction": "yes"})
    assert level == "YELLOW" and "y_allergy_drug_reaction" in fired
    rule = _yellow(repo, "dahiliye", "y_allergy_drug_reaction")
    assert rule.staff_note_tr and rule.staff_note_tr.startswith("Öncelikli")
    # Listed before the clash note, so the staff read it first.
    ids = [r.id for r in pack.yellow_rules]
    assert ids.index("y_allergy_drug_reaction") < ids.index("y_allergy_group_clash")


# --------------------------------------------------------------------------- 16. pain sites


def test_item_16_new_pain_sites(repo: PackRegistry) -> None:
    opts = {o.code: o.text_tr for o in repo.pack("dahiliye").items["pain_sites"].options}
    assert opts["bogaz"] == "Boğaz"
    assert opts["kasik_sag"] == "Sağ kasık" and opts["kasik_sol"] == "Sol kasık"
    assert opts["alt_karin"] == "Alt karın"
    for text, code in (("boğaz", "bogaz"), ("sağ kasık", "kasik_sag"), ("alt karın", "alt_karin")):
        got = [c.value for c in understand(term("dahiliye", "pain_sites"), text).candidates]
        assert code in got, (text, got)


# --------------------------------------------------------------------------- 17. history questions


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        (
            "kulak_burun_bogaz",
            "voice_change",
            "Son günlerde sesinizde boğukluk ya da bir değişiklik oldu mu?",
        ),
        ("kulak_burun_bogaz", "mouth_opening", "Ağzınızı açmakta zorlanıyor musunuz?"),
        (
            "kulak_burun_bogaz",
            "one_side_swelling",
            "Boğazınızın ya da boynunuzun yalnızca bir tarafında şişlik var mı?",
        ),
        ("kulak_burun_bogaz", "antibiotic_course", "Bu şikâyet için antibiyotik kullandınız mı?"),
        ("kardiyoloji", "palpitation_pattern", "Çarpıntınız nasıl oluyor?"),
        (
            "kardiyoloji",
            "palpitation_dizzy",
            "Çarpıntıyla birlikte başınız dönüyor ya da bayılacak gibi oluyor musunuz?",
        ),
        ("kardiyoloji", "orthopnea", "Düz yattığınızda nefesiniz daralıyor mu?"),
        ("uroloji", "uro_nausea", "Son günlerde bulantınız ya da kusmanız oluyor mu?"),
        (
            "uroloji",
            "kidney_stone_history",
            "Daha önce size böbrek ya da idrar yolu taşı olduğu söylendi mi?",
        ),
    ],
)
def test_item_17_department_history_questions(repo: PackRegistry, dept: str, item_id: str, text: str) -> None:
    item = repo.pack(dept).items[item_id]
    assert item.text_tr == text and item.tier == "T2" and not item.red_flag


def test_item_17_record_only(repo: PackRegistry, engine: SessionEngine) -> None:
    new = {
        "kulak_burun_bogaz": ["voice_change", "mouth_opening", "one_side_swelling", "antibiotic_course"],
        # Pack revision 17 (sign-off item 2): orthopnoea is read by y_hf_pattern (test_signoff_r17).
        "kardiyoloji": ["palpitation_pattern", "palpitation_dizzy"],
        # Pack revision 19 (sign-off item 2): the nausea is read by y_uncontrolled_colic (test_signoff_r19).
        "uroloji": ["kidney_stone_history"],
    }
    from onvizit_protocols.engine import _predicate_items

    for dept, items in new.items():
        pack = repo.pack(dept)
        read = {i for r in [*pack.red_rules, *pack.yellow_rules] for i in _predicate_items(r.when)}
        assert not read & set(items), dept
    antibiotic = repo.pack("kulak_burun_bogaz").items["antibiotic_course"]
    assert [o.code for o in antibiotic.options] == ["no", "better", "not_better"]
    # Blood in the urine: the signed abdominal item, always asked in urology.
    uro = repo.pack("uroloji")
    assert uro.items["abd_red_urine"].tier == "T2"
    assert "abd_red_urine" in _ask(engine, "uroloji", {})
    assert "palpitation_pattern" in _ask(engine, "kardiyoloji", {"palpitations": "yes"})
    assert "palpitation_pattern" not in _ask(engine, "kardiyoloji", {"palpitations": "no"})


# --------------------------------------------------------------------------- 18. sudden onset, appetite


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("noroloji", "ha_thunderclap", "yok birden olmadi, yavas yavas artti"),
        ("noroloji", "ha_thunderclap", "yok dedim ya yavas yavas oldu"),
        ("noroloji", "ha_thunderclap", "birden degil yavas yavas artti"),
        ("beyin_cerrahisi", "ha_thunderclap", "yok, yavaş yavaş arttı"),
        ("noroloji", "worst_headache", "yok dedim ya yavas yavas oldu"),
        ("dahiliye", "abd_sudden_severe", "birden degil yavas yavas artti"),
        ("dahiliye", "abd_sudden_severe", "yok birden olmadi, yavas yavas artti"),
    ],
)
def test_item_18_gradual_onset_is_a_checked_no(dept: str, item_id: str, text: str) -> None:
    assert _read(dept, item_id, text) == [("no", N)]


def test_item_18_the_deny_cues_are_signed_rows(tables: dict[str, Any]) -> None:
    for dept, item_id in (
        ("noroloji", "ha_thunderclap"),
        ("noroloji", "worst_headache"),
        ("beyin_cerrahisi", "ha_thunderclap"),
        ("dahiliye", "abd_sudden_severe"),
        ("dahiliye", "ha_thunderclap"),
    ):
        cues, _ = deny_cues(tables[dept], item_id)
        assert ("yavas", "yavas") in cues, (dept, item_id)


def test_item_18_a_sudden_word_still_abstains_or_reads_yes() -> None:
    for text in ("evet birden basladi", "bir anda patlar gibi oldu"):
        assert ("no", N) not in _read("noroloji", "ha_thunderclap", text), text


def test_item_18_appetite_is_asked_once_the_migration_is_confirmed(repo: PackRegistry) -> None:
    pack = repo.pack("dahiliye")
    assert "abd_anorexia" in protected_items(pack, {"abd_migration": "yes"})
    assert "abd_anorexia" not in protected_items(pack, {"abd_migration": "no"})


@pytest.mark.parametrize("text", ["4 gundur bogazim agriyor yutkunurken cok aciyor", "boğazımda ağrı var"])
def test_item_16_the_story_names_the_throat_site(text: str) -> None:
    """CI on the merged branch: with a "Boğaz" option the story's throat is that site, not "Diğer"."""
    from test_dedupe import _specs

    from onvizit_protocols.narrative_fill import cue_facts_from_narrative

    got = {i: v for i, v, *_ in cue_facts_from_narrative(text, _specs("kulak_burun_bogaz"))}
    assert got.get("pain_sites") == ["bogaz"], got
