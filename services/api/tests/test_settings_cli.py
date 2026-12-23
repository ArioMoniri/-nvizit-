"""``onvizitctl settings get|set`` and ``onvizitctl secrets set`` for the panel's store, through the api's
own tool (``onvizit-admin settings``, ``onvizit-admin secret``): the same bounds, rules and audit rows as the
admin panel, values from standard input, a secret never shown. Addresses and keys here are made up."""

from __future__ import annotations

import asyncio
import io
import json

import pytest

from onvizit_api import cli, secrets_store
from onvizit_api import settings_registry as reg
from tests.conftest import make_settings
from tests.test_local_auth import _rows

pytestmark = pytest.mark.integration
KEY = "anahtar-deneme-1"


def _run(db_url: str, monkeypatch, *argv: str, stdin: str = "") -> int:
    monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
    return cli.admin_main([*argv, "--database-url", db_url])


def test_values_are_read_as_their_kind():
    assert (
        cli.parse_setting("appointments.url", "http://10.0.0.5:8090/randevu\n")
        == "http://10.0.0.5:8090/randevu"
    )
    assert cli.parse_setting("appointments.auth_header", '"X-Gecit-Anahtar"') == "X-Gecit-Anahtar"
    assert cli.parse_setting("appointments.method", "GET") == "GET"
    assert cli.parse_setting("appointments.timeout_ms", "8000") == 8000
    assert cli.parse_setting("appointments.synthesize_id", "true") is True
    assert cli.parse_setting("previsit.retention_days", "null") is None
    assert cli.parse_setting("appointments.date_formats", '["%d.%m.%Y"]') == ["%d.%m.%Y"]
    assert cli.parse_setting("appointments.request_template", '{"q": {"no": "{tc}"}}') == {
        "q": {"no": "{tc}"}
    }
    for key, text in (("appointments.timeout_ms", "beş bin"), ("no.such.key", "1")):
        with pytest.raises(ValueError):
            cli.parse_setting(key, text)


def test_settings_set_and_get_like_the_panel(db_url, raw_dsn, monkeypatch, capsys):
    assert (
        _run(
            db_url, monkeypatch, "settings", "set", "appointments.url", stdin="http://10.0.0.5:8090/randevu\n"
        )
        == 0
    )
    assert 'appointments.url = "http://10.0.0.5:8090/randevu" (was ""; version 1)' in capsys.readouterr().out
    template = {"sorgu": {"kimlikNo": "{tc}", "tarih": "{date_fmt:%d.%m.%Y}"}}
    assert (
        _run(
            db_url,
            monkeypatch,
            "settings",
            "set",
            "appointments.request_template",
            stdin=json.dumps(template),
        )
        == 0
    )
    assert (
        _run(db_url, monkeypatch, "settings", "set", "appointments.auth_header", stdin="X-Gecit-Anahtar") == 0
    )
    capsys.readouterr()
    # The same value again changes nothing and writes no row.
    assert (
        _run(db_url, monkeypatch, "settings", "set", "appointments.auth_header", stdin="X-Gecit-Anahtar") == 0
    )
    assert "unchanged" in capsys.readouterr().out
    # Refused as the panel refuses: bounds, a rule, a key that a restart applies, an unknown key.
    for key, text, code in (
        ("appointments.url", "http://8.8.8.8/randevu", "out_of_bounds"),  # off the pod's network
        ("appointments.request_template", '{"sorgu": "{hasta}"}', "out_of_bounds"),
        ("appointments.timeout_ms", "beş bin", "not_json"),
        ("access.booth_port", "9443", "restart_apply_unavailable"),
        ("no.such.key", "1", "unknown_key"),
    ):
        assert _run(db_url, monkeypatch, "settings", "set", key, stdin=text) == 2, key
        assert f"refused: {code}" in capsys.readouterr().err, key
    assert _run(db_url, monkeypatch, "settings", "get", "appointments.request_template") == 0
    assert json.loads(capsys.readouterr().out) == template
    assert _run(db_url, monkeypatch, "settings", "get") == 0
    listing = capsys.readouterr().out
    assert 'appointments.auth_header = "X-Gecit-Anahtar"  (changed)' in listing
    assert 'appointments.method = "POST"\n' in listing and len(listing.splitlines()) == len(reg.REGISTRY)
    assert _run(db_url, monkeypatch, "settings", "get", "no.such.key") == 2
    rows = asyncio.run(
        _rows(
            raw_dsn,
            "SELECT actor_sub, actor_realm, target_id, details FROM audit_log"
            " WHERE action = 'settings.update' ORDER BY id",
        )
    )
    assert [r["target_id"] for r in rows] == [
        "appointments.url",
        "appointments.request_template",
        "appointments.auth_header",
    ]
    assert {(r["actor_sub"], r["actor_realm"]) for r in rows} == {("installer", "local-cli")}
    first = json.loads(rows[0]["details"])
    assert (first["old"], first["new"]) == ("", "10.0.0.5:8090")  # an address by its host only


