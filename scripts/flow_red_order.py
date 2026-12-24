"""C-FLOW (kit 3f.2, C-MED gate of 10600061): where each question is first asked, per department x sex x
answer policy, for the "no red flag or RED-rule input is asked later than on base" replay test.

    python scripts/flow_red_order.py > packages/protocols/tests/fixtures/cflow_first_asks_9a58f4e9.json

run with PYTHONPATH pointing at the base's packages/protocols/src and --packs at the base's content/packs.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

sys.path.insert(0, str(Path(__file__).resolve().parent))
import flow_audit  # noqa: E402
from onvizit_protocols import PackRegistry, SessionEngine

SEXES = ("kadin", "erkek")
POLICIES = ("no", "yes", "diabetic")
#: The "diabetic" policy: all-no, but a long-term illness and diabetes (C-MED's endokrinoloji hypo_now case).
DIABETIC = frozenset({"chronic_illness", "diabetes", "diabetes_known", "chronic_conditions"})


def _answer(pack: Any, item_id: str, sex: str, policy: str) -> Any:
    item = pack.items[item_id]
    if item_id == "sex" and item.kind == "single_choice":
        codes = [o.code for o in item.options]
        return sex if sex in codes else codes[0]
    if policy == "yes" and item.kind == "yes_no":
        return "yes"
    if policy == "diabetic" and item_id in DIABETIC:
        if item.kind == "yes_no":
            return "yes"
        if item.kind in ("single_choice", "multi_choice"):
            codes = [o.code for o in item.options]
            pick = next((c for c in codes if "diyabet" in c or "diabet" in c or "seker" in c), codes[0])
            return [pick] if item.kind == "multi_choice" else pick
    return flow_audit.answer(pack, item_id)


def first_asks(registry: PackRegistry, dept: str, sex: str, policy: str) -> dict[str, Any]:
    """{"asked": {item: first index}, "end": steps taken, "red": whether the replay ended in RED}."""
    engine, pack = SessionEngine(registry), registry.pack(dept)
    log = flow_audit.story(dept, flow_audit.COMPLAINTS.get(dept, "Birkaç gündür şikâyetim var"))
    asked: dict[str, int] = {}
    step, red = 0, False
    for step in range(200):  # noqa: B007
        state = engine.replay(log.events)
        if state.red is not None:
            red = True
            break
        if state.screen != "question":
            break
        item = engine.choose_next(state, None)
        if item is None:
            break
        asked.setdefault(item, step)
        log.add("question_presented", item_id=item, chosen_by="static")
        log.add("answer_recorded", item_id=item, value=_answer(pack, item, sex, policy), skipped=False)
    return {"asked": asked, "end": step, "red": red}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--packs", type=Path, default=Path(__file__).resolve().parents[1] / "content" / "packs")
    args = ap.parse_args(argv)
    reg = PackRegistry.load(args.packs)
    out = {
        f"{d.code}/{sex}/{policy}": first_asks(reg, d.code, sex, policy)
        for d in sorted(reg.departments(), key=lambda d: d.code)
        for sex in SEXES
        for policy in POLICIES
    }
    json.dump(out, sys.stdout, ensure_ascii=False, indent=0, sort_keys=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
