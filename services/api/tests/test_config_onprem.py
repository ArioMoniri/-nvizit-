"""RB-07: the on-prem profile. Key files instead of a secrets server, folders instead of an object store."""

from __future__ import annotations

import base64
import os
from pathlib import Path
from typing import Any

import pytest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat
from pydantic import ValidationError

from onvizit_api import app as app_module
from onvizit_api.config import Settings
from onvizit_api.crypto import LocalKeyProvider
from onvizit_api.signing import LocalEd25519Signer, verify_ed25519
from onvizit_api.storage import EncryptedFilesystemStorage, FilesystemStorage

PROD_DB = "postgresql+asyncpg://onvizit:generated@127.0.0.1:5432/onvizit"
KEK = b"k" * 32
SEED = b"s" * 32


def key_files(tmp_path: Path, mode: int = 0o400) -> tuple[Path, Path]:
    keys = tmp_path / "keys"
    keys.mkdir(mode=0o700, exist_ok=True)
    kek, signing = keys / "kek.bin", keys / "signing.pem"
    if kek.exists():  # a test already shaped them: leave mode, owner and content alone
        return kek, signing
    kek.write_bytes(KEK)
    signing.write_bytes(
        Ed25519PrivateKey.from_private_bytes(SEED).private_bytes(
            Encoding.PEM, PrivateFormat.PKCS8, NoEncryption()
        )
    )
    kek.chmod(mode)
    signing.chmod(mode)
    return kek, signing


def onprem(tmp_path: Path, **overrides: Any) -> Settings:
    kek, signing = key_files(tmp_path)
    values: dict[str, Any] = dict(
        env="production",
        deployment="onprem",
        database_url=PROD_DB,
        local_kek_file=str(kek),
        local_signing_key_file=str(signing),
        storage_root=str(tmp_path / "objects"),
    )
    values.update(overrides)
    return Settings(**values)


def test_cloud_is_the_default_and_still_refuses_local_keys(tmp_path):
    assert Settings(env="production", database_url=PROD_DB).deployment == "cloud"
    kek, signing = key_files(tmp_path)
    with pytest.raises(ValidationError, match="local key material"):
        Settings(
            env="production",
            database_url=PROD_DB,
            vault_backend="local",
            local_kek_file=str(kek),
            local_signing_key_file=str(signing),
        )
    with pytest.raises(ValidationError, match="filesystem storage"):
        Settings(env="production", database_url=PROD_DB, storage_backend="filesystem")


def test_onprem_production_starts_with_owner_only_key_files(tmp_path):
    s = onprem(tmp_path)
    # The profile switch picks the backends: no secrets server, no object store.
    assert (s.vault_backend, s.storage_backend, s.storage_encrypted) == ("local", "filesystem", True)
    assert s.oidc_credential_claim == "cred_id"  # no Keycloak admin API to resolve it
    assert isinstance(app_module.build_key_provider(s), LocalKeyProvider)
    assert isinstance(app_module.build_storage(s), EncryptedFilesystemStorage)
    assert app_module.build_openbao_token(s) is None
    assert app_module.build_provider_keys(s, None) is None


def test_onprem_also_accepts_mode_0600(tmp_path):
    kek, signing = key_files(tmp_path, 0o600)
    assert onprem(tmp_path, local_kek_file=str(kek), local_signing_key_file=str(signing))


@pytest.mark.parametrize("mode", [0o644, 0o640, 0o604, 0o440])
def test_onprem_refuses_key_files_others_can_read(tmp_path, mode):
    kek, signing = key_files(tmp_path)
    kek.chmod(mode)
    with pytest.raises(ValidationError, match="key file") as err:
        onprem(tmp_path, local_kek_file=str(kek), local_signing_key_file=str(signing))
    assert str(tmp_path) not in str(err.value)  # no path, no key bytes in the message


