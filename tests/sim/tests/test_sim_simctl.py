"""simctl: run, replay, report; scripted, agent and pod modes; nothing of the old remote harness."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from sim import simctl
from sim.persona import load_personas

SIM = Path(__file__).resolve().parents[1]
REPO = SIM.parents[1]


def test_scripted_run_is_green_and_writes_logs_and_numbers(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    code = simctl.main(
        ["run", "--mode", "scripted", "--round", "t1", "--out", str(tmp_path), "--parallel", "4"]
    )
    printed = capsys.readouterr().out
    assert code == 0, printed
    summary = json.loads((tmp_path / "t1" / "summary.json").read_text(encoding="utf-8"))
    personas = load_personas()
    assert summary["round"] == "t1" and summary["mode"] == "scripted"
    assert summary["totals"]["personas"] == len(personas) == summary["totals"]["ok"]
    assert sorted(p["persona"] for p in summary["personas"]) == sorted(p.id for p in personas)
    assert len(list((tmp_path / "t1" / "logs").glob("*.json"))) == len(personas)
    # numbers only: nothing a persona says is in the summary or on the terminal
    said = [turn for p in personas for v in p.visits for turn in v.story]
    assert said and not any(
        turn in printed or turn in json.dumps(summary, ensure_ascii=False) for turn in said
    )
    assert not re.search(r"(?<!\d)\d{11}(?!\d)", printed + json.dumps(summary))


def test_run_can_pick_personas_and_fails_when_a_check_fails(tmp_path: Path) -> None:
    args = ["run", "--mode", "scripted", "--out", str(tmp_path), "--persona", "rest-chest-pain"]
    assert simctl.main([*args, "--round", "one"]) == 0
    assert simctl.main([*args, "--round", "two", "--fixture-defect", "leaks_red"]) == 1
    summary = json.loads((tmp_path / "two" / "summary.json").read_text(encoding="utf-8"))
    assert summary["personas"][0]["failed_checks"] == ["no_forbidden_payload_key"]


def test_replay_runs_the_checks_on_stored_logs(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    assert simctl.main(["replay", str(SIM / "fixtures/flow2-handbuilt.json")]) == 0
    assert simctl.main(["replay", str(SIM / "fixtures/flow1-recorded.json")]) == 1
    out = capsys.readouterr().out
    assert "no_repeated_question" in out and "ventolin" not in out


def test_replay_redrive_gives_the_same_log_shape(tmp_path: Path) -> None:
    args = ["run", "--mode", "scripted", "--out", str(tmp_path), "--persona", "followup-new-red-flag"]
    assert simctl.main([*args, "--round", "a"]) == 0
    log = tmp_path / "a" / "logs" / "followup-new-red-flag.json"
    assert simctl.main(["replay", str(log), "--redrive"]) == 0
    doc = json.loads(log.read_text(encoding="utf-8"))
    doc["events"] = [e for e in doc["events"] if e["k"] != "followups"]
    log.write_text(json.dumps(doc), encoding="utf-8")
    assert simctl.main(["replay", str(log), "--redrive"]) == 1


def test_report_renders_the_round_in_the_new_format(tmp_path: Path) -> None:
    assert simctl.main(["run", "--mode", "scripted", "--round", "t2", "--out", str(tmp_path)]) == 0
    target = tmp_path / "report.md"
    code = simctl.main(
        ["report", "--round", "t2", "--out", str(tmp_path), "--write", str(target), "--date", "2026-12-19"]
    )
    assert code == 0
    text = target.read_text(encoding="utf-8")
    for heading in (
        "## (a) Verdict",
        "## (b) Per-persona numbers",
        "## (c) Automatic checks",
        "## (d) Findings",
    ):
        assert heading in text
    for persona in load_personas():
        assert f"| {persona.id} |" in text
        assert not any(turn in text for v in persona.visits for turn in v.story)


def test_pod_mode_needs_an_address_and_identities_from_outside_the_repo(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    assert simctl.main(["run", "--mode", "pod", "--out", str(tmp_path)]) == 2
    assert "--booth-url" in capsys.readouterr().err
    inside = SIM / "personas" / "rest-chest-pain.yaml"
    code = simctl.main(
        [
            "run",
            "--mode",
            "pod",
            "--out",
            str(tmp_path),
            "--booth-url",
            "http://127.0.0.1:9",
            "--identities",
            str(inside),
        ]
    )
    assert code == 2
    assert "outside the repository" in capsys.readouterr().err


def test_agent_steps_drive_one_visit(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    from sim.harness import LocalStack

    personas = [p for p in load_personas() if p.id == "rest-chest-pain"]
    with LocalStack(personas, seed=3) as stack:
        base = [
            "--out",
            str(tmp_path),
            "--booth-url",
            stack.booth_url,
            "--stack-file",
            str(stack.write_file(tmp_path)),
        ]

        def step(*args: str) -> dict:
            capsys.readouterr()
            assert simctl.main(["agent", *args, *base]) == 0
            return json.loads(capsys.readouterr().out)

        seen = step("start", "p1", "--persona", "rest-chest-pain")
        assert seen["screen"] == "verify" and seen["shown"]["department"]
        seen = step("accept", "p1")
        assert seen["screen"] == "narrative" and seen["prompt"]
        seen = step("say", "p1", "dinlenirken göğsümde baskı var")
        seen = step("done", "p1")
        while seen["screen"] == "question":
            question = seen["question"]
            if not question["buttons"]:  # the open follow-up question: a tap-only reply is "skip"
                assert question["can_skip"]
                seen = step("tap", "p1", "skip")
                continue
            seen = step("tap", "p1", "yes" if question["item_id"] == "cp_rest_20min" else "no")
        assert seen["screen"] == "story"
        seen = step("story", "p1")
        assert seen["story"]["sentences"]
        seen = step("approve", "p1")
        assert seen["screen"] == "done"
        seen = step("finish", "p1")
        assert seen["ok"] is True and seen["numbers"]["red"] is True
        assert "red" not in json.dumps(step("view", "p1").get("state", {}))


def test_prompts_for_patient_agents_and_the_panel(capsys: pytest.CaptureFixture) -> None:
    assert simctl.main(["prompt", "patient", "--persona", "adult-child-for-parent", "--name", "p9"]) == 0
    brief = capsys.readouterr().out
    assert "agent start p9" in brief and "synthetic" in brief.lower()
    for reviewer in ("medical_officer", "ux_tester", "ml_reviewer"):
        assert simctl.main(["prompt", "panel", "--reviewer", reviewer, "--round", "f2-r1"]) == 0
        text = capsys.readouterr().out
        assert "finding.schema.json" in text and "Blocker" in text


def test_nothing_of_the_remote_harness_is_in_the_repo() -> None:
    banned = re.compile(
        r"aws |ssm |send-command|instance-id|\bi-0[0-9a-f]{8,}|docker exec|trycloudflare|ngrok|eu-central-1",
        re.IGNORECASE,
    )
    for path in SIM.rglob("*"):
        if (
            path.is_file()
            and path.suffix in {".py", ".md", ".yaml", ".json"}
            and path.name != Path(__file__).name
        ):
            if "out" in path.relative_to(SIM).parts:
                continue
            text = path.read_text(encoding="utf-8")
            assert not banned.search(text), path
            assert not re.search(r"(?<!\d)\d{11}(?!\d)", text), path


def test_agent_mode_writes_briefs_serves_and_collects(tmp_path: Path, capsys: pytest.CaptureFixture) -> None:
    args = ["run", "--mode", "agent", "--round", "ag", "--out", str(tmp_path), "--serve-seconds", "0"]
    assert simctl.main(args) == 1  # nobody finished a visit while it served
    out = capsys.readouterr().out
    assert "no finished log" in out
    briefs = sorted(p.stem for p in (tmp_path / "ag" / "briefs").glob("*.md"))
    assert briefs == sorted(p.id for p in load_personas())
    stack = json.loads((tmp_path / "ag" / "stack.json").read_text(encoding="utf-8"))
    assert stack["booth_url"].startswith("http://127.0.0.1:") and "tc" not in json.dumps(stack)


def test_serve_without_a_booth_prints_where_the_stand_ins_listen(
    tmp_path: Path, capsys: pytest.CaptureFixture
) -> None:
    assert simctl.main(["serve", "--no-booth", "--out", str(tmp_path), "--serve-seconds", "0"]) == 0
    printed = json.loads(capsys.readouterr().out)
    assert printed["booth_url"] is None
    assert printed["appointments_url"].startswith("http://127.0.0.1:")
    assert printed["model_url"].startswith("http://127.0.0.1:")


def test_scripted_and_pod_runs_against_an_instance_address(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The fixture booth stands where a local on-prem instance or the pod would be; no row access is set."""
    from sim.harness import LocalStack

    monkeypatch.delenv("ONVIZIT_SIM_PG", raising=False)
    personas = [p for p in load_personas() if p.id in {"rest-chest-pain", "wrong-number-typed"}]
    ids = [arg for p in personas for arg in ("--persona", p.id)]
    with LocalStack(personas, seed=11) as stack:
        common = ["--out", str(tmp_path), "--booth-url", stack.booth_url, *ids]
        stack_file = str(stack.write_file(tmp_path / "s"))
        assert (
            simctl.main(["run", "--mode", "scripted", "--round", "inst", "--stack-file", stack_file, *common])
            == 0
        )
        summary = json.loads((tmp_path / "inst" / "summary.json").read_text(encoding="utf-8"))
        assert summary["booth"] == "instance"
        # without row access the red checks say so; they are never counted as passed
        assert summary["checks"]["red_matches_oracle"] == {"pass": 0, "fail": 0, "not_checked": 2}
        assert summary["checks"]["followups_guarded_within_budget"]["not_checked"] == 2
        assert all(row["red"] is None for row in summary["personas"])

    with LocalStack(personas, seed=12) as stack:
        identities = {}
        for persona in personas:
            plan = stack.plan(persona.id)
            identities[persona.id] = {
                "tc": plan.tc,
                "other_tc": plan.other_tc,
                "appointments": [
                    {"appointment_id": t.appointment_id, "department": t.department_code}
                    for t in plan.targets
                ],
            }
        del identities["wrong-number-typed"]["other_tc"]
        outside = tmp_path / "identities.json"
        outside.write_text(json.dumps(identities), encoding="utf-8")
        common = ["--out", str(tmp_path), "--booth-url", stack.booth_url, *ids]
        assert (
            simctl.main(["run", "--mode", "pod", "--round", "pod", "--identities", str(outside), *common])
            == 0
        )
        summary = json.loads((tmp_path / "pod" / "summary.json").read_text(encoding="utf-8"))
        assert summary["mode"] == "pod" and [r["persona"] for r in summary["personas"]] == ["rest-chest-pain"]
        assert list(summary["skipped"]) == ["wrong-number-typed"]
        assert stack.plan("rest-chest-pain").tc not in json.dumps(summary)


def test_an_instance_run_skips_what_the_contract_has_not_built() -> None:
    """Changing one part of a filled row is fixture-only (onprem-v1 section 5.4): pod mode lists it as skipped."""
    kept, skipped = simctl.not_on_instance(load_personas())
    assert skipped == {"returning-changes-one-part": "changing_one_part_not_built"}
    assert "returning-changes-one-part" not in {p.id for p in kept}
