"""Pack revision 22 (2026-12-19): the sign-off items SC2 to SC9 drafted from sim review r24
(scratchpad signoff-r22-drafts.md) and the items P1 to P8 the review of revision 21 proposed
(docs/review/clinical-signoff-r21-2026-12-19.md, "Proposed for the next revision"), approved by the
clinical owner in the clinician role on 2026-12-19 (decisions 81, 83 and 90). Signed by roles only (the
clinician and Vivax Teknoloji). The record is docs/review/clinical-signoff-r22-2026-12-19.md and
content/packs/SIGNOFF.md.

* SC2: internal medicine's reduced-urine red flag ``low_urine`` (RED with a fever or a confusion, YELLOW
  alone), its story cues, the fever slot of the RED core after a confusion RED, and the reply reader of the
  low-urine question ("normal yapıyo" is a no, "hiç yapmadı" a yes);
* SC3: urology's blood-in-urine, nausea and stone-history items ordered and protected;
* SC4: breathlessness that cuts speech short as a chest alert cue;
* SC5: cardiology's kilos and period of a weight gain, heart failure in the history list and in
  ``y_hf_pattern``;
* SC6: two staff lines that may read a told, unconfirmed value in a RED session;
* SC7: a relative's RED script and bridge sentence; SC8: the check of a told "no";
* SC9: the "içmem" aliases and the narrow "hep aynı" forms, with the bare "hep aynı" read in code;
* P1 to P8: more subject words and leak cues, the "safra" guard, more sprays that are no inhaler, more
  reliever cues, the sided flank words, a relative's report of no fetal movement, the F8 reply readings.

On-prem (decision 1) there are no colour codes, no triage levels, no staff alert, no RED script and no RED
core: a RED only sets the red column; the items below that are flow or staff text are the cloud flow's.

The sentences are realistic patient sentences, with Turkish letters, typed in ASCII and in spoken forms."""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import replace
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from signoff_pending import pending_table_hashes
from test_r9_reader import REG, term
from test_signoff_r20_wiring import _started
from test_signoff_r33 import TABLE_VERSIONS as R33_TABLE_VERSIONS
from test_signoff_r51 import R51_TABLE_HASHES

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.compiler import PackCompileError, compile_pack, load_pack_file
from onvizit_protocols.decision_model import (
    alert_cues,
    alert_rows,
    load_tables,
    match_alerts,
    parse_table,
    table_terms,
    validate_table,
)
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.frontier import red_rule_inputs
from onvizit_protocols.item_vocab import (
    NEGATED_SYMPTOM_CUES,
    NEGATED_SYMPTOM_PHRASES,
    REPLY_SYMPTOM_CUES,
    REPLY_UNSURE,
)
from onvizit_protocols.narrative_fill import alert_fact_from_narrative, cue_facts_from_narrative
from onvizit_protocols.normalise_tr import normalise_tr
from onvizit_protocols.phrases import load_phrases, told_absent_text
from onvizit_protocols.red_core import RED_CORE_DEPARTMENT_SLOTS, RED_CORE_RULE_SLOTS, red_core_plan
from onvizit_protocols.staff_lines import staff_lines_tr, told_for_lines
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import bare_flank_said, low_urine_named, understand

REPO = REPO_PACKS.parent.parent
DECISION = REPO_PACKS.parent / "decision"
PHRASES = REPO_PACKS.parent / "phrases"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r22-2026-12-19.md"
SECTION = "## Packs, decision tables, staff text and UI phrases — revision 22"
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-19"}
TABLE_VERSIONS = {
    "dahiliye": "0.1.7",
    "gogus_hastaliklari": "0.1.4",
    "kadin_dogum": "0.1.5",
    "uroloji": "0.1.3",
}
PACK_VERSIONS = {
    "common": "0.1.12",
    "dahiliye": "0.1.9",
    "kardiyoloji": "0.1.10",
    "ortopedi": "0.1.11",
    "uroloji": "0.1.10",
}
TABLES = load_tables(DECISION)
ENGINE = SessionEngine(REG)
N, C = "needs_check", "confident"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _section() -> str:
    text = SIGNOFF.read_text(encoding="utf-8")
    rest = text[text.index(SECTION) + 3 :]
    return " ".join(rest[: rest.index("\n## ")].split())


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _reply(dept: str, item_id: str, text: str, **more: Any) -> list[tuple[object, str]]:
    item = term(dept, item_id)
    if dept in TABLES:
        item = table_terms(TABLES[dept], item)
    if more:
        item = replace(item, **more)
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def _told(dept: str, story: str, item_id: str, pediatric: bool = False) -> bool:
    table = TABLES[dept]
    rows = alert_rows(table, item_id)
    return (
        item_id in match_alerts(table, story)
        and alert_fact_from_narrative(story, item_id, alert_cues(table, item_id), pediatric, rows=rows)
        is not None
    )


