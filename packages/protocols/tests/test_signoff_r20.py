"""Pack revision 20 (2026-12-19): the 11 items the clinical owner approved (all 11, each at its default
recommendation; item 1 as option A, item 4 as "do not lower 84"), built from the simulation review of round
23 and signed by roles only (the clinician, the pharmacist for the medicine check, and Vivax Teknoloji) on
the owner's instruction. One test (or more) per item; the item numbers are those of
docs/review/clinical-signoff-r20-2026-12-19.md. This file pins the signed content and what the content alone
does (cue matching, the alert naming the right item, rules firing from answers); the code parts of items 4,
5, 6, 7, 10 and 11 are named in the record. See content/packs/SIGNOFF.md."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_r9_reader import term
from test_signoff_r10 import asked_in_order, start
from test_signoff_r19 import PROXY

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols.decision_model import (
    alert_cues,
    load_tables,
    match_alerts,
    table_terms,
    validate_table,
)
from onvizit_protocols.frontier import FrontierInput, compute_frontier, red_rule_inputs
from onvizit_protocols.medicines import load_lexicons, parse_medicines
from onvizit_protocols.narrative_fill import alert_fact_from_narrative
from onvizit_protocols.phrases import load_phrases
from onvizit_protocols.red_core import RED_CORE_ONLY_ITEMS
from onvizit_protocols.staff_lines import staff_lines_tr
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
DECISION = REPO_PACKS.parent / "decision"
LEXICON = REPO_PACKS.parent / "lexicon"
PHRASES = REPO_PACKS.parent / "phrases"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
PHRASES_SIGNOFF = PHRASES / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r20-2026-12-19.md"
SECTION = "## Packs, lexicons, decision tables, staff text and UI phrases — revision 20"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-19"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-19"}
VERSIONS = {"common": "0.1.11", "ortopedi": "0.1.10", "uroloji": "0.1.8"}
#: Pack revision 21 (test_signoff_r21) bumped these again: the fluid cues and the movement row's story
#: conditions (kadin_dogum), the second reliever row (gogus_hastaliklari), the colic line's flank premise.
FLUID_CUES_R21 = [
    "sularim geldi",
    "sularim geliyo",
    "suyum bosaldi",
    "suyum patladi",
    "kesem patladi",
    "alttan su geliyo",
    "alttan su geldi",
    "suyum gelmeye",
    "suyum hala geliyo",
    "suyum cok geldi",
]
#: Item 7 changes comments only in these: the pack, its version and its translations are unchanged.
COMMENT_ONLY = {"dahiliye": "0.1.8", "endokrinoloji": "0.1.6"}
TABLE_VERSIONS = {"gogus_hastaliklari": "0.1.2", "kadin_dogum": "0.1.3"}
COLIC_LINE = "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
HIP_LINE = "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"
DIURETIC_LINE = (
    "Doktor dikkatine: Diüretik kullanırken kısa sürede kilo artışı: kalp yetmezliği açısından değerlendirin"
)
RED_SCRIPT = "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."
BRIDGE = (
    "Görevli gelene kadar size birkaç kısa soru soracağım. Cevaplarınız size daha hızlı yardım edilmesini"
    " sağlar. İstemezseniz durabilirsiniz."
)
CLOSING = "Eklemek istediğiniz başka bir şey var mı?"
CLOSING_PROXY = "Hasta hakkında eklemek istediğiniz başka bir şey var mı?"
VERBAL = (
    "Sayı vermek zor gelirse şöyle sorayım: şikâyetiniz sizi az mı, orta derecede mi, yoksa çok mu rahatsız"
    " ediyor?"
)
MOVEMENT_CUES = [
    "kipirdami",
    "hic kipirdami",
    "oynami",
    "hic oynami",
    "hareket etmi",
    "hic hareket etmi",
    "tekme atmi",
    "hic tekme atmi",
    "hareketi yok",
    "hareketleri yok",
    "hareketi azaldi",
    "hareketleri azaldi",
    "hareketi azaliyo",
    "hareketleri azaliyo",
    "hareketini hissetmi",
    "hareketlerini hissetmi",
    "az kipirda",
    "az oynuyo",
    "az hareket ed",
]
N, C = "needs_check", "confident"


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


def _frontier_input(answers: dict[str, Any]) -> FrontierInput:
    return FrontierInput(
        answers=answers,
        skipped=frozenset(),
        planner_added=(),
        elapsed_s=0.0,
        questions_answered=0,
        finish_early=False,
    )


def _lines(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> list[str]:
    return staff_lines_tr(repo.pack(dept), {k: {"value": v} for k, v in answers.items()})


def _reply(tables: dict[str, Any], dept: str, item_id: str, text: str) -> list[tuple[object, str]]:
    """The reply as the booth reads it: the red flag's reader cues from the signed table."""
    item = table_terms(tables[dept], term(dept, item_id))
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def _staff_alerted(repo: PackRegistry, tables: dict[str, Any], dept: str, story: str) -> set[str]:
    """The red flags the story pre-alert names (the API's ``story_red_flag_alert``): told "yes" by an
    alert cue of the story, a red flag of the pack, read by a RED rule."""
    pack, table = repo.pack(dept), tables[dept]
    reads = red_rule_inputs(pack)
    out = set()
    for item_id in match_alerts(table, story):
        told = alert_fact_from_narrative(story, item_id, alert_cues(table, item_id))
        if told is not None and pack.items[item_id].red_flag and item_id in reads:
            out.add(item_id)
    return out


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_20_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (20, 21, 22, 23, 24, 25, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # 21, 22: the later lists
    row = next(line for line in text.splitlines() if line.startswith("| 20 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician, pharmacist and"
        " Vivax Teknoloji, roles only) |"
    )
    section = _section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)
    assert owner is not None
    review = " ".join(REVIEW.read_text(encoding="utf-8").split())
    phrases = PHRASES_SIGNOFF.read_text(encoding="utf-8")
    phrase_row = next(line for line in phrases.splitlines() if line.startswith("| 2026-12-19 |"))
    for where in (row, section, review, phrase_row):
        assert owner.group(1) not in where
        assert "11 items" in where
    assert "No person's name is recorded" in section
    assert "option A" in section and "do not lower 84" in section
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []


def test_review_document_has_one_row_per_item() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \|", doc, re.M)
    assert rows == [str(n) for n in range(1, 12)]
    assert "2026-12-19" in doc and "approved all 11 items" in doc
    for line in doc.splitlines():
        if re.match(r"^\| \d+ \|", line):
            assert re.search(r"\| (Built|Partly built)[^|]*\|$", line), line


@pytest.mark.parametrize(("name", "version"), sorted(VERSIONS.items()))
def test_changed_packs_carry_their_revision_20_version(name: str, version: str) -> None:
    # Pack revision 21 bumped uroloji again (test_signoff_r21): at least the revision-20 version.
    have = tuple(int(x) for x in _raw(name)["version"].split("."))
    assert have >= tuple(int(x) for x in version.split("."))


@pytest.mark.parametrize(("name", "version"), sorted(COMMENT_ONLY.items()))
def test_comment_only_packs_keep_their_version(name: str, version: str) -> None:
    # Pack revision 22 changed dahiliye (sign-off items SC2 and SC6; test_signoff_r22), pack revision 29 both
    # (decision 130, the S2 staff line; test_signoff_r29), pack revision 30 dahiliye (decision 131, the cough
    # red flags; test_signoff_r30), pack revision 31 dahiliye (decision 134, the relative's fever line;
    # test_signoff_r31). Pack revision 33 (decision 160; test_signoff_r33) changed both again, and the draft
    # revision 38 (the reconciliation of 31 and 33; test_signoff_r38) dahiliye once more.
    # Pack revision 43 (the urine screen; test_urine_screen) dahiliye once more.
    assert _raw(name)["version"] == {"dahiliye": "0.1.14", "endokrinoloji": "0.1.8"}[name]
    assert "Pack revision 20" in (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")


@pytest.mark.parametrize(("name", "version"), sorted(TABLE_VERSIONS.items()))
def test_changed_decision_tables_are_signed_in_revision_20(name: str, version: str) -> None:
    raw = (DECISION / f"{name}.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if data["signoff"]["revision"] == 33:  # signed again (owner decision 160; test_signoff_r33)
        assert data["signoff"]["at"] == "2026-12-23" and data["version"] > version, name
        return
    if data["signoff"]["revision"] in (21, 22, 23):  # signed again (test_signoff_r21 to r23)
        assert data["signoff"]["at"] == "2026-12-19" and data["version"] > version, name
        return
    assert data["version"] == version and data["status"] == "signed"
    assert data["signoff"]["revision"] == 20 and data["signoff"]["at"] == "2026-12-19"
    assert data["signoff"]["recorded_by"] == "Vivax Teknoloji"
    assert hashlib.sha256(raw.encode("utf-8")).hexdigest() in _section(), name


def test_the_medicine_checks_are_signed_in_revision_20() -> None:
    checks = mc.load_checks(load_lexicons())
    assert checks.version == "1.3.0" and checks.signoff is not None
    assert checks.signoff["revision"] == 20 and checks.signoff["at"] == "2026-12-19"
    assert checks.signoff["recorded_by"] == "Vivax Teknoloji"
    assert checks.sha256 in _section()


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_20_are_signed(repo: PackRegistry, lang: str) -> None:
    section = _section()
    for name in VERSIONS:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        # Pack revisions 21 and 22 signed some again (test_signoff_r21, r22).
        assert re.search(r"pack revision 2[0-3] and signed off by Vivax Teknoloji", raw.splitlines()[0]), path
        doc = yaml.safe_load(raw)
        assert doc["draft"] is False and doc["signoff"] == ROLE, path
        assert f"`i18n/{lang}/{name}.yaml`" in section, path
    for name in COMMENT_ONLY:  # not translated again: the Turkish pack did not change
        raw = (REPO_PACKS / "i18n" / lang / f"{name}.yaml").read_text(encoding="utf-8")
        # Pack revision 22 signed dahiliye again (test_signoff_r22).
        assert re.search(r"pack revision (19|22) and signed off by Vivax Teknoloji", raw.splitlines()[0]), (
            name
        )
    status = repo.language_status(lang)
    assert status.complete and status.reviewed, status.problems
    found = {p.id: p.text for p in load_phrases(PHRASES, lang).phrases}
    for key in ("red_core_bridge", "confirm_absent_ending", "confirm_present_ending"):
        assert found[key].strip(), key


def _signed_numbers(node: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if set(node) == {"value", "signoff"}:
            out.append(node)
        for v in node.values():
            out += _signed_numbers(v)
    elif isinstance(node, list):
        for v in node:
            out += _signed_numbers(v)
    return out


def test_new_numbers_are_signed_by_role() -> None:
    """Two new numbers in all: the current severity of 8 in the colic rule and in its staff line."""
    packs = sorted(p.stem for p in REPO_PACKS.glob("*.yaml"))
    marks = [
        (name, m)
        for name in packs
        for m in _signed_numbers(_raw(name))
        if m["signoff"].get("at") == "2026-12-19"
        # Pack revision 23 signs its own numbers on the same day (test_signoff_r23).
        and name not in ("common", "common_cocuk", "ddx_abdominal_pain")
    ]
    # Pack revision 22 (sign-off item SC3) adds three: the severity of 8 of the protected nausea row.
    assert [name for name, _ in marks] == ["uroloji"] * 5
    assert all(m == {"value": 8, "signoff": NUMBER_SIGNOFF} for _, m in marks)


def test_no_red_or_yellow_rule_was_removed_or_lowered(repo: PackRegistry) -> None:
    """Escalation only: every rule the items touch is still there with its signed numbers."""
    for dept, ids in {
        "uroloji": {"y_uncontrolled_colic", "y_uro_fever_flank", "y_red_flag_unknown", "r_uro_confused"},
        "gogus_hastaliklari": {"r_reliever_failing_severe", "y_reliever_failing", "y_asthma_uncontrolled"},
        "ortopedi": {"r_head_injury_loc", "r_anticoag_head_strike", "y_cannot_bear_weight"},
        "kadin_dogum": {"y_high_severity", "y_pregnancy_possible", "y_pregnancy_known"},
        "kardiyoloji": {"y_high_severity", "y_hf_pattern", "y_high_severity_verbal"},
    }.items():
        pack = repo.pack(dept)
        have = {r.id for r in [*pack.red_rules, *pack.yellow_rules]}
        assert ids <= have, (dept, ids - have)
    for flag in ("preg_vaginal_bleeding", "preg_reduced_movements", "preg_fluid_leak"):
        assert _fires(repo, "kadin_dogum", {flag: "yes"})[0] == "RED", flag
    # The colic rule still fires on its two revision-19 alternatives.
    for answers in ({"severity_peak": 8, "uro_nausea": "yes"}, {"severity_worst": 8, "uro_nausea": "yes"}):
        assert "y_uncontrolled_colic" in _fires(repo, "uroloji", answers)[1]
    # No red flag was added.
    assert not repo.pack("kardiyoloji").items["severity_verbal"].red_flag
    assert not repo.pack("kardiyoloji").items["red_core_anything_else"].red_flag


# --------------------------------------------------------------------------- 1. obstetric alert remap


def test_item_1_the_three_rows_name_their_own_red_flag(repo: PackRegistry, tables: dict[str, Any]) -> None:
    table = tables["kadin_dogum"]
    rows = {tuple(" ".join(c) for c in a.cues): a for a in table.alerts}
    bleeding = rows[("hamileyim kanama", "gebeyim kanama", "hamileyken kanama")]
    assert bleeding.items == ("pregnancy", "preg_vaginal_bleeding")
    assert rows[tuple(MOVEMENT_CUES)].items == ("pregnancy", "preg_reduced_movements")
    # Pack revision 21 (N1): ten more fluid cues on the same row.
    # Pack revision 22 (P2): more fluid cues after these (test_signoff_r22).
    fluid = next(a for a in table.alerts if a.items == ("pregnancy", "preg_fluid_leak"))
    assert [" ".join(c) for c in fluid.cues][:14] == [
        "suyum geldi",
        "suyum akti",
        "suyum geliyo",
        "suyum akiyo",
        *FLUID_CUES_R21,
    ]
    # The two rows the item leaves as they were.
    assert rows[("cok kan kaybed", "kanama durmuyor", "durmayan kanama")].items == ("severe_bleeding",)
    assert rows[("pihti", "pihti geliyor")].items == ("preg_vaginal_bleeding",)
    assert len(table.alerts) == 5
    # The positive stems are gone: no cue of the table starts with "bebegim hareket" or "bebek kipirda".
    said = {" ".join(c) for a in table.alerts for c in a.cues}
    assert not {"bebegim hareket", "bebek kipirda"} & said
    assert validate_table(table, repo.pack("kadin_dogum")) == []
    # Every alert row of the table now names a red flag that a RED rule reads (r23 C1: one named none).
    pack = repo.pack("kadin_dogum")
    reads = red_rule_inputs(pack)
    for alert in table.alerts:
        assert any(pack.items[i].red_flag and i in reads for i in alert.items), alert.items


@pytest.mark.parametrize(
    "story",
    [
        "sabahtan beri bebek kipirdamiyo",
        "hamileyim. sabahtan beri bebek kipirdamiyo",  # round-23 P8, as typed
        "bebek oynamiyo",
        "bebegim hic hareket etmiyor",
        "bebek tekme atmiyo",
        "bebek hareketleri azaldi",
        "bebegimin hareketini hissetmiyorum",
        "bebeğim hiç hareket etmiyor",
        "bebeğimin hareketleri azaldı",
    ],
)
def test_item_1_the_baby_not_moving_alerts_under_its_red_flag(
    repo: PackRegistry, tables: dict[str, Any], story: str
) -> None:
    assert "preg_reduced_movements" in match_alerts(tables["kadin_dogum"], story)
    # The told red flag reaches the staff pre-alert ("bebeğim" beside the cue is the patient's own baby).
    assert _staff_alerted(repo, tables, "kadin_dogum", story) == {"preg_reduced_movements"}


@pytest.mark.parametrize(
    "story",
    [
        "bebeğim hareket ediyor",
        "bebegim hareket ediyor iyi",
        "bebek kipirdiyor",
        "bebegin hareketleri azalmadi",
        "bebek kipirdamiyo degil",
        "suyum gelmedi",
        "hamileyim kanama yok",
    ],
)
def test_item_1_a_moving_baby_or_a_denial_does_not_alert(
    repo: PackRegistry, tables: dict[str, Any], story: str
) -> None:
    assert match_alerts(tables["kadin_dogum"], story) == ()
    assert _staff_alerted(repo, tables, "kadin_dogum", story) == set()


@pytest.mark.parametrize(
    ("story", "flag"),
    [
        ("hamileyim kanamam var", "preg_vaginal_bleeding"),
        ("gebeyim kanama basladi", "preg_vaginal_bleeding"),
        ("suyum geldi", "preg_fluid_leak"),
        ("suyum akiyo galiba", "preg_fluid_leak"),
        ("suyum geliyor", "preg_fluid_leak"),
    ],
)
def test_item_1_bleeding_and_fluid_alert_under_their_red_flags(
    repo: PackRegistry, tables: dict[str, Any], story: str, flag: str
) -> None:
    assert set(match_alerts(tables["kadin_dogum"], story)) == {"pregnancy", flag}
    assert _staff_alerted(repo, tables, "kadin_dogum", story) == {flag}


@pytest.mark.parametrize(
    "text",
    [
        "azalmak ne hic kipirdamiyo diyorum",  # round-23 P8: was recorded "Hayır"
        "hic kipirdamiyo",
        "bebek hic oynamiyo",
        "evet hic kipirdamiyo",
        "yok, bebek az oynuyor bugün",
    ],
)
def test_item_1_the_reply_reader_reads_the_baby_not_moving_as_a_checked_yes(
    tables: dict[str, Any], text: str
) -> None:
    assert _reply(tables, "kadin_dogum", "preg_reduced_movements", text) == [("yes", N)]


@pytest.mark.parametrize(
    "text", ["azalmadı, normal oynuyor", "yok iyi hareket ediyor", "hayır", "yok kıpırdıyor"]
)
def test_item_1_a_moving_baby_is_a_no(tables: dict[str, Any], text: str) -> None:
    assert [v for v, _ in _reply(tables, "kadin_dogum", "preg_reduced_movements", text)] == ["no"]


def test_item_1_option_a_all_three_rows_are_read_by_the_reply_reader(tables: dict[str, Any]) -> None:
    table = tables["kadin_dogum"]
    assert {" ".join(c) for c in alert_cues(table, "preg_reduced_movements", reader=True)} == set(
        MOVEMENT_CUES
    )
    # Pack revision 22 (P2): the new fluid cues are read too (test_signoff_r22).
    assert {" ".join(c) for c in alert_cues(table, "preg_fluid_leak", reader=True)} >= {
        "suyum geldi",
        "suyum akti",
        "suyum geliyo",
        "suyum akiyo",
        *FLUID_CUES_R21,  # pack revision 21 (N1)
    }
    # The bleeding cues are read; the signed "pihti" row stays story only.
    assert {" ".join(c) for c in alert_cues(table, "preg_vaginal_bleeding", reader=True)} == {
        "hamileyim kanama",
        "gebeyim kanama",
        "hamileyken kanama",
    }
    assert ("pihti",) in alert_cues(table, "preg_vaginal_bleeding")
    assert _reply(tables, "kadin_dogum", "preg_vaginal_bleeding", "hamileyim kanamam var") == [("yes", N)]
    assert _reply(tables, "kadin_dogum", "preg_fluid_leak", "suyum geldi") == [("yes", N)]
    assert [v for v, _ in _reply(tables, "kadin_dogum", "preg_fluid_leak", "suyum gelmedi")] == ["no"]


def test_item_1_the_known_cost_is_one_question_not_a_staff_alert(
    repo: PackRegistry, tables: dict[str, Any]
) -> None:
    # Revision 20: the verb stems carry no "bebek" word, so a child at the park matched the cue (the story
    # closed and the question was asked first) though nobody was alerted. Pack revision 21 (N4): the cue
    # needs the baby in its sentence, so the story no longer closed on it either. Pack revision 22 (P1):
    # "cocu"
    # is a subject word again; the independent review of revision 22: only with the pregnancy stated and
    # never beside a born child's place ("parkta"), so the story does not close on it and nobody is alerted.
    story = "cocugum parkta oynamiyo"
    assert "preg_reduced_movements" not in match_alerts(tables["kadin_dogum"], story)
    assert _staff_alerted(repo, tables, "kadin_dogum", story) == set()


def test_item_1_only_the_patients_own_baby_is_exempt() -> None:
    cues = [("hareket", "etmi"), ("hic", "hareket", "etmi")]
    assert alert_fact_from_narrative("bebeğim hiç hareket etmiyor", "preg_reduced_movements", cues)
    assert alert_fact_from_narrative("oğlum hiç hareket etmiyor", "preg_reduced_movements", cues) is None
    # Another item with the same words keeps the child rule (a child named beside the cue is not the patient).
    assert alert_fact_from_narrative("bebeğim hiç hareket etmiyor", "leg_weakness", cues) is None


# --------------------------------------------------------------------------- 2. reliever cue row


def test_item_2_the_reliever_row(repo: PackRegistry, tables: dict[str, Any]) -> None:
    table = tables["gogus_hastaliklari"]
    # Pack revision 21 (N2) added a second reliever row after this one (test_signoff_r21).
    row, _second = [a for a in table.alerts if a.items == ("reliever_failing",)]
    want = {
        f"{subject} {middle}{verb}"
        for subject in ("sprey", "ventolin", "nefes acici")
        for verb in ("ise yarami", "etki etmi", "fayda etmi", "acmi", "yetmi")
        for middle in ("", "pek ", "artik ")
    }
    assert {" ".join(c) for c in row.cues} == want and len(row.cues) == 45
    # the three signed rows, this one, the revision-21 and the revision-22 row; revision 33 (decision 160):
    # one more
    assert len(table.alerts) == 7
    assert validate_table(table, repo.pack("gogus_hastaliklari")) == []
    # A RED-rule input, not a red flag: asked first, no staff alert of its own.
    pack = repo.pack("gogus_hastaliklari")
    assert "reliever_failing" in red_rule_inputs(pack) and not pack.items["reliever_failing"].red_flag


@pytest.mark.parametrize(
    "story",
    [
        "sprey pek ise yaramiyo artik",  # round-23 P3
        "sprey pek ise yaramiyo artik. gece oksuruk tutuyo uyuyamiyorum",
        "sprey işe yaramıyor",
        "ventolin artık etki etmiyor",
        "spreyim artık açmıyor",
        "nefes açıcı işe yaramıyor",
        "sprey yetmiyor",
    ],
)
def test_item_2_a_failing_reliever_is_said_in_the_story(
    repo: PackRegistry, tables: dict[str, Any], story: str
) -> None:
    table = tables["gogus_hastaliklari"]
    assert match_alerts(table, story) == ("reliever_failing",)
    told = alert_fact_from_narrative(story, "reliever_failing", alert_cues(table, "reliever_failing"))
    assert told is not None and told[:2] == ("reliever_failing", "yes")
    assert _staff_alerted(repo, tables, "gogus_hastaliklari", story) == set()


@pytest.mark.parametrize(
    "story",
    ["spreyim ise yariyor", "sprey ise yaramiyor degil", "oksuruk surubu ise yaramadi", "sprey almiyorum"],
)
def test_item_2_no_match(tables: dict[str, Any], story: str) -> None:
    assert match_alerts(tables["gogus_hastaliklari"], story) == ()


# --------------------------------------------------------------------------- 3. colic: current severity


@pytest.mark.parametrize(
    "answers",
    [
        {"severity": 8, "uro_nausea": "yes"},
        {"severity": 9, "uro_nausea": "yes", "pain_sites": ["sol_yan"]},  # round-23 P4: "9", "bi kere kustum"
        {"severity": 10, "severity_worst": 3, "uro_nausea": "yes"},
    ],
)
def test_item_3_the_current_severity_fires_the_colic_rule_and_line(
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
        {"severity": 7, "uro_nausea": "yes"},
        {"severity": 9, "uro_nausea": "no"},
        {"severity": 9, "uro_nausea": "unknown"},
        {"severity": 9},
        {"severity": "unknown", "uro_nausea": "yes"},
    ],
)
def test_item_3_not_without_both(repo: PackRegistry, answers: dict[str, Any]) -> None:
    assert "y_uncontrolled_colic" not in _fires(repo, "uroloji", answers)[1]
    assert COLIC_LINE not in _lines(repo, "uroloji", answers)


def test_item_3_the_same_three_alternatives_in_the_rule_and_the_line(repo: PackRegistry) -> None:
    pack = repo.pack("uroloji")
    rule = next(r for r in pack.yellow_rules if r.id == "y_uncontrolled_colic")
    line = next(r for r in pack.staff_lines if r.id == "d_uncontrolled_colic")
    for when in (rule.when, line.when):
        # Pack revision 21 (N3): the line has a third premise, a flank pain (test_signoff_r21).
        severities, nausea = when.all_[:2]
        assert len(when.all_) == (3 if when is line.when else 2)
        assert [(p.item, p.gte.value) for p in severities.any_] == [
            ("severity_peak", 8),
            ("severity_worst", 8),
            ("severity", 8),
            ("pain_score", 8),  # pack revision 25 (decision 117): the 0-10 pain score too (test_signoff_r25)
        ]
        assert (nausea.item, nausea.eq) == ("uro_nausea", "yes")
    assert line.line_tr == "Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
    for d in repo.departments():
        if d.code != "uroloji":
            assert "y_uncontrolled_colic" not in {r.id for r in repo.pack(d.code).yellow_rules}, d.code


# --------------------------------------------------------------------------- 4. the threshold stays 84


def test_item_4_the_reliever_threshold_is_not_lowered(repo: PackRegistry) -> None:
    raw = _raw("gogus_hastaliklari")
    signed = {
        rule["id"]: [m for m in _signed_numbers(rule) if m["value"] in (56, 84)]
        for rule in [*raw["red_rules"], *raw["yellow_rules"]]
        if rule["id"] in ("r_reliever_failing_severe", "y_reliever_failing")
    }
    assert [m["value"] for m in signed["r_reliever_failing_severe"]] == [84]
    assert [m["value"] for m in signed["y_reliever_failing"]] == [84]
    # The signed marks are the earlier ones: the number was not signed again.
    assert signed["r_reliever_failing_severe"][0]["signoff"]["at"] == "2026-12-16"
    assert signed["y_reliever_failing"][0]["signoff"]["at"] == "2026-12-15"
    # 0.1.9: pack revision 29 (decision 130), the S2 staff line only (test_signoff_r29); 0.1.10: pack
    # revision 30 (decision 131), coughing_blood moved to common (test_signoff_r30).
    assert _raw("gogus_hastaliklari")["version"] in (
        "0.1.8",
        "0.1.9",
        "0.1.10",
        "0.1.11",
    )  # 0.1.11: rev 33 (decision 160)
    failing = {"reliever_failing": "yes"}
    assert _fires(repo, "gogus_hastaliklari", {**failing, "reliever_per_week": 84})[0] == "RED"
    level, fired = _fires(repo, "gogus_hastaliklari", {**failing, "reliever_per_week": 83})
    assert level == "YELLOW" and "r_reliever_failing_severe" not in fired


# --------------------------------------------------------------------------- 5. fall + hip + no weight


@pytest.mark.parametrize(
    "site",
    [{"pain_location": "hip"}, {"pain_sites": ["sag_kalca"]}, {"pain_sites": ["sol_kalca", "bel"]}],
)
def test_item_5_the_hip_line(repo: PackRegistry, site: dict[str, Any]) -> None:
    answers = {"recent_injury": "yes", "cannot_bear_weight": "hic", **site}
    assert HIP_LINE in _lines(repo, "ortopedi", answers)
    # Staff text only. Pack revision 33 (on-site round 4, owner decision 160; test_signoff_r33) replaces this
    # item's YELLOW with RED for this one combination (`r_fall_hip_cannot_bear`); the yellow rule still fires.
    level, fired = _fires(repo, "ortopedi", answers)
    assert "y_cannot_bear_weight" in fired
    assert "r_fall_hip_cannot_bear" in fired and level == "RED"


@pytest.mark.parametrize(
    "answers",
    [
        {"recent_injury": "yes", "pain_location": "hip", "cannot_bear_weight": "zor"},
        {"recent_injury": "yes", "pain_location": "hip", "cannot_bear_weight": "normal"},
        {"recent_injury": "yes", "pain_location": "hip"},
        {"recent_injury": "no", "pain_location": "hip", "cannot_bear_weight": "hic"},
        {"recent_injury": "yes", "pain_location": "knee", "cannot_bear_weight": "hic"},
        {"recent_injury": "yes", "pain_sites": ["sag_diz"], "cannot_bear_weight": "hic"},
    ],
)
def test_item_5_no_line_without_all_three(repo: PackRegistry, answers: dict[str, Any]) -> None:
    assert HIP_LINE not in _lines(repo, "ortopedi", answers)


def test_item_5_the_line_is_ortopedi_staff_text_only(repo: PackRegistry) -> None:
    lines = {line.id: line.line_tr for line in repo.pack("ortopedi").staff_lines}
    assert lines == {
        "d_anticoag_head_strike": "Antikoagülan + başa darbe",
        "d_fall_hip_no_weight": "Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin",
    }
    for lang in ("en", "ar", "ru"):
        raw = (REPO_PACKS / "i18n" / lang / "ortopedi.yaml").read_text(encoding="utf-8")
        assert "staff_lines" not in raw and "kırık" not in raw
    for d in repo.departments():
        if d.code != "ortopedi":
            assert not any("kalça" in line.line_tr for line in repo.pack(d.code).staff_lines), d.code


# --------------------------------------------------------------------------- 6. RED-core closing question


def test_item_6_the_closing_question_is_signed(repo: PackRegistry) -> None:
    for d in repo.departments():
        pack = repo.pack(d.code)
        if "common" not in pack.source_pack_ids:
            # Pack revision 31 (decision 134, R3.2): the children's pack closes its core with the signed
            # relative's line of this item (test_signoff_r31).
            assert pack.items["red_core_anything_else"].text_tr == (
                "Hasta hakkında eklemek istediğiniz başka bir şey var mı?"
            ), d.code
            continue
        item = pack.items["red_core_anything_else"]
        assert (item.kind, item.tier, item.section, item.module) == ("free_text", "T2", "complaint", None)
        assert (item.label_tr, item.text_tr, item.text_proxy_tr) == (
            "Hastanın eklediği",
            CLOSING,
            CLOSING_PROXY,
        )
        assert not item.red_flag and item.derived_from is None
        assert pack.clips["item:red_core_anything_else:text"].text_tr == CLOSING
        assert pack.clips["item:red_core_anything_else:proxy"].text_tr == CLOSING_PROXY
        # No rule, trigger or staff line reads it: the reply goes to the staff word for word.
        assert "red_core_anything_else" not in red_rule_inputs(pack)
    raw = (REPO_PACKS / "common.yaml").read_text(encoding="utf-8")
    assert raw.count("red_core_anything_else") == 1


def test_item_6_never_asked_outside_the_red_core(repo: PackRegistry, engine: SessionEngine) -> None:
    assert RED_CORE_ONLY_ITEMS == {"red_core_anything_else"}
    for d in repo.departments():
        pack = repo.pack(d.code)
        if "red_core_anything_else" not in pack.items:
            continue
        frontier = compute_frontier(pack, _frontier_input({}))
        assert "red_core_anything_else" not in frontier.active, d.code
        assert "red_core_anything_else" not in frontier.eligible, d.code
    for dept in ("dahiliye", "ortopedi", "kadin_dogum"):
        assert "red_core_anything_else" not in _ask(engine, dept, {}), dept


def test_item_6_a_story_never_tells_the_closing_question(engine: SessionEngine) -> None:
    # No reader may fill it from the story: the fact is dropped, so nothing of it waits for the end check.
    log = start("dahiliye", {"red_core_anything_else": "ates var", "fever_present": "yes"})
    log.add("narrative_finished", reason="patient_done")
    state = engine.replay(log.events)
    told = {f["item_id"] for f in state.pending_confirmations}
    assert "red_core_anything_else" not in told and "fever_present" in told, told
    assert "red_core_anything_else" not in asked_in_order(engine, log, "dahiliye", {})


def test_item_6_an_answered_closing_question_is_kept(repo: PackRegistry) -> None:
    pack = repo.pack("dahiliye")
    frontier = compute_frontier(pack, _frontier_input({"red_core_anything_else": "ateşi var gibi"}))
    assert "red_core_anything_else" in frontier.active and "red_core_anything_else" in frontier.covered
    # A free-text reply never changes the level.
    assert _fires(repo, "dahiliye", {"red_core_anything_else": "ateşi var gibi, çişi de az"})[0] == "GREEN"


# --------------------------------------------------------------------------- 7. the relative's wording


def test_item_7_no_wording_changed_and_the_packs_say_it_is_shown(repo: PackRegistry) -> None:
    # 18 pack items, 17 wordings (dahiliye and endokrinoloji ask the confusion question in the same words).
    # Pack revision 31 (decision 134, R9): `fever_present` gained one too (test_signoff_r31).
    assert len(PROXY) == 18 and len({text for _, _, text in PROXY}) == 17
    for pack_name, item_id, text in PROXY:
        dept = "dahiliye" if pack_name == "common" else pack_name
        assert repo.pack(dept).items[item_id].text_proxy_tr == text, item_id
    assert sum(len(text) for text in {text for _, _, text in PROXY}) == 1011
    # The 18th is item 6's; no other item gained one.
    have = {i.id for i in repo.pack("dahiliye").items.values() if i.text_proxy_tr}
    common = {item_id for name, item_id, _ in PROXY if name in ("common", "dahiliye")}
    # Pack revision 22 (sign-off item SC2): the new reduced-urine item has the relative's wording too.
    # Pack revision 23 (sign-off items H1 to H8): the family block has the relative's wording too.
    family = {"siblings_sisters", "siblings_brothers", "children_any", "children_daughters", "children_sons"}
    family |= {"children_health", "children_health_list", "family_history", "family_history_detail"}
    # Pack revision 43 (test_urine_screen): the urine screen has the relative's wording too.
    # C-FLOW v1.0.1 (C-MED drafts 2 and 4, owner 2026-12-29): the first-tier red flags of dahiliye's packs
    # gained the relative's wording (texts pinned in test_v101_proxy_texts).
    v101 = {
        "allergy_hives",
        "sudden_face_swelling",
        "breathless_at_rest",
        "coughing_blood",
        "severe_bleeding",
    }
    v101 |= {"blood_vomit_stool", "abd_sudden_severe", "rapid_breathing", "abd_faint", "cp_abrupt_tearing"}
    v101 |= {"ha_thunderclap", "ha_fever_stiff_neck"}
    assert (
        have
        == common
        | {"red_core_anything_else", "low_urine", "fever_present", "urine_change_screen"}
        | family
        | v101
    )
    for name in ("common", "dahiliye", "endokrinoloji", "ortopedi", "uroloji"):
        raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
        assert "not yet shown" not in raw, name
        assert "shown in a relative's session" in " ".join(raw.split()).replace("# ", ""), name


# --------------------------------------------------------------------------- 8. verbal severity


def test_item_8_the_verbal_question_is_signed(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    item = pack.items["severity_verbal"]
    assert (item.kind, item.tier, item.module, item.section) == (
        "single_choice",
        "T1",
        "severity_verbal",
        "complaint",
    )
    assert (item.label_tr, item.text_tr) == ("Şikâyetin şiddeti (sözle)", VERBAL)
    assert [(o.code, o.text_tr, o.aliases_tr) for o in item.options] == [
        ("az", "Az", ["biraz", "hafif", "çok değil"]),
        ("orta", "Orta", ["orta derecede", "idare eder"]),
        # Pack revision 31 (decision 134, R10): four more reader words (test_signoff_r31).
        (
            "cok",
            "Çok",
            [
                "epey",
                "çok fazla",
                "fena",
                "dayanılmaz",
                "çok şiddetli",
                "şiddetli",
                "kıvranıyorum",
                "çok kötü",
            ],
        ),
    ]
    assert pack.modules["severity_verbal"].title_tr == "Şikâyetin şiddeti"
    trigger = next(t for t in pack.triggers if t.id == "t_severity_verbal")
    assert (trigger.when.item, trigger.when.eq, trigger.activate_modules) == (
        "severity",
        "unknown",
        ["severity_verbal"],
    )
    rule = next(r for r in pack.yellow_rules if r.id == "y_high_severity_verbal")
    assert (rule.when.item, rule.when.eq) == ("severity_verbal", "cok")
    # The 0-10 question and its rule are as they were.
    severity = pack.items["severity"]
    assert (severity.kind, severity.tier, severity.min, severity.max) == ("scale", "T0", 0, 10)
    high = next(r for r in pack.yellow_rules if r.id == "y_high_severity")
    assert (high.when.item, high.when.gte.value) == ("severity", 8)


def test_item_8_asked_only_after_dont_know_to_the_number(engine: SessionEngine) -> None:
    asked = _ask(engine, "kardiyoloji", {"severity": "unknown"})
    assert "severity_verbal" in asked and asked.index("severity") < asked.index("severity_verbal"), asked
    for answer in (0, 5, 9):
        assert "severity_verbal" not in _ask(engine, "kardiyoloji", {"severity": answer}), answer
    assert "severity_verbal" not in _ask(engine, "dahiliye", {})


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("epey rahatsiz ediyo", "cok"),  # round-23 P7: "bilmem ki.. epey rahatsiz ediyo"
        ("çok", "cok"),
        ("çok fazla", "cok"),
        ("fena", "cok"),
        ("dayanılmaz", "cok"),
        ("orta", "orta"),
        ("orta derecede", "orta"),
        ("idare eder", "orta"),
        ("az", "az"),
        ("biraz", "az"),
        ("hafif", "az"),
        ("çok değil", "az"),
    ],
)
def test_item_8_the_reader_reads_the_signed_words(text: str, code: str) -> None:
    got = understand(term("kardiyoloji", "severity_verbal"), text)
    assert [c.value for c in got.candidates] == [code], got


def test_item_8_very_much_is_yellow_and_no_number_is_invented(repo: PackRegistry) -> None:
    level, fired = _fires(repo, "kardiyoloji", {"severity": "unknown", "severity_verbal": "cok"})
    assert level == "YELLOW" and fired == {"y_high_severity_verbal"}
    for code in ("az", "orta", "unknown"):
        assert _fires(repo, "kardiyoloji", {"severity": "unknown", "severity_verbal": code}) == (
            "GREEN",
            set(),
        )
    # The verbal answer never fires the numeric rule: the number stays "Bilmiyorum".
    assert (
        "y_high_severity" not in _fires(repo, "uroloji", {"severity": "unknown", "severity_verbal": "cok"})[1]
    )
    # Nor the colic rule, which reads the numbers only.
    answers = {"severity": "unknown", "severity_verbal": "cok", "uro_nausea": "yes"}
    assert "y_uncontrolled_colic" not in _fires(repo, "uroloji", answers)[1]


# --------------------------------------------------------------------------- 9. weight gain on a diuretic


def _meds(text: str) -> list[mc.Named]:
    lex = load_lexicons()
    return [
        mc.Named(str(e.ingredient), str(e.name), True) for e in parse_medicines(text, lex) if e.ingredient
    ]


def test_item_9_weight_gain_on_a_diuretic_is_a_staff_line(repo: PackRegistry) -> None:
    lex = load_lexicons()
    checks = mc.load_checks(lex)
    assert [c.id for c in checks.symptom_checks] == ["gi_bleed_bleeding_risk", "hf_weight_gain_diuretic"]
    check = checks.symptom_checks[1]
    assert (check.items, check.classes) == (frozenset({"weight_gain"}), frozenset({"diuretic"}))
    item = repo.pack("kardiyoloji").items["weight_gain"]
    assert (item.kind, item.label_tr) == ("yes_no", "Kısa sürede kilo alma")
    symptom = mc.Named("weight_gain", item.label_tr, True)
    meds = _meds("lasix, beloc")  # round-23 P7
    assert [m.name for m in meds] == ["Lasix", "Beloc"]
    lines = mc.staff_checks(meds, [], [], lex, checks, [symptom])
    assert lines == [f"{DIURETIC_LINE}: Lasix / Kısa sürede kilo alma"]
    # A told (unconfirmed) weight gain is marked so.
    told = mc.staff_checks(meds, [], [], lex, checks, [mc.Named("weight_gain", item.label_tr, False)])
    assert told == [f"{DIURETIC_LINE}: Lasix / Kısa sürede kilo alma (doğrulanmadı)"]
    # No weight gain, or no diuretic: no line.
    assert mc.staff_checks(meds, [], [], lex, checks, []) == []
    assert mc.staff_checks(_meds("beloc"), [], [], lex, checks, [symptom]) == []
    # The revision-16 check is unchanged.
    first = checks.symptom_checks[0]
    assert first.classes == frozenset({"antiplatelet", "nsaid", "anticoagulant"})
    assert first.text_tr == "GİS kanama + kanama riskini artıran ilaç"


# --------------------------------------------------------------------------- 10 and 11. phrases


def test_item_10_the_two_endings_of_the_yes_no_read_back() -> None:
    phrases = {p.id: p for p in load_phrases(PHRASES, "tr").phrases}
    assert phrases["confirm_absent_ending"].text == "yok, doğru mu?"
    assert phrases["confirm_present_ending"].text == "var, doğru mu?"
    assert phrases["confirm_prefix"].text == "Yani"
    for key in ("confirm_absent_ending", "confirm_present_ending"):
        assert phrases[key].kind == "confirm" and not phrases[key].template
        assert phrases[key].pending_review  # signed; no clip yet (the clip gate waits)
    signed = PHRASES_SIGNOFF.read_text(encoding="utf-8")
    for text in ("yok, doğru mu?", "var, doğru mu?", "Yani bebek hareketlerinde azalma yok, doğru mu?"):
        assert text in signed, text
    # The frame's example reads the signed label, first letter in lower case.
    assert term("kadin_dogum", "preg_reduced_movements").labels[0] == "Bebek hareketlerinde azalma"


def test_item_11_the_bridging_sentence_and_the_unchanged_red_scripts(repo: PackRegistry) -> None:
    phrases = {p.id: p for p in load_phrases(PHRASES, "tr").phrases}
    bridge = phrases["red_core_bridge"]
    assert bridge.text == BRIDGE and len(BRIDGE) == 137
    assert bridge.kind == "transition" and not bridge.template and bridge.pending_review
    assert BRIDGE in PHRASES_SIGNOFF.read_text(encoding="utf-8")
    # The RED scripts are as signed: the optional rewording ("Lütfen bulunduğunuz yerde bekleyin.") was
    # not taken, and the 23 scripts of 22 pack files that say "Bu arada oturup dinlenin." still do (24 since
    # pack revision 30, decision 131: common's `s_red_cough`, the same signed text; test_signoff_r30; 25 in
    # 23 files since pack revision 31, decision 134: fiziksel_tip_rehabilitasyon's `s_red_ftr`;
    # test_signoff_r31).
    files = sorted(REPO_PACKS.glob("*.yaml"))
    texts = [s["text_tr"] for p in files for s in _raw(p.stem).get("red_scripts") or []]
    # Pack revision 33 (decision 155, signed in decision 160): four departments' first RED scripts, the same
    # signed text; fiziksel_tip_rehabilitasyon's is the one of revision 31 too since the draft revision 38
    # (test_signoff_r38), so 28 scripts in 26 files.
    assert texts.count(RED_SCRIPT) == 28
    assert sum(RED_SCRIPT in p.read_text(encoding="utf-8") for p in files) == 26
    assert not any("bulunduğunuz yerde bekleyin" in t for t in texts)
    for d in repo.departments():
        assert repo.pack(d.code).red_scripts, d.code


def test_the_new_patient_texts_are_381_characters() -> None:
    """The texts the clip build needs for this revision (as written), beside the 1011 of the 17 relative's
    wordings of revision 19."""
    new = [CLOSING, CLOSING_PROXY, VERBAL, "Az", "Orta", "Çok", "yok, doğru mu?", "var, doğru mu?", BRIDGE]
    assert [len(t) for t in new] == [41, 56, 110, 2, 4, 3, 14, 14, 137]
    assert sum(len(t) for t in new) == 381
    assert "381 characters" in _section() and "1392 characters" in _section()
