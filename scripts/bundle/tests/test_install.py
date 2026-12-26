"""``install.sh`` end to end in a throw-away root: fresh install from the .run file, a re-run that changes
nothing, upgrade, rollback, uninstall; the supervisor mode over plain HTTP; the first admin at a
terminal; and the refusals that must come before any change.

Needs PostgreSQL (``ONVIZIT_TEST_PG``, an administrator connection) and network on first use for the
dependency wheels. Run: ``uv run pytest -q -o addopts="" scripts/bundle/tests``
"""

from __future__ import annotations

import fcntl
import io
import json
import os
import re
import select
import shutil
import socket
import subprocess
import tarfile
import termios
import time
from pathlib import Path

import pytest
from conftest import BUNDLE, Bundles, Database, Pod, Runner, _me, _runner, make_media_pack

pytestmark = pytest.mark.skipif(not os.environ.get("ONVIZIT_TEST_PG"), reason="ONVIZIT_TEST_PG is not set")


def _db_args(db: Database) -> list[str]:
    return ["--db-admin-dsn", db.admin_dsn, "--db-admin-password-file", str(db.admin_password_file),
            "--db-name", db.name, "--db-user", db.name, "--public-host", "127.0.0.1"]  # fmt: skip


def _secret_values(pod: Pod) -> list[str]:
    values = []
    for line in (pod.prefix / "etc" / "secrets.env").read_text().splitlines():
        if "=" in line:
            values.append(line.split("=", 1)[1])
    return [v for v in values if v]


def _assert_no_secret(pod: Pod, *texts: str) -> None:
    values = _secret_values(pod)
    assert len(values) >= 3, "database password and two internal tokens"
    logs = [p.read_text(errors="replace") for p in (pod.prefix / "var" / "log").glob("install-*.log")]
    for text in (*texts, *logs):
        for value in values:
            assert value not in text


def _state(pod: Pod) -> dict[str, str]:
    """Hashes of everything the installer keeps: bootstrap file, secrets, keys, certificate, units."""
    import hashlib

    found = {}
    for folder in (pod.prefix / "etc", pod.units):
        for path in sorted(folder.rglob("*")):
            if path.is_file():
                found[str(path)] = hashlib.sha256(path.read_bytes()).hexdigest()
    return found


def _calls(pod: Pod) -> list[str]:
    return pod.systemctl_log.read_text().splitlines() if pod.systemctl_log.exists() else []


def _content_self_check(pod: Pod) -> None:
    python = pod.prefix / "current" / "venv" / "bin" / "python"
    for cwd in ("/", str(pod.prefix / "var")):
        done = subprocess.run(  # noqa: S603
            [str(python), "-I", "-m", "onvizit_protocols.content_check", "--no-packs", "--json"],
            capture_output=True, text=True, timeout=120, check=False, cwd=cwd,
            env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
        )  # fmt: skip
        assert done.returncode == 0 and json.loads(done.stdout)["ok"] is True, done.stdout + done.stderr


#: Run by the release's own interpreter: the consent texts as the installed api resolves them (its packs
#: folder from the bootstrap file, exactly as onvizitctl renders the api's environment).
_CONSENT_PROBE = """
import json, sys
from types import SimpleNamespace
from onvizit_api import consent_texts
from onvizit_ctl import config
cfg = config.load(sys.argv[1])
# The api's ONVIZIT_PACKS_DIR exactly as config.render_env sets it (render_env itself also wants the secrets).
s = SimpleNamespace(deployment="onprem", packs_dir=str(cfg.knowledge / "content" / "packs"), env="production")
assert consent_texts.check_startup(s)
shown = {lang: consent_texts.shown(s, lang) for lang in ("tr", "en", "ar", "ru")}
print(json.dumps({"file": str(consent_texts.path(s).resolve()), "shown": shown}))
"""


def _consent_texts_resolve(pod: Pod) -> None:
    """The v1.0.1 condition (12-24 review A2): the consent texts ship in the kit and resolve under the install
    prefix, read by the installed code from the installed layout, never from the repository tree."""
    python = pod.prefix / "current" / "venv" / "bin" / "python"
    done = subprocess.run(  # noqa: S603
        [str(python), "-I", "-c", _CONSENT_PROBE, str(pod.prefix / "etc" / "onvizit.toml")],
        capture_output=True, text=True, timeout=120, check=False, cwd="/",
        env={"PATH": "/usr/bin:/bin", "LANG": "C.UTF-8"},
    )  # fmt: skip
    assert done.returncode == 0, done.stdout + done.stderr
    found = json.loads(done.stdout)
    assert found["file"].startswith(str(pod.prefix.resolve())), found["file"]
    assert found["file"].endswith("/content/consent/text_sha256.json")
    for lang, texts in found["shown"].items():
        assert texts["terms_version"].startswith("kvkk-aydinlatma-"), lang
        assert all(re.fullmatch(r"[0-9a-f]{64}", h) for h in texts["text_sha256"].values()), lang
        assert {"health_data_processing", "ai_processing_cross_border"} <= set(texts["text_sha256"]), lang


def _health(pod: Pod) -> dict:
    done = pod.ctl("health", "--json")
    return json.loads(done.stdout)


