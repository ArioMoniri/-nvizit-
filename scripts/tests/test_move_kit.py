"""scripts/ops/move-kit.sh --offline --bundle: how the one-file kit is packed (no AppleDouble files, no
extended attributes, every member root's) with GNU tar, with bsdtar (as on macOS) and without
``sha256sum`` (macOS: ``shasum -a 256``), and the kit's install.sh, which skips ``._*`` files a Mac adds
and fails on a damaged file. No network, no gh."""

from __future__ import annotations

import hashlib
import os
import shutil
import subprocess
import tarfile
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[2]
MOVE_KIT = REPO / "scripts" / "ops" / "move-kit.sh"
RUN = "onvizit-t9-linux-x86_64.run"
MEDIA = "onvizit-media-0123456789ab.tar"
KIT = "onvizit-kit-t9"

# The stand-in install file: records the options install.sh hands it. Like the real one, a shell header
# (``lines=``: where the payload starts) and then a gzip tar that holds BUNDLE.env, which pins the clip
# manifest the media pack must match (CLIP_MANIFEST_SHA256).
MANIFEST_SHA = "0123456789ab" + "c" * 52
FAKE_HEADER = '#!/bin/sh\nlines=5\nprintf "%s\\n" "$@" > "$KIT_ARGS"\nexit 0\n'


def _payload(manifest_sha: str = MANIFEST_SHA) -> bytes:
    import io

    body = f"ONVIZIT_VERSION=t9\nCLIP_MANIFEST_SHA256={manifest_sha}\n".encode()
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w:gz") as archive:
        member = tarfile.TarInfo("onvizit-t9/BUNDLE.env")
        member.size = len(body)
        archive.addfile(member, io.BytesIO(body))
    return out.getvalue()


FAKE_RUN = FAKE_HEADER.encode() + _payload()


def _write_sum(folder: Path, name: str) -> None:
    digest = hashlib.sha256((folder / name).read_bytes()).hexdigest()
    (folder / f"{name}.sha256").write_text(f"{digest}  {name}\n")


def _downloads(folder: Path) -> Path:
    """What move-kit.sh leaves after a download: the install file, the media pack and their sums."""
    folder.mkdir(parents=True, exist_ok=True)
    (folder / RUN).write_bytes(FAKE_RUN)
    (folder / MEDIA).write_bytes(b"media pack stand-in\n" * 64)
    for name in (RUN, MEDIA):
        _write_sum(folder, name)
    return folder


def _tool_dir(tmp_path: Path, *, drop: tuple[str, ...] = (), extra: dict[str, str] | None = None) -> Path:
    """A PATH of links to the machine's tools, without ``drop``, with ``extra`` scripts in front."""
    farm = tmp_path / "bin"
    farm.mkdir()
    for folder in ("/usr/local/bin", "/usr/bin", "/bin"):
        if not Path(folder).is_dir():
            continue
        for tool in Path(folder).iterdir():
            target = farm / tool.name
            if tool.name in drop or target.exists() or target.is_symlink():
                continue
            target.symlink_to(tool.resolve() if tool.is_symlink() else tool)
    for name, body in (extra or {}).items():
        path = farm / name
        if path.exists() or path.is_symlink():
            path.unlink()
        path.write_text(body)
        path.chmod(0o755)
    return farm


def _move_kit(out: Path, path: str | None = None) -> subprocess.CompletedProcess[str]:
    env = {"PATH": path or os.environ["PATH"], "HOME": str(out), "LANG": "C.UTF-8"}
    return subprocess.run(  # noqa: S603
        ["bash", str(MOVE_KIT), "--offline", "--bundle", "--out", str(out)],  # noqa: S607
        capture_output=True, text=True, timeout=120, check=False, env=env,
    )  # fmt: skip


