"""GPU lifecycle controller: cold → launching → loading → ready → draining → cold.

Owner rule: the GPU runs only when needed and never bills while idle. Lambda instances cannot be
stopped, only terminated, so "off" means terminated; the HF weights survive on a persistent
Lambda filesystem in the same region so a warm start skips the download.

Guards: at most one instance; a daily runtime cap; only instances named with our prefix are ever
terminated; startup reconciliation terminates strays so a restart cannot orphan a billing instance.
"""

from __future__ import annotations

import asyncio
import logging
import secrets
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import httpx

from onvizit_inference.config import Settings
from onvizit_inference.egress import EgressPolicy
from onvizit_inference.gpu.lambda_api import Instance, LambdaApiError, LambdaCloud
from onvizit_inference.gpu.profiles import (
    LOGICAL_MODEL,
    PROFILES,
    checkpoint_for,
    has_checkpoint,
    render_user_data,
    tls_host_for_ip,
)
from onvizit_inference.gpu.schedule import ScheduleError, Window, in_window, parse_schedule
from onvizit_inference.gpu.state import StateStore
from onvizit_inference.metrics import Metrics

log = logging.getLogger(__name__)

LAUNCH_SPACING_S = 12.0  # Lambda rate-limits launches to one per 12 s
LAUNCH_GIVE_UP_S = 600.0
ACTIVITY_FRESH_S = 300.0
PROBE_FAILURES_BEFORE_LOADING = 3
#: The smallest ETA reported while the GPU is still on its way (a late cold start is not "now").
ETA_FLOOR_S = 30
DEAD_STATUSES = {"terminated", "terminating", "preempted", "unhealthy"}


@dataclass(frozen=True)
class OpsPolicy:
    """GPU policy set in the ops panel (four-eyes, stored by services/api). None fields fall back to
    this service's own configuration, so no policy means the configured (on-demand) behaviour."""

    schedule: str | None = None
    idle_minutes: int | None = None
    daily_cost_cap_cents: int | None = None

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> OpsPolicy:
        def _int(v: Any) -> int | None:
            return int(v) if isinstance(v, int | float) and not isinstance(v, bool) else None

        schedule = raw.get("schedule")
        return cls(
            schedule=str(schedule) if schedule else None,
            idle_minutes=_int(raw.get("idle_minutes")),
            daily_cost_cap_cents=_int(raw.get("daily_cost_cap_cents")),
        )


class GpuUnavailableError(Exception):
    """Warm refused (controller disabled, or the daily cost cap is reached)."""


class NoCapacityError(Exception):
    """No configured instance type had capacity in any preferred region."""


def _iso(dt: datetime | None) -> str | None:
    return dt.astimezone(UTC).isoformat() if dt else None


def _parse(ts: str | None) -> datetime | None:
    return datetime.fromisoformat(ts) if ts else None


