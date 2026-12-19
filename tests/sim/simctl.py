#!/usr/bin/env python3
"""simctl: run, replay and report simulator rounds.

    simctl run --mode scripted                      persona files against the fixture booth and stand-ins
    simctl run --mode scripted --stack-file F --booth-url URL
                                                    persona files against a local on-prem instance that is
                                                    configured to use the stand-ins of ``simctl serve``
    simctl run --mode agent                         serve the stack for persona agents, then collect
    simctl run --mode pod --booth-url URL --identities FILE
                                                    persona files against the real endpoints (acceptance)
    simctl serve                                    stand-ins (and the fixture booth) in the foreground
    simctl agent <step> NAME ...                    one booth step for a persona agent
    simctl replay LOG... [--redrive]                run the checks on stored logs; re-drive and compare
    simctl report --round R --write PATH            the round report from the numbers and the findings file
    simctl prompt patient|panel ...                 the briefs for persona agents and the review panel

Everything printed is numbers, ids and check names. Logs with the synthetic transcripts go to the output
folder (default ``tests/sim/out``, git-ignored). Addresses are arguments; none is written in the repository.
The database DSN for the row checks is read from ``ONVIZIT_SIM_PG``.
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

if __package__ in (None, ""):  # run as a script: make the ``sim`` package importable
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sim import checks, report  # noqa: E402
from sim.driver import (  # noqa: E402
    IdentityPlan,
    Kiosk,
    KioskError,
    PersonaRunner,
    PlannedVisitTarget,
    RunEnv,
    RunResult,
    finish,
)
from sim.fixtures.booth_api import DEFECTS, TZ  # noqa: E402
from sim.harness import LocalStack, build_plans, context_phrases  # noqa: E402
from sim.persona import Persona, PersonaError, by_id  # noqa: E402
from sim.rows import FixtureRows, NoRows, RowReader, SqlRows  # noqa: E402
from sim.simlog import LogWriter  # noqa: E402

SIM = Path(__file__).resolve().parent
REPO = SIM.parents[1]
DEFAULT_OUT = SIM / "out"
MODES = ("scripted", "agent", "pod")
REVIEWERS = ("medical_officer", "ux_tester", "ml_reviewer")
DEFAULT_SEED = 20261219


class UsageError(Exception):
    """Wrong arguments; printed to stderr, exit code 2."""


# ── helpers ────────────────────────────────────────────────────────────────────────────────────────────


def say(doc: Any) -> None:
    print(json.dumps(doc, ensure_ascii=False))


def round_dir(args: argparse.Namespace) -> Path:
    folder = Path(args.out) / args.round
    (folder / "logs").mkdir(parents=True, exist_ok=True)
    return folder


def row_reader(booth_url: str, *, fixture: bool) -> RowReader:
    if fixture:
        return FixtureRows(booth_url)
    dsn = os.environ.get("ONVIZIT_SIM_PG")
    return SqlRows(dsn) if dsn else NoRows()


def write_round(folder: Path, results: list[RunResult], summary: dict[str, Any]) -> None:
    for result in results:
        path = folder / "logs" / f"{result.persona}.json"
        path.write_text(json.dumps(result.log, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")


def print_summary(summary: dict[str, Any]) -> None:
    print(f"round {summary['round']}  mode {summary['mode']}  booth {summary['booth']}")
    for row in summary["personas"]:
        state = "ok  " if row["ok"] else "FAIL"
        failed = ",".join(row["failed_checks"]) or "-"
        print(
            f"  {state} {row['persona']:<28} sessions {row['sessions']}  questions {row['questions']:>2}  "
            f"follow-ups {row['followups']}  red {report._mark(row['red']):<3}  failed checks {failed}"
        )
        for problem in row["expectation_problems"]:
            print(f"       expectation: {problem}")
        if row["error"]:
            print(f"       error: {row['error']}")
    totals = summary["totals"]
    print(f"  {totals['ok']}/{totals['personas']} personas ok, {totals['violations']} violation(s)")
    for persona, reason in sorted(summary["skipped"].items()):
        print(f"  skipped {persona}: {reason}")


def plans_from_stack_file(
    path: Path, personas: list[Persona]
) -> tuple[dict[str, IdentityPlan], dict[str, Any]]:
    """The identity plans of a running ``simctl serve``: generated again from its seed, never stored."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    served = by_id(doc["personas"])
    plans, _, _ = build_plans(served, seed=doc["seed"], on=dt.date.fromisoformat(doc["date"]))
    missing = [p.id for p in personas if p.id not in plans]
    if missing:
        raise UsageError(f"the running stack does not serve persona(s): {missing}")
    return plans, doc


