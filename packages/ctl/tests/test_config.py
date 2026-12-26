from __future__ import annotations

import ipaddress
import re
import tomllib
from pathlib import Path

import pytest
from conftest import EXAMPLE, GOLDEN, REPO, SECRETS, write_secrets

from onvizit_ctl import config
from onvizit_ctl.config import ConfigError

PROCESSES = ("api", "inference", "gateway-booth", "gateway-admin")


@pytest.mark.parametrize("process", PROCESSES)
def test_example_renders_the_golden_environment(process: str) -> None:
    cfg = config.load(EXAMPLE)
    text = config.format_env(config.render_env(cfg, process, SECRETS))
    text = text.replace(str(EXAMPLE), "<config>")
    assert text == (GOLDEN / f"{process}.env").read_text(encoding="utf-8")


@pytest.mark.parametrize("process", PROCESSES)
def test_no_secret_value_is_printed(process: str) -> None:
    cfg = config.load(EXAMPLE)
    text = config.format_env(config.render_env(cfg, process, SECRETS))
    for value in SECRETS.values():
        assert value not in text


def test_tokens_are_paired_between_api_and_inference() -> None:
    cfg = config.load(EXAMPLE)
    api = config.render_env(cfg, "api", SECRETS)
    inference = config.render_env(cfg, "inference", SECRETS)
    assert api["ONVIZIT_INFERENCE_TOKEN"] == SECRETS["ONVIZIT_INTERNAL_TOKEN_API"]
    assert inference["ONVIZIT_INTERNAL_TOKENS"] == "api=" + SECRETS["ONVIZIT_INTERNAL_TOKEN_API"]
    assert inference["ONVIZIT_INTERNAL_TOKEN"] == SECRETS["ONVIZIT_INTERNAL_TOKEN_INFERENCE"]
    assert api["ONVIZIT_INTERNAL_TOKENS"] == "inference=" + SECRETS["ONVIZIT_INTERNAL_TOKEN_INFERENCE"]
    assert api["ONVIZIT_DATABASE_PASSWORD"] == SECRETS["ONVIZIT_DATABASE_PASSWORD"]


def test_optional_endpoint_keys_reach_inference_only() -> None:
    cfg = config.load(EXAMPLE)
    secrets = {**SECRETS, "ONVIZIT_LLM_API_KEY": "model-key-canary", "ONVIZIT_STT_API_KEY": "stt-key-canary"}
    inference = config.render_env(cfg, "inference", secrets)
    assert inference["ONVIZIT_LLM_API_KEY"] == "model-key-canary"
    assert inference["ONVIZIT_STT_API_KEY"] == "stt-key-canary"
    assert "ONVIZIT_LLM_API_KEY" not in config.render_env(cfg, "api", secrets)
    assert "model-key-canary" not in config.format_env(inference)


def test_missing_internal_token_names_the_fix() -> None:
    cfg = config.load(EXAMPLE)
    with pytest.raises(ConfigError, match="keys init"):
        config.render_env(cfg, "api", {})


def test_unknown_process_is_refused() -> None:
    with pytest.raises(ConfigError, match="unknown process"):
        config.render_env(config.load(EXAMPLE), "postgres", SECRETS)


def _ipv4_literals(text: str) -> list[str]:
    return re.findall(r"(?<![\d.])(?:\d{1,3}\.){3}\d{1,3}(?![\d.])", text)


def test_example_holds_no_address_off_the_machine() -> None:
    """Every address in the example is loopback, the listen-on-all wildcard or a documentation range."""
    text = EXAMPLE.read_text(encoding="utf-8")
    documentation = ipaddress.ip_network("192.0.2.0/24")
    found = _ipv4_literals(text)
    assert found
    for literal in found:
        address = ipaddress.ip_address(literal)
        assert address.is_loopback or address.is_unspecified or address in documentation, literal
    # Host names: the only ones allowed in a URL or host:port value are loopback names.
    for host in re.findall(r"(?:https?|postgresql)://(?:[^@/\s\"]*@)?([^:/\s\"]+)", text):
        assert host in {"127.0.0.1", "localhost", "<loopback"} or host.startswith("<"), host


