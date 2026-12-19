"""Settings from one file named by ``ONVIZIT_CONFIG_FILE`` (on-prem: no orchestrator injects variables).

Two forms, chosen by the file name:

- ``*.toml``: the bundle's bootstrap file. The sections this service reads are ``[deployment]`` (``mode``,
  ``env``, ``prefix``), ``[database]`` (``dsn``), ``[keys]`` (``kek_file`` or ``kek_dir``, ``signing_key``),
  ``[storage]`` (``objects``) and ``[api]`` (any setting of this service by its field name). Sections of
  other processes are ignored. Relative paths are taken from ``deployment.prefix`` (or the file's folder).
- anything else: ``ONVIZIT_*=value`` lines, the same names as the environment.

Real environment variables win over the file, so secrets (the database password, internal tokens) can
stay in a separate owner-only environment file and out of this one.
"""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Any

from pydantic.fields import FieldInfo
from pydantic_settings import BaseSettings, DotEnvSettingsSource, PydanticBaseSettingsSource

ENV_NAME = "ONVIZIT_CONFIG_FILE"
_KEK_FILE_NAME = "kek.bin"


def _table(doc: dict[str, Any], name: str) -> dict[str, Any]:
    value = doc.get(name, {})
    if not isinstance(value, dict):
        raise ValueError(f"{ENV_NAME}: [{name}] must be a table")
    return value


def _text(table: dict[str, Any], section: str, key: str) -> str | None:
    value = table.get(key)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ValueError(f"{ENV_NAME}: {section}.{key} must be a string")
    return value


def from_toml(path: Path, fields: frozenset[str]) -> dict[str, Any]:
    with path.open("rb") as fh:
        doc = tomllib.load(fh)
    out: dict[str, Any] = {}

    api = _table(doc, "api")
    unknown = sorted(set(api) - fields)
    if unknown:
        raise ValueError(f"{ENV_NAME}: unknown [api] setting(s): {', '.join(unknown)}")
    out.update(api)

    deployment = _table(doc, "deployment")
    if (mode := _text(deployment, "deployment", "mode")) is not None:
        out["deployment"] = mode
    if (env := _text(deployment, "deployment", "env")) is not None:
        out["env"] = env
    base = Path(_text(deployment, "deployment", "prefix") or path.resolve().parent)

    def located(value: str) -> str:
        return str(base / value)  # an absolute value stays as it is

    if (dsn := _text(_table(doc, "database"), "database", "dsn")) is not None:
        out["database_url"] = dsn
    keys = _table(doc, "keys")
    if (kek_file := _text(keys, "keys", "kek_file")) is not None:
        out["local_kek_file"] = located(kek_file)
    elif (kek_dir := _text(keys, "keys", "kek_dir")) is not None:
        out["local_kek_file"] = located(str(Path(kek_dir) / _KEK_FILE_NAME))
    if (signing := _text(keys, "keys", "signing_key")) is not None:
        out["local_signing_key_file"] = located(signing)
    if (objects := _text(_table(doc, "storage"), "storage", "objects")) is not None:
        out["storage_root"] = located(objects)
    return out


class ConfigFileSource(PydanticBaseSettingsSource):
    """Lowest-priority source: the file named by ``ONVIZIT_CONFIG_FILE``; nothing when it is not set."""

    def get_field_value(self, field: FieldInfo, field_name: str) -> tuple[Any, str, bool]:
        return None, field_name, False  # values come from __call__ as a whole

    def __call__(self) -> dict[str, Any]:
        name = os.environ.get(ENV_NAME, "").strip()
        if not name:
            return {}
        path = Path(name)
        if not path.is_file():
            raise ValueError(f"{ENV_NAME} does not name a readable file")
        cls: type[BaseSettings] = self.settings_cls
        if path.suffix.lower() == ".toml":
            try:
                return from_toml(path, frozenset(cls.model_fields))
            except tomllib.TOMLDecodeError:
                # No parser detail: the offending text could be a secret pasted into the wrong file.
                raise ValueError(f"{ENV_NAME}: the file is not valid TOML") from None
        return DotEnvSettingsSource(cls, env_file=path, env_file_encoding="utf-8")()