def test_onprem_refuses_missing_symlinked_or_foreign_key_files(tmp_path):
    kek, signing = key_files(tmp_path)
    with pytest.raises(ValidationError, match="key file"):
        onprem(tmp_path, local_kek_file=str(tmp_path / "absent.bin"))
    link = tmp_path / "link.bin"
    link.symlink_to(kek)
    with pytest.raises(ValidationError, match="key file"):
        onprem(tmp_path, local_kek_file=str(link))
    if os.geteuid() == 0:
        os.chown(signing, 54321, 54321)
        with pytest.raises(ValidationError, match="key file"):
            onprem(tmp_path, local_signing_key_file=str(signing))


def test_onprem_production_refuses_keys_in_the_environment_and_dropped_services(tmp_path):
    b64 = base64.b64encode(KEK).decode()
    with pytest.raises(ValidationError, match="key files"):
        onprem(tmp_path, local_kek_b64=b64)
    with pytest.raises(ValidationError, match="key files"):
        onprem(tmp_path, local_kek_file="", local_signing_key_file="")
    with pytest.raises(ValidationError, match="on-prem"):
        onprem(tmp_path, vault_backend="openbao")
    with pytest.raises(ValidationError, match="on-prem"):
        onprem(tmp_path, storage_backend="s3")
    with pytest.raises(ValidationError, match="on-prem"):
        onprem(tmp_path, keycloak_admin_client_id="onvizit-api-admin")
    with pytest.raises(ValidationError, match="encrypt"):
        onprem(tmp_path, storage_encrypt=False)


def test_onprem_refuses_wrong_key_material(tmp_path):
    kek, signing = key_files(tmp_path, 0o600)
    kek.write_bytes(b"short")
    with pytest.raises(ValidationError, match="key file") as err:
        onprem(tmp_path, local_kek_file=str(kek), local_signing_key_file=str(signing))
    assert "short" not in str(err.value)


async def test_onprem_keys_come_from_the_files(tmp_path):
    s = onprem(tmp_path)
    provider = app_module.build_key_provider(s)
    dk = await provider.generate_data_key()
    assert await LocalKeyProvider(KEK).unwrap(dk.wrapped, dk.key_id) == dk.plaintext
    signer = app_module.build_signer(s)
    assert isinstance(signer, LocalEd25519Signer)
    sig, key_id = await signer.sign(b"audit")
    assert verify_ed25519(Ed25519PrivateKey.from_private_bytes(SEED).public_key(), b"audit", sig)
    assert await signer.public_key(key_id)
    hasher = app_module.build_code_hasher(s)
    assert len(await hasher.digest(b"code")) == 64


def test_signing_key_file_may_be_a_raw_seed(tmp_path):
    kek, signing = key_files(tmp_path, 0o600)
    signing.write_bytes(SEED)
    s = onprem(tmp_path, local_kek_file=str(kek), local_signing_key_file=str(signing))
    assert isinstance(app_module.build_signer(s), LocalEd25519Signer)


def test_test_and_dev_keep_the_plain_folder_and_env_keys(tmp_path):
    s = Settings(
        env="test",
        vault_backend="local",
        local_kek_b64=base64.b64encode(KEK).decode(),
        local_signing_key_b64=base64.b64encode(SEED).decode(),
        storage_backend="filesystem",
        storage_root=str(tmp_path),
    )
    assert s.storage_encrypted is False
    assert type(app_module.build_storage(s)) is FilesystemStorage
    dev = Settings(env="dev", deployment="onprem", local_kek_b64=base64.b64encode(KEK).decode())
    assert (dev.vault_backend, dev.storage_backend, dev.storage_encrypted) == ("local", "filesystem", True)


# ------------------------------------------------------------------ one configuration file