@pytest.mark.skipif(
    os.geteuid() != 0, reason="the systemd mode is the root installation (CI runs this with sudo)"
)
def test_fresh_rerun_upgrade_rollback_uninstall(
    bundles: Bundles, database: Database, pod: Pod, install: Runner
) -> None:
    # Fresh install from the one file, as the operator runs it.
    first = install(bundles.run_file, *_db_args(database))
    out = first.stdout + first.stderr
    assert first.returncode == 0, out[-4000:]
    assert "every file matches SHA256SUMS" in out
    assert "ok       C library glibc" in out
    assert "Hasta kabini   : https://127.0.0.1:" in out and "Yönetim paneli : https://127.0.0.1:" in out
    assert "google-chrome --kiosk --autoplay-policy=no-user-gesture-required" in out
    assert "not configured yet: model (not_configured)" in out
    assert "not configured yet: speech to text" in out and "not configured yet: appointment service" in out
    assert "onvizitctl admin create-first --username yonetici-1" in out, "the first-admin step"
    assert (pod.prefix / "current").resolve().name == "t1"
    assert (pod.prefix / "var" / "access-links.txt").read_text().startswith("Önvizit kurulumu tamamlandı.")
    assert (pod.bindir / "onvizitctl").is_symlink()
    assert {p.name for p in pod.units.iterdir()} >= {"onvizit.target", "onvizit-api.service"}
    assert "enable onvizit.target" in _calls(pod) and "start onvizit.target" in _calls(pod)
    assert (pod.prefix / "etc" / "secrets.env").stat().st_mode & 0o777 == 0o600
    assert 'service_manager = "systemd"' in (pod.prefix / "etc" / "onvizit.toml").read_text()
    assert not (pod.prefix / "t1" / "wheels").exists()
    _assert_no_secret(pod, out)
    report = _health(pod)
    assert report["status"] == "warn" and report["phase"] == "commissioning"
    checks = {c["name"]: c for c in report["checks"]}
    assert checks["database"]["status"] == "ok" and checks["process.gateway-booth"]["status"] == "ok"
    # Every content-loading service reads the release's lexicons from any working directory (health runs
    # each one's self-check with its own environment from /); and without the folder variables at all,
    # the release's interpreter still finds them beside itself, never relative to the working directory.
    assert checks["content"]["status"] == "ok", checks["content"]
    _content_self_check(pod)
    _consent_texts_resolve(pod)
    booth = int(re.search(r"Hasta kabini   : https://127\.0\.0\.1:(\d+)", out)[1])

    # The same bundle again: nothing changes and nothing restarts.
    before, calls = _state(pod), len(_calls(pod))
    again = install(bundles.first, *_db_args(database))
    assert again.returncode == 0, (again.stdout + again.stderr)[-4000:]
    assert "release t1 is installed and intact" in again.stdout
    assert _state(pod) == before
    assert not [c for c in _calls(pod)[calls:] if c.split()[0] in ("start", "restart", "stop")]
    assert f"https://127.0.0.1:{booth}" in again.stdout, "same ports"

    # A different version without --upgrade is refused; with it, t2 runs and t1 is kept.
    refused = install(bundles.second, *_db_args(database))
    assert refused.returncode == 2 and "run with --upgrade" in refused.stderr
    calls = len(_calls(pod))
    upgrade = install(bundles.second, "--upgrade")
    assert upgrade.returncode == 0, (upgrade.stdout + upgrade.stderr)[-4000:]
    assert (pod.prefix / "current").resolve().name == "t2"
    assert (pod.prefix / "previous").resolve().name == "t1"
    during = [c for c in _calls(pod)[calls:] if not c.startswith("is-active")]
    assert (
        during.index("stop onvizit.target")
        < during.index("daemon-reload")
        < during.index("start onvizit.target")
    )
    assert "/t2/venv/bin/onvizitctl" in (pod.units / "onvizit-api.service").read_text(), (
        "units follow the switch"
    )
    assert all(c["status"] == "ok" for c in _health(pod)["checks"] if c["name"].startswith("process."))
    assert {c["name"]: c for c in _health(pod)["checks"]}["content"]["status"] == "ok"
    _content_self_check(pod)
    _assert_no_secret(pod, upgrade.stdout + upgrade.stderr)

    # Rollback with the installed copy of the installer.
    back = install(pod.prefix / "current", "--rollback")
    assert back.returncode == 0, (back.stdout + back.stderr)[-4000:]
    assert (pod.prefix / "current").resolve().name == "t1"
    assert (pod.prefix / "previous").resolve().name == "t2"
    assert _health(pod)["status"] != "fail"

    # Uninstall keeps keys, settings and data; purge needs to be said twice.
    once = install(pod.prefix / "current", "--uninstall", "--purge")
    assert once.returncode == 2 and "give it twice" in once.stderr
    gone = install(pod.prefix / "current", "--uninstall")
    assert gone.returncode == 0, gone.stderr[-2000:]
    assert not (pod.prefix / "current").exists() and not (pod.prefix / "t1").exists()
    assert (pod.prefix / "etc" / "secrets.env").exists() and (pod.prefix / "etc" / "keys").is_dir()
    assert not list(pod.units.glob("onvizit*"))
    assert "disable --now onvizit.target" in _calls(pod)
    assert f"DROP DATABASE {database.name};  DROP ROLE {database.name};" in gone.stdout
    purge = install(bundles.first, "--uninstall", "--purge", "--purge")
    assert purge.returncode == 0 and not pod.prefix.exists()


def _ctl_verify():
    """``onvizit_ctl.verify`` of this tree (stdlib only): indexes a kit with no release installed."""
    import importlib.util
    import sys

    path = BUNDLE.parents[1] / "packages" / "ctl" / "src" / "onvizit_ctl" / "verify.py"
    spec = importlib.util.spec_from_file_location("_kit_verify", path)
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module  # dataclasses look the module up by name
    spec.loader.exec_module(module)
    return module


