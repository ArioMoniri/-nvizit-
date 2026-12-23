"""Scheduled database backups: taken, verified, copied off the machine when a folder is set, pruned.

Where the pod runs under ``onvizitctl run`` (no systemd, the on-site container), the supervisor calls
:func:`scheduled_round` every hour; under systemd, ``onvizit-backup.timer`` runs ``onvizitctl db backup
--scheduled`` hourly. A round takes a backup only when one is due (``backup.interval_hours`` since the
last good one, or an hour after a failed one), so both are cheap to call often.

A round: ``pg_dump`` to ``var/backups/onvizit-<UTC stamp>.dump`` (owner-only), then the dump is read back
with ``pg_restore --list`` and must list table data, then its SHA-256 goes next to it, then it is copied to
``backup.copy_to`` when set (a folder on another disk or a mounted share: written under a temporary name
and renamed, so a half-copied file never has a dump's name), then the oldest scheduled dumps beyond
``backup.keep`` go, here and in the copy folder. Dumps made before an upgrade (``pre-<version>.dump``) are
kept for the newest :data:`KEEP_PRE_UPGRADE`; anything else in the folder (a drill's dump, a file the
operator put there) is never touched.

``var/backups/last.json`` says how the last round went; ``onvizitctl health`` reads it (the ``backup``
line). It holds times, sizes, counts and codes only, never an address or a path outside the folder.
"""

from __future__ import annotations

import contextlib
import datetime as dt
import hashlib
import json
import os
import re
import shutil
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from onvizit_ctl import localdb
from onvizit_ctl.config import Bootstrap, ConfigError

STATE_FILE = "last.json"
SCHEDULED = re.compile(r"^onvizit-\d{8}T\d{6}Z\.dump$")
PRE_UPGRADE = re.compile(r"^pre-[A-Za-z0-9._+-]+\.dump$")
KEEP_PRE_UPGRADE = 2
#: After a failed round the next one is due this much later (the round itself runs hourly).
RETRY_S = 3600


def folder(cfg: Bootstrap) -> Path:
    return cfg.prefix / "var" / "backups"


def read_state(cfg: Bootstrap) -> dict[str, Any] | None:
    try:
        doc = json.loads((folder(cfg) / STATE_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def _write_state(cfg: Bootstrap, doc: dict[str, Any]) -> None:
    path = folder(cfg) / STATE_FILE
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.tmp")
    tmp.write_text(json.dumps(doc, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)


def _stamp(at: float) -> str:
    return dt.datetime.fromtimestamp(at, dt.UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _epoch(text: Any) -> float | None:
    if not isinstance(text, str):
        return None
    try:
        return dt.datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(tzinfo=dt.UTC).timestamp()
    except ValueError:
        return None


def due(cfg: Bootstrap, now: float) -> bool:
    """A backup is due: scheduling is on and the last good one is ``interval_hours`` old (or there is
    none), and the last attempt did not fail within the hour."""
    if not cfg.backup.enabled:
        return False
    state = read_state(cfg) or {}
    attempted = _epoch(state.get("attempted_at"))
    if state.get("status") == "failed" and attempted is not None and now - attempted < RETRY_S:
        return False
    last_ok = _epoch(state.get("ok_at"))
    return last_ok is None or now - last_ok >= cfg.backup.interval_hours * 3600 - 60


def verify(cfg: Bootstrap, dump: Path) -> int:
    """The number of tables whose data the dump holds, read back with ``pg_restore --list``; raises
    ConfigError when it cannot be read or holds none."""
    listing = localdb._run([localdb._tool(cfg, "pg_restore"), "--list", str(dump)], timeout=900)  # noqa: SLF001
    tables = sum(1 for line in listing.splitlines() if " TABLE DATA " in line)
    if tables == 0:
        raise ConfigError("the dump lists no table data")
    return tables


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _copy(dump: Path, target: Path) -> None:
    target.mkdir(parents=True, exist_ok=True)
    tmp = target / f".{dump.name}.partial"
    old = os.umask(0o077)
    try:
        shutil.copyfile(dump, tmp)
        shutil.copyfile(dump.with_name(dump.name + ".sha256"), target / f"{dump.name}.sha256")
        os.replace(tmp, target / dump.name)
    finally:
        os.umask(old)
        with contextlib.suppress(FileNotFoundError):
            tmp.unlink()


def prune(where: Path, keep: int, keep_pre_upgrade: int = KEEP_PRE_UPGRADE) -> list[str]:
    """Removes the oldest scheduled dumps beyond ``keep`` and pre-upgrade dumps beyond
    ``keep_pre_upgrade``; returns the names removed. Nothing else is touched."""
    removed: list[str] = []
    if not where.is_dir():
        return removed
    # Scheduled dumps by the UTC stamp in their name (a copy keeps no modification time); pre-upgrade
    # dumps by modification time (their names are versions).
    for pattern, limit, key in (
        (SCHEDULED, keep, lambda p: p.name),
        (PRE_UPGRADE, keep_pre_upgrade, lambda p: f"{p.stat().st_mtime:020.6f}{p.name}"),
    ):
        found = sorted(
            (p for p in where.iterdir() if p.is_file() and pattern.match(p.name)), key=key, reverse=True
        )
        for old in found[limit:]:
            for path in (old, old.with_name(old.name + ".sha256")):
                with contextlib.suppress(FileNotFoundError):
                    path.unlink()
            removed.append(old.name)
    return removed


def take(
    cfg: Bootstrap,
    *,
    now: Callable[[], float] = time.time,
    backup: Callable[[Bootstrap, Path], Path] | None = None,
    check: Callable[[Bootstrap, Path], int] | None = None,
) -> dict[str, Any]:
    """One backup now, verified, copied and pruned; the state written to ``last.json`` is returned.
    Never raises for a failed backup: the state says ``failed`` and why."""
    backup, check = backup or localdb.backup, check or verify
    started = now()
    state = read_state(cfg) or {}
    state.update(attempted_at=_stamp(started))
    dest = folder(cfg) / f"onvizit-{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime(started))}.dump"
    try:
        backup(cfg, dest)
        tables = check(cfg, dest)
        dest.with_name(dest.name + ".sha256").write_text(f"{sha256(dest)}  {dest.name}\n", encoding="utf-8")
    except (ConfigError, OSError) as exc:
        with contextlib.suppress(FileNotFoundError):
            dest.unlink()
        reason = str(exc).replace(str(cfg.prefix), "<prefix>")[:200]
        state.update(status="failed", reason=reason)
        _write_state(cfg, state)
        return state
    copied: str = "off"
    if cfg.backup.copy_to is not None:
        try:
            _copy(dest, cfg.backup.copy_to)
            prune(cfg.backup.copy_to, cfg.backup.keep)
            copied = "ok"
        except OSError as exc:
            copied = f"failed:{type(exc).__name__}"
    prune(folder(cfg), cfg.backup.keep)
    kept = sum(1 for p in folder(cfg).iterdir() if SCHEDULED.match(p.name))
    state = {
        "status": "ok",
        "ok_at": _stamp(started),
        "attempted_at": _stamp(started),
        "file": dest.name,
        "bytes": dest.stat().st_size,
        "tables": tables,
        "seconds": round(now() - started, 1),
        "kept": kept,
        "copied": copied,
    }
    _write_state(cfg, state)
    return state


def scheduled_round(
    cfg: Bootstrap, *, now: Callable[[], float] = time.time, **parts: Any
) -> dict[str, Any] | None:
    """A backup when one is due (:func:`due`), else None."""
    if not due(cfg, now()):
        return None
    return take(cfg, now=now, **parts)