def _specs(dept: str) -> list[dict[str, Any]]:
    pack = REG.pack(dept)
    return [
        {
            "item_id": i,
            "label_tr": it.label_tr,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in pack.items.items()
    ]


def _story(dept: str, text: str, pediatric: bool = False) -> dict[str, Any]:
    return {i: v for i, v, _, _ in cue_facts_from_narrative(text, _specs(dept), pediatric)}


def _level(dept: str, answers: dict[str, Any]) -> str:
    return evaluate(REG.pack(dept), answers).level


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_22_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (22, 23, 24, 25, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # 23: the later list
    row = next(line for line in text.splitlines() if line.startswith("| 22 |"))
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
        assert "SC2" in where and "SC9" in where and "P1" in where and "P8" in where
    assert "No person's name is recorded" in section
    assert "pharmacist" not in row and "no pharmacist row" in section
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []


def test_review_document_has_one_row_per_item_with_its_status() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = {m.group(1): m.group(0) for m in re.finditer(r"^\| (SC\d|P\d) \|.*$", doc, re.M)}
    want = [*(f"SC{n}" for n in range(2, 10)), *(f"P{n}" for n in range(1, 9))]
    assert list(rows) == want
    for line in rows.values():
        assert re.search(r"\| (Built|Partly built|Not built)[^|]*\|$", line), line
        # Decision 1: every row says what the item does on the pod.
        assert "On-prem" in line, line


def test_records_say_staff_alert_only_for_the_cloud_flow() -> None:
    for text in (_section(), " ".join(REVIEW.read_text(encoding="utf-8").split())):
        for m in re.finditer(r"staff (?:pre-)?alert", text):
            assert "cloud" in text[max(0, m.start() - 200) : m.end() + 200], text[m.start() - 80 :][:200]


@pytest.mark.parametrize(("name", "version"), sorted(TABLE_VERSIONS.items()))
def test_changed_decision_tables_are_signed_in_revision_22(name: str, version: str) -> None:
    raw = (DECISION / f"{name}.yaml").read_text(encoding="utf-8")
    data = yaml.safe_load(raw)
    if name == "uroloji" and data["signoff"]["revision"] == 25:  # signed again (test_signoff_r25)
        assert data["version"] > version and data["signoff"]["at"] == "2026-12-21", name
        return
    if data["signoff"]["revision"] == 33:  # signed again (owner decision 160; test_signoff_r33)
        assert data["signoff"]["at"] == "2026-12-23" and data["version"] > version, name
        return
    assert data["version"] == version and data["status"] == "signed"
    assert data["signoff"] == {
        "role": "clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-19",
        "revision": 22,
    }
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    # An unsigned draft awaiting re-signoff (SIGNOFF.md *Pending re-signoff*) keeps its signed record here.
    # Revision 51 (test_signoff_r51) signed the table again, its version and record unchanged.
    assert (
        digest in _section()
        or pending_table_hashes().get(name) == digest
        or R51_TABLE_HASHES.get(name, ("", ""))[1] == digest
    ), name


def test_only_the_tables_of_the_approved_items_changed() -> None:
    for path in sorted(DECISION.glob("*.yaml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        if path.stem in TABLE_VERSIONS:
            # Pack revision 25 (decision 117) signed the uroloji table again (test_signoff_r25).
            # Pack revision 33 (decision 160) signed the gogus_hastaliklari and uroloji tables again
            # (test_signoff_r33).
            assert data["signoff"]["revision"] in ((22, 25, 33) if path.stem == "uroloji" else (22, 33)), (
                path.stem
            )
        elif path.stem == "goz_hastaliklari":
            # Revisions 33 (decision 160) and 39 (decision 195) changed the goz table; combined at integration
            # (0.1.3), it carries revision 39's signature (test_signoff_r39).
            assert data["signoff"]["revision"] == 39, path.stem
        else:
            assert data["signoff"]["revision"] < 22 or path.stem in R33_TABLE_VERSIONS, path.stem


@pytest.mark.parametrize(("name", "version"), sorted(PACK_VERSIONS.items()))
def test_changed_packs_carry_their_revision_22_version_and_translations(
    repo: PackRegistry, name: str, version: str
) -> None:
    raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
    # Pack revision 23 changed common again (sign-off items H1 to H9; test_signoff_r23), pack revision 25
    # uroloji (decision 117; test_signoff_r25), and pack revision 29 all five (decision 130, the S2 staff
    # line; test_signoff_r29), pack revision 30 common and dahiliye (decision 131; test_signoff_r30), pack
    # revision 31 common, dahiliye and uroloji (decision 134; test_signoff_r31), pack revision 33 all five
    # (decision 160; test_signoff_r33) and the draft revision 38 common, dahiliye and uroloji
    # (test_signoff_r38).
    # Revision 41 (owner decision 214; test_signoff_r41): common 0.1.19.
    later = {"common": "0.1.19", "dahiliye": "0.1.14", "kardiyoloji": "0.1.12", "ortopedi": "0.1.13"}
    later["uroloji"] = "0.1.14"
    assert yaml.safe_load(raw)["version"] == later.get(name, version)
    assert "Pack revision 22" in raw
    section = _section()
    for lang in ("en", "ar", "ru"):
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        text = path.read_text(encoding="utf-8")
        signed_in = "23" if name == "common" else "22"
        assert f"pack revision {signed_in} and signed off by Vivax Teknoloji" in text.splitlines()[0], path
        doc = yaml.safe_load(text)
        assert doc["draft"] is False and doc["signoff"] == ROLE, path
        assert f"`i18n/{lang}/{name}.yaml`" in section, path
        status = repo.language_status(lang)
        assert status.complete and status.reviewed, status.problems


def test_no_other_pack_file_changed() -> None:
    """Only the five packs of the approved items carry revision 22."""
    for path in sorted(REPO_PACKS.glob("*.yaml")):
        raw = path.read_text(encoding="utf-8")
        assert ("Pack revision 22" in raw) == (path.stem in PACK_VERSIONS), path.stem


# --------------------------------------------------------------------------- SC2: reduced urine


def test_sc2_the_item_is_the_signed_urology_question() -> None:
    dah, uro = REG.pack("dahiliye"), REG.pack("uroloji")
    item, signed = dah.items["low_urine"], uro.items["uro_low_urine"]
    assert item.text_tr == signed.text_tr and item.label_tr == signed.label_tr
    assert item.text_proxy_tr == "Hasta son bir günde her zamankinden çok daha az idrar mı yapıyor?"
    assert item.red_flag and item.kind == "yes_no" and item.tier == "T0" and item.module == "fever"


@pytest.mark.parametrize(
    ("answers", "level"),
    [
        ({"low_urine": "yes", "fever_present": "yes"}, "RED"),
        ({"low_urine": "yes", "drowsy_confused": "yes"}, "RED"),
        ({"low_urine": "yes", "fever_present": "no", "drowsy_confused": "no"}, "YELLOW"),
        ({"low_urine": "unknown", "fever_present": "no"}, "YELLOW"),
        ({"low_urine": "no", "fever_present": "no", "drowsy_confused": "no"}, "GREEN"),
    ],
)
def test_sc2_red_with_fever_or_confusion_yellow_alone(answers: dict[str, Any], level: str) -> None:
    assert _level("dahiliye", answers) == level


def test_sc2_a_confusion_yes_asks_the_question_with_or_without_a_fever() -> None:
    log = Log().start("dahiliye")
    log.answer("drowsy_confused", "yes")
    state = ENGINE.replay(log.events)
    assert "low_urine" in state.active_items


@pytest.mark.parametrize(
    "story",
    [
        "sekeri var. atesi de var gibi olcmedik, cisi de az yapiyo",
        "dunden beri hic cis yapmadi",
        "idrari cok azaldi",
        "annemin idrari da az",
        "cisim damla damla geliyo",
        "idrarim azaldi gibi",
        "Babamın idrarı çok az, ateşi de var",
        "çişim azaldı iki gündür",
    ],
)
def test_sc2_little_urine_with_a_urine_word_is_a_story_alert(story: str) -> None:
    assert "low_urine" in match_alerts(TABLES["dahiliye"], story)


@pytest.mark.parametrize(
    "story",
    [
        "cisi az degil",
        "idrari normal",
        "idrar yaparken yaniyo",
        "az once cis yapti",
        "idrar yapmis",
        "cok cis yapiyom",
        "idrar yapmakta zorlaniyom",
        "sporu az yapiyor",
        "yemeği az yiyor",
    ],
)
def test_sc2_no_little_urine_no_alert(story: str) -> None:
    assert "low_urine" not in match_alerts(TABLES["dahiliye"], story)


def test_sc2_p1_tells_the_fever_and_the_little_urine_not_polyuria() -> None:
    """Sim review r24 S3: "ateşi var gibi ölçmedik" is a told fever (the thermometer was not used); "idrarı
    çok azaldı" is no polyuria."""
    facts = _story("dahiliye", "sekeri var. atesi de var gibi olcmedik, cisi de az yapiyo", pediatric=True)
    assert facts.get("fever_present") == "yes" and facts.get("diabetes") == "yes"
    assert _told("dahiliye", "sekeri var. atesi de var gibi olcmedik, cisi de az yapiyo", "low_urine", True)
    for story in ("idrari cok azaldi", "çişi çok az"):
        assert "polyuria" not in _story("dahiliye", story), story
    assert _story("dahiliye", "cok sik idrara cikiyorum").get("polyuria") == "yes"
    assert _story("dahiliye", "ateşim var ölçmedim").get("fever_present") == "yes"


@pytest.mark.parametrize(
    "text",
    [
        "çişi de az yapıyo",
        "hiç idrar yapmadı",
        "idrarı azaldı",
        "idrari damla damla",
        "sabahtan beri hic cis yapmadi",
    ],
)
def test_sc2_a_reply_to_another_question_that_names_little_urine(text: str) -> None:
    assert low_urine_named(text)


@pytest.mark.parametrize(
    "text",
    ["çişi az değil", "sporu az yapıyor", "az önce çiş yaptı", "yemeği az", "normal", "idrar yapıyor"],
)
def test_sc2_a_reply_without_little_urine_tells_nothing(text: str) -> None:
    assert not low_urine_named(text)


@pytest.mark.parametrize("item", [("uroloji", "uro_low_urine"), ("dahiliye", "low_urine")])
@pytest.mark.parametrize(
    "text",
    [
        "hiç yapmadı sabahtan beri",
        "hic yapmadi",
        "hiç gelmedi",
        "hiç çıkmadı",
        "çok az",
        "çok az geliyor",
        "damla damla",
        "pek yapmadım",
        "hiç idrar yapmadım",
        "sabahtan beri idrar yapmadı",
        "ağrıdan idrar yapamıyorum",
        "yapiyom ama az",
        "hic yok",
        "azaldı",
    ],
)
def test_sc2_no_or_little_urine_is_a_checked_yes_never_a_no(item: tuple[str, str], text: str) -> None:
    """The draft's code fix: "hiç yapmadı sabahtan beri" was a checked no on a red flag."""
    assert _reply(*item, text) == [("yes", N)]


@pytest.mark.parametrize("item", [("uroloji", "uro_low_urine"), ("dahiliye", "low_urine")])
@pytest.mark.parametrize(
    "text",
    [
        "normal yapıyo",
        "normal yapiyorum",
        "idrarım normal geliyor",
        "her zamanki gibi yapıyorum",
        "yok normal",
    ],
)
def test_sc2_a_normal_output_is_a_checked_no(item: tuple[str, str], text: str) -> None:
    """The draft's code fix: "normal yapıyo" was a checked yes."""
    assert _reply(*item, text) == [("no", N)]


@pytest.mark.parametrize("item", [("uroloji", "uro_low_urine"), ("dahiliye", "low_urine")])
def test_sc2_a_bare_echo_of_the_question_is_not_read_as_normal(item: tuple[str, str]) -> None:
    assert _reply(*item, "yapıyorum") == [("yes", N)]
    assert _reply(*item, "evet") == [("yes", N)]


def test_sc2_the_fever_slot_follows_a_confusion_red() -> None:
    pack = REG.pack("dahiliye")
    assert RED_CORE_RULE_SLOTS == {"dahiliye": {"r_drowsy_confused": (("fever_present",),)}}
    assert "dahiliye" not in RED_CORE_DEPARTMENT_SLOTS  # a new constant: the signed slots are unchanged
    plan = red_core_plan(pack, follow_ups=True, red_rule="r_drowsy_confused")
    assert plan[:3] == [["age_years"], ["sex"], ["fever_present"]], plan
    # Any other rule, or none: the plan is as it was.
    assert red_core_plan(pack, follow_ups=True, red_rule="r_blood_vomit_stool") == red_core_plan(
        pack, follow_ups=True
    )
    assert ["fever_present"] not in red_core_plan(pack, follow_ups=True)


def test_sc2_p1_confused_red_asks_the_fever_and_shows_the_staff_line() -> None:
    pack = REG.pack("dahiliye")
    log = Log().start("dahiliye").answer("drowsy_confused", "yes")
    plan = red_core_plan(pack, follow_ups=True, red_rule="r_drowsy_confused")
    log.add("red_core_started", **_started(pack, plan))
    asked = []
    values = {"age_years": 70, "sex": "kadin", "fever_present": "yes"}
    for _ in range(10):
        state = ENGINE.replay(log.events)
        if state.screen != "red_core":
            break
        item = state.question["item_id"]
        asked.append(item)
        log.answer(item, values.get(item, "no"), chosen_by="red_core")
    assert asked[:3] == ["age_years", "sex", "fever_present"], asked
    answers = {k: v for k, v in ENGINE.replay(log.events).answers.items()}
    assert any("Ateş + bilinç değişikliği" in line for line in staff_lines_tr(pack, answers))


# --------------------------------------------------------------------------- SC3: urology history


def test_sc3_the_three_rows_weigh_in_the_order() -> None:
    table = TABLES["uroloji"]
    assert table.items["abd_red_urine"].table["urologic_malignancy"][0] == pytest.approx(0.6)
    assert table.items["uro_nausea"].table["urolithiasis"][0] == pytest.approx(0.6)
    assert table.items["kidney_stone_history"].table["urolithiasis"][0] == pytest.approx(0.45)


def test_sc3_the_protected_rows() -> None:
    rows = {r["id"]: r for r in _raw("uroloji")["protected"]}
    assert rows["p_uro_red_urine"]["items"] == ["abd_red_urine"]
    assert rows["p_uro_flank_history"]["items"] == ["uro_nausea", "kidney_stone_history"]
    assert rows["p_uro_colic_nausea"]["items"] == ["uro_nausea"]
    for pred in rows["p_uro_colic_nausea"]["when"]["any"]:
        assert pred["gte"]["value"] == 8 and pred["gte"]["signoff"]["role"] == "clinician"


def test_sc3_a_flank_pain_keeps_the_history_in_the_session() -> None:
    """P5's kind of patient: the three questions are never cut by the budget or an early stop."""
    log = Log().start("uroloji")
    log.answer("pain_present", "yes").answer("pain_sites", ["sol_yan"])
    state = ENGINE.replay(log.events)
    for item in ("abd_red_urine", "uro_nausea", "kidney_stone_history"):
        assert item in state.active_items, item


# --------------------------------------------------------------------------- SC4: speech-limiting breath


@pytest.mark.parametrize(
    "story",
    [
        "konusurken nefesim yetmiyo. uzun konusamıyorum",
        "konuşurken nefesim yetmiyor",
        "konusurken nefes nefese kaliyorum",
        "nefesim daraliyo cumle kuramiyorum",
        "nefesim yetmiyo cumlemi tamamlayamiyorum",
        "nefesten konusamiyorum",
        "astimim tuttu, nefes alamadan konusamiyorum",
        "konusunca nefesim kesiliyo",
        "nefesim yetmedigi icin uzun konusamiyorum",
        "nefesim tikaniyo cümlemi bitiremiyorum",
        "konuşurken nefesim daralıyor",
    ],
)
def test_sc4_breathlessness_that_cuts_speech_short_alerts(story: str) -> None:
    assert "breathless_at_rest" in match_alerts(TABLES["gogus_hastaliklari"], story)


@pytest.mark.parametrize(
    "story",
    [
        "sesim kisildi uzun konusamiyorum",
        "cümle kuramıyorum",
        "konusurken nefesim yetmiyo degil",
        "konuşurken nefesim yetiyor",
        "merdivende nefesim yetmiyo",
        "uzun konuşabiliyorum nefesim iyi",
        "bogazim agriyo konusamiyorum",
        "nefesim iyi, cumle kurabiliyorum",
        "konusurken nefesim daralmiyo",
        "nefesim yetiyo, uzun konusamam cunku bogazim agriyo",
    ],
)
def test_sc4_no_breathlessness_or_another_cause_alerts_nobody(story: str) -> None:
    assert "breathless_at_rest" not in match_alerts(TABLES["gogus_hastaliklari"], story)


@pytest.mark.parametrize(
    "text",
    ["cumle kuramiyorum", "konusurken nefesim yetmiyo", "oturunca iyiyim ama konusurken nefesim yetmiyo"],
)
def test_sc4_the_reply_reader_reads_the_row_as_a_checked_yes(text: str) -> None:
    assert _reply("gogus_hastaliklari", "breathless_at_rest", text) == [("yes", N)]


def test_sc4_a_plain_denial_is_still_a_no() -> None:
    assert [
        v for v, _ in _reply("gogus_hastaliklari", "breathless_at_rest", "yok konusurken nefesim yetiyo")
    ] == ["no"]


# --------------------------------------------------------------------------- SC5: cardiology


def test_sc5_the_two_questions_and_the_history_option() -> None:
    pack = REG.pack("kardiyoloji")
    kg, period = pack.items["weight_gain_kg"], pack.items["weight_gain_period"]
    assert (
        kg.text_tr == "Yaklaşık kaç kilo aldınız?" and kg.tier == "T1" and kg.module == "weight_gain_detail"
    )
    assert period.text_tr == "Bu kiloyu ne kadar sürede aldınız?"
    assert [o.text_tr for o in period.options] == [
        "Üç gün içinde",
        "Bir hafta içinde",
        "İki hafta ya da daha uzun sürede",
    ]
    codes = [o.code for o in pack.items["heart_history"].options]
    assert codes.index("heart_failure") == codes.index("other_chronic") - 1
    log = Log().start("kardiyoloji").answer("weight_gain", "yes")
    active = ENGINE.replay(log.events).active_items
    assert "weight_gain_kg" in active and "weight_gain_period" in active


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("3 kilo", [(3, C)]),
        ("uc kilo kadar", [(3, C)]),
        ("3 kilo aldim", [(3, C)]),
        ("bes kiloya yakin", [(5, C)]),
        ("yarim kilo", [(0.5, C)]),
    ],
)
def test_sc5_the_kilos(text: str, want: list[Any]) -> None:
    assert _reply("kardiyoloji", "weight_gain_kg", text) == want


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("bi haftada", "week_1"),
        ("bir hafta icinde", "week_1"),
        ("iki uc gunde", "days_1_3"),
        ("uc gunde", "days_1_3"),
        ("birkac gunde", "days_1_3"),
        ("bes alti gunde", "week_1"),
        ("iki haftada", "weeks_2_plus"),
        ("bir ayda", "weeks_2_plus"),
        ("bilmiyom", "unknown"),
    ],
)
def test_sc5_the_period(text: str, code: str) -> None:
    assert [v for v, _ in _reply("kardiyoloji", "weight_gain_period", text)] == [code]


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("kalp yetmezligi", ["heart_failure"]),
        ("kalp yetmezligim var", ["heart_failure"]),
        ("kalp buyumesi var", ["heart_failure"]),
        ("kalbim icin hap verdiler", []),
        ("kalp yetmezligi yok bende", []),
        ("bobrek yetmezligi", ["other_chronic"]),
        ("kalp kapak yetmezligi", ["other_chronic"]),
        ("karaciğer yetmezliği", ["other_chronic"]),
    ],
)
def test_sc5_heart_failure_and_the_guard_aliases(text: str, codes: list[str]) -> None:
    assert [v for v, _ in _reply("kardiyoloji", "heart_history", text)] == codes


