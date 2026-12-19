from __future__ import annotations

import stat
from pathlib import Path

import pytest

from onvizit_ctl import config, keys


def mode(path: Path) -> int:
    return stat.S_IMODE(path.stat().st_mode)


def test_init_creates_what_is_missing_with_owner_only_modes(tree) -> None:
    cfg = config.load(tree(secrets=False))
    made = keys.init(cfg)
    assert made == ["keys.kek_file", "keys.signing_key", "secrets.file"]
    assert mode(cfg.kek_file) == 0o400 and mode(cfg.signing_key) == 0o400
    assert mode(cfg.secrets_file) == 0o600
    assert mode(cfg.kek_file.parent) == 0o700
    assert len(cfg.kek_file.read_bytes()) == 32
    secrets = config.read_secrets(cfg)
    assert set(secrets) == {"ONVIZIT_INTERNAL_TOKEN_API", "ONVIZIT_INTERNAL_TOKEN_INFERENCE"}
    assert secrets["ONVIZIT_INTERNAL_TOKEN_API"] != secrets["ONVIZIT_INTERNAL_TOKEN_INFERENCE"]
    assert all(len(v) >= 32 and "=" not in v and "," not in v for v in secrets.values())
    assert keys.check(cfg) == []


def test_signing_key_is_an_ed25519_pem_the_api_accepts(tree) -> None:
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    from cryptography.hazmat.primitives.serialization import load_pem_private_key

    cfg = config.load(tree())
    keys.init(cfg)
    assert isinstance(load_pem_private_key(cfg.signing_key.read_bytes(), password=None), Ed25519PrivateKey)


def test_init_never_replaces_a_key_or_a_secret(tree) -> None:
    cfg = config.load(tree())
    keys.init(cfg)
    before = (cfg.kek_file.read_bytes(), cfg.signing_key.read_bytes(), cfg.secrets_file.read_bytes())
    assert keys.init(cfg) == []
    assert before == (cfg.kek_file.read_bytes(), cfg.signing_key.read_bytes(), cfg.secrets_file.read_bytes())
    assert "ONVIZIT_DATABASE_PASSWORD" in config.read_secrets(cfg)  # the fixture's value was kept


def test_check_names_the_setting_and_the_problem(tree, tmp_path: Path) -> None:
    cfg = config.load(tree())
    assert keys.check(cfg) == [
        ("keys.kek_file", "key_file_missing"),
        ("keys.signing_key", "key_file_missing"),
    ]
    keys.init(cfg)
    cfg.kek_file.chmod(0o440)
    assert keys.check(cfg) == [("keys.kek_file", "key_file_mode")]
    cfg.kek_file.chmod(0o400)
    cfg.signing_key.chmod(0o600)
    cfg.signing_key.unlink()
    cfg.signing_key.symlink_to(cfg.kek_file)
    assert keys.check(cfg) == [("keys.signing_key", "key_file_kind")]


def test_set_secret_adds_and_replaces_without_touching_the_rest(tree) -> None:
    cfg = config.load(tree())
    before = config.read_secrets(cfg)
    keys.set_secret(cfg, "ONVIZIT_DATABASE_PASSWORD", "new-pass-canary")
    keys.set_secret(cfg, "ONVIZIT_LLM_API_KEY", "model-key-canary")
    after = config.read_secrets(cfg)
    assert after == {
        **before,
        "ONVIZIT_DATABASE_PASSWORD": "new-pass-canary",
        "ONVIZIT_LLM_API_KEY": "model-key-canary",
    }
    assert mode(cfg.secrets_file) == 0o600


@pytest.mark.parametrize(
    ("name", "value", "message"),
    [
        ("ONVIZIT_ENV", "x", "not a secret"),
        ("ONVIZIT_DATABASE_PASSWORD", "", "empty"),
        ("ONVIZIT_DATABASE_PASSWORD", "two\nlines", "one line"),
    ],
)
def test_set_secret_refuses_bad_input_without_echoing_it(tree, name: str, value: str, message: str) -> None:
    cfg = config.load(tree())
    with pytest.raises(config.ConfigError, match=message) as caught:
        keys.set_secret(cfg, name, value)
    assert value == "" or value not in str(caught.value)


def test_export_is_wrapped_with_the_passphrase_and_round_trips(tree, tmp_path: Path) -> None:
    cfg = config.load(tree())
    keys.init(cfg)
    out = tmp_path / "escrow.json"
    keys.export(cfg, out, "correct horse battery")
    assert mode(out) == 0o600
    raw = out.read_bytes()
    assert cfg.kek_file.read_bytes() not in raw
    assert cfg.signing_key.read_bytes() not in raw
    restored = keys.read_export(out, "correct horse battery")
    assert restored == {"kek.bin": cfg.kek_file.read_bytes(), "signing.pem": cfg.signing_key.read_bytes()}
    with pytest.raises(config.ConfigError, match="passphrase"):
        keys.read_export(out, "wrong passphrase 123")


def test_export_refuses_a_short_passphrase_and_an_existing_file(tree, tmp_path: Path) -> None:
    cfg = config.load(tree())
    keys.init(cfg)
    with pytest.raises(config.ConfigError, match="12 characters"):
        keys.export(cfg, tmp_path / "a.json", "short")
    (tmp_path / "b.json").write_text("{}")
    with pytest.raises(config.ConfigError, match="already exists"):
        keys.export(cfg, tmp_path / "b.json", "correct horse battery")
