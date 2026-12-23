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
        "public_booth_url": "",
        "public_admin_url": "",
        "booth_port": 9443,
        "admin_port": 9444,
        "booth_loopback_port": 8080,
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
    plain = access.text(plain_cfg, ["192.0.2.10"])
    assert "--unsafely-treat-insecure-origin-as-secure=http://192.0.2.10:8443 http://192.0.2.10:8443" in plain
    assert access.document(plain_cfg, "192.0.2.10")["kiosk_command"] == access.kiosk_command(
        plain_cfg, "192.0.2.10"
    )
    # Plain HTTP on this machine's loopback address is a secure context already; the direct-port hint
    # stays in the text for kiosks that type the pod's address.
    assert access.document(plain_cfg, "127.0.0.1")["microphone"] == "secure_context"
    on_loopback = access.text(plain_cfg, ["127.0.0.1"])
    assert (
        "--unsafely-treat-insecure-origin-as-secure=http://127.0.0.1:8443 http://127.0.0.1:8443"
        in on_loopback
    )
    assert "Kiosk tüneli   : http://localhost:8080" in on_loopback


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


def test_public_urls_are_written_kept_and_checked(tree, capsys) -> None:
    """A container platform maps the panels to another address and port: the bootstrap file keeps the
    outside addresses (install.sh --public-booth-url/--public-admin-url) and a later run without them
    keeps them too."""
    chosen = _four()
    path = _tree_with_ports(tree, **chosen)
    argv = ["--config", str(path), "ports", "assign", "--public-booth-url", "https://192.0.2.10:30443/",
            "--public-admin-url", "https://192.0.2.10:30444"]  # fmt: skip
    assert cli.main(argv) == 0
    capsys.readouterr()
    doc = tomllib.loads(path.read_text())["access"]
    assert doc["public_booth_url"] == "https://192.0.2.10:30443"
    assert doc["public_admin_url"] == "https://192.0.2.10:30444"
    assert (doc["booth_port"], doc["admin_port"]) == (chosen["booth"], chosen["admin"]), "inner ports stay"
    assert cli.main(["--config", str(path), "ports", "assign"]) == 0
    cfg = config.load(path)
    assert (cfg.public_booth_url, cfg.public_admin_url) == (
        "https://192.0.2.10:30443",
        "https://192.0.2.10:30444",
    )
    for bad in (
        "ftp://192.0.2.10:1",
        "https://192.0.2.10:30443/kabin",
        "https://user@192.0.2.10:1",
        "https://h:99999",
    ):
        with pytest.raises(ConfigError, match="public_booth_url"):
            ports.write(cfg, ports.Assignment(ports.current(cfg), ()), public_booth_url=bad)


def test_links_show_the_outside_address_and_the_inner_one(tree, capsys) -> None:
    jsonschema = pytest.importorskip("jsonschema")
    schema = json.loads(SCHEMA.read_text())
    cfg = config.load(tree())
    mapped = cfg.__class__(
        **{
            **cfg.__dict__,
            "public_booth_url": "https://192.0.2.10:30443",
            "public_admin_url": "https://kiosk.example",
        }
    )
    doc = access.document(mapped, "10.0.0.5")
    jsonschema.validate(doc, schema)
    assert doc["booth_url"] == "https://192.0.2.10:30443"
    assert doc["admin_url"] == "https://kiosk.example:443", "the port is always written (contract section 2)"
    assert (doc["public_host"], doc["booth_port"], doc["admin_port"]) == ("192.0.2.10", 8443, 8444)
    text = access.text(mapped, ["10.0.0.5", "10.0.0.6"])
    assert text.count("Hasta kabini   : https://192.0.2.10:30443\n") == 1
    assert "Yönetim paneli : https://kiosk.example:443\n" in text
    assert (
        "  kabin (iç)   : https://10.0.0.5:8443\n" in text
        and "  panel (iç)   : https://10.0.0.6:8444\n" in text
    )
    assert (
        "--autoplay-policy=no-user-gesture-required --user-data-dir=<profile-dir> https://192.0.2.10:30443"
        in text
    )
    target = access.write(mapped, ["10.0.0.5", "10.0.0.6"])
    every = json.loads((target.parent / "access-links.hosts.json").read_text())
    assert [link["booth_url"] for link in every["links"]] == ["https://192.0.2.10:30443"]
    # Only the booth mapped: the admin link stays the inner one.
    booth_only = cfg.__class__(**{**cfg.__dict__, "public_booth_url": "http://192.0.2.10:30080"})
    doc = access.document(booth_only, "10.0.0.5")
    assert doc["admin_url"] == "https://10.0.0.5:8444" and doc["microphone"] == "kiosk_flag_required"
    assert "--unsafely-treat-insecure-origin-as-secure=http://192.0.2.10:30080" in doc["kiosk_command"]
    jsonschema.validate(doc, schema)