def test_a_panel_secret_is_set_from_standard_input_and_never_shown(
    db_url, raw_dsn, tmp_path, monkeypatch, capsys
):
    settings = make_settings(db_url, tmp_path, deployment="onprem", keycloak_admin_client_id="")
    monkeypatch.setattr("onvizit_api.config.get_settings", lambda: settings)
    assert _run(db_url, monkeypatch, "secret", "set", "appointments.api_key", stdin=KEY + "\n") == 0
    assert _run(db_url, monkeypatch, "secret", "set", "appointments.api_key", stdin=KEY + "-2\n") == 0
    out = capsys.readouterr()
    assert KEY not in out.out + out.err and "version 2" in out.out and "the api reads it" in out.out
    assert _run(db_url, monkeypatch, "secret", "set", "database.password", stdin="x\n") == 2
    assert _run(db_url, monkeypatch, "secret", "set", "model.api_key", stdin="iki sözcük\n") == 2
    err = capsys.readouterr().err
    assert "refused: unknown_secret" in err and "refused: secret_invalid" in err

    async def stored() -> dict[str, str]:
        from onvizit_api.app import build_key_provider
        from onvizit_api.db import make_engine, make_sessionmaker

        engine = make_engine(db_url, "null")
        try:
            async with make_sessionmaker(engine)() as db:
                return await secrets_store.values(db, build_key_provider(settings), "api")
        finally:
            await engine.dispose()

    assert asyncio.run(stored()) == {"appointments.api_key": KEY + "-2"}
    rows = asyncio.run(
        _rows(
            raw_dsn,
            "SELECT action, actor_realm, details::text AS d FROM audit_log"
            " WHERE action LIKE 'secret.%' ORDER BY id",
        )
    )
    assert [(r["action"], r["actor_realm"]) for r in rows] == [
        ("secret.set", "local-cli"),
        ("secret.rotate", "local-cli"),
    ]
    assert all(KEY not in r["d"] for r in rows)


def test_onvizitctl_names_every_secret_of_the_store():
    from onvizit_ctl import config as ctl_config

    assert set(ctl_config.RUNTIME_SECRET_NAMES) == set(secrets_store.SECRETS)


def test_voices_are_checked_against_each_character_s_sex(db_url, monkeypatch, capsys):
    """Owner decision 164: ``settings set`` refuses a voice of the other sex and says why; ``voices check``
    (``onvizitctl acceptance``) reports each character's voice."""
    assert _run(db_url, monkeypatch, "voices", "check") == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["ok"] is True
    assert [(f["key"], f["code"]) for f in doc["findings"]] == [("tts.voice", "character_sex_not_decided")]
    text = '"NNn9dv8zq2kUo7d3JSGG"'
    assert _run(db_url, monkeypatch, "settings", "set", "voices.vida.cloud_voice_id", stdin=text) == 2
    err = capsys.readouterr().err
    assert "refused: out_of_bounds (voices.vida.cloud_voice_id)" in err
    assert (
        "Vida is male; the cloud voice 'NNn9dv8zq2kUo7d3JSGG' is female. Choose a male voice for Vida." in err
    )
    assert (
        _run(db_url, monkeypatch, "settings", "set", "voices.vida.cloud_voice_id", stdin='"maleVoice1"') == 0
    )
    capsys.readouterr()
    assert _run(db_url, monkeypatch, "voices", "check") == 0
    doc = json.loads(capsys.readouterr().out)
    assert ("voices.vida.cloud_voice_id", "voice_sex_unknown") in [
        (f["key"], f["code"]) for f in doc["findings"]
    ]
