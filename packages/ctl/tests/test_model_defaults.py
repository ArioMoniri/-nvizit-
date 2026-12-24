"""Site P0 2026-12-23: the kit names no model. The bootstrap file's first-start model values reach the speech
service as they are: no name (no model call), an optional allow list, thinking off."""

from __future__ import annotations

import pytest

from onvizit_ctl import config
from onvizit_ctl.config import ConfigError


def _env(path) -> dict[str, str]:
    cfg = config.load(path)
    return config.render_env(cfg, "inference", config.read_secrets(cfg))


def test_the_example_names_no_model_and_thinks_off(tree) -> None:
    cfg = config.load(tree())
    assert cfg.model_name == "" and cfg.model_allowed_names == () and cfg.model_thinking == "off"
    env = _env(tree())
    assert env["ONVIZIT_LLM_MODEL"] == "" and env["ONVIZIT_LLM_THINKING"] == "off"
    assert "ONVIZIT_LLM_ALLOWED_NAMES" not in env


def test_a_name_an_allow_list_and_thinking_reach_the_speech_service(tree) -> None:
    path = tree()
    text = path.read_text()
    for old in ('name = ""', "allowed_names = []", 'thinking = "off"'):
        assert old in text, old
    text = text.replace('name = ""', 'name = "test-model-a"', 1)
    text = text.replace("allowed_names = []", 'allowed_names = ["test-model-a", "test-model-b"]', 1)
    path.write_text(text.replace('thinking = "off"', 'thinking = "on"', 1))
    env = _env(path)
    assert env["ONVIZIT_LLM_MODEL"] == "test-model-a"
    assert env["ONVIZIT_LLM_ALLOWED_NAMES"] == "test-model-a,test-model-b"
    assert env["ONVIZIT_LLM_THINKING"] == "on"


@pytest.mark.parametrize("bad", ['"test-model-a"', '["two words"]', '["a,b"]', "[1]", '[""]'])
def test_an_allow_list_that_is_not_a_list_of_names_is_refused(tree, bad: str) -> None:
    path = tree()
    path.write_text(path.read_text().replace("allowed_names = []", f"allowed_names = {bad}", 1))
    with pytest.raises(ConfigError, match="defaults.model.allowed_names"):
        config.load(path)


def test_thinking_is_off_or_on(tree) -> None:
    path = tree()
    path.write_text(path.read_text().replace('thinking = "off"', 'thinking = "maybe"', 1))
    with pytest.raises(ConfigError, match="defaults.model.thinking"):
        config.load(path)