def test_example_holds_no_secret() -> None:
    doc = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))

    def walk(node: object, trail: str = "") -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                assert not re.search(r"password|token|secret$|api_key", key), f"{trail}{key}"
                walk(value, f"{trail}{key}.")

    walk({k: v for k, v in doc.items() if k != "secrets"})
    assert ":" not in doc["database"]["dsn"].split("//", 1)[1].split("@")[0]  # user only, no password


def test_infra_example_agrees_with_the_bundle_example() -> None:
    """`infra/onprem/onvizit.example.toml` (api and gateway tests read it) must not drift from this one."""
    ours = tomllib.loads(EXAMPLE.read_text(encoding="utf-8"))
    theirs = tomllib.loads((REPO / "infra" / "onprem" / "onvizit.example.toml").read_text(encoding="utf-8"))

    def subset(small: object, big: object, trail: str) -> None:
        if isinstance(small, dict):
            assert isinstance(big, dict), trail
            for key, value in small.items():
                assert key in big, f"{trail}{key}"
                subset(value, big[key], f"{trail}{key}.")
        else:
            assert small == big, trail

    subset(theirs, ours, "")


def test_relative_paths_follow_the_prefix(tree) -> None:
    path = tree()
    cfg = config.load(path)
    prefix = path.parent.parent
    assert cfg.prefix == prefix
    assert cfg.kek_file == prefix / "etc/keys/kek.bin"
    assert cfg.knowledge == prefix / "knowledge/current"
    assert cfg.run_dir == prefix / "var/run"
    assert cfg.secrets_file == prefix / "etc/secrets.env"
    assert cfg.phase == "commissioning"
    assert cfg.service_manager == "auto"


def test_the_service_manager_the_installer_chose_is_read(tree) -> None:
    assert config.load(tree(service_manager="none")).service_manager == "none"
    assert config.load(tree(service_manager="systemd")).service_manager == "systemd"


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ('phase = "commissioning"', 'phase = "pilot"', "deployment.phase"),
        ('api = "127.0.0.1:8000"', 'api = "192.0.2.7:8000"', "services.api"),
        ('api = "127.0.0.1:8000"', 'api = "127.0.0.1"', "services.api"),
        ('inference = "127.0.0.1:8001"', 'inference = "127.0.0.1:8000"', "share a port"),
        ("admin_port = 8444", "admin_port = 8443", "share a port"),
        ("booth_port = 8443", "booth_port = 80", "access.booth_port"),
        ('api_style = "responses"', 'api_style = "grpc"', "defaults.model.api_style"),
        ("max_parallel = 64", "max_parallel = 500", "defaults.model.max_parallel"),
        ('mode = "onprem"', 'mode = "cloud"', "deployment.mode"),
        ("stubs = []", 'stubs = ["printer"]', "commissioning.stubs"),
        ('scheme = "https"', 'scheme = "ftp"', "access.scheme"),
        ('service_manager = "auto"', 'service_manager = "launchd"', "deployment.service_manager"),
        (
            'dsn = "postgresql://onvizit@127.0.0.1:5432/onvizit"',
            'dsn = "postgresql://onvizit:hunter2@127.0.0.1:5432/onvizit"',
            "database.dsn",
        ),
    ],
)
def test_mistakes_name_the_key(tmp_path: Path, old: str, new: str, message: str) -> None:
    text = EXAMPLE.read_text(encoding="utf-8")
    assert old in text
    path = tmp_path / "onvizit.toml"
    path.write_text(text.replace(old, new), encoding="utf-8")
    with pytest.raises(ConfigError, match=message) as caught:
        config.load(path)
    assert "hunter2" not in str(caught.value)


