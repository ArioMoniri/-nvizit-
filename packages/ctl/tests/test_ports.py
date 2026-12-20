"""`onvizitctl ports assign` and `onvizitctl access links` (RB-42, contract section 2)."""

from __future__ import annotations

import json
import socket
import tomllib
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import free_port

from onvizit_ctl import access, cli, config, ports
from onvizit_ctl.config import ConfigError

SCHEMA = Path(__file__).resolve().parents[3] / "docs/contracts/schemas/access-links.schema.json"


@contextmanager
def held(port: int, host: str = "127.0.0.1") -> Iterator[None]:
    with socket.socket() as sock:
        sock.bind((host, port))
        sock.listen()
        yield


def _never_ours(*_args: object) -> bool:
    return False


def _tree_with_ports(tree, **chosen: int) -> Path:
    mapping = {
        "booth_port = 8443": f"booth_port = {chosen['booth']}",
        "admin_port = 8444": f"admin_port = {chosen['admin']}",
        'api = "127.0.0.1:8000"': f'api = "127.0.0.1:{chosen["api"]}"',
        'inference = "127.0.0.1:8001"': f'inference = "127.0.0.1:{chosen["inference"]}"',
    }
    return tree(ports=mapping)


def _four() -> dict[str, int]:
    found: dict[str, int] = {}
    while len(set(found.values())) < 4:
        found = {name: free_port() for name in ("booth", "admin", "api", "inference")}
    return found


def test_free_ports_from_the_file_are_kept(tree) -> None:
    chosen = _four()
    cfg = config.load(_tree_with_ports(tree, **chosen))
    first = ports.assign(cfg, ours=_never_ours)
    assert first.ports == chosen and first.changed == ()


def test_a_taken_port_moves_to_the_next_free_one(tree) -> None:
    chosen = _four()
    cfg = config.load(_tree_with_ports(tree, **chosen))
    with held(chosen["booth"]):
        result = ports.assign(cfg, ours=_never_ours)
    assert result.changed == ("booth",)
    assert result.ports["booth"] != chosen["booth"]
    assert len(set(result.ports.values())) == 4, "two listeners never share a port"


def test_a_port_held_by_our_own_process_is_kept(tree) -> None:
    chosen = _four()
    cfg = config.load(_tree_with_ports(tree, **chosen))
    with held(chosen["admin"]):
        result = ports.assign(cfg, ours=lambda _c, name, port: name == "admin" and port == chosen["admin"])
    assert result.ports == chosen


def test_a_forced_port_that_is_taken_fails_clearly(tree) -> None:
    chosen = _four()
    cfg = config.load(_tree_with_ports(tree, **chosen))
    other = free_port()
    with held(other), pytest.raises(ConfigError, match="access.booth_port: port .* held by another program"):
        ports.assign(cfg, {"booth": other}, ours=_never_ours)
    with pytest.raises(ConfigError, match="different ports"):
        ports.assign(cfg, {"booth": 9000, "admin": 9000})
    with pytest.raises(ConfigError, match="between 1024"):
        ports.assign(cfg, {"admin": 80})


def test_a_second_run_writes_the_same_file(tree) -> None:
    chosen = _four()
    path = _tree_with_ports(tree, **chosen)
    cfg = config.load(path)
    ports.write(cfg, ports.assign(cfg, ours=_never_ours))
    once = path.read_text()
    cfg = config.load(path)
    ports.write(cfg, ports.assign(cfg, ours=_never_ours))
    assert path.read_text() == once


def test_write_updates_every_place_that_names_a_port(tree) -> None:
    path = tree()
    cfg = config.load(path)
    assignment = ports.Assignment({"booth": 9443, "admin": 9444, "api": 9000, "inference": 9001}, ())
    ports.write(cfg, assignment, scheme="http", public_host="127.0.0.1")
    doc = tomllib.loads(path.read_text())
    assert doc["access"] == {
        "scheme": "http",
        "public_host": "127.0.0.1",
        "booth_port": 9443,
        "admin_port": 9444,
    }
    assert doc["services"] == {"api": "127.0.0.1:9000", "inference": "127.0.0.1:9001"}
    assert doc["api"]["inference_url"] == "http://127.0.0.1:9001"
    assert doc["gateway"]["api_url"] == "http://127.0.0.1:9000"
    assert "# https | http" in path.read_text(), "comments are kept"
    cfg = config.load(path)
    assert (cfg.booth_port, cfg.api.port, cfg.scheme) == (9443, 9000, "http")
    with pytest.raises(ConfigError, match="public_host"):
        ports.write(cfg, assignment, public_host='bad"host')


