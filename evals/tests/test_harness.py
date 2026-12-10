"""Runner + optimiser orchestration against an OpenAI-compatible HTTP double (no live model)."""

from __future__ import annotations

import asyncio
import json
import re

import httpx
import pytest
import respx
from onvizit_evals import evaluate, optimise
from onvizit_evals.data import load_catalogues, load_extraction, load_ranker
from onvizit_inference.prompts import PROMPT_DIR

BASE = "https://llm.eval.invalid/v1"
ENV = {"base": BASE, "key": "k", "model": "Qwen/Qwen3-30B-A3B-Instruct-2507"}


def oracle(request: httpx.Request) -> httpx.Response:
    """Answers like a perfect model: gold facts for extraction, first acceptable id for the ranker."""
    body = json.loads(request.content)
    user = json.loads(body["messages"][1]["content"])
    structured = body.get("structured_outputs", {})
    if "choice" in structured:
        eligible = structured["choice"]
        case = next(c for c in load_ranker() if list(c.eligible) == eligible)
        content = case.acceptable[0]
    elif "pick" in structured.get("json", {}).get("properties", {}):
        eligible = structured["json"]["properties"]["pick"]["enum"]
        case = next(c for c in load_ranker() if list(c.eligible) == eligible)
        content = json.dumps(
            {
                "hypotheses": [{"label": "h0", "why_item_ids": []}, {"label": "h1", "why_item_ids": []}],
                "candidates": [
                    {"item_id": i, "discriminates": [0, 1] if i == case.acceptable[0] else [], "value": 0.5}
                    for i in eligible
                ],
                "pick": case.acceptable[0],
            }
        )
    elif "onayli_bilgiler" in user:
        facts = user["onayli_bilgiler"]
        content = json.dumps(
            {
                "sentences": [
                    {"item_ids": [f["item_id"]], "text": f"{f['label_tr']}: {f['value_tr']}."} for f in facts
                ]
            },
            ensure_ascii=False,
        )
    else:
        text = user["metin"]
        case = next(
            c for c in load_extraction() if re.sub(r"\[[^\]]+\]", "", c.text)[:12] in text or c.text in text
        )
        content = json.dumps(
            {
                "facts": [{"item_id": f.item_id, "value": f.value, "quote": f.quote} for f in case.expected],
                "yellow_review_candidates": [],
            },
            ensure_ascii=False,
        )
    return httpx.Response(
        200,
        json={
            "model": body["model"],
            "choices": [{"message": {"content": content}, "finish_reason": "stop"}],
        },
    )


def inventor(request: httpx.Request) -> httpx.Response:
    """A careless model: the gold facts plus every trap (values the patient never stated)."""
    user = json.loads(json.loads(request.content)["messages"][1]["content"])
    case = next(c for c in load_extraction() if c.text == user["metin"])
    facts = [*case.expected, *case.traps]
    content = json.dumps(
        {
            "facts": [{"item_id": f.item_id, "value": f.value, "quote": f.quote} for f in facts],
            "yellow_review_candidates": [],
        },
        ensure_ascii=False,
    )
    return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": content}}]})


def test_invented_values_never_reach_the_patient():
    from onvizit_evals.runner import eval_settings, make_client, make_deps, run_extraction

    cases = [c for c in load_extraction() if c.traps]

    async def run():
        settings = eval_settings(ENV["base"], ENV["key"], ENV["model"])
        async with make_client(settings) as client:
            return await run_extraction(make_deps(settings, client), cases)

    with respx.mock() as router:
        router.post(f"{BASE}/chat/completions").mock(side_effect=inventor)
        score, details = asyncio.run(run())
    assert score.item.precision == 1.0 and score.item.recall == 1.0
    traps = {(c.id, t.item_id, json.dumps(t.value)) for c in cases for t in c.traps}
    kept = {(d["id"], f["item_id"], json.dumps(f["value"])) for d in details for f in d["facts"]}
    assert not traps & kept


def test_baseline_evaluation_with_oracle(tmp_path):
    with respx.mock() as router:
        router.post(f"{BASE}/chat/completions").mock(side_effect=oracle)
        out = evaluate.main(ENV, results_dir=tmp_path)
    report = json.loads(out.read_text())
    assert report["extraction"]["n"] >= 60
    assert report["extraction"]["item"]["f1"] >= 0.97
    assert report["extraction"]["span_exact"]["f1"] >= 0.97
    assert report["ranker"]["accuracy"] == 1.0
    assert report["summary"]["validator_pass_rate"] == 1.0
    assert report["endpoint_host"] == "llm.eval.invalid"


