"""Owner decision 186: the off-box copy folder of the scheduled backups, ``backup.copy_to``, is a runtime
setting of the on-prem admin panel. ``platform_operator`` sets it; it is an absolute folder that exists on
this server (another disk or a mounted share), never a URL or a user name, never the backups folder. The
backup view shows it with the last backup and the last copy. Empty (the default): no copy, dumps stay on
the server. Folders and accounts here are made up."""

from __future__ import annotations

import io
import json
from contextlib import aclosing
from pathlib import Path

import pytest

from onvizit_api import backup_status, cli
from onvizit_api import settings_registry as reg
from tests.conftest import make_settings
from tests.test_local_auth import ORIGIN, _enrol, _onprem_app, _session

KEY = "backup.copy_to"


def _refused(value: object) -> None:
    with pytest.raises(reg.SettingRefused) as refused:
        reg.validate(KEY, value)
    assert (refused.value.code, refused.value.key) == ("out_of_bounds", KEY)


# --- the registry ------------------------------------------------------------------------------------


def test_the_key_is_the_backup_jobs_live_setting_and_empty_by_default():
    spec = reg.REGISTRY[KEY]
    assert (spec.type, spec.page, spec.takes_effect, spec.applied_by) == (
        "string",
        "Settings › Backups",
        reg.LIVE,
        reg.BACKUP,
    )
    assert spec.default == "" and reg.defaults()[KEY] == ""
    assert KEY in reg.ONPREM_ONLY_KEYS and KEY in reg.SERVER_FOLDER_KEYS
    assert KEY not in reg.RESTART_KEYS and KEY not in reg.BOOTH_KEYS  # the booth never sees it


def test_only_an_absolute_folder_without_a_url_or_user_name_fits():
    for good in (
        "",
        "/mnt/yedek",
        "/mnt/yedek/onvizit",
        "/srv/backup-copy",
        "/media/disk 2/önvizit",
        "/a/..b",
    ):
        assert reg.validate(KEY, good) == good, good
    for bad in (
        "relative/dir",
        "mnt/yedek",
        "//nas/share",
        "smb://kullanici:parola@nas/yedek",
        "nfs://nas/yedek",
        "/mnt/kullanici:parola@nas",
        "/mnt/../etc",
        "/mnt/yedek/..",
        "/mnt/a\\b",
        "/mnt/a\nb",
        "/" + "a" * 512,
        None,
        1,
    ):
        _refused(bad)


def test_the_folder_must_exist_on_this_server_and_lie_outside_the_backups(tmp_path: Path):
    backups = tmp_path / "var" / "backups"
    (backups / "inner").mkdir(parents=True)
    share = tmp_path / "share"
    share.mkdir()
    (tmp_path / "a-file").write_text("x")
    reg.check_server_folder(KEY, str(share), backups_dir=str(backups))
    reg.check_server_folder(KEY, "", backups_dir=str(backups))  # no copy
    reg.check_server_folder("tts.file_root", "/not/checked/here", backups_dir=str(backups))
    for bad in (
        tmp_path / "not-mounted",  # an unmounted share: refused, never filled on the system disk
        tmp_path / "a-file",
        backups,
        backups / "inner",
        tmp_path / "var",  # the backups folder would be inside the copy folder
        Path("/"),
    ):
        with pytest.raises(reg.SettingRefused):
            reg.check_server_folder(KEY, str(bad), backups_dir=str(backups))
    link = tmp_path / "link-to-backups"
    link.symlink_to(backups)
    with pytest.raises(reg.SettingRefused):
        reg.check_server_folder(KEY, str(link), backups_dir=str(backups))
    with pytest.raises(reg.SettingRefused):
        reg.check_server_folder(KEY, str(share) + "\n", backups_dir=str(backups))


# --- the view ----------------------------------------------------------------------------------------


def _last(folder: Path, **doc: object) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    (folder / backup_status.STATE_FILE).write_text(json.dumps(doc), encoding="utf-8")


