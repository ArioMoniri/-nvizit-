#!/usr/bin/env python3
"""C-FLOW flow audit: replay a scripted patient per department through the engine and report the questions
asked, in order, with their section, tier and phase, then check the pattern, repeats and form coverage.

    PYTHONPATH=packages/protocols/src python scripts/flow_audit.py [--department kardiyoloji] [--json out]

The phase pattern the owner asked for (C-FLOW, kit 3f.2):
complaint -> onset -> severity -> red/associated -> history -> specifics -> closing.
Item and field ids only; no patient data.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "packages" / "protocols" / "tests"))

from eventlog import Log  # noqa: E402
from onvizit_protocols import PackRegistry, SessionEngine, form_maps  # noqa: E402
from onvizit_protocols.frontier import HISTORY_BLOCK  # noqa: E402

ONSET = {"onset", "onset_amount", "onset_unit", "onset_days_count", "onset_weeks_count", "onset_months_count"}
SEVERITY = {"severity", "severity_verbal", "severity_peak", "severity_worst", "pain_score"}
#: Questions that ask the same thing: at most one of each group may be put to one patient.
SAME_QUESTION = [
    ("onset numbers", {"onset_amount", "onset_days_count", "onset_weeks_count", "onset_months_count"}),
    ("worst severity", {"severity_peak", "severity_worst"}),
]
PHASES = ["complaint", "onset", "severity", "red", "history", "specifics", "closing"]


def phase(pack: Any, item_id: str) -> str:
    item = pack.items[item_id]
    section = getattr(item, "section", None)
    if item_id in ONSET:
        return "onset"
    if item_id in SEVERITY:
        return "severity"
    if item.red_flag or section == "warning_signs":
        return "red"
    if item_id in HISTORY_BLOCK or section in ("history", "medications"):
        return "history"
    if section in ("complaint", "pain"):
        return "complaint"
    return "specifics"


def story(dept: str, complaint: str) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", max_turns=4, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="narr-1",
        source="typed",
        facts=[
            {
                "fact_id": "f1",
                "item_id": "chief_complaint",
                "value": complaint,
                "spans": [{"start": 0, "end": 4}],
            }
        ],
        yellow_review=[],
    )
    log.add("narrative_finished", reason="patient_done")
    return log


TYPICAL = {
    "pain_present": "yes",
    "onset": "few_days",
    "onset_days_count": 3,
    "severity": 6,
    "pain_score": 6,
    "sex": "kadin",
    "age_years": 45,
    "child_age_years": 6,
    "current_medicines": "no",
    "allergies": "no",
    "chronic_illness": "no",
    "previous_surgery": "no",
}


def answer(pack: Any, item_id: str) -> Any:
    if item_id in TYPICAL:
        item = pack.items[item_id]
        v = TYPICAL[item_id]
        if item.kind in ("single_choice", "multi_choice") and v not in {o.code for o in item.options}:
            v = item.options[0].code
        if item.kind in ("number", "scale") and item.max is not None and v > item.max:
            v = item.max
        return [v] if item.kind == "multi_choice" and not isinstance(v, list) else v
    item = pack.items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind in ("single_choice", "multi_choice"):
        codes = [o.code for o in item.options]
        pick = "hicbiri" if "hicbiri" in codes else codes[0]
        return [pick] if item.kind == "multi_choice" else pick
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "Ek bilgim yok."


def replay(registry: PackRegistry, dept: str, complaint: str) -> tuple[list[str], Any, Any]:
    engine, pack, log, asked = SessionEngine(registry), registry.pack(dept), story(dept, complaint), []
    state = engine.replay(log.events)
    for _ in range(200):
        state = engine.replay(log.events)
        if state.screen != "question" or state.red is not None:
            break
        item = engine.choose_next(state, None)
        if item is None:
            break
        asked.append(item)
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=answer(pack, item), skipped=False)
    return asked, pack, state


def check(pack: Any, asked: list[str]) -> dict[str, Any]:
    phases = [phase(pack, i) for i in asked]
    dupes = sorted({i for i in asked if asked.count(i) > 1})
    same = [name for name, group in SAME_QUESTION if len(group.intersection(asked)) > 1]
    texts: dict[str, list[str]] = {}
    for i in asked:
        texts.setdefault(getattr(pack.items[i], "text_tr", "") or i, []).append(i)
    same_text = [ids for t, ids in texts.items() if len(ids) > 1]
    # back-jumps: a phase reopened after a later phase was entered
    jumps, seen_max = [], -1
    for i, p in zip(asked, phases, strict=True):
        k = PHASES.index(p)
        if k < seen_max:
            jumps.append((i, p, PHASES[seen_max]))
        seen_max = max(seen_max, k)
    red_idx = [n for n, i in enumerate(asked) if pack.items[i].red_flag]
    nonred_before = (
        [asked[n] for n in range(red_idx[-1]) if not pack.items[asked[n]].red_flag] if red_idx else []
    )
    return {
        "phases": phases,
        "dupes": dupes,
        "same_question": same,
        "same_text": same_text,
        "jumps": jumps,
        "nonred_before_last_red": nonred_before,
    }


def coverage(pack: Any, field_map: Any, asked: list[str], dept: str, answered: set[str]) -> dict[str, str]:
    out = {}
    asked = [*asked, *sorted(answered - set(asked))]
    for part in field_map.parts:
        for f in part.fields:
            if f.fill == "never":
                continue
            if f.fill == "obstetric" and dept != "kadin_dogum":
                out[f.id] = "n/a (obstetric)"
                continue
            src = getattr(f, "source", None)
            item = getattr(src, "item", None) if src else None
            rule = getattr(src, "rule", None) if src else None
            if rule == "onset":
                hit = [i for i in asked if i in ONSET]
                out[f.id] = ",".join(hit) if hit else "MISSING"
            elif rule == "story":
                out[f.id] = "story"
            elif item:
                out[f.id] = (
                    item if item in asked else ("not-in-pack" if item not in pack.items else "MISSING")
                )
    return out


COMPLAINTS = {
    "kardiyoloji": "İki gündür göğsümde baskı var",
    "noroloji": "Üç gündür başım ağrıyor",
    "kadin_dogum": "Kasığımda ağrı var",
    "pediatri": "Çocuğumun ateşi var",
    "ortopedi": "Dizim ağrıyor",
    "gastroenteroloji": "Karnım ağrıyor",
}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--department")
    ap.add_argument("--json", type=Path)
    args = ap.parse_args(argv)
    registry = PackRegistry.load(ROOT / "content" / "packs")
    maps = (
        form_maps.FormMapRegistry.load(ROOT / "content" / "forms")
        if hasattr(form_maps.FormMapRegistry, "load")
        else None
    )
    depts = [args.department] if args.department else [d.code for d in registry.departments()]
    report = {}
    for dept in depts:
        asked, pack, state = replay(registry, dept, COMPLAINTS.get(dept, "Birkaç gündür şikâyetim var"))
        res = check(pack, asked)
        res["asked"] = [
            {
                "id": i,
                "phase": p,
                "section": getattr(pack.items[i], "section", None),
                "tier": pack.items[i].tier,
                "red": bool(pack.items[i].red_flag),
                "text": getattr(pack.items[i], "text_tr", ""),
            }
            for i, p in zip(asked, res["phases"], strict=True)
        ]
        res["end_screen"] = state.screen
        if maps is not None:
            res["coverage"] = coverage(pack, maps.select(dept), asked, dept, set(state.answers))
        report[dept] = res
        print(
            f"{dept}: {len(asked)} q, end={state.screen}, dupes={res['dupes']}, same={res['same_question']},"
            f" same_text={res['same_text']}, jumps={len(res['jumps'])},"
            f" missing={[k for k, v in res.get('coverage', {}).items() if v == 'MISSING']}"
        )
    if args.json:
        args.json.write_text(json.dumps(report, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


if __name__ == "__main__":
    sys.exit(main())