def plans_from_identities(
    path: Path, personas: list[Persona]
) -> tuple[dict[str, IdentityPlan], dict[str, str]]:
    """Pod mode: who each persona is at the real appointment service. The file never enters the repository."""
    resolved = path.resolve()
    if resolved == REPO or REPO in resolved.parents:
        raise UsageError("the identities file must be kept outside the repository")
    if not resolved.is_file():
        raise UsageError(f"no identities file at {path}")
    doc = json.loads(resolved.read_text(encoding="utf-8"))
    plans: dict[str, IdentityPlan] = {}
    skipped: dict[str, str] = {}
    for persona in personas:
        entry = doc.get(persona.id)
        if not isinstance(entry, dict) or len(entry.get("appointments") or []) < len(persona.appointments):
            skipped[persona.id] = "no identity for this persona in the identities file"
            continue
        if any(v.wrong_number_first for v in persona.visits) and not entry.get("other_tc"):
            skipped[persona.id] = "needs a second identity (other_tc)"
            continue
        plans[persona.id] = IdentityPlan(
            tc=str(entry["tc"]),
            targets=tuple(
                PlannedVisitTarget(str(a["appointment_id"]), str(a.get("department") or planned.department))
                for a, planned in zip(entry["appointments"], persona.appointments, strict=False)
            ),
            other_tc=entry.get("other_tc"),
            context_phrases=tuple(
                p for a in persona.appointments for p in context_phrases(a.previous_context)
            ),
        )
    return plans, skipped


# ── run ────────────────────────────────────────────────────────────────────────────────────────────────


def run_envs(envs: list[RunEnv], parallel: int) -> list[RunResult]:
    with ThreadPoolExecutor(max_workers=max(1, parallel)) as pool:
        return list(pool.map(lambda env: PersonaRunner(env).run(), envs))


def not_on_instance(personas: list[Persona]) -> tuple[list[Persona], dict[str, str]]:
    """Personas a real on-prem API cannot run yet, with the reason: changing one part of a filled row is
    not built (docs/contracts/onprem-v1.md section 5.4), only the fixture booth plays it."""
    skipped = {
        p.id: "changing_one_part_not_built"
        for p in personas
        if any(v.on_existing == "reopen" for v in p.visits)
    }
    return [p for p in personas if p.id not in skipped], skipped


def cmd_run(args: argparse.Namespace) -> int:
    personas = by_id(args.persona)
    folder = round_dir(args)
    skipped: dict[str, str] = {}
    if args.mode == "agent":
        return run_agent_round(args, personas, folder)
    if args.mode == "pod":
        if not args.booth_url or not args.identities:
            raise UsageError("pod mode needs --booth-url and --identities (a file outside the repository)")
        if args.fixture_defect:
            raise UsageError("--fixture-defect belongs to the fixture booth only")
        personas, unbuilt = not_on_instance(personas)
        plans, skipped = plans_from_identities(Path(args.identities), personas)
        skipped |= unbuilt
        envs = [
            RunEnv(
                persona=p,
                plan=plans[p.id],
                booth_url=args.booth_url,
                rows=row_reader(args.booth_url, fixture=False),
                mode="pod",
                round_id=args.round,
                followup_budget=args.followup_budget,
                verify_tls=not args.insecure_tls,
            )
            for p in personas
            if p.id in plans
        ]
        results = run_envs(envs, args.parallel)
        booth, seed = "instance", None
    elif args.booth_url:
        if not args.stack_file:
            raise UsageError("--booth-url in scripted mode needs --stack-file from a running `simctl serve`")
        personas, skipped = not_on_instance(personas)
        plans, stack = plans_from_stack_file(Path(args.stack_file), personas)
        envs = [
            RunEnv(
                persona=p,
                plan=plans[p.id],
                booth_url=args.booth_url,
                rows=row_reader(args.booth_url, fixture=False),
                mode="scripted",
                round_id=args.round,
                followup_budget=args.followup_budget,
                verify_tls=not args.insecure_tls,
            )
            for p in personas
        ]
        results = run_envs(envs, args.parallel)
        booth, seed = "instance", stack["seed"]
    else:
        with LocalStack(
            personas,
            seed=args.seed,
            defects=set(args.fixture_defect or ()),
            followup_budget=args.followup_budget,
            round_id=args.round,
        ) as stack_:
            results = stack_.run_all(parallel=args.parallel)
            stack_.assert_ceilings_respected()
        booth, seed = "fixture", args.seed
    summary = report.round_summary(
        results, personas, round_id=args.round, mode=args.mode, booth=booth, seed=seed, skipped=skipped
    )
    write_round(folder, results, summary)
    print_summary(summary)
    return 0 if results and all(r.ok for r in results) else 1