def test_sc5_the_story_tells_how_many_kilos() -> None:
    assert _story("kardiyoloji", "son bir haftada 3 kilo aldım, ayaklarım şişiyor").get("weight_gain_kg") == 3
    assert _story("kardiyoloji", "uc gunde iki kilo aldim").get("weight_gain_kg") == 2
    for story in ("2-3 kilo aldım", "iki üç kilo aldım", "kilo aldım", "3 kilo verdim"):
        assert "weight_gain_kg" not in _story("kardiyoloji", story), story


def test_sc5_known_heart_failure_is_a_premise_of_the_heart_failure_pattern() -> None:
    """Owner decision 83: a 55-year-old with known heart failure, orthopnoea and leg swelling is YELLOW."""
    when = next(r for r in REG.pack("kardiyoloji").yellow_rules if r.id == "y_hf_pattern").when
    third = when.all_[2].any_
    assert any(p.item == "heart_history" and p.contains == "heart_failure" for p in third)
    base = {"age_years": 55, "orthopnea": "yes", "leg_swelling": "yes"}
    fired = evaluate(REG.pack("kardiyoloji"), {**base, "heart_history": ["heart_failure"]})
    assert "y_hf_pattern" in fired.rules_fired and fired.level == "YELLOW"
    assert (
        "y_hf_pattern"
        not in evaluate(REG.pack("kardiyoloji"), {**base, "heart_history": ["none"]}).rules_fired
    )