def _kit_without_consent(kit: Path, out: Path, version: str) -> Path:
    """A whole, consistent kit whose knowledge lacks the consent texts: a copy of ``kit`` as version
    ``version`` with the folder gone, its knowledge index, BUNDLE.env/json and SHA256SUMS made again (as a
    build that forgot the folder would make them), so only the consent texts are wrong."""
    tree = out / f"onvizit-{version}"
    shutil.copytree(kit, tree, symlinks=True)
    shutil.rmtree(tree / "knowledge" / "content" / "consent")
    index = json.loads((tree / "knowledge" / "KNOWLEDGE.json").read_text())
    doc = _ctl_verify().write_manifest(
        tree / "knowledge", pack_revision=str(index.get("pack_revision", "")), requires_app=version
    )
    info = json.loads((tree / "BUNDLE.json").read_text())
    info.update(version=version, knowledge_hash=doc["knowledge_hash"])
    (tree / "BUNDLE.json").write_text(json.dumps(info, indent=1, sort_keys=True) + "\n")
    (tree / "BUNDLE.env").write_text(
        "".join(
            f"{k.upper()}={str(v).lower() if isinstance(v, bool) else v}\n" for k, v in sorted(info.items())
        )
    )
    (tree / ".complete").unlink(missing_ok=True)
    sums = subprocess.run(  # noqa: S603
        ["python3", str(BUNDLE / "bundle_tools.py"), "sums", str(tree)],  # noqa: S607
        capture_output=True, text=True, timeout=300, check=False,
    )  # fmt: skip
    assert sums.returncode == 0, sums.stdout + sums.stderr
    return tree


def _own_processes_ok(pod: Pod) -> dict[str, str]:
    report = _health(pod)
    own = {c["name"]: c["status"] for c in report["checks"] if c["name"].startswith("process.")}
    assert own and all(status == "ok" for status in own.values()), own
    assert {"process.api", "process.gateway-booth"} <= set(own), own
    return own