def run_agent_round(args: argparse.Namespace, personas: list[Persona], folder: Path) -> int:
    """Serve the stack while persona agents take their steps, then collect what they finished."""
    briefs = folder / "briefs"
    briefs.mkdir(parents=True, exist_ok=True)
    for persona in personas:
        (briefs / f"{persona.id}.md").write_text(patient_brief(persona, persona.id), encoding="utf-8")
    with LocalStack(
        personas, seed=args.seed, followup_budget=args.followup_budget, round_id=args.round, mode="agent"
    ) as stack:
        path = stack.write_file(folder)
        print(f"agent round {args.round}: stack file {path}; briefs in {briefs}", flush=True)
        serve_until(args.serve_seconds)
    return collect(folder, personas, round_id=args.round, mode="agent", seed=args.seed)


def serve_until(seconds: float | None) -> None:
    try:
        if seconds is None:
            while True:
                time.sleep(3600)
        else:
            time.sleep(seconds)
    except KeyboardInterrupt:
        return


def collect(folder: Path, personas: list[Persona], *, round_id: str, mode: str, seed: int | None) -> int:
    """Build the round numbers from the logs that are in the round folder."""
    results = []
    skipped = {}
    for persona in personas:
        path = folder / "logs" / f"{persona.id}.json"
        if not path.is_file():
            skipped[persona.id] = "no finished log"
            continue
        doc = json.loads(path.read_text(encoding="utf-8"))
        outcome = checks.run_checks(doc)
        numbers = doc.get("numbers") or {}
        results.append(
            RunResult(
                persona.id,
                doc,
                outcome,
                numbers,
                bool(numbers.get("completed")),
                doc.get("expectation_problems") or [],
            )
        )
    summary = report.round_summary(
        results, personas, round_id=round_id, mode=mode, booth="fixture", seed=seed, skipped=skipped
    )
    (folder / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1), encoding="utf-8")
    print_summary(summary)
    return 0 if results and not skipped and all(r.ok for r in results) else 1


def cmd_serve(args: argparse.Namespace) -> int:
    personas = by_id(args.persona)
    folder = round_dir(args)
    with LocalStack(
        personas,
        seed=args.seed,
        followup_budget=args.followup_budget,
        round_id=args.round,
        mode="agent",
        with_booth=not args.no_booth,
    ) as stack:
        path = stack.write_file(folder)
        say({"stack_file": str(path), **json.loads(path.read_text(encoding="utf-8"))})
        sys.stdout.flush()
        serve_until(args.serve_seconds)
    return 0


# ── agent steps ────────────────────────────────────────────────────────────────────────────────────────


