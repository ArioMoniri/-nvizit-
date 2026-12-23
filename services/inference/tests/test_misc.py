from __future__ import annotations

import uuid
from pathlib import Path

import pytest
import yaml
from onvizit_inference import prompts
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.gpu.profiles import (
    PROFILES,
    CheckpointNotConfiguredError,
    TemplateError,
    render_template,
    render_user_data,
    tls_host_for_ip,
)
from onvizit_inference.gpu.schedule import ScheduleError, parse_schedule
from onvizit_inference.gpu.state import GpuState, StateStore
from onvizit_inference.hashing import clip_key, normalise_for_hash, sha256_json
from onvizit_inference.ids import uuid7
from onvizit_inference.metrics import Metrics

ROOT = Path(__file__).resolve().parents[1]


def test_metrics_used_matches_registry():
    declared = {m["name"] for m in yaml.safe_load((ROOT / "metrics_used.yaml").read_text())["metrics"]}
    emitted = {
        metric.name.removesuffix("_total") + ("_total" if metric.type == "counter" else "")
        for metric in Metrics().registry.collect()
    }
    assert emitted == declared
    assert all(name.startswith("onvizit_inference_") for name in declared)


def test_prompts_versioning(tmp_path, monkeypatch):
    for lane in ("ranker", "planner", "extraction", "summary"):
        p = prompts.load_prompt(lane)
        assert p.version >= 1 and p.text and len(p.sha256) == 64
        assert p.tag.startswith(f"{lane}.v")
    (tmp_path / "x.v1.md").write_text("bir")
    (tmp_path / "x.v2.md").write_text("iki")
    (tmp_path / "x.vbad.md").write_text("?")
    assert prompts.load_prompt("x", tmp_path).text == "iki"
    monkeypatch.setenv("ONVIZIT_PROMPT_X", "v1")
    assert prompts.load_prompt("x", tmp_path).text == "bir"
    assert prompts.next_version_path("x", tmp_path).name == "x.v3.md"
    with pytest.raises(FileNotFoundError):
        prompts.load_prompt("missing", tmp_path)


def test_uuid7_is_time_ordered_version_7():
    a, b = uuid7(), uuid7()
    assert uuid.UUID(a).version == 7
    assert a[:8] <= b[:8]


def test_hashing():
    assert normalise_for_hash("  Merhaba\n  dünya ") == "Merhaba dünya"
    assert clip_key("a  b") == clip_key("a b")
    assert sha256_json({"b": 1, "a": 2}) == sha256_json({"a": 2, "b": 1})


def test_schedule_parsing():
    windows = parse_schedule("mon-fri 08:00-17:30; sat 09:00-13:00")
    assert len(windows) == 2 and windows[0].days == frozenset(range(5))
    assert parse_schedule("mon,wed 08:00-09:00")[0].days == frozenset({0, 2})
    for bad in (
        "mon 08:00",
        "xyz 08:00-09:00",
        "fri-mon 08:00-09:00",
        "mon 09:00-08:00",
        "mon-xyz 08:00-09:00",
    ):
        with pytest.raises(ScheduleError):
            parse_schedule(bad)


def test_state_store_roundtrip(tmp_path):
    store = StateStore(tmp_path / "sub" / "s.json")
    assert store.load() == GpuState()
    store.save(GpuState(state="ready", api_key="secret"))
    assert store.load().state == "ready"
    assert (tmp_path / "sub" / "s.json").stat().st_mode & 0o777 == 0o600
    (tmp_path / "sub" / "s.json").write_text('{"state": "cold", "unknown_field": 1}')
    assert store.load().state == "cold"


def test_user_data_rendering():
    template = Settings().user_data_template_path
    checkpoints = {
        "int4": "test-org/test-model-int4@" + "a" * 40,
        "fp8": "test-org/test-model-fp8@" + "b" * 40,
    }
    for itype in PROFILES:
        out = render_user_data(
            template,
            instance_type=itype,
            api_key="a" * 32,
            filesystem="onvizit-models",
            checkpoints=checkpoints,
        )
        assert f"--model test-org/test-model-{PROFILES[itype].weights}" in out
        assert "{{" not in out and out.startswith("#cloud-config")
        assert f"--max-model-len {PROFILES[itype].max_model_len}" in out
        assert "/lambda/nfs/onvizit-models" in out
        assert "vllm/vllm-openai:v" in out and "--enable-prefix-caching" in out
        assert "disable_http_challenge" in out
        yaml.safe_load(out)
    with pytest.raises(TemplateError):
        render_user_data(
            template, instance_type="gpu_1x_a10", api_key="short", filesystem="fs", checkpoints=checkpoints
        )
    # No built-in checkpoint: a missing, unpinned or malformed entry fails closed.
    for bad in ({}, {"int4": "test-org/test-model"}, {"int4": "not a checkpoint@" + "a" * 40}):
        with pytest.raises(CheckpointNotConfiguredError, match="ONVIZIT_GPU_CHECKPOINTS"):
            render_user_data(
                template, instance_type="gpu_1x_a10", api_key="a" * 32, filesystem="fs", checkpoints=bad
            )
    with pytest.raises(TemplateError):
        render_user_data(
            template,
            instance_type="gpu_1x_a10",
            api_key="a" * 32,
            filesystem="fs",
            checkpoints=checkpoints,
            served_model="x; rm -rf /",
        )
    with pytest.raises(TemplateError):
        render_template("{{A}} {{B}}", {"A": "1"})
    assert tls_host_for_ip("1.2.3.4") == "1-2-3-4.sslip.io"


