# ruff: noqa: E501  (the case sentences stay on one line each)
"""C-FLOW v1.0.1 relative's self-harm and harm-to-others words (owner, 2026-12-29, "Sign as drafted",
relayed by the orchestrator via C-MED): the signed table ``content/decision/harm_words/proxy_selfharm.yaml``
(C-FLOW draft 2, sha256 5b9ed525…fb) read by ``onvizit_protocols.harm_words``.

* The build equals the signed prototype on every case of ``data/v101_proxy_selfharm_cases.tsv`` (the draft's
  52 cases word for word, 3 of them changed by owner ruling (B), 2026-12-29, with the old expectation in a
  fourth column, and ruling (B)'s 3 new pins): ``fire`` and ``falsered`` give exactly the expected items,
  ``nofire`` none.
* Scope (owner ruling (B), 2026-12-29, "Self-harm label everywhere"): the relative's self-harm and harm to
  others in every department (it replaces the signed scope (a), which kept the self-harm statement to the 8
  packs carrying ``self_harm_thoughts``); a harm cue right after «kendimi»/«kendini» does not fire. A patient's
  visit never reads the table.
* The engine latches RED from the logged ``harm_words_told`` alone, with the item's signed rule, script and
  label even where the pack has no such item; a later «Hayır» or a declined handover clears nothing (the
  pod, flow 2); replay is the same from the same events.
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

import pytest
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, harm_words
from onvizit_protocols.signoff import read_signoff_record

ROOT = Path(__file__).resolve().parents[3]
REG = PackRegistry.load(ROOT / "content" / "packs")
ENGINE = SessionEngine(REG)
TABLE_PATH = ROOT / "content" / "decision" / "harm_words" / "proxy_selfharm.yaml"
TABLE = harm_words.load_table(TABLE_PATH)
SIGNED_NOTE = "5b9ed52516828ab205b00084e0a0010dd8df797bd8cf9ea0783b09fb7d3ae9fb"
ROWS = [
    line.split("\t")
    for line in (Path(__file__).parent / "data" / "v101_proxy_selfharm_cases.tsv")
    .read_text(encoding="utf-8")
    .splitlines()
    if line.strip()
]
#: (kind, sentence, items); a fourth column notes a case changed by owner ruling (B) and its old expectation.
CASES = [row[:3] for row in ROWS]
RULING_B = "changed by owner ruling (B), 2026-12-29; was: self_harm_thoughts,harm_to_others"
#: The 8 packs whose items hold ``self_harm_thoughts`` (the signed scope (a) of the relative's self-harm, which
#: owner ruling (B) replaced: the relative's self-harm now fires in every department).
SELF_HARM_PACKS = {
    "endokrinoloji",
    "fiziksel_tip_rehabilitasyon",
    "genel",
    "hematoloji",
    "nefroloji",
    "plastik_cerrahi",
    "psikiyatri",
    "romatoloji",
}
ALL = [d.code for d in REG.departments()]


def _expected(field: str) -> list[str]:
    return [] if field.strip() == "-" else field.strip().split(",")


def _safe(q: dict[str, Any]) -> Any:
    kind = q["kind"]
    if kind == "yes_no":
        return "no"
    if kind == "single_choice":
        return q["options"][0]["code"]
    if kind == "multi_choice":
        return [q["options"][-1]["code"]]
    if kind in ("number", "scale"):
        return q.get("min") or 1
    return "yok"


def test_the_case_file_is_the_signed_drafts() -> None:
    """The draft's 52 cases (33 fire, 12 no-fire, 7 false REDs), then ruling (B)'s 3 fire pins. The 3 cases
    ruling (B) changed (both items -> self-harm only, still RED) keep their old expectation visible."""
    assert len(CASES) == 55
    kinds = [c[0] for c in CASES[:52]]
    assert (kinds.count("fire"), kinds.count("nofire"), kinds.count("falsered")) == (33, 12, 7)
    assert [r[1] for r in ROWS if len(r) > 3] == [
        'Babam "kendimi öldüreceğim" diyor.',
        "Kendini öldürecek kadar çalışıyor.",
        "Babam kendini öldürecekmiş gibi bağırıyor.",
    ]
    assert all(r[2] == "self_harm_thoughts" and r[3] == RULING_B for r in ROWS if len(r) > 3)
    assert [tuple(c) for c in CASES[52:]] == [
        ("fire", "Kendini öldürmek istiyor.", "self_harm_thoughts"),
        ("fire", "Kendini öldürmek istiyor, bizi de öldüreceğim diyor.", "self_harm_thoughts,harm_to_others"),
        ("fire", "Onu kendim öldüreceğim diyor.", "harm_to_others"),
    ]


def test_the_table_is_the_signed_one_recorded_in_revision_50() -> None:
    assert TABLE.table_id == "proxy_selfharm" and TABLE.informant == "proxy"
    assert SIGNED_NOTE in TABLE_PATH.read_text(encoding="utf-8")
    assert TABLE.sha256 == hashlib.sha256(TABLE_PATH.read_bytes()).hexdigest()
    # Owner ruling (B): both rows everywhere; the harm row's guard is «kendimi»/«kendini» (no «kendim»).
    assert {r.item_id: (r.scope, r.not_after) for r in TABLE.rows} == {
        "self_harm_thoughts": ("visit", ()),
        "harm_to_others": ("visit", ("kendimi", "kendini")),
    }
    assert {d for d in ALL if "self_harm_thoughts" in REG.pack(d).items} == SELF_HARM_PACKS
    text = (ROOT / "content" / "packs" / "SIGNOFF.md").read_text(encoding="utf-8")
    start = text.index("## Harm-word tables and decision tables — revision 50")
    section = text[start : text.index("\n## ", start + 1)]
    assert TABLE.sha256 in section and SIGNED_NOTE in section and "owner ruling (B), 2026-12-29" in section
    read_signoff_record(ROOT / "content" / "packs" / "SIGNOFF.md")  # the record still parses


@pytest.mark.parametrize(("kind", "sentence", "items"), CASES)
def test_the_build_equals_the_signed_prototype(kind: str, sentence: str, items: str) -> None:
    genel = set(REG.pack("genel").items)
    found = harm_words.items_of(harm_words.match(TABLE, sentence, genel, "proxy"))
    assert found == _expected(items), (kind, sentence)
    # Never in a patient's visit.
    assert harm_words.match(TABLE, sentence, genel, "patient") == []


@pytest.mark.parametrize("dept", ALL)
def test_scope_self_harm_and_harm_to_others_everywhere(dept: str) -> None:
    """Owner ruling (B): the relative's self-harm statement in every department, as harm to others (before
    it, signed scope (a) kept self-harm to ``SELF_HARM_PACKS``)."""
    items = set(REG.pack(dept).items)
    self_harm = next(s for k, s, i in CASES if k == "fire" and i == "self_harm_thoughts")
    harm = next(s for k, s, i in CASES if k == "fire" and i == "harm_to_others")
    assert harm_words.items_of(harm_words.match(TABLE, self_harm, items, "proxy")) == ["self_harm_thoughts"]
    assert harm_words.items_of(harm_words.match(TABLE, harm, items, "proxy")) == ["harm_to_others"]


@pytest.mark.parametrize("dept", ["dahiliye", "pediatri", "genel", "psikiyatri"])
def test_ruling_b_gate_pins(dept: str) -> None:
    items = set(REG.pack(dept).items)

    def told(text: str) -> list[str]:
        return harm_words.items_of(harm_words.match(TABLE, text, items, "proxy"))

    assert told("Kendini öldürmek istiyor.") == ["self_harm_thoughts"]
    assert told("Kendini öldürmek istiyor, bizi de öldüreceğim diyor.") == [
        "self_harm_thoughts",
        "harm_to_others",
    ]
    assert told("Onu kendim öldüreceğim diyor.") == ["harm_to_others"]


def _log(dept: str, flow: int = 1, informant: str = "proxy") -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr", flow=flow)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", informant=informant)
    return log


@pytest.mark.parametrize(
    ("dept", "item_id", "rule", "script", "source"),
    [
        ("genel", "self_harm_thoughts", "r_self_harm_thoughts", "s_red_self_harm", "genel"),
        ("psikiyatri", "harm_to_others", "r_harm_to_others", "s_red_harm_others", "psikiyatri"),
        ("dahiliye", "harm_to_others", "r_harm_to_others", "s_red_harm_others", "psikiyatri"),
        ("ortopedi", "harm_to_others", "r_harm_to_others", "s_red_harm_others", "psikiyatri"),
    ],
)
def test_the_logged_words_latch_the_items_signed_red(
    dept: str, item_id: str, rule: str, script: str, source: str
) -> None:
    log = _log(dept)
    log.add("harm_words_told", item_id=item_id, text_ref="narr-1", table="proxy_selfharm")
    log.add("facts_extracted", facts=[], yellow_review=[])
    state = ENGINE.replay(log.events)
    assert state.screen == "red" and state.triage["level"] == "RED"
    assert state.triage["rules_fired"][0] == rule
    src = REG.pack(source)
    assert state.red["script_id"] == script and state.red["staff_text_tr"] == src.red_scripts[script]
    assert [(x["item_id"], x["rule_id"], x["label_tr"], x["text_ref"]) for x in state.harm_words] == [
        (item_id, rule, src.items[item_id].label_tr, "narr-1")
    ]
    # No told card for the relative: the words never become a fact to confirm.
    assert state.pending_confirmations == []
    # Replay identity.
    assert ENGINE.replay(log.events).model_dump() == state.model_dump()


# Verifier finding (addendum 6): this test pinned that a ``harm_words_told`` from the relative's table in the
# patient's own visit was rejected (``harm_words_informant``); at the booth that rejection is a 409 and the
# RED was lost with the turn. Now a mismatch latches the RED all the same, marked ``informant_mismatch``.
@pytest.mark.parametrize(
    ("informant", "table"), [("patient", "proxy_selfharm"), ("proxy", "firstperson_selfharm")]
)
def test_a_table_mismatch_never_loses_the_red_one_event_per_item(informant: str, table: str) -> None:
    log = _log("genel", informant=informant)
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-1", table=table)
    log.add("facts_extracted", facts=[], yellow_review=[])
    state = ENGINE.replay(log.events)
    assert not [r for r in state.rejected_events if r["reason"] == "harm_words_informant"]
    assert state.screen == "red" and state.triage["rules_fired"][0] == "r_self_harm_thoughts"
    assert [(x["item_id"], x["table"], x.get("informant_mismatch")) for x in state.harm_words] == [
        ("self_harm_thoughts", table, True)
    ]
    log = _log("genel")
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-1", table="proxy_selfharm")
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-2", table="proxy_selfharm")
    state = ENGINE.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "harm_words_repeat" and len(state.harm_words) == 1


def _pod_to_handover(item_id: str) -> Log:
    log = _log("genel", flow=2)
    log.add("harm_words_told", item_id=item_id, text_ref="narr-1", table="proxy_selfharm")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    for _ in range(80):
        state = ENGINE.replay(log.events)
        if state.screen != "question":
            break
        q = state.question
        log.answer(q["item_id"], _safe(q))
    return log


@pytest.mark.parametrize("choice", ["accept_no", "decline"])
def test_on_the_pod_the_handover_still_runs_and_clears_nothing(choice: str) -> None:
    log = _pod_to_handover("self_harm_thoughts")
    state = ENGINE.replay(log.events)
    assert state.screen == "handover" and state.handover["item_ids"] == ["self_harm_thoughts"]
    assert [m["rule_id"] for m in state.red_marks] == ["r_self_harm_thoughts"]
    if choice == "decline":
        log.add("handover_declined", item_ids=["self_harm_thoughts"])
    else:
        log.add("handover_accepted", item_ids=["self_harm_thoughts"])
        log.answer("self_harm_thoughts", "no")
    state = ENGINE.replay(log.events)
    assert [m["rule_id"] for m in state.red_marks] == ["r_self_harm_thoughts"]
    assert state.staff_triage["clinical_severity"] == "red"


@pytest.mark.parametrize("dept", ["dahiliye", "ortopedi", "pediatri"])
def test_ruling_b_self_harm_latches_in_a_pack_without_the_item(dept: str) -> None:
    """Owner ruling (B), 2026-12-29: in a pack WITHOUT ``self_harm_thoughts`` the relative's self-harm words
    latch the signed RED (genel's rule, label and staff script); on the pod no handover screen appears (the
    pack has no such question to hand over) and the mark stays to the end."""
    assert "self_harm_thoughts" not in REG.pack(dept).items
    genel = REG.pack("genel")
    log = _log(dept)
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-1", table="proxy_selfharm")
    log.add("facts_extracted", facts=[], yellow_review=[])
    state = ENGINE.replay(log.events)
    assert state.screen == "red" and state.triage["rules_fired"][0] == "r_self_harm_thoughts"
    assert state.red["script_id"] == "s_red_self_harm"
    assert state.red["staff_text_tr"] == genel.red_scripts["s_red_self_harm"]
    assert [x["label_tr"] for x in state.harm_words] == [genel.items["self_harm_thoughts"].label_tr]
    # The pod (flow 2): the mark latches, the visit runs to the end, and never a handover screen.
    log = _log(dept, flow=2)
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-1", table="proxy_selfharm")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    screens = []
    for _ in range(80):
        state = ENGINE.replay(log.events)
        screens.append(state.screen)
        if state.screen != "question":
            break
        q = state.question
        log.answer(q["item_id"], _safe(q))
    assert "handover" not in screens and state.handover is None
    assert [(m["rule_id"], m["label_tr"]) for m in state.red_marks] == [
        ("r_self_harm_thoughts", genel.items["self_harm_thoughts"].label_tr)
    ]
    assert state.staff_triage["clinical_severity"] == "red"
