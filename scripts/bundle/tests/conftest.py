"""Fixtures for the installer tests: two small bundles built once per session, a throw-away PostgreSQL
database per test, a fake ``systemctl`` and a runner for ``install.sh``.

The bundles are real: ``build_bundle.sh`` builds our wheels, downloads the dependency wheels (the build
machine has network), carries the Python runtime and writes the checksums. Only the web exports are a
one-page stand-in and the clips are left out (``--no-clips``), so a session costs minutes, not a
frontend build. ``ONVIZIT_TEST_BUNDLE_CACHE`` keeps the wheels between sessions.

The installs run with a temporary prefix, a temporary unit folder and the current account as the service
account: nothing outside the temporary folders is touched.
"""

from __future__ import annotations

import asyncio
import os
import secrets
import shutil
import subprocess
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import pytest

REPO = Path(__file__).resolve().parents[3]
BUNDLE = REPO / "scripts" / "bundle"
PG = os.environ.get("ONVIZIT_TEST_PG", "")

FAKE_SYSTEMCTL = r"""#!/bin/sh
# A stand-in for systemctl: it records every call and runs the stack with `onvizitctl run`.
# On a machine booted by systemd (/run/systemd/system exists, as on the CI runner), `onvizitctl status`
# and `stop` ask systemctl when no supervisor runs, and this stand-in is the systemctl on their PATH.
# Such a call back means the stack is down: answer as systemd does for an inactive target, and do not
# ask onvizitctl again, which would call back without end.
if [ -n "${FAKE_SYSTEMCTL_INNER:-}" ]; then
  case "$1" in stop | disable) exit 0 ;; *) exit 3 ;; esac
fi
FAKE_SYSTEMCTL_INNER=1
export FAKE_SYSTEMCTL_INNER
printf '%s\n' "$*" >>"$FAKE_SYSTEMCTL_LOG"
ctl="$FAKE_SYSTEMCTL_PREFIX/bin/onvizitctl"
up() { "$ctl" status >/dev/null 2>&1; }
out="$FAKE_SYSTEMCTL_PREFIX/var/log/fake-systemd.out"
# FAKE_SYSTEMCTL_DEAD_RELEASE=<version>: while `current` is that release, a start starts nothing (a release
# whose own processes never become ready, for the installer's switch back).
dead() {
  [ -n "${FAKE_SYSTEMCTL_DEAD_RELEASE:-}" ] &&
    [ "$(basename "$(readlink "$FAKE_SYSTEMCTL_PREFIX/current")")" = "$FAKE_SYSTEMCTL_DEAD_RELEASE" ]
}
start() { dead || up || (setsid nohup "$ctl" run >>"$out" 2>&1 </dev/null &); }
stop() {
  "$ctl" stop >/dev/null 2>&1
  i=0
  while up && [ $i -lt 60 ]; do sleep 1; i=$((i + 1)); done
}
case "$1" in
  is-active) up ;;
  start) start ;;
  stop) stop ;;
  restart) stop; start ;;
  disable) if [ "$2" = "--now" ]; then stop; fi ;;
  *) exit 0 ;;
esac
"""

FAKE_CRONTAB = r"""#!/bin/sh
# A stand-in for crontab: the account's table is the file $FAKE_CRONTAB, never the machine's.
case "$1" in
  -l) if [ -f "$FAKE_CRONTAB" ]; then cat "$FAKE_CRONTAB"; else echo "no crontab" >&2; exit 1; fi ;;
  -) cat >"$FAKE_CRONTAB" ;;
  *) exit 2 ;;
esac
"""


@dataclass(frozen=True)
class Bundles:
    first: Path  # extracted tree of version t1
    second: Path  # extracted tree of version t2
    run_file: Path  # the .run file of t1


def _web(root: Path) -> Path:
    for panel in ("patient", "admin"):
        folder = root / "web" / panel
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text("<!doctype html><title>Önvizit</title>\n", encoding="utf-8")
    return root


def build(out: Path, version: str, *extra: str) -> subprocess.CompletedProcess[str]:
    script = str(BUNDLE / "build_bundle.sh")
    env = dict(os.environ)
    if os.environ.get("ONVIZIT_TEST_BUNDLE_CACHE"):  # the compiled PostgreSQL outlives the session too
        env["ONVIZIT_POSTGRES_CACHE"] = str(Path(os.environ["ONVIZIT_TEST_BUNDLE_CACHE"]) / "postgres")
    return subprocess.run(  # noqa: S603
        ["bash", script, "--version", version, "--out", str(out), "--no-clips",  # noqa: S607
         "--keep-tree", "--no-dep-scan", *extra],
        cwd=REPO, capture_output=True, text=True, timeout=3600, check=False, env=env,
    )  # fmt: skip


