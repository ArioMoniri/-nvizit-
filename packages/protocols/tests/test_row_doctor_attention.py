"""K3E-STAFFLINES (kit 3e; MED-VERIFY ruling 2026-12-23): the packs' signed "Doktor dikkatine" lines (the
``d_*`` staff lines) reach the row the hospital reads, not only the cloud staff view.

Each line that holds on the confirmed answers is one entry of ``_onvizit.staff_lines``: its own ``rule_id``,
the items it read and the signed text exactly as the staff view writes it, in pack order, never a level and
never red; the row's red column is the red sources' alone. Nothing that is not a
signed line of the pack is written, and no line is written twice.

1. Every pack's every ``d_*`` line, on each way its ``when`` can hold (synthetic answers made from the signed
   predicate), is in the row's lines and on the page; a line that does not hold is not.
2. Ortopedi: a fall with hip pain and no weight bearing (non-red, ``d_fall_hip_no_weight``); a blood thinner
   with a head strike (red by ``r_anticoag_head_strike``, ``d_anticoag_head_strike`` beside it).

Synthetic answers only; the tests compare codes, booleans and the signed texts."""

from __future__ import annotations

import itertools
import json
import re
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import PackRegistry, previsit, previsit_html
from onvizit_protocols.form_map import EXTRAS_KEY
from onvizit_protocols.staff_lines import STAFF_LINE_PREFIX_TR, staff_lines_tr

PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"
REGISTRY = PackRegistry.load(PACKS)
LEVEL_WORDS = re.compile(r"(?i)\b(yellow|green|sar[ıi]|ye[şs]il)\b|yellow_|_yellow")
DEPARTMENTS = sorted(d.code for d in REGISTRY.departments())
WITH_LINES = [d for d in DEPARTMENTS if REGISTRY.pack(d).staff_lines]
WRITTEN_AT = datetime(2026, 12, 23, tzinfo=UTC)

HIP = "Doktor dikkatine: Düşme + kalça ağrısı + basamama: kırık açısından değerlendirin"
ANTICOAG = "Doktor dikkatine: Antikoagülan + başa darbe"


def _ways(p: Any) -> list[dict[str, Any]]:
    """Each minimal set of answers that makes the predicate ``p`` hold (one per branch of every ``any``)."""
    if p.all_ is not None:
        out = []
        for combo in itertools.product(*(_ways(sub) for sub in p.all_)):
            merged: dict[str, Any] = {}
            ok = True
            for part in combo:
                for k, v in part.items():
                    if k in merged and merged[k] != v:
                        if isinstance(v, list) and isinstance(merged[k], list):
                            merged[k] = sorted({*merged[k], *v})
                            continue
                        ok = False
                    merged.setdefault(k, v)
            if ok:
                out.append(merged)
        return out
    if p.any_ is not None:
        return [w for sub in p.any_ for w in _ways(sub)]
    assert p.not_ is None, "a d_* line reads no 'not' (a told value could only add a line)"
    if p.eq is not None:
        return [{p.item: p.eq}]
    if p.contains is not None:
        return [{p.item: [p.contains]}]
    if p.in_:
        return [{p.item: p.in_[0]}]
    for op, step in (("gte", 0), ("gt", 1), ("lte", 0), ("lt", -1)):
        bound = getattr(p, op)
        if bound is not None:
            return [{p.item: bound.value + step}]
    if p.answered:
        return [{p.item: "yes"}]
    raise AssertionError(f"no way to make {p!r} hold")


def _content(pack: Any, values: dict[str, Any]) -> dict[str, Any]:
    build = type("B", (), {"content": {EXTRAS_KEY: {}}})()
    return previsit.content(
        build,
        pack=pack,
        language="tr",
        written_at=WRITTEN_AT,
        red=previsit.red_sources(pack, values, WRITTEN_AT),
        staff_lines=previsit.attention_lines(pack, values),
    )[EXTRAS_KEY]


def _signed(pack: Any) -> dict[str, str]:
    return {line.id: f"{STAFF_LINE_PREFIX_TR}: {line.line_tr}" for line in pack.staff_lines}


def test_every_staff_line_id_fits_the_row_schema() -> None:
    """The row's schema takes a ``d_*`` rule id: a line with another id would make the write refuse."""
    for dept in DEPARTMENTS:
        for line in REGISTRY.pack(dept).staff_lines:
            assert line.id.startswith("d_") and line.id == line.id.lower(), (dept, line.id)


