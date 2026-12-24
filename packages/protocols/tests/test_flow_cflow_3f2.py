"""C-FLOW (kit 3f.2; owner: "the whole flow must make sense and follow a clear pattern"): every department,
replayed with a typical patient, asks in one pattern. The safety band first (red flags, the "Önemli
belirtiler" section, RED-rule inputs and the gates in front of them, as before), then the complaint (onset,
the onset number next to it, severity, the complaint's own questions, the pain block), then the department's
own questions, then the health history, the medicines and the allergies, the history block last. No question
asked twice, no two onset numbers, no third severity scale. Ordering and one optional skip only."""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.engine import _severity_worst_read
from onvizit_protocols.frontier import HISTORY_BLOCK, flow_phase, safety_band

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))
import flow_audit  # noqa: E402

REG = PackRegistry.load(REPO_PACKS)
DEPTS = sorted(d.code for d in REG.departments())


@pytest.fixture(scope="module")
def replays() -> dict[str, list[str]]:
    return {
        d: flow_audit.replay(REG, d, flow_audit.COMPLAINTS.get(d, "Birkaç gündür şikâyetim var"))[0]
        for d in DEPTS
    }


def _pain(pack, item_id: str) -> bool:
    return flow_phase(pack, item_id) == (1, 3)


def _rank(pack, item_id: str) -> tuple[int, int]:
    if safety_band(pack, item_id):
        return (0, 0)
    if item_id in HISTORY_BLOCK or any(item_id in row.items and row.when.answered for row in pack.order_last):
        return (4, 0)
    return flow_phase(pack, item_id)


@pytest.mark.parametrize("dept", DEPTS)
def test_the_pattern_holds_and_nothing_is_asked_twice(replays: dict[str, list[str]], dept: str) -> None:
    pack, asked = REG.pack(dept), replays[dept]
    assert asked and len(asked) == len(set(asked)), asked
    # outside the safety band the phase never goes back: complaint, department, history, history block (a
    # gate or RED-rule input opened by an answer is asked as soon as it opens, wherever that is)
    # Optional (T2) questions keep their old order at the end (the budget keeps the same ones).
    plain = [i for i in asked if not safety_band(pack, i) and (pack.items[i].tier != "T2" or _pain(pack, i))]
    bands = [_rank(pack, i)[0] for i in plain]
    assert bands == sorted(bands), list(zip(plain, bands, strict=True))
    # every red flag asked comes before every question outside the safety band
    reds = [n for n, i in enumerate(asked) if pack.items[i].red_flag]
    others = [n for n, i in enumerate(asked) if not safety_band(pack, i)]
    assert not reds or not others or max(reds) < min(others), asked


@pytest.mark.parametrize("dept", DEPTS)
def test_one_onset_number_next_to_the_onset_and_no_third_severity_scale(
    replays: dict[str, list[str]], dept: str
) -> None:
    pack, asked = REG.pack(dept), replays[dept]
    numbers = [i for i in asked if i in flow_audit.SAME_QUESTION[0][1]]
    assert len(numbers) <= 1, numbers
    if numbers and "onset" in asked:
        assert asked.index(numbers[0]) == asked.index("onset") + 1, asked
    if "pain_score" in asked and not _severity_worst_read(pack):
        assert "severity_worst" not in asked, asked
    assert len(flow_audit.SAME_QUESTION[1][1].intersection(asked)) <= 1, asked


def test_the_history_waits_for_the_complaint() -> None:
    """Kardiyoloji, the live visit's department: age, medicines and allergies are no longer asked between
    the onset and the chest questions; they open the history."""
    asked, pack, _ = flow_audit.replay(REG, "kardiyoloji", "İki gündür göğsümde baskı var")
    main = [
        (n, i)
        for n, i in enumerate(asked)
        if not safety_band(pack, i) and (pack.items[i].tier != "T2" or _pain(pack, i))
    ]
    hist = [n for n, i in main if flow_phase(pack, i)[0] == 3]
    complaint = [n for n, i in main if flow_phase(pack, i)[0] == 1]
    assert hist and complaint and max(complaint) < min(hist), asked
    # C-MED gate of 10600061: an item that gates a RED-rule input (medicines -> blood thinner) keeps its
    # safety-band place; only the history outside the band waits for the complaint.
    if not safety_band(pack, "current_medicines"):
        assert asked.index("current_medicines") > asked.index("pain_score"), asked


def test_the_worst_severity_stays_where_a_rule_reads_it() -> None:
    """Uroloji's colic rows (protection ``p_uro_colic_nausea``, staff line ``d_uncontrolled_colic``) read
    ``severity_worst``: there it is still asked after a pain score."""
    assert _severity_worst_read(REG.pack("uroloji")) == {"severity_worst"}
    asked = flow_audit.replay(REG, "uroloji", "Birkaç gündür şikâyetim var")[0]
    assert "pain_score" in asked and "severity_worst" in asked, asked
    assert not _severity_worst_read(REG.pack("kardiyoloji"))


def test_no_red_flag_moves_later() -> None:
    """The safety band is ordered as before C-FLOW (tier, red flags first, catalogue order); an optional (T2)
    predecessor that joined the band (C-MED gate) is ordered as T1 when a T0/T1 band item waits on it."""
    from onvizit_protocols.frontier import WARNING_SECTION, band_rank, static_order

    for dept in DEPTS:
        pack = REG.pack(dept)
        band = [i for i in pack.items if safety_band(pack, i)]
        old = sorted(
            band,
            key=lambda i: (
                band_rank(pack, i),
                0
                if pack.items[i].red_flag or getattr(pack.items[i], "section", None) == WARNING_SECTION
                else 1,
                pack.order_index(i),
            ),
        )
        new = static_order(pack, list(pack.items))
        assert new[: len(band)] == old, dept


def test_no_red_question_is_asked_later_than_on_base() -> None:
    """C-MED gate of 10600061: across every department x both sexes x all-no / all-yes, no red flag and no
    RED-rule input is first asked later than on base 9a58f4e9 (fixture made by scripts/flow_red_order.py on
    the base). Asked at the same step or sooner, or the replay ended (RED or done) no later than that step."""
    import json

    import flow_red_order

    from onvizit_protocols.frontier import red_rule_inputs

    base = json.loads((Path(__file__).parent / "fixtures" / "cflow_first_asks_9a58f4e9.json").read_text())
    late: list[str] = []
    for key, was in base.items():
        dept, sex, policy = key.split("/")
        pack = REG.pack(dept)
        watched = {i for i, item in pack.items.items() if item.red_flag} | set(red_rule_inputs(pack))
        now = flow_red_order.first_asks(REG, dept, sex, policy)
        for item, k in was["asked"].items():
            if item not in watched:
                continue
            n = now["asked"].get(item)
            if n is None and now["end"] <= k and (now["red"] or not was["red"]):
                continue
            if n is None or n > k:
                late.append(f"{key}: {item} {k} -> {n}")
    assert not late, "\n".join(late)