@pytest.fixture(scope="session")
def bundles(tmp_path_factory: pytest.TempPathFactory) -> Bundles:
    if not PG:
        pytest.skip("ONVIZIT_TEST_PG is not set")
    out = tmp_path_factory.mktemp("dist")
    web = _web(tmp_path_factory.mktemp("web"))
    cache = (
        Path(os.environ.get("ONVIZIT_TEST_BUNDLE_CACHE", ""))
        if os.environ.get("ONVIZIT_TEST_BUNDLE_CACHE")
        else None
    )
    wheels: list[str] = []
    if cache and any(cache.glob("*.whl")):
        wheels = ["--wheels-from", str(cache)]
    first = build(out, "t1", "--web-from", str(web), *wheels)
    assert first.returncode == 0, first.stdout[-3000:] + first.stderr[-3000:]
    if cache is not None:
        cache.mkdir(parents=True, exist_ok=True)
        for wheel in (out / "onvizit-t1" / "wheels").glob("*.whl"):
            shutil.copy2(wheel, cache / wheel.name)
    second = build(out, "t2", "--web-from", str(web), "--wheels-from", str(out / "onvizit-t1" / "wheels"))
    assert second.returncode == 0, second.stdout[-3000:] + second.stderr[-3000:]
    return Bundles(out / "onvizit-t1", out / "onvizit-t2", out / "onvizit-t1-linux-x86_64.run")


def _admin_sql(statement: str) -> None:
    import asyncpg

    async def go() -> None:
        connection = await asyncpg.connect(dsn=PG)
        try:
            await connection.execute(statement)
        finally:
            await connection.close()

    asyncio.run(go())


@dataclass
class Database:
    name: str
    admin_dsn: str  # without the password
    admin_password_file: Path
    host: str
    port: int

    def dsn(self) -> str:
        return f"postgresql://{self.name}@{self.host}:{self.port}/{self.name}"


@pytest.fixture
def database(tmp_path: Path) -> Iterator[Database]:
    if not PG:
        pytest.skip("ONVIZIT_TEST_PG is not set")
    pg = urlsplit(PG)
    name = f"onvizit_t_{secrets.token_hex(4)}"
    secret = tmp_path / "pg-admin.txt"
    secret.write_text((pg.password or "") + "\n")
    secret.chmod(0o600)
    db = Database(name, f"postgresql://{pg.username}@{pg.hostname}:{pg.port}/postgres", secret,
                  pg.hostname or "127.0.0.1", pg.port or 5432)  # fmt: skip
    try:
        yield db
    finally:
        _admin_sql(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)')
        _admin_sql(f'DROP ROLE IF EXISTS "{name}"')


@dataclass
class Pod:
    root: Path
    prefix: Path
    units: Path
    bindir: Path
    systemctl_log: Path
    env: dict[str, str]
    crontab: Path
    service_user: str

    def ctl(self, *argv: str, timeout: float = 120) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603
            [str(self.prefix / "bin" / "onvizitctl"), *argv],
            capture_output=True, text=True, timeout=timeout, check=False, env=self.env,
        )  # fmt: skip

    def stop(self) -> None:
        """Stops a stack this test started, also when the installer under test left it half-way."""
        if (self.prefix / "bin" / "onvizitctl").exists():
            self.ctl("stop", timeout=90)
        state = self.prefix / "var" / "run" / "supervisor.json"
        if state.exists():
            import json
            import signal

            try:
                os.kill(int(json.loads(state.read_text())["supervisor_pid"]), signal.SIGTERM)
            except (OSError, ValueError, KeyError):
                return


def _make_pod(tmp_path: Path, prefix: Path, service_user: str) -> Pod:
    fake = tmp_path / "fakebin"
    fake.mkdir()
    for name, text in (("systemctl", FAKE_SYSTEMCTL), ("crontab", FAKE_CRONTAB)):
        (fake / name).write_text(text)
        (fake / name).chmod(0o755)
    # The processes install.sh looks at for a cron daemon: one that runs, unless a test takes it away.
    proc = tmp_path / "proc"
    (proc / "1").mkdir(parents=True)
    (proc / "1" / "comm").write_text("cron\n")
    env = {
        **os.environ,
        "PATH": f"{fake}:{os.environ['PATH']}",
        "TMPDIR": str(tmp_path),
        "FAKE_SYSTEMCTL_LOG": str(tmp_path / "systemctl.log"),
        "FAKE_SYSTEMCTL_PREFIX": str(prefix),
        "FAKE_CRONTAB": str(tmp_path / "crontab"),
        "ONVIZIT_PROC_ROOT": str(proc),
    }
    env.pop("ONVIZIT_CONFIG_FILE", None)
    env.pop("VIRTUAL_ENV", None)
    return Pod(tmp_path, prefix, tmp_path / "units", tmp_path / "usrbin", tmp_path / "systemctl.log", env,
               tmp_path / "crontab", service_user)  # fmt: skip


