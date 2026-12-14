"""Nothing the patient says is dropped (owner report 2026-12-12, live bug: "yumos" to "Neye alerjiniz var?"
was stored as typed and never reached the staff handoff): every free-text and choice item of every pack
reads back in the summary and the read-back, a lexicon match by its name and anything else in the
patient's words as typed; the parts of a list answer no entry names are kept for staff
(``medicines.unmatched_parts``)."""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.medicines import list_kind, parse_list, unmatched_parts
from onvizit_protocols.story import story_text
from onvizit_protocols.summary import build_patient_summary

#: A word every lexicon reads (matched) and one none does (unmatched), per list kind.
MATCHED = {"allergies": "yumos", "medicines": "parol", "conditions": "şeker"}
UNMATCHED = "zırtapoz"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _items(repo: PackRegistry, kinds: set[str]) -> list[tuple[str, str]]:
    out = []
    for dept in (d.code for d in repo.departments()):
        pack = repo.pack(dept)
        out += [(dept, i) for i in pack.item_order if pack.items[i].kind in kinds]
    return out


def _summary(repo: PackRegistry, dept: str, item_id: str, value: Any) -> tuple[str, str]:
    pack = repo.pack(dept)
    stored = {item_id: {"value": value, "evidence": [{"kind": "answer", "ref": "event:1"}]}}
    out = build_patient_summary(pack, [item_id], stored, set(), set(), "GREEN")
    [row] = [i for s in out["sections"] for i in s["items"] if i["item_id"] == item_id]
    # Owner report 2026-12: the patient's signed read-back is a brief history (medicines and allergies of
    # the lists, never every answer); every answer reads in its summary row and in the full story brief.
    rows = [i for s in out["sections"] for i in s["items"]]
    return row["value_tr"], story_text(pack, rows, stored)


def test_every_free_text_item_reads_back_matched_and_unmatched_words(repo: PackRegistry) -> None:
    items = _items(repo, {"free_text"})
    assert {i for _, i in items} >= {"allergy_list", "medicine_list", "chronic_illness_list", "surgery_list"}
    for dept, item_id in items:
        kind = list_kind(item_id)
        for words in (MATCHED.get(kind or "", "apandisit ameliyatı"), f"{UNMATCHED} ve {UNMATCHED}lar"):
            value, readback = _summary(repo, dept, item_id, words)
            assert value == words, (dept, item_id)
            assert f": {words}." in readback, (dept, item_id)


def test_every_choice_item_reads_back_each_option(repo: PackRegistry) -> None:
    """Every option of every choice item is shown as itself in the summary, and the read-back says it:
    the story brief may word an answer in a sentence of its own (signed templates: "Belirtmek
    istemiyorum" reads "Cinsiyetinizi belirtmek istemediğinizi söylediniz."), so each option gives a
    read-back of its own, never the one of the item left out."""
    items = _items(repo, {"multi_choice", "single_choice"})
    assert len(items) > 30
    for dept, item_id in items:
        item = repo.pack(dept).items[item_id]
        empty = story_text(repo.pack(dept), [], {})
        seen: dict[str, str] = {}
        for option in item.options:
            value = [option.code] if item.kind == "multi_choice" else option.code
            shown, readback = _summary(repo, dept, item_id, value)
            where = (dept, item_id, option.code)
            assert shown == option.text_tr, where
            assert readback != empty, where
            assert readback not in seen, (*where, "reads like", seen.get(readback))
            seen[readback] = option.code


@pytest.mark.parametrize("kind", ["allergies", "medicines", "conditions"])
def test_a_list_answer_keeps_what_no_entry_names(kind: str) -> None:
    matched = MATCHED[kind]
    entries = [e.as_dict() for e in parse_list(kind, matched)]  # type: ignore[arg-type]
    assert entries and entries[0]["name"]
    assert unmatched_parts(matched, entries) == []
    text = f"{matched} ve {UNMATCHED}"
    entries = [e.as_dict() for e in parse_list(kind, text)]  # type: ignore[arg-type]
    assert unmatched_parts(text, entries) == [UNMATCHED]
    assert unmatched_parts(UNMATCHED, []) == [UNMATCHED]


@pytest.mark.parametrize(
    ("text", "parts"),
    [
        ("yumoşa alerjim yok", []),  # denied
        ("annemin zırtapoz alerjisi var", []),  # someone else's
        ("bilmiyorum", []),
        ("alerjim var", []),  # filler only
        ("zırtapoz markalı sabun", ["zırtapoz markalı sabun"]),  # an unknown brand beside its category
        ("pamador, zırtapoz; kral sabunu", ["zırtapoz", "kral sabunu"]),
    ],
)
def test_unmatched_parts_of_an_allergy_answer(text: str, parts: list[str]) -> None:
    entries = [e.as_dict() for e in parse_list("allergies", text)]
    assert unmatched_parts(text, entries) == parts
