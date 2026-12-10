#!/usr/bin/env python3
"""Container entrypoint shim: load secrets from OpenBao into the environment, then exec the service.

Keeps provider keys and the service's OpenBao token out of .env, compose files and `docker inspect`:
they exist only in the service process environment.

    OPENBAO_ADDR          http://openbao:8200
    OPENBAO_TOKEN_FILE    periodic token written by openbao-init (mounted read-only)
    OPENBAO_TOKEN_ENV     optional: env var that receives the token itself (e.g. ONVIZIT_OPENBAO_TOKEN)
    OPENBAO_KV_ENV        optional: comma list ENV=mount/path#field (kv v2), e.g.
                          ELEVENLABS_API_KEY=secret/onvizit/elevenlabs#api_key

    exec_with_secrets.py <command> [args...]

A missing kv secret leaves the variable unset (the service then runs with that lane disabled). Only
variable names are logged, never values.
"""

from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request


def _get(addr: str, token: str, path: str) -> dict | None:
    req = urllib.request.Request(f"{addr}/v1/{path}", headers={"X-Vault-Token": token})  # noqa: S310
    try:
        with urllib.request.urlopen(req, timeout=10) as resp:  # noqa: S310
            return json.loads(resp.read())
    except urllib.error.HTTPError as exc:
        if exc.code in (403, 404):
            return None
        raise


def main(argv: list[str]) -> None:
    if len(argv) < 2:
        sys.exit("exec_with_secrets: no command given")
    addr = os.environ.get("OPENBAO_ADDR", "http://openbao:8200").rstrip("/")
    token_file = os.environ.get("OPENBAO_TOKEN_FILE", "")
    token = ""
    if token_file:
        for _ in range(60):
            if os.path.exists(token_file) and os.path.getsize(token_file) > 0:
                break
            time.sleep(1)
        with open(token_file, encoding="ascii") as fh:
            token = fh.read().strip()
    if token and os.environ.get("OPENBAO_TOKEN_ENV"):
        os.environ[os.environ["OPENBAO_TOKEN_ENV"]] = token
    for item in filter(None, (s.strip() for s in os.environ.get("OPENBAO_KV_ENV", "").split(","))):
        env_name, ref = item.split("=", 1)
        path, field = ref.split("#", 1)
        mount, _, sub = path.partition("/")
        doc = _get(addr, token, f"{mount}/data/{sub}") if token else None
        value = ((doc or {}).get("data") or {}).get("data", {}).get(field)
        if value:
            os.environ[env_name] = str(value)
            print(f"exec_with_secrets: loaded {env_name}", file=sys.stderr)
        else:
            print(f"exec_with_secrets: {env_name} not provisioned", file=sys.stderr)
    for k in ("OPENBAO_TOKEN_FILE", "OPENBAO_KV_ENV", "OPENBAO_TOKEN_ENV"):
        os.environ.pop(k, None)
    # argv is the container's own fixed command line from the image/compose file, never request input.
    # nosemgrep: python.lang.security.audit.dangerous-os-exec-tainted-env-args.dangerous-os-exec-tainted-env-args
    os.execvp(argv[1], argv[1:])  # noqa: S606


if __name__ == "__main__":
    main(sys.argv)
