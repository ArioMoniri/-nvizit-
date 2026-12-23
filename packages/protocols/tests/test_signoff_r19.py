"""Pack revision 19 (2026-12-18): the 12 items the clinical owner approved ("Approve all 12"; item 2 decided
as "YELLOW + staff line"), built from the simulation review of round 22 and signed by roles only (the
clinician and Vivax Teknoloji) on the owner's instruction. One test (or more) per item; the item numbers are
those of docs/review/clinical-signoff-r19-2026-12-18.md. Items 6, 7 and 8 are partly built and item 10 is not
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
from test_signoff_r10 import asked_in_order, default, start

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.decision_model import (
    alert_cues,
    load_tables,
    match_alerts,
    match_cues,
    parse_table,
    validate_table,
)
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.frontier import red_completing_items
from onvizit_protocols.red_core import RED_CORE_DEPARTMENT_SLOTS, red_core_plan
from onvizit_protocols.staff_lines import staff_lines_tr
from onvizit_protocols.story import STAFF_PRIOR_MI, story_text
from onvizit_protocols.summary import build_patient_summary
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
DECISION = REPO_PACKS.parent / "decision"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
PHRASES_SIGNOFF = REPO_PACKS.parent / "phrases" / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r19-2026-12-18.md"
SECTION = "## Packs, decision tables and staff text — revision 19"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-18"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-18"}
VERSIONS = {
    "common": "0.1.10",
    "dahiliye": "0.1.8",
    "endokrinoloji": "0.1.6",
    "gogus_hastaliklari": "0.1.8",
    "ortopedi": "0.1.9",
    "uroloji": "0.1.7",
}
TABLE_VERSIONS = {"dahiliye": "0.1.6", "ortopedi": "0.1.6", "uroloji": "0.1.2"}
COLIC_LINE = "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
FEVER_CONFUSION_LINE = "Doktor dikkatine: Ateş + bilinç değişikliği: sepsis/İYE açısından değerlendirin"
#: Item 7: the signed third-person wordings (pack, item, text).
PROXY = [
    ("common", "age_years", "Hastanın yaşı kaç?"),
    ("common", "sex", "Hastanın cinsiyeti nedir?"),
    ("common", "pregnancy", "Hastanın şu anda hamile olma ihtimali var mı?"),
    ("common", "allergies", "Hastanın herhangi bir ilaca, yiyeceğe ya da başka bir şeye alerjisi var mı?"),
    (
        "common",
        "allergy_list",
        "Hastanın neye alerjisi var? Aklınıza gelenleri söyleyebilir ya da yazabilirsiniz.",
    ),
    ("common", "current_medicines", "Hastanın her gün ya da düzenli kullandığı bir ilaç var mı?"),
    (
        "common",
        "medicine_list",
        "Hasta hangi ilaçları kullanıyor? Hatırladığınız kadarını söylemeniz yeterli.",
    ),
    (
        "common",
        "chronic_illness",
        "Daha önce bir doktorun hastaya söylediği, uzun süredir devam eden bir sağlık sorunu var mı?",
    ),
    (
        "dahiliye",
        "chronic_conditions",
        "Daha önce hastaya bunlardan hangileri söylendi? Birden fazlasını seçebilirsiniz.",
    ),
    ("dahiliye", "drowsy_confused", "Hastada son günlerde aşırı uykululuk ya da kafa karışıklığı oldu mu?"),
    (
        "endokrinoloji",
        "drowsy_confused",
        "Hastada son günlerde aşırı uykululuk ya da kafa karışıklığı oldu mu?",
    ),
    ("uroloji", "uro_confused", "Hastada ateşle birlikte kafa karışıklığı ya da aşırı uyku hâli oldu mu?"),
    ("ortopedi", "fall_head_strike", "Hasta düşerken ya da çarparken başını bir yere vurdu mu?"),
    ("ortopedi", "head_injury_loc", "Hasta başını vurduğunda kısa bir süre de olsa bayıldı mı?"),
    (
        "ortopedi",
        "head_injury_drowsy",
        "Hastada başını vurduktan sonra aşırı uyku hâli ya da kafa karışıklığı oldu mu?",
    ),
    ("ortopedi", "head_injury_vomiting", "Hasta başını vurduktan sonra kustu mu?"),
    ("ortopedi", "head_injury_headache", "Hastanın başını vurduktan sonra baş ağrısı oldu mu?"),
    ("ortopedi", "head_injury_hours", "Hasta başını vuralı yaklaşık kaç saat oldu?"),
]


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


def _lines(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> list[str]:
    return staff_lines_tr(repo.pack(dept), {k: {"value": v} for k, v in answers.items()})


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_19_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (19, 20, 21, 22, 23, 24, 25, 28, 29, 30, 31, 32, 34, 35)
    )  # 20-23: later lists
    row = next(line for line in text.splitlines() if line.startswith("| 19 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-18, on the clinical owner's instruction (clinician and Vivax Teknoloji,"
        " roles only) |"
    )
    section = _section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)
    assert owner is not None
    review = " ".join(REVIEW.read_text(encoding="utf-8").split())
    phrases = PHRASES_SIGNOFF.read_text(encoding="utf-8")
    phrase_row = next(line for line in phrases.splitlines() if line.startswith("| 2026-12-18 |"))
    for where in (row, section, review, phrase_row):
        assert owner.group(1) not in where
        assert "Approve all 12" in where
    assert "No person's name is recorded" in section and "YELLOW + staff line" in section
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []


def test_review_document_has_one_row_per_item() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \|", doc, re.M)
    assert rows == [str(n) for n in range(1, 13)]
    assert "2026-12-18" in doc and "Approve all 12" in doc and "YELLOW + staff line" in doc
    status = {}
    for line in doc.splitlines():
        if m := re.match(r"^\| (\d+) \|", line):
            found = re.search(r"\| (Built|Partly built|Not built)[^|]*\|$", line)
            assert found, line
            status[int(m.group(1))] = found.group(1)
    assert {n for n, s in status.items() if s == "Partly built"} == {6, 7, 8}
    assert {n for n, s in status.items() if s == "Not built"} == {10}


@pytest.mark.parametrize(("name", "version"), sorted(VERSIONS.items()))
def test_changed_packs_carry_their_revision_19_version(name: str, version: str) -> None:
    # Pack revision 20 bumped some again (test_signoff_r20): at least the revision-19 version.
    have = tuple(int(x) for x in _raw(name)["version"].split("."))
    assert have >= tuple(int(x) for x in version.split("."))


@pytest.mark.parametrize(("name", "version"), sorted(TABLE_VERSIONS.items()))
def test_changed_decision_tables_are_signed_in_revision_19(name: str, version: str) -> None:
    raw = (DECISION / f"{name}.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if data["signoff"]["revision"] in (22, 25):  # signed again (test_signoff_r22, test_signoff_r25)
        at = {22: "2026-12-19", 25: "2026-12-21"}[data["signoff"]["revision"]]
        assert data["signoff"]["at"] == at and data["version"] > version, name
        return
    assert data["version"] == version and data["status"] == "signed"
    assert data["signoff"]["revision"] == 19 and data["signoff"]["at"] == "2026-12-18"
    assert data["signoff"]["recorded_by"] == "Vivax Teknoloji"
    assert hashlib.sha256(raw.encode("utf-8")).hexdigest() in _section(), name


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_19_are_signed(repo: PackRegistry, lang: str) -> None:
    section = _section()
    for name in VERSIONS:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        doc = yaml.safe_load(raw)
        if re.search(r"pack revision 2[0-3] and signed off", raw.splitlines()[0]):  # signed again (r20-r22)
            assert doc["draft"] is False and doc["signoff"] == {**ROLE, "at": "2026-12-19"}, path
        else:
            assert "pack revision 19 and signed off by Vivax Teknoloji" in raw.splitlines()[0], path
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
    marks = [m for name in VERSIONS for m in _signed_numbers(_raw(name)) if m.get("at") == "2026-12-18"]
    assert len(marks) == 4 and all(m == NUMBER_SIGNOFF for m in marks)


def test_no_red_or_yellow_rule_was_removed(repo: PackRegistry) -> None:
    """Escalation only: every rule id the items touch is still there, and the RED rules of revision 18 still
    fire as they did."""
    for dept, ids in {
        "uroloji": {"y_uro_fever_flank", "y_red_flag_unknown", "r_uro_confused", "y_uncontrolled_colic"},
        "dahiliye": {"r_drowsy_confused", "y_red_flag_unknown", "y_high_fever", "y_abd_rlq_fever"},
        "gogus_hastaliklari": {"r_reliever_failing_severe", "y_reliever_failing", "y_asthma_uncontrolled"},
        "ortopedi": {"r_head_injury_loc", "r_anticoag_head_strike", "y_cannot_bear_weight"},
        "kardiyoloji": {"r_cp_cold_sweat", "r_cp_rest_20min", "y_hf_pattern"},
    }.items():
        pack = repo.pack(dept)
        have = {r.id for r in [*pack.red_rules, *pack.yellow_rules]}
        assert ids <= have, (dept, ids - have)
    assert _fires(repo, "dahiliye", {"drowsy_confused": "yes"})[0] == "RED"
    assert _fires(repo, "uroloji", {"uro_confused": "yes"})[0] == "RED"


# --------------------------------------------------------------------------- 1. RED completion reaches T2


def test_item_1_a_t2_input_that_completes_a_red_rule_is_urgent(repo: PackRegistry) -> None:
    pack = repo.pack("gogus_hastaliklari")
    assert pack.red_completion_tiers == {"T1", "T2"}
    t2 = ("night_waking_per_week", "reliever_per_week", "controller_inhaler")
    assert all(pack.items[i].tier == "T2" for i in t2)
    got = red_completing_items(pack, {"reliever_failing": "yes"}, t2)
    assert got == {"night_waking_per_week", "reliever_per_week"}
    # Not half armed: nothing is pulled forward.
    assert red_completing_items(pack, {"reliever_failing": "no"}, t2) == frozenset()


def test_item_1_the_night_waking_follows_a_failing_reliever(engine: SessionEngine) -> None:
    asked = _ask(engine, "gogus_hastaliklari", {"wheeze": "yes", "reliever_failing": "yes"})
    k = asked.index("reliever_failing")
    assert set(asked[k + 1 : k + 3]) == {"night_waking_per_week", "reliever_per_week"}, asked


def test_item_1_a_told_failing_reliever_opens_the_asthma_questions(engine: SessionEngine) -> None:
    # Round-22 P5: reliever_failing confirmed straight after the story (no wheeze answered yet); RED came 20
    # questions later. The failing reliever now opens its module, and the RED-completing inputs come next.
    pack = engine.registry.pack("gogus_hastaliklari")
    trigger = next(t for t in pack.triggers if t.id == "t_asthma_control")
    assert "asthma_control" in trigger.activate_modules
    log = start("gogus_hastaliklari", {"reliever_failing": "yes"})
    log.add("narrative_finished", reason="patient_done")
    asked = asked_in_order(engine, log, "gogus_hastaliklari", {"reliever_failing": "yes"})
    k = asked.index("reliever_failing")
    assert set(asked[k + 1 : k + 3]) == {"night_waking_per_week", "reliever_per_week"}, asked


# --------------------------------------------------------------------------- 2. uncontrolled colic


@pytest.mark.parametrize(
    "answers",
    [
        {"severity_peak": 8, "uro_nausea": "yes"},
        {"severity_worst": 9, "uro_nausea": "yes"},
        {"severity": 5, "severity_peak": 10, "uro_nausea": "yes", "pain_sites": ["sol_yan"]},
    ],
)
def test_item_2_uncontrolled_colic_is_yellow_with_the_staff_line(
    repo: PackRegistry, answers: dict[str, Any]
) -> None:
    level, fired = _fires(repo, "uroloji", answers)
    assert level == "YELLOW" and "y_uncontrolled_colic" in fired
    # Pack revision 21 (N3): the staff line also needs a flank pain; the YELLOW rule is unchanged.
    flank = {**answers, "pain_sites": ["sol_yan"]}
    assert COLIC_LINE in _lines(repo, "uroloji", flank)
    assert (COLIC_LINE in _lines(repo, "uroloji", answers)) == ("pain_sites" in answers)


@pytest.mark.parametrize(
    "answers",
    [
        {"severity_peak": 7, "uro_nausea": "yes"},
        {"severity_peak": 9, "uro_nausea": "no"},
        {"severity_peak": 9, "uro_nausea": "unknown"},
        {"severity_worst": 10},
        {"uro_nausea": "yes"},
    ],
)
def test_item_2_no_colic_yellow_without_both(repo: PackRegistry, answers: dict[str, Any]) -> None:
    assert "y_uncontrolled_colic" not in _fires(repo, "uroloji", answers)[1]
    assert COLIC_LINE not in _lines(repo, "uroloji", answers)


def test_item_2_only_uroloji(repo: PackRegistry) -> None:
    for d in repo.departments():
        pack = repo.pack(d.code)
        if d.code != "uroloji":
            assert "y_uncontrolled_colic" not in {r.id for r in pack.yellow_rules}, d.code
            assert not any("kolik" in line.line_tr for line in pack.staff_lines), d.code


# --------------------------------------------------------------------------- 3. fever + confusion line


def test_item_3_the_dahiliye_fever_and_confusion_line(repo: PackRegistry) -> None:
    answers = {"fever_present": "yes", "drowsy_confused": "yes", "age_years": 84}
    assert _lines(repo, "dahiliye", answers) == [FEVER_CONFUSION_LINE]
    # The confusion is RED of its own; the line is staff text only, never triage.
    assert _fires(repo, "dahiliye", answers)[0] == "RED"
    for partial in ({"fever_present": "yes", "drowsy_confused": "no"}, {"drowsy_confused": "yes"}):
        assert _lines(repo, "dahiliye", partial) == [], partial
    for lang in ("en", "ar", "ru"):
        raw = (REPO_PACKS / "i18n" / lang / "dahiliye.yaml").read_text(encoding="utf-8")
        assert "staff_lines" not in raw and "Doktor dikkatine" not in raw


# --------------------------------------------------------------------------- 4. stone cues


@pytest.mark.parametrize(
    "story",
    [
        "sol bogrumde agri var",
        "agri asagi kasiga iniyo",
        "kasiga vuruyo",
        "dalga dalga geliyo",
        "sancim var",
    ],
)
def test_item_4_the_stone_cues(tables: dict[str, Any], story: str) -> None:
    assert "urolithiasis" in match_cues(tables["uroloji"], story)


def test_item_4_the_table_validates(repo: PackRegistry) -> None:
    raw = yaml.safe_load((DECISION / "uroloji.yaml").read_text(encoding="utf-8"))
    table = parse_table(raw)
    stone = next(h for h in table.hypotheses if h.id == "urolithiasis")
    for cue in ("bogr", "kasiga in", "kasiga vur", "dalga dalga", "sanci"):
        assert tuple(cue.split()) in stone.cues, cue
    assert validate_table(table, repo.pack("uroloji")) == []


# --------------------------------------------------------------------------- 5. dialect alert cues


def test_item_5_the_dialect_confusion_cues(repo: PackRegistry, tables: dict[str, Any]) -> None:
    table = tables["dahiliye"]
    # Round-22 P8.
    assert "drowsy_confused" in match_alerts(table, "2 gundur sacmaliyo, bizi tanimiyo gibi bazen")
    assert "drowsy_confused" in match_alerts(table, "annem sacmaliyo")
    assert "drowsy_confused" in match_alerts(table, "babam bizi tanimiyo")
    # Story only, like the row they join: the reply reader keeps its signed reading.
    assert ("sacmaliyo",) in alert_cues(table, "drowsy_confused")
    assert ("sacmaliyo",) not in alert_cues(table, "drowsy_confused", reader=True)
    assert validate_table(table, repo.pack("dahiliye")) == []


# --------------------------------------------------------------------------- 6. ankle aliases


def test_item_6_the_sided_ankle_aliases(repo: PackRegistry) -> None:
    opts = {o.code: o for o in repo.pack("ortopedi").items["pain_sites"].options}
    assert opts["sag_ayak"].aliases_tr == ["sağ ayak bileği", "sağ ayak bileğim", "sağ ayak bileğimde"]
    assert opts["sol_ayak"].aliases_tr == ["sol ayak bileği", "sol ayak bileğim", "sol ayak bileğimde"]
    # The option texts are unchanged (aliases are never shown or spoken).
    assert (opts["sag_ayak"].text_tr, opts["sol_ayak"].text_tr) == ("Sağ ayak", "Sol ayak")


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("sağ ayak bileğim ağrıyor", "sag_ayak"),
        ("Sag ayak bilegi", "sag_ayak"),
        ("sol ayak bileğimde", "sol_ayak"),
    ],
)
def test_item_6_a_sided_ankle_reads_the_foot(text: str, code: str) -> None:
    got = [v for v, _ in _read("ortopedi", "pain_sites", text)]
    assert code in got, got


def test_item_6_an_unsided_ankle_names_no_side() -> None:
    got = [v for v, _ in _read("ortopedi", "pain_sites", "ayak bileğim ağrıyor")]
    assert "sag_ayak" not in got and "sol_ayak" not in got, got


# --------------------------------------------------------------------------- 7. a relative's wording


@pytest.mark.parametrize(("dept", "item_id", "text"), PROXY)
def test_item_7_the_third_person_wordings_are_signed(
    repo: PackRegistry, dept: str, item_id: str, text: str
) -> None:
    pack = repo.pack(dept if dept != "common" else "dahiliye")
    item = pack.items[item_id]
    assert item.text_proxy_tr == text
    assert pack.clips[f"item:{item_id}:proxy"].text_tr == text
    for lang in ("en", "ar", "ru"):
        loc = repo.localized(pack.department_code, lang)
        assert loc.clips[f"item:{item_id}:proxy"].text, (lang, item_id)


def test_item_7_not_yet_shown_the_patient_wording_is_unchanged(engine: SessionEngine) -> None:
    # Partly built: the selector is pending, so every session still hears the second-person question.
    pack = engine.registry.pack("dahiliye")
    assert pack.items["age_years"].text_tr == "Kaç yaşındasınız?"
    log = start("dahiliye")
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    assert state.question is not None
    assert state.question["text_tr"] == pack.items[state.question["item_id"]].text_tr


def test_item_7_the_child_packs_have_no_relative_wording(repo: PackRegistry) -> None:
    pack = repo.pack("pediatri")
    assert not any(i.text_proxy_tr for i in pack.items.values())


def test_item_7_a_derived_item_has_no_relative_wording() -> None:
    raw = _raw("common")
    item = next(i for i in raw["items"] if i["id"] == "severity_peak")
    item["text_proxy_tr"] = "Hastanın şikâyeti en kötü olduğunda ne kadar şiddetli?"
    from onvizit_protocols.compiler import PackCompileError, compile_pack

    spec = PackSpec.model_validate(_raw("dahiliye"))
    commons = {n: PackSpec.model_validate(raw if n == "common" else _raw(n)) for n in spec.includes}
    with pytest.raises(PackCompileError, match="never asked"):
        compile_pack(spec, commons)


# --------------------------------------------------------------------------- 8. stopped controller


def test_item_8_the_stopped_controller_wording_is_signed_not_wired(repo: PackRegistry) -> None:
    assert "Kontrol ilacı kesilmiş + kurtarıcı yanıtsız" in _section()
    for d in repo.departments():
        assert not any("Kontrol ilacı" in line.line_tr for line in repo.pack(d.code).staff_lines), d.code
    # The signed controller question and the reliever rules are unchanged.
    pack = repo.pack("gogus_hastaliklari")
    assert pack.items["controller_inhaler"].text_tr == (
        "Her gün düzenli kullandığınız koruyucu bir nefes spreyiniz var mı?"
    )


# --------------------------------------------------------------------------- 9. prior heart attack


def _staff_story(repo: PackRegistry, answers: dict[str, Any], voice: str = "staff") -> str:
    pack = repo.pack("kardiyoloji")
    stored = {k: {"value": v, "evidence": []} for k, v in answers.items()}
    summary = build_patient_summary(pack, list(answers), stored, set(), set(), "YELLOW", None)
    rows = [i for s in summary["sections"] for i in s["items"]]
    return story_text(pack, rows, stored, "tr", voice=voice)


def test_item_9_a_prior_heart_attack_in_staff_words(repo: PackRegistry) -> None:
    assert STAFF_PRIOR_MI["tr"] == "Geçirilmiş kalp krizi."
    alone = _staff_story(repo, {"heart_history": ["heart_attack"]})
    assert "Geçirilmiş kalp krizi." in alone and "Kalp krizi olduğunu belirtiyor" not in alone
    both = _staff_story(repo, {"heart_history": ["heart_attack", "hypertension"]})
    assert "Geçirilmiş kalp krizi." in both and "kalp krizi olduğunu" not in both.lower()
    assert "olduğunu belirtiyor" in both  # the other history is said as before
    # The patient's read-back is unchanged.
    patient = _staff_story(repo, {"heart_history": ["heart_attack"]}, voice="patient")
    assert "Geçirilmiş" not in patient


# --------------------------------------------------------------------------- 10. fall-premised question


def test_item_10_not_built_the_fall_questions_are_unchanged(repo: PackRegistry) -> None:
    pack = repo.pack("ortopedi")
    item = pack.items["fall_fainted"]
    assert (
        item.module == "fall_detail"
        and item.text_tr == "Düşmeden hemen önce bayıldınız mı, ya da başınız döndü mü?"
    )
    trigger = next(t for t in pack.triggers if t.id == "t_fall_detail")
    assert trigger.activate_modules == ["fall_detail"]


# --------------------------------------------------------------------------- 11. duplicate questions


def test_item_11_the_two_activity_questions_cover_each_other(
    repo: PackRegistry, tables: dict[str, Any]
) -> None:
    table = tables["ortopedi"]
    pairs = {(c.item, c.by) for c in table.covers}
    assert ("daily_limits", ("aggravating_activity",)) in pairs
    assert ("aggravating_activity", ("daily_limits",)) in pairs
    pack = repo.pack("ortopedi")
    for item_id in ("daily_limits", "aggravating_activity"):
        assert not pack.items[item_id].red_flag and pack.items[item_id].tier == "T2"
    assert validate_table(table, pack) == []


def test_item_11_one_of_the_two_is_asked(engine: SessionEngine, tables: dict[str, Any]) -> None:
    """The booth writes the cover (``item_covered``, ``BoothService.dedupe``) before it picks each question.
    Since revisions 31 and 32 (the family counts T2, the habits outside the question limit) the knee visit has
    room for both, so the cover, not the question budget, is what keeps the second one out."""
    from test_dedupe import _booth, _story

    table = tables["ortopedi"]
    answers = {"pain_location": "knee", "recent_injury": "no"}
    log = _story("ortopedi")
    asked: list[str] = []
    state = _booth(engine, table, log, "")
    for _ in range(80):
        if state.screen != "question" or state.question is None:
            break
        item = state.question["item_id"]
        asked.append(item)
        log.answer(item, answers.get(item, default(engine.registry, "ortopedi", item)))
        state = _booth(engine, table, log, "")
    assert len({"daily_limits", "aggravating_activity"} & set(asked)) == 1, asked


# --------------------------------------------------------------------------- 12. ACS detail in the RED core


def test_item_12_the_kardiyoloji_red_core_asks_radiation_and_nausea(repo: PackRegistry) -> None:
    assert RED_CORE_DEPARTMENT_SLOTS["kardiyoloji"] == (("cp_radiation",), ("cp_nausea",))
    plan = red_core_plan(repo.pack("kardiyoloji"))
    assert plan[:4] == [["age_years"], ["sex"], ["cp_radiation"], ["cp_nausea"]]
    # Signed items, asked with their signed text.
    pack = repo.pack("kardiyoloji")
    assert pack.items["cp_radiation"].text_tr == "Ağrı başka bir yere de vuruyor mu?"
    assert (
        pack.items["cp_nausea"].text_tr
        == "Göğüs ağrınızla birlikte midenizin bulandığı ya da kustuğunuz oldu mu?"
    )
    # Other departments keep their plan.
    assert ["cp_radiation"] not in red_core_plan(repo.pack("dahiliye"))