def _kit_sh(script: Path, *argv: str, env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    """Runs the kit's install.sh with ``sh``, as on the server."""
    return subprocess.run(  # noqa: S603
        ["sh", str(script), *argv],  # noqa: S607
        capture_output=True, text=True, timeout=60, check=False, env=env,
    )  # fmt: skip


def _members(kit_tar: Path) -> list[tarfile.TarInfo]:
    with tarfile.open(kit_tar) as tar:
        return tar.getmembers()


def _assert_clean(kit_tar: Path) -> None:
    members = _members(kit_tar)
    names = {m.name for m in members}
    assert {f"{KIT}/install.sh", f"{KIT}/{RUN}", f"{KIT}/{MEDIA}", f"{KIT}/{RUN}.sha256"} <= names
    assert not [n for n in names if Path(n).name.startswith("._")], names
    for member in members:
        assert (member.uid, member.gid) == (0, 0), (member.name, member.uid, member.gid)
        assert member.uname in ("", "root") and member.gname in ("", "root"), member.name
        assert not [k for k in member.pax_headers if "xattr" in k.lower()], member.pax_headers


def _set_xattr(path: Path) -> bool:
    try:
        os.setxattr(path, "user.com.apple.provenance", b"\x01\x02")
    except OSError:
        return False
    return True


def test_gnu_tar_kit_is_owned_by_root_with_no_mac_files(tmp_path: Path) -> None:
    out = _downloads(tmp_path / "kit")
    (out / f"._{RUN}").write_bytes(b"\x00\x05\x16\x07 AppleDouble")  # left by a copy from a Mac
    result = _move_kit(out)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"one file for the server: {out}/{KIT}.tar" in result.stdout
    _assert_clean(out / f"{KIT}.tar")
    digest = hashlib.sha256((out / f"{KIT}.tar").read_bytes()).hexdigest()
    assert (out / f"{KIT}.tar.sha256").read_text().split() == [digest, f"{KIT}.tar"]


@pytest.mark.skipif(shutil.which("bsdtar") is None, reason="bsdtar (libarchive-tools) is not installed")
def test_bsdtar_kit_carries_no_xattrs_and_root_owners(tmp_path: Path) -> None:
    """bsdtar is macOS's tar: --no-mac-metadata, --no-xattrs, --uid 0 --gid 0 (no xattr headers)."""
    out = _downloads(tmp_path / "kit")
    had_xattr = _set_xattr(out / RUN)
    farm = _tool_dir(tmp_path, extra={"tar": f'#!/bin/sh\nexec {shutil.which("bsdtar")} "$@"\n'})
    result = _move_kit(out, str(farm))
    assert result.returncode == 0, result.stdout + result.stderr
    _assert_clean(out / f"{KIT}.tar")
    if had_xattr:
        raw = (out / f"{KIT}.tar").read_bytes()
        assert b"LIBARCHIVE.xattr" not in raw and b"SCHILY.xattr" not in raw


def test_without_sha256sum_shasum_is_used(tmp_path: Path) -> None:
    """macOS has no sha256sum: move-kit.sh and the kit's install.sh fall back to `shasum -a 256`."""
    real = shutil.which("sha256sum")
    assert real
    log = tmp_path / "shasum.log"
    shasum = f'#!/bin/sh\necho "$*" >> {log}\n[ "$1" = -a ] && [ "$2" = 256 ] && shift 2\nexec {real} "$@"\n'
    farm = _tool_dir(tmp_path, drop=("sha256sum",), extra={"shasum": shasum})
    assert not (farm / "sha256sum").exists()
    out = _downloads(tmp_path / "kit")
    result = _move_kit(out, str(farm))
    assert result.returncode == 0, result.stdout + result.stderr
    calls = log.read_text().splitlines()
    assert calls[0].startswith("-a 256 -c ") and calls[-1] == f"-a 256 {KIT}.tar"
    # The kit's own install.sh on a server without sha256sum.
    work = tmp_path / "server"
    work.mkdir()
    with tarfile.open(out / f"{KIT}.tar") as tar:
        tar.extractall(work, filter="data")
    args = tmp_path / "args.txt"
    env = {"PATH": str(farm), "KIT_ARGS": str(args)}
    ran = _kit_sh(work / KIT / "install.sh", env=env)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert args.read_text().splitlines() == ["--local-db", "--media", f"./{MEDIA}"]
    assert sum("-a 256 -c" in line for line in log.read_text().splitlines()) >= 3


def _kit_on_server(tmp_path: Path) -> Path:
    out = _downloads(tmp_path / "kit")
    result = _move_kit(out)
    assert result.returncode == 0, result.stdout + result.stderr
    work = tmp_path / "server"
    work.mkdir()
    with tarfile.open(out / f"{KIT}.tar") as tar:
        tar.extractall(work, filter="data")
    return work / KIT


def test_kit_install_skips_appledouble_files_and_passes_options(tmp_path: Path) -> None:
    kit = _kit_on_server(tmp_path)
    # What a Mac's tar leaves beside each file: binary AppleDouble files, one of them named *.sha256.
    (kit / f"._{RUN}.sha256").write_bytes(b"\x00\x05\x16\x07\x00\x02\x00\x00Mac OS X        \xff\xfe")
    (kit / "._install.sh").write_bytes(b"\x00\x05\x16\x07")
    (kit / f"._{MEDIA}").write_bytes(b"\x00\x05\x16\x07")
    args = tmp_path / "args.txt"
    env = {**os.environ, "KIT_ARGS": str(args)}
    ran = _kit_sh(kit / "install.sh", "--prefix", "/data/onvizit-test", env=env)
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert args.read_text().splitlines() == [
        "--local-db", "--media", f"./{MEDIA}", "--prefix", "/data/onvizit-test",
    ]  # fmt: skip
    upgrade = _kit_sh(kit / "install.sh", "--upgrade", env=env)
    assert upgrade.returncode == 0, upgrade.stderr
    assert args.read_text().splitlines() == ["--upgrade", "--media", f"./{MEDIA}"]


def test_kit_install_refuses_a_damaged_file(tmp_path: Path) -> None:
    kit = _kit_on_server(tmp_path)
    with (kit / MEDIA).open("ab") as media:
        media.write(b"changed")
    args = tmp_path / "args.txt"
    ran = _kit_sh(kit / "install.sh", env={**os.environ, "KIT_ARGS": str(args)})
    assert ran.returncode != 0 and not args.exists()
    # With no checksum file left (only a Mac's ._ copy), nothing is installed either.
    for sums in kit.glob("onvizit-*.sha256"):
        sums.unlink()
    (kit / f"._{RUN}.sha256").write_bytes(b"\x00\x05\x16\x07")
    ran = _kit_sh(kit / "install.sh", env={**os.environ, "KIT_ARGS": str(args)})
    assert ran.returncode == 11 and "missing" in ran.stderr and not args.exists()


def test_the_kit_takes_the_pack_of_the_install_file_s_clip_manifest(tmp_path: Path) -> None:
    """media/pack keeps the current pack and the one before (and deltas): the kit carries only the pack
    named after the clip manifest the install file pins (BUNDLE.env), whatever sorts first."""
    out = _downloads(tmp_path / "kit")
    for other in ("onvizit-media-00aaaaaaaaaa.tar", "onvizit-media-delta-00aaaaaaaaaa-0123456789ab.tar"):
        (out / other).write_bytes(b"another pack\n")
        _write_sum(out, other)
    result = _move_kit(out)
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"ready in {out} ({RUN}, {MEDIA})" in result.stdout
    with tarfile.open(out / f"{KIT}.tar") as kit:
        names = {Path(n).name for n in kit.getnames()}
    assert MEDIA in names and not any(n.startswith("onvizit-media-00") or "-delta-" in n for n in names)


def test_without_the_release_s_pack_the_kit_is_not_made(tmp_path: Path) -> None:
    out = _downloads(tmp_path / "kit")
    (out / MEDIA).rename(out / "onvizit-media-00aaaaaaaaaa.tar")
    (out / f"{MEDIA}.sha256").unlink()
    _write_sum(out, "onvizit-media-00aaaaaaaaaa.tar")
    result = _move_kit(out)
    assert result.returncode != 0 and "media pack of clip manifest 0123456789ab" in result.stderr
    assert not (out / f"{KIT}.tar").exists()


# --no-media and the media download (a stand-in gh and curl: no network). The media pack on media/pack is
# kept in parts (``<pack>.parts``); the raw file host is the stand-in curl, the git blob API the stand-in gh.
COMMIT = "c0ffee"
PART_SIZE = 3000

FAKE_GH = r"""#!/bin/sh
echo "$*" >> "$REMOTE/gh.log"
path=""
for arg in "$@"; do case "$arg" in repos/*) path=$arg ;; esac; done
case "$path" in
  */actions/runs/*/artifacts) echo 555 ;;
  */actions/artifacts/555/zip) cat "$REMOTE/bundle.zip" ;;
  */branches/media/pack) echo "$COMMIT" ;;
  */contents/*)
    name=${path#*/contents/}; name=${name%%\?*}
    [ -f "$REMOTE/pack/$name" ] || { echo "gh: Not Found (HTTP 404)" >&2; exit 1; }
    cat "$REMOTE/pack/$name" ;;
  */git/trees/"$COMMIT") for f in "$REMOTE"/pack/*; do n=${f##*/}; echo "blob-$n $n"; done ;;
  */git/blobs/blob-*)
    name=${path##*/blob-}
    if [ -f "$REMOTE/blob-damaged-$name" ]; then echo "damaged"; else cat "$REMOTE/pack/$name"; fi ;;
  *) echo "fake gh: unexpected $*" >&2; exit 1 ;;
esac
"""

# The raw file host: REMOTE/plan holds "<name> <mode>" lines. fail2: the first two calls send a third of what
# is left and drop the connection, the third sends the rest; down: every call fails; damaged: every call
# sends other bytes. -C - resumes from the size of the file already there (logged as "<name> <offset>").
FAKE_CURL = r"""#!{python} -I
import os, sys
from pathlib import Path
args = sys.argv[1:]
out = Path(args[args.index("-o") + 1])
name = args[-1].rsplit("/", 1)[1]
remote = Path(os.environ["REMOTE"])
plan = dict(line.split() for line in (remote / "plan").read_text().splitlines() if line.strip())
mode = plan.get(name, "ok")
calls = remote / f"curl-{{name}}.n"
n = int(calls.read_text()) + 1 if calls.exists() else 1
calls.write_text(str(n))
offset = out.stat().st_size if "-C" in args and out.exists() else 0
with (remote / "curl.log").open("a") as log:
    log.write(f"{{name}} {{offset}}\n")
if mode == "down":
    sys.exit(7)
data = (remote / "pack" / name).read_bytes()
if mode == "damaged":
    out.write_bytes(b"x" * len(data))
    sys.exit(0)
with out.open("ab" if offset else "wb") as handle:
    if mode == "fail2" and n <= 2:
        handle.write(data[offset : offset + (len(data) - offset) // 3])
        sys.exit(56)
    handle.write(data[offset:])
"""


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _remote(tmp_path: Path, plan: str = "") -> tuple[Path, bytes]:
    """media/pack with the pack in two parts, and the bundle run's artifact (install file and sum)."""
    import zipfile

    remote = tmp_path / "remote"
    (remote / "pack").mkdir(parents=True)
    whole = bytes(range(256)) * (2 * PART_SIZE // 256 + 1)
    parts = [whole[:PART_SIZE], whole[PART_SIZE:]]
    lines = []
    for number, data in enumerate(parts, start=1):
        name = f"{MEDIA}.part-{number:02d}"
        (remote / "pack" / name).write_bytes(data)
        lines.append(f"{_sha(data)}  {name}")
    lines.append(f"{_sha(whole)}  {MEDIA}")
    (remote / "pack" / f"{MEDIA}.parts").write_text("\n".join(lines) + "\n")
    with zipfile.ZipFile(remote / "bundle.zip", "w") as archive:
        archive.writestr(RUN, FAKE_RUN)
        archive.writestr(f"{RUN}.sha256", f"{_sha(FAKE_RUN)}  {RUN}\n")
    (remote / "plan").write_text(plan)
    return remote, whole


def _online(tmp_path: Path, remote: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    import sys

    farm = _tool_dir(tmp_path, extra={"gh": FAKE_GH, "curl": FAKE_CURL.format(python=sys.executable)})
    out = tmp_path / "kit"
    out.mkdir(exist_ok=True)
    env = {
        "PATH": str(farm), "HOME": str(out), "LANG": "C.UTF-8", "REMOTE": str(remote), "COMMIT": COMMIT,
        "MOVE_KIT_RETRY_DELAY": "0",
    }  # fmt: skip
    return subprocess.run(  # noqa: S603
        ["bash", str(MOVE_KIT), "--run", "77", "--bundle", "--out", str(out), *extra],  # noqa: S607
        capture_output=True, text=True, timeout=180, check=False, env=env,
    )  # fmt: skip


def _kit_media(tmp_path: Path) -> bytes:
    with tarfile.open(tmp_path / "kit" / f"{KIT}.tar") as kit:
        member = kit.extractfile(f"{KIT}/{MEDIA}")
        assert member is not None
        return member.read()


def test_no_media_kit_carries_no_pack_and_only_upgrades(tmp_path: Path) -> None:
    """--no-media (a hotfix that pins the pack the server has): no pack in the kit, even one left in --out;
    the kit's install.sh runs --upgrade without --media, says the installed pack is kept, and refuses a
    first install."""
    out = _downloads(tmp_path / "kit")
    env = {"PATH": os.environ["PATH"], "HOME": str(out), "LANG": "C.UTF-8"}
    result = subprocess.run(  # noqa: S603
        ["bash", str(MOVE_KIT), "--offline", "--bundle", "--no-media", "--out", str(out)],  # noqa: S607
        capture_output=True, text=True, timeout=120, check=False, env=env,
    )  # fmt: skip
    assert result.returncode == 0, result.stdout + result.stderr
    assert f"left out {MEDIA} (--no-media)" in result.stdout and "no media pack" in result.stdout
    assert MANIFEST_SHA[:12] in result.stdout  # the pack the install file pins, to compare on the server
    names = {Path(m.name).name for m in _members(out / f"{KIT}.tar")}
    assert names == {KIT, "install.sh", RUN, f"{RUN}.sha256"}, names
    work = tmp_path / "server"
    work.mkdir()
    with tarfile.open(out / f"{KIT}.tar") as tar:
        tar.extractall(work, filter="data")
    args = tmp_path / "args.txt"
    kit_env = {**os.environ, "KIT_ARGS": str(args)}
    first = _kit_sh(work / KIT / "install.sh", env=kit_env)
    assert first.returncode == 2 and "no media pack" in first.stderr and not args.exists()
    upgrade = _kit_sh(work / KIT / "install.sh", "--upgrade", "--remove-kit", env=kit_env)
    assert upgrade.returncode == 0, upgrade.stdout + upgrade.stderr
    assert "installed voices and videos are kept" in upgrade.stdout
    assert args.read_text().splitlines() == ["--upgrade", "--remove-kit"]
    # A damaged install file is still refused.
    with (work / KIT / RUN).open("ab") as run:
        run.write(b"changed")
    args.unlink()
    assert _kit_sh(work / KIT / "install.sh", "--upgrade", env=kit_env).returncode != 0 and not args.exists()


def test_no_media_downloads_no_media(tmp_path: Path) -> None:
    remote, _ = _remote(tmp_path)
    result = _online(tmp_path, remote, "--no-media")
    assert result.returncode == 0, result.stdout + result.stderr
    calls = (remote / "gh.log").read_text()
    assert "media/pack" not in calls and "contents" not in calls and "blobs" not in calls, calls
    assert not (remote / "curl.log").exists()
    names = {Path(m.name).name for m in _members(tmp_path / "kit" / f"{KIT}.tar")}
    assert not [n for n in names if n.startswith("onvizit-media-")], names


def test_a_part_that_fails_twice_is_resumed_then_joined(tmp_path: Path) -> None:
    remote, whole = _remote(tmp_path, plan=f"{MEDIA}.part-01 fail2\n")
    result = _online(tmp_path, remote)
    assert result.returncode == 0, result.stdout + result.stderr
    assert result.stderr.count(f"{MEDIA}.part-01 cut off") == 2
    log = (remote / "curl.log").read_text().splitlines()
    tries = [int(line.split()[1]) for line in log if "part-01" in line]
    assert len(tries) == 3 and tries[0] == 0 and 0 < tries[1] < tries[2] < PART_SIZE, tries  # resumed
    assert "blobs" not in (remote / "gh.log").read_text()
    assert _kit_media(tmp_path) == whole
    assert not list((tmp_path / "kit").glob("*.part-*")), "parts are removed once joined"


def test_when_the_raw_host_fails_the_part_comes_from_the_blob_api(tmp_path: Path) -> None:
    remote, whole = _remote(tmp_path, plan=f"{MEDIA}.part-02 down\n")
    result = _online(tmp_path, remote)
    assert result.returncode == 0, result.stdout + result.stderr
    blobs = [line for line in (remote / "gh.log").read_text().splitlines() if "git/blobs" in line]
    assert blobs == [
        f"api -H Accept: application/vnd.github.raw repos/ArioMoniri/-nvizit-/git/blobs/blob-{MEDIA}.part-02"
    ], blobs
    assert _kit_media(tmp_path) == whole


def test_a_part_that_never_matches_its_sum_is_never_joined(tmp_path: Path) -> None:
    remote, _ = _remote(tmp_path, plan=f"{MEDIA}.part-02 damaged\n")
    (remote / f"blob-damaged-{MEDIA}.part-02").write_text("")
    result = _online(tmp_path, remote)
    assert result.returncode != 0 and f"could not download {MEDIA}.part-02 intact" in result.stderr
    assert result.stderr.count(f"{MEDIA}.part-02 arrived damaged") == 4
    assert not (tmp_path / "kit" / MEDIA).exists() and not (tmp_path / "kit" / f"{KIT}.tar").exists()


OTHER = "onvizit-media-fedcba987654.tar"
DELTA = "onvizit-media-delta-0123456789ab-fedcba987654.tar"


def test_media_names_the_one_pack_the_kit_carries(tmp_path: Path) -> None:
    """--media ID (the id the installer names on a mismatch) packs that pack only; a delta never installs."""
    out = _downloads(tmp_path / "kit")
    for name in (OTHER, DELTA):
        (out / name).write_bytes(name.encode() * 32)
        _write_sum(out, name)
    env = {"PATH": os.environ["PATH"], "HOME": str(out), "LANG": "C.UTF-8"}

    def move_kit(*extra: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(  # noqa: S603
            ["bash", str(MOVE_KIT), "--offline", "--bundle", "--out", str(out), *extra],  # noqa: S607
            capture_output=True, text=True, timeout=120, check=False, env=env,
        )  # fmt: skip

    result = move_kit("--media", "fedcba987654")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "pins clip manifest 0123456789ab" in result.stderr  # not the pack the install file pins
    names = {Path(m.name).name for m in _members(out / f"{KIT}.tar")}
    assert OTHER in names and MEDIA not in names and DELTA not in names, names
    bad = move_kit("--media", "5f82")
    assert bad.returncode == 2 and "12-character" in bad.stderr
    both = move_kit("--media", "fedcba987654", "--no-media")
    assert both.returncode == 2 and "exclude each other" in both.stderr


def test_kit_install_takes_the_full_pack_not_a_delta(tmp_path: Path) -> None:
    """An install file that pins no clip manifest: the one full pack in --out, never a delta beside it."""
    out = _downloads(tmp_path / "kit")
    (out / RUN).write_bytes(FAKE_HEADER.encode())  # no BUNDLE.env payload
    _write_sum(out, RUN)
    full = "onvizit-media-ffffffffffff.tar"  # sorts after "delta"
    (out / MEDIA).rename(out / full)
    (out / f"{MEDIA}.sha256").unlink()
    _write_sum(out, full)
    (out / DELTA).write_bytes(b"delta stand-in\n")
    _write_sum(out, DELTA)
    result = _move_kit(out)
    assert result.returncode == 0, result.stdout + result.stderr
    work = tmp_path / "server"
    work.mkdir()
    with tarfile.open(out / f"{KIT}.tar") as tar:
        tar.extractall(work, filter="data")
    assert not (work / KIT / DELTA).exists()
    args = tmp_path / "args.txt"
    ran = _kit_sh(work / KIT / "install.sh", env={**os.environ, "KIT_ARGS": str(args)})
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert args.read_text().splitlines() == ["--local-db", "--media", f"./{full}"]


def test_media_id_at_the_tip_of_media_pack_is_downloaded_in_parts(tmp_path: Path) -> None:
    remote, whole = _remote(tmp_path, plan=f"{MEDIA}.part-02 fail2\n")
    result = _online(tmp_path, remote, "--media", MEDIA[len("onvizit-media-") : -len(".tar")])
    assert result.returncode == 0, result.stdout + result.stderr
    assert "commits?sha=media/pack" not in (remote / "gh.log").read_text()  # the tip holds it
    assert _kit_media(tmp_path) == whole