# --------------------------------------------------------------------------- SC6: told values in RED


DAH_LINE = "Doktor dikkatine: Ateş + bilinç değişikliği: sepsis/İYE açısından değerlendirin"
HIP_LINE = "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"


def _lines(dept: str, answers: dict[str, Any], told: dict[str, Any], red: bool) -> list[str]:
    return staff_lines_tr(REG.pack(dept), {k: {"value": v} for k, v in answers.items()}, told, red=red)


def test_sc6_p1_a_told_fever_completes_the_line_in_a_red_session() -> None:
    confused = {"drowsy_confused": "yes"}
    assert _lines("dahiliye", confused, {"fever_present": "yes"}, True) == [
        f"{DAH_LINE} (doğrulanmadı: Ateş)"
    ]
    assert _lines("dahiliye", {**confused, "fever_present": "yes"}, {}, True) == [DAH_LINE]


@pytest.mark.parametrize(
    ("answers", "told", "red"),
    [
        ({"drowsy_confused": "yes"}, {"fever_present": "yes"}, False),  # GREEN / YELLOW: asked there
        ({"drowsy_confused": "yes"}, {"fever_present": "no"}, True),  # a told "no" is never used
        (
            {"drowsy_confused": "yes", "fever_present": "no"},
            {"fever_present": "yes"},
            True,
        ),  # the answer wins
        ({"drowsy_confused": "yes"}, {"fever_present": "unknown"}, True),
    ],
)
def test_sc6_no_line_from_told_values_otherwise(
    answers: dict[str, Any], told: dict[str, Any], red: bool
) -> None:
    assert _lines("dahiliye", answers, told, red) == []