def write_toml(tmp_path: Path, extra: str = "") -> Path:
    key_files(tmp_path)
    path = tmp_path / "onvizit.toml"
    path.write_text(
        f"""
[deployment]
mode = "onprem"
env = "production"
prefix = "{tmp_path}"

[database]
dsn = "postgresql://onvizit@127.0.0.1:5432/onvizit"

[keys]
kek_dir = "keys"
signing_key = "keys/signing.pem"

[storage]
objects = "var/objects"

[gateway.booth]
bind = "0.0.0.0:8443"
{extra}
""",
        encoding="utf-8",
    )
    return path


def test_settings_from_one_toml_file(tmp_path, monkeypatch):
    monkeypatch.setenv("ONVIZIT_CONFIG_FILE", str(write_toml(tmp_path, "[api]\nidle_minutes = 12\n")))
    monkeypatch.setenv("ONVIZIT_DATABASE_PASSWORD", "generated")
    s = Settings()
    assert (s.env, s.deployment, s.idle_minutes) == ("production", "onprem", 12)
    # A plain connection string is enough; the password stays out of the file.
    assert s.database_url == "postgresql+asyncpg://onvizit:generated@127.0.0.1:5432/onvizit"
    assert s.local_kek_file == str(tmp_path / "keys" / "kek.bin")
    assert s.local_signing_key_file == str(tmp_path / "keys" / "signing.pem")
    assert s.storage_root == str(tmp_path / "var" / "objects")


def test_environment_overrides_the_file_and_unknown_api_keys_fail(tmp_path, monkeypatch):
    monkeypatch.setenv("ONVIZIT_CONFIG_FILE", str(write_toml(tmp_path)))
    monkeypatch.setenv("ONVIZIT_DATABASE_URL", PROD_DB)
    assert Settings().database_url == PROD_DB
    monkeypatch.setenv("ONVIZIT_CONFIG_FILE", str(write_toml(tmp_path, "[api]\nidle_minuts = 12\n")))
    with pytest.raises(ValueError, match="idle_minuts"):
        Settings()
    monkeypatch.setenv("ONVIZIT_CONFIG_FILE", str(tmp_path / "absent.toml"))
    with pytest.raises(ValueError, match="ONVIZIT_CONFIG_FILE"):
        Settings()


def test_settings_from_one_env_file(tmp_path, monkeypatch):
    kek, signing = key_files(tmp_path)
    path = tmp_path / "onvizit.env"
    path.write_text(
        "ONVIZIT_ENV=production\nONVIZIT_DEPLOYMENT=onprem\n"
        f"ONVIZIT_DATABASE_URL={PROD_DB}\n"
        f"ONVIZIT_LOCAL_KEK_FILE={kek}\nONVIZIT_LOCAL_SIGNING_KEY_FILE={signing}\n"
        f"ONVIZIT_STORAGE_ROOT={tmp_path / 'objects'}\n",
        encoding="utf-8",
    )
    monkeypatch.setenv("ONVIZIT_CONFIG_FILE", str(path))
    s = Settings()
    assert (s.env, s.deployment, s.vault_backend) == ("production", "onprem", "local")


def test_shipped_example_is_valid_toml_with_loopback_only():
    import tomllib

    example = Path(__file__).resolve().parents[3] / "infra" / "onprem" / "onvizit.example.toml"
    doc = tomllib.loads(example.read_text(encoding="utf-8"))
    assert doc["deployment"]["mode"] == "onprem"
    from urllib.parse import urlsplit

    dsn = urlsplit(doc["database"]["dsn"])
    assert dsn.hostname == "127.0.0.1" and dsn.password is None
    assert urlsplit(doc["api"]["inference_url"]).hostname == "127.0.0.1"
    assert set(doc["api"]) <= set(Settings.model_fields)


