"""``onvizitctl latency-sim``: the booth's wait per step, measured as a kiosk sees it, split by cause.

Each visit is driven exactly as ``onvizitctl acceptance`` drives it (T.C. → appointment → consent → story →
every question → end check → the story read back → done, with the same fixed, plain answers), with a pause
of ``think_s`` after every screen, as a patient reads it (the end check, which lists every told fact, four
times that unless ``confirm_s`` says otherwise). For every step it logs:

* ``next_s``: the answer submitted → the next screen ready (the booth's answer; at the end of the questions
  this includes the wait for the story);
* ``audio_s``: the answer submitted → the next question's audio ready: its pre-rendered clip fetched, or its
  line spoken live (``POST /sessions/{id}/tts``); None for a screen with no question;
* ``causes``: where that time went, from the booth's ``Server-Timing`` header (``step_timing.py`` in the api):
  ``planner``, ``extraction``, ``judge`` (the note and the story: a draft and the judge), ``tts``, ``db`` and
  ``other`` (the booth's own work, the network, and model lanes not named here).

The report: p50/p90/p95/p99 of both waits per department (the label of the identity) and over all, the share
over 1 s, and the time per cause. Nothing about a person is printed or written: labels, screens, closed lane
names and seconds only. Standard library only.
"""

from __future__ import annotations

import json
import math
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from typing import Any

from onvizit_ctl import acceptance

CAUSES = ("planner", "extraction", "judge", "tts", "db", "other")
#: ``Server-Timing`` names (``lane-<lane>``, ``prefetch-<lane>``) → cause.
LANE_CAUSE = {
    "planner": "planner",
    "ranker": "planner",
    "ranker_plan": "planner",
    "followup": "planner",
    "context_questions": "planner",
    "context_flags": "planner",
    "extraction": "extraction",
    "interpret": "extraction",
    "list_name": "extraction",
    "note": "judge",
    "story": "judge",
    "red_check": "judge",
    "summary": "judge",
}
SLOW_S = 1.0


@dataclass
class Step:
    department: str
    visit: int
    n: int
    #: What the patient answered: ``consent``, ``narrative``, ``narrative_done``, ``question``, ``confirm``,
    #: ``story``, ``story_decision``, ...
    answered: str
    next_s: float
    audio_s: float | None
    causes: dict[str, float] = field(default_factory=dict)
    #: The booth's own ``Server-Timing`` names and milliseconds (``lane-story``, ``prefetch-story``, ...).
    timing_ms: dict[str, float] = field(default_factory=dict)


def causes_of(total_s: float, timing_ms: dict[str, float]) -> dict[str, float]:
    """Seconds per cause of one step from its ``Server-Timing`` durations; ``other`` is what is left."""
    out = dict.fromkeys(CAUSES, 0.0)
    for name, ms in timing_ms.items():
        kind, _, lane = name.partition("-")
        if name == "tts":
            out["tts"] += ms / 1000
        elif name == "db":
            out["db"] += ms / 1000
        elif kind in ("lane", "prefetch") and lane in LANE_CAUSE:
            out[LANE_CAUSE[lane]] += ms / 1000
    # Lanes asked side by side (the note and the story) overlap: their waits are scaled to the step.
    model = out["planner"] + out["extraction"] + out["judge"]
    room = max(0.0, total_s - out["tts"] - out["db"])
    if model > room > 0:
        for cause in ("planner", "extraction", "judge"):
            out[cause] *= room / model
    named = sum(v for k, v in out.items() if k != "other")
    out["other"] = max(0.0, total_s - named)
    return {k: round(v, 4) for k, v in out.items()}


