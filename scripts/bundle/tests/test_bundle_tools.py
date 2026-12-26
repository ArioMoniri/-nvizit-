"""Build-machine helpers (bundle_tools.py), the installer helper's health summary, and shellcheck.

Run: uv run pytest -q -o addopts="" scripts/bundle/tests/test_bundle_tools.py
"""

from __future__ import annotations

import importlib.util
import json
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

BUNDLE = Path(__file__).resolve().parents[1]


def _load(name: str):
    spec = importlib.util.spec_from_file_location(name, BUNDLE / f"{name}.py")
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


tools = _load("bundle_tools")
# A key header, assembled so that no file of the repository carries one.
KEY_HEADER = b"-----BEGIN " + b"PRIVATE KEY-----"
RSA_KEY_HEADER = b"-----BEGIN RSA " + b"PRIVATE KEY-----"
helper = _load("install_helper")


def _wheel(folder: Path, name: str, members: dict[str, bytes] | None = None) -> Path:
    path = folder / name
    with zipfile.ZipFile(path, "w") as archive:
        for member, body in (members or {"pkg/__init__.py": b""}).items():
            archive.writestr(member, body)
    return path


def test_the_glibc_minimum_is_the_newest_per_wheel_oldest_tag(tmp_path: Path) -> None:
    _wheel(tmp_path, "pure-1.0-py3-none-any.whl")
    _wheel(tmp_path, "a-1.0-cp312-cp312-manylinux2014_x86_64.manylinux_2_17_x86_64.whl")
    _wheel(tmp_path, "b-1.0-cp312-cp312-manylinux_2_24_x86_64.manylinux_2_28_x86_64.whl")
    _wheel(tmp_path, "c-1.0-cp312-cp312-manylinux1_x86_64.manylinux_2_28_x86_64.manylinux_2_5_x86_64.whl")
    assert tools.wheels_minimum(tmp_path) == ((2, 24), [])
    assert tools.wheel_minimum("manylinux1_x86_64") == (2, 5)
    _wheel(tmp_path, "d-1.0-cp312-cp312-linux_x86_64.whl")
    assert tools.wheels_minimum(tmp_path)[1] == ["d-1.0-cp312-cp312-linux_x86_64.whl"]
    assert tools.main(["glibc", "--wheels", str(tmp_path)]) == 1, "an unjudgeable compiled wheel fails"


def test_the_runtime_minimum_is_read_from_symbol_versions(tmp_path: Path) -> None:
    (tmp_path / "lib").mkdir()
    (tmp_path / "lib" / "x.so").write_bytes(b"\x7fELF" + b"\0GLIBC_2.17\0GLIBC_2.3.4\0GLIBC_2.14\0")
    (tmp_path / "notes.txt").write_bytes(b"GLIBC_2.99\0")  # not an ELF file
    assert tools.runtime_minimum(tmp_path) == (2, 17)