def test_sc6_told_values_in_conflict_are_never_used() -> None:
    pending = [
        {"item_id": "fever_present", "value": "yes"},
        {"item_id": "fever_present", "value": "no"},
        {"item_id": "pain_location", "value": "hip", "conflict": True},
    ]
    assert told_for_lines(pending) == {}


def test_sc6_p2_a_head_strike_and_a_told_hip() -> None:
    answers = {"fall_head_strike": "yes", "cannot_bear_weight": "hic"}
    assert _lines("ortopedi", answers, {"pain_location": "hip"}, True) == [
        f"{HIP_LINE} (doğrulanmadı: Ağrının yeri)"
    ]
    assert (
        _lines(
            "ortopedi",
            {"fall_head_strike": "yes", "cannot_bear_weight": "zor"},
            {"pain_location": "hip"},
            True,
        )
        == []
    )
    assert _lines("ortopedi", {**answers, "pain_sites": ["sag_kalca"]}, {}, False) == [HIP_LINE]


def test_sc6_told_in_red_takes_no_negation() -> None:
    raw = _raw("dahiliye")
    line = next(x for x in raw["staff_lines"] if x["id"] == "d_fever_confusion")
    line["when"] = {"all": [line["when"], {"item": "fever_present", "eq": "no"}]}
    spec = PackSpec.model_validate(raw)
    commons = {p: load_pack_file(REPO_PACKS / f"{p}.yaml") for p in raw["includes"]}
    with pytest.raises(PackCompileError, match="told_in_red"):
        compile_pack(spec, commons)


