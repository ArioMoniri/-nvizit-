from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import pytest
import respx
from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy, guarded_client
from onvizit_inference.gpu.controller import GpuController, GpuUnavailableError, OpsPolicy
from onvizit_inference.gpu.lambda_api import LambdaCloud
from onvizit_inference.gpu.profiles import LOGICAL_MODEL
from onvizit_inference.gpu.state import StateStore
from onvizit_inference.metrics import Metrics

BASE = "https://cloud.lambdalabs.com/api/v1"
IP = "203.0.113.7"
HOST = "203-0-113-7.sslip.io"
KEY = "k" * 43
# Fake identifiers only (the repository is public: no model name is written in it).
INT4_REV = "0123456789abcdef0123456789abcdef01234567"
FP8_REV = "fedcba9876543210fedcba9876543210fedcba98"
CHECKPOINTS = {"int4": f"test-org/test-model-int4@{INT4_REV}", "fp8": f"test-org/test-model-fp8@{FP8_REV}"}
SERVED = "test-model"


class Clock:
    def __init__(self, start: datetime) -> None:
        self.now = start

    def __call__(self) -> datetime:
        return self.now

    def advance(self, **kw: float) -> None:
        self.now += timedelta(**kw)


class LambdaDouble:
    """In-memory Lambda Cloud: instance types, instances, filesystems, rulesets, ssh keys."""

    def __init__(self, router: respx.MockRouter) -> None:
        self.instances: dict[str, dict] = {}
        self.capacity = {"gpu_1x_a10": ["us-east-1"], "gpu_1x_a100": ["us-east-1", "us-west-1"]}
        self.launch_bodies: list[dict] = []
        self.terminated: list[str] = []
        self.filesystems: list[dict] = []
        self.rulesets: list[dict] = []
        self.keys: list[dict] = []
        self.next_id = 0
        self.fail_launch_types: set[str] = set()
        r = router
        r.get(f"{BASE}/instance-types").mock(side_effect=self._types)
        r.get(f"{BASE}/instances").mock(
            side_effect=lambda req: httpx.Response(200, json={"data": list(self.instances.values())})
        )
        r.get(url__regex=rf"{BASE}/instances/(?P<iid>[^/]+)$").mock(side_effect=self._get)
        r.post(f"{BASE}/instance-operations/launch").mock(side_effect=self._launch)
        r.post(f"{BASE}/instance-operations/terminate").mock(side_effect=self._terminate)
        r.get(f"{BASE}/filesystems").mock(
            side_effect=lambda req: httpx.Response(200, json={"data": self.filesystems})
        )
        r.post(f"{BASE}/filesystems").mock(side_effect=self._fs)
        r.get(f"{BASE}/firewall-rulesets").mock(
            side_effect=lambda req: httpx.Response(200, json={"data": self.rulesets})
        )
        r.post(f"{BASE}/firewall-rulesets").mock(side_effect=self._ruleset)
        r.get(f"{BASE}/ssh-keys").mock(side_effect=lambda req: httpx.Response(200, json={"data": self.keys}))
        r.post(f"{BASE}/ssh-keys").mock(side_effect=self._key)

    def _types(self, request):
        price = {"gpu_1x_a10": 86, "gpu_1x_a100": 149, "gpu_1x_h100_pcie": 279}
        return httpx.Response(
            200,
            json={
                "data": {
                    name: {
                        "instance_type": {"name": name, "price_cents_per_hour": price.get(name, 100)},
                        "regions_with_capacity_available": [{"name": r} for r in regions],
                    }
                    for name, regions in self.capacity.items()
                }
            },
        )

    def _get(self, request, iid):
        inst = self.instances.get(iid)
        return (
            httpx.Response(200, json={"data": inst})
            if inst
            else httpx.Response(404, json={"error": {"code": "global/object-does-not-exist"}})
        )

    def _launch(self, request):
        assert request.headers["authorization"].startswith("Basic ")
        body = json.loads(request.content)
        self.launch_bodies.append(body)
        if body["instance_type_name"] in self.fail_launch_types:
            return httpx.Response(
                400, json={"error": {"code": "instance-operations/launch/insufficient-capacity"}}
            )
        self.next_id += 1
        iid = f"i{self.next_id}"
        self.instances[iid] = {
            "id": iid,
            "name": body["name"],
            "status": "booting",
            "ip": None,
            "region": {"name": body["region_name"]},
            "instance_type": {"name": body["instance_type_name"], "price_cents_per_hour": 86},
        }
        return httpx.Response(200, json={"data": {"instance_ids": [iid]}})

    def _terminate(self, request):
        ids = json.loads(request.content)["instance_ids"]
        for iid in ids:
            self.terminated.append(iid)
            self.instances[iid]["status"] = "terminated"
        return httpx.Response(200, json={"data": {"terminated_instances": []}})

    def _fs(self, request):
        body = json.loads(request.content)
        self.filesystems.append({"name": body["name"], "region": {"name": body["region"]}})
        return httpx.Response(200, json={"data": self.filesystems[-1]})

    def _ruleset(self, request):
        body = json.loads(request.content)
        rs = {
            "id": f"rs{len(self.rulesets) + 1}",
            "name": body["name"],
            "region": {"name": body["region"]},
            "rules": body["rules"],
        }
        self.rulesets.append(rs)
        return httpx.Response(200, json={"data": rs})

    def _key(self, request):
        body = json.loads(request.content)
        self.keys.append({"name": body["name"]})
        return httpx.Response(200, json={"data": {"name": body["name"], "private_key": "discarded"}})

    def boot(self, iid: str) -> None:
        self.instances[iid].update(status="active", ip=IP)