class Recorder:
    """The ``observe`` hook of :func:`acceptance.interview`: one :class:`Step` per screen."""

    def __init__(
        self,
        booth: acceptance.Booth,
        department: str,
        visit: int,
        think_s: float,
        steps: list[Step],
        sleep: Callable[[float], None] = time.sleep,
        fetch: Callable[[str], float | None] | None = None,
        confirm_s: float | None = None,
    ) -> None:
        self.booth, self.department, self.visit, self.think_s = booth, department, visit, think_s
        #: The end check lists every told fact: a patient reads it for longer (default four screens).
        self.confirm_s = 4 * think_s if confirm_s is None else confirm_s
        self.steps, self.sleep = steps, sleep
        self.fetch = fetch or self._fetch_clip
        self.sid: str | None = None
        self.n = 0

    def __call__(self, answered: str, state: Any) -> None:
        spent, timing = self.booth.take()
        if answered == "start":  # the booth's answer to the session start (``session_id`` and ``state``)
            self.sid = str(state.get("session_id") or "") or None if isinstance(state, dict) else None
            self.sleep(self.think_s)
            return
        if answered == "story" and self.steps and self.steps[-1].visit == self.visit:
            # The story is part of the step that ended the questions: the patient waits for it there.
            last = self.steps[-1]
            last.next_s = round(last.next_s + spent, 4)
            merged = causes_of(spent, timing)
            last.causes = {k: round(last.causes.get(k, 0.0) + merged[k], 4) for k in CAUSES}
            for name, ms in timing.items():
                last.timing_ms[name] = round(last.timing_ms.get(name, 0.0) + ms, 1)
            self.sleep(self.think_s)
            return
        self.n += 1
        audio = self._audio(state)
        _, audio_timing = self.booth.take()
        causes = causes_of(spent, timing)
        audio_s = None
        if audio is not None:
            audio_s = round(spent + audio, 4)
            causes["tts"] = round(causes["tts"] + causes_of(0.0, audio_timing)["tts"], 4)
        self.steps.append(
            Step(
                self.department,
                self.visit,
                self.n,
                answered,
                round(spent, 4),
                audio_s,
                causes,
                {k: round(v, 1) for k, v in timing.items()},
            )
        )
        on_confirm = isinstance(state, dict) and state.get("screen") == "confirm"
        self.sleep(self.confirm_s if on_confirm else self.think_s)

    def _audio(self, state: Any) -> float | None:
        question = state.get("question") if isinstance(state, dict) else None
        if not isinstance(question, dict) or not question.get("item_id"):
            return None
        clip = question.get("clip_url")
        if isinstance(clip, str) and clip.startswith("/"):
            fetched = self.fetch(clip)
            if fetched is not None:
                return fetched
        # No clip, or none to fetch: the kiosk has the line spoken live.
        text = question.get("text_tr")
        if not isinstance(text, str) or not text or self.sid is None:
            return None
        started = time.perf_counter()
        status, _ = self.booth.call("POST", f"/sessions/{self.sid}/tts", {"text_tr": text})
        return time.perf_counter() - started if status == 200 else None

    def _fetch_clip(self, clip: str) -> float | None:
        started = time.perf_counter()
        status, _ = self.booth.call("GET", clip.removeprefix("/api/v1"))
        return time.perf_counter() - started if status in (200, 206) else None


def run_visit(
    booth: acceptance.Booth,
    tc: str,
    department: str,
    visit: int,
    think_s: float,
    steps: list[Step],
    sleep: Callable[[float], None] = time.sleep,
    confirm_s: float | None = None,
) -> str:
    """One visit; its steps are appended to ``steps``. Returns where it ended (``done`` when it passed)."""
    recorder = Recorder(booth, department, visit, think_s, steps, sleep, confirm_s=confirm_s)
    _, code = acceptance.interview(booth, tc, observe=recorder)
    return code


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (``q`` in 0..1); None for no values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(0, math.ceil(q * len(ordered)) - 1)]


def _stats(values: list[float]) -> dict[str, Any]:
    return {
        "n": len(values),
        "p50": percentile(values, 0.50),
        "p75": percentile(values, 0.75),
        "p90": percentile(values, 0.90),
        "p95": percentile(values, 0.95),
        "p99": percentile(values, 0.99),
        "max": max(values) if values else None,
        "over_1s": round(sum(v > SLOW_S for v in values) / len(values), 4) if values else None,
    }


def summary(steps: list[Step], visits: dict[str, str], think_s: float) -> dict[str, Any]:
    """The report as data (``--json-out``): every step, and the percentiles per department and cause."""
    departments = sorted({s.department for s in steps})
    groups = {d: [s for s in steps if s.department == d] for d in departments} | {"all": steps}
    total = sum(s.next_s for s in steps) or 1.0
    causes = {}
    for cause in CAUSES:
        per_step = [s.causes.get(cause, 0.0) for s in steps]
        causes[cause] = {
            "seconds": round(sum(per_step), 3),
            "share": round(sum(per_step) / total, 4),
            "steps_over_100ms": sum(v > 0.1 for v in per_step),
            "p95_s": percentile(per_step, 0.95),
        }
    return {
        "schema": "onvizit.latency-sim/1",
        "think_s": think_s,
        "visits": visits,
        "by_department": {
            name: {
                "next": _stats([s.next_s for s in group]),
                "audio": _stats([s.audio_s for s in group if s.audio_s is not None]),
                "slowest": _slowest(group),
            }
            for name, group in groups.items()
        },
        "causes": causes,
        "steps": [asdict(s) for s in steps],
    }


