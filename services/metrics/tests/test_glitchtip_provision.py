"""GlitchTip provisioning on every deploy (infra/glitchtip/provision.py + infra/aws/glitchtip-provision.sh).

The ops "Hatalar" screen (this service) reads GlitchTip with a read-only API token from OpenBao, and
every service reports to its own GlitchTip project. The provisioning creates them idempotently. The
GlitchTip ORM and OpenBao are replaced by doubles here; the shell wrapper runs against a stub `docker`.
"""

from __future__ import annotations

import importlib.util
import io
import json
import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[3]
SCRIPT = ROOT / "infra/glitchtip/provision.py"
WRAPPER = ROOT / "infra/aws/glitchtip-provision.sh"
USERDATA = ROOT / "infra/aws/pod-userdata.sh"

BAO_ROOT = "s.bao-root-test-value"  # noqa: S105 - test double value
OPERATOR_TOKEN = "f" * 64  # noqa: S105 - a token an operator set from the ops panel


def _load():
    spec = importlib.util.spec_from_file_location("glitchtip_provision", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    sys.modules["glitchtip_provision"] = mod
    spec.loader.exec_module(mod)
    return mod


gp = _load()


class StoreDouble:
    """The GlitchTip ORM as the provisioning sees it (users, organisations, projects, keys, tokens)."""

    def __init__(self) -> None:
        self.users: dict[str, dict] = {}
        self.orgs: dict[str, dict] = {}
        self.projects: dict[tuple[str, str], dict] = {}
        self.tokens: list[dict] = []
        self.created: list[str] = []
        self._next_id = 1
        self._next_token = 1

    def ensure_service_user(self, email: str) -> str:
        u = self.users.get(email)
        if u is None:
            u = self.users[email] = {"email": email}
            self.created.append(f"user:{email}")
        # always re-asserted: no password login, not staff, not superuser, no alert mail
        u.update(usable_password=False, is_staff=False, is_superuser=False, is_active=True, subscribe=False)
        return email

    def ensure_org(self, slug: str, user: str) -> str:
        o = self.orgs.get(slug)
        if o is None:
            o = self.orgs[slug] = {"slug": slug, "members": []}
            self.created.append(f"org:{slug}")
        if user not in o["members"]:
            o["members"].append(user)
        return slug

    def ensure_project(self, org: str, name: str, platform: str) -> tuple[int, str]:
        p = self.projects.get((org, name))
        if p is None:
            p = self.projects[(org, name)] = {
                "id": self._next_id,
                "key": f"{self._next_id:032x}",
                "platform": platform,
            }
            self._next_id += 1
            self.created.append(f"project:{name}")
        return p["id"], p["key"]

    def ensure_token(self, user: str, label: str, scopes: tuple[str, ...]) -> str:
        t = next((t for t in self.tokens if t["user"] == user and t["label"] == label), None)
        if t is None:
            t = {"user": user, "label": label, "value": f"{self._next_token:064x}", "active": True}
            self._next_token += 1
            self.tokens.append(t)
            self.created.append(f"token:{label}")
        t["scopes"] = tuple(scopes)
        return t["value"]

    def token_is_valid(self, value: str) -> bool:
        return any(
            t["value"] == value and t["active"] and "event:read" in t.get("scopes", ()) for t in self.tokens
        )


class VaultDouble:
    def __init__(self, data: dict | None = None) -> None:
        self.data = data
        self.writes: list[dict] = []

    def read(self) -> dict | None:
        return None if self.data is None else dict(self.data)

    def write(self, data: dict) -> None:
        self.writes.append(dict(data))
        self.data = dict(data)


def test_fresh_glitchtip_gets_identity_org_projects_and_a_read_only_token():
    store, vault = StoreDouble(), VaultDouble()
    result = gp.provision(store, vault)

    (user,) = store.users.values()
    assert user["usable_password"] is False and not user["is_staff"] and not user["is_superuser"]
    assert user["subscribe"] is False and user["email"].endswith(".invalid")
    assert list(store.orgs) == ["onvizit"] and store.orgs["onvizit"]["members"] == [user["email"]]
    names = {name for _, name in store.projects}
    assert names == {"api", "metrics", "inference", "patient-web", "ops-web"}
    (token,) = store.tokens
    assert set(token["scopes"]) == {"project:read", "event:read", "org:read"}
    assert not any(s.endswith((":write", ":admin")) for s in token["scopes"])
    assert vault.writes == [{"api_token": token["value"]}]

    env = result["env"]
    assert env["GLITCHTIP_ORG"] == "onvizit"
    assert set(env) == {
        "GLITCHTIP_ORG",
        "GLITCHTIP_DSN_API",
        "GLITCHTIP_DSN_METRICS",
        "GLITCHTIP_DSN_INFERENCE",
        "GLITCHTIP_DSN_PATIENT_WEB",
        "GLITCHTIP_DSN_OPS_WEB",
    }
    pid, key = store.projects[("onvizit", "api")]["id"], store.projects[("onvizit", "api")]["key"]
    assert env["GLITCHTIP_DSN_API"] == f"http://{key}@glitchtip-web:8000/{pid}"
    for name, value in env.items():
        if name.startswith("GLITCHTIP_DSN_"):
            assert gp.DSN.fullmatch(value), name
    assert result["token_written"] is True
    # the result goes to the deploy log and the stack env: never the token
    assert token["value"] not in json.dumps(result)


def test_second_run_creates_nothing_and_keeps_the_stored_token():
    store, vault = StoreDouble(), VaultDouble()
    first = gp.provision(store, vault)
    created = list(store.created)
    second = gp.provision(store, vault)
    assert store.created == created
    assert second["env"] == first["env"]
    assert second["token_written"] is False and len(vault.writes) == 1


def test_a_valid_token_set_from_the_ops_panel_is_not_overwritten():
    store = StoreDouble()
    store.tokens.append(
        {
            "user": "someone",
            "label": "rotated",
            "value": OPERATOR_TOKEN,
            "active": True,
            "scopes": ("event:read",),
        }
    )
    vault = VaultDouble({"api_token": OPERATOR_TOKEN})
    result = gp.provision(store, vault)
    assert result["token_written"] is False and vault.writes == []


def test_a_stale_token_is_replaced_and_other_fields_are_kept():
    store, vault = StoreDouble(), VaultDouble({"api_token": "0" * 64, "note": "kept"})
    result = gp.provision(store, vault)
    assert result["token_written"] is True
    assert vault.data == {"api_token": store.tokens[0]["value"], "note": "kept"}


def test_extra_scopes_on_the_existing_token_are_removed():
    store, vault = StoreDouble(), VaultDouble()
    gp.provision(store, vault)
    store.tokens[0]["scopes"] = ("event:read", "event:admin", "org:write")
    gp.provision(store, vault)
    assert set(store.tokens[0]["scopes"]) == {"project:read", "event:read", "org:read"}


def test_dsn_is_validated_before_it_reaches_the_stack_env():
    with pytest.raises(ValueError):
        gp.dsn_for("not-hex\nINJECTED=1", 3)
    with pytest.raises(ValueError):
        gp.dsn_for("a" * 32, 0)


class _Resp(io.BytesIO):
    def __init__(self, body: bytes, status: int = 200) -> None:
        super().__init__(body)
        self.status = status

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False


def test_openbao_kv_reads_and_writes_with_the_token_in_a_header_only():
    seen: list = []

    def opener(req, timeout):
        seen.append(req)
        if req.get_method() == "GET":
            return _Resp(json.dumps({"data": {"data": {"api_token": "x"}}}).encode())
        return _Resp(b"{}")

    vault = gp.OpenBao("http://openbao:8200", BAO_ROOT, opener=opener)
    assert vault.read() == {"api_token": "x"}
    vault.write({"api_token": "y"})
    get, post = seen
    assert get.full_url == "http://openbao:8200/v1/secret/data/onvizit/glitchtip"
    assert post.get_method() == "POST" and json.loads(post.data) == {"data": {"api_token": "y"}}
    for r in seen:
        assert r.get_header("X-vault-token") == BAO_ROOT
        assert BAO_ROOT not in r.full_url


def test_openbao_missing_secret_reads_as_none():
    import urllib.error

    def opener(req, timeout):
        raise urllib.error.HTTPError(req.full_url, 404, "not found", {}, None)

    assert gp.OpenBao("http://openbao:8200", BAO_ROOT, opener=opener).read() is None


def test_main_reads_the_openbao_token_from_stdin_and_prints_only_the_result(monkeypatch, capsys):
    store, vault = StoreDouble(), VaultDouble()
    tokens: list[str] = []

    def make_vault(addr, token):
        tokens.append(token)
        return vault

    monkeypatch.setattr(sys, "stdin", io.StringIO(BAO_ROOT + "\n"))
    assert gp.main(store_factory=lambda: store, vault_factory=make_vault) == 0
    out, err = capsys.readouterr()
    assert tokens == [BAO_ROOT]
    (line,) = [ln for ln in out.splitlines() if ln.startswith(gp.RESULT_PREFIX)]
    result = json.loads(line[len(gp.RESULT_PREFIX) :])
    assert result["env"]["GLITCHTIP_ORG"] == "onvizit"
    for secret in (BAO_ROOT, store.tokens[0]["value"]):
        assert secret not in out and secret not in err


def test_main_without_a_token_or_on_failure_says_so_without_secrets(monkeypatch, capsys):
    monkeypatch.setattr(sys, "stdin", io.StringIO(""))
    assert gp.main(store_factory=StoreDouble, vault_factory=lambda a, t: VaultDouble()) == 2

    class Broken(StoreDouble):
        def ensure_org(self, slug, user):
            raise RuntimeError(f"database said {BAO_ROOT}")

    monkeypatch.setattr(sys, "stdin", io.StringIO(BAO_ROOT + "\n"))
    assert gp.main(store_factory=Broken, vault_factory=lambda a, t: VaultDouble()) == 1
    out, err = capsys.readouterr()
    assert BAO_ROOT not in out + err and "RuntimeError" in err


# --- the deploy wrapper (infra/aws/glitchtip-provision.sh) ---------------------------------------------


def _stub_docker(tmp_path: Path, result: dict) -> Path:
    bin_dir = tmp_path / "bin"
    bin_dir.mkdir()
    stub = bin_dir / "docker"
    line = gp.RESULT_PREFIX + json.dumps(result)
    stub.write_text(
        "#!/usr/bin/env bash\n"
        f'echo "$*" >> "{tmp_path}/docker.calls"\n'
        'if [[ " $* " == *" run "* ]]; then\n'
        f'  cat > "{tmp_path}/docker.stdin"\n'
        '  echo "django noise"\n'
        f"  printf '%s\\n' '{line}'\n"
        "fi\n"
    )
    stub.chmod(stub.stat().st_mode | stat.S_IEXEC)
    return bin_dir


def _run_wrapper(tmp_path: Path, result: dict, env_text: str = "ONVIZIT_ENV=staging\n"):
    src = tmp_path / "src"
    src.mkdir()
    (src / ".env").write_text(env_text)
    keys = tmp_path / "init.txt"
    keys.write_text(f"Unseal Key 1: unseal-test\nInitial Root Token: {BAO_ROOT}\n")
    bin_dir = _stub_docker(tmp_path, result)
    env = {**os.environ, "PATH": f"{bin_dir}:{os.environ['PATH']}", "OPENBAO_KEYS_FILE": str(keys)}
    proc = subprocess.run(  # noqa: S603 - fixed script path
        ["bash", str(WRAPPER)],  # noqa: S607 - bash from PATH, like CI
        cwd=src,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    calls = (tmp_path / "docker.calls").read_text() if (tmp_path / "docker.calls").exists() else ""
    stdin = (tmp_path / "docker.stdin").read_text() if (tmp_path / "docker.stdin").exists() else ""
    return proc, (src / ".env").read_text(), calls, stdin


GOOD = {
    "env": {
        "GLITCHTIP_ORG": "onvizit",
        "GLITCHTIP_DSN_API": "http://" + "a" * 32 + "@glitchtip-web:8000/1",
        "GLITCHTIP_DSN_METRICS": "http://" + "b" * 32 + "@glitchtip-web:8000/2",
        "GLITCHTIP_DSN_INFERENCE": "http://" + "c" * 32 + "@glitchtip-web:8000/3",
        "GLITCHTIP_DSN_PATIENT_WEB": "http://" + "d" * 32 + "@glitchtip-web:8000/4",
        "GLITCHTIP_DSN_OPS_WEB": "http://" + "e" * 32 + "@glitchtip-web:8000/5",
    },
    "token_written": True,
    "created": 7,
}


def test_wrapper_writes_dsns_to_the_stack_env_and_passes_the_openbao_token_on_stdin(tmp_path):
    proc, env_text, calls, stdin = _run_wrapper(tmp_path, GOOD)
    assert proc.returncode == 0, proc.stderr
    assert stdin.strip() == BAO_ROOT  # on stdin, never in argv or the environment
    assert BAO_ROOT not in calls
    for k, v in GOOD["env"].items():
        assert f"{k}={v}\n" in env_text
    assert "ONVIZIT_ENV=staging" in env_text and "TOKEN" not in env_text
    assert stat.S_IMODE((tmp_path / "src/.env").stat().st_mode) == 0o600
    assert "run --rm --no-deps -T" in calls and "/provision/provision.py" in calls
    # the env changed and a new token was stored: the services pick both up
    assert "up -d --no-deps --wait" in calls and "restart metrics" in calls
    log = proc.stdout + proc.stderr
    assert BAO_ROOT not in log and "a" * 32 not in log and "django noise" not in log


def test_wrapper_does_nothing_more_when_nothing_changed(tmp_path):
    steady = {**GOOD, "token_written": False, "created": 0}
    env_text = "".join(f"{k}={v}\n" for k, v in GOOD["env"].items())
    proc, after, calls, _ = _run_wrapper(tmp_path, steady, env_text)
    assert proc.returncode == 0, proc.stderr
    assert after == env_text
    assert " up " not in f" {calls} " and "restart" not in calls


def test_wrapper_refuses_unexpected_keys_or_values(tmp_path):
    bad = {**GOOD, "env": {**GOOD["env"], "GLITCHTIP_API_TOKEN": "a" * 64}}
    proc, env_text, _, _ = _run_wrapper(tmp_path, bad)
    assert proc.returncode != 0 and "GLITCHTIP_API_TOKEN" not in env_text and "a" * 64 not in env_text
    bad = {**GOOD, "env": {**GOOD["env"], "GLITCHTIP_DSN_API": "http://x@evil.example/1\nX=1"}}
    (tmp_path / "2").mkdir()
    proc, env_text, _, _ = _run_wrapper(tmp_path / "2", bad)
    assert proc.returncode != 0 and "evil" not in env_text


def test_wrapper_and_userdata_are_valid_shell():
    for script in (WRAPPER, USERDATA):
        subprocess.run(["bash", "-n", str(script)], check=True)  # noqa: S603, S607
    if shutil.which("shellcheck"):
        subprocess.run(["shellcheck", "-S", "warning", str(WRAPPER), str(USERDATA)], check=True)  # noqa: S603, S607


def test_every_deploy_runs_the_provisioning_after_the_stack_is_up():
    text = USERDATA.read_text()
    body = text[text.index("bring_up() {") :]
    body = body[: body.index("\n}\n")]
    assert body.index("compose_up") < body.index("provision_glitchtip")
    assert "provision_glitchtip ||" in body  # error tracking never fails a deploy


def test_glitchtip_uses_valkey_through_the_setting_it_reads():
    """GlitchTip v5.1 reads REDIS_URL only (glitchtip/settings.py); a VALKEY_URL was silently ignored and its
    cache, worker and the provisioning failed against the default host ``redis``."""
    core = (ROOT / "infra/compose/core.yml").read_text()
    anchor = core[core.index("x-glitchtip-env:") : core.index("\nservices:")]
    assert "REDIS_URL: redis://valkey:6379/0" in anchor and "VALKEY_URL:" not in anchor
