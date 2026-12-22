from __future__ import annotations

import pytest
from conftest import EXAMPLE

from onvizit_ctl import config, processes


def test_the_four_processes_in_start_order() -> None:
    table = processes.table(config.load(EXAMPLE), python="/py")
    assert [p.name for p in table] == ["api", "inference", "gateway-booth", "gateway-admin"]
    by_name = {p.name: p for p in table}
    assert by_name["api"].argv == (
        "/py", "-m", "uvicorn", "onvizit_api.main:app", "--host", "127.0.0.1", "--port", "8000",
        "--no-proxy-headers", "--no-server-header", "--no-access-log",
    )  # fmt: skip
    assert by_name["inference"].argv == (
        "/py", "-m", "uvicorn", "onvizit_inference.app:create_app", "--factory",
        "--host", "127.0.0.1", "--port", "8001",
        "--no-proxy-headers", "--no-server-header", "--no-access-log",
    )  # fmt: skip
    assert by_name["gateway-booth"].argv == ("/py", "-m", "onvizit_gateway.app", "--panel", "booth")
    assert by_name["gateway-admin"].argv == ("/py", "-m", "onvizit_gateway.app", "--panel", "admin")
    assert by_name["inference"].after == ("api",) and by_name["api"].after == ()
    assert by_name["gateway-booth"].after == ("api", "inference")
    assert (by_name["gateway-booth"].port, by_name["gateway-admin"].port) == (8443, 8444)
    assert by_name["gateway-booth"].ready_url == "https://127.0.0.1:8443/readyz"
    assert by_name["api"].ready_url == "http://127.0.0.1:8000/readyz"


def test_inner_processes_never_listen_off_loopback() -> None:
    for spec in processes.table(config.load(EXAMPLE)):
        if spec.name in ("api", "inference"):
            assert spec.argv[spec.argv.index("--host") + 1] == "127.0.0.1"


def test_stand_in_servers_only_in_commissioning(tree) -> None:
    table = processes.table(config.load(tree(stubs=("model", "appointment"))), python="/py")
    assert [p.name for p in table][:2] == ["stub-model", "stub-appointment"]
    stub = table[0]
    assert stub.argv == (
        "/py", "-m", "onvizit_devtools", "serve", "model", "--host", "127.0.0.1", "--port", "8790",
    )  # fmt: skip
    assert stub.ready_url == "http://127.0.0.1:8790/_stub"
    assert stub.stand_in
    assert not any(p.stand_in for p in processes.table(config.load(tree(phase="production"))))


def test_find_by_name() -> None:
    cfg = config.load(EXAMPLE)
    assert processes.find(cfg, "api").name == "api"
    with pytest.raises(config.ConfigError, match="unknown process"):
        processes.find(cfg, "metrics")


def test_liveness_is_healthz_and_a_stand_in_s_own_address(tree) -> None:
    specs = {s.name: s for s in processes.table(config.load(tree()), "/py")}
    assert specs["api"].live_url == "http://127.0.0.1:8000/healthz"
    assert specs["gateway-booth"].live_url.endswith(":8443/healthz")
    for name, spec in specs.items():
        if spec.stand_in:
            assert spec.live_path == "/_stub", name
