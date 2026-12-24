"""Site, kit 3c: ``onvizitctl eval`` stopped with "ONVIZIT_LLM_BASE_URL and ONVIZIT_LLM_MODEL are not set"
although the model was set in the runtime settings. The run now reads the endpoint as the speech service
does (``GET /internal/settings`` and ``/internal/secrets`` of services/api), the model guard included; an
``ONVIZIT_LLM_*`` given for the run wins. Fake api and model servers (respx); no live model."""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_evals import endpoint as ep
from onvizit_evals import lanes_eval as le
from test_lanes_eval import blank

API = "https://api.eval.invalid"
MODEL = "https://llm-settings.eval.invalid"
OTHER = "https://llm-env.eval.invalid/v1"
PANEL_KEY = "panel-key-not-for-printing"
SETTINGS = {
    "model.base_url": MODEL,
    "model.name": "name-from-settings",
    "model.api_style": "chat_completions",
    "model.thinking": "off",
    "model.extra_body": {"top_k": 20},
    "model.max_output": {"followup": 77},
}


@pytest.fixture
def pod(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The inference process's environment on the pod, with no model variable at all; loose thresholds."""
    for name in ("ONVIZIT_LLM_BASE_URL", "ONVIZIT_LLM_MODEL", "ONVIZIT_LLM_API_KEY", "ONVIZIT_LLM_PROVIDER"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.setenv("ONVIZIT_DEPLOYMENT", "onprem")
    monkeypatch.setenv("ONVIZIT_API_BASE_URL", API)
    monkeypatch.setenv("ONVIZIT_INTERNAL_TOKEN", "inference-token")
    monkeypatch.setenv(ep.GIVEN, "")
    loose = tmp_path / "t.yaml"
    loose.write_text(
        le.THRESHOLDS.read_text().replace("accepted_rate: {min: 0.3}", "accepted_rate: {min: 0}")
    )
    return loose


def serve(router: respx.Router, values: dict, base: str = MODEL + "/v1") -> respx.Route:
    router.get(f"{API}/internal/settings").mock(
        return_value=httpx.Response(200, json={"values": values, "changed": list(values), "version": 3})
    )
    router.get(f"{API}/internal/secrets").mock(
        return_value=httpx.Response(200, json={"values": {"model.api_key": PANEL_KEY}})
    )
    return router.post(f"{base}/chat/completions").mock(side_effect=blank)


def out_of(capsys: pytest.CaptureFixture[str]) -> tuple[dict, str]:
    captured = capsys.readouterr()
    return (json.loads(captured.out) if captured.out.strip() else {}), captured.err


def test_the_settings_alone_are_enough(pod: Path, capsys) -> None:
    with respx.mock(assert_all_called=False) as router:
        model = serve(router, SETTINGS)
        assert le.main(["--lane", "followup", "--thresholds", str(pod)]) == 0
    doc, err = out_of(capsys)
    assert doc["source"] == "settings" and doc["runs"][0]["telemetry"]["errors"] == 0
    assert model.called
    sent = [json.loads(c.request.content) for c in model.calls]
    assert {b["model"] for b in sent} == {"name-from-settings"}
    # Thinking off is sent as chat_template_kwargs.enable_thinking=false; the extra body and budget too.
    assert all(b["chat_template_kwargs"] == {"enable_thinking": False} for b in sent)
    assert all(b["top_k"] == 20 and b["max_tokens"] == 77 for b in sent)
    assert {c.request.headers["Authorization"] for c in model.calls} == {f"Bearer {PANEL_KEY}"}
    assert PANEL_KEY not in json.dumps(doc) + err


def test_a_variable_given_for_the_run_wins(pod: Path, capsys, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ONVIZIT_LLM_BASE_URL", OTHER)
    monkeypatch.setenv("ONVIZIT_LLM_MODEL", "name-from-env")
    monkeypatch.setenv(ep.GIVEN, "ONVIZIT_LLM_BASE_URL,ONVIZIT_LLM_MODEL")
    with respx.mock(assert_all_called=False) as router:
        settings_model = serve(router, SETTINGS)
        env_model = router.post(f"{OTHER}/chat/completions").mock(side_effect=blank)
        assert le.main(["--lane", "followup", "--thresholds", str(pod)]) == 0
    doc, _ = out_of(capsys)
    assert doc["source"] == "env" and env_model.called and not settings_model.called
    assert {json.loads(c.request.content)["model"] for c in env_model.calls} == {"name-from-env"}
    # The rest still comes from the settings: the panel's key, thinking off.
    assert {c.request.headers["Authorization"] for c in env_model.calls} == {f"Bearer {PANEL_KEY}"}


@pytest.mark.parametrize("given", [False, True])
def test_a_name_off_the_allow_list_is_refused_before_any_request(
    pod: Path, capsys, monkeypatch: pytest.MonkeyPatch, given: bool
) -> None:
    if given:  # no variable gets past the allow list
        monkeypatch.setenv("ONVIZIT_LLM_MODEL", "name-from-env")
        monkeypatch.setenv(ep.GIVEN, "ONVIZIT_LLM_MODEL")
    with respx.mock(assert_all_called=False) as router:
        model = serve(router, {**SETTINGS, "model.allowed_names": ["another-name"]})
        assert le.main(["--lane", "followup", "--thresholds", str(pod)]) == 2
    _, err = out_of(capsys)
    assert "model_not_allowed" in err and not model.called
    assert "name-from" not in err and "another-name" not in err


def test_no_name_in_the_settings_is_refused(pod: Path, capsys) -> None:
    with respx.mock(assert_all_called=False) as router:
        serve(router, {**SETTINGS, "model.name": ""})
        assert le.main(["--lane", "followup", "--thresholds", str(pod)]) == 2
    assert "model_not_configured" in out_of(capsys)[1]


def test_unreadable_settings_stop_the_run_unless_the_endpoint_is_given(
    pod: Path, capsys, monkeypatch: pytest.MonkeyPatch
) -> None:
    with respx.mock(assert_all_called=False) as router:
        router.get(f"{API}/internal/settings").mock(return_value=httpx.Response(503))
        assert le.main(["--lane", "followup", "--thresholds", str(pod)]) == 2
        assert "settings_unreadable" in out_of(capsys)[1]
        monkeypatch.setenv("ONVIZIT_LLM_BASE_URL", OTHER)
        monkeypatch.setenv("ONVIZIT_LLM_MODEL", "name-from-env")
        monkeypatch.setenv(ep.GIVEN, "ONVIZIT_LLM_BASE_URL,ONVIZIT_LLM_MODEL")
        router.post(f"{OTHER}/chat/completions").mock(side_effect=blank)
        assert le.main(["--lane", "followup", "--thresholds", str(pod)]) == 0
    assert out_of(capsys)[0]["source"] == "env"


def test_run_directly_every_variable_counts_as_given(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv(ep.GIVEN, raising=False)
    env = {"ONVIZIT_LLM_MODEL": "x", "ONVIZIT_LLM_BASE_URL": "", "ONVIZIT_LLM_ALLOWED_NAMES": "y"}
    assert ep.given_names(env) == ("ONVIZIT_LLM_MODEL",)
    assert ep.given_names({**env, ep.GIVEN: ""}) == ()
