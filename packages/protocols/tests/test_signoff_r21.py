"""Pack revision 21 (2026-12-19): the new sign-off items the review of revision 20 proposed (N1 to N4 of
docs/review/clinical-signoff-r20-2026-12-19.md) and the seventh RED-core question, approved by the clinical
owner in the clinician role on 2026-12-19. Signed by roles only (the clinician and Vivax Teknoloji). One test
(or more) per item; the record is docs/review/clinical-signoff-r21-2026-12-19.md and content/packs/SIGNOFF.md.

* N1: ten more fluid-leak cues on the obstetric table ("sularım geldi", "kesem patladı", ...);
* N2: a second reliever cue row (other names of the inhaler, "hiç", the past, other verbs) and, on both
  reliever rows, the sprays that are no inhaler ("burun spreyi"), which cancel a cue said with them;
* N3: the colic staff line also needs a flank pain. The YELLOW rule is NOT changed: the flank premise would
  take a patient from YELLOW to GREEN (pinned below), which the proposal said it would not;
* N4: the fetal-movement cues need the baby in the sentence, and the four verb cues never match a
  first-person verb ("yerimden kıpırdamıyorum");
* the closing question of the RED core is always asked last and may be a seventh question.

The sentences are realistic patient sentences, with Turkish letters, typed in ASCII and in spoken forms."""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from test_r9_reader import REG, term
from test_signoff_r20 import MOVEMENT_CUES
from test_signoff_r20_wiring import CORE_VALUES, FULL, _core, _red, _started

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.decision_model import (
    DecisionError,
    alert_cues,
    alert_rows,
    load_tables,
    mask_alert_deny,
    match_alerts,
    parse_table,
    table_terms,
    validate_table,
)
from onvizit_protocols.frontier import red_rule_inputs
from onvizit_protocols.narrative_fill import alert_fact_from_narrative, story_symptom_fact
from onvizit_protocols.normalise_tr import stem_said
from onvizit_protocols.red_core import RED_CORE_CLOSING_ITEM, RED_CORE_MAX_QUESTIONS, red_core_plan
from onvizit_protocols.staff_lines import staff_lines_tr
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
DECISION = REPO_PACKS.parent / "decision"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r21-2026-12-19.md"
SECTION = "## Packs, decision tables and staff text — revision 21"
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-19"}
TABLE_VERSIONS = {"gogus_hastaliklari": "0.1.3", "kadin_dogum": "0.1.4"}
TABLES = load_tables(DECISION)
OBS = TABLES["kadin_dogum"]
CHEST = TABLES["gogus_hastaliklari"]
ENGINE = SessionEngine(REG)
N = "needs_check"
MOVE, FLUID, RELIEVER = "preg_reduced_movements", "preg_fluid_leak", "reliever_failing"
COLIC_LINE = "Doktor dikkatine: Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"