def test_update_file_adds_a_missing_key_under_its_section(tmp_path: Path) -> None:
    path = tmp_path / "f.toml"
    path.write_text("[a]\nx = 1\n\n[b]\ny = 2\n")
    ports.update_file(path, {("a", "z"): "v", ("b", "y"): 3})
    assert tomllib.loads(path.read_text()) == {"a": {"x": 1, "z": "v"}, "b": {"y": 3}}
    with pytest.raises(ConfigError, match=r"\[c\]"):
        ports.update_file(path, {("c", "k"): 1})


def test_the_cli_assigns_and_prints(tree, capsys) -> None:
    chosen = _four()
    path = _tree_with_ports(tree, **chosen)
    assert cli.main(["--config", str(path), "ports", "assign", "--public-host", "127.0.0.1"]) == 0
    out = capsys.readouterr().out
    assert f"booth      {chosen['booth']}" in out
    with held(chosen["admin"]):
        code = cli.main(["--config", str(path), "ports", "assign", "--admin-port", str(chosen["admin"])])
    assert code == 2 and "held by another program" in capsys.readouterr().err


def test_links_follow_the_contract(tree, capsys) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA.read_text())
    path = tree(extra="")
    cfg = config.load(path)
    for scheme in ("https", "http"):
        doc = access.document(cfg.__class__(**{**cfg.__dict__, "scheme": scheme}), "127.0.0.1")
        jsonschema.validate(doc, schema)
    secure = access.text(cfg, ["127.0.0.1"])
    assert "Hasta kabini   : https://127.0.0.1:8443\n" in secure
    assert "Yönetim paneli : https://127.0.0.1:8444\n" in secure
    assert "sertifikaya bir kez güvenin" in secure
    assert "google-chrome --kiosk --autoplay-policy=no-user-gesture-required" in secure
    assert "unsafely-treat-insecure-origin-as-secure" not in secure
    plain_cfg = cfg.__class__(**{**cfg.__dict__, "scheme": "http"})
    plain = access.text(plain_cfg, ["127.0.0.1"])
    assert "--unsafely-treat-insecure-origin-as-secure=http://127.0.0.1:8443 http://127.0.0.1:8443" in plain
    assert access.document(plain_cfg, "127.0.0.1")["kiosk_command"] == access.kiosk_command(
        plain_cfg, "127.0.0.1"
    )


def test_links_list_every_address_and_are_written(tree, capsys) -> None:
    cfg = config.load(tree())
    assert access.hosts(cfg, detect=lambda: ["127.0.0.2", "127.0.0.3"]) == ["127.0.0.2", "127.0.0.3"]
    assert access.hosts(cfg, detect=list) == ["127.0.0.1"]
    text = access.text(cfg, ["127.0.0.2", "127.0.0.3"])
    assert text.count("Hasta kabini") == 2
    target = access.write(cfg, ["127.0.0.2", "127.0.0.3"])
    assert target.read_text() == access.text(cfg, ["127.0.0.2", "127.0.0.3"])
    every = json.loads((target.parent / "access-links.hosts.json").read_text())
    assert [link["booth_url"] for link in every["links"]] == [
        "https://127.0.0.2:8443",
        "https://127.0.0.3:8443",
    ]
    assert every["kiosk_command"].startswith(
        "google-chrome --kiosk --autoplay-policy=no-user-gesture-required"
    )
    assert json.loads((target.parent / "access-links.json").read_text())["booth_url"].endswith(":8443")
    pinned = cfg.__class__(**{**cfg.__dict__, "public_host": "127.0.0.9"})
    assert access.hosts(pinned, detect=lambda: ["127.0.0.2"]) == ["127.0.0.9"]
    assert cli.main(["--config", str(cfg.path), "access", "links", "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["scheme"] == "https"


def test_interface_addresses_are_never_loopback() -> None:
    for address in access.interface_addresses():
        assert not address.startswith("127.")