def cmd_agent(args: argparse.Namespace) -> int:
    stack_path = Path(args.stack_file) if args.stack_file else Path(args.out) / args.round / "stack.json"
    if not stack_path.is_file():
        raise UsageError(f"no stack file at {stack_path}: start `simctl serve` or `simctl run --mode agent`")
    stack = json.loads(stack_path.read_text(encoding="utf-8"))
    folder = Path(args.out) / stack["round"]
    state_path = folder / "agent" / f"{args.name}.json"
    state_path.parent.mkdir(parents=True, exist_ok=True)
    (folder / "logs").mkdir(parents=True, exist_ok=True)
    if args.step == "start" and not state_path.is_file():
        if not args.persona:
            raise UsageError("agent start needs --persona")
        state: dict[str, Any] = {"persona": args.persona[0], "kiosk": None, "log": None, "salt": None}
        state["started"] = time.time()
    elif state_path.is_file():
        state = json.loads(state_path.read_text(encoding="utf-8"))
    else:
        raise UsageError(f"no agent named {args.name}: call `agent start {args.name} --persona ID` first")
    persona = by_id([state["persona"]])[0]
    plans, _ = plans_from_stack_file(stack_path, [persona])
    booth_url = args.booth_url or stack.get("booth_url")
    if not booth_url:
        raise UsageError("the stack runs no fixture booth: pass --booth-url")
    fixture = args.booth_url is None or args.booth_url == stack.get("booth_url")
    reader = row_reader(booth_url, fixture=fixture)
    env = RunEnv(
        persona=persona,
        plan=plans[persona.id],
        booth_url=booth_url,
        rows=reader,
        planter=reader if isinstance(reader, FixtureRows) else None,
        mode="agent",
        round_id=stack["round"],
        followup_budget=stack["followup_budget"],
        verify_tls=not args.insecure_tls,
    )
    if state["log"] is None:
        log = LogWriter(
            persona=persona.id, mode="agent", round_id=stack["round"], followup_budget=env.followup_budget
        )
    else:
        log = LogWriter.resume(state["log"], bytes.fromhex(state["salt"]))
    kiosk = Kiosk(env, log, saved=state["kiosk"])
    out: dict[str, Any]
    try:
        out = agent_step(args, kiosk, env, log, state)
    except KioskError as exc:
        out = {"error": str(exc), **kiosk.view()}
    state.update(kiosk=kiosk.saved(), log=log.doc, salt=log.refs.salt.hex())
    state_path.write_text(json.dumps(state, ensure_ascii=False), encoding="utf-8")
    say(out)
    return 0 if "error" not in out else 1


def agent_step(
    args: argparse.Namespace, kiosk: Kiosk, env: RunEnv, log: LogWriter, state: dict[str, Any]
) -> dict[str, Any]:
    step = args.step
    words = " ".join(args.words or [])
    if step == "start":
        shown = kiosk.type_number(own=not args.other_number)
        return {"screen": "verify", "shown": shown[0], "appointments": shown}
    if step == "reject":
        kiosk.reject()
        return {"screen": "tc_entry"}
    if step == "accept":
        on_existing = "restart" if args.restart else ("reopen" if args.reopen else None)
        kiosk.accept(args.appointment, input_mode=args.input, on_existing=on_existing, section=args.reopen)
    elif step == "say":
        kiosk.say(words)
    elif step == "tap":
        kiosk.tap(words)
    elif step == "done":
        kiosk.done_talking()
    elif step == "confirm":
        kiosk.confirm(tuple(args.words or ()))
    elif step == "story":
        review = next((v.story_review for v in env.persona.visits if v.story_review), None)
        if review is not None and kiosk.planted is None:
            kiosk.plant_error(review.plant)  # harness step: the agent is not told which sentence it is
        kiosk.read_story()
    elif step == "fix":
        index, _, correction = words.partition(" ")
        kiosk.fix_story(int(index), correction)
    elif step == "approve":
        kiosk.approve()
    elif step == "finish":
        result = finish(env, log, started=time.monotonic() - (time.time() - state["started"]))
        log.doc["numbers"] = result.numbers
        log.doc["expectation_problems"] = result.expectation_problems
        path = Path(args.out) / log.doc["round"] / "logs" / f"{env.persona.id}.json"
        path.write_text(json.dumps(log.doc, ensure_ascii=False, indent=1), encoding="utf-8")
        return {
            "ok": result.ok,
            "numbers": result.numbers,
            "expectation_problems": result.expectation_problems,
            "violations": [
                {"check": r.id, "event": v.event, "detail": v.detail}
                for r in result.checks
                for v in r.violations
            ],
        }
    elif step != "view":
        raise UsageError(f"unknown agent step {step}")
    if step == "view" and kiosk.client.session_id:
        kiosk.refresh()
    seen = kiosk.view()
    if kiosk.screen == "narrative":
        prompts = [e for e in log.doc["events"] if e["k"] == "prompt" and e["kind"] == "open"]
        seen["prompt"] = prompts[-1]["text"] if prompts else None
    if step == "view":
        return {"state": seen, **seen}
    return seen