FLUID_SIGNED = ["suyum geldi", "suyum akti", "suyum geliyo", "suyum akiyo"]
FLUID_NEW = [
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
VERBS = ["ise yarami", "etki etmi", "fayda etmi", "acmi", "yetmi"]
SIGNED_SUBJECTS = ["sprey", "ventolin", "nefes acici"]
NEW_SUBJECTS = ["fisfis", "pompa", "inhaler", "salbutamol"]
RELIEVER_ROW_1 = [f"{s} {m}{v}" for s in SIGNED_SUBJECTS for v in VERBS for m in ("", "pek ", "artik ")]
RELIEVER_ROW_2 = [
    *(f"{s} {m}{v}" for s in NEW_SUBJECTS for v in VERBS for m in ("", "pek ", "artik ")),
    *(f"{s} hic {v}" for s in [*SIGNED_SUBJECTS, *NEW_SUBJECTS] for v in VERBS),
    "sprey ise yaramadi",
    "ventolin ise yaramadi",
    "sprey rahatlatmi",
    "ventolin rahatlatmi",
    "spreyin etkisi azaldi",
    "ventolinin etkisi azaldi",
    "spreyin faydasi olmu",
    "ventolinin faydasi olmu",
    "sprey fayda vermi",
    "ventolin fayda vermi",
    "spreyden fayda gormu",
    "ventolinden fayda gormu",
    "sprey etkisiz",
    "ventolin etkisiz",
]
NOT_INHALERS = ["burun spreyi", "bogaz spreyi", "sinek spreyi", "sac spreyi"]
FIRST_PERSON_GUARDED = MOVEMENT_CUES[:8]  # the four verbs, each with and without "hic"
FLANK = [
    {"item": "pain_sites", "contains": "bel"},
    {"item": "pain_sites", "contains": "sag_yan"},
    {"item": "pain_sites", "contains": "sol_yan"},
    {"item": "abd_location", "contains": "yan_bel"},
]


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _section() -> str:
    text = SIGNOFF.read_text(encoding="utf-8")
    rest = text[text.index(SECTION) + 3 :]
    return " ".join(rest[: rest.index("\n## ")].split())


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _row(table: Any, first_cue: str) -> Any:
    return next(a for a in table.alerts if " ".join(a.cues[0]) == first_cue)


def _phrases(cues: Any) -> list[str]:
    return [" ".join(c) for c in cues]


def _told(table: Any, story: str, item_id: str) -> bool:
    """The story tells ``item_id`` in the words of a signed alert row, as the booth reads it."""
    rows = alert_rows(table, item_id)
    return (
        item_id in match_alerts(table, story)
        and alert_fact_from_narrative(story, item_id, alert_cues(table, item_id), rows=rows) is not None
    )


def _staff_alerted(dept: str, story: str) -> set[str]:
    """The red flags the booth's story pre-alert names (the cloud flow's staff alert; on-prem, the red
    value): told by a signed alert row, a red flag of the pack, read by a RED rule."""
    pack, table = REG.pack(dept), TABLES[dept]
    reads = red_rule_inputs(pack)
    return {
        i
        for i in match_alerts(table, story)
        if pack.items[i].red_flag and i in reads and _told(table, story, i)
    }


def _reply(dept: str, item_id: str, text: str) -> list[tuple[object, str]]:
    item = table_terms(TABLES[dept], term(dept, item_id))
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def _lines(dept: str, answers: dict[str, Any]) -> list[str]:
    return staff_lines_tr(REG.pack(dept), {k: {"value": v} for k, v in answers.items()})


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_21_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    # 22: the later list
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (21, 22, 23, 24, 25, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )
    row = next(line for line in text.splitlines() if line.startswith("| 21 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician and Vivax Teknoloji,"
        " roles only) |"
    )
    section = _section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)
    assert owner is not None
    review = " ".join(REVIEW.read_text(encoding="utf-8").split())
    for where in (row, section, review):
        assert owner.group(1) not in where
        assert "N1" in where and "N4" in where
    assert "No person's name is recorded" in section
    # No pharmacist is claimed: no medicine lexicon or medicine check changed.
    assert "pharmacist" not in row and "no pharmacist row" in section
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []


def test_review_document_has_one_row_per_item_with_its_status() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = {m.group(1): m.group(0) for m in re.finditer(r"^\| (N\d|RC) \|.*$", doc, re.M)}
    assert list(rows) == ["N1", "N2", "N3", "N4", "RC"]
    for line in rows.values():
        assert re.search(r"\| (Built|Partly built)[^|]*\|$", line), line
    # N3 is honest about the half that is not built.
    assert rows["N3"].rstrip("|").rstrip().split("|")[-1].strip().startswith("Partly built")


def test_records_say_staff_alert_only_for_the_cloud_flow() -> None:
    """Decision 1: the on-prem product has only the red value; "staff alert" is the cloud flow's."""
    for text in (_section(), " ".join(REVIEW.read_text(encoding="utf-8").split())):
        for m in re.finditer(r"staff (?:pre-)?alert", text):
            assert "cloud flow" in text[max(0, m.start() - 160) : m.end() + 160], text[m.start() - 80 :][:200]


@pytest.mark.parametrize(("name", "version"), sorted(TABLE_VERSIONS.items()))
def test_changed_decision_tables_are_signed_in_revision_21(name: str, version: str) -> None:
    raw = (DECISION / f"{name}.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if data["signoff"]["revision"] == 33:  # signed again (owner decision 160; test_signoff_r33)
        assert data["signoff"]["at"] == "2026-12-23" and data["version"] > version, name
        return
    if data["signoff"]["revision"] == 22:  # signed again (test_signoff_r22)
        assert data["signoff"]["at"] == "2026-12-19" and data["version"] > version, name
        return
    assert data["version"] == version and data["status"] == "signed"
    assert data["signoff"] == {
        "role": "clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-19",
        "revision": 21,
    }
    assert hashlib.sha256(raw.encode("utf-8")).hexdigest() in _section(), name


def test_only_the_two_tables_of_the_approved_items_changed() -> None:
    for path in sorted(DECISION.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        want = 21 if path.stem in TABLE_VERSIONS else None
        if data["signoff"]["revision"] in (
            22,
            25,
            33,
            38,
            39,
        ):  # pack revisions 22, 25, 33, 38, 39 (test_signoff_r22, _r25, _r33, _r38, _r39)
            continue
        if want is None:
            assert data["signoff"]["revision"] < 21, path.stem
        else:
            assert data["signoff"]["revision"] == want, path.stem


def test_uroloji_carries_its_revision_21_version_and_translations(repo: PackRegistry) -> None:
    # Pack revisions 22 (item SC3), 25 (decision 117), 29 (decision 130), 31 (decision 134) and 33 (decision
    # 160)
    # changed uroloji again (test_signoff_r22, _r25, _r29, _r31, _r33); 0.1.14 is the draft revision 38
    # (test_signoff_r38).
    assert _raw("uroloji")["version"] in ("0.1.10", "0.1.11", "0.1.12", "0.1.13", "0.1.14")
    assert "Pack revision 21" in (REPO_PACKS / "uroloji.yaml").read_text(encoding="utf-8")
    section = _section()
    for lang in ("en", "ar", "ru"):
        path = REPO_PACKS / "i18n" / lang / "uroloji.yaml"
        raw = path.read_text(encoding="utf-8")
        assert re.search(r"pack revision 2[12] and signed off by Vivax Teknoloji", raw.splitlines()[0]), path
        doc = yaml.safe_load(raw)
        assert doc["draft"] is False and doc["signoff"] == ROLE, path
        assert f"`i18n/{lang}/uroloji.yaml`" in section, path
        status = repo.language_status(lang)
        assert status.complete and status.reviewed, status.problems


def test_no_other_pack_changed(repo: PackRegistry) -> None:
    """The common pack and every other department pack keep their revision-20 version and hash. Pack
    revision 22 changed common and ortopedi (test_signoff_r22), pack revision 23 common again
    (test_signoff_r23), pack revision 29 both (the S2 staff line, test_signoff_r29), pack revision 30 common
    (coughing_blood moved, test_signoff_r30), pack revision 31 common (decision 134, test_signoff_r31);
    the last hashes in the table are revision 38's (test_signoff_r38)."""
    # Pack revision 33 (decision 160) changed both again (test_signoff_r33), revision 38 (decision 201)
    # common, revision 41 (owner decision 214; test_signoff_r41) common.
    assert _raw("common")["version"] == "0.1.19" and _raw("ortopedi")["version"] == "0.1.13"
    text = SIGNOFF.read_text(encoding="utf-8")
    r20 = text[text.index("## Packs, lexicons, decision tables, staff text and UI phrases — revision 20") :]
    before = text[: text.index("## Pending re-signoff")]
    last = {}
    for name, sha in re.findall(r"^\| `(\w+)` \| `([0-9a-f]{64})` \|$", before, re.M):
        last[name] = sha
    assert r20  # the revision-20 section is still there, as written
    for d in repo.departments():
        digest = repo.pack_hash(d.code)
        assert last[d.code] == digest, d.code


# --------------------------------------------------------------------------- N1: fluid-leak cues


def test_n1_the_fluid_row_has_the_ten_new_cues() -> None:
    row = _row(OBS, "suyum geldi")
    # Pack revision 22 (P2, P3): 30 more cues after these and the guard `not_after` (test_signoff_r22).
    assert _phrases(row.cues)[:14] == [*FLUID_SIGNED, *FLUID_NEW]
    assert row.items == ("pregnancy", FLUID) and row.reader
    assert not row.deny and not row.story_subject and not row.third_person
    assert validate_table(OBS, REG.pack("kadin_dogum")) == []
    assert len(OBS.alerts) == 5


@pytest.mark.parametrize(
    "story",
    [
        # The review's eight sentences.
        "sularım geldi",
        "suyum boşaldı",
        "suyum patladı",
        "kesem patladı",
        "hamileyim alttan su geliyor",
        "suyum gelmeye başladı",
        "suyum hala geliyor",
        "suyum çok geldi",
        # ASCII and spoken forms.
        "36 haftalik hamileyim sularim geliyo",
        "sabah kalktim suyum bosaldi birden",
        "kesem patladi galiba her yer islandi",
        "hamileyim alttan su geliyo durmadan",
        "gece alttan su geldi bi anda",
        "suyum gelmeye basladi sancim da var",
        "suyum hala geliyo",
        "suyum cok geldi yatak islandi",
        # Signed in revision 20, still read.
        "suyum geldi",
        "suyum akiyo galiba",
    ],
)
def test_n1_waters_broken_alerts_under_the_fluid_red_flag(story: str) -> None:
    assert set(match_alerts(OBS, story)) == {"pregnancy", FLUID}, story
    assert _staff_alerted("kadin_dogum", story) == {FLUID}, story


@pytest.mark.parametrize(
    "story",
    [
        "suyum gelmedi",
        "su içtim",
        "sularım gelmedi daha",
        "suyum patlamadı",
        "kesem patlamadi",
        "alttan su gelmiyor",
        "cok su iciyorum",
        "hamileyim, kontrol icin geldim",
    ],
)
def test_n1_no_leak_alerts_nobody(story: str) -> None:
    assert match_alerts(OBS, story) == (), story
    assert _staff_alerted("kadin_dogum", story) == set()


@pytest.mark.parametrize("story", ["sularım geldi mi bilmiyorum", "suyum geldi mi acaba", "kesem patladi mi"])
def test_n1_a_doubted_leak_is_no_told_red_flag(story: str) -> None:
    """The cue's words are there, so the story may close and the question is asked first; the told fact
    needs a clause that affirms it."""
    assert _staff_alerted("kadin_dogum", story) == set(), story


@pytest.mark.parametrize("story", ["suyum gelmeye başlamadı", "alttan su geldi sandım ama gelmemiş"])
def test_n1_known_limit_a_leak_denied_by_a_later_verb_still_alerts(story: str) -> None:
    """A limit named in the record, on the safe side: the cue is read before the verb or clause that takes
    it back, so the flag is told and its question is asked first (the patient then answers it)."""
    assert _staff_alerted("kadin_dogum", story) == {FLUID}, story


@pytest.mark.parametrize(
    "text",
    ["sularım geldi", "evet kesem patladı", "suyum boşaldı sabah", "alttan su geliyo", "evet suyum patladi"],
)
def test_n1_the_reply_reader_reads_the_new_cues_as_a_checked_yes(text: str) -> None:
    assert _reply("kadin_dogum", FLUID, text) == [("yes", N)], text


@pytest.mark.parametrize("text", ["hayır", "yok suyum gelmedi", "yok gelmedi"])
def test_n1_a_plain_denial_is_still_a_no(text: str) -> None:
    assert [v for v, _ in _reply("kadin_dogum", FLUID, text)] == ["no"], text


def test_n1_the_reader_cues_of_the_fluid_flag_are_the_row() -> None:
    # Pack revision 22 (P2): the new cues are read too, after these.
    assert _phrases(alert_cues(OBS, FLUID, reader=True))[:14] == [*FLUID_SIGNED, *FLUID_NEW]


# --------------------------------------------------------------------------- N2: reliever rows


def test_n2_the_second_reliever_row_is_the_proposed_109_cues() -> None:
    first, second = _row(CHEST, "sprey ise yarami"), _row(CHEST, "fisfis ise yarami")
    assert sorted(_phrases(first.cues)) == sorted(RELIEVER_ROW_1) and len(first.cues) == 45
    # Pack revision 22 (P5, P4): 20 more cues after these; 11 more deny phrases after these
    # (test_signoff_r22).
    assert _phrases(second.cues)[:109] == RELIEVER_ROW_2 and len(second.cues) == 60 + 35 + 14 + 20
    assert first.items == second.items == (RELIEVER,)
    assert _phrases(first.deny)[:4] == _phrases(second.deny)[:4] == NOT_INHALERS
    assert validate_table(CHEST, REG.pack("gogus_hastaliklari")) == []
    # A RED-rule input, not a red flag: the rows close the story and ask first; no staff alert (cloud flow).
    pack = REG.pack("gogus_hastaliklari")
    assert not pack.items[RELIEVER].red_flag and RELIEVER in red_rule_inputs(pack)
    assert (
        len(CHEST.alerts) == 7
    )  # pack revision 22 (SC4) row, and revision 33 (decision 160): sudden breathlessness


@pytest.mark.parametrize(
    "story",
    [
        # The review's sentences.
        "sprey rahatlatmıyor",
        "spreyin etkisi azaldı",
        "ventolinin faydası olmuyor",
        "sprey fayda vermiyor",
        "spreyden fayda görmüyorum",
        "ventolin etkisiz kalıyor",
        "sprey hiç işe yaramıyor",
        "sprey işe yaramadı",
        # Other names of the inhaler, ASCII and spoken forms.
        "astimim var fisfis ise yaramiyo artik",
        "fısfıs pek etki etmiyor",
        "pompa hic acmiyo nefesimi",
        "pompa artık yetmiyor",
        "inhaler fayda etmiyo",
        "salbutamol hiç etki etmiyor",
        "nefes açıcı hiç işe yaramıyor",
        "ventolin hic yetmiyo iki gundur",
        "dun gece ventolin ise yaramadi",
        "ventolin rahatlatmiyo beni",
        "ventolinin etkisi azaldi son gunlerde",
        "spreyin faydasi olmuyo",
        "ventolin fayda vermiyo",
        "ventolinden fayda gormuyom",
        "sprey etkisiz artik",
        # Signed in revision 20, still read.
        "sprey pek ise yaramiyo artik",
    ],
)
def test_n2_a_reliever_that_no_longer_helps_closes_the_story(story: str) -> None:
    assert match_alerts(CHEST, story) == (RELIEVER,), story


@pytest.mark.parametrize(
    "story",
    [
        "spreyim ise yariyor",
        "sprey işe yaramıştı",
        "spreyin faydası olmuştu",  # the affirmative "-muş" past is no "olmuyor"
        "spreyden fayda görmüştüm",
        "ventolinden fayda gormustum gecen sene",
        "sprey rahatlatıyor",
        "ventolin iyi geliyor",
        "pompa işe yarıyor",
        "spreyin etkisi azalmadı",
    ],
)
def test_n2_a_reliever_that_helps_closes_no_story(story: str) -> None:
    assert match_alerts(CHEST, story) == (), story


@pytest.mark.parametrize(
    "story",
    [
        # The review's four sentences: sprays that are no inhaler.
        "burun spreyi işe yaramıyor",
        "boğaz spreyi etki etmiyor",
        "sinek spreyi işe yaramıyor",
        "saç spreyi yetmiyor",
        # ASCII, spoken forms and the cues of the second row.
        "burun spreyi ise yaramiyo artik",
        "bogaz spreyi hic etki etmiyo",
        "burun spreyi rahatlatmıyor",
        "burun spreyinin etkisi azaldı",
        "burun spreyinden fayda görmüyorum",
        "boğaz spreyi etkisiz",
    ],
)
def test_n2_a_spray_that_is_no_inhaler_cancels_the_cue(story: str) -> None:
    assert match_alerts(CHEST, story) == (), story


@pytest.mark.parametrize(
    "story",
    [
        "burun spreyi işe yaramıyor ama ventolin yetmiyor artık",
        "burun spreyi kullanıyorum. sprey işe yaramıyor",
        "bogaz spreyi aldim, ventolin hic ise yaramiyo",
    ],
)
def test_n2_the_deny_cancels_only_its_own_words(story: str) -> None:
    """An inhaler that fails, said beside another spray: the reliever is still told (never a lost yes)."""
    assert match_alerts(CHEST, story) == (RELIEVER,), story


def test_n2_the_deny_words_are_masked_at_the_same_length() -> None:
    text = "Burun spreyi işe yaramıyor, boğaz spreyi de."
    masked = mask_alert_deny(CHEST, text)
    assert len(masked) == len(text) and "spreyi" not in masked and "işe yaramıyor" in masked
    assert mask_alert_deny(CHEST, "ventolin yetmiyor") == "ventolin yetmiyor"
    assert mask_alert_deny(OBS, text) == text  # a table with no deny words


def test_n2_the_stem_guard_reads_the_mus_past() -> None:
    """The cues "faydasi olmu" and "fayda gormu" are signed for "olmuyor" and "görmüyorum"."""
    for word in ("olmuyor", "olmuyo", "olmuyordu"):
        assert stem_said(word, "olmu"), word
    for word in ("olmus", "olmustu", "olmuslar"):
        assert not stem_said(word, "olmu"), word
    for word in ("gormuyorum", "gormuyom"):
        assert stem_said(word, "gormu"), word
    for word in ("gormustum", "gormus"):
        assert not stem_said(word, "gormu"), word


def test_n2_a_deny_list_needs_cue_words() -> None:
    raw = yaml.safe_load((DECISION / "gogus_hastaliklari.yaml").read_text(encoding="utf-8"))
    bad = [{"cues": ["sprey yetmi"], "items": [RELIEVER], "deny": [""]}]
    with pytest.raises(DecisionError):
        parse_table({**raw, "alerts": bad})


def test_n2_no_red_flag_row_takes_a_deny_list() -> None:
    """The deny list cancels a cue: it is accepted only on a row that names no red flag."""
    raw = yaml.safe_load((DECISION / "gogus_hastaliklari.yaml").read_text(encoding="utf-8"))
    rows = [{"cues": ["kan tukur"], "items": ["coughing_blood"], "deny": ["dis eti"]}]
    table = parse_table({**raw, "alerts": rows})
    errors = validate_table(table, REG.pack("gogus_hastaliklari"))
    assert any("deny" in e and "red flag" in e for e in errors), errors
    for table in TABLES.values():
        pack = REG.pack(table.department)
        for alert in table.alerts:
            if alert.deny:
                assert not any(pack.items[i].red_flag for i in alert.items), alert.items


# --------------------------------------------------------------------------- N3: the colic line


def test_n3_the_colic_line_needs_a_flank_pain() -> None:
    line = next(x for x in _raw("uroloji")["staff_lines"] if x["id"] == "d_uncontrolled_colic")
    assert line["line_tr"] == "Kontrolsüz kolik ağrısı: erken analjezi/antiemetik"
    severity, nausea, flank = line["when"]["all"]
    # Pack revision 25 (decision 117): the 0-10 pain score too (test_signoff_r25).
    assert [a["item"] for a in severity["any"]] == [
        "severity_peak",
        "severity_worst",
        "severity",
        "pain_score",
    ]
    assert nausea == {"item": "uro_nausea", "eq": "yes"}
    assert flank == {"any": FLANK}
    # The sites are those the signed fever rule reads.
    fever = next(r for r in _raw("uroloji")["yellow_rules"] if r["id"] == "y_uro_fever_flank")
    assert fever["when"]["all"][1]["any"][1:] == FLANK


@pytest.mark.parametrize(
    "site",
    [{"pain_sites": ["bel"]}, {"pain_sites": ["sag_yan"]}, {"pain_sites": ["sol_yan", "kasik_sol"]}]
    + [{"abd_location": ["yan_bel"]}],
)
@pytest.mark.parametrize("severity", [{"severity": 9}, {"severity_peak": 8}, {"severity_worst": 10}])
def test_n3_a_colic_with_flank_pain_keeps_its_line(site: dict[str, Any], severity: dict[str, Any]) -> None:
    assert _lines("uroloji", {**severity, **site, "uro_nausea": "yes"}) == [COLIC_LINE]


@pytest.mark.parametrize(
    "answers",
    [
        # The review's case: an acute testicular pain with vomiting.
        {"severity": 9, "uro_nausea": "yes", "sudden_testicular_pain": "yes"},
        {"severity": 9, "uro_nausea": "yes", "pain_sites": ["kasik_sag"]},
        {"severity_peak": 9, "uro_nausea": "yes", "pain_sites": ["karin"]},
        {"severity": 9, "uro_nausea": "yes"},
    ],
)
def test_n3_no_flank_pain_no_colic_line(answers: dict[str, Any]) -> None:
    assert COLIC_LINE not in _lines("uroloji", answers), answers


def test_n3_the_yellow_rule_is_not_narrowed() -> None:
    """The proposal read "the level is unaffected (YELLOW by ``y_high_severity`` already)". That holds only
    for the current severity: ``y_high_severity`` does not read the peak or the asked worst severity, so
    with the flank premise on the rule these patients would go from YELLOW to GREEN. The rule is kept as
    signed in revision 20 and the finding is in the record for the owner."""
    rule = next(r for r in _raw("uroloji")["yellow_rules"] if r["id"] == "y_uncontrolled_colic")
    assert len(rule["when"]["all"]) == 2  # severity (three alternatives) and nausea: no flank premise
    pack = REG.pack("uroloji")
    for answers in (
        {"severity": 5, "severity_peak": 9, "uro_nausea": "yes", "pain_sites": ["karin"]},
        {"severity": 5, "severity_worst": 9, "uro_nausea": "yes", "pain_sites": ["kasik_sol"]},
        {"severity": 5, "severity_peak": 9, "uro_nausea": "yes"},
    ):
        result = evaluate(pack, answers)
        assert result.level == "YELLOW" and result.rules_fired == ("y_uncontrolled_colic",), answers


def test_n3_no_rule_of_uroloji_was_removed_or_lowered(repo: PackRegistry) -> None:
    pack = repo.pack("uroloji")
    have = {r.id for r in [*pack.red_rules, *pack.yellow_rules]}
    assert {"y_uncontrolled_colic", "y_uro_fever_flank", "y_red_flag_unknown", "r_uro_confused"} <= have
    for answers in ({"severity_peak": 8, "uro_nausea": "yes"}, {"severity": 8, "uro_nausea": "yes"}):
        assert "y_uncontrolled_colic" in evaluate(pack, answers).rules_fired


# --------------------------------------------------------------------------- N4: the movement row


def test_n4_the_movement_row_needs_the_baby_and_no_first_person_verb() -> None:
    row = _row(OBS, "kipirdami")
    assert _phrases(row.cues) == MOVEMENT_CUES  # no cue text changed
    assert row.items == ("pregnancy", MOVE)
    # Pack revision 22 (P1, P7): more subject words (test_signoff_r22).
    assert row.story_subject == ("bebe", "bebis", "yavru", "ikiz", "cocu", "haftali", "torun")
    assert _phrases(row.third_person) == FIRST_PERSON_GUARDED
    assert validate_table(OBS, REG.pack("kadin_dogum")) == []


@pytest.mark.parametrize(
    "story",
    [
        "kasıklarım ağrıyor yerimden kıpırdamıyorum",  # the review's sentence
        "kasiklarim agriyo yerimden kipirdamiyom",
        "agridan hic hareket etmiyorum",
        "belim tutuldu yerimden oynamiyorum",
        "iki gundur yataktan kipirdamadim",
        "bacagim sisti tekme atmiyorum artik",
        # The cost revision 20 accepted: a movement that is not the baby's. Pack revision 22 (P1): "çocuk
        # parkta oynamıyo" closes the story again ("cocu" is a subject word; test_signoff_r22).
        "kocam hic hareket etmiyo evde",
        "sabahtan beri hic kipirdamiyo",
        # The baby is named, the verb is the patient's own.
        "bebek yuzunden yerimden kipirdamiyorum",
    ],
)
def test_n4_a_movement_that_is_not_the_babys_alerts_nobody(story: str) -> None:
    assert match_alerts(OBS, story) == (), story
    assert _staff_alerted("kadin_dogum", story) == set()
    assert not _told(OBS, story, MOVE)


@pytest.mark.parametrize(
    "story",
    [
        "sabahtan beri bebek kipirdamiyo",
        "hamileyim. sabahtan beri bebek kipirdamiyo",  # round-23 P8, as typed
        "bebek oynamiyo",
        "bebegim hic hareket etmiyor",
        "bebek tekme atmiyo",
        "bebek hareketleri azaldi",
        "bebeğim hiç hareket etmiyor",
        "bebeğimin hareketleri azaldı",
        # A first-person verb that is the flag itself: feeling the baby is not a guarded cue.
        "bebegimin hareketini hissetmiyorum",
        "bebeğimin hareketlerini hissetmiyom",
        # The baby anywhere in the sentence, the patient's own words beside it.
        "bebegim dunden beri hic oynamiyo, cok korkuyorum",
        "32 haftalik hamileyim bebek az hareket ediyo",
        "dunden beri bebek hic tekme atmiyo",
    ],
)
def test_n4_the_baby_not_moving_still_alerts(story: str) -> None:
    assert MOVE in match_alerts(OBS, story), story
    assert _staff_alerted("kadin_dogum", story) == {MOVE}, story


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim. sabahtan beri hic kipirdamiyo",
        "8 aylık hamileyim dünden beri hiç hareket etmiyor",
        "gebeyim, bugun hic tekme atmiyo",
        "bebeğim 32 haftalık. dünden beri hiç oynamıyo",
        "bebek buyuk dediler. iki gundur hic kipirdamiyo",
    ],
)
def test_n4_a_story_that_tells_the_pregnancy_or_the_baby_is_still_read_by_the_code_layer(story: str) -> None:
    """The signed cue no longer matches a sentence without the baby; the reader's own second layer (revision
    20, review of the build) still tells the flag where the story says the pregnancy or names the baby and
    the verb is not the patient's own, so no such story loses its alert."""
    assert MOVE not in match_alerts(OBS, story), story
    assert story_symptom_fact(story, MOVE) is not None, story


@pytest.mark.parametrize(
    "story",
    [
        "34 haftalığım. dünden beri hiç kıpırdamıyor",
        # Pack revision 22 (P1): "bebiş hiç kıpırdamıyo" and "ikizlerden biri hareket etmiyor" are told
        # again (test_signoff_r22).
        "sabahtan beri hic kipirdamiyo, kontrole geldim",
    ],
)
def test_n4_the_cost_no_baby_word_and_no_pregnancy_in_the_story(story: str) -> None:
    """Named in the record for the owner (a consequence of the build's subject stem, not an approved
    text): with neither a word that starts with "bebe", the pregnancy nor "karnımda" in the story, the
    movement cues no longer close the story (revision 20 closed it). The flag's question is still asked
    once the pregnancy is confirmed, and there the same words are a checked yes. Review of the build:
    "yavrum hiç hareket etmiyor karnımda" left this list ("karnımda" names the unborn baby: told again,
    ``test_signoff_r21_review``)."""
    assert match_alerts(OBS, story) == () and story_symptom_fact(story, MOVE) is None, story
    assert _reply("kadin_dogum", MOVE, story.split(". ")[-1].split(",")[0]) == [("yes", N)], story


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim. kasıklarım ağrıyor yerimden kıpırdamıyorum",
        "bebeğim iyi. ben yataktan kıpırdamıyorum",
        "bebeğim 3 aylık. belim ağrıyor hiç hareket etmiyorum",
    ],
)
def test_n4_the_code_layer_reads_no_first_person_either(story: str) -> None:
    assert match_alerts(OBS, story) == () and story_symptom_fact(story, MOVE) is None, story