@pytest.fixture
def pod(tmp_path: Path) -> Iterator[Pod]:
    made = _make_pod(tmp_path, tmp_path / "opt" / "onvizit", _me())
    try:
        yield made
    finally:
        made.stop()


@pytest.fixture
def local_pod(tmp_path: Path) -> Iterator[Pod]:
    """A pod for the bundled database. PostgreSQL never runs as root: as root (the CI installer job) the
    services run as an account made for the test, under a prefix that account can reach."""
    import tempfile

    user = _me()
    if os.geteuid() == 0:
        user = f"onvz{secrets.token_hex(3)}"
        # A uid no process runs as: the teardown kills every process of this account, and a uid that
        # `useradd --system` picks (999 on the CI runner) can be the uid of the PostgreSQL service
        # container's server, which then dies with the test's processes.
        add = ["useradd", "--system", "--uid", str(unused_uid()), "--no-create-home", "--shell", "/bin/false"]
        subprocess.run([*add, user], check=True)  # noqa: S603
    base = Path(tempfile.mkdtemp(prefix="onvizit-localdb-", dir="/tmp"))
    base.chmod(0o755)
    made = _make_pod(tmp_path, base / "opt" / "onvizit", user)
    try:
        yield made
    finally:
        made.stop()
        if user != _me():
            subprocess.run(["pkill", "-KILL", "-u", user], check=False)  # noqa: S603, S607
            subprocess.run(["userdel", user], check=False)  # noqa: S603, S607
        shutil.rmtree(base, ignore_errors=True)


def _process_uids() -> set[int]:
    """The real uids of every process on the machine, containers' included (they share the kernel)."""
    found: set[int] = set()
    for status in Path("/proc").glob("[0-9]*/status"):
        try:
            for line in status.read_text().splitlines():
                if line.startswith("Uid:"):
                    found.update(int(v) for v in line.split()[1:])
                    break
        except OSError:
            continue
    return found


def unused_uid(start: int = 61000, end: int = 62000) -> int:
    """A uid no account has and no process runs as, for a throw-away test account."""
    import pwd

    taken = {entry.pw_uid for entry in pwd.getpwall()} | _process_uids()
    return next(uid for uid in range(start, end) if uid not in taken)


@pytest.fixture(autouse=True)
def shared_database_survives() -> Iterator[None]:
    """Order independence: after each test and its teardown, the shared PostgreSQL (ONVIZIT_TEST_PG)
    still answers, so no test can break the ones that run after it."""
    yield
    if not PG:
        return
    try:
        _admin_sql("SELECT 1")
    except OSError as exc:
        pytest.fail(f"the shared PostgreSQL ({urlsplit(PG).port}) stopped answering after this test: {exc}")


Runner = Callable[..., subprocess.CompletedProcess[str]]


def _runner(pod: Pod) -> Runner:
    def run(
        bundle: Path, *argv: str, manager: str = "systemd", timeout: float = 900
    ) -> subprocess.CompletedProcess[str]:
        command = ["sh", str(bundle)] if bundle.suffix == ".run" else [str(bundle / "install.sh")]
        base = [
            "--non-interactive", "--prefix", str(pod.prefix), "--service-user", pod.service_user,
            "--service-manager", manager, "--systemd-dir", str(pod.units), "--bin-dir", str(pod.bindir),
            "--health-timeout", "240",
        ]  # fmt: skip
        return subprocess.run(  # noqa: S603
            [*command, *base, *argv], capture_output=True, text=True, timeout=timeout, check=False,
            env=pod.env, stdin=subprocess.DEVNULL,
        )  # fmt: skip

    return run


@pytest.fixture
def install(pod: Pod) -> Runner:
    """Runs ``install.sh`` of a bundle tree (or a .run file) for the pod, without a terminal."""
    return _runner(pod)