# --------------------------------------------------------------------------- SC7 and SC8: phrases


def test_sc7_sc8_the_phrases_word_for_word() -> None:
    tr = {p.id: p for p in load_phrases(PHRASES, "tr").phrases}
    assert tr["red_script_proxy"].text == (
        "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada hastanın oturmasına yardım edin ve "
        "yanında bekleyin."
    )
    assert tr["red_core_bridge_proxy"].text == (
        "Görevli gelene kadar hasta hakkında birkaç kısa soru soracağım. Cevaplarınız hastaya daha hızlı "
        "yardım "
        "edilmesini sağlar. İstemezseniz durabilirsiniz."
    )
    assert tr["told_confirm_absent"].text == "Anlattığınıza göre {label} yok, doğru mu?"
    assert tr["told_confirm_absent"].template
    assert tr["told_confirm_absent_opening"].text == "Anlattığınıza göre"
    new = ("red_script_proxy", "red_core_bridge_proxy", "told_confirm_absent_opening")
    assert sum(len(tr[i].text) for i in new) == 285  # 117 + 150 + 18
    for lang in ("en", "ar", "ru"):
        assert {"red_script_proxy", "told_confirm_absent"} <= {
            p.id for p in load_phrases(PHRASES, lang).phrases
        }


def test_sc8_a_told_no_on_an_item_that_is_no_red_flag_is_put_as_a_check() -> None:
    assert told_absent_text(PHRASES, "tr", "Ateş") == "Anlattığınıza göre ateş yok, doğru mu?"
    assert told_absent_text(PHRASES, "tr", "İshal") == "Anlattığınıza göre ishal yok, doğru mu?"
    assert told_absent_text(PHRASES, "tr", "Bulantı ya da kusma") == (
        "Anlattığınıza göre bulantı ya da kusma yok, doğru mu?"
    )


@pytest.mark.parametrize(
    "text", ["evet", "dogru", "he", "aynen", "evet yok", "evet ateşim yok", "doğru, ateşim yok"]
)
def test_sc8_a_bare_confirmation_confirms_the_told_no(text: str) -> None:
    # Pack revision 33 (on-site round 4, signed in decision 160): uroloji's fever is now read by a RED rule
    # and opens red flags, so a told "no" there is its own question (test_signoff_r22_review);
    # enfeksiyon_hastaliklari keeps the calm check.
    assert _reply("enfeksiyon_hastaliklari", "fever_present", text, told_value="no") == [("no", N)]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("var aslında", [("yes", N)]),
        ("evet var", [("yes", N)]),
        ("biraz ateşim var", [("yes", N)]),
        ("hayır", []),
        ("yanlış", []),
        ("doğru değil", []),
        ("bilmiyom ölçmedim", [("unknown", N)]),
    ],
)
def test_sc8_anything_else_is_never_a_confirmed_no(text: str, want: list[Any]) -> None:
    assert (
        _reply("enfeksiyon_hastaliklari", "fever_present", text, told_value="no") == want
    )  # rev 33: see above


def test_sc8_a_red_flag_told_no_is_still_its_own_question() -> None:
    """Never a check on a red flag: "evet" to the weakness question is a yes, as in revision 10 F7."""
    assert _reply("noroloji", "sudden_one_side_weakness", "evet", told_value="no") == [("yes", N)]


# --------------------------------------------------------------------------- SC9: aliases


@pytest.mark.parametrize(
    "text",
    [
        "icmem",
        "içmem",
        "hic icmem",
        "kullanmam",
        "alkol kullanmam",
        "eskiden icerdim artik icmem",
        "yok icmem",
        "içmem dedim ya",
    ],
)
def test_sc9_icmem_is_never(text: str) -> None:
    assert _reply("uroloji", "alcohol_use", text) == [("hic", C)]


@pytest.mark.parametrize(
    "text",
    [
        "fazla icmem",
        "pek içmem",
        "icmem pek",
        "cok icmem",
        "cok fazla icmem",
        "her gun icmem",
        "her zaman icmem",
        "sık sık içmem",
        "bazen icerim, cok icmem",
    ],
)
def test_sc9_with_a_quantifier_it_is_now_and_then(text: str) -> None:
    assert [v for v, _ in _reply("uroloji", "alcohol_use", text)] == ["ara_sira"]