@pytest.mark.parametrize(
    "text",
    [
        "azalmak ne hic kipirdamiyo diyorum",  # round-23 P8
        "hic kipirdamiyo",
        "evet hic oynamiyo",
        "hareket etmiyor",
        "tekme atmiyo artik",
        "yok, bebek az oynuyor bugün",
    ],
)
def test_n4_the_reply_reader_is_unchanged(text: str) -> None:
    """The question names the baby, so a reply needs no baby word: a checked yes, as in revision 20."""
    assert _reply("kadin_dogum", MOVE, text) == [("yes", N)], text
    assert _phrases(alert_cues(OBS, MOVE, reader=True)) == MOVEMENT_CUES


@pytest.mark.parametrize("text", ["yok kıpırdamıyorum", "hareket etmiyorum", "ben hic oynamiyorum"])
def test_n4_a_first_person_reply_is_never_a_confident_no(text: str) -> None:
    read = _reply("kadin_dogum", MOVE, text)
    assert ("no", "confident") not in read, read


@pytest.mark.parametrize(
    "text", ["azalmadı, normal oynuyor", "yok iyi hareket ediyor", "hayır", "yok kıpırdıyor"]
)
def test_n4_a_moving_baby_is_still_a_no(text: str) -> None:
    assert [v for v, _ in _reply("kadin_dogum", MOVE, text)] == ["no"], text