@pytest.fixture
def install_local(local_pod: Pod) -> Runner:
    return _runner(local_pod)


def _me() -> str:
    import pwd

    return pwd.getpwuid(os.geteuid()).pw_name


def tone_mp3(freq: int, seconds: float = 0.3) -> bytes:
    """A short sine tone as mp3 bytes (ffmpeg), so a pack's clips decode like real ones."""
    return subprocess.run(  # noqa: S603
        ["ffmpeg", "-v", "error", "-f", "lavfi", "-i", f"sine=frequency={freq}:duration={seconds}",  # noqa: S607
         "-ac", "1", "-ar", "22050", "-b:a", "32k", "-f", "mp3", "pipe:1"],
        capture_output=True, check=True, timeout=60,
    ).stdout  # fmt: skip


def make_media_pack(tmp: Path, *, video: bool = True) -> tuple[Path, str]:
    """A media pack made by ``media_pack.sh`` from a small made-up clip manifest and video index.

    The script runs in a copy of the repository layout (its own manifest and index, two clips, one video);
    ``UV_PROJECT`` points its final check at this workspace. The first clip and the video name an original
    master (owner decision 110). Returns the pack and its manifest's sha256.
    """
    import hashlib
    import json

    root = tmp / "media-repo"
    (root / "scripts" / "bundle").mkdir(parents=True)
    for name in ("media_pack.sh", "collect_clips.py", "collect_videos.py"):
        shutil.copy2(BUNDLE / name, root / "scripts" / "bundle" / name)
    store = tmp / "clip-store" / "clips"
    store.mkdir(parents=True)
    masters = tmp / "masters"
    masters.mkdir()

    def master(name: str, body: bytes) -> dict[str, str]:
        (masters / name).write_bytes(body)
        return {"object_key": name, "sha256": hashlib.sha256(body).hexdigest()}

    manifest: dict[str, dict[str, object]] = {}
    for n, text in enumerate(("Merhaba.", "Teşekkürler.")):
        key = hashlib.sha256(text.encode()).hexdigest()
        # A real (short) mp3: with videos the pack makes each clip's mouth envelope by decoding it (ffmpeg).
        audio = tone_mp3(440 + 220 * n)
        (store / f"{key}.mp3").write_bytes(audio)
        manifest[key] = {"object_key": f"{key}.mp3", "speaker": "viva", "settings_sha": "0123456789abcdef",
                         "bytes": len(audio), "audio_sha256": hashlib.sha256(audio).hexdigest()}  # fmt: skip
        if len(manifest) == 1:  # the first clip
            manifest[key]["master"] = master(f"{key}.wav", b"lossless " + audio)
    (root / "content" / "clips").mkdir(parents=True)
    (root / "content" / "clips" / "manifest.json").write_text(json.dumps(manifest, indent=1))
    first = next(iter(manifest))
    body = b"lip-synced video"
    videos = tmp / "renders"
    videos.mkdir()
    (videos / f"{first}.mp4").write_bytes(body)
    line = {"id": "phrase.greeting", "bytes": len(body), "video_sha256": hashlib.sha256(body).hexdigest(),
            "duration_ms": 1200, "audio_sha256": manifest[first]["audio_sha256"],
            "master": master(f"{first}.master.mp4", b"full-resolution video")}  # fmt: skip
    (root / "assets" / "mascot").mkdir(parents=True)
    (root / "assets" / "mascot" / "line_videos.json").write_text(
        json.dumps({"schema": 1, "lines": {first: line}})
    )
    export = tmp / "clip-export"
    subprocess.run(  # noqa: S603
        ["python3", str(BUNDLE / "collect_clips.py"), "export", "--clips", str(store.parent),  # noqa: S607
         "--manifest", str(root / "content" / "clips" / "manifest.json"), "--out", str(export)],
        check=True, capture_output=True,
    )  # fmt: skip
    argv = ["bash", str(root / "scripts" / "bundle" / "media_pack.sh"), "--clips", str(export),
            "--out", str(tmp / "dist"), "--masters", str(masters),
            *(["--videos", str(videos)] if video else [])]  # fmt: skip
    done = subprocess.run(  # noqa: S603
        argv, capture_output=True, text=True, check=False, env={**os.environ, "UV_PROJECT": str(REPO)}
    )
    assert done.returncode == 0, done.stdout + done.stderr
    sha = hashlib.sha256((root / "content" / "clips" / "manifest.json").read_bytes()).hexdigest()
    return tmp / "dist" / f"onvizit-media-{sha[:12]}.tar", sha
