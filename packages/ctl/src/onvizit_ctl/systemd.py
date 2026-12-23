"""systemd units from the process table, for a pod whose operator has a service manager.

Nothing in a unit is a setting or a secret: each unit runs ``onvizitctl exec <process>``, which renders
the environment from the bootstrap file and the secrets file at start. ``config/systemd/`` holds the
templates (``@PREFIX@``, ``@USER@``, ``@ONVIZITCTL@``); :func:`render` fills them for one machine.
Where there is no systemd, ``onvizitctl run`` does the same job in the foreground.
"""

from __future__ import annotations

import shutil
import signal
from collections.abc import Callable
from pathlib import Path

from onvizit_ctl import processes, resources
from onvizit_ctl.config import Bootstrap

TARGET = "onvizit.target"
RUNTIME_DIR = Path("/run/systemd/system")
_DESCRIPTIONS = {
    "postgres": "Önvizit database (the bundled PostgreSQL)",
    "api": "Önvizit API",
    "inference": "Önvizit inference service",
    "gateway-booth": "Önvizit patient booth gateway",
    "gateway-admin": "Önvizit admin panel gateway",
}


def unit_name(process: str) -> str:
    return f"onvizit-{process}.service"


def _service(
    spec: processes.ProcessSpec,
    *,
    limit: resources.Limit,
    prefix: str,
    config_path: str,
    ctl: str,
    user: str | None,
    user_units: bool,
) -> str:
    after = " ".join(["network-online.target", *(unit_name(a) for a in spec.after)])
    lines = [
        "[Unit]",
        f"Description={_DESCRIPTIONS.get(spec.name, 'Önvizit stand-in server (' + spec.name + ')')}",
        f"After={after}",
        f"PartOf={TARGET}",
        "",
        "[Service]",
        "Type=exec",
    ]
    if not user_units:
        lines.append(f"User={user}")
    lines += [
        f"WorkingDirectory={prefix}",
        f"ExecStart={ctl} --config {config_path} exec {spec.name}",
        "Restart=always",
        "RestartSec=2",
        f"KillSignal={signal.Signals(spec.stop_signal).name}",
        "TimeoutStopSec=30",
        "LimitCORE=0",
        "UMask=0077",
        "NoNewPrivileges=true",
    ]
    # [limits.<process>]: enforced by the kernel here (under `onvizitctl run` the supervisor restarts a
    # process over its memory and reports its CPU).
    if limit.memory_mb:
        lines += [f"MemoryHigh={limit.memory_mb * 9 // 10}M", f"MemoryMax={limit.memory_mb}M"]
    if limit.cpu_percent:
        lines.append(f"CPUQuota={limit.cpu_percent}%")
    if not user_units:
        # Root-managed units only: a user manager cannot set up these namespaces everywhere.
        lines += [
            "ProtectSystem=strict",
            "PrivateTmp=true",
            f"ReadWritePaths={prefix}/var {prefix}/etc",
        ]
    lines += ["", "[Install]", f"WantedBy={TARGET}", ""]
    return "\n".join(lines)


BACKUP_SERVICE, BACKUP_TIMER = "onvizit-backup.service", "onvizit-backup.timer"
#: Where a copy folder set in the admin panel may be written by the backup unit (``ProtectSystem=strict``).
PANEL_COPY_ROOTS = ("-/mnt", "-/media", "-/srv")