@pytest.fixture
def lam():
    with respx.mock(assert_all_called=False) as router:
        yield LambdaDouble(router), router


def make_controller(tmp_path: Path, router, **overrides) -> tuple[GpuController, Clock, list[float]]:
    overrides.setdefault("gpu_regions", ("us-east-1",))
    overrides.setdefault("gpu_checkpoints", CHECKPOINTS)
    overrides.setdefault("llm_model", SERVED)
    settings = Settings(lambda_api_key="lambda-key", gpu_state_path=str(tmp_path / "state.json"), **overrides)
    policy = EgressPolicy.from_settings(settings)
    metrics = Metrics()
    http = guarded_client(policy)
    clock = Clock(datetime(2026, 12, 7, 9, 0, tzinfo=UTC))  # Monday 12:00 Istanbul
    sleeps: list[float] = []

    async def sleep(s: float) -> None:
        sleeps.append(s)

    cloud = LambdaCloud(http, settings.lambda_base_url, settings.lambda_api_key, settings.gpu_name_prefix)
    ctl = GpuController(
        settings,
        cloud,
        StateStore(settings.gpu_state_path),
        policy,
        metrics,
        http,
        clock=clock,
        sleep=sleep,
        key_factory=lambda: KEY,
    )
    return ctl, clock, sleeps


def ready_models(router, status=200, models=(SERVED,)):
    router.get(f"https://{HOST}/v1/models").mock(
        return_value=httpx.Response(status, json={"data": [{"id": m} for m in models]})
    )


async def bring_up(ctl, clock, lam_double, router):
    await ctl.warm()
    await ctl.tick()  # launches
    lam_double.boot("i1")
    clock.advance(seconds=60)
    await ctl.tick()  # -> loading
    ready_models(router)
    clock.advance(seconds=120)
    await ctl.tick()  # -> ready