@pytest.mark.skipif(
    os.geteuid() != 0, reason="the systemd mode is the root installation (CI runs this with sudo)"
)
def test_an_upgrade_without_the_consent_texts_is_refused_and_the_booth_keeps_serving(
    bundles: Bundles, database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    """v1.0.1 (orchestrator and C-MED, with owner decision B): `install.sh --upgrade` with a kit whose
    knowledge lacks content/consent is refused before anything stops: never switched, the running release
    (which takes consent) and its booth serve throughout, and the operator is told which file is missing."""
    first = install(bundles.first, *_db_args(database))
    assert first.returncode == 0, (first.stdout + first.stderr)[-4000:]
    before = _own_processes_ok(pod)
    calls = len(_calls(pod))

    kit = _kit_without_consent(bundles.second, tmp_path, "t3")
    upgrade = install(kit, "--upgrade")
    out = upgrade.stdout + upgrade.stderr
    assert upgrade.returncode == 1, out[-4000:]
    assert "every file matches SHA256SUMS" in out, "a whole kit: refused for its consent texts only"
    assert (
        "the consent texts of t3 (knowledge/content/consent/text_sha256.json) are missing or unreadable; "
        "the upgrade is refused, nothing was switched or stopped: t1 keeps running"
    ) in upgrade.stderr, upgrade.stderr[-3000:]
    assert "Switched" not in out and "Switching back" not in out and "Database tables for" not in out
    # Never stopped, restarted or switched: the services the booth runs on were not touched at all.
    assert not any(word in call for call in _calls(pod)[calls:] for word in ("stop", "restart", "start"))
    assert (pod.prefix / "current").resolve().name == "t1"
    assert _own_processes_ok(pod) == before
    consent = {c["name"]: c for c in _health(pod)["checks"]}["consent_texts"]
    assert consent["status"] == "ok", "the running release keeps taking consent"


@pytest.mark.skipif(
    os.geteuid() != 0, reason="the systemd mode is the root installation (CI runs this with sudo)"
)
def test_a_fresh_install_without_the_consent_texts_runs_degraded_and_says_so(
    bundles: Bundles, database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    """Owner decision 2026-12-26 (B): with no running release to keep, a kit without content/consent
    installs; the api and booth run (staff screens work), `onvizitctl health` reports the pod degraded with
    its reason and a DEGRADED line, and the installer prints that WARNING."""
    kit = _kit_without_consent(bundles.first, tmp_path, "t3")
    first = install(kit, *_db_args(database))
    out = first.stdout + first.stderr
    assert first.returncode == 0, out[-4000:]
    assert (pod.prefix / "current").resolve().name == "t3"
    assert "WARNING: this pod runs DEGRADED" in first.stderr, first.stderr[-3000:]
    assert "are missing: no consent can be taken" in first.stderr
    _own_processes_ok(pod)  # the api and the booth run
    consent = {c["name"]: c for c in _health(pod)["checks"]}["consent_texts"]
    assert (consent["status"], consent["code"]) == ("warn", "degraded_missing")
    assert consent["detail"]["state"] == "degraded"
    plain = pod.ctl("health")
    assert (
        "DEGRADED: the consent texts (knowledge/content/consent/text_sha256.json) are missing" in plain.stderr
    )


@pytest.mark.skipif(
    os.geteuid() != 0, reason="the systemd mode is the root installation (CI runs this with sudo)"
)
def test_production_upgrade_with_the_model_down_and_a_rollback_on_our_own_failure(
    bundles: Bundles, database: Database, pod: Pod, install: Runner
) -> None:
    """N8: in the production phase the hospital's model service refusing connections fails `onvizitctl
    health`, yet the upgrade switches, completes with exit 0 and prints the WARNING block; it never rolls
    back for it. A release whose own processes do not become ready is still switched back, and the
    message names what fails instead of "did not come back either"."""
    first = install(bundles.first, *_db_args(database))
    assert first.returncode == 0, (first.stdout + first.stderr)[-4000:]
    with socket.socket() as probe:  # a port nothing listens on: the model service refuses connections
        probe.bind(("127.0.0.1", 0))
        dead = probe.getsockname()[1]
    bootstrap = pod.prefix / "etc" / "onvizit.toml"
    text = re.sub(r'(?m)^phase = "commissioning".*$', 'phase = "production"', bootstrap.read_text())
    text = re.sub(r'(?m)^base_url = "".*$', f'base_url = "http://127.0.0.1:{dead}"', text)
    bootstrap.write_text(text)

    upgrade = install(bundles.second, "--upgrade")
    out = upgrade.stdout + upgrade.stderr
    assert upgrade.returncode == 0, out[-4000:]
    assert (pod.prefix / "current").resolve().name == "t2"
    report = _health(pod)
    model = {c["name"]: c for c in report["checks"]}["endpoint.model"]
    assert report["status"] == "fail" and (model["status"], model["code"]) == ("fail", "unreachable")
    assert "did not become ready" not in out and "Switching back" not in out and "come back" not in out
    assert "WARNING: outside services that do not answer" in upgrade.stderr
    assert "never cause a rollback" in upgrade.stderr
    since = re.search(
        r"model \(endpoint\.model unreachable\), not answering since at least (.+ UTC)", upgrade.stderr
    )
    assert since, upgrade.stderr[-3000:]
    assert "meanwhile: visits go on; the booth asks its questions in the fixed order" in upgrade.stderr
    assert upgrade.stderr.rstrip().endswith("Nothing to re-install."), "the WARNING block comes last"
    assert "our own processes and data are ready" in upgrade.stdout
    outages = (pod.prefix / "var" / "outside-services.json").read_text()
    assert f"127.0.0.1:{dead}" not in out and "127.0.0.1" not in outages, "names and times, never an address"

    # A rollback in production: the same, and the time first seen is kept.
    back = install(pod.prefix / "current", "--rollback")
    assert back.returncode == 0, (back.stdout + back.stderr)[-4000:]
    assert (pod.prefix / "current").resolve().name == "t1"
    assert f"not answering since at least {since[1]}" in back.stderr, "the first time seen is kept"
    # --require-external keeps the old rule on request: the same outage then blocks and is named as such.
    strict = install(bundles.second, "--upgrade", "--require-external", "--health-timeout", "60")
    assert strict.returncode == 13, (strict.stdout + strict.stderr)[-4000:]
    assert "t2's own processes and data are ready, but --require-external was given" in strict.stderr
    assert "Switching back to t1 only because of that outside service" in strict.stderr
    assert "t1 runs again (its own processes and data are ready)" in strict.stderr
    assert (pod.prefix / "current").resolve().name == "t1"

    # One of our own processes never becomes ready: switched back as before, and said what fails.
    pod.env["FAKE_SYSTEMCTL_DEAD_RELEASE"] = "t2"
    try:
        broken = install(bundles.second, "--upgrade", "--health-timeout", "120")
    finally:
        pod.env.pop("FAKE_SYSTEMCTL_DEAD_RELEASE")
    err = broken.stderr
    assert broken.returncode == 13, (broken.stdout + err)[-4000:]
    assert re.search(r"t2 is not ready: process\.[a-z-]+ unreachable", err), err[-3000:]
    assert "Switching back to t1" in err and "only because" not in err
    assert "t1 runs again (its own processes and data are ready)" in err
    assert "did not come back either" not in err
    assert (pod.prefix / "current").resolve().name == "t1"
    assert all(c["status"] == "ok" for c in _health(pod)["checks"] if c["name"].startswith("process."))


def test_supervisor_mode_over_http_with_a_given_login(
    bundles: Bundles, database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    from conftest import _admin_sql

    password = "pod-login-" + os.urandom(6).hex()
    _admin_sql(f"CREATE ROLE \"{database.name}\" LOGIN PASSWORD '{password}'")
    _admin_sql(f'CREATE DATABASE "{database.name}" OWNER "{database.name}"')
    secret = tmp_path / "db.txt"
    secret.write_text(password + "\n")
    done = install(bundles.first, "--db-dsn", database.dsn(), "--db-password-file", str(secret),
                   "--scheme", "http", "--public-host", "127.0.0.1", manager="none")  # fmt: skip
    out = done.stdout + done.stderr
    assert done.returncode == 0, out[-4000:]
    assert "Hasta kabini   : http://127.0.0.1:" in out
    assert "--unsafely-treat-insecure-origin-as-secure=http://127.0.0.1:" in out
    assert "Starting the services (onvizitctl run)" in out
    assert 'service_manager = "none"' in (pod.prefix / "etc" / "onvizit.toml").read_text(), (
        "onvizitctl asks the supervisor, never systemd, about this pod"
    )
    assert pod.ctl("status").returncode == 0, "the built-in supervisor runs"
    assert not pod.systemctl_log.exists()
    assert password not in out
    _assert_no_secret(pod, out)


def test_a_wrong_database_password_changes_nothing(
    bundles: Bundles, database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    wrong = tmp_path / "wrong.txt"
    wrong.write_text("not-the-password\n")
    done = install(
        bundles.first,
        *("--db-admin-dsn", database.admin_dsn, "--db-admin-password-file", str(wrong)),
        *("--db-name", database.name, "--db-user", database.name),
    )
    assert done.returncode == 12, done.stdout + done.stderr
    assert "refused the login" in done.stderr or "failed" in done.stderr
    assert not pod.prefix.exists(), "a fresh install that fails leaves nothing behind"
    assert not pod.units.exists() and not pod.bindir.exists()
    assert "not-the-password" not in done.stdout + done.stderr


def _copy(tree: Path, target: Path) -> Path:
    shutil.copytree(tree, target, symlinks=True)
    return target


def _resum(tree: Path) -> None:
    subprocess.run(["python3", str(BUNDLE / "bundle_tools.py"), "sums", str(tree)], check=True,  # noqa: S603, S607
                   capture_output=True)  # fmt: skip


def test_preflight_and_bundle_refusals(
    bundles: Bundles, database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    # A changed file: the bundle check stops it.
    tampered = _copy(bundles.first, tmp_path / "tampered")
    pack = next((tampered / "knowledge" / "content" / "packs").glob("*.yaml"))
    pack.write_bytes(pack.read_bytes() + b"\n")
    done = install(tampered, *_db_args(database))
    assert done.returncode == 11 and "does not match SHA256SUMS" in done.stderr

    # A bundle whose compiled parts need a newer C library than this machine has.
    newer = _copy(bundles.first, tmp_path / "newer")
    env = (newer / "BUNDLE.env").read_text()
    (newer / "BUNDLE.env").write_text(re.sub(r"MIN_GLIBC=.*", "MIN_GLIBC=2.99", env))
    _resum(newer)
    done = install(newer, *_db_args(database))
    assert done.returncode == 10, done.stdout + done.stderr
    assert "REFUSED  C library glibc" in done.stdout and "need glibc 2.99" in done.stdout
    assert not pod.prefix.exists()

    # A forced port that another program holds.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        sock.listen()
        port = sock.getsockname()[1]
        done = install(bundles.first, *_db_args(database), "--booth-port", str(port))
    assert done.returncode == 10 and f"port {port} (forced for the booth panel) is in use" in done.stdout

    # PostgreSQL not answering, and no database at all without a terminal.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        closed = sock.getsockname()[1]
    done = install(
        bundles.first, "--db-dsn", f"postgresql://x@127.0.0.1:{closed}/x", "--db-password-file", "/dev/null"
    )
    assert done.returncode == 10 and "PostgreSQL does not answer" in done.stdout
    done = install(bundles.first)
    assert done.returncode == 2 and "no database given" in done.stderr
    done = install(bundles.first, "--db-dsn", "postgresql://x:secret@127.0.0.1/x")
    assert done.returncode == 2 and "no password in it" in done.stderr
    assert not pod.prefix.exists()


def test_media_pack_install_rerun_and_import_without_reinstall(
    bundles: Bundles, database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    """Voices and videos are not in git: a media pack adds them to an installed pod (install.sh --media,
    onvizitctl media import), every hash checked, the same pack again changes nothing."""
    pack, sha = make_media_pack(tmp_path / "media")
    # The bundle under test, recorded as built from the made-up clip manifest of the pack.
    tree = _copy(bundles.first, tmp_path / "onvizit-t1")
    info = json.loads((tree / "BUNDLE.json").read_text())
    (tree / "BUNDLE.json").write_text(json.dumps({**info, "clip_manifest_sha256": sha}, indent=1))
    _resum(tree)

    missing = install(tree, *_db_args(database), "--media", str(tmp_path / "none.tar"), manager="none")
    assert missing.returncode == 2 and "not a readable file" in missing.stderr
    assert not pod.prefix.exists()

    done = install(tree, *_db_args(database), "--media", str(pack), manager="none")
    out = done.stdout + done.stderr
    assert done.returncode == 0, out[-4000:]
    assert f"media: imported {sha[:12]} (2 clips, 1 videos, 2 masters)" in out and "no voice clips" not in out
    assert "2 clips" in pod.ctl("media", "status").stdout
    assert len(list((pod.prefix / "var" / "media" / "masters").rglob("*.*"))) == 2, "masters restored too"
    checked = pod.ctl("verify")
    assert checked.returncode == 0 and "clips 2" in checked.stdout, checked.stdout
    assert str(pod.prefix / "var" / "media" / "clips") in pod.ctl("env", "inference").stdout
    assert str(pod.prefix / "var" / "media" / "mascot") in pod.ctl("env", "gateway-booth").stdout

    again = install(tree, "--media", str(pack), manager="none")
    assert again.returncode == 0 and "media: unchanged" in again.stdout, (again.stdout + again.stderr)[-4000:]
    # No pack given (a kit made with move-kit.sh --no-media): the installed one is kept, and said so.
    kept = install(tree, manager="none")
    assert kept.returncode == 0, (kept.stdout + kept.stderr)[-4000:]
    assert f"no media pack given: kept the installed one ({sha[:12]}" in kept.stdout
    assert "2 clips" in pod.ctl("media", "status").stdout

    # Without the bundle: onvizitctl alone; a changed pack is refused and the media in place stays.
    assert "media: unchanged" in pod.ctl("media", "import", str(pack)).stdout
    bad = tmp_path / "bad.tar"
    with tarfile.open(pack) as source, tarfile.open(bad, "w") as target:
        for member in source.getmembers():
            data = source.extractfile(member)
            if member.name.endswith(".mp3"):
                member.size = 7
                data = io.BytesIO(b"changed")
            target.addfile(member, data)
    refused = pod.ctl("media", "import", str(bad))
    assert refused.returncode == 1 and "refused" in refused.stderr
    assert "2 clips" in pod.ctl("media", "status").stdout and pod.ctl("verify").returncode == 0


def _pty_run(
    argv: list[str], env: dict[str, str], answers: list[tuple[str, str]], timeout: float = 900
) -> tuple[int, str]:
    """Runs a command on a new terminal and answers its prompts: (prompt text, answer) in order."""
    master, slave = os.openpty()

    def controlling_tty() -> None:
        os.setsid()
        fcntl.ioctl(0, termios.TIOCSCTTY, 0)

    process = subprocess.Popen(  # noqa: S603
        argv, stdin=slave, stdout=slave, stderr=slave, env=env, preexec_fn=controlling_tty, close_fds=True
    )
    os.close(slave)
    seen, pending, deadline = b"", list(answers), time.monotonic() + timeout
    while time.monotonic() < deadline:
        ready, _, _ = select.select([master], [], [], 1)
        if ready:
            try:
                chunk = os.read(master, 65536)
            except OSError:
                break
            if not chunk:
                break
            seen += chunk
            if pending and pending[0][0].encode() in seen.rsplit(b"\n", 1)[-1]:
                os.write(master, pending.pop(0)[1].encode() + b"\n")
        elif process.poll() is not None:
            break
    code = process.wait(timeout=60)
    os.close(master)
    return code, seen.decode(errors="replace")


def test_the_questions_and_the_first_admin_at_a_terminal(
    bundles: Bundles, database: Database, pod: Pod
) -> None:
    """With a terminal and no database option, the installer asks for the database (option 2: create it
    with an administrator login) and offers the first admin, whose one-time password reaches only the
    terminal."""
    argv = [
        str(bundles.first / "install.sh"), "--prefix", str(pod.prefix), "--service-user", _me(),
        "--service-manager", "none", "--bin-dir", str(pod.bindir), "--public-host", "127.0.0.1",
    ]  # fmt: skip
    admin_password = database.admin_password_file.read_text().strip()
    admin_login = database.admin_dsn.split("//", 1)[1].split("@", 1)[0]
    answers = [
        ("Choose 1, 2 or 3", "2"),
        ("PostgreSQL host", database.host),
        ("PostgreSQL port", str(database.port)),
        ("Administrator login", admin_login),
        (f"Password of {admin_login}", admin_password),
        ("Database to create", database.name),
        ("Login to create", database.name),
        ("Create the first admin account now?", "y"),
        ("Work alias", "yonetici-test"),
    ]
    code, screen = _pty_run(argv, pod.env, answers)
    assert code == 0, screen[-4000:]
    assert "username: yonetici-test" in screen
    match = re.search(r"one-time password: (\S+)", screen)
    assert match, screen[-3000:]
    assert "First admin yonetici-test created" in screen
    logs = "".join(p.read_text() for p in (pod.prefix / "var" / "log").glob("install-*.log"))
    assert match[1] not in logs, "the one-time password is shown on the terminal only"
    assert "Önvizit kurulumu tamamlandı." in logs
    _assert_no_secret(pod, screen)
    assert admin_password not in screen and admin_password not in logs, "the typed password is not echoed"
    # A second first admin is refused by the tool itself.
    refused = pod.ctl("admin", "create-first", "--username", "yonetici-iki")
    assert refused.returncode == 2 and "already exists" in refused.stderr


def _wait_down(pod: Pod) -> None:
    deadline = time.monotonic() + 90
    while pod.ctl("status").returncode == 0 and time.monotonic() < deadline:
        time.sleep(1)
    assert pod.ctl("status").returncode != 0, "the stack did not stop"


def _owner(path: Path) -> str:
    import pwd

    return pwd.getpwuid(path.stat().st_uid).pw_name


def test_local_database_install_rerun_upgrade_rollback_restart_uninstall(
    bundles: Bundles, local_pod: Pod, install_local: Runner
) -> None:
    """Owner decision 100: a server without PostgreSQL. The bundled one is created under var/pgdata, run
    by the built-in supervisor before the API, kept across upgrade, rollback and uninstall, and started
    again by `onvizitctl boot` (the @reboot line) after the machine restarts."""
    pod, install = local_pod, install_local
    both = install(bundles.first, "--local-db", "--db-dsn", "postgresql://x@127.0.0.1/x", manager="none")
    assert both.returncode == 2 and "exclude each other" in both.stderr
    if os.geteuid() == 0:
        as_root = _runner(Pod(**{**pod.__dict__, "service_user": "root"}))(
            bundles.first, "--local-db", manager="none"
        )
        assert as_root.returncode == 10 and "never runs as root" in as_root.stdout
    assert not pod.prefix.exists()

    first = install(bundles.run_file, "--local-db", "--public-host", "127.0.0.1", manager="none")
    out = first.stdout + first.stderr
    assert first.returncode == 0, out[-4000:]
    assert "ok       PostgreSQL: bundled 16." in out and "will be created (127.0.0.1 only" in out
    assert "bundled PostgreSQL 16." in out and "data directory" in out and "database" in out
    toml = (pod.prefix / "etc" / "onvizit.toml").read_text()
    assert "bundled = true" in toml and 'bundled_bin = "current/postgres/bin"' in toml
    port = int(re.search(r'dsn = "postgresql://onvizit@127\.0\.0\.1:(\d+)/onvizit"', toml)[1])
    assert port >= 5433
    data = pod.prefix / "var" / "pgdata"
    superuser = pod.prefix / "etc" / "postgres-superuser.secret"
    assert (data / "PG_VERSION").read_text().strip() == "16"
    assert _owner(data) == pod.service_user and data.stat().st_mode & 0o777 == 0o700
    assert superuser.stat().st_mode & 0o777 == 0o600 and _owner(superuser) == pod.service_user
    hba = (data / "pg_hba.conf").read_text().split("# TYPE", 1)[1]
    assert "scram-sha-256" in hba and "trust" not in hba
    assert superuser.read_text().strip() not in out
    _assert_no_secret(pod, out)
    line = f"@reboot {pod.prefix}/bin/onvizitctl boot >/dev/null 2>&1 # onvizit boot hook ({pod.prefix})"
    assert pod.crontab.read_text().splitlines() == [line]
    assert f"Start at boot   : @reboot {pod.prefix}/bin/onvizitctl boot" in out
    status = pod.ctl("status")
    assert re.search(r"postgres\s+running .* ready", status.stdout), status.stdout
    checks = {c["name"]: c for c in _health(pod)["checks"]}
    assert checks["process.postgres"]["status"] == "ok" and checks["database"]["status"] == "ok"
    assert checks["process.api"]["status"] == "ok"
    # Nothing but 127.0.0.1 listens on the database's port.
    with socket.socket() as sock:
        sock.settimeout(2)
        assert sock.connect_ex(("127.0.0.1", port)) == 0

    # Run again: nothing changes, the data and the boot line are kept.
    before = _state(pod)
    again = install(bundles.first, "--public-host", "127.0.0.1", manager="none")
    assert again.returncode == 0, (again.stdout + again.stderr)[-4000:]
    assert "release t1 is installed and intact" in again.stdout and "is kept" in again.stdout
    assert _state(pod) == before
    assert pod.crontab.read_text().splitlines() == [line]

    # A backup with the bundle's pg_dump.
    backup = pod.ctl("db", "backup")
    assert backup.returncode == 0, backup.stderr
    dump = Path(backup.stdout.split("backup: ", 1)[1].strip())
    assert dump.read_bytes()[:5] == b"PGDMP" and dump.stat().st_mode & 0o777 == 0o600

    upgrade = install(bundles.second, "--upgrade", manager="none")
    assert upgrade.returncode == 0, (upgrade.stdout + upgrade.stderr)[-4000:]
    assert (pod.prefix / "current").resolve().name == "t2"
    assert (data / "PG_VERSION").exists() and _health(pod)["status"] != "fail"
    back = install(pod.prefix / "current", "--rollback", manager="none")
    assert back.returncode == 0, (back.stdout + back.stderr)[-4000:]
    assert (pod.prefix / "current").resolve().name == "t1"

    # The container restarts: nothing runs, then the start command (or the @reboot line) runs boot.
    assert pod.ctl("stop").returncode == 0
    _wait_down(pod)
    boot = pod.ctl("boot")
    assert boot.returncode == 0 and "started" in boot.stdout, boot.stdout + boot.stderr
    assert "already running" in pod.ctl("boot").stdout
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline:
        checks = {c["name"]: c for c in _health(pod)["checks"]}
        if checks["process.api"]["status"] == "ok":
            break
        time.sleep(2)
    assert checks["database"]["status"] == "ok", checks

    # Uninstall keeps the data and removes the boot line; --purge-data deletes the data.
    gone = install(pod.prefix / "current", "--uninstall", manager="none")
    assert gone.returncode == 0, gone.stderr[-2000:]
    assert (data / "PG_VERSION").exists() and superuser.exists()
    assert "--purge-data deletes it" in gone.stdout and "DROP DATABASE" not in gone.stdout
    assert pod.crontab.read_text().strip() == ""
    purged = install(bundles.first, "--uninstall", "--purge-data", manager="none")
    assert purged.returncode == 0, purged.stderr[-2000:]
    assert not data.exists() and not superuser.exists()
    assert (pod.prefix / "etc" / "secrets.env").exists(), "keys and secrets stay"


def test_container_without_cron_or_sudo_public_urls_and_the_login_hook(
    bundles: Bundles, database: Database, pod: Pod, install: Runner, tmp_path: Path
) -> None:
    """The hospital's container: sshd is PID 1, no systemd, no cron daemon, root with no sudo, only the
    ports the platform maps reachable. No dead @reboot line is installed (a clear warning instead), the
    outside addresses are the links, and --boot-hook profile writes the login hook for this prefix."""
    (pod.root / "proc" / "1" / "comm").write_text("sshd\n")  # no cron daemon runs
    profile = tmp_path / "profile.d"
    booth, admin = "https://192.0.2.10:30443", "https://192.0.2.10:30444"
    first = install(bundles.first, *_db_args(database), "--public-booth-url", booth, "--public-admin-url",
                    admin, manager="none")  # fmt: skip
    out = first.stdout + first.stderr
    assert first.returncode == 0, out[-4000:]
    assert "warning: no cron daemon runs on this machine, so no @reboot line is installed" in first.stderr
    assert "--boot-hook profile" in first.stderr
    assert not pod.crontab.exists(), "no @reboot line that would never fire"
    assert f"Hasta kabini   : {booth}\n" in first.stdout and f"Yönetim paneli : {admin}\n" in first.stdout
    assert "kabin (iç)   : https://127.0.0.1:" in first.stdout
    assert "Outside access" not in out
    toml = (pod.prefix / "etc" / "onvizit.toml").read_text()
    assert f'public_booth_url = "{booth}"' in toml and f'public_admin_url = "{admin}"' in toml
    links = (pod.prefix / "var" / "access-links.txt").read_text()
    assert booth in links and admin in links
    assert json.loads(pod.ctl("access", "links", "--json").stdout)["booth_url"] == booth
    if os.geteuid() == 0:
        assert "sudo" not in out, "a root login with no sudo is told commands without it"
    _first_sign_in_refusal_is_logged(pod)

    # The login hook: written for this prefix, the public URLs kept without being given again. One made
    # by hand from docs/ops/install.md for this prefix is recognised, kept as .bak and replaced.
    hook = profile / "onvizit-boot.sh"
    profile.mkdir()
    by_hand = (
        "# Start Önvizit once per container start, at the first login.\n"
        f"if [ ! -e /run/onvizit-boot.done ] && [ -x {pod.prefix}/bin/onvizitctl ]; then\n"
        '  if [ "$(id -u)" = 0 ]; then touch /run/onvizit-boot.done; '
        f"{pod.prefix}/bin/onvizitctl boot >/dev/null 2>&1; fi\n"
        "fi\n"
    )
    hook.write_text(by_hand)
    hooked = install(bundles.first, "--boot-hook", "profile", "--profile-dir", str(profile), manager="none")
    assert hooked.returncode == 0, (hooked.stdout + hooked.stderr)[-4000:]
    assert "holds another boot hook" not in hooked.stderr and "written by hand" in hooked.stdout
    assert (profile / "onvizit-boot.sh.bak").read_text() == by_hand
    body = hook.read_text()
    assert f"# onvizit boot hook ({pod.prefix})," in body
    assert f"[ ! -e /run/onvizit-boot.done ] && [ -x {pod.prefix}/bin/onvizitctl ]" in body
    assert (
        f'if [ "$(id -u)" = 0 ]; then touch /run/onvizit-boot.done; {pod.prefix}/bin/onvizitctl boot' in body
    )
    assert subprocess.run(["sh", "-n", str(hook)], check=False).returncode == 0  # noqa: S603, S607
    assert hook.stat().st_mode & 0o777 == 0o644
    assert f"Start at boot   : {hook}" in hooked.stdout and "no cron daemon" not in hooked.stderr
    assert f'public_booth_url = "{booth}"' in (pod.prefix / "etc" / "onvizit.toml").read_text()
    assert "boot_hook=profile" in (pod.prefix / "var" / "install-state").read_text()
    again = install(bundles.first, manager="none")  # the hook and its folder are remembered
    assert again.returncode == 0 and hook.read_text() == body

    # A hook of another prefix is never replaced.
    other = tmp_path / "other.d"
    other.mkdir()
    (other / "onvizit-boot.sh").write_text("# onvizit boot hook (/data/onvizit), written by install.sh\n")
    kept = install(bundles.first, "--boot-hook", "profile", "--profile-dir", str(other), manager="none")
    assert kept.returncode == 0 and "holds another boot hook" in kept.stderr
    assert (other / "onvizit-boot.sh").read_text().startswith("# onvizit boot hook (/data/onvizit)")

    # --boot-hook cron asked for anyway: the line is added, with the warning that it will not fire.
    cron = install(bundles.first, "--boot-hook", "cron", manager="none")
    assert cron.returncode == 0 and "the @reboot line fires only if cron runs" in cron.stderr
    assert pod.crontab.read_text().count("# onvizit boot hook") == 1

    gone = install(bundles.first, "--uninstall", "--profile-dir", str(profile), manager="none")
    assert gone.returncode == 0, gone.stderr[-2000:]
    assert not hook.exists() and pod.crontab.read_text().strip() == ""
    bad = install(bundles.first, "--public-booth-url", "https://192.0.2.10:30443/kabin", manager="none")
    assert bad.returncode == 2 and "a public URL looks like" in bad.stderr


def _first_sign_in_refusal_is_logged(pod: Pod) -> None:
    """Under the pod runner (`onvizitctl run`), why a sign-in step failed reaches var/log/api.log (never the
    code, the password or the secret), and a second begin shows the same secret (the QR code scanned)."""
    import httpx

    made = pod.ctl("admin", "create-first", "--username", "yonetici-1")
    assert made.returncode == 0, made.stderr
    one_time = re.search(r"^one-time password: (\S+)$", made.stdout, re.M)[1]
    port = int(re.search(r"^admin_port = (\d+)", (pod.prefix / "etc" / "onvizit.toml").read_text(), re.M)[1])
    origin = f"https://127.0.0.1:{port}"
    with httpx.Client(base_url=origin, verify=False, timeout=30, trust_env=False) as c:  # noqa: S501 - self-signed
        r = c.post("/admin/v1/auth/login", json={"username": "yonetici-1", "password": one_time},
                   headers={"Origin": origin})  # fmt: skip
        assert r.status_code == 200, r.text
        h = {"Origin": origin, "X-CSRF": r.json()["csrf_token"]}
        first = c.post("/admin/v1/auth/first-login/begin", json={}, headers=h).json()["totp_secret"]
        assert c.post("/admin/v1/auth/first-login/begin", json={}, headers=h).json()["totp_secret"] == first
        new_password = "".join(chr(97 + i % 26) for i in range(20))  # test-only, built at run time
        body = {"new_password": new_password, "code": "000000"}
        wrong = c.post("/admin/v1/auth/first-login/complete", json=body, headers=h)
        assert wrong.status_code == 401
    log = pod.prefix / "var" / "log" / "api.log"
    deadline = time.monotonic() + 20
    while time.monotonic() < deadline and "totp_rejected step=first_login" not in log.read_text(
        errors="replace"
    ):
        time.sleep(0.5)
    text = log.read_text(errors="replace")
    assert "totp_rejected step=first_login reason=" in text and "enrol_pending step=login" in text
    assert one_time not in text and first not in text and "abcdefghijklmnopqrst" not in text