def test_optimise_writes_prompt_and_results_only_when_improved(tmp_path):
    prompt_dir = tmp_path / "prompts"
    prompt_dir.mkdir()
    (prompt_dir / "ranker.v1.md").write_text((PROMPT_DIR / "ranker.v1.md").read_text())
    calls = {"n": 0}

    def wrong_first(request):
        calls["n"] += 1
        body = json.loads(request.content)
        system = body["messages"][0]["content"]
        if "OPTIMISED" in system:
            return oracle(request)
        eligible = body["structured_outputs"]["choice"]
        case = next(c for c in load_ranker() if list(c.eligible) == eligible)
        wrong = next(e for e in eligible if e not in case.acceptable)
        return httpx.Response(200, json={"model": "m", "choices": [{"message": {"content": wrong}}]})

    def stub_optimise(lane, optimizer, budget, text, train, val, catalogues, env, threads):
        assert lane == "ranker" and train and val and text.startswith("Sen")
        return text + "\nOPTIMISED"

    args = optimise.parse_args(["--lane", "ranker"])
    with respx.mock() as router:
        router.post(f"{BASE}/chat/completions").mock(side_effect=wrong_first)
        report = optimise.run(
            args, ENV, optimise_fn=stub_optimise, prompt_dir=prompt_dir, results_dir=tmp_path / "r"
        )
    assert report["improved"] is True
    assert report["before"]["accuracy"] == 0.0 and report["after"]["accuracy"] == 1.0
    assert (prompt_dir / "ranker.v2.md").read_text().strip().endswith("OPTIMISED")
    assert list((tmp_path / "r").glob("*-ranker.json"))

    with respx.mock() as router:
        router.post(f"{BASE}/chat/completions").mock(side_effect=oracle)
        report = optimise.run(
            args, ENV, optimise_fn=lambda *a: "worse", prompt_dir=prompt_dir, results_dir=tmp_path / "r"
        )
    assert report["improved"] is False and report["written_prompt"] is None


def test_feedback_functions():
    cat = load_catalogues()
    case = next(c for c in load_extraction() if c.id == "kar-02")
    perfect = json.dumps(
        {
            "facts": [{"item_id": f.item_id, "value": f.value, "quote": f.quote} for f in case.expected],
            "yellow_review_candidates": [],
        },
        ensure_ascii=False,
    )
    assert optimise.extraction_feedback(case, cat[case.department], perfect) == (1.0, "All facts correct.")
    wrong = json.dumps(
        {
            "facts": [
                {"item_id": "chest_pain", "value": "yes", "quote": "Göğüs ağrım yok"},
                {"item_id": "syncope", "value": "no", "quote": "nowhere"},
                {"item_id": "dyspnea", "value": "yes", "quote": "çarpıntı"},
            ],
            "yellow_review_candidates": [],
        },
        ensure_ascii=False,
    )
    score, feedback = optimise.extraction_feedback(case, cat[case.department], wrong)
    assert score < 1 and "WRONG VALUE chest_pain" in feedback and "MISSED palpitations" in feedback
    assert "EXTRA dyspnea" in feedback and "DROPPED" in feedback
    assert optimise.extraction_feedback(case, cat[case.department], "nope")[0] == 0.0
    rk = load_ranker()[0]
    assert optimise.ranker_feedback(rk, rk.acceptable[0]) == (1.0, "Good choice.")
    assert "not an eligible id" in optimise.ranker_feedback(rk, "xyz")[1]
    bad = next(e for e in rk.eligible if e not in rk.acceptable)
    assert "better next questions" in optimise.ranker_feedback(rk, bad)[1]
    assert optimise.ranker_feedback(rk, json.dumps({"pick": rk.acceptable[0]}))[0] == 1.0


def test_dspy_programs_and_metric_shape():
    dspy = pytest.importorskip("dspy")  # optional: only the optimiser needs it

    cat = load_catalogues()
    prog = optimise.build_extraction_program(dspy, "talimat")
    assert prog.signature.instructions == "talimat"
    assert optimise.build_ranker_program(dspy, "x").signature.instructions == "x"
    cases = load_extraction()[:2]
    examples = optimise.extraction_examples(dspy, cases, cat)
    assert set(examples[0].inputs().keys()) == {"bolum", "katalog", "metin"}
    rk = optimise.ranker_examples(dspy, load_ranker()[:1])
    assert set(rk[0].inputs().keys()) == {"uygun_sorular", "baglam"}
    metric = optimise.make_metric(dspy, "extraction", {c.id: c for c in cases}, cat)
    result = metric(examples[0], dspy.Prediction(cikti="{}"))
    assert result.score == 0.0 and isinstance(result.feedback, str)
    rmetric = optimise.make_metric(dspy, "ranker", {c.id: c for c in load_ranker()}, cat)
    assert rmetric(rk[0], dspy.Prediction(secim=load_ranker()[0].acceptable[0])).score == 1.0
    lm = optimise.lm_from_env(dspy, "REFLECTION_UNSET", {"base": BASE, "key": "k", "model": "m"}, 1.0, 100)
    assert lm.model == "openai/m"


def test_env_from_os(monkeypatch):
    import pytest

    monkeypatch.delenv("ONVIZIT_LLM_BASE_URL", raising=False)
    with pytest.raises(SystemExit):
        optimise.env_from_os()
    monkeypatch.setenv("ONVIZIT_LLM_BASE_URL", "https://x.example/v1/")
    assert optimise.env_from_os()["base"] == "https://x.example/v1"