def test_gpu_checkpoints_come_from_the_environment(monkeypatch):
    monkeypatch.delenv("ONVIZIT_GPU_CHECKPOINTS", raising=False)
    assert load_settings().gpu_checkpoints == {}  # no built-in checkpoint
    monkeypatch.setenv("ONVIZIT_GPU_CHECKPOINTS", "int4=test-org/test-model@" + "c" * 40)
    assert load_settings().gpu_checkpoints == {"int4": "test-org/test-model@" + "c" * 40}


def test_load_tts_voice_settings_from_env(monkeypatch):
    for name in ("STABILITY", "SIMILARITY_BOOST", "STYLE", "SPEAKER_BOOST", "SPEED", "SEED"):
        monkeypatch.delenv(f"ONVIZIT_TTS_{name}", raising=False)
    s = load_settings()
    assert (s.tts_stability, s.tts_similarity_boost, s.tts_style) == (0.5, 0.75, 0.0)
    assert s.tts_speaker_boost is True and s.tts_speed == 1.0 and s.tts_seed == 20260101
    monkeypatch.setenv("ONVIZIT_TTS_STABILITY", "0.9")
    monkeypatch.setenv("ONVIZIT_TTS_SIMILARITY_BOOST", "0.7")
    monkeypatch.setenv("ONVIZIT_TTS_STYLE", "0.05")
    monkeypatch.setenv("ONVIZIT_TTS_SPEAKER_BOOST", "false")
    monkeypatch.setenv("ONVIZIT_TTS_SPEED", "0.95")
    monkeypatch.setenv("ONVIZIT_TTS_SEED", "42")
    s = load_settings()
    assert (s.tts_stability, s.tts_similarity_boost, s.tts_style, s.tts_speed) == (0.9, 0.7, 0.05, 0.95)
    assert s.tts_speaker_boost is False and s.tts_seed == 42


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ONVIZIT_TTS_STABILITY", "1.5"),
        ("ONVIZIT_TTS_SIMILARITY_BOOST", "-0.1"),
        ("ONVIZIT_TTS_STYLE", "calm"),
        ("ONVIZIT_TTS_SPEED", "1.15"),  # the booth speeds playback up itself; ElevenLabs caps at 1.2
        ("ONVIZIT_TTS_SPEED", "0.5"),
        ("ONVIZIT_TTS_SPEAKER_BOOST", "maybe"),
        ("ONVIZIT_TTS_SEED", "-1"),
        ("ONVIZIT_TTS_SEED", "4294967296"),
        ("ONVIZIT_TTS_SEED", "1.5"),
    ],
)
def test_tts_voice_settings_are_validated(monkeypatch, name, value):
    monkeypatch.setenv(name, value)
    if name == "ONVIZIT_TTS_SPEED" and value == "1.15":
        assert load_settings().tts_speed == 1.15  # in range: accepted
        return
    with pytest.raises(ValueError, match=name):
        load_settings()


def test_load_settings_from_env(monkeypatch):
    monkeypatch.delenv("LAMBDA_API_KEY", raising=False)
    monkeypatch.setenv("ONVIZIT_GPU_FILESYSTEMS", "us-east-1=fs-a, bad, us-west-1=fs-b")
    monkeypatch.setenv("ONVIZIT_GPU_SCHEDULE_HOLD", "true")
    monkeypatch.setenv("ONVIZIT_GPU_IDLE_MINUTES", "30")
    monkeypatch.setenv("ONVIZIT_REGISTRY_TTL_S", "5")
    monkeypatch.setenv("ONVIZIT_GPU_USER_DATA_TEMPLATE", "/x/y.tmpl")
    s = load_settings()
    assert s.gpu_filesystems == {"us-east-1": "fs-a", "us-west-1": "fs-b"}
    assert s.gpu_schedule_hold and s.gpu_idle_minutes == 30 and s.registry_ttl_s == 5.0
    assert str(s.user_data_template_path) == "/x/y.tmpl"
    assert not s.gpu_enabled
