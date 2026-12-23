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


def _move_kit(out: Path, path: str | None = None, *extra: str) -> subprocess.CompletedProcess[str]:
    env = {"PATH": path or os.environ["PATH"], "HOME": str(out), "LANG": "C.UTF-8"}
    return subprocess.run(  # noqa: S603
        ["bash", str(MOVE_KIT), "--offline", "--bundle", "--out", str(out), *extra],  # noqa: S607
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


OTHER = "onvizit-media-fedcba987654.tar"
DELTA = "onvizit-media-delta-0123456789ab-fedcba987654.tar"


def test_media_names_the_one_pack_the_kit_carries(tmp_path: Path) -> None:
    """--media ID (the id the installer names on a mismatch) packs that pack only; a delta never installs."""
    out = _downloads(tmp_path / "kit")
    for name in (OTHER, DELTA):
        (out / name).write_bytes(name.encode() * 32)
        _write_sum(out, name)
    result = _move_kit(out, None, "--media", "0123456789ab")
    assert result.returncode == 0, result.stdout + result.stderr
    names = {Path(m.name).name for m in _members(out / f"{KIT}.tar")}
    assert MEDIA in names and OTHER not in names and DELTA not in names, names
    bad = _move_kit(out, None, "--media", "5f82")
    assert bad.returncode == 2 and "12-character" in bad.stderr


def test_kit_install_takes_the_full_pack_not_a_delta(tmp_path: Path) -> None:
    # A full pack whose id sorts after "delta", named with --media (the install file pins another one, #321):
    # the kit's install.sh must still pass the full pack.
    full = "onvizit-media-ffffffffffff.tar"
    out = _downloads(tmp_path / "kit")
    (out / MEDIA).rename(out / full)
    (out / f"{MEDIA}.sha256").unlink()
    _write_sum(out, full)
    (out / DELTA).write_bytes(b"delta stand-in\n")
    _write_sum(out, DELTA)
    result = _move_kit(out, None, "--media", "ffffffffffff")
    assert result.returncode == 0, result.stdout + result.stderr
    work = tmp_path / "server"
    work.mkdir()
    with tarfile.open(out / f"{KIT}.tar") as tar:
        tar.extractall(work, filter="data")
    args = tmp_path / "args.txt"
    ran = _kit_sh(work / KIT / "install.sh", env={**os.environ, "KIT_ARGS": str(args)})
    assert ran.returncode == 0, ran.stdout + ran.stderr
    assert args.read_text().splitlines() == ["--local-db", "--media", f"./{full}"]