async def test_full_lifecycle_launch_ready_idle_terminate(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    status = await ctl.warm()
    assert status["state"] == "launching"
    assert (await ctl.warm())["state"] == "launching"  # idempotent
    await ctl.tick()
    body = d.launch_bodies[0]
    assert body["instance_type_name"] == "gpu_1x_a10" and body["region_name"] == "us-east-1"
    assert body["name"].startswith("onvizit-llm-")
    assert body["file_system_names"] == ["onvizit-models"]
    assert body["ssh_key_names"] == ["onvizit-llm"]
    assert body["firewall_rulesets"] == [{"id": "rs1"}]
    assert body["tags"] == [{"key": "onvizit", "value": "llm"}]
    assert f"VLLM_API_KEY={KEY}" in body["user_data"]
    assert "--enable-prefix-caching" in body["user_data"] and "{{" not in body["user_data"]
    assert d.rulesets[0]["rules"][0]["port_range"] == [443, 443]
    assert ctl.endpoint() is None

    d.boot("i1")
    clock.advance(seconds=60)
    await ctl.tick()
    assert ctl.state.state == "loading"
    assert ctl.policy.is_allowed(HOST)
    ready_models(router, status=503)
    clock.advance(seconds=60)
    await ctl.tick()
    assert ctl.state.state == "loading"
    ready_models(router)
    clock.advance(seconds=60)
    await ctl.tick()
    assert ctl.state.state == "ready"
    assert ctl.endpoint() == (f"https://{HOST}/v1", KEY)
    assert ctl.model_version() == f"test-org/test-model-int4@{INT4_REV[:12]}"
    assert "--model test-org/test-model-int4" in body["user_data"]
    assert f"--revision {INT4_REV}" in body["user_data"]
    assert f"--served-model-name {SERVED}" in body["user_data"]
    st = ctl.status()
    assert st["instance_type"] == "gpu_1x_a10" and st["hourly_cents"] == 86
    assert st["idle_terminate_at"] is not None

    clock.advance(minutes=10)
    ctl.touch()
    clock.advance(minutes=15)
    await ctl.tick()
    assert ctl.state.state == "ready"  # used 15 min ago
    clock.advance(minutes=6)
    await ctl.tick()
    assert ctl.state.state == "draining"
    assert d.terminated == ["i1"]
    assert not ctl.policy.is_allowed(HOST)
    await ctl.tick()
    assert ctl.state.state == "cold"
    assert ctl.state.runtime_s_today > 0 and ctl.state.cost_cents_today > 0
    assert json.loads(Path(tmp_path / "state.json").read_text())["state"] == "cold"


async def test_active_sessions_prevent_idle_terminate(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    await bring_up(ctl, clock, d, router)
    ctl.report_activity(2)
    clock.advance(minutes=4)
    await ctl.tick()
    assert ctl.state.state == "ready"
    assert ctl.status()["idle_terminate_at"] is None
    ctl.report_activity(0)
    clock.advance(minutes=21)
    await ctl.tick()
    assert ctl.state.state == "draining"


async def test_capacity_fallback_to_next_type_with_rate_limit_spacing(tmp_path, lam):
    d, router = lam
    d.fail_launch_types = {"gpu_1x_a10"}
    ctl, clock, sleeps = make_controller(tmp_path, router)
    await ctl.warm()
    await ctl.tick()
    assert [b["instance_type_name"] for b in d.launch_bodies] == ["gpu_1x_a10", "gpu_1x_a100"]
    assert sleeps == [12.0]
    assert ctl.state.instance_type == "gpu_1x_a100"


async def test_no_capacity_gives_up_after_deadline(tmp_path, lam):
    d, router = lam
    d.capacity = {"gpu_1x_a10": []}
    ctl, clock, _ = make_controller(tmp_path, router)
    await ctl.warm()
    await ctl.tick()
    assert ctl.state.state == "launching" and ctl.state.last_error == "no_capacity"
    clock.advance(minutes=11)
    await ctl.tick()
    assert ctl.state.state == "cold" and ctl.status()["last_error"] == "no_capacity"


async def test_failed_boot_returns_to_cold(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    await ctl.warm()
    await ctl.tick()
    d.instances["i1"]["status"] = "unhealthy"
    await ctl.tick()
    assert ctl.state.state == "cold"
    assert "i1" in d.terminated


async def test_load_timeout_terminates(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, gpu_load_timeout_s=300)
    await ctl.warm()
    await ctl.tick()
    d.boot("i1")
    await ctl.tick()
    router.get(f"https://{HOST}/v1/models").mock(side_effect=httpx.ConnectError("refused"))
    clock.advance(seconds=301)
    await ctl.tick()
    assert ctl.state.state == "draining" and ctl.state.drain_reason == "load_timeout"


async def test_probe_failures_in_ready_fall_back_to_loading(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    await bring_up(ctl, clock, d, router)
    ready_models(router, models=("other",))
    for _ in range(3):
        ctl.touch()
        await ctl.tick()
    assert ctl.state.state == "loading"
    assert ctl.endpoint() is None


async def test_daily_runtime_cap(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, gpu_max_runtime_hours_per_day=0.1)
    await bring_up(ctl, clock, d, router)
    clock.advance(minutes=4)
    ctl.touch()
    await ctl.tick()
    assert ctl.state.state == "draining" and ctl.state.drain_reason == "daily_runtime_cap"
    await ctl.tick()
    with pytest.raises(GpuUnavailableError, match="daily_runtime_cap_reached"):
        await ctl.warm()
    clock.advance(days=1)
    assert (await ctl.warm())["state"] == "launching"


async def test_operator_terminate_and_terminate_when_cold(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    assert (await ctl.terminate())["state"] == "cold"
    await bring_up(ctl, clock, d, router)
    assert (await ctl.terminate())["state"] == "draining"
    await ctl.tick()
    assert ctl.state.state == "cold"


async def test_reconcile_terminates_strays_and_keeps_tracked(tmp_path, lam):
    d, router = lam
    d.instances = {
        "theirs": {"id": "theirs", "name": "someone-else", "status": "active"},
        "stray": {"id": "stray", "name": "onvizit-llm-old", "status": "active"},
        "gone": {"id": "gone", "name": "onvizit-llm-older", "status": "terminated"},
    }
    ctl, clock, _ = make_controller(tmp_path, router)
    await ctl.reconcile()
    assert d.terminated == ["stray"]
    assert d.instances["theirs"]["status"] == "active"


async def test_restart_resumes_tracked_instance(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    await bring_up(ctl, clock, d, router)
    ctl2, _, _ = make_controller(tmp_path, router)
    await ctl2.reconcile()
    assert ctl2.state.state == "ready" and ctl2.state.instance_id == "i1"
    assert d.terminated == []
    assert ctl2.policy.is_allowed(HOST)
    d.instances["i1"]["status"] = "terminated"
    ctl3, _, _ = make_controller(tmp_path, router)
    await ctl3.reconcile()
    assert ctl3.state.state == "cold"


async def test_schedule_prewarm_once_per_day(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, gpu_schedule="mon-fri 08:00-17:30")
    clock.now = datetime(2026, 12, 7, 4, 50, tzinfo=UTC)  # 07:50 Istanbul, 10 min before opening
    await ctl.tick()
    assert ctl.state.state == "launching"
    await ctl.terminate()
    await ctl.tick()
    assert ctl.state.state == "cold"
    await ctl.tick()
    assert ctl.state.state == "cold"  # no second pre-warm the same day
    clock.now = datetime(2026, 12, 12, 6, 0, tzinfo=UTC)  # Saturday
    await ctl.tick()
    assert ctl.state.state == "cold"


async def test_schedule_hold_keeps_warm_in_window(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(
        tmp_path, router, gpu_schedule="mon-fri 08:00-17:30", gpu_schedule_hold=True
    )
    await bring_up(ctl, clock, d, router)
    clock.advance(minutes=45)
    await ctl.tick()
    assert ctl.state.state == "ready"


async def test_disabled_controller(tmp_path):
    settings = Settings(gpu_state_path=str(tmp_path / "s.json"))
    policy = EgressPolicy.from_settings(settings)
    ctl = GpuController(
        settings, None, StateStore(settings.gpu_state_path), policy, Metrics(), guarded_client(policy)
    )
    assert not ctl.enabled
    with pytest.raises(GpuUnavailableError):
        await ctl.warm()
    await ctl.tick()
    await ctl.reconcile()
    assert ctl.status()["state"] == "cold"


async def test_lambda_client_refuses_foreign_instances(tmp_path, lam):
    d, router = lam
    ctl, _, _ = make_controller(tmp_path, router)
    from onvizit_inference.gpu.lambda_api import Instance

    with pytest.raises(PermissionError):
        await ctl.cloud.terminate(Instance("x", "other", "active", None, "", "", 0))
    with pytest.raises(ValueError):
        await ctl.cloud.launch(
            name="bad",
            region="r",
            instance_type="t",
            ssh_key_name="k",
            user_data="",
            file_system_names=[],
            firewall_ruleset_id=None,
        )


async def test_existing_resources_are_reused(tmp_path, lam):
    d, router = lam
    d.filesystems = [{"name": "onvizit-models", "region": {"name": "us-east-1"}}]
    d.rulesets = [{"id": "existing", "name": "onvizit-llm-https", "region": {"name": "us-east-1"}}]
    d.keys = [{"name": "onvizit-llm"}]
    ctl, clock, _ = make_controller(tmp_path, router, gpu_image_id="img-1")
    await ctl.warm()
    await ctl.tick()
    assert d.launch_bodies[0]["firewall_rulesets"] == [{"id": "existing"}]
    assert d.launch_bodies[0]["image"] == {"id": "img-1"}
    assert len(d.filesystems) == 1 and len(d.keys) == 1


async def test_other_region_uses_suffixed_filesystem(tmp_path, lam):
    d, router = lam
    d.capacity = {"gpu_1x_a10": ["us-west-1"]}
    ctl, clock, _ = make_controller(tmp_path, router, gpu_regions=("us-east-1", "us-west-1"))
    await ctl.warm()
    await ctl.tick()
    assert d.launch_bodies[0]["file_system_names"] == ["onvizit-models-us-west-1"]


async def test_run_loop_survives_api_errors(tmp_path, lam):
    d, router = lam
    ctl, clock, sleeps = make_controller(tmp_path, router)
    router.get(f"{BASE}/instance-types").mock(
        return_value=httpx.Response(500, json={"error": {"code": "global/internal"}})
    )
    await ctl.warm()

    calls = {"n": 0}

    async def stop_after_two(s):
        calls["n"] += 1
        if calls["n"] >= 2:
            raise RuntimeError("stop")

    ctl.sleep = stop_after_two
    with pytest.raises(RuntimeError):
        await ctl.run()
    assert ctl.state.last_error == "LambdaApiError"


async def test_reconcile_failure_is_retried_by_the_loop_before_any_tick(tmp_path, lam):
    """A Lambda outage at startup must not crash inference; strays are cleaned once the API is back."""
    d, router = lam
    d.instances = {"stray": {"id": "stray", "name": "onvizit-llm-old", "status": "active"}}
    ctl, clock, _ = make_controller(tmp_path, router)
    down = {"on": True}
    router.get(f"{BASE}/instances").mock(
        side_effect=lambda req: (
            httpx.Response(503, json={"error": {"code": "global/unavailable"}})
            if down["on"]
            else httpx.Response(200, json={"data": list(d.instances.values())})
        )
    )

    assert await ctl.try_reconcile() is False
    assert ctl.state.last_error == "LambdaApiError"
    await ctl.warm()  # demand while unreconciled: no launch until strays are known
    calls = {"n": 0}

    async def recover_then_stop(s):
        calls["n"] += 1
        if calls["n"] == 1:
            assert d.launch_bodies == [], "launched while strays were unknown"
            down["on"] = False
            return
        raise RuntimeError("stop")

    ctl.sleep = recover_then_stop
    with pytest.raises(RuntimeError):
        await ctl.run()
    assert d.terminated == ["stray"]
    assert ctl.reconciled


async def test_status_reports_an_eta_while_warming_and_the_cap(tmp_path, lam):
    """The booth waits for the GPU: ``eta_s`` counts down from the last observed cold start (the
    typical value before the first one); ``cap_reached`` says a warm would be refused."""
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, gpu_cold_start_typical_s=500)
    cold = ctl.status()
    assert cold["eta_s"] is None and cold["cap_reached"] is False
    assert (await ctl.warm())["eta_s"] == 500
    clock.advance(seconds=200)
    assert ctl.status()["eta_s"] == 300
    clock.advance(seconds=1000)
    assert ctl.status()["eta_s"] == 30  # late: never zero or negative while still warming
    clock.advance(seconds=-1200)
    await bring_up(ctl, clock, d, router)
    st = ctl.status()
    assert st["state"] == "ready" and st["eta_s"] == 0
    assert ctl.state.last_cold_start_s == 180.0
    await ctl.terminate()
    await ctl.tick()
    assert (await ctl.warm())["eta_s"] == 180  # learned from the last cold start


async def test_status_cap_reached_when_the_daily_runtime_is_spent(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, gpu_max_runtime_hours_per_day=0.1)
    await bring_up(ctl, clock, d, router)
    clock.advance(minutes=4)
    ctl.touch()
    await ctl.tick()
    await ctl.tick()
    st = ctl.status()
    assert st["state"] == "cold" and st["cap_reached"] is True and st["eta_s"] is None


# ---------------------------------------------------------- ops panel policy (four-eyes, via services/api)


async def test_no_panel_policy_keeps_the_configured_behaviour(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    empty = {"schedule": None, "idle_minutes": None, "daily_cost_cap_cents": None}
    ctl.apply_ops_policy(OpsPolicy.parse(empty))
    await ctl.tick()
    assert ctl.state.state == "cold"  # no schedule by default: on demand only
    s = ctl.status()
    assert s["schedule"] is None and s["schedule_source"] is None and s["idle_minutes"] == 20


async def test_panel_schedule_prewarms_and_holds_in_window(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    # Monday 12:00 Istanbul; window 11:30-13:00 (Europe/Istanbul).
    ctl.apply_ops_policy(OpsPolicy.parse({"schedule": "mon 11:30-13:00", "idle_minutes": 10}))
    assert ctl.status()["schedule_source"] == "panel"
    await ctl.tick()
    assert ctl.state.state == "launching"
    await ctl.tick()
    d.boot("i1")
    await ctl.tick()
    ready_models(router)
    await ctl.tick()
    assert ctl.state.state == "ready"
    clock.advance(minutes=30)  # idle 30 min, but inside the window: kept warm
    await ctl.tick()
    assert ctl.state.state == "ready"
    clock.advance(minutes=40)  # 13:10, outside the window and idle > 10 min
    await ctl.tick()
    assert ctl.state.state == "draining" and ctl.state.drain_reason == "idle"


async def test_panel_idle_minutes_override(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    ctl.apply_ops_policy(OpsPolicy.parse({"idle_minutes": 5}))
    await bring_up(ctl, clock, d, router)
    clock.advance(minutes=6)
    await ctl.tick()
    assert ctl.state.state == "draining" and ctl.state.drain_reason == "idle"


async def test_daily_cost_cap_forces_shutdown_and_refuses_warm(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    ctl.apply_ops_policy(OpsPolicy.parse({"daily_cost_cap_cents": 10}))
    await bring_up(ctl, clock, d, router)  # 3 min at 86 c/h ≈ 4.3 c
    ctl.touch()
    clock.advance(minutes=5)
    ctl.touch()
    await ctl.tick()  # +5 min ≈ 11.5 c > 10 c
    assert ctl.state.state == "draining" and ctl.state.drain_reason == "daily_cost_cap"
    assert ctl.status()["cost_cap_reached"] is True
    await ctl.tick()
    with pytest.raises(GpuUnavailableError, match="daily_cost_cap_reached"):
        await ctl.warm()


async def test_panel_commands_apply_once(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    assert await ctl.apply_command({"id": "c1", "kind": "start"}) == "launching"
    assert await ctl.apply_command({"id": "c1", "kind": "start"}) is None  # already applied
    await ctl.tick()
    assert await ctl.apply_command({"id": "c2", "kind": "stop"}) == "draining"
    ctl2, _, _ = make_controller(tmp_path, router)
    assert await ctl2.apply_command({"id": "c2", "kind": "stop"}) is None  # survives a restart
    assert await ctl2.apply_command({"id": "c3", "kind": "reboot"}) == "unknown_command"


async def test_single_admin_start_is_refused_once_the_cost_cap_is_reached(tmp_path, lam):
    """ "Şimdi başlat" needs no second approver, but the daily cost cap still wins."""
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    ctl.apply_ops_policy(OpsPolicy.parse({"daily_cost_cap_cents": 10}))
    await bring_up(ctl, clock, d, router)
    ctl.touch()
    clock.advance(minutes=5)
    ctl.touch()
    await ctl.tick()
    await ctl.tick()
    launched = len(d.launch_bodies)
    assert await ctl.apply_command({"id": "c9", "kind": "start"}) == "daily_cost_cap_reached"
    assert ctl.state.state in ("draining", "cold")
    assert len(d.launch_bodies) == launched  # nothing launched


async def test_usage_reports_are_frozen_until_acknowledged(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router)
    assert ctl.usage_report() is None
    await bring_up(ctl, clock, d, router)
    ctl.touch()
    clock.advance(minutes=10)
    await ctl.tick()
    report = ctl.usage_report()
    assert report is not None and report["day"] == "2026-12-07"
    assert report["runtime_s"] == pytest.approx(780.0)
    assert report["cost_cents"] == pytest.approx(780 / 3600 * 86, abs=1e-3)
    assert report["instance_type"] == "gpu_1x_a10"
    clock.advance(minutes=1)
    await ctl.tick()
    assert ctl.usage_report() == report  # a retry resends the same report (same report_id)
    ctl2, _, _ = make_controller(tmp_path, router)
    assert ctl2.usage_report() == report  # the outbox survives a restart
    ctl.ack_usage_report(report["report_id"])
    nxt = ctl.usage_report()
    assert nxt is not None and nxt["report_id"] != report["report_id"]
    assert nxt["runtime_s"] == pytest.approx(60.0)


async def test_r23_status_reports_the_observed_cold_start_while_cold(tmp_path, lam):
    """Sim review r23 C5: the booth's estimate for a cold GPU is the cold start last observed (the
    typical one before any), reported in the status also while nothing is on its way."""
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, gpu_cold_start_typical_s=500)
    cold = ctl.status()
    assert cold["state"] == "cold" and cold["eta_s"] is None and cold["cold_start_s"] == 500
    await bring_up(ctl, clock, d, router)
    assert ctl.state.last_cold_start_s is not None
    learned = round(ctl.state.last_cold_start_s)
    assert ctl.status()["cold_start_s"] == learned
    await ctl.terminate()
    await ctl.tick()
    again = ctl.status()
    assert again["state"] in {"cold", "draining"} and again["cold_start_s"] == learned != 500


async def test_no_checkpoint_configured_fails_closed(tmp_path, lam):
    """No model name in the source: without ONVIZIT_GPU_CHECKPOINTS nothing is launched, with a clear
    error, by a warm, by the schedule and from a persisted launching state."""
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, gpu_checkpoints={})
    with pytest.raises(GpuUnavailableError, match="checkpoint_not_configured"):
        await ctl.warm()
    assert ctl.status()["state"] == "cold" and ctl.status()["last_error"] == "checkpoint_not_configured"
    ctl.state.state = "launching"
    await ctl.tick()
    assert ctl.state.state == "cold" and d.launch_bodies == []
    sched, _, _ = make_controller(tmp_path, router, gpu_checkpoints={}, gpu_schedule="mon-fri 08:00-17:30")
    await sched.tick()
    assert sched.state.state == "cold" and d.launch_bodies == []


async def test_only_types_with_a_configured_checkpoint_launch(tmp_path, lam):
    """Only the fp8 checkpoint configured: the 4-bit types are skipped, the Hopper type launches."""
    d, router = lam
    d.capacity = {"gpu_1x_a10": ["us-east-1"], "gpu_1x_h100_pcie": ["us-east-1"]}
    ctl, clock, _ = make_controller(
        tmp_path,
        router,
        gpu_checkpoints={"fp8": CHECKPOINTS["fp8"]},
        gpu_instance_types=("gpu_1x_a10", "gpu_1x_h100_pcie"),
    )
    await ctl.warm()
    await ctl.tick()
    assert [b["instance_type_name"] for b in d.launch_bodies] == ["gpu_1x_h100_pcie"]
    assert ctl.state.model_version == f"test-org/test-model-fp8@{FP8_REV[:12]}"


async def test_served_name_defaults_to_the_neutral_logical_name(tmp_path, lam):
    d, router = lam
    ctl, clock, _ = make_controller(tmp_path, router, llm_model="")
    assert ctl.served_model == LOGICAL_MODEL == "designated-model"
    await ctl.warm()
    await ctl.tick()
    assert f"--served-model-name {LOGICAL_MODEL}" in d.launch_bodies[0]["user_data"]