# ── replay ─────────────────────────────────────────────────────────────────────────────────────────────


def shape(log: dict[str, Any]) -> list[tuple[Any, ...]]:
    """What must be equal when the same persona is driven again: the order of events and their values."""
    fields = ("item_id", "source", "kind", "told", "replay", "value", "via", "intent", "screen", "status")
    out = []
    for event in log["events"]:
        row: list[Any] = [event["k"], *(event.get(name) for name in fields)]
        if event["k"] == "rows" and event.get("rows") is not None:
            row.append(tuple((r["status"], r["revision"], r["red"]) for r in event["rows"]))
        if event["k"] == "followups":
            row.append(tuple((i["id"], i["guard"]) for i in event.get("items") or []))
        out.append(tuple(row))
    return out


def cmd_replay(args: argparse.Namespace) -> int:
    failed = False
    for name in args.logs:
        log = json.loads(Path(name).read_text(encoding="utf-8"))
        print(
            f"{Path(name).name}: persona {log.get('persona')}, flow {log.get('flow')}, "
            f"{len(log['events'])} events"
        )
        for result in checks.run_checks(log):
            note = f" ({result.reason})" if result.reason else ""
            print(f"  {result.status:<11} {result.id}{note}")
            for violation in result.violations:
                print(f"      event {violation.event}: {violation.detail}")
            failed = failed or result.status == "fail"
        if args.redrive:
            persona = by_id([log["persona"]])[0]
            with LocalStack(
                [persona], seed=args.seed, followup_budget=int(log.get("followup_budget") or 0)
            ) as stack:
                again = PersonaRunner(stack.env(persona)).run()
            same = shape(again.log) == shape(log)
            print(f"  re-drive: {'same' if same else 'DIFFERENT'} shape ({len(again.log['events'])} events)")
            failed = failed or not same
    return 1 if failed else 0


# ── report and prompts ─────────────────────────────────────────────────────────────────────────────────


def current_commit() -> str:
    done = subprocess.run(  # noqa: S603 - fixed arguments, no shell
        ["git", "-C", str(REPO), "rev-parse", "--short", "HEAD"],  # noqa: S607
        capture_output=True,
        text=True,
        check=False,
    )
    return done.stdout.strip() or "unknown"


def cmd_report(args: argparse.Namespace) -> int:
    path = Path(args.out) / args.round / "summary.json"
    if not path.is_file():
        raise UsageError(f"no numbers for round {args.round}: run it first ({path} is missing)")
    summary = json.loads(path.read_text(encoding="utf-8"))
    findings_path = (
        Path(args.findings) if args.findings else REPO / "docs/review/findings" / f"{args.round}.yaml"
    )
    text = report.render(
        summary,
        report.load_findings(findings_path),
        date=args.date or dt.datetime.now(TZ).date().isoformat(),
        commit=args.commit or current_commit(),
    )
    if args.write:
        Path(args.write).write_text(text, encoding="utf-8")
        print(f"wrote {args.write}")
    else:
        print(text)
    return 0


def patient_brief(persona: Persona, name: str) -> str:
    respondent = {
        "self": "the patient",
        "adult_child": "an adult child answering for an elderly parent",
        "parent": "a parent answering for a child",
    }[persona.respondent]
    text = (SIM / "panel" / "patient-agent.md").read_text(encoding="utf-8")
    values = {
        "who": persona.who,
        "respondent": respondent,
        "persona": persona.id,
        "name": name,
        "simctl": "uv run python tests/sim/simctl.py",
    }
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    return text


def cmd_prompt(args: argparse.Namespace) -> int:
    if args.what == "patient":
        if not args.persona:
            raise UsageError("prompt patient needs --persona")
        persona = by_id(args.persona)[0]
        print(patient_brief(persona, args.name or persona.id))
        return 0
    if args.reviewer not in REVIEWERS:
        raise UsageError(f"--reviewer must be one of {', '.join(REVIEWERS)}")
    folder = Path(args.out) / args.round
    text = (SIM / "panel" / f"{args.reviewer}.md").read_text(encoding="utf-8")
    values = {"round": args.round, "summary": str(folder / "summary.json"), "logs": str(folder / "logs")}
    for key, value in values.items():
        text = text.replace("{{" + key + "}}", value)
    print(text)
    return 0


