"""``onvizitctl eval --lane`` (RB-40) against a fake model server: a local OpenAI-compatible endpoint that
proposes nothing, so every score is fixed."""

from __future__ import annotations

import json
import threading
from collections.abc import Iterator
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from onvizit_ctl import acceptance, cli, lane_eval

ROOT = lane_eval.evals_dir(Path("/nonexistent"))  # the checkout's evals/


class _Blank(BaseHTTPRequestHandler):
    """Every chat completion: the schema's required keys, empty."""

    def do_POST(self) -> None:  # noqa: N802 - the http.server hook
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        schema = ((body.get("response_format") or {}).get("json_schema") or {}).get("schema") or {}
        props = schema.get("properties", {})
        content = {
            k: [] if props.get(k, {}).get("type") == "array" else None for k in schema.get("required", [])
        }
        out = json.dumps({"model": "m", "choices": [{"message": {"content": json.dumps(content)}}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *_: Any) -> None:
        pass


@pytest.fixture(scope="module")
def model_env() -> Iterator[dict[str, str]]:
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Blank)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield {"ONVIZIT_LLM_BASE_URL": f"http://127.0.0.1:{server.server_port}/v1", "ONVIZIT_LLM_MODEL": "m"}
    server.shutdown()


@pytest.fixture
def loose(tmp_path: Path) -> Path:
    path = tmp_path / "thresholds.yaml"
    path.write_text(
        (ROOT / "thresholds.yaml").read_text().replace("accepted_rate: {min: 0.3}", "accepted_rate: {min: 0}")
    )
    return path


def test_a_lane_below_its_floor_exits_non_zero_and_the_table_says_why(model_env, loose: Path) -> None:
    code, doc = lane_eval.run("followup", model_env, ROOT)
    assert code == 1
    (run,) = doc["runs"]
    assert run["lane"] == "followup" and not run["passed"]
    text = lane_eval.table(doc)
    assert "FAIL  followup" in text and "FAIL  accepted_rate" in text and text.endswith("eval: FAIL\n")
    assert "ok    guard_escapes" in text  # the deterministic floor holds without a model
    code, doc = lane_eval.run("followup", model_env, ROOT, loose)
    assert code == 0 and lane_eval.table(doc).endswith("eval: PASS\n")
    assert acceptance.eval_code(doc["runs"][0]) == "within_thresholds"


def test_the_command_prints_the_table_stores_the_run_and_exits_on_fail(
    tree, capsys, monkeypatch: pytest.MonkeyPatch, model_env, loose: Path
) -> None:
    path = tree()
    stored: list[dict[str, Any]] = []
    monkeypatch.setattr(cli, "_process_env", lambda cfg, name, secrets: dict(model_env))
    monkeypatch.setattr(lane_eval, "record", lambda argv_for, env, doc: stored.append(doc) or True)
    code = cli.main(["--config", str(path), "eval", "--lane", "followup"])
    out = capsys.readouterr().out
    assert code == 1 and "FAIL  accepted_rate" in out
    assert stored and stored[0]["runs"][0]["lane"] == "followup"
    assert "Ağrınız" not in json.dumps(stored, ensure_ascii=False)  # never dataset text
    code = cli.main(
        ["--config", str(path), "eval", "--lane", "followup", "--thresholds", str(loose), "--json"]
    )
    assert code == 0 and json.loads(capsys.readouterr().out)["runs"][0]["passed"] is True


def test_a_run_that_cannot_start_is_exit_two(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree()
    monkeypatch.setattr(cli, "_process_env", lambda cfg, name, secrets: {})
    assert cli.main(["--config", str(path), "eval", "--lane", "followup"]) == 2
    assert "eval:" in capsys.readouterr().err


def test_acceptance_adds_one_row_per_lane_with_evals(tree, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    path = tree()
    runs = [
        {"lane": "extraction", "passed": False, "metrics": [{"metric": "item_f1", "passed": False}]},
        {"lane": "followup", "passed": True, "metrics": [{"metric": "guard_escapes", "passed": True}]},
    ]
    monkeypatch.setattr(acceptance, "run", lambda cfg, identities, check: [acceptance.Row("x", True, "ok")])
    monkeypatch.setattr(cli, "_lane_runs", lambda cfg, lane, thresholds: (1, {"runs": runs}))
    code = cli.main(["--config", str(path), "acceptance", "--identities", str(_ids(path.parent)), "--evals"])
    out = capsys.readouterr().out
    assert code == 1
    assert "FAIL  eval extraction  below:item_f1" in out and "PASS  eval followup" in out


def _ids(folder: Path) -> Path:
    path = folder / "ids.json"
    path.write_text(json.dumps({"t1": {"tc": "10000000146"}}))
    return path


def test_acceptance_stores_its_run_for_the_panel_names_and_codes_only(
    tree, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Issue 396: every acceptance run lands on the admin panel's "Test ve kabul" (onvizit-admin acceptance
    record): kind, kit, phase, times and each row's name, pass/fail and code; never a number."""
    path = tree()
    stored: list[dict] = []
    monkeypatch.setattr(
        acceptance,
        "run",
        lambda cfg, identities, check: [
            acceptance.Row("interview t1", False, "lookup_failed"),
            acceptance.Row("process.api", True, "ok"),
        ],
    )
    # The voices-by-sex row (owner decision 164) is appended after the run; it is stored like the others.
    monkeypatch.setattr(
        acceptance, "voice_row", lambda argv_for, env: acceptance.Row("voices by sex", True, "match")
    )
    monkeypatch.setattr(acceptance, "record", lambda argv_for, env, doc: stored.append(doc) or True)
    code = cli.main(["--config", str(path), "acceptance", "--identities", str(_ids(path.parent))])
    capsys.readouterr()
    assert code == 1 and len(stored) == 1
    doc = stored[0]
    assert doc["schema"] == "onvizit.acceptance_run/1" and doc["kind"] == "acceptance"
    assert doc["rows"] == [
        {"name": "interview t1", "ok": False, "code": "lookup_failed"},
        {"name": "process.api", "ok": True, "code": "ok"},
        {"name": "voices by sex", "ok": True, "code": "match"},
    ]
    assert doc["started_at"].endswith("Z") and doc["finished_at"].endswith("Z")
    assert "10000000146" not in json.dumps(doc)
