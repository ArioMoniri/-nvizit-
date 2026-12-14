"""Persisted GPU controller state (small JSON file, 0600) so a restart never orphans an instance."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import asdict, dataclass, fields
from pathlib import Path


@dataclass
class GpuState:
    state: str = "cold"  # cold | launching | loading | ready | draining
    since: str = ""
    instance_id: str | None = None
    instance_name: str | None = None
    instance_type: str | None = None
    region: str | None = None
    hourly_cents: int = 0
    ip: str | None = None
    tls_host: str | None = None
    api_key: str | None = None
    model_version: str | None = None
    launch_requested_at: str | None = None
    launched_at: str | None = None
    ready_at: str | None = None
    last_used_at: str | None = None
    last_tick_at: str | None = None
    active_sessions: int = 0
    active_sessions_at: str | None = None
    day: str = ""
    runtime_s_today: float = 0.0
    cost_cents_today: float = 0.0
    last_prewarm_day: str = ""
    probe_failures: int = 0
    last_error: str | None = None
    last_cold_start_s: float | None = None
    drain_reason: str | None = None
    # Usage ledger outbox for services/api (gpu_usage): runtime/cost not yet reported, and the frozen
    # report being sent (same report_id on every retry until acknowledged).
    pending_runtime_s: float = 0.0
    pending_cost_cents: float = 0.0
    usage_outbox: dict | None = None
    # Last ops-panel start/stop command applied (each command runs once, also across restarts).
    last_command_id: str | None = None


class StateStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> GpuState:
        if not self.path.is_file():
            return GpuState()
        raw = json.loads(self.path.read_text(encoding="utf-8"))
        known = {f.name for f in fields(GpuState)}
        return GpuState(**{k: v for k, v in raw.items() if k in known})

    def save(self, state: GpuState) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".gpu-state.")
        try:
            os.fchmod(fd, 0o600)
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(asdict(state), fh, sort_keys=True)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
