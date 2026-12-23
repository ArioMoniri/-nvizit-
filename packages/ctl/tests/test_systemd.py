from __future__ import annotations

from pathlib import Path

from conftest import EXAMPLE, REPO

from onvizit_ctl import config, systemd

UNITS = REPO / "config" / "systemd"


def test_committed_templates_come_from_the_process_table() -> None:
    expected = systemd.templates(config.load(EXAMPLE))
    committed = {p.name: p.read_text(encoding="utf-8") for p in UNITS.iterdir()}
    assert committed == expected
    assert sorted(expected) == [
        "onvizit-api.service",
        "onvizit-backup.service",
        "onvizit-backup.timer",
        "onvizit-gateway-admin.service",
        "onvizit-gateway-booth.service",
        "onvizit-inference.service",
        "onvizit.target",
    ]


def test_units_restart_drop_core_dumps_and_carry_no_secret_or_address() -> None:
    for name, text in systemd.templates(config.load(EXAMPLE)).items():
        if not name.endswith(".service"):
            continue
        # A long-running process restarts; the backup is a one-shot run by its timer.
        assert ("Restart=always" in text) != (name == systemd.BACKUP_SERVICE)
        assert "LimitCORE=0" in text
        assert "NoNewPrivileges=true" in text
        assert (
            "Environment" not in text
        )  # the environment is rendered by `onvizitctl exec`, not kept in the unit
        command = "db backup --scheduled" if name == systemd.BACKUP_SERVICE else "exec "
        assert f"ExecStart=@ONVIZITCTL@ --config @PREFIX@/etc/onvizit.toml {command}" in text
        assert "127.0.0.1" not in text and "opt/onvizit" not in text


def test_order_follows_the_table() -> None:
    units = systemd.templates(config.load(EXAMPLE))
    assert "After=network-online.target onvizit-api.service\n" in units["onvizit-inference.service"]
    assert "onvizit-api.service onvizit-inference.service" in units["onvizit-gateway-booth.service"]
    assert "Wants=onvizit-api.service" in units["onvizit.target"]


def test_render_fills_every_field(tree) -> None:
    cfg = config.load(tree())
    units = systemd.render(cfg, service_user="onvizit", ctl=Path("/opt/x/bin/onvizitctl"))
    for text in units.values():
        assert "@" not in text
    api = units["onvizit-api.service"]
    assert "User=onvizit\n" in api
    assert f"ExecStart=/opt/x/bin/onvizitctl --config {cfg.path} exec api\n" in api
    assert f"ReadWritePaths={cfg.prefix}/var {cfg.prefix}/etc\n" in api


def test_user_units_have_no_user_line_and_no_root_only_hardening(tree) -> None:
    cfg = config.load(tree())
    units = systemd.render(cfg, user_units=True, ctl=Path("/x/onvizitctl"))
    api = units["onvizit-api.service"]
    assert "User=" not in api and "ProtectSystem" not in api
    assert "LimitCORE=0" in api and "Restart=always" in api
    assert "WantedBy=default.target" in units["onvizit.target"]


def test_stand_in_units_only_when_configured(tree) -> None:
    cfg = config.load(tree(stubs=("model",)))
    assert "onvizit-stub-model.service" in systemd.render(cfg, service_user="onvizit", ctl=Path("/x"))


def test_available_needs_the_runtime_folder_and_the_tool(tmp_path: Path) -> None:
    assert systemd.available(runtime=tmp_path / "none", which=lambda _n: "/bin/systemctl") is False
    assert systemd.available(runtime=tmp_path, which=lambda _n: None) is False
    assert systemd.available(runtime=tmp_path, which=lambda _n: "/bin/systemctl") is True


def test_restart_command() -> None:
    assert systemd.restart_command("gateway-booth", user_units=False) == [
        "systemctl", "restart", "onvizit-gateway-booth.service",
    ]  # fmt: skip
    assert systemd.restart_command(None, user_units=True) == [
        "systemctl",
        "--user",
        "restart",
        "onvizit.target",
    ]
