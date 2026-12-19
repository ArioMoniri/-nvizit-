"""RB-07: health reports whether the data folder sits on an encrypted filesystem (Linux dm-crypt)."""

from __future__ import annotations

from pathlib import Path

from onvizit_api.disk import data_dir_encryption


def tree(tmp_path: Path, mountinfo: str, uuids: dict[str, str], slaves: dict[str, list[str]]) -> dict:
    proc, sys = tmp_path / "proc", tmp_path / "sys"
    (proc / "self").mkdir(parents=True)
    (proc / "self" / "mountinfo").write_text(mountinfo)
    for dev, uuid in uuids.items():
        (sys / "dev" / "block" / dev / "dm").mkdir(parents=True)
        (sys / "dev" / "block" / dev / "dm" / "uuid").write_text(uuid + "\n")
    for dev, below in slaves.items():
        for i, lower in enumerate(below):
            d = sys / "dev" / "block" / dev / "slaves" / f"s{i}"
            d.mkdir(parents=True)
            (d / "dev").write_text(lower + "\n")
    return {"proc": proc, "sys": sys}


MOUNTS = (
    "28 1 8:1 / / rw,relatime - ext4 /dev/sda1 rw\n"
    "40 28 253:0 / /opt/onvizit/var rw,relatime - ext4 /dev/mapper/data rw\n"
    "41 28 253:5 / /srv/lvm rw,relatime - xfs /dev/mapper/vg-lv rw\n"
    "42 28 0:50 / /srv/enc rw,relatime - ecryptfs /srv/.enc rw\n"
)


def test_luks_volume_is_reported_encrypted(tmp_path):
    roots = tree(tmp_path, MOUNTS, {"253:0": "CRYPT-LUKS2-abc-data"}, {})
    assert data_dir_encryption("/opt/onvizit/var/objects/research", **roots) == "encrypted"


def test_logical_volume_on_luks_is_reported_encrypted(tmp_path):
    roots = tree(tmp_path, MOUNTS, {"253:5": "LVM-xyz", "253:1": "CRYPT-LUKS2-abc-pv"}, {"253:5": ["253:1"]})
    assert data_dir_encryption("/srv/lvm/objects", **roots) == "encrypted"


def test_plain_disk_and_stacked_filesystem(tmp_path):
    roots = tree(tmp_path, MOUNTS, {}, {})
    (roots["sys"] / "dev" / "block" / "8:1").mkdir(parents=True)
    assert data_dir_encryption("/opt/onvizit-other/objects", **roots) == "not_encrypted"
    assert data_dir_encryption("/srv/enc/objects", **roots) == "encrypted"


def test_unknown_when_the_kernel_view_is_missing(tmp_path):
    assert data_dir_encryption("/opt/x", proc=tmp_path / "none", sys=tmp_path / "none") == "unknown"
    roots = tree(tmp_path, "garbage line\n", {}, {})
    assert data_dir_encryption("/opt/x", **roots) == "unknown"
    # A device the kernel does not describe (overlay, network or container mounts): do not guess.
    roots = tree(tmp_path / "b", "28 1 0:99 / / rw - overlay overlay rw\n", {}, {})
    assert data_dir_encryption("/opt/x", **roots) == "unknown"
