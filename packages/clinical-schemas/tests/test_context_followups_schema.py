"""The ``_onvizit.context_followups`` block the booth builds (RB-46) fits the contract schema."""

from __future__ import annotations

import copy
import json
from pathlib import Path

from jsonschema import Draft202012Validator
from onvizit_protocols import context_questions as cq

ROOT = Path(__file__).resolve().parents[3]
SCHEMA = json.loads(
    (ROOT / "docs/contracts/schemas/previsit-content.schema.json").read_text(encoding="utf-8")
)
BLOCK = Draft202012Validator(SCHEMA["properties"]["_onvizit"]["properties"]["context_followups"])
FRAMES = cq.load_frames(ROOT / "packages/protocols/tests/fixtures/context_questions_tr.draft.yaml")
CONTEXT = cq.flatten_context(
    {"known": {"medicines": ["ramipril"], "conditions": ["hipertansiyon"]}, "free_text": "Efor testi normal."}
)


def _asked() -> list[cq.Asked]:
    medicine = cq.medicine_candidates(CONTEXT, FRAMES)[0]
    s, e, _ = cq.condition_spans(CONTEXT)[0]
    condition = cq.framed(cq.CONDITION, CONTEXT, s, e, FRAMES)
    at = CONTEXT.index("Efor testi")
    mention = cq.framed(cq.MENTION, CONTEXT, at, at + 10, FRAMES)
    return [
        cq.Asked("cq-1", medicine, "confirmed", "changed", "yarım tablete indi", "2026-12-19T09:31:20+03:00"),
        cq.Asked("cq-2", condition, "confirmed", "ongoing"),
        cq.Asked(
            "cq-2r",
            cq.relation_question(condition, FRAMES),
            "confirmed",
            "said",
            "başım ağrıyor",
            None,
            "cq-2",
        ),
        cq.Asked("cq-3", mention, "skipped"),
    ]


def test_a_built_block_validates_named_and_open() -> None:
    block = cq.outcome_block(CONTEXT, _asked(), mode="all", disclosure="named")
    assert not list(BLOCK.iter_errors(block))
    assert block["conditions"][0]["relation_said"] == "başım ağrıyor" and block["mentions"] == []
    opened, _ = cq.select(
        [a.candidate for a in _asked()[:2]],
        context=CONTEXT, frames=FRAMES, mode="all", disclosure="open", max_questions=12,
    )  # fmt: skip
    asked = [cq.Asked(f"cq-{n}", c, "confirmed", "no_change") for n, c in enumerate(opened, start=1)]
    block = cq.outcome_block(CONTEXT, asked, mode="all", disclosure="open")
    assert not list(BLOCK.iter_errors(block)) and len(block["open"]) == 2


def test_the_schema_refuses_an_unknown_status_and_text_in_the_audit() -> None:
    block = cq.outcome_block(CONTEXT, _asked(), mode="all", disclosure="named")
    bad = copy.deepcopy(block)
    bad["medicines"][0]["status"] = "probably"
    assert list(BLOCK.iter_errors(bad))
    bad = copy.deepcopy(block)
    bad["audit"][0]["text"] = "x"
    assert list(BLOCK.iter_errors(bad))