def test_n4_the_guards_must_be_cues_of_their_row() -> None:
    raw = yaml.safe_load((DECISION / "kadin_dogum.yaml").read_text(encoding="utf-8"))
    bad = [{"cues": ["kipirdami"], "items": ["pregnancy", MOVE], "third_person_cues": ["oynami"]}]
    with pytest.raises(DecisionError):
        parse_table({**raw, "alerts": bad})


def test_a_table_without_the_new_fields_reads_as_it_did() -> None:
    """The other signed tables carry none of the new row fields and match as before."""
    for name, table in TABLES.items():
        for alert in table.alerts:
            if name in TABLE_VERSIONS:
                continue
            assert not alert.deny and not alert.story_subject and not alert.third_person, name
    assert match_alerts(TABLES["dahiliye"], "kanama durmuyor. cok kotuyum") == ("severe_bleeding",)


# --------------------------------------------------------------------------- the seventh question


def _seven(**more: Any) -> Log:
    return _red(closing_item=RED_CORE_CLOSING_ITEM, closing_beyond_max=True, **more)


def test_rc_the_closing_question_is_a_seventh_question_when_the_slots_used_the_six() -> None:
    """Round-23 P1: age, sex, allergy, the medicine question, the medicine list, the long-term illness,
    then what the patient wants to add."""
    asked = _core(_seven(), FULL)
    slots = _core(_red(), FULL)
    assert len(slots) == RED_CORE_MAX_QUESTIONS == 6
    assert asked == [*slots, RED_CORE_CLOSING_ITEM], asked