class GpuController:
    def __init__(
        self,
        settings: Settings,
        cloud: LambdaCloud | None,
        store: StateStore,
        policy: EgressPolicy,
        metrics: Metrics,
        http: httpx.AsyncClient,
        *,
        clock: Callable[[], datetime] = lambda: datetime.now(UTC),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        key_factory: Callable[[], str] = lambda: secrets.token_urlsafe(32),
    ) -> None:
        self.settings = settings
        self.cloud = cloud
        self.store = store
        self.policy = policy
        self.metrics = metrics
        self.http = http
        self.clock = clock
        self.sleep = sleep
        self.key_factory = key_factory
        self.tz = ZoneInfo(settings.gpu_timezone)
        self.config_windows = parse_schedule(settings.gpu_schedule) if settings.gpu_schedule else ()
        self.windows: tuple[Window, ...] = self.config_windows
        self.ops_policy = OpsPolicy()
        self.state = store.load()
        self._lock = asyncio.Lock()
        self.reconciled = cloud is None
        self.metrics.set_gpu_state(self.state.state)

    # ------------------------------------------------------------------ public API

    @property
    def enabled(self) -> bool:
        return self.cloud is not None

    @property
    def ready(self) -> bool:
        return self.state.state == "ready"

    def endpoint(self) -> tuple[str, str] | None:
        """(base_url, api_key) of the ready vLLM server, or None."""
        s = self.state
        if s.state != "ready" or not s.tls_host or not s.api_key:
            return None
        return f"https://{s.tls_host}/v1", s.api_key

    def model_version(self) -> str | None:
        return self.state.model_version

    @property
    def served_model(self) -> str:
        """The name vLLM serves: ONVIZIT_LLM_MODEL when set, else the neutral logical name."""
        return self.settings.llm_model or LOGICAL_MODEL

    def launchable_types(self) -> list[str]:
        """Configured instance types with a profile and a configured checkpoint (no checkpoint: never)."""
        return [
            t
            for t in self.settings.gpu_instance_types
            if t in PROFILES and has_checkpoint(t, self.settings.gpu_checkpoints)
        ]

    def touch(self) -> None:
        """Record LLM traffic (keeps the instance from idling out)."""
        self.state.last_used_at = _iso(self.clock())
        self.store.save(self.state)

    def report_activity(self, active_sessions: int) -> None:
        now = self.clock()
        self.state.active_sessions = max(0, active_sessions)
        self.state.active_sessions_at = _iso(now)
        if active_sessions > 0:
            self.state.last_used_at = _iso(now)
        self.store.save(self.state)

    def status(self) -> dict[str, object]:
        s = self.state
        return {
            "state": s.state,
            "since": s.since or None,
            "instance_type": s.instance_type,
            "region": s.region,
            "hourly_cents": s.hourly_cents,
            "last_used_at": s.last_used_at,
            "idle_terminate_at": _iso(self._idle_terminate_at()),
            "runtime_s_today": round(s.runtime_s_today, 1),
            "cost_cents_today": round(s.cost_cents_today, 1),
            "max_runtime_hours_per_day": self.settings.gpu_max_runtime_hours_per_day,
            "enabled": self.enabled,
            "last_error": s.last_error,
            "eta_s": self._eta_s(),
            # Sim review r23 C5: what a whole cold start is expected to take (the last one observed,
            # the typical one before any), so the booth's estimate for a cold GPU is the observed one.
            "cold_start_s": round(s.last_cold_start_s or float(self.settings.gpu_cold_start_typical_s)),
            "cap_reached": self._cap_reached(),
            "cost_cap_reached": self._cost_cap_reached(),
            "daily_cost_cap_cents": self.ops_policy.daily_cost_cap_cents,
            "idle_minutes": self._idle_minutes(),
            "schedule": self.ops_policy.schedule or self.settings.gpu_schedule or None,
            "schedule_source": "panel" if self.ops_policy.schedule else ("config" if self.windows else None),
        }

    def _eta_s(self) -> int | None:
        """Seconds until ready, for the booth's wait screen: 0 when ready; while launching or loading,
        the last observed cold start (the typical one before any) minus the time already spent, never
        below ``ETA_FLOOR_S``; None when cold or draining (nothing is on its way)."""
        s = self.state
        if s.state == "ready":
            return 0
        if s.state not in {"launching", "loading"}:
            return None
        typical = s.last_cold_start_s or float(self.settings.gpu_cold_start_typical_s)
        requested = _parse(s.launch_requested_at)
        spent = (self.clock() - requested).total_seconds() if requested else 0.0
        return max(ETA_FLOOR_S, round(typical - spent))

    async def warm(self) -> dict[str, object]:
        if not self.enabled:
            raise GpuUnavailableError("gpu_controller_disabled")
        async with self._lock:
            self._roll_day(self.clock())
            if self.state.state == "cold":
                if not self.launchable_types():
                    self.state.last_error = "checkpoint_not_configured"
                    self.store.save(self.state)
                    log.error(
                        "gpu warm refused: ONVIZIT_GPU_CHECKPOINTS has no checkpoint for any configured"
                        " instance type (<format>=<org>/<repo>@<revision>)"
                    )
                    raise GpuUnavailableError("checkpoint_not_configured")
                if self._cap_reached():
                    raise GpuUnavailableError("daily_runtime_cap_reached")
                if self._cost_cap_reached():
                    raise GpuUnavailableError("daily_cost_cap_reached")
                self.state.launch_requested_at = _iso(self.clock())
                self.state.last_error = None
                self._set_state("launching")
            self.state.last_used_at = _iso(self.clock())
            self.store.save(self.state)
            return self.status()

    async def terminate(self, reason: str = "operator") -> dict[str, object]:
        async with self._lock:
            await self._begin_drain(reason)
            return self.status()

    # ------------------------------------------------------------------ ops panel (via services/api)

    def apply_ops_policy(self, policy: OpsPolicy) -> None:
        """Panel schedule / idle minutes / daily cost cap. A panel schedule is a keep-warm window:
        pre-warm at its start and no idle shutdown inside it. An unparsable schedule is ignored
        (services/api validates it before the four-eyes approval)."""
        windows = self.config_windows
        if policy.schedule:
            try:
                windows = parse_schedule(policy.schedule)
            except ScheduleError:
                log.warning("ignoring unparsable panel gpu schedule")
                policy = OpsPolicy(None, policy.idle_minutes, policy.daily_cost_cap_cents)
        self.ops_policy = policy
        self.windows = windows

    async def apply_command(self, command: dict[str, Any]) -> str | None:
        """Run a panel start/stop once ("Şimdi başlat" / "Şimdi kapat" by one ops admin, audited in
        services/api). A start still honours the daily cost cap. Returns the resulting state (or the
        refusal code), None when this command was already applied."""
        cid = str(command.get("id") or "")
        if not cid or cid == self.state.last_command_id:
            return None
        kind = command.get("kind")
        outcome: str
        if kind == "start":
            try:
                outcome = str((await self.warm())["state"])
            except GpuUnavailableError as exc:
                outcome = str(exc)
        elif kind == "stop":
            outcome = str((await self.terminate("operator"))["state"])
        else:
            outcome = "unknown_command"
        self.state.last_command_id = cid
        self.store.save(self.state)
        return outcome

    def usage_report(self) -> dict[str, Any] | None:
        """The usage delta to send to services/api. The same report (same report_id) comes back until
        :meth:`ack_usage_report`, so a lost response never counts runtime twice or loses it."""
        s = self.state
        if s.usage_outbox is None and (s.pending_runtime_s > 0 or s.pending_cost_cents > 0):
            s.usage_outbox = {
                "report_id": str(uuid.uuid4()),
                "day": s.day or self.clock().astimezone(self.tz).date().isoformat(),
                "runtime_s": round(s.pending_runtime_s, 3),
                "cost_cents": round(s.pending_cost_cents, 4),
                "instance_type": s.instance_type,
            }
            s.pending_runtime_s = s.pending_cost_cents = 0.0
            self.store.save(s)
        return dict(s.usage_outbox) if s.usage_outbox else None

    def ack_usage_report(self, report_id: str) -> None:
        if self.state.usage_outbox and self.state.usage_outbox.get("report_id") == report_id:
            self.state.usage_outbox = None
            self.store.save(self.state)

    async def reconcile(self) -> None:
        """On startup: keep our tracked instance, terminate any other instance with our prefix."""
        if self.cloud is None:
            return
        async with self._lock:
            own = [i for i in await self.cloud.list_own_instances() if i.status not in DEAD_STATUSES]
            tracked = self.state.instance_id
            keep = tracked if self.state.state in {"launching", "loading", "ready", "draining"} else None
            for inst in own:
                if inst.id != keep:
                    log.warning("terminating stray gpu instance", extra={"instance_id": inst.id})
                    await self.cloud.terminate(inst)
            if keep and keep not in {i.id for i in own}:
                self._reset_cold("instance_gone_on_reconcile")
            elif self.state.tls_host and self.state.state in {"loading", "ready"}:
                self.policy.allow_dynamic(self.state.tls_host)
            self.store.save(self.state)
            self.reconciled = True

    async def try_reconcile(self) -> bool:
        """Best-effort reconcile: a Lambda outage must not stop inference from starting (static fallback)."""
        try:
            await self.reconcile()
        except (httpx.HTTPError, LambdaApiError) as exc:
            self.state.last_error = type(exc).__name__
            log.warning("gpu reconcile failed; will retry", extra={"error_type": type(exc).__name__})
            return False
        return True

    async def run(self) -> None:
        while True:
            try:
                # Never launch before strays are known: retry the reconcile until it succeeds.
                if self.reconciled or await self.try_reconcile():
                    await self.tick()
            except (httpx.HTTPError, LambdaApiError) as exc:
                self.state.last_error = type(exc).__name__
                log.warning("gpu tick failed", extra={"error_type": type(exc).__name__})
            await self.sleep(self.settings.gpu_tick_s)

    async def tick(self) -> None:
        if self.cloud is None:
            return
        async with self._lock:
            now = self.clock()
            self._roll_day(now)
            self._account(now)
            handler = {
                "cold": self._tick_cold,
                "launching": self._tick_launching,
                "loading": self._tick_loading,
                "ready": self._tick_ready,
                "draining": self._tick_draining,
            }[self.state.state]
            await handler(now)
            self.store.save(self.state)

    # ------------------------------------------------------------------ state handlers

    async def _tick_cold(self, now: datetime) -> None:
        if not self.windows or self._cap_reached() or self._cost_cap_reached():
            return
        if not self.launchable_types():
            self.state.last_error = "checkpoint_not_configured"
            return
        local = now.astimezone(self.tz)
        lead = timedelta(minutes=self.settings.gpu_prewarm_lead_minutes)
        today = local.date().isoformat()
        if in_window(self.windows, local, lead) and self.state.last_prewarm_day != today:
            self.state.last_prewarm_day = today
            self.state.launch_requested_at = _iso(now)
            self.state.last_used_at = _iso(now)
            self._set_state("launching")

    async def _tick_launching(self, now: datetime) -> None:
        assert self.cloud is not None
        if self.state.instance_id is None:
            if not self.launchable_types():
                self._reset_cold("checkpoint_not_configured")
                return
            requested = _parse(self.state.launch_requested_at) or now
            try:
                await self._launch(now)
            except NoCapacityError:
                self.metrics.gpu_launches.labels(outcome="no_capacity").inc()
                self.state.last_error = "no_capacity"
                if (now - requested).total_seconds() > LAUNCH_GIVE_UP_S:
                    self._reset_cold("no_capacity")
            return
        inst = await self.cloud.get_instance(self.state.instance_id)
        if inst is None or inst.status in DEAD_STATUSES:
            await self._cleanup_dead(inst, "instance_failed_to_boot")
            return
        if inst.status == "active" and inst.ip:
            self.state.ip = inst.ip
            self.state.tls_host = tls_host_for_ip(inst.ip)
            self.policy.allow_dynamic(self.state.tls_host)
            self._set_state("loading")

    async def _tick_loading(self, now: datetime) -> None:
        if await self._probe():
            self.state.ready_at = _iso(now)
            self.state.probe_failures = 0
            launched = _parse(self.state.launch_requested_at)
            if launched:
                cold_start = (now - launched).total_seconds()
                self.metrics.gpu_cold_start.observe(cold_start)
                self.state.last_cold_start_s = cold_start
            self.state.last_used_at = self.state.last_used_at or _iso(now)
            self._set_state("ready")
            return
        since = _parse(self.state.since) or now
        if (now - since).total_seconds() > self.settings.gpu_load_timeout_s:
            await self._begin_drain("load_timeout")

    async def _tick_ready(self, now: datetime) -> None:
        if self._cap_reached():
            await self._begin_drain("daily_runtime_cap")
            return
        if self._cost_cap_reached():
            await self._begin_drain("daily_cost_cap")
            return
        if await self._probe():
            self.state.probe_failures = 0
        else:
            self.state.probe_failures += 1
            if self.state.probe_failures >= PROBE_FAILURES_BEFORE_LOADING:
                self._set_state("loading")
                return
        idle_at = self._idle_terminate_at()
        if idle_at is not None and now >= idle_at:
            await self._begin_drain("idle")

    async def _tick_draining(self, now: datetime) -> None:
        assert self.cloud is not None
        if self.state.instance_id is None:
            self._reset_cold(self.state.drain_reason)
            return
        inst = await self.cloud.get_instance(self.state.instance_id)
        if inst is None or inst.status == "terminated":
            self._reset_cold(self.state.drain_reason)
        elif inst.status != "terminating":
            await self.cloud.terminate(inst)

    # ------------------------------------------------------------------ helpers

    def _filesystem_for(self, region: str) -> str:
        if region in self.settings.gpu_filesystems:
            return self.settings.gpu_filesystems[region]
        primary = self.settings.gpu_regions[0] if self.settings.gpu_regions else region
        name = self.settings.gpu_filesystem_name
        return name if region == primary else f"{name}-{region}"

    async def _launch(self, now: datetime) -> None:
        assert self.cloud is not None
        # Hard cap: one instance. Anything of ours still alive and untracked is a stray.
        for inst in await self.cloud.list_own_instances():
            if inst.status not in DEAD_STATUSES:
                await self.cloud.terminate(inst)
        offers = await self.cloud.offers()
        attempted = False
        for itype in self.launchable_types():
            offer = offers.get(itype)
            if offer is None:
                continue
            checkpoint = checkpoint_for(itype, self.settings.gpu_checkpoints)
            preferred = self.settings.gpu_regions or offer.regions
            for region in [r for r in preferred if r in offer.regions]:
                if attempted:
                    await self.sleep(LAUNCH_SPACING_S)
                attempted = True
                fs = await self.cloud.ensure_filesystem(self._filesystem_for(region), region)
                ruleset = await self.cloud.ensure_firewall_ruleset(
                    self.settings.gpu_firewall_ruleset_name, region, self.settings.gpu_source_network
                )
                ssh_key = await self.cloud.ensure_ssh_key(self.settings.gpu_ssh_key_name)
                api_key = self.settings.gpu_vllm_api_key or self.key_factory()
                user_data = render_user_data(
                    self.settings.user_data_template_path,
                    instance_type=itype,
                    api_key=api_key,
                    filesystem=fs,
                    checkpoints=self.settings.gpu_checkpoints,
                    served_model=self.served_model,
                )
                name = f"{self.settings.gpu_name_prefix}-{now.strftime('%Y%m%d%H%M%S')}"
                try:
                    instance_id = await self.cloud.launch(
                        name=name,
                        region=region,
                        instance_type=itype,
                        ssh_key_name=ssh_key,
                        user_data=user_data,
                        file_system_names=[fs],
                        firewall_ruleset_id=ruleset,
                        image_id=self.settings.gpu_image_id or None,
                    )
                except LambdaApiError as exc:
                    if exc.capacity or exc.rate_limited:
                        continue
                    raise
                self.metrics.gpu_launches.labels(outcome="launched").inc()
                s = self.state
                s.instance_id, s.instance_name, s.instance_type, s.region = instance_id, name, itype, region
                s.hourly_cents = offer.price_cents_per_hour
                s.api_key = api_key
                s.model_version = checkpoint.model_version
                s.launched_at = _iso(now)
                s.last_tick_at = _iso(now)
                s.last_error = None
                return
        raise NoCapacityError

    async def _probe(self) -> bool:
        s = self.state
        if not s.tls_host or not s.api_key:
            return False
        try:
            resp = await self.http.get(
                f"https://{s.tls_host}/v1/models",
                headers={"Authorization": f"Bearer {s.api_key}"},
                timeout=5.0,
            )
        except httpx.HTTPError:
            return False
        if resp.status_code != 200:
            return False
        try:
            ids = {m.get("id") for m in resp.json().get("data", [])}
        except ValueError:
            return False
        return self.served_model in ids

    async def _begin_drain(self, reason: str) -> None:
        if self.state.state == "cold":
            return
        self.state.drain_reason = reason
        if self.state.tls_host:
            self.policy.revoke_dynamic(self.state.tls_host)
        if self.state.instance_id and self.cloud is not None:
            inst = await self.cloud.get_instance(self.state.instance_id)
            if inst is not None and inst.status not in {"terminated", "terminating"}:
                await self.cloud.terminate(inst)
        self._set_state("draining")

    async def _cleanup_dead(self, inst: Instance | None, reason: str) -> None:
        if inst is not None and inst.status not in {"terminated", "terminating"} and self.cloud is not None:
            await self.cloud.terminate(inst)
        self.metrics.gpu_launches.labels(outcome="failed").inc()
        self._reset_cold(reason)

    def _reset_cold(self, reason: str | None) -> None:
        s = self.state
        if s.tls_host:
            self.policy.revoke_dynamic(s.tls_host)
        s.instance_id = s.instance_name = s.ip = s.tls_host = s.api_key = None
        s.instance_type = s.region = s.model_version = None
        s.launched_at = s.ready_at = s.launch_requested_at = None
        s.hourly_cents = 0
        s.probe_failures = 0
        s.last_error = reason if reason not in {"idle", "operator"} else s.last_error
        self._set_state("cold")

    def _set_state(self, new: str) -> None:
        self.state.state = new
        self.state.since = _iso(self.clock()) or ""
        self.metrics.set_gpu_state(new)

    def _roll_day(self, now: datetime) -> None:
        today = now.astimezone(self.tz).date().isoformat()
        if self.state.day != today:
            self.state.day = today
            self.state.runtime_s_today = 0.0
            self.state.cost_cents_today = 0.0
            self.metrics.gpu_cost_today.set(0)

    def _account(self, now: datetime) -> None:
        s = self.state
        last = _parse(s.last_tick_at)
        s.last_tick_at = _iso(now)
        if s.instance_id is None or last is None:
            return
        delta = max(0.0, (now - last).total_seconds())
        cost = delta / 3600.0 * s.hourly_cents
        s.runtime_s_today += delta
        s.cost_cents_today += cost
        s.pending_runtime_s += delta
        s.pending_cost_cents += cost
        self.metrics.gpu_seconds.inc(delta)
        self.metrics.gpu_cost_today.set(s.cost_cents_today / 100.0)

    def _cap_reached(self) -> bool:
        return self.state.runtime_s_today >= self.settings.gpu_max_runtime_hours_per_day * 3600.0

    def _cost_cap_reached(self) -> bool:
        cap = self.ops_policy.daily_cost_cap_cents
        return cap is not None and self.state.cost_cents_today >= cap

    def _idle_minutes(self) -> int:
        return self.ops_policy.idle_minutes or self.settings.gpu_idle_minutes

    def _hold(self) -> bool:
        """Keep warm inside the schedule: always for a panel schedule, opt-in for the env schedule."""
        return bool(self.ops_policy.schedule) or self.settings.gpu_schedule_hold

    def _idle_terminate_at(self) -> datetime | None:
        s = self.state
        if s.state != "ready":
            return None
        now = self.clock()
        if self._hold() and self.windows and in_window(self.windows, now.astimezone(self.tz)):
            return None
        activity_at = _parse(s.active_sessions_at)
        if s.active_sessions > 0 and activity_at and (now - activity_at).total_seconds() < ACTIVITY_FRESH_S:
            return None
        anchors = [t for t in (_parse(s.last_used_at), _parse(s.ready_at)) if t]
        base = max(anchors) if anchors else now
        return base + timedelta(minutes=self._idle_minutes())