# ── command line ───────────────────────────────────────────────────────────────────────────────────────


def parser() -> argparse.ArgumentParser:
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--out", default=str(DEFAULT_OUT), help="output folder (git-ignored)")
    common.add_argument("--round", default="local", help="round id, for example f2-r1")
    common.add_argument("--persona", action="append", help="persona id; repeat for several; default all")
    common.add_argument("--seed", type=int, default=DEFAULT_SEED, help="seed of the generated identities")
    common.add_argument(
        "--followup-budget", type=int, default=3, help="followup.max_per_session of the booth"
    )
    common.add_argument("--booth-url", help="address of the booth gateway, for example http://127.0.0.1:8443")
    common.add_argument("--stack-file", help="stack.json written by `simctl serve`")
    common.add_argument(
        "--insecure-tls", action="store_true", help="accept the pod's self-signed certificate"
    )
    common.add_argument("--serve-seconds", type=float, default=None, help="stop serving after this long")

    top = argparse.ArgumentParser(
        prog="simctl", description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    sub = top.add_subparsers(dest="command", required=True)

    run = sub.add_parser("run", parents=[common], help="run a round")
    run.add_argument("--mode", choices=MODES, default="scripted")
    run.add_argument("--parallel", type=int, default=1, help="personas in flight at once")
    run.add_argument(
        "--identities", help="pod mode: JSON file outside the repository, persona id to identity"
    )
    run.add_argument(
        "--fixture-defect", action="append", choices=sorted(DEFECTS), help="break the fixture booth"
    )
    run.set_defaults(handler=cmd_run)

    serve = sub.add_parser(
        "serve", parents=[common], help="stand-ins and the fixture booth in the foreground"
    )
    serve.add_argument("--no-booth", action="store_true", help="stand-ins only, for a local on-prem instance")
    serve.set_defaults(handler=cmd_serve)

    agent = sub.add_parser("agent", parents=[common], help="one booth step for a persona agent")
    agent.add_argument(
        "step",
        choices=[
            "start",
            "accept",
            "reject",
            "say",
            "tap",
            "done",
            "view",
            "confirm",
            "story",
            "fix",
            "approve",
            "finish",
        ],
    )
    agent.add_argument("name", help="a label for this agent's visit")
    agent.add_argument("words", nargs="*", help="what is said, the button, or `<i> <correction>` for fix")
    agent.add_argument("--other-number", action="store_true", help="start: type the other person's number")
    agent.add_argument("--appointment", type=int, default=0)
    agent.add_argument("--input", choices=["typed", "tap", "voice"], default="typed")
    agent.add_argument("--restart", action="store_true")
    agent.add_argument("--reopen", metavar="SECTION")
    agent.set_defaults(handler=cmd_agent)

    replay = sub.add_parser("replay", help="run the checks on stored logs")
    replay.add_argument("logs", nargs="+")
    replay.add_argument(
        "--redrive", action="store_true", help="drive the persona again and compare the shape"
    )
    replay.add_argument("--seed", type=int, default=DEFAULT_SEED)
    replay.set_defaults(handler=cmd_replay)

    rep = sub.add_parser("report", parents=[common], help="render the round report")
    rep.add_argument("--write", help="write the report to this path instead of printing it")
    rep.add_argument("--findings", help="findings file; default docs/review/findings/<round>.yaml")
    rep.add_argument("--date")
    rep.add_argument("--commit")
    rep.set_defaults(handler=cmd_report)

    prompt = sub.add_parser("prompt", parents=[common], help="briefs for persona agents and the panel")
    prompt.add_argument("what", choices=["patient", "panel"])
    prompt.add_argument("--name", help="patient: label of the agent's visit")
    prompt.add_argument("--reviewer", help="panel: " + ", ".join(REVIEWERS))
    prompt.set_defaults(handler=cmd_prompt)
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        return int(args.handler(args))
    except (UsageError, PersonaError) as exc:
        print(f"simctl: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
