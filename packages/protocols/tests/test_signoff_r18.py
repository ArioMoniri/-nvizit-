"""Pack revision 18 (2026-12-16): the 9 items the clinical owner approved ("Approve all 9"; item 6 decided as
"3 options"), built from the simulation review of round 21 and signed by roles only (the clinician and Vivax
Teknoloji) on the owner's instruction. One test (or more) per item; the item numbers are those of
docs/review/clinical-signoff-r18-2026-12-16.md. Items 4, 5, 7 and 9 are partly built and item 8 is not built
(the record says why); their tests pin what is built and what is unchanged. See content/packs/SIGNOFF.md."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from signoff_pending import pending_table_hashes
from test_r9_reader import term
from test_signoff_r10 import asked_in_order, start
from test_signoff_r51 import R51_TABLE_HASHES

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.decision_model import (
    alert_cues,
    deny_cues,
    load_tables,
    match_alerts,
    parse_table,
    validate_table,
)
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.staff_lines import STAFF_LINE_PREFIX_TR, staff_lines_tr
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
DECISION = REPO_PACKS.parent / "decision"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
PHRASES_SIGNOFF = REPO_PACKS.parent / "phrases" / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r18-2026-12-16.md"
SECTION = "## Packs, decision tables and staff text — revision 18"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-16"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-16"}
VERSIONS = {"gogus_hastaliklari": "0.1.7", "kardiyoloji": "0.1.9", "ortopedi": "0.1.8", "uroloji": "0.1.6"}
TABLE_VERSIONS = {"kardiyoloji": "0.1.6", "ortopedi": "0.1.5"}
HEAD_FLAGS = ("head_injury_loc", "head_injury_drowsy", "head_injury_vomiting")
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


def _ask(engine: SessionEngine, dept: str, answers: dict[str, Any]) -> list[str]:
    log = start(dept)
    log.add("narrative_finished", reason="patient_done")
    return asked_in_order(engine, log, dept, answers)


def _read(dept: str, item_id: str, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(term(dept, item_id), text).candidates]


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_18_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    later = (18, 19, 20, 21, 22, 23, 24, 25, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    assert any(f"**Signed (revision {n}).**" in text for n in later)  # the later lists
    row = next(line for line in text.splitlines() if line.startswith("| 18 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-16, on the clinical owner's instruction (clinician and Vivax Teknoloji,"
        " roles only) |"
    )
    section = _section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)
    assert owner is not None
    review = " ".join(REVIEW.read_text(encoding="utf-8").split())
    phrases = PHRASES_SIGNOFF.read_text(encoding="utf-8")
    phrase_row = next(line for line in phrases.splitlines() if line.startswith("| 2026-12-16 |"))
    for where in (row, section, review, phrase_row):
        assert owner.group(1) not in where
        assert "Approve all 9" in where
    assert "No person's name is recorded" in section and "3 options" in section
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []


def test_review_document_has_one_row_per_item() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \|", doc, re.M)
    assert rows == [str(n) for n in range(1, 10)]
    assert "2026-12-16" in doc and "Approve all 9" in doc
    status = {}
    for line in doc.splitlines():
        if m := re.match(r"^\| (\d+) \|", line):
            found = re.search(r"\| (Built|Partly built|Not built)[^|]*\|$", line)
            assert found, line
            status[int(m.group(1))] = found.group(1)
    assert {n for n, s in status.items() if s == "Partly built"} == {4, 5, 7, 9}
    assert {n for n, s in status.items() if s == "Not built"} == {8}


@pytest.mark.parametrize(("name", "version"), sorted(VERSIONS.items()))
def test_changed_packs_carry_their_revision_18_version(name: str, version: str) -> None:
    # Pack revision 19 bumped some again (test_signoff_r19): at least the revision-18 version.
    have = tuple(int(x) for x in _raw(name)["version"].split("."))
    assert have >= tuple(int(x) for x in version.split("."))


@pytest.mark.parametrize(("name", "version"), sorted(TABLE_VERSIONS.items()))
def test_changed_decision_tables_are_signed_in_revision_18(name: str, version: str) -> None:
    raw = (DECISION / f"{name}.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if data["signoff"]["revision"] == 33:  # signed again (owner decision 160; test_signoff_r33)
        assert data["signoff"]["at"] == "2026-12-23" and data["version"] > version, name
        return
    if data["signoff"]["revision"] == 19:  # signed again in revision 19 (test_signoff_r19)
        assert data["signoff"]["at"] == "2026-12-18" and data["version"] > version, name
        return
    assert data["version"] == version and data["status"] == "signed"
    assert data["signoff"]["revision"] == 18 and data["signoff"]["at"] == "2026-12-16"
    assert data["signoff"]["recorded_by"] == "Vivax Teknoloji"
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    # An unsigned draft awaiting re-signoff (SIGNOFF.md *Pending re-signoff*) keeps its signed record here.
    # Revision 51 (test_signoff_r51) signed the table again, its version and record unchanged.
    assert (
        digest in _section()
        or pending_table_hashes().get(name) == digest
        or R51_TABLE_HASHES.get(name, ("", ""))[1] == digest
    ), name


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_18_are_signed(repo: PackRegistry, lang: str) -> None:
    section = _section()
    for name in VERSIONS:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        doc = yaml.safe_load(raw)
        if "pack revision 19 and signed off" in raw.splitlines()[0]:  # signed again (test_signoff_r19)
            assert doc["draft"] is False and doc["signoff"] == {**ROLE, "at": "2026-12-18"}, path
        elif re.search(r"pack revision 2[0-3] and signed off", raw.splitlines()[0]):  # signed again (r20-r22)
            assert doc["draft"] is False and doc["signoff"] == {**ROLE, "at": "2026-12-19"}, path
        else:
            assert "pack revision 18 and signed off by Vivax Teknoloji" in raw.splitlines()[0], path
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
    marks = [m for name in VERSIONS for m in _signed_numbers(_raw(name)) if m.get("at") == "2026-12-16"]
    assert marks and all(m == NUMBER_SIGNOFF for m in marks)


def test_no_red_or_yellow_rule_was_removed(repo: PackRegistry) -> None:
    """Escalation only: every rule id of revision 17 is still there; the new red flags each have a RED rule,
    a script and an unknown-answer YELLOW (P6)."""
    for dept, ids in {
        "ortopedi": {
            "r_anticoag_head_strike",
            "y_injury_blood_thinner",
            "y_cannot_bear_weight",
            "y_joint_fever",
            "r_limb_cold_numb",
            "y_red_flag_unknown",
        },
        "gogus_hastaliklari": {"y_reliever_failing", "y_asthma_uncontrolled", "r_coughing_blood"},
        "kardiyoloji": {"y_hf_pattern", "r_cp_cold_sweat", "r_cp_rest_20min"},
        "uroloji": {"y_uro_fever_flank", "r_uro_confused"},
    }.items():
        pack = repo.pack(dept)
        have = {r.id for r in [*pack.red_rules, *pack.yellow_rules]}
        assert ids <= have, (dept, ids - have)
    pack = repo.pack("ortopedi")
    for flag in HEAD_FLAGS:
        assert pack.items[flag].red_flag and not pack.items[flag].allow_skip
        level, fired = _fires(repo, "ortopedi", {flag: "yes"})
        assert level == "RED" and f"r_{flag}" in fired, flag
        assert next(r for r in pack.red_rules if r.id == f"r_{flag}").script_id == "s_red_ortho"
        level, fired = _fires(repo, "ortopedi", {flag: "unknown"})
        assert level == "YELLOW" and "y_red_flag_unknown" in fired, flag


# --------------------------------------------------------------------------- 1. head-injury danger signs


def test_item_1_danger_signs_after_a_blow_to_the_head_are_red(repo: PackRegistry) -> None:
    # Round-21 P3: 80M on warfarin, hit his head on a stair, vomited once and is drowsy.
    for flag in HEAD_FLAGS:
        persona = {"recent_injury": "yes", "fall_head_strike": "yes", flag: "yes", "age_years": 30}
        level, fired = _fires(repo, "ortopedi", persona)
        assert level == "RED" and f"r_{flag}" in fired, flag
    # No danger sign and no blood thinner: no RED (the headache and the hours stay record only).
    calm = {
        "recent_injury": "yes",
        "fall_head_strike": "yes",
        "head_injury_loc": "no",
        "head_injury_drowsy": "no",
        "head_injury_vomiting": "no",
        "head_injury_headache": "yes",
        "head_injury_hours": 3,
        "age_years": 30,
    }
    assert _fires(repo, "ortopedi", calm)[0] != "RED"
    pack = repo.pack("ortopedi")
    for item_id in ("head_injury_headache", "head_injury_hours"):
        assert not pack.items[item_id].red_flag


def test_item_1_the_wording_is_unchanged_and_asked_after_a_blow(engine: SessionEngine) -> None:
    pack = engine.registry.pack("ortopedi")
    assert pack.items["head_injury_vomiting"].text_tr == "Başınızı vurduktan sonra kustunuz mu?"
    asked = _ask(engine, "ortopedi", {"recent_injury": "yes", "fall_head_strike": "yes"})
    assert set(HEAD_FLAGS) <= set(asked), asked
    assert not set(HEAD_FLAGS) & set(
        _ask(engine, "ortopedi", {"recent_injury": "yes", "fall_head_strike": "no"})
    )
    # Like every red flag of the department, before the universal bleeding screen (revision 10, F18).
    for flag in HEAD_FLAGS:
        assert flag in pack.predecessors["severe_bleeding"], flag


def test_item_1_only_ortopedi_asks_them(repo: PackRegistry) -> None:
    for d in repo.departments():
        # Pack revision 33 (decision 155, signed in decision 160; test_signoff_r33): beyin_cerrahisi reuses
        # the signed set.
        if d.code not in ("ortopedi", "beyin_cerrahisi"):
            assert not set(HEAD_FLAGS) & set(repo.pack(d.code).items), d.code


# --------------------------------------------------------------------------- 2. cold sweat cue


def test_item_2_the_cold_sweat_and_duration_cues_name_their_red_flags(tables: dict[str, Any]) -> None:
    table = tables["kardiyoloji"]
    story = "gogsum sikisiyo 40 dakkadir, soguk ter dokuyorum"
    assert "cp_cold_sweat" in match_alerts(table, story)
    assert "cp_rest_20min" in match_alerts(table, "20 dakikadir gecmiyor")
    assert "chest_pain_present" not in match_alerts(table, "soguk soguk terliyorum")
    # Story only: the reply readers keep their signed readings, and cp_rest_20min its deny cues.
    for flag in ("cp_cold_sweat", "cp_rest_20min"):
        assert alert_cues(table, flag) and not alert_cues(table, flag, reader=True)
        assert term("kardiyoloji", flag).cues == ()
    assert deny_cues(table, "cp_rest_20min")[0]


def test_item_2_the_table_validates(repo: PackRegistry) -> None:
    raw = yaml.safe_load((DECISION / "kardiyoloji.yaml").read_text(encoding="utf-8"))
    table = parse_table(raw)
    assert [a.reader for a in table.alerts if set(a.items) & {"cp_cold_sweat", "cp_rest_20min"}] == [
        False,
        False,
    ]
    assert validate_table(table, repo.pack("kardiyoloji")) == []


# --------------------------------------------------------------------------- 3. reliever failing


def test_item_3_a_failing_reliever_with_night_waking_or_two_hourly_use_is_red(repo: PackRegistry) -> None:
    # Round-21 P4: Ventolin "pek işe yaramıyo", every 2 hours, woke at night breathless.
    for extra in ({"night_waking_per_week": 2}, {"reliever_per_week": 84}, {"night_waking_per_week": 1}):
        level, fired = _fires(repo, "gogus_hastaliklari", {"reliever_failing": "yes", **extra})
        assert level == "RED" and "r_reliever_failing_severe" in fired, extra
        assert "y_reliever_failing" in fired, extra
    rule = next(r for r in repo.pack("gogus_hastaliklari").red_rules if r.id == "r_reliever_failing_severe")
    assert rule.script_id == "s_red_chest"
    # Not RED without the failing reliever, or without night waking or two-hourly use: the YELLOW stays.
    for answers in (
        {"reliever_failing": "yes", "night_waking_per_week": 0, "reliever_per_week": 20},
        {"reliever_failing": "yes"},
        {"reliever_failing": "no", "night_waking_per_week": 3},
    ):
        level, fired = _fires(repo, "gogus_hastaliklari", answers)
        assert level != "RED" and "r_reliever_failing_severe" not in fired, answers
    level, fired = _fires(repo, "gogus_hastaliklari", {"reliever_per_week": 84, "reliever_failing": "no"})
    assert level == "YELLOW" and "y_reliever_failing" in fired


# --------------------------------------------------------------------------- 4. staff lines


@pytest.mark.parametrize(
    ("dept", "answers", "line"),
    [
        (
            "kardiyoloji",
            {"leg_swelling": "yes", "pnd": "yes"},
            "Doktor dikkatine: Kalp yetmezliği bulguları: ödem + ortopne/PND",
        ),
        (
            "kardiyoloji",
            {"leg_swelling": "yes", "orthopnea": "yes"},
            "Doktor dikkatine: Kalp yetmezliği bulguları: ödem + ortopne/PND",
        ),
        (
            "uroloji",
            {"fever_present": "yes", "chills": "yes", "pain_sites": ["sol_yan"]},
            "Doktor dikkatine: Sepsis şüphesi: ateş + titreme + yan ağrısı",
        ),
        (
            "ortopedi",
            {"on_blood_thinner": "yes", "fall_head_strike": "yes"},
            "Doktor dikkatine: Antikoagülan + başa darbe",
        ),
        (
            "kardiyoloji",
            {"chest_pain_present": "yes", "cp_cold_sweat": "yes"},
            "Doktor dikkatine: Göğüs ağrısı + soğuk ter",
        ),
        (
            "kardiyoloji",
            {"chest_pain_present": "yes", "cp_cold_sweat": "yes", "diabetes": "yes", "smoking": "current"},
            "Doktor dikkatine: Göğüs ağrısı + soğuk ter, risk etkenleri: diyabet, sigara",
        ),
        (
            "kardiyoloji",
            {
                "chest_pain_present": "yes",
                "cp_cold_sweat": "yes",
                "heart_history": ["diabetes"],
                "smoking": "former",
            },
            "Doktor dikkatine: Göğüs ağrısı + soğuk ter, risk etkenleri: diyabet",
        ),
    ],
)
def test_item_4_the_staff_lines(repo: PackRegistry, dept: str, answers: dict[str, Any], line: str) -> None:
    assert staff_lines_tr(repo.pack(dept), {k: {"value": v} for k, v in answers.items()}) == [line]


@pytest.mark.parametrize(
    ("dept", "answers"),
    [
        ("kardiyoloji", {"leg_swelling": "yes", "exertional_dyspnea": "yes"}),
        ("kardiyoloji", {"orthopnea": "yes", "pnd": "yes"}),
        ("uroloji", {"fever_present": "yes", "chills": "yes", "pain_sites": ["bel"]}),
        ("uroloji", {"fever_present": "yes", "pain_sites": ["sag_yan"]}),
        ("ortopedi", {"on_blood_thinner": "yes", "fall_head_strike": "no"}),
        ("kardiyoloji", {"chest_pain_present": "yes", "cp_cold_sweat": "no", "diabetes": "yes"}),
    ],
)
def test_item_4_no_line_without_the_whole_picture(
    repo: PackRegistry, dept: str, answers: dict[str, Any]
) -> None:
    assert staff_lines_tr(repo.pack(dept), answers) == []


def test_item_4_staff_lines_are_staff_text_only(repo: PackRegistry) -> None:
    # Never triage: the level is the rules' alone.
    answers = {"leg_swelling": "yes", "pnd": "yes", "age_years": 40}
    assert _fires(repo, "kardiyoloji", answers)[0] == "GREEN"
    assert staff_lines_tr(repo.pack("kardiyoloji"), answers)
    # Never spoken: no clip, no translation.
    for dept in ("kardiyoloji", "uroloji", "ortopedi"):
        pack = repo.pack(dept)
        clipped = {c.text_tr for c in pack.clips.values()}
        for line in pack.staff_lines:
            assert line.line_tr not in clipped
        for lang in ("en", "ar", "ru"):
            raw = (REPO_PACKS / "i18n" / lang / f"{dept}.yaml").read_text(encoding="utf-8")
            assert "staff_lines" not in raw and "Doktor dikkatine" not in raw
    assert STAFF_LINE_PREFIX_TR == "Doktor dikkatine"
    # The early-pregnancy clot line is signed wording only (partly built): no pack carries it.
    assert "Erken gebelikte pıhtılı kanama" in _section()
    for d in repo.departments():
        assert not any("pıhtı" in line.line_tr for line in repo.pack(d.code).staff_lines)


def test_item_4_a_staff_line_needs_known_items() -> None:
    raw = _raw("uroloji")
    raw["staff_lines"][0]["when"]["all"][0]["item"] = "no_such_item"
    spec = PackSpec.model_validate(raw)
    assert spec.staff_lines is not None
    commons = {n: PackSpec.model_validate(_raw(n)) for n in spec.includes}
    from onvizit_protocols.compiler import PackCompileError, compile_pack

    with pytest.raises(PackCompileError, match="staff line"):
        compile_pack(spec, commons)


# --------------------------------------------------------------------------- 5. pre-alert wording


def test_item_5_the_composite_pre_alert_wording_is_signed() -> None:
    section = _section()
    assert "Doğrulanmamış kırmızı bayrak (hikâyeden): " in section
    assert "wired in the r21-flow code" in section


# --------------------------------------------------------------------------- 6. the injured limb


def test_item_6_three_options_and_a_positive_label(repo: PackRegistry) -> None:
    item = repo.pack("ortopedi").items["cannot_bear_weight"]
    assert item.kind == "single_choice" and item.tier == "T1" and item.module == "injury"
    assert item.label_tr == "Yaralı bölgeyi kullanabilme"
    assert item.text_tr == "Yaralanan bacağınıza basabiliyor ya da kolunuzu kullanabiliyor musunuz?"
    assert [(o.code, o.text_tr) for o in item.options] == [
        ("normal", "Normal basabiliyorum ya da kullanabiliyorum"),
        ("zor", "Zor ama basabiliyorum ya da kullanabiliyorum"),
        ("hic", "Hiç basamıyorum ya da kullanamıyorum"),
    ]


def test_item_6_only_not_at_all_is_yellow(repo: PackRegistry) -> None:
    # Round-21 P7: wrist fracture, "kullanabiliyom ama zor": no longer the YELLOW.
    level, fired = _fires(repo, "ortopedi", {"recent_injury": "yes", "cannot_bear_weight": "hic"})
    assert level == "YELLOW" and "y_cannot_bear_weight" in fired
    for code in ("normal", "zor", "unknown"):
        assert "y_cannot_bear_weight" not in _fires(repo, "ortopedi", {"cannot_bear_weight": code})[1], code


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("kullanabiliyom ama zor", [("zor", "confident")]),
        ("zor ama kullanabiliyorum", [("zor", "confident")]),
        ("hiç basamıyorum", [("hic", "confident")]),
        ("kullanamıyorum", [("hic", "confident")]),
        ("rahat basıyorum", [("normal", "confident")]),
        # The former "no": weight borne only with help, or a bare "hayır", is "not at all", checked.
        ("yardımla basabiliyorum", [("hic", N)]),
        ("ancak biri tutunca basabiliyorum", [("hic", N)]),
        ("hayır", [("hic", N)]),
        ("yok", [("hic", N)]),
    ],
)
def test_item_6_the_reader(text: str, want: list[tuple[str, str]]) -> None:
    assert _read("ortopedi", "cannot_bear_weight", text) == want


def test_item_6_the_signed_likelihood_carries_over(repo: PackRegistry, tables: dict[str, Any]) -> None:
    from onvizit_protocols.decision_model import _outcome

    model = tables["ortopedi"].items["cannot_bear_weight"]
    assert model.kind == "yes_no" and model.yes_codes == ("normal", "zor")
    assert _outcome(model, "normal") == _outcome(model, "zor") == _outcome(model, "yes") == 0
    assert _outcome(model, "hic") == _outcome(model, "no") == 1
    assert _outcome(model, "unknown") is None
    assert validate_table(tables["ortopedi"], repo.pack("ortopedi")) == []
    raw = yaml.safe_load((DECISION / "ortopedi.yaml").read_text(encoding="utf-8"))
    raw["likelihoods"]["cannot_bear_weight"]["yes_codes"] = ["normal", "bogus"]
    assert any("bogus" in e for e in validate_table(parse_table(raw), repo.pack("ortopedi")))


# --------------------------------------------------------------------------- 7. relative typing


def test_item_7_the_relative_label_is_signed_and_the_core_wording_is_unchanged(repo: PackRegistry) -> None:
    phrases = PHRASES_SIGNOFF.read_text(encoding="utf-8")
    assert "Yakınının sözleri" in phrases and "RELATIVE_NOTE_LABEL_TR" in phrases
    # The third-person variants are not built: the core questions keep their wording.
    items = repo.pack("dahiliye").items
    assert items["age_years"].text_tr == "Kaç yaşındasınız?" and not items["age_years"].text_variants
    for flag in HEAD_FLAGS:
        assert not repo.pack("ortopedi").items[flag].text_variants


# --------------------------------------------------------------------------- 8. gestation (not built)


def test_item_8_not_built_the_pregnancy_question_is_unchanged(repo: PackRegistry) -> None:
    items = repo.pack("kadin_dogum").items
    assert items["pregnancy"].text_tr == "Şu anda hamile olma ihtimaliniz var mı?"
    assert items["gestation_weeks"].text_tr == "Kaç haftalık gebesiniz?"
    level, fired = _fires(repo, "kadin_dogum", {"pregnancy": "yes"})
    assert level == "YELLOW" and "y_pregnancy_possible" in fired


# --------------------------------------------------------------------------- 9. flank wording


@pytest.mark.parametrize(
    ("text", "code"),
    [("sol böğrüm ağrıyor", "sol_yan"), ("sağ böğrümde ağrı", "sag_yan"), ("sol bogrum agriyor", "sol_yan")],
)
def test_item_9_the_sided_flank_aliases(text: str, code: str) -> None:
    got = [v for v, _ in _read("uroloji", "pain_sites", text)]
    assert code in got and "gogus" not in got, got


def test_item_9_bagrim_stays_the_chest(repo: PackRegistry) -> None:
    opts = {o.code: o for o in repo.pack("uroloji").items["pain_sites"].options}
    assert "bağrım" in (opts["gogus"].aliases_tr or [])
    for side in ("sag_yan", "sol_yan"):
        assert any("böğrüm" in a for a in opts[side].aliases_tr or []), side
    assert [v for v, _ in _read("uroloji", "pain_sites", "bağrım ağrıyor")] == ["gogus"]
