"""Round numbers and the round report. Numbers only: no word a persona said and no identifier."""

from __future__ import annotations

import datetime as dt
from pathlib import Path
from typing import Any

import yaml

from sim import checks
from sim.driver import RunResult
from sim.persona import Persona

TEMPLATE = Path(__file__).resolve().parent / "panel" / "report-template.md"
SEVERITIES = ("Blocker", "Major", "Minor")


def round_summary(
    results: list[RunResult],
    personas: list[Persona],
    *,
    round_id: str,
    mode: str,
    booth: str,
    seed: int | None,
    skipped: dict[str, str] | None = None,
) -> dict[str, Any]:
    covers = {p.id: list(p.covers) for p in personas}
    rows = []
    tally = {check.id: {"pass": 0, "fail": 0, "not_checked": 0} for check in checks.CHECKS}
    for result in results:
        for outcome in result.checks:
            tally[outcome.id][outcome.status] += 1
        rows.append(
            {
                "persona": result.persona,
                "covers": covers.get(result.persona, []),
                "ok": result.ok,
                **result.numbers,
                "expectation_problems": result.expectation_problems,
                "error": result.error,
            }
        )
    rows.sort(key=lambda row: row["persona"])
    planted = sum(row["planted_errors"] for row in rows)
    return {
        "round": round_id,
        "mode": mode,
        "booth": booth,
        "seed": seed,
        "date": dt.date.today().isoformat(),
        "totals": {
            "personas": len(rows),
            "ok": sum(1 for row in rows if row["ok"]),
            "completed": sum(1 for row in rows if row["completed"]),
            "sessions": sum(row["sessions"] for row in rows),
            "questions": sum(row["questions"] for row in rows),
            "followups": sum(row["followups"] for row in rows),
            "planted_errors": planted,
            "planted_errors_caught": sum(row["planted_errors_caught"] for row in rows),
            "violations": sum(row["violations"] for row in rows),
        },
        "checks": tally,
        "skipped": skipped or {},
        "personas": rows,
    }


def _mark(value: Any) -> str:
    if value is None:
        return "n/a"
    if isinstance(value, bool):
        return "yes" if value else "no"
    return str(value)


def persona_table(summary: dict[str, Any]) -> str:
    head = (
        "| Persona | Completed | Sessions | Story turns | Questions | Follow-ups | Replays | Red | "
        "Red as expected | Failed checks | Time (ms) |\n|---|---|---|---|---|---|---|---|---|---|---|"
    )
    lines = [head]
    for row in summary["personas"]:
        cells = [
            row["persona"],
            _mark(row["completed"]),
            _mark(row["sessions"]),
            _mark(row["story_turns"]),
            _mark(row["questions"]),
            _mark(row["followups"]),
            _mark(row["replays"]),
            _mark(row["red"]),
            _mark(row["red_as_expected"]),
            ", ".join(row["failed_checks"]) or "none",
            _mark(row["duration_ms"]),
        ]
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def check_table(summary: dict[str, Any]) -> str:
    titles = {check.id: check.title for check in checks.CHECKS}
    lines = ["| Check | What it asserts | Pass | Fail | Not checked |", "|---|---|---|---|---|"]
    for check_id, counts in summary["checks"].items():
        lines.append(
            f"| `{check_id}` | {titles.get(check_id, '')} | {counts['pass']} | {counts['fail']} | "
            f"{counts['not_checked']} |"
        )
    return "\n".join(lines)


def findings_section(findings: list[dict[str, Any]]) -> str:
    if not findings:
        return "No findings were recorded for this round."
    parts = []
    for severity in SEVERITIES:
        chosen = [f for f in findings if f.get("severity") == severity]
        if not chosen:
            continue
        parts.append(f"### {severity}")
        for f in chosen:
            evidence = "; ".join(f"{kind}: `{value}`" for kind, value in (f.get("evidence") or {}).items())
            sign = " Needs owner sign-off." if f.get("needs_owner_signoff") else ""
            test = f" Regression test: `{f['regression_test']}`." if f.get("regression_test") else ""
            parts.append(
                f"**{f['id']}. {f['title']}** ({f['kind']}, {f['reviewer']}, {f['status']})\n"
                f"- Evidence: {evidence}\n- Fix: {' '.join(str(f['proposed_fix']).split())}{sign}{test}"
            )
    return "\n\n".join(parts)


def automatic_verdict(summary: dict[str, Any]) -> str:
    totals = summary["totals"]
    failing = [check_id for check_id, counts in summary["checks"].items() if counts["fail"]]
    unread = [check_id for check_id, counts in summary["checks"].items() if counts["not_checked"]]
    text = (
        f"{totals['ok']} of {totals['personas']} personas ran green ({totals['completed']} reached the "
        f'"işaretlendi" screen) in {totals["sessions"]} sessions with {totals["questions"]} signed questions '
        f"and {totals['followups']} follow-up questions."
    )
    text += " Failing checks: " + (", ".join(f"`{c}`" for c in failing) if failing else "none") + "."
    if unread:
        text += " Not checked in at least one log: " + ", ".join(f"`{c}`" for c in unread) + "."
    if totals["planted_errors"]:
        text += (
            f" Planted story errors: {totals['planted_errors']}, caught by the persona: "
            f"{totals['planted_errors_caught']}."
        )
    if summary.get("skipped"):
        text += " Skipped personas: " + ", ".join(sorted(summary["skipped"])) + "."
    return text


def load_findings(path: Path | None) -> dict[str, Any]:
    if path is None or not path.is_file():
        return {}
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    return doc if isinstance(doc, dict) else {}


def render(summary: dict[str, Any], findings_doc: dict[str, Any], *, date: str, commit: str) -> str:
    findings = [f for f in findings_doc.get("findings") or [] if isinstance(f, dict)]
    open_count = sum(1 for f in findings if f.get("status") == "open")
    values = {
        "round": summary["round"],
        "date": date,
        "commit": commit,
        "mode": summary["mode"],
        "booth": summary["booth"],
        "seed": _mark(summary.get("seed")),
        "panel_verdict": " ".join(
            str(findings_doc.get("verdict") or "No panel verdict was recorded.").split()
        ),
        "automatic_verdict": automatic_verdict(summary),
        "persona_table": persona_table(summary),
        "check_table": check_table(summary),
        "findings": findings_section(findings),
        "finding_count": str(len(findings)),
        "open_count": str(open_count),
    }
    text = TEMPLATE.read_text(encoding="utf-8")
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text