def test_production_refuses_stand_in_servers(tree) -> None:
    with pytest.raises(ConfigError, match="commissioning.stubs"):
        config.load(tree(phase="production", stubs=("model",)))


def test_unreadable_or_broken_file(tmp_path: Path) -> None:
    with pytest.raises(ConfigError, match="cannot read"):
        config.load(tmp_path / "none.toml")
    broken = tmp_path / "broken.toml"
    broken.write_text("password = hunter2 [", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid TOML") as caught:
        config.load(broken)
    assert "hunter2" not in str(caught.value)


def test_secrets_file_must_be_owner_only(tree) -> None:
    cfg = config.load(tree())
    assert config.read_secrets(cfg) == SECRETS
    cfg.secrets_file.chmod(0o644)
    with pytest.raises(ConfigError, match="mode 0600"):
        config.read_secrets(cfg)


def test_secrets_file_missing_or_malformed(tree) -> None:
    cfg = config.load(tree(secrets=False))
    with pytest.raises(ConfigError, match="keys init"):
        config.read_secrets(cfg)
    write_secrets(cfg.secrets_file, {"lowercase name": "value-canary"})
    with pytest.raises(ConfigError, match="line 1") as caught:
        config.read_secrets(cfg)
    assert "value-canary" not in str(caught.value)


def test_stand_ins_fill_empty_endpoints_in_commissioning(tree) -> None:
    cfg = config.load(tree(stubs=("model", "stt", "tts", "appointment")))
    endpoints = config.endpoints(cfg)
    assert endpoints["model"].url == "http://127.0.0.1:8790"
    assert (endpoints["stt"].adapter, endpoints["stt"].url) == (
        "http",
        "http://127.0.0.1:8791/v1/audio/transcriptions",
    )
    assert endpoints["tts"].url == "http://127.0.0.1:8792/v1/audio/speech"
    assert endpoints["appointments"].url == "http://127.0.0.1:8793/v1/appointments/lookup"
    env = config.render_env(cfg, "inference", SECRETS)
    assert env["ONVIZIT_STT_ADAPTER"] == "http"
    assert env["ONVIZIT_STT_URL"] == "http://127.0.0.1:8791/v1/audio/transcriptions"
    assert env["ONVIZIT_TTS_URL"] == "http://127.0.0.1:8792/v1/audio/speech"


def test_plain_http_turns_secure_cookies_off(tree) -> None:
    env = config.render_env(config.load(tree(scheme="http")), "api", SECRETS)
    assert env["ONVIZIT_ACCESS_SCHEME"] == "http"
    assert env["ONVIZIT_COOKIE_SECURE"] == "false"


def test_chat_completions_style_maps_to_the_existing_provider(tree) -> None:
    path = tree()
    path.write_text(path.read_text().replace('api_style = "responses"', 'api_style = "chat_completions"'))
    assert config.render_env(config.load(path), "inference", SECRETS)["ONVIZIT_LLM_PROVIDER"] == (
        "openai_compatible"
    )


def test_booth_languages_reach_both_services_and_turkish_is_always_offered(tmp_path: Path) -> None:
    """Site N6: the patient languages the booth offers are named in [booth] languages and given to the api
    and the speech service; unset, Turkish only. An unknown code is refused."""
    text = EXAMPLE.read_text(encoding="utf-8").replace('languages = ["tr"]', 'languages = ["ru", "en"]')
    path = tmp_path / "onvizit.toml"
    path.write_text(text, encoding="utf-8")
    cfg = config.load(path)
    assert cfg.booth_languages == ("tr", "en", "ru")
    for process in ("api", "inference"):
        assert config.render_env(cfg, process, SECRETS)["ONVIZIT_BOOTH_LANGUAGES"] == "tr,en,ru"
    path.write_text(text.replace('["ru", "en"]', '["en", "fr"]'), encoding="utf-8")
    with pytest.raises(ConfigError, match="booth.languages: unknown language"):
        config.load(path)