def test_the_view_passes_on_known_fields_only(tmp_path: Path):
    folder = tmp_path / "backups"
    assert backup_status.view("", reg.defaults(), ())["available"] is False
    empty = backup_status.view(str(folder), reg.defaults(), ())
    assert empty == {"available": True, "last": None, "copy_to": {"value": "", "set": False}, "copy": None}
    _last(
        folder,
        status="ok",
        ok_at="2026-12-23T03:00:00Z",
        attempted_at="2026-12-23T03:00:00Z",
        file="onvizit-20261223T030000Z.dump",
        bytes=123456,
        tables=88,
        kept=7,
        seconds=4.2,
        copied="failed:PermissionError",
        copy_source="settings",
        extra="/opt/somewhere/secret",
    )
    view = backup_status.view(str(folder), {**reg.defaults(), KEY: "/mnt/yedek"}, (KEY,))
    assert view["last"]["file"] == "onvizit-20261223T030000Z.dump" and "extra" not in view["last"]
    assert view["copy"] == {
        "result": "failed",
        "code": "PermissionError",
        "at": "2026-12-23T03:00:00Z",
        "source": "settings",
    }
    assert view["copy_to"] == {"value": "/mnt/yedek", "set": True}
    _last(folder, status="ok", file="../../etc/passwd", copied="ok; rm -rf /", ok_at="dün")
    view = backup_status.view(str(folder), reg.defaults(), ())
    assert "file" not in view["last"] and "ok_at" not in view["last"]
    assert view["copy"]["result"] == "failed" and view["copy"]["code"] == "unknown"
    _last(folder, status="weird")
    assert backup_status.view(str(folder), reg.defaults(), ())["last"] is None
    (folder / backup_status.STATE_FILE).write_text("not json")
    assert backup_status.last_round(str(folder)) is None


# --- through the panel and the shell -----------------------------------------------------------------


@pytest.mark.integration
async def test_the_operator_sets_the_folder_and_the_view_shows_it_with_the_last_round(
    app_factory, tmp_path: Path
):
    backups = tmp_path / "pod" / "var" / "backups"
    share = tmp_path / "mnt" / "yedek"
    share.mkdir(parents=True)
    app, clock = _onprem_app(app_factory, backup_dir=str(backups))
    secret = await _enrol(app, clock)
    c, csrf = await _session(app, clock, secret)
    h = {"Origin": ORIGIN, "X-CSRF": csrf}
    async with aclosing(c):
        r = await c.get("/admin/v1/backups")
        assert r.status_code == 200, r.text
        assert r.json() == {
            "available": True,
            "last": None,
            "copy_to": {"value": "", "set": False},
            "copy": None,
        }
        assert r.headers["cache-control"] == "no-store"
        version = (await c.get("/admin/v1/settings")).json()["version"]
        for bad in (str(tmp_path / "not-mounted"), "smb://kullanici:parola@nas/yedek", str(backups), "yedek"):
            r = await c.put(
                f"/admin/v1/settings/{KEY}", json={"value": bad}, headers={**h, "If-Match": str(version)}
            )
            assert (r.status_code, r.json()["error"]["code"]) == (422, "out_of_bounds"), bad
        r = await c.put(
            f"/admin/v1/settings/{KEY}", json={"value": str(share)}, headers={**h, "If-Match": str(version)}
        )
        assert r.status_code == 200, r.text
        version = r.json()["version"]
        _last(backups, status="ok", ok_at="2026-12-23T03:00:00Z", file="onvizit-20261223T030000Z.dump",
              bytes=2048, tables=12, kept=1, copied="ok", copy_source="settings")  # fmt: skip
        view = (await c.get("/admin/v1/backups")).json()
        assert view["copy_to"] == {"value": str(share), "set": True}
        assert view["copy"] == {
            "result": "ok",
            "code": None,
            "at": "2026-12-23T03:00:00Z",
            "source": "settings",
        }
        assert view["last"]["tables"] == 12
        # Back to the default: no copy, the dumps stay on the server.
        r = await c.put(
            f"/admin/v1/settings/{KEY}", json={"value": ""}, headers={**h, "If-Match": str(version)}
        )
        assert r.status_code == 200 and (await c.get("/admin/v1/backups")).json()["copy_to"]["value"] == ""


@pytest.mark.integration
def test_the_shell_sets_it_on_the_pod_only(db_url, tmp_path: Path, monkeypatch, capsys):
    share = tmp_path / "share"
    share.mkdir()

    def run(*argv: str, stdin: str) -> int:
        monkeypatch.setattr("sys.stdin", io.StringIO(stdin))
        return cli.admin_main([*argv, "--database-url", db_url])

    cloud = make_settings(db_url, tmp_path)
    monkeypatch.setattr("onvizit_api.config.get_settings", lambda: cloud)
    assert run("settings", "set", KEY, stdin=str(share)) == 2
    assert "refused: onprem_only" in capsys.readouterr().err
    pod = make_settings(db_url, tmp_path, deployment="onprem", keycloak_admin_client_id="",
                        backup_dir=str(tmp_path / "var" / "backups"))  # fmt: skip
    monkeypatch.setattr("onvizit_api.config.get_settings", lambda: pod)
    assert run("settings", "set", KEY, stdin=str(tmp_path / "missing")) == 2
    err = capsys.readouterr().err
    assert f"refused: out_of_bounds ({KEY})" in err and "exists on this server" in err
    assert run("settings", "set", KEY, stdin=str(share)) == 0
    assert "applied by the backup job at its next round (no restart)" in capsys.readouterr().out