@pytest.mark.parametrize(
    "text", ["yilbasinda bi kadeh, onun disinda icmem", "normalde icmem", "sigara icmem"]
)
def test_sc9_other_content_beside_icmem_is_checked(text: str) -> None:
    assert _reply("uroloji", "alcohol_use", text) == [("hic", N)]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("hep aynı şekilde", [("surekli", C)]),
        ("hep aynı şiddette", [("surekli", C)]),
        ("hep ayni", [("surekli", N)]),
        ("dalga dalga gelmiyo, hep ayni", [("surekli", N)]),
        ("hep ayni devam ediyo", [("surekli", N)]),
        ("gelip gidiyo ama hep ayni yerde", [("aralikli", N)]),
        ("hep ayni degil, gelip gidiyo", [("aralikli", N)]),
        ("hep ayni saatte geliyo", []),
        ("hep ayni yerde agriyo", []),
        ("dalga dalga geliyo hep ayni", []),
    ],
)
def test_sc9_hep_ayni(text: str, want: list[Any]) -> None:
    assert _reply("uroloji", "pain_frequency", text) == want


# --------------------------------------------------------------------------- P1 and P7: the movement row


@pytest.mark.parametrize(
    "story",
    [
        "ikiz gebeyim, ikizlerden biri hareket etmiyor",
        "bebiş hiç kıpırdamıyo",
        "34 haftalığım, dünden beri hiç kıpırdamıyor",
        "hamileyim, yavrum sabahtan beri hiç oynamıyor",
        "çocuğum karnımda hiç tekme atmıyor",
    ],
)
def test_p1_more_words_for_the_unborn_baby(story: str) -> None:
    assert _told("kadin_dogum", story, "preg_reduced_movements"), story


@pytest.mark.parametrize(
    "story",
    [
        "eşim hamile bebek hareket etmiyormuş",
        "torunum karnında hareket etmiyormuş gelinim hamile",
        "kızım hamile, bebek hareket etmiyor",
    ],
)
def test_p7_a_relatives_report_counts(story: str) -> None:
    assert _told("kadin_dogum", story, "preg_reduced_movements", pediatric=True), story
    assert _told("kadin_dogum", story, "preg_reduced_movements"), story


@pytest.mark.parametrize(
    "story", ["kasıklarım ağrıyor yerimden kıpırdamıyorum", "belim tutuldu yerimden oynamıyorum"]
)
def test_p1_the_patients_own_movement_still_tells_nothing(story: str) -> None:
    assert "preg_reduced_movements" not in match_alerts(TABLES["kadin_dogum"], story)


def test_p1_a_child_who_is_born_closes_nothing() -> None:
    """ "cocu" is the unborn baby only with the pregnancy stated and no born child's place (the independent
    review of the build; ``test_signoff_r22_review``)."""
    assert "preg_reduced_movements" not in match_alerts(TABLES["kadin_dogum"], "çocuk parkta oynamıyo")


# --------------------------------------------------------------------------- P2 and P3: the fluid row


@pytest.mark.parametrize(
    "story",
    [
        "su kesem açıldı",
        "su kesesi patladı",
        "kesem açıldı",
        "kese patladı",
        "sular geldi",
        "sularım boşaldı",
        "sularım aktı",
        "uyandım suyum gelmiş",
        "altımdan su geliyor",
        "aşağıdan su geliyor",
        "suyum damla damla geliyor",
        "suyum azar azar geliyor",
        "suyum yeşil geldi",
        "suyum kanlı geldi",
        "suyum erken geldi",
        "suyum bi anda boşaldı",
        "suyum da geldi",
        "amniyon sıvım geliyor",
        "su gibi akıntım var",
        "bacaklarımdan aşağı su aktı",
    ],
)
def test_p2_leaks_no_cue_said(story: str) -> None:
    assert _told("kadin_dogum", story, "preg_fluid_leak"), story


@pytest.mark.parametrize(
    "story", ["eşim hamile, suyu geldi", "karım hamile, suyu geldi", "kızım hamile suyu geldi"]
)
def test_p2_a_relatives_report_of_the_waters(story: str) -> None:
    assert _told("kadin_dogum", story, "preg_fluid_leak", pediatric=True), story


@pytest.mark.parametrize(
    "story",
    [
        "safra kesem patladı ameliyat oldum",
        "safra kesesi patladı",
        "burnumun suyu geldi",
        "ağzımın suyu geldi",
        "gözümün suyu geldi",
        "suyum gelmedi",
        "kesem patlamadı",
    ],
)
def test_p3_not_the_waters(story: str) -> None:
    assert "preg_fluid_leak" not in match_alerts(TABLES["kadin_dogum"], story), story


def test_p3_the_guard_is_a_row_field() -> None:
    row = next(a for a in TABLES["kadin_dogum"].alerts if "preg_fluid_leak" in a.items)
    assert row.not_after == ("safra", "burn", "agz", "goz")
    plain = parse_table(
        {
            **yaml.safe_load((DECISION / "kadin_dogum.yaml").read_text(encoding="utf-8")),
            "alerts": [{"cues": ["kesem patladi"], "items": ["preg_fluid_leak"]}],
        }
    )
    assert "preg_fluid_leak" in match_alerts(plain, "safra kesem patladı")


# --------------------------------------------------------------------------- P4 and P5: the reliever rows


@pytest.mark.parametrize(
    "story",
    [
        "su pompası yetmiyor",
        "süt pompası yetmiyor",
        "insülin pompası işe yaramıyor",
        "burun pompası yetmiyor",
        "nazal sprey işe yaramıyor",
        "horlama spreyi işe yaramıyor",
        "ağız spreyi etki etmiyor",
        "mantar spreyi işe yaramıyor",
        "dil altı spreyi etki etmiyor",
        "ağrı kesici sprey işe yaramıyor",
        "deodorant sprey işe yaramıyor",
    ],
)
def test_p4_sprays_and_pumps_that_are_no_inhaler(story: str) -> None:
    assert "reliever_failing" not in match_alerts(TABLES["gogus_hastaliklari"], story), story


def test_p4_an_inhaler_beside_them_still_fails() -> None:
    story = "nazal sprey işe yaramıyor ama ventolin yetmiyor"
    assert "reliever_failing" in match_alerts(TABLES["gogus_hastaliklari"], story)