def test_rc_the_clinical_slots_stay_at_most_six() -> None:
    for dept in ("dahiliye", "ortopedi", "kardiyoloji", "gastroenteroloji", "kadin_dogum"):
        for values in (FULL, {}):
            asked = _core(_seven(dept=dept), values)
            assert asked[-1] == RED_CORE_CLOSING_ITEM and asked.count(RED_CORE_CLOSING_ITEM) == 1, asked
            assert len(asked) - 1 <= RED_CORE_MAX_QUESTIONS, (dept, asked)
            assert asked[:-1] == _core(_red(dept=dept), values), dept  # the slots are as they were


def test_rc_always_asked_last_and_once() -> None:
    log = _seven()
    asked = _core(log, FULL)
    state = ENGINE.replay(log.events)
    assert state.screen == "red" and state.rejected_events == []
    assert state.answers[RED_CORE_CLOSING_ITEM]["value"] == CORE_VALUES[RED_CORE_CLOSING_ITEM]
    assert state.red_core["asked"] == asked and state.red_core["item_id"] is None
    assert state.red_core["closing_beyond_max"] is True and state.red_core["max_questions"] == 6


@pytest.mark.parametrize("reason", ["patient_stop", "staff_arrived", "time_limit"])
def test_rc_never_asked_once_the_core_ended_early(reason: str) -> None:
    log = _seven()
    for item in _core(_red(), FULL):
        log.answer(item, {**CORE_VALUES, **FULL}.get(item, "no"), chosen_by="red_core")
    assert ENGINE.replay(log.events).question["item_id"] == RED_CORE_CLOSING_ITEM
    log.add("red_core_ended", reason=reason)
    state = ENGINE.replay(log.events)
    assert state.screen == "red" and state.red_core["item_id"] is None