def _backup_units(
    *, prefix: str, config_path: str, ctl: str, user: str | None, user_units: bool, copy_to: str = ""
) -> dict[str, str]:
    """The scheduled database backup: an hourly timer whose service takes one only when it is due
    (``onvizitctl db backup --scheduled``, :mod:`onvizit_ctl.backups`)."""
    service = [
        "[Unit]",
        "Description=Önvizit scheduled database backup",
        f"After=network-online.target {unit_name('api')}",
        "",
        "[Service]",
        "Type=oneshot",
    ]
    if not user_units:
        service.append(f"User={user}")
    service += [
        f"WorkingDirectory={prefix}",
        f"ExecStart={ctl} --config {config_path} db backup --scheduled",
        "UMask=0077",
        "NoNewPrivileges=true",
        "LimitCORE=0",
    ]
    if not user_units:
        # backup.copy_to of the file is written too; one set in the admin panel later (decision 186) is
        # usually a share under /mnt, /media or /srv ("-": skipped where the folder does not exist). A
        # panel folder anywhere else is read-only here: the round says its copy failed.
        writable = " ".join(p for p in (f"{prefix}/var", copy_to, *PANEL_COPY_ROOTS) if p)
        service += ["ProtectSystem=strict", "PrivateTmp=true", f"ReadWritePaths={writable}"]
    timer = [
        "[Unit]",
        "Description=Önvizit scheduled database backup (hourly check)",
        f"PartOf={TARGET}",
        "",
        "[Timer]",
        "OnBootSec=5min",
        "OnUnitActiveSec=1h",
        "",
        "[Install]",
        f"WantedBy={TARGET}",
        "",
    ]
    return {BACKUP_SERVICE: "\n".join([*service, ""]), BACKUP_TIMER: "\n".join(timer)}


def _target(specs: tuple[processes.ProcessSpec, ...], *, user_units: bool) -> str:
    return "\n".join(
        [
            "[Unit]",
            "Description=Önvizit (all processes)",
            "Wants=" + " ".join([*(unit_name(s.name) for s in specs), BACKUP_TIMER]),
            "After=network-online.target",
            "",
            "[Install]",
            f"WantedBy={'default.target' if user_units else 'multi-user.target'}",
            "",
        ]
    )


def _units(cfg: Bootstrap, **fields: object) -> dict[str, str]:
    specs = processes.table(cfg)
    user_units = bool(fields["user_units"])
    units = {
        unit_name(spec.name): _service(spec, limit=cfg.limit(spec.name), **fields)  # type: ignore[arg-type]
        for spec in specs
    }
    copy_to = str(cfg.backup.copy_to) if cfg.backup.copy_to is not None else ""
    units.update(_backup_units(**fields, copy_to=copy_to))  # type: ignore[arg-type]
    units[TARGET] = _target(specs, user_units=user_units)
    return units


def templates(cfg: Bootstrap) -> dict[str, str]:
    """The files of ``config/systemd/``: root-managed units with the three fields left open."""
    return _units(
        cfg,
        prefix="@PREFIX@",
        config_path="@PREFIX@/etc/onvizit.toml",
        ctl="@ONVIZITCTL@",
        user="@USER@",
        user_units=False,
    )


def render(
    cfg: Bootstrap, *, ctl: Path, service_user: str | None = None, user_units: bool = False
) -> dict[str, str]:
    """Units for this machine. ``user_units`` is for an operator without root (``systemctl --user``)."""
    if not user_units and not service_user:
        raise ValueError("root-managed units need the service user's name")
    return _units(
        cfg,
        prefix=str(cfg.prefix),
        config_path=str(cfg.path),
        ctl=str(ctl),
        user=service_user,
        user_units=user_units,
    )


def available(*, runtime: Path = RUNTIME_DIR, which: Callable[[str], str | None] = shutil.which) -> bool:
    """True when this machine was started by systemd and its tool is installed."""
    return runtime.is_dir() and which("systemctl") is not None


def _systemctl(user_units: bool) -> list[str]:
    return ["systemctl", "--user"] if user_units else ["systemctl"]


def restart_command(process: str | None, *, user_units: bool) -> list[str]:
    return [*_systemctl(user_units), "restart", unit_name(process) if process else TARGET]


def stop_command(*, user_units: bool) -> list[str]:
    return [*_systemctl(user_units), "stop", TARGET]


def status_command(*, user_units: bool) -> list[str]:
    return [*_systemctl(user_units), "--no-pager", "status", "onvizit-*"]