def test_every_carried_build_counts_for_the_glibc_minimum(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    wheels, runtime, postgres = (tmp_path / n for n in ("wheels", "runtime", "postgres"))
    for folder, version in ((runtime, b"17"), (postgres, b"25")):
        (folder / "bin").mkdir(parents=True)
        (folder / "bin" / "x").write_bytes(b"\x7fELF\0GLIBC_2." + version + b"\0")
    wheels.mkdir()
    assert (
        tools.main(["glibc", "--wheels", str(wheels), "--runtime", str(runtime), "--runtime", str(postgres)])
        == 0
    )
    assert capsys.readouterr().out.strip() == "2.25"


def test_requirements_pin_every_wheel_by_hash(tmp_path: Path) -> None:
    wheel = _wheel(tmp_path, "Some_Pkg-2.0.1-py3-none-any.whl")
    text = tools.requirements(tmp_path)
    assert text == f"some-pkg==2.0.1 --hash=sha256:{tools.sha256(wheel)}\n"


def _clean_tree(root: Path) -> Path:
    (root / "knowledge" / "content").mkdir(parents=True)
    (root / "knowledge" / "content" / "a.yaml").write_text("url: http://127.0.0.1:8000\nversion: 1.2.3.4.5\n")
    (root / "config").mkdir()
    (root / "config" / "onvizit.example.toml").write_text('bind = "0.0.0.0"\ncidr = "192.0.2.0/24"\n')
    (root / "wheels").mkdir()
    _wheel(
        root / "wheels", "certifi-1-py3-none-any.whl", {"certifi/cacert.pem": b"-----BEGIN CERTIFICATE-----"}
    )
    (root / "web" / "patient").mkdir(parents=True)
    (root / "web" / "patient" / "app.js").write_text("var v='10.1.2.3';")  # third-party text is not scanned
    return root


@pytest.mark.parametrize(
    ("path", "body", "rule"),
    [
        ("etc/secrets.env", b"X=1", "secret-file-name"),
        ("knowledge/.env", b"X=1", "secret-file-name"),
        ("knowledge/keys/server.key", b"x", "secret-file-name"),
        ("knowledge/content/note.txt", KEY_HEADER, "private-key"),
        ("knowledge/content/hosts.yaml", b"host: 10.20.30.40\n", "non-loopback-address"),
        ("config/onvizit.example.toml", b'dsn = "postgresql://a@172.16.0.9/b"\n', "non-loopback-address"),
        ("knowledge/models/model.safetensors", b"x", "model-weights"),
        ("knowledge/content/muayene_form_dahiliye.json", b"{}", "raw-form-name"),
        ("knowledge/tests/fixture.yaml", b"x: 1", "test-path"),
    ],
)
def test_the_scan_finds_each_planted_item(tmp_path: Path, path: str, body: bytes, rule: str) -> None:
    root = _clean_tree(tmp_path)
    assert tools.scan(root) == []
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(body)
    assert (path, rule) in tools.scan(root)


def test_the_scan_opens_wheels(tmp_path: Path) -> None:
    root = _clean_tree(tmp_path)
    _wheel(root / "wheels", "bad-1-py3-none-any.whl", {"bad/id_rsa": RSA_KEY_HEADER})
    assert ("wheels/bad-1-py3-none-any.whl!bad/id_rsa", "secret-file-name") in tools.scan(root)


def test_sums_cover_every_file_but_themselves(tmp_path: Path) -> None:
    root = _clean_tree(tmp_path)
    count = tools.write_sums(root)
    listed = (root / "SHA256SUMS").read_text().splitlines()
    assert count == len(listed) == len([p for p in root.rglob("*") if p.is_file()]) - 1
    argv = ["sha256sum", "--check", "--strict", "--quiet", "SHA256SUMS"]
    done = subprocess.run(argv, cwd=root, check=False)  # noqa: S603
    assert done.returncode == 0


def test_info_is_written_as_json_and_plain_lines(tmp_path: Path) -> None:
    code = tools.main(["info", str(tmp_path), "--version", "1.0", "--glibc", "2.28", "--schema-head", "0011",
                       "--python", "CPython 3.12", "--clips", "0", "--knowledge-hash", "ab"])  # fmt: skip
    assert code == 0
    env = (tmp_path / "BUNDLE.env").read_text().splitlines()
    assert "MIN_GLIBC=2.28" in env and "VERSION=1.0" in env and "CLIPS=0" in env and "STAND_INS=false" in env
    assert "POSTGRES=none" in env
    tools.main(["info", str(tmp_path), "--version", "1.0", "--glibc", "2.28", "--schema-head", "0011",
                "--python", "P", "--clips", "0", "--knowledge-hash", "ab",
                "--postgres", "16.16", "--clip-manifest-sha256", "c" * 64])  # fmt: skip
    assert "POSTGRES=16.16" in (tmp_path / "BUNDLE.env").read_text().splitlines()
    assert json.loads((tmp_path / "BUNDLE.json").read_text())["clip_manifest_sha256"] == "c" * 64


def test_the_health_summary_names_what_is_left_for_the_panel() -> None:
    report = {
        "status": "warn",
        "phase": "commissioning",
        "checks": [
            {"name": "process.api", "status": "ok", "code": "ready", "required": True},
            {"name": "endpoint.model", "status": "warn", "code": "not_configured", "required": True},
            {"name": "endpoint.stt", "status": "warn", "code": "stand_in", "required": True},
            {"name": "endpoint.tts", "status": "ok", "code": "reachable", "required": True},
            {"name": "tls", "status": "fail", "code": "x", "required": False},
            {"name": "database", "status": "fail", "code": "not_migrated", "required": True},
        ],
    }
    lines = helper.health_summary(report)
    assert lines[0] == "    health: warn (commissioning)"
    assert "    not configured yet: model (not_configured); set it in the admin panel" in lines
    assert "    not configured yet: speech to text (stand_in); set it in the admin panel" in lines
    assert not any("text to speech" in line for line in lines)
    assert "    FAILED: database (not_migrated)" in lines and not any("tls" in line for line in lines)
    # The gate: our own processes and data (N8). The database is ours, so its failure shuts it.
    assert not helper.health_ready(report)
    assert helper.health_why(report) == "own: database not_migrated"
    report["checks"][-1]["status"] = "ok"
    assert helper.health_ready(report), "outside services not set yet and an advisory tls do not gate"
    report["checks"][0]["status"] = "fail"
    assert not helper.health_ready(report)
    assert not helper.health_ready({"checks": []})


def _report(phase: str, model: tuple[str, str], api: str = "ok") -> dict:
    def check(name: str, status: str, code: str) -> dict:
        return {"name": name, "status": status, "code": code, "required": True, "ms": 0, "detail": {}}

    return {
        "status": "fail",
        "phase": phase,
        "generated_at": "2026-12-23T01:02:03Z",
        "checks": [
            check("process.api", api, "ready" if api == "ok" else "unreachable"),
            check("database", "ok", "reachable"),
            check("keys", "ok", "usable"),
            check("knowledge", "ok", "verified"),
            check("content", "ok", "readable"),
            check("endpoint.model", *model),
            check("endpoint.stt", "ok", "reachable"),
            check("endpoint.appointments", "fail", "not_configured"),
        ],
    }


def test_an_outside_service_down_in_production_never_shuts_the_ready_gate(tmp_path: Path) -> None:
    """N8: the hospital's model service refusing connections fails the production report, yet the gate
    opens (our own processes and data are ready); the WARNING block names it, since when, and what the
    booth does meanwhile. --require-external shuts the gate and says it is the outside service."""
    report = _report("production", ("fail", "unreachable"))
    assert helper.health_ready(report)
    assert helper.health_why(report) == "none"
    assert not helper.health_ready(report, require_external=True)
    assert helper.health_why(report, require_external=True) == (
        "external: endpoint.model unreachable, endpoint.appointments not_configured"
    )
    outages = tmp_path / "outside-services.json"
    first = helper.track_outages(report, str(outages))
    assert first == {"endpoint.model": {"since": "2026-12-23T01:02:03Z", "code": "unreachable"}}
    later = {**report, "generated_at": "2026-12-23T09:00:00Z"}
    assert helper.track_outages(later, str(outages))["endpoint.model"]["since"] == "2026-12-23T01:02:03Z"
    block = helper.health_external(later, helper.track_outages(later, str(outages)))
    text = "\n".join(block)
    assert "WARNING: outside services that do not answer" in text
    assert "never cause a rollback" in text and "--require-external" in text
    assert (
        "  - model (endpoint.model unreachable), not answering since at least 2026-12-23 01:02:03 UTC" in text
    )
    assert "    meanwhile: visits go on; the booth asks its questions in the fixed order" in text
    assert "appointment" not in text, "a service not set yet is the summary's 'not configured yet' line"
    lines = helper.health_summary(later)
    assert (
        lines[0]
        == "    health: fail (production); our own processes and data are ready, see the WARNING below"
    )
    assert "    not configured yet: appointment service (not_configured); set it in the admin panel" in lines
    assert not any("model" in line for line in lines), "an outage is not 'not configured yet'"
    back = {**later, "checks": [{**c, "status": "ok"} if c["name"] == "endpoint.model" else c
                                for c in later["checks"]]}  # fmt: skip
    assert helper.track_outages(back, str(outages)) == {} and helper.health_external(back) == []
    assert "192." not in outages.read_text() and "http" not in outages.read_text(), "names and times only"


def test_an_own_process_not_ready_shuts_the_gate_and_is_named(tmp_path: Path) -> None:
    report = _report("production", ("fail", "unreachable"), api="fail")
    assert not helper.health_ready(report)
    assert helper.health_why(report) == "own: process.api unreachable"


def test_the_helper_gate_commands_read_standard_input(tmp_path: Path) -> None:
    def run(command: str, doc: object, *extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603
            [sys.executable, "-I", str(BUNDLE / "install_helper.py"), command, *extra],
            input=json.dumps(doc) if not isinstance(doc, str) else doc,
            capture_output=True, text=True, check=False,
        )  # fmt: skip

    down = _report("production", ("fail", "unreachable"))
    outages = str(tmp_path / "o.json")
    assert run("health-ready", down, "--outages", outages).returncode == 0
    assert run("health-ready", down, "--require-external").returncode == 1
    assert run("health-ready", _report("production", ("ok", "reachable"), api="fail")).returncode == 1
    assert run("health-why", down, "--require-external").stdout.startswith("external: endpoint.model")
    assert (
        "since at least 2026-12-23 01:02:03 UTC" in run("health-external", down, "--outages", outages).stdout
    )
    assert run("health-external", _report("production", ("ok", "reachable"))).stdout == ""
    empty = run("health-why", "")
    assert empty.returncode == 2 and empty.stdout.startswith("own: onvizitctl health gave no report")


def test_the_installer_refuses_bad_options_before_anything(tmp_path: Path) -> None:
    def run(*argv: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603
            ["bash", str(BUNDLE / "install.sh"), *argv],  # noqa: S607
            capture_output=True, text=True, check=False,
            env={"PATH": "/usr/bin:/bin", "TMPDIR": str(tmp_path), "HOME": str(tmp_path)},
        )  # fmt: skip

    assert run("--help").returncode == 0
    assert run("--bogus").returncode == 2
    assert run("--uninstall", "--purge").returncode == 2
    assert run("--purge", "--purge").returncode == 2
    assert run("--scheme", "ftp").returncode == 2
    done = run("--prefix", str(tmp_path / "p"), "--non-interactive")
    assert done.returncode == 11, "outside a bundle the checksum files are missing"
    assert not (tmp_path / "p").exists()


SCRIPTS = ["install.sh", "build_bundle.sh", "selfextract.sh"]


@pytest.mark.skipif(shutil.which("shellcheck") is None, reason="shellcheck is not installed")
def test_shellcheck_is_clean() -> None:
    done = subprocess.run(  # noqa: S603
        ["shellcheck", "--severity=style", *(str(BUNDLE / s) for s in SCRIPTS)],  # noqa: S607
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode == 0, done.stdout


def test_media_pack_holds_every_checked_file_and_refuses_a_changed_clip(tmp_path: Path) -> None:
    import tarfile

    from conftest import make_media_pack

    pack, sha = make_media_pack(tmp_path)
    assert pack.name == f"onvizit-media-{sha[:12]}.tar"
    assert (pack.parent / f"{pack.name}.sha256").read_text().startswith(hashlib_sha(pack))
    with tarfile.open(pack) as archive:
        names = sorted(n.split("/", 1)[1] for n in archive.getnames() if "/" in n)
        info = json.loads(archive.extractfile(f"{pack.stem}/MEDIA.json").read())
    assert {"MEDIA.json", "SHA256SUMS", "clips-manifest.json", "line_videos.json",
            "mascot/lines/index.json"} <= set(names)  # fmt: skip
    assert (info["clip_manifest_sha256"], info["clips"], info["videos"], info["masters"]) == (sha, 2, 1, 2)
    assert sum(n.startswith("masters/") and "." in n for n in names) == 2
    # Made twice from the same files: the same bytes.
    first = pack.read_bytes()
    assert make_media_pack(tmp_path / "again")[0].read_bytes() == first

    # A master that differs from its entry is refused, and no pack is written.
    shutil.rmtree(tmp_path / "dist")
    wav = next((tmp_path / "masters").glob("*.wav"))
    good = wav.read_bytes()
    wav.write_bytes(b"re-encoded")
    pack_cmd = ["bash", str(tmp_path / "media-repo" / "scripts" / "bundle" / "media_pack.sh"),
                "--clips", str(tmp_path / "clip-export"), "--masters", str(tmp_path / "masters"),
                "--out", str(tmp_path / "dist")]  # fmt: skip
    done = subprocess.run(pack_cmd, capture_output=True, text=True, check=False)  # noqa: S603
    assert done.returncode != 0 and "master" in done.stderr and not list((tmp_path / "dist").glob("*.tar"))
    wav.write_bytes(good)
    # A clip that changed after the export is refused too.
    (next((tmp_path / "clip-export" / "clips").glob("*.mp3"))).write_bytes(b"changed")
    done = subprocess.run(  # noqa: S603
        ["bash", str(tmp_path / "media-repo" / "scripts" / "bundle" / "media_pack.sh"),  # noqa: S607
         "--clips", str(tmp_path / "clip-export"), "--out", str(tmp_path / "dist")],
        capture_output=True, text=True, check=False,
    )  # fmt: skip
    assert done.returncode != 0 and not list((tmp_path / "dist").glob("*.tar"))


def hashlib_sha(path: Path) -> str:
    import hashlib

    return hashlib.sha256(path.read_bytes()).hexdigest()


def _wrapper(prefix: Path, service_user: str, fake_body: str = "") -> Path:
    """The machine's ``bin/onvizitctl`` as install.sh writes it, with a stand-in onvizitctl that prints its
    arguments, its user and its standard input (``fake_body``: what it runs instead)."""
    import re as _re

    script = (BUNDLE / "install.sh").read_text(encoding="utf-8")
    body = _re.search(r"\nwrite_command\(\) \{.*?\n\}\n", script, _re.S)
    assert body is not None
    fake = prefix / "current" / "venv" / "bin" / "onvizitctl"
    fake.parent.mkdir(parents=True)
    fake.write_text(
        "#!/bin/sh\n"
        + (
            fake_body
            or 'printf "user=%s\\n" "$(id -un)"\n'
            'for a in "$@"; do printf "arg=%s\\n" "$a"; done\n'
            'printf "stdin=%s\\n" "$(cat)"\n'
        )
    )
    fake.chmod(0o755)
    head = f"PREFIX={prefix}\nSERVICE_USER={service_user}\nSAFE_PATH=/usr/bin:/bin\n"
    run = f"{head}{body.group(0)}\nwrite_command\n"
    subprocess.run(["bash", "-c", run], check=True)  # noqa: S603, S607
    return prefix / "bin" / "onvizitctl"


@pytest.mark.parametrize("form", ["separate", "joined"])
def test_the_wrapper_opens_a_from_file_itself_and_hands_it_on_stdin(tmp_path: Path, form: str) -> None:
    import getpass

    wrapper = _wrapper(tmp_path / "pod", getpass.getuser())
    secret = tmp_path / "key.txt"
    secret.write_text("the-value\n")
    secret.chmod(0o600)
    flag = ["--from-file", str(secret)] if form == "separate" else [f"--from-file={secret}"]
    done = subprocess.run(  # noqa: S603
        [str(wrapper), "secrets", "set", "appointments.api_key", *flag],
        capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL,
    )  # fmt: skip
    lines = done.stdout.splitlines()
    want = ["arg=--from-file", "arg=-"] if form == "separate" else ["arg=--from-file=-"]
    assert lines[1:4] == ["arg=--config", f"arg={tmp_path}/pod/etc/onvizit.toml", "arg=secrets"]
    assert lines[-1 - len(want) : -1] == want and lines[-1] == "stdin=the-value"
    assert str(secret) not in done.stdout


def test_the_wrapper_leaves_a_from_file_dash_and_other_arguments_alone(tmp_path: Path) -> None:
    import getpass

    wrapper = _wrapper(tmp_path / "pod", getpass.getuser())
    done = subprocess.run(  # noqa: S603
        [str(wrapper), "settings", "set", "stt.url", "--from-file", "-"],
        capture_output=True, text=True, check=True, input="https://stt.pod.test/v1",
    )  # fmt: skip
    assert done.stdout.splitlines()[-3:] == ["arg=--from-file", "arg=-", "stdin=https://stt.pod.test/v1"]
    missing = subprocess.run(  # noqa: S603
        [str(wrapper), "secrets", "set", "x", "--from-file", str(tmp_path / "nope")],
        capture_output=True, text=True, check=False, stdin=subprocess.DEVNULL,
    )  # fmt: skip
    assert missing.returncode != 0 and "arg=" not in missing.stdout


@pytest.mark.skipif(
    not hasattr(__import__("os"), "geteuid")
    or __import__("os").geteuid() != 0
    or shutil.which("runuser") is None,
    reason="needs root and runuser",
)
def test_root_s_own_0600_file_reaches_the_service_account(tmp_path: Path) -> None:
    """On the pod: root runs `onvizitctl secrets set NAME --from-file /tmp/key` with a root-owned 0600
    file; the command runs as the service account and still gets the value."""
    import os
    import tempfile

    base = Path(tempfile.mkdtemp(prefix="onvizit-wrapper-"))
    try:
        base.chmod(0o755)
        wrapper = _wrapper(base / "pod", "nobody")
        for folder in (base / "pod", *(p for p in (base / "pod").rglob("*") if p.is_dir())):
            folder.chmod(0o755)
        secret = tmp_path / "root-only.txt"
        secret.write_text("root-value\n")
        secret.chmod(0o600)
        assert os.stat(secret).st_uid == 0
        done = subprocess.run(  # noqa: S603
            [str(wrapper), "secrets", "set", "x", "--from-file", str(secret)],
            capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL,
        )  # fmt: skip
        lines = done.stdout.splitlines()
        assert lines[0] == "user=nobody" and lines[-1] == "stdin=root-value"
    finally:
        shutil.rmtree(base)


#: The stand-in prints the model variables in its environment, then those handed over on its descriptor.
_ENV_FAKE = (
    'for a in "$@"; do printf "arg=%s\\n" "$a"; done\n'
    "env | grep '^ONVIZIT_LLM_' | sed 's/^/env:/'\n"
    'if [ -n "$ONVIZIT_HANDED_ENV_FD" ]; then sed "s/^/handed:/" <&9; fi\n'
)
_LLM_ENV = {
    "ONVIZIT_LLM_BASE_URL": "http://model.pod.test:8000/v1",
    "ONVIZIT_LLM_MODEL": "a-test-name",
    "ONVIZIT_LLM_API_KEY": "the-shell-key",
    "ONVIZIT_LLM_ALLOWED_NAMES": "x",  # the allow list is the settings' alone: never handed over
}


def test_the_wrapper_keeps_the_shell_s_model_variables_for_the_service_account_s_own_run(
    tmp_path: Path,
) -> None:
    """Run as the service account itself: the environment is not cleared, the variables reach the command."""
    import getpass
    import os

    wrapper = _wrapper(tmp_path / "pod", getpass.getuser(), _ENV_FAKE)
    done = subprocess.run(  # noqa: S603
        [str(wrapper), "eval", "--lane", "all"],
        capture_output=True, text=True, check=True, env={**os.environ, **_LLM_ENV},
    )  # fmt: skip
    assert "env:ONVIZIT_LLM_MODEL=a-test-name" in done.stdout.splitlines()


@pytest.mark.skipif(
    not hasattr(__import__("os"), "geteuid")
    or __import__("os").geteuid() != 0
    or shutil.which("runuser") is None,
    reason="needs root and runuser",
)
def test_root_s_model_variables_reach_the_service_account_on_a_descriptor_never_an_argument() -> None:
    """Site, kit 3c: root exported ONVIZIT_LLM_BASE_URL and ONVIZIT_LLM_MODEL and ran `onvizitctl eval
    --lane all`; `runuser ... env -i` dropped them. They go over on descriptor 9 now (the key too), never
    as arguments; the allow list and other variables do not."""
    import os
    import tempfile

    base = Path(tempfile.mkdtemp(prefix="onvizit-wrapper-"))
    try:
        base.chmod(0o755)
        wrapper = _wrapper(base / "pod", "nobody", _ENV_FAKE)
        for folder in (base / "pod", *(p for p in (base / "pod").rglob("*") if p.is_dir())):
            folder.chmod(0o755)
        done = subprocess.run(  # noqa: S603
            [str(wrapper), "eval", "--lane", "all"],
            capture_output=True, text=True, check=True, stdin=subprocess.DEVNULL,
            env={**os.environ, **_LLM_ENV, "ONVIZIT_OTHER": "o"},
        )  # fmt: skip
        lines = done.stdout.splitlines()
        handed = sorted(
            line.removeprefix("handed:") for line in lines if line.startswith("handed:") and "=" in line
        )
        assert handed == sorted(f"{k}={v}" for k, v in _LLM_ENV.items() if k != "ONVIZIT_LLM_ALLOWED_NAMES")
        assert not [line for line in lines if line.startswith("env:")]  # env -i: nothing else came along
        assert not any("the-shell-key" in line for line in lines if line.startswith("arg="))
    finally:
        shutil.rmtree(base)


def test_tls_puts_the_kiosk_ip_and_the_listen_address_in_the_certificate(tmp_path: Path) -> None:
    """Kiosks open the booth by IP and port (--public-booth-url https://<ip>:<port>, --bind <ip>): the
    certificate names both, issued by the kit CA, and a later new address re-issues it with the same CA."""
    from types import SimpleNamespace

    from cryptography import x509

    def cfg(**kw: str) -> SimpleNamespace:
        base = {"scheme": "https", "public_host": "", "public_booth_url": "", "public_admin_url": "",
                "bind": "0.0.0.0",  # noqa: S104 - the default listen address
                "tls_cert": tmp_path / "tls/server.crt", "tls_key": tmp_path / "tls/server.key"}  # fmt: skip
        return SimpleNamespace(**{**base, **kw})

    def ips() -> set[str]:
        cert = x509.load_pem_x509_certificate((tmp_path / "tls/server.crt").read_bytes())
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        return {str(a) for a in san.get_values_for_type(x509.IPAddress)}

    first = cfg(public_booth_url="https://198.51.100.7:8443", bind="198.51.100.7")
    assert helper.tls(first, ["192.0.2.10"])["tls"] == "created"
    assert {"198.51.100.7", "192.0.2.10", "127.0.0.1"} <= ips()
    ca = (tmp_path / "tls/ca.crt").read_bytes()
    assert helper.tls(first, ["192.0.2.10"])["tls"] == "reused"
    moved = cfg(public_admin_url="https://198.51.100.8:8444")
    assert helper.tls(moved, ["192.0.2.10"])["tls"] == "reissued"
    assert {"198.51.100.7", "198.51.100.8"} <= ips()
    assert (tmp_path / "tls/ca.crt").read_bytes() == ca
    assert helper.tls(cfg(scheme="http"), [])["tls"] == "plain_http"


def test_every_patient_language_of_the_repository_is_in_the_bundle_knowledge(tmp_path: Path, capsys) -> None:  # type: ignore[no-untyped-def]
    """Site N6: the booth offers a language only when its pack translations and booth texts are installed.
    The build copies content/ whole; this check fails the build should a language's files go missing."""
    repo = BUNDLE.parents[1]
    tree = tmp_path / "tree"
    shutil.copytree(repo / "content", tree / "knowledge" / "content")
    assert tools.languages(tree) == (["tr", "en", "ar", "ru"], [])
    assert tools.main(["languages", str(tree)]) == 0
    assert capsys.readouterr().out.strip() == "tr,en,ar,ru"
    (tree / "knowledge/content/packs/i18n/en/dahiliye.yaml").unlink()
    (tree / "knowledge/content/phrases/ui_phrases_ru.yaml").unlink()
    installed, missing = tools.languages(tree)
    assert installed == ["tr", "ar"]
    assert missing == [
        "knowledge/content/packs/i18n/en/dahiliye.yaml",
        "knowledge/content/phrases/ui_phrases_ru.yaml",
    ]
    assert tools.main(["languages", str(tree)]) == 1
    assert "dahiliye.yaml" in capsys.readouterr().err


def test_a_pod_without_its_consent_texts_runs_degraded_and_the_installer_says_so() -> None:
    """Owner decision 2026-12-26 (option B): missing consent texts never shut the ready gate (the api starts,
    staff screens work), and the installer prints a WARNING that the pod runs degraded."""
    report = _report("production", ("ok", "reachable"))
    degraded = {
        **report,
        "checks": [*report["checks"], {"name": "consent_texts", "status": "warn", "code": "degraded_missing",
                                       "required": True, "ms": 0, "detail": {"state": "degraded"}}],
    }  # fmt: skip
    assert helper.health_ready(degraded) and helper.health_why(degraded) == "none"
    text = "\n".join(helper.health_degraded(degraded))
    assert "WARNING: this pod runs DEGRADED" in text
    assert "(knowledge/content/consent/text_sha256.json)\nare missing: no consent can be taken" in text
    assert "«Lütfen görevliye başvurun.»" in text and "the staff screens work" in text
    assert helper.health_degraded(report) == []
    fine = {
        "name": "consent_texts",
        "status": "ok",
        "code": "readable",
        "required": True,
        "ms": 0,
        "detail": {},
    }
    ok = {**report, "checks": [*report["checks"], fine]}
    assert helper.health_degraded(ok) == []