@pytest.mark.parametrize("dept", WITH_LINES)
def test_every_d_line_that_holds_is_in_the_row_with_its_id_and_signed_text(dept: str) -> None:
    pack = REGISTRY.pack(dept)
    signed = _signed(pack)
    order = [line.id for line in pack.staff_lines]
    for line in pack.staff_lines:
        ways = _ways(line.when)
        assert ways, (dept, line.id)
        for values in ways:
            found = _content(pack, values)
            lines = found.get("staff_lines") or []
            mine = [x for x in lines if x.get("rule_id") == line.id]
            assert len(mine) == 1, (dept, line.id, values, lines)
            (entry,) = mine
            assert set(entry) == {"rule_id", "item_ids", "text_tr"}, entry
            assert entry["text_tr"].startswith(signed[line.id]), (entry, signed[line.id])
            assert entry["text_tr"] in staff_lines_tr(pack, values), entry  # as the cloud staff view
            assert entry["item_ids"] and set(entry["item_ids"]) <= set(values), entry
            # Nothing that is not signed: every d_* entry is a line of the pack, in pack order, once each.
            ds = [x for x in lines if str(x.get("rule_id") or "").startswith("d_")]
            assert all(x["rule_id"] in signed and x["text_tr"].startswith(signed[x["rule_id"]]) for x in ds)
            ids = [x["rule_id"] for x in ds]
            assert ids == sorted(ids, key=order.index) and len(ids) == len(set(ids)), ids
            texts = [x["text_tr"] for x in lines]
            assert len(texts) == len(set(texts)), texts
            # Never a level, never red: the red column is the red sources' alone.
            sources = previsit.red_sources(pack, values, WRITTEN_AT)
            assert found["red"]["value"] is bool(sources), (found["red"], sources)
            assert not any("level" in x or "severity" in x for x in lines), lines
            assert not LEVEL_WORDS.search(json.dumps(lines, ensure_ascii=False)), lines
            # The page shows it in its own non-red "Dikkat" block.
            html = previsit_html._doctor_attention(found)
            assert f'data-rule="{line.id}"' in html and 'data-block="doctor_attention"' in html, html
            assert "var(--red)" not in html, html


@pytest.mark.parametrize("dept", DEPARTMENTS)
def test_no_d_line_without_its_answers_and_the_red_column_is_unchanged(dept: str) -> None:
    pack = REGISTRY.pack(dept)
    assert previsit.attention_lines(pack, {}) == []
    found = _content(pack, {})
    assert not [x for x in found.get("staff_lines") or [] if str(x.get("rule_id") or "").startswith("d_")]
    assert previsit_html._doctor_attention(found) == ""
    for line in pack.staff_lines:
        for values in _ways(line.when):
            # One answer short of the line (each item it read set to "no"/removed): the line is gone, and
            # the red value is what the red rules say with or without the line.
            for item in values:
                short = {k: v for k, v in values.items() if k != item}
                assert line.id not in [x["rule_id"] for x in previsit.attention_lines(pack, short)]
                content = _content(pack, short)
                assert content["red"]["value"] is bool(previsit.red_sources(pack, short, WRITTEN_AT))


def test_the_ortopedi_fall_and_the_anticoagulant_head_strike() -> None:
    pack = REGISTRY.pack("ortopedi")
    fall = {"recent_injury": "yes", "pain_location": "hip", "cannot_bear_weight": "hic"}
    found = _content(pack, fall)
    assert found["staff_lines"] == [
        {
            "rule_id": "d_fall_hip_no_weight",
            "item_ids": ["pain_location", "recent_injury", "cannot_bear_weight"],
            "text_tr": HIP,
        }
    ], found["staff_lines"]
    assert found["red"]["value"] is bool(previsit.red_sources(pack, fall, WRITTEN_AT))
    strike = {"recent_injury": "yes", "fall_head_strike": "yes", "on_blood_thinner": "yes"}
    found = _content(pack, strike)
    assert {x["rule_id"]: x["text_tr"] for x in found["staff_lines"]}["d_anticoag_head_strike"] == ANTICOAG
    rules = {s["rule_id"] for s in found["red"]["sources"]}
    assert "r_anticoag_head_strike" in rules and found["red"]["value"] is True, rules
    assert not any(r.startswith("d_") for r in rules), rules