def _slowest(steps: list[Step]) -> list[dict[str, Any]]:
    top = sorted(steps, key=lambda s: s.next_s, reverse=True)[:3]
    return [
        {
            "answered": s.answered,
            "next_s": s.next_s,
            "cause": max(CAUSES, key=lambda c: s.causes.get(c, 0.0)),
        }
        for s in top
    ]


def _fmt(value: float | None) -> str:
    return "-" if value is None else f"{value:.2f}"


def table(report: dict[str, Any]) -> str:
    """The report as text: the two waits per department, then the time per cause."""
    lines = [
        f"latency-sim: {len(report['steps'])} steps, {len(report['visits'])} visits, "
        f"think {report['think_s']} s",
        f"{'department':<14} {'wait':<6} {'n':>4} {'p50':>6} {'p75':>6} {'p90':>6} {'p95':>6} {'p99':>6} "
        f"{'max':>6} {'>1s':>5}",
    ]
    for name, block in report["by_department"].items():
        for wait in ("next", "audio"):
            st = block[wait]
            over = "-" if st["over_1s"] is None else f"{100 * st['over_1s']:.0f}%"
            lines.append(
                f"{name:<14} {wait:<6} {st['n']:>4} {_fmt(st['p50']):>6} {_fmt(st['p75']):>6} "
                f"{_fmt(st['p90']):>6} {_fmt(st['p95']):>6} {_fmt(st['p99']):>6} {_fmt(st['max']):>6} "
                f"{over:>5}"
            )
    lines.append(f"{'cause':<14} {'seconds':>8} {'share':>6} {'steps>0.1s':>10} {'p95_s':>6}")
    for cause, c in report["causes"].items():
        lines.append(
            f"{cause:<14} {c['seconds']:>8.2f} {100 * c['share']:>5.1f}% {c['steps_over_100ms']:>10} "
            f"{_fmt(c['p95_s']):>6}"
        )
    for name, code in report["visits"].items():
        lines.append(f"visit {name}: {code}")
    return "\n".join(lines) + "\n"


def step_lines(steps: list[Step]) -> str:
    """One line per step (``--steps``): department, visit, step, what was answered, both waits, causes."""
    out = []
    for s in steps:
        causes = " ".join(f"{k}={v:.2f}" for k, v in s.causes.items() if v >= 0.01)
        out.append(
            f"{s.department} v{s.visit} #{s.n:<3} {s.answered:<15} next={s.next_s:.2f}s "
            f"audio={_fmt(s.audio_s)}s {causes}"
        )
    return "\n".join(out) + ("\n" if out else "")


def run(
    booth_for: Callable[[], acceptance.Booth],
    identities: dict[str, dict[str, Any]],
    visits: int,
    think_s: float,
    sleep: Callable[[float], None] = time.sleep,
    confirm_s: float | None = None,
) -> dict[str, Any]:
    """``visits`` visits per identity (its label is the department column), one after another. A patient
    reads every screen ``think_s`` seconds, the end check ``confirm_s`` (default four times that)."""
    steps: list[Step] = []
    ended: dict[str, str] = {}
    for label, who in identities.items():
        for v in range(1, visits + 1):
            ended[f"{label}#{v}"] = run_visit(
                booth_for(), str(who.get("tc") or ""), label, v, think_s, steps, sleep, confirm_s
            )
    return summary(steps, ended, think_s)


def main_output(report: dict[str, Any], show_steps: bool, json_out: Any = None) -> int:
    if show_steps:
        print(step_lines([Step(**s) for s in report["steps"]]), end="")
    print(table(report), end="")
    if json_out is not None:
        json_out.write_text(json.dumps(report, indent=1), encoding="utf-8")
    return 0 if all(code == "done" for code in report["visits"].values()) else 1
