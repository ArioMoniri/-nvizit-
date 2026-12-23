"""The installed releases under the prefix: list them, prune the old ones, roll back.

    onvizitctl release list [--json]                 every release folder: current, previous, kept, old
    onvizitctl release prune [--keep N] [--dry-run]  remove what an upgrade left behind (default: keep 1
                                                     previous release); install.sh runs it after a healthy
                                                     upgrade
    onvizitctl release rollback [--to VERSION]       switch back with the current release's install.sh
                                                     (--rollback: database check, stop, switch, start)

What prune removes, and only that:

* release folders (``<prefix>/<version>/`` with a ``BUNDLE.env`` naming that version) other than the
  running one (``current``), the rollback target (``previous``) and the N newest others counting it;
* release folders an interrupted install left half-copied (no ``.complete``);
* leftovers of interrupted steps: ``.current.new`` / ``.previous.new`` links, ``etc/.check-*.toml``,
  ``var/.media-import`` and ``var/.media-old``, the pip cache under ``var/.cache/pip``;
* unpacked bundles the ``.run`` file left in ``$TMPDIR`` or ``/var/tmp`` (``onvizit-bundle.*``) when the
  extraction was cut off, older than an hour.

Never: ``etc/`` (bootstrap file, keys, secrets, certificates), ``var/pgdata`` (the bundled database),
``var/objects``, ``var/media`` (the imported media pack), ``var/backups``, ``var/log``, the database itself.

Every prune and rollback is appended to ``var/log/release-audit.jsonl`` (who, when, what was removed and
kept). Prune refuses while an ``install.sh`` holds the installer lock, so it never removes a release that is
being copied.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import pwd
import shutil
import subprocess
import sys
import time
from collections.abc import Iterator
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import Bootstrap

AUDIT = "release-audit.jsonl"
#: install.sh sets this when it runs prune while holding the installer lock itself.
LOCK_HELD_ENV = "ONVIZIT_INSTALL_LOCK_HELD"
#: install.sh names the folder it runs from, so that prune never takes the running installer's bundle.
BUNDLE_DIR_ENV = "ONVIZIT_BUNDLE_DIR"
_NOT_RELEASES = frozenset({"etc", "var", "bin"})
_KIT_AGE_S = 3600


class ReleaseError(Exception):
    """A refusal; the message is safe to print."""


@dataclass(frozen=True)
class Release:
    version: str
    path: Path
    complete: bool
    installed_at: float
    schema_head: str
    role: str = "old"  # current | previous | kept | old | incomplete

    def summary(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "role": self.role,
            "complete": self.complete,
            "installed_at": _iso(self.installed_at),
            "schema_head": self.schema_head,
            "bytes": size_of(self.path),
        }


@dataclass
class Plan:
    current: str
    previous: str
    keep: list[str] = field(default_factory=list)
    remove: list[tuple[Path, str]] = field(default_factory=list)  # (path, kind)


def _iso(stamp: float) -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(stamp))


def size_of(path: Path) -> int:
    if path.is_symlink() or path.is_file():
        try:
            return path.lstat().st_size
        except OSError:
            return 0
    total = 0
    for root, _dirs, files in os.walk(path):
        for name in files:
            with contextlib.suppress(OSError):
                total += os.lstat(os.path.join(root, name)).st_size
    return total


def _env_value(path: Path, key: str) -> str:
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith(f"{key}="):
                return line.split("=", 1)[1].strip()
    except OSError:
        return ""
    return ""


def _link(prefix: Path, name: str) -> str:
    link = prefix / name
    if not link.is_symlink():
        return ""
    return Path(os.readlink(link)).name


def releases(prefix: Path) -> list[Release]:
    """Every release folder under the prefix, newest install first, each with its role."""
    current, previous = _link(prefix, "current"), _link(prefix, "previous")
    found: list[Release] = []
    if not prefix.is_dir():
        return found
    for path in prefix.iterdir():
        if path.is_symlink() or not path.is_dir() or path.name in _NOT_RELEASES:
            continue
        env = path / "BUNDLE.env"
        if _env_value(env, "VERSION") != path.name:
            continue  # not a release folder: never ours to touch
        complete = (path / ".complete").is_file()
        stamp = (path / ".complete").stat().st_mtime if complete else path.stat().st_mtime
        found.append(Release(path.name, path, complete, stamp, _env_value(env, "SCHEMA_HEAD")))
    found.sort(key=lambda r: (r.installed_at, r.version), reverse=True)
    roles: list[Release] = []
    for release in found:
        role = "old"
        if release.version == current:
            role = "current"
        elif release.version == previous:
            role = "previous"
        elif not release.complete:
            role = "incomplete"
        roles.append(replace(release, role=role))
    return roles


def _kit_leftovers(owner: int) -> list[Path]:
    """Unpacked bundles of an interrupted ``sh onvizit-*.run`` (selfextract.sh's work folders)."""
    running = os.environ.get(BUNDLE_DIR_ENV, "")
    roots = {Path("/var/tmp")}  # noqa: S108 (where selfextract.sh unpacks)
    if os.environ.get("TMPDIR"):
        roots.add(Path(os.environ["TMPDIR"]))
    found = []
    now = time.time()
    for root in sorted(roots):
        try:
            candidates = sorted(root.glob("onvizit-bundle.*"))
        except OSError:
            continue
        for path in candidates:
            try:
                info = path.lstat()
            except OSError:
                continue
            if path.is_symlink() or not path.is_dir() or now - info.st_mtime < _KIT_AGE_S:
                continue
            if owner != 0 and info.st_uid != owner:
                continue
            if running and (running == str(path) or running.startswith(f"{path}/")):
                continue
            inner = [p for p in path.iterdir() if p.name.startswith("onvizit-")]
            if inner and all((p / "BUNDLE.env").is_file() for p in inner):
                found.append(path)
    return found


def _stale(cfg: Bootstrap) -> list[tuple[Path, str]]:
    prefix = cfg.prefix
    items: list[tuple[Path, str]] = []
    for name in (".current.new", ".previous.new"):
        if (prefix / name).is_symlink():
            items.append((prefix / name, "link left by an interrupted switch"))
    etc = cfg.path.parent
    items += [(p, "check copy of the bootstrap file") for p in sorted(etc.glob(".check-*.toml"))]
    for name in (".media-import", ".media-old"):
        if (cfg.media.parent / name).exists():
            items.append((cfg.media.parent / name, "interrupted media import"))
    pip_cache = prefix / "var" / ".cache" / "pip"  # HOME of the service account is var/
    if pip_cache.is_dir():
        items.append((pip_cache, "package cache"))
    items += [(p, "unpacked bundle") for p in _kit_leftovers(os.geteuid())]
    return items


def plan(cfg: Bootstrap, keep: int) -> Plan:
    """What prune would remove. ``keep``: previous releases kept besides the running one (1 or more);
    the rollback target is always one of them."""
    if keep < 1:
        raise ReleaseError("--keep is 1 or more: the rollback target is always kept")
    prefix = cfg.prefix
    current, previous = _link(prefix, "current"), _link(prefix, "previous")
    if not current or not (prefix / current / ".complete").is_file():
        raise ReleaseError(f"no installed release under {prefix} (the current link is missing)")
    if previous and not (prefix / previous / ".complete").is_file():
        previous = ""  # a dangling previous link: nothing to roll back to
    result = Plan(current, previous)
    kept = [current] + ([result.previous] if result.previous else [])
    others = 0 if not result.previous else 1
    for release in releases(prefix):
        if release.version in kept:
            continue
        if release.complete and others < keep:
            kept.append(release.version)
            others += 1
            continue
        result.remove.append((release.path, "release" if release.complete else "incomplete release"))
    result.keep = kept
    result.remove += _stale(cfg)
    return result


@contextlib.contextmanager
def installer_lock() -> Iterator[None]:
    """The lock ``install.sh`` holds; prune never runs beside an installer."""
    if os.environ.get(LOCK_HELD_ENV) == "1":
        yield
        return
    path = Path(os.environ.get("TMPDIR") or "/tmp") / "onvizit-install.lock"  # noqa: S108 (install.sh's lock)
    try:
        handle = path.open("a")
    except PermissionError:
        try:
            handle = path.open()  # root's lock file: a shared read still takes the lock
        except FileNotFoundError:  # pragma: no cover - raced with its removal: no installer runs
            yield
            return
    with handle:
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise ReleaseError("an install.sh is running; prune again when it has finished") from None
        try:
            yield
        finally:
            fcntl.flock(handle, fcntl.LOCK_UN)


def _who() -> str:
    try:
        name = pwd.getpwuid(os.getuid()).pw_name
    except KeyError:
        name = str(os.getuid())
    return name + (" (via install.sh)" if os.environ.get(LOCK_HELD_ENV) == "1" else "")


def audit(cfg: Bootstrap, record: dict[str, Any]) -> None:
    """One JSON line in var/log/release-audit.jsonl; owned like the log folder."""
    log = cfg.log_dir / AUDIT
    line = json.dumps({"time": _iso(time.time()), "by": _who(), **record}, sort_keys=True)
    cfg.log_dir.mkdir(parents=True, exist_ok=True)
    fresh = not log.exists()
    with log.open("a", encoding="utf-8") as handle:
        handle.write(line + "\n")
    if fresh and os.geteuid() == 0:
        info = cfg.log_dir.stat()
        with contextlib.suppress(OSError):
            os.chown(log, info.st_uid, info.st_gid)


def _remove(path: Path) -> None:
    if path.is_symlink() or path.is_file():
        path.unlink(missing_ok=True)
    else:
        shutil.rmtree(path)


def prune(cfg: Bootstrap, keep: int = 1, *, dry_run: bool = False) -> dict[str, Any]:
    with installer_lock():
        todo = plan(cfg, keep)
        removed = [{"path": str(p), "kind": kind, "bytes": size_of(p)} for p, kind in todo.remove]
        record = {
            "action": "prune",
            "keep": keep,
            "current": todo.current,
            "previous": todo.previous,
            "kept": todo.keep,
            "removed": removed,
            "freed_bytes": sum(int(r["bytes"]) for r in removed),
        }
        if dry_run:
            return {**record, "dry_run": True}
        protected = {cfg.prefix / v for v in todo.keep}
        for path, _kind in todo.remove:
            if path in protected:  # never: the plan keeps them, this guards the guard
                raise ReleaseError(f"refused to remove {path}")
            _remove(path)
        audit(cfg, record)
        return record


def rollback(cfg: Bootstrap, to: str | None) -> int:
    """``install.sh --rollback`` of the running release: it checks the database revision, stops the
    services, switches the links and waits for health."""
    prefix = cfg.prefix
    script = prefix / "current" / "install.sh"
    if not script.is_file():
        raise ReleaseError(f"{script} is missing")
    target = to or _link(prefix, "previous")
    if not target or not (prefix / target / ".complete").is_file():
        raise ReleaseError(f"there is no installed release {target or '(previous)'} to go back to")
    if not os.access(prefix, os.W_OK):
        raise ReleaseError(
            "rollback switches the release links: run it as root (sudo onvizitctl release rollback)"
        )
    argv = [str(script), "--rollback", "--prefix", str(prefix), "--non-interactive"]
    if to:
        argv += ["--to", to]
    before = _link(prefix, "current")
    code = subprocess.run(argv, check=False).returncode  # noqa: S603 (the installed release's installer)
    audit(cfg, {"action": "rollback", "from": before, "to": target, "exit": code,
                "current": _link(prefix, "current")})  # fmt: skip
    return code


def _mb(count: int) -> str:
    return f"{count / 1_048_576:.0f} MB"


def command(cfg: Bootstrap, args: argparse.Namespace) -> int:
    try:
        if args.action == "list":
            found = [r.summary() for r in releases(cfg.prefix)]
            if args.json:
                sys.stdout.write(json.dumps({"releases": found}, indent=1) + "\n")
                return 0
            if not found:
                sys.stdout.write(f"no releases under {cfg.prefix}\n")
            for r in found:
                sys.stdout.write(
                    f"{r['version']:<32} {r['role']:<10} installed {r['installed_at']}  "
                    f"schema {r['schema_head'] or '-'}  {_mb(int(r['bytes']))}\n"
                )
            return 0
        if args.action == "prune":
            record = prune(cfg, args.keep, dry_run=args.dry_run)
            if args.json:
                sys.stdout.write(json.dumps(record, indent=1) + "\n")
                return 0
            verb = "would remove" if args.dry_run else "removed"
            for item in record["removed"]:
                sys.stdout.write(f"  {verb} {item['path']} ({item['kind']}, {_mb(int(item['bytes']))})\n")
            sys.stdout.write(
                f"prune: kept {', '.join(record['kept'])}; {verb} {len(record['removed'])} item(s), "
                f"{_mb(int(record['freed_bytes']))}\n"
            )
            return 0
        return rollback(cfg, args.to)
    except ReleaseError as exc:
        sys.stderr.write(f"onvizitctl: {exc}\n")
        return 1