@pytest.mark.parametrize(
    "story",
    [
        "ventolin kar etmiyor",
        "sprey kâr etmiyor artık",
        "ventolini çekiyorum ama rahatlamıyorum",
        "spreyi sıksam da geçmiyor",
        "ventolin artık tutmuyor",
        "ventolin etkisini kaybetti",
        "ventolin yetmedi dün gece",
        "fısfıstan fayda görmüyorum",
    ],
)
def test_p5_failures_no_cue_said(story: str) -> None:
    assert "reliever_failing" in match_alerts(TABLES["gogus_hastaliklari"], story), story


@pytest.mark.parametrize(
    "story", ["ventolin işe yarıyor", "ventolin tutuyor", "sprey kâr ediyor", "ventolin yetiyor"]
)
def test_p5_a_reliever_that_helps_is_no_cue(story: str) -> None:
    assert "reliever_failing" not in match_alerts(TABLES["gogus_hastaliklari"], story), story


# --------------------------------------------------------------------------- P6: the flank


@pytest.mark.parametrize(
    ("story", "site"),
    [
        ("sol yanım çok ağrıyor", "sol_yan"),
        ("sağ yanımda sancı var", "sag_yan"),
        ("sol böbreğimde sancı", "sol_yan"),
        ("sol boşluğumda sancı", "sol_yan"),
        ("sağ yan tarafım ağrıyor", "sag_yan"),
    ],
)
def test_p6_a_sided_yan_bobrek_bosluk_is_the_flank(story: str, site: str) -> None:
    assert site in _story("uroloji", story).get("pain_sites", [])


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("sağ yan", "sag_yan"),
        ("sol böbreğim", "sol_yan"),
        ("sol boşluğum", "sol_yan"),
        ("sağ yan ağrısı", "sag_yan"),
    ],
)
def test_p6_the_reply_reader_reads_the_sided_flank(text: str, code: str) -> None:
    assert [v for v, _ in _reply("uroloji", "pain_sites", text)] == [code]


def test_p6_a_bare_bogrum_is_said_and_the_quote_is_not_respelled() -> None:
    assert bare_flank_said("böğrüm ağrıyor") and bare_flank_said("bogrum agriyor")
    assert not bare_flank_said("sol böğrüm ağrıyor") and not bare_flank_said("böğrüm ve göğsüm ağrıyor")
    assert normalise_tr("bogrum agriyor", respell_organs=False).startswith("bogrum")
    assert normalise_tr("bogrum agriyor").startswith("göğsüm")  # matching keeps the chest reading


# --------------------------------------------------------------------------- P8: the movement replies


#: Pack revision 22 (P8): the movement flag's reply readings as signed (``item_vocab``: ``REPLY_UNSURE``,
#: ``REPLY_SYMPTOM_CUES``, ``NEGATED_SYMPTOM_CUES``, ``NEGATED_SYMPTOM_PHRASES``). A change is a new sign-off.
P8_SIGNED_SHA256 = "dc836f2b9b8a03d48b22e397009df615dff99d44ee07aec0d75f7acb8fa1fa20"


def _canon(x: Any) -> Any:
    if isinstance(x, frozenset | set):
        return sorted(_canon(v) for v in x)
    if isinstance(x, tuple | list):
        return [_canon(v) for v in x]
    if isinstance(x, dict):
        return {k: _canon(v) for k, v in sorted(x.items())}
    if hasattr(x, "__dataclass_fields__"):
        return {f: _canon(getattr(x, f)) for f in sorted(x.__dataclass_fields__)}
    return x


def _p8_canonical() -> str:
    k = "preg_reduced_movements"
    parts = (REPLY_UNSURE[k], REPLY_SYMPTOM_CUES[k], NEGATED_SYMPTOM_CUES[k], NEGATED_SYMPTOM_PHRASES[k])
    return json.dumps(_canon(parts), ensure_ascii=False, sort_keys=True)


def test_p8_the_f8_readings_are_signed_as_they_are() -> None:
    assert hashlib.sha256(_p8_canonical().encode()).hexdigest() == P8_SIGNED_SHA256
    assert P8_SIGNED_SHA256 in " ".join(REVIEW.read_text(encoding="utf-8").split())
    rule = REPLY_UNSURE["preg_reduced_movements"]
    assert rule.none_at_all == ("hic", "yok")
    assert rule.fine == ("kipirdi", "kimildi", "oynuyo", "oynadi", "tekmeliyo", "tekmeledi", "tekmeliy")
    assert "durdu" in {c[0] for c in REPLY_SYMPTOM_CUES["preg_reduced_movements"]}


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("gıpırdamıyo", [("yes", N)]),
        ("tekmelemiyor", [("yes", N)]),
        ("hiç yok", [("yes", N)]),
        ("yok ama bugün biraz az gibi", [("yes", N)]),
        ("fark etmedim", [("unknown", N)]),
        ("hareket ediyor", [("no", N)]),
        ("normal hareket ediyor", [("no", N)]),
        ("evet hareket ediyor", []),
        ("evet kıpırdıyor", []),
        ("bebek normal hareket ediyor", []),
        ("evet hareket etmiyor", [("yes", N)]),
        ("evet az hareket ediyor", [("yes", N)]),
    ],
)
def test_p8_movement_replies(text: str, want: list[Any]) -> None:
    assert _reply("kadin_dogum", "preg_reduced_movements", text) == want


# --------------------------------------------------------------------------- nothing else


def test_every_table_still_validates(repo: PackRegistry) -> None:
    for dept, table in TABLES.items():
        assert validate_table(table, repo.pack(dept)) == [], dept
    assert red_rule_inputs(repo.pack("dahiliye")) >= {"low_urine", "fever_present", "drowsy_confused"}
