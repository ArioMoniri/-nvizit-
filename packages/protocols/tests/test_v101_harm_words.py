# ruff: noqa: E501  (the case sentences stay on one line each)
"""C-FLOW v1.0.1 relative's self-harm and harm-to-others words (owner, 2026-12-29, "Sign as drafted",
relayed by the orchestrator via C-MED): the signed table ``content/decision/harm_words/proxy_selfharm.yaml``
(C-FLOW draft 2, sha256 5b9ed525…fb) read by ``onvizit_protocols.harm_words``.

* The build equals the signed prototype on all 52 cases (``data/v101_proxy_selfharm_cases.tsv``, the draft's
  case file word for word): ``fire`` and ``falsered`` give exactly the expected items, ``nofire`` none.
* Scope: the relative's self-harm only in the 8 packs that carry ``self_harm_thoughts``; harm to others in
  every department. A patient's visit never reads the table.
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
CASES = [
    line.split("\t")
    for line in (Path(__file__).parent / "data" / "v101_proxy_selfharm_cases.tsv")
    .read_text(encoding="utf-8")
    .splitlines()
    if line.strip()
]
#: The 8 packs whose items hold ``self_harm_thoughts`` (the signed scope (a) of the relative's self-harm).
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
    assert len(CASES) == 52
    kinds = [c[0] for c in CASES]
    assert (kinds.count("fire"), kinds.count("nofire"), kinds.count("falsered")) == (33, 12, 7)


def test_the_table_is_the_signed_one_and_pending_re_signoff() -> None:
    assert TABLE.table_id == "proxy_selfharm" and TABLE.informant == "proxy"
    assert SIGNED_NOTE in TABLE_PATH.read_text(encoding="utf-8")
    assert TABLE.sha256 == hashlib.sha256(TABLE_PATH.read_bytes()).hexdigest()
    assert {r.item_id: r.scope for r in TABLE.rows} == {
        "self_harm_thoughts": "pack",
        "harm_to_others": "visit",
    }
    assert {d for d in ALL if "self_harm_thoughts" in REG.pack(d).items} == SELF_HARM_PACKS
    text = (ROOT / "content" / "packs" / "SIGNOFF.md").read_text(encoding="utf-8")
    pending = text.split("## Pending re-signoff", 1)[1].split("## Revisions", 1)[0]
    assert TABLE.sha256 in pending and SIGNED_NOTE in pending
    read_signoff_record(ROOT / "content" / "packs" / "SIGNOFF.md")  # the record still parses


@pytest.mark.parametrize(("kind", "sentence", "items"), CASES)
def test_the_build_equals_the_signed_prototype(kind: str, sentence: str, items: str) -> None:
    genel = set(REG.pack("genel").items)
    found = harm_words.items_of(harm_words.match(TABLE, sentence, genel, "proxy"))
    assert found == _expected(items), (kind, sentence)
    # Never in a patient's visit.
    assert harm_words.match(TABLE, sentence, genel, "patient") == []


@pytest.mark.parametrize("dept", ALL)
def test_scope_self_harm_in_the_8_packs_harm_to_others_everywhere(dept: str) -> None:
    items = set(REG.pack(dept).items)
    self_harm = next(s for k, s, i in CASES if k == "fire" and i == "self_harm_thoughts")
    harm = next(s for k, s, i in CASES if k == "fire" and i == "harm_to_others")
    assert harm_words.items_of(harm_words.match(TABLE, self_harm, items, "proxy")) == (
        ["self_harm_thoughts"] if dept in SELF_HARM_PACKS else []
    )
    assert harm_words.items_of(harm_words.match(TABLE, harm, items, "proxy")) == ["harm_to_others"]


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


def test_only_the_relatives_table_in_a_relatives_hands_one_event_per_item() -> None:
    log = _log("genel", informant="patient")
    log.add("harm_words_told", item_id="self_harm_thoughts", text_ref="narr-1", table="proxy_selfharm")
    state = ENGINE.replay(log.events)
    assert state.rejected_events[-1]["reason"] == "harm_words_informant" and state.harm_words == []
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