def test_bind_is_written_checked_and_drives_the_links(tree, capsys) -> None:
    """Kiosks reach the pod by IP and port: the panels listen on every interface by default, or on the
    one address given with install.sh --bind; the links then show that address."""
    chosen = _four()
    path = _tree_with_ports(tree, **chosen)
    assert config.load(path).bind == "0.0.0.0"  # noqa: S104 - the default
    assert cli.main(["--config", str(path), "ports", "assign", "--bind", "127.0.0.1"]) == 0
    capsys.readouterr()
    assert tomllib.loads(path.read_text())["gateway"]["bind"] == "127.0.0.1"
    cfg = config.load(path)
    assert cfg.bind == "127.0.0.1"
    assert access.hosts(cfg, detect=lambda: ["192.0.2.10", "192.0.2.11"]) == ["127.0.0.1"]
    for bad in ("kabin.example", "::1", "300.1.1.1"):
        assert cli.main(["--config", str(path), "ports", "assign", "--bind", bad]) == 2
        assert "--bind" in capsys.readouterr().err
    assert tomllib.loads(path.read_text())["gateway"]["bind"] == "127.0.0.1", (
        "a refused value changes nothing"
    )


def test_an_ip_booth_url_is_the_link_and_needs_no_kiosk_flag(tree) -> None:
    cfg = config.load(tree())
    direct = cfg.__class__(**{**cfg.__dict__, "public_booth_url": config.public_url(
        "https://198.51.100.7:8443", "access.public_booth_url")})  # fmt: skip
    doc = access.document(direct, "10.0.0.5")
    assert doc["booth_url"] == "https://198.51.100.7:8443"
    assert doc["microphone"] == "secure_context" and doc["kiosk_command"] is None


def test_access_ca_prints_the_kit_ca_and_its_fingerprint(tree, capsys) -> None:
    import datetime as dt

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    cfg = config.load(tree())
    assert cli.main(["--config", str(cfg.path), "access", "ca"]) == 2
    assert "no kit CA" in capsys.readouterr().err
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "Onvizit kit CA test")])
    now = dt.datetime.now(dt.UTC)
    ca = (
        x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
        .serial_number(1).not_valid_before(now).not_valid_after(now + dt.timedelta(days=1))
        .sign(key, hashes.SHA256())
    )  # fmt: skip
    cfg.tls_cert.parent.mkdir(parents=True, exist_ok=True)
    (cfg.tls_cert.parent / "ca.crt").write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    assert cli.main(["--config", str(cfg.path), "access", "ca"]) == 0
    out, err = capsys.readouterr()
    assert out.startswith("-----BEGIN CERTIFICATE-----") and "PRIVATE" not in out
    assert "SHA-256 fingerprint: " in err and err.split(": ")[1].count(":") == 31


def test_the_tunnel_booth_url_is_a_secure_page_with_no_certificate(tree) -> None:
    """``--public-booth-url http://localhost:8080``: the kiosks come through the SSH tunnel."""
    jsonschema = pytest.importorskip("jsonschema")
    cfg = config.load(tree())
    assert cfg.booth_loopback_port == 8080
    tunnel = cfg.__class__(**{**cfg.__dict__, "public_booth_url": config.public_url(
        "http://localhost:8080", "access.public_booth_url")})  # fmt: skip
    doc = access.document(tunnel, "10.0.0.5")
    jsonschema.validate(doc, json.loads(SCHEMA.read_text()))
    assert doc["booth_url"] == "http://localhost:8080"
    assert doc["microphone"] == "secure_context" and doc["kiosk_command"] is None
    text = access.text(tunnel, ["10.0.0.5"])
    assert "Kiosk tüneli   : http://localhost:8080" in text
    assert "unsafely-treat-insecure-origin-as-secure" not in text
    off = cfg.__class__(**{**cfg.__dict__, "booth_loopback_port": 0})
    assert "Kiosk tüneli" not in access.text(off, ["10.0.0.5"]) and access.tunnel_url(off) == ""


def test_the_tunnel_port_is_read_checked_and_never_handed_out(tree) -> None:
    cfg = config.load(tree(ports={"booth_loopback_port = 8080": "booth_loopback_port = 9080"}))
    assert cfg.booth_loopback_port == 9080
    with pytest.raises(ConfigError, match="share a port"):
        config.load(tree(ports={"booth_loopback_port = 8080": "booth_loopback_port = 8444"}))
    with pytest.raises(ConfigError, match="booth_loopback_port"):
        config.load(tree(ports={"booth_loopback_port = 8080": "booth_loopback_port = 80"}))
    off = config.load(tree(ports={"booth_loopback_port = 8080": "booth_loopback_port = 0"}))
    assert off.booth_loopback_port == 0
    # ports assign never gives the tunnel's port to another listener.
    chosen = ports.assign(cfg, {"booth": 9081}, free=lambda _h, p: p != 8000, ours=_never_ours)
    assert 9080 not in chosen.ports.values()