def test_rc_a_revision_20_log_replays_inside_the_six() -> None:
    """P15: a log whose ``red_core_started`` names the closing item without ``closing_beyond_max`` (revision
    20) replays as it was: no seventh question."""
    full = _core(_red(closing_item=RED_CORE_CLOSING_ITEM), FULL)
    assert full == _core(_red(), FULL) and RED_CORE_CLOSING_ITEM not in full
    state = ENGINE.replay(_red(closing_item=RED_CORE_CLOSING_ITEM).events)
    assert state.red_core["closing_beyond_max"] is False


def test_rc_the_flag_alone_asks_nothing() -> None:
    """Without a signed closing item the flag adds no question."""
    assert _core(_red(closing_beyond_max=True), FULL) == _core(_red(), FULL)
    assert _core(_red(closing_item="age_years", closing_beyond_max=True), FULL) == _core(_red(), FULL)


def test_rc_pediatri_has_no_closing_question() -> None:
    pack = REG.pack("pediatri")
    log = Log().start("pediatri")
    flag = next(i.id for i in pack.items.values() if i.red_flag and i.kind == "yes_no" and i.module is None)
    log.answer(flag, "yes")
    plan = red_core_plan(pack, follow_ups=True)
    log.add("red_core_started", **_started(pack, plan, closing_item=None, closing_beyond_max=True))
    assert RED_CORE_CLOSING_ITEM not in _core(log)


def test_rc_the_contracts_say_seven() -> None:
    api = (REPO / "docs" / "contracts" / "api.md").read_text(encoding="utf-8")
    safety = (REPO / "docs" / "contracts" / "safety-properties.md").read_text(encoding="utf-8")
    assert "closing_beyond_max" in api and "closing_beyond_max" in safety
    assert Path(REVIEW).exists()
