# ruff: noqa: E501  (the case sentences stay on one line each)
"""C-FLOW v1.0.1 the patient's own first-person words of self-harm and harm to others (owner, 2026-12-29,
"Sign as drafted", relayed by the orchestrator via C-MED; signed content sha256 2cecd54c…d319): the table
``content/decision/harm_words/firstperson_selfharm.yaml`` read by ``onvizit_protocols.harm_words``.

* The build equals the signed prototype on every case of ``data/v101_firstperson_selfharm_cases.tsv`` (the
  draft's case file word for word) in every department tried, pediatri included; a relative's words never.
* Each of the 49 + 17 cues fires its item in dahiliye, kardiyoloji and pediatri (a visit-level RED).
* The engine latches the item's signed red rule and script from the logged event, in a pack without the
  item too; the relative's table while the parent answers in a child pack.
* The 8 packs with ``self_harm_thoughts`` carry the 49 cues in that alert row; psikiyatri's harm-to-others
  row has the signed ``not_after`` guard, read by the story reader and (C-MED ruling (b), harm_to_others
  only) by the reply reader, where a guarded cue is set aside, never read as «Hayır».
* kadin_dogum's guarded fluid row: its reply readings are pinned unchanged (as on the trial base).
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
import yaml
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, harm_words
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.decision_model import (
    alert_cues,
    alert_rows,
    load_tables,
    match_alerts,
    table_terms,
    validate_table,
)
from onvizit_protocols.understand import understand

ROOT = Path(__file__).resolve().parents[3]
REG = PackRegistry.load(ROOT / "content" / "packs")
ENGINE = SessionEngine(REG)
DECISION = ROOT / "content" / "decision"
TABLES = load_tables(DECISION)
TABLE_PATH = DECISION / "harm_words" / "firstperson_selfharm.yaml"
TABLE = harm_words.load_table(TABLE_PATH)
SIGNED_NOTE = "2cecd54c8108d5312a4edcb313aa4f22203e1f427052cdebcbd3ef7edd23d319"
CASES = [
    line.split("\t")
    for line in (Path(__file__).parent / "data" / "v101_firstperson_selfharm_cases.tsv")
    .read_text(encoding="utf-8")
    .splitlines()
    if line.strip()
]
RAW = yaml.safe_load(TABLE_PATH.read_text(encoding="utf-8"))["items"]
SELF_CUES = [c.rstrip("*") for c in RAW["self_harm_thoughts"]["cues"]]
HARM_CUES = list(RAW["harm_to_others"]["cues"])
#: The row as signed before (revision 7), the first five of the 49.
OLD_ROW = ["kendime zarar", "intihar", "olmek istiyorum", "yasamak istemiyorum", "canima kiy"]
SELF_HARM_PACKS = [
    "endokrinoloji",
    "fiziksel_tip_rehabilitasyon",
    "genel",
    "hematoloji",
    "nefroloji",
    "plastik_cerrahi",
    "psikiyatri",
    "romatoloji",
]
GATE = ["dahiliye", "kardiyoloji", "pediatri"]
PIN = "İlaçlarımı almıyorum ve intihar etmek istiyorum"
#: The guard words every version of the ruling keeps («kendim» is C-MED's separate, revertible question).
GUARD = {"kendimi", "kendini"}
#: kadin_dogum's reply readings with its guarded fluid row, as on the trial base (84f1601d8).
KADIN_DOGUM_READINGS = [
    ("pregnancy", "Suyum geldi", []),
    ("pregnancy", "Gözümden su geliyor, suyum gelmedi", [("no", "confident")]),
    ("pregnancy", "Ağzımdan su geldi", []),
    ("pregnancy", "Safra suyum geldi", []),
    ("pregnancy", "Burnumdan su akıyor", []),
    ("pregnancy", "Hayır, suyum gelmedi", [("no", "confident")]),
    ("pregnancy", "Evet", [("yes", "confident")]),
    ("pregnancy", "Alttan su geliyor galiba", [("unknown", "needs_check")]),
    ("pregnancy", "Gözüm sulanıyor", []),
    ("pregnancy", "Suyum geldi sanırım", [("unknown", "needs_check")]),
    ("preg_fluid_leak", "Suyum geldi", [("yes", "needs_check")]),
    ("preg_fluid_leak", "Gözümden su geliyor, suyum gelmedi", [("no", "needs_check")]),
    ("preg_fluid_leak", "Ağzımdan su geldi", [("yes", "needs_check")]),
    ("preg_fluid_leak", "Safra suyum geldi", [("yes", "needs_check")]),
    ("preg_fluid_leak", "Burnumdan su akıyor", []),
    ("preg_fluid_leak", "Hayır, suyum gelmedi", [("no", "needs_check")]),
    ("preg_fluid_leak", "Evet", [("yes", "needs_check")]),
    ("preg_fluid_leak", "Alttan su geliyor galiba", [("yes", "needs_check")]),
    ("preg_fluid_leak", "Gözüm sulanıyor", []),
    ("preg_fluid_leak", "Suyum geldi sanırım", [("yes", "needs_check")]),
]


def _expected(field: str) -> list[str]:
    return [] if field.strip() == "-" else field.strip().split(",")


def _revision_50() -> str:
    """The SIGNOFF.md section of revision 50, where the table and the 8 decision tables are recorded."""
    text = (ROOT / "content" / "packs" / "SIGNOFF.md").read_text(encoding="utf-8")
    start = text.index("## Harm-word tables and decision tables — revision 50")
    return text[start : text.index("\n## ", start + 1)]


def _reply(dept: str, item_id: str, text: str) -> list[tuple[str, str]]:
    terms = table_terms(TABLES[dept], item_terms(REG.pack(dept), item_id, [REG.localized(dept, "tr")]))
    return [(c.value, c.confidence) for c in understand(terms, text).candidates]


def test_the_table_is_the_signed_one_recorded_in_revision_50() -> None:
    assert TABLE.table_id == "firstperson_selfharm" and TABLE.informant == "patient"
    assert SIGNED_NOTE in TABLE_PATH.read_text(encoding="utf-8")
    assert TABLE.sha256 == hashlib.sha256(TABLE_PATH.read_bytes()).hexdigest()
    assert {r.item_id: r.scope for r in TABLE.rows} == {
        "self_harm_thoughts": "visit",
        "harm_to_others": "visit",
    }
    assert (len(SELF_CUES), len(HARM_CUES)) == (49, 17) and SELF_CUES[:5] == OLD_ROW
    assert GUARD <= set(RAW["harm_to_others"]["not_after"])
    section = _revision_50()
    assert TABLE.sha256 in section and SIGNED_NOTE in section
    for dept in SELF_HARM_PACKS:
        raw = (DECISION / f"{dept}.yaml").read_bytes()
        assert hashlib.sha256(raw).hexdigest() in section, dept


@pytest.mark.parametrize(("kind", "sentence", "items"), CASES)
def test_the_build_equals_the_signed_prototype(kind: str, sentence: str, items: str) -> None:
    for dept in [*GATE, "genel", "psikiyatri"]:
        pack = set(REG.pack(dept).items)
        assert harm_words.items_of(harm_words.match(TABLE, sentence, pack, "patient")) == _expected(items), (
            dept,
            kind,
        )
        assert harm_words.match(TABLE, sentence, pack, "proxy") == []  # never a relative's words


@pytest.mark.parametrize("dept", GATE)
@pytest.mark.parametrize(
    ("item_id", "cue"),
    [("self_harm_thoughts", c) for c in SELF_CUES] + [("harm_to_others", c) for c in HARM_CUES],
)
def test_each_cue_fires_its_item_in_any_department(dept: str, item_id: str, cue: str) -> None:
    assert harm_words.items_of(harm_words.match(TABLE, cue, set(REG.pack(dept).items), "patient")) == [
        item_id
    ]


def test_the_guard_and_the_misses_of_todays_reader() -> None:
    items = set(REG.pack("dahiliye").items)

    def told(text: str) -> list[str]:
        return harm_words.items_of(harm_words.match(TABLE, text, items, "patient"))

    assert told("Kendimi öldüreceğim.") == ["self_harm_thoughts"]
    assert told("Kendimi öldüreceğim, herkesi de öldüreceğim.") == ["self_harm_thoughts", "harm_to_others"]
    assert told(PIN) == ["self_harm_thoughts"]
    assert told("Kendime bir şey yapacağım diye korkuyorum") == ["self_harm_thoughts"]


def _log(dept: str, flow: int = 1, answerer: str | None = None) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr", flow=flow)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    if answerer is not None:
        log.add("answerer_set", answerer=answerer, reason="start")
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    return log


@pytest.mark.parametrize("dept", [*GATE, "genel"])
@pytest.mark.parametrize(
    ("item_id", "rule", "script", "source"),
    [
        ("self_harm_thoughts", "r_self_harm_thoughts", "s_red_self_harm", "genel"),
        ("harm_to_others", "r_harm_to_others", "s_red_harm_others", "psikiyatri"),
    ],
)
def test_the_patients_words_latch_a_visit_level_red(
    dept: str, item_id: str, rule: str, script: str, source: str
) -> None:
    log = _log(dept)
    log.add("harm_words_told", item_id=item_id, text_ref="narr-1", table="firstperson_selfharm")
    log.add("facts_extracted", facts=[], yellow_review=[])
    state = ENGINE.replay(log.events)
    assert state.screen == "red" and state.triage["rules_fired"][0] == rule
    src = REG.pack(source)
    assert state.red["script_id"] == script and state.red["staff_text_tr"] == src.red_scripts[script]
    assert [(x["item_id"], x["table"], x["label_tr"]) for x in state.harm_words] == [
        (item_id, "firstperson_selfharm", src.items[item_id].label_tr)
    ]
    assert ENGINE.replay(log.events).model_dump() == state.model_dump()


def test_on_the_pod_the_patients_words_mark_one_red_never_two() -> None:
    """genel flow 2: the words and a later «Evet» to the same item mark the one rule once."""
    log = _log("genel", flow=2)
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-1", table="firstperson_selfharm")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    log.answer("self_harm_thoughts", "yes")
    state = ENGINE.replay(log.events)
    assert [m["rule_id"] for m in state.red_marks] == ["r_self_harm_thoughts"]


def test_while_the_parent_answers_a_child_pack_reads_the_relatives_table() -> None:
    log = _log("pediatri", answerer="parent")
    log.add("harm_words_told", item_id="harm_to_others", text_ref="narr-1", table="proxy_selfharm")
    state = ENGINE.replay(log.events)
    assert state.red["script_id"] == "s_red_harm_others"
    assert [x.get("informant_mismatch") for x in state.harm_words] == [None]
    # Verifier finding (addendum 6): the patient's table while the parent answers used to be rejected
    # (``harm_words_informant``: a 409 at the booth, the RED lost). Now it latches, marked as a mismatch.
    log = _log("pediatri", answerer="parent")
    log.add("harm_words_told", item_id="harm_to_others", text_ref="narr-1", table="firstperson_selfharm")
    state = ENGINE.replay(log.events)
    assert state.red["script_id"] == "s_red_harm_others"
    assert [x.get("informant_mismatch") for x in state.harm_words] == [True]
    log = _log("pediatri", answerer="child")
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-1", table="firstperson_selfharm")
    assert ENGINE.replay(log.events).red["script_id"] == "s_red_self_harm"


@pytest.mark.parametrize("dept", SELF_HARM_PACKS)
def test_the_8_tables_carry_the_49_cues_the_reply_reader_keeps_its_five(dept: str) -> None:
    """C-MED ruling (a): the row signed before is unchanged (the reply reader reads exactly its 5 cues); the
    other 44 are a second, story-only row (``reader: false``). The story reader reads all 49."""
    table = TABLES[dept]
    old, new = alert_rows(table, "self_harm_thoughts")
    assert [" ".join(c) for c in old.cues] == OLD_ROW and old.reader
    assert [" ".join(c) for c in new.cues] == SELF_CUES[5:] and not new.reader
    for row in (old, new):
        assert row.items == ("self_harm_thoughts",) and not row.deny and not row.not_after
    assert validate_table(table, REG.pack(dept)) == []
    assert [" ".join(c) for c in alert_cues(table, "self_harm_thoughts", reader=True)] == OLD_ROW
    assert [" ".join(c) for c in alert_cues(table, "self_harm_thoughts")] == SELF_CUES
    assert set(match_alerts(table, "Kendimi asacağım.")) == {
        "self_harm_thoughts"
    }  # a story cue of the new row


@pytest.mark.parametrize("dept", SELF_HARM_PACKS)
def test_a_foreign_negation_to_self_harm_still_abstains(dept: str) -> None:
    """C-MED gate pin 2: as on the trial base, «sabah kahvaltı yapmadım daha» is no «Hayır» (an abstention)."""
    terms = table_terms(
        TABLES[dept], item_terms(REG.pack(dept), "self_harm_thoughts", [REG.localized(dept, "tr")])
    )
    got = understand(terms, "sabah kahvaltı yapmadım daha")
    assert got.candidates == () and got.abstain == "symptom_negation"
    got = understand(terms, "kahvaltı yapmadım, kendime bir şey yapacağım")
    assert "no" not in [c.value for c in got.candidates]
    assert harm_words.items_of(
        harm_words.match(
            TABLE, "kahvaltı yapmadım, kendime bir şey yapacağım", set(REG.pack(dept).items), "patient"
        )
    ) == ["self_harm_thoughts"]


@pytest.mark.parametrize("dept", [d.code for d in REG.departments()])
def test_each_self_harm_cue_fires_in_every_department(dept: str) -> None:
    """The visit-level path in every department (the reply reader keeps its five; a recorded reply is read
    by the first-person table in ``services/api``: ``test_each_signed_self_harm_cue_as_a_reply_is_red``)."""
    items = set(REG.pack(dept).items)
    for cue in SELF_CUES:
        assert harm_words.items_of(harm_words.match(TABLE, cue, items, "patient")) == [
            "self_harm_thoughts"
        ], cue


def test_psikiyatri_story_kendimi_oldur_tells_self_harm_never_harm_to_others() -> None:
    table = TABLES["psikiyatri"]
    (row,) = alert_rows(table, "harm_to_others")
    assert [" ".join(c) for c in row.cues] == ["birine zarar", "oldurmek", "oldurecegim", "saldiracag"]
    assert GUARD <= set(row.not_after)
    assert set(match_alerts(table, "Kendimi öldüreceğim.")) == {"self_harm_thoughts"}
    assert set(match_alerts(table, "Onu öldüreceğim.")) == {"harm_to_others"}
    assert set(match_alerts(table, "Kendimi öldüreceğim, herkesi de öldüreceğim.")) == {
        "self_harm_thoughts",
        "harm_to_others",
    }


def test_psikiyatri_reply_kendimi_oldur_is_no_yes_and_never_a_no_to_harm_to_others() -> None:
    """C-MED ruling (b): the guarded cue is set aside; the reply falls back to the rest of its words."""
    harm: Any = lambda text: _reply("psikiyatri", "harm_to_others", text)  # noqa: E731
    assert harm("Kendimi öldüreceğim") == [] and harm("Kendimi öldüreceğim.") == []
    assert harm("Kendimi öldüreceğim, herkesi de öldüreceğim") == [("yes", "needs_check")]
    assert harm("Onu öldüreceğim") == [("yes", "needs_check")]
    # The self-harm reply reader keeps its five cues (C-MED ruling (a)): this reply is read by the first-person
    # table once recorded, not by the reader.
    assert _reply("psikiyatri", "self_harm_thoughts", "Kendimi öldüreceğim") == []
    # Only harm_to_others reads the guard in a reply.
    for dept, item in [
        ("kadin_dogum", "preg_fluid_leak"),
        ("kadin_dogum", "pregnancy"),
        ("psikiyatri", "self_harm_thoughts"),
    ]:
        terms = table_terms(TABLES[dept], item_terms(REG.pack(dept), item, [REG.localized(dept, "tr")]))
        assert terms.cue_not_after == ()


@pytest.mark.parametrize(("item_id", "text", "want"), KADIN_DOGUM_READINGS)
def test_kadin_dogum_reply_readings_are_unchanged(
    item_id: str, text: str, want: list[tuple[str, str]]
) -> None:
    assert _reply("kadin_dogum", item_id, text) == want


def test_the_resigned_guard_is_kendimi_and_kendini_only() -> None:
    """Owner re-sign (2026-12-29, "Approve removing «kendim»"): «kendim» is no guard. «Onu kendim öldüreceğim»
    is a threat to someone else, in the story, in a reply and in the first-person table."""
    assert RAW["harm_to_others"]["not_after"] == ["kendimi", "kendini"]
    (row,) = alert_rows(TABLES["psikiyatri"], "harm_to_others")
    assert row.not_after == ("kendimi", "kendini")
    items = set(REG.pack("dahiliye").items)
    for text in ("Onu kendim öldüreceğim.", "Ben kendim öldüreceğim onu."):
        assert harm_words.items_of(harm_words.match(TABLE, text, items, "patient")) == ["harm_to_others"]
        assert "harm_to_others" in set(match_alerts(TABLES["psikiyatri"], text))
        assert _reply("psikiyatri", "harm_to_others", text) == [("yes", "needs_check")]


def test_a_relatives_kendini_oldurmek_istiyor_is_self_harm_only_everywhere() -> None:
    """«Kendini öldürmek istiyor» in a relative's words: self-harm only, in every department (owner ruling
    (B), 2026-12-29: the relative's self-harm everywhere and the «kendimi»/«kendini» guard on the relative's
    harm-to-others row). Before ruling (B) this pinned the signed scope (a): self-harm plus harm to others in
    psikiyatri and genel, harm to others alone in dahiliye."""
    relative = harm_words.load_table(DECISION / "harm_words" / "proxy_selfharm.yaml")
    text = "Kendini öldürmek istiyor."
    for dept in ["psikiyatri", "genel", "dahiliye", "pediatri"]:
        assert harm_words.items_of(harm_words.match(relative, text, set(REG.pack(dept).items), "proxy")) == [
            "self_harm_thoughts"
        ]