@pytest.mark.parametrize("password", ["syn@th#1", "p@ss/w:rd", "pa%ss", "a b#c", "100%%", "%(here)s"])
def test_alembic_config_takes_a_password_that_needs_escaping(password):
    """A '%' in the connection string (any escaped character) must not be read as config interpolation."""
    from sqlalchemy.engine import make_url

    from onvizit_api.db import alembic_config

    s = Settings(
        env="test",
        database_url="postgresql://onvizit@127.0.0.1:5432/onvizit",
        database_password=password,
    )
    cfg = alembic_config(s.database_url)
    assert cfg.get_main_option("sqlalchemy.url") == s.database_url
    assert cfg.get_section(cfg.config_ini_section, {})["sqlalchemy.url"] == s.database_url
    assert make_url(s.database_url).password == password


def test_research_recordings_are_kept_ten_years_on_the_pod_and_capture_stays_off(tmp_path):
    """Owner decision 69. The cloud profile keeps its own rule: no period until the approval states one."""
    from onvizit_api import settings_registry
    from onvizit_api.config import ONPREM_RESEARCH_RETENTION_DAYS

    pod = onprem(tmp_path)
    assert pod.research_retention_days == ONPREM_RESEARCH_RETENTION_DAYS == 3650
    assert settings_registry.defaults()["research.retention_days"] == ONPREM_RESEARCH_RETENTION_DAYS
    assert pod.research_enabled is False and pod.research_available is False
    assert onprem(tmp_path, research_retention_days=365).research_retention_days == 365
    assert Settings(env="production", database_url=PROD_DB).research_retention_days is None
    assert Settings.model_fields["research_retention_days"].default is None


def test_the_pod_waits_20_s_for_the_note_and_story_and_the_bootstrap_file_can_change_it(
    tmp_path, monkeypatch
):
    """Site test 2026-12-22: the on-site note lane answers in ~15 s at p95; at 12 s three visits of nine fell
    back to the templates. The pod's default is 20 s, set by the bootstrap file's ``[api]`` table or the
    variable; the cloud default stays 12 s."""
    from onvizit_api.config import ONPREM_PREVISIT_TEXT_DEADLINE_S

    assert onprem(tmp_path).previsit_text_deadline_s == ONPREM_PREVISIT_TEXT_DEADLINE_S == 20.0
    assert onprem(tmp_path, previsit_text_deadline_s=12.0).previsit_text_deadline_s == 12.0
    assert Settings(env="production", database_url=PROD_DB).previsit_text_deadline_s == 12.0
    monkeypatch.setenv(
        "ONVIZIT_CONFIG_FILE", str(write_toml(tmp_path, "[api]\nprevisit_text_deadline_s = 25\n"))
    )
    assert Settings().previsit_text_deadline_s == 25.0
    monkeypatch.setenv("ONVIZIT_PREVISIT_TEXT_DEADLINE_S", "30")
    assert Settings().previsit_text_deadline_s == 30.0


def test_the_pod_allows_300_lookups_an_hour_per_kiosk_and_keeps_the_minute_limits(tmp_path):
    """On-site request: one booth per site, so the owner never meets "çok fazla deneme". The per-minute
    limits stay (5 per kiosk against T.C. enumeration, 120 for every kiosk), and the cloud keeps 60."""
    from onvizit_api import settings_registry
    from onvizit_api.config import ONPREM_LOOKUP_RATE_PER_KIOSK_PER_HOUR

    pod = onprem(tmp_path)
    assert pod.lookup_rate_per_kiosk_per_hour == ONPREM_LOOKUP_RATE_PER_KIOSK_PER_HOUR == 300
    assert (pod.lookup_rate_per_kiosk_per_min, pod.lookup_rate_global_per_min) == (5, 120)
    assert settings_registry.defaults()["lookup.rate_per_kiosk_per_hour"] == 300
    assert onprem(tmp_path, lookup_rate_per_kiosk_per_hour=90).lookup_rate_per_kiosk_per_hour == 90
    cloud = Settings(env="production", database_url=PROD_DB)
    assert (cloud.lookup_rate_per_kiosk_per_hour, cloud.lookup_rate_per_kiosk_per_min) == (60, 5)
