#!/usr/bin/env python3
"""Manual Lambda Cloud operations for the Önvizit LLM node (the inference service's GPU controller
does all of this automatically; this CLI is for the lead/operator and for break-glass).

Uses only the standard library plus the user-data renderer from services/inference.
Auth: HTTP basic with $LAMBDA_API_KEY as the username. Base: $LAMBDA_BASE_URL or
https://cloud.lambdalabs.com. Nothing that costs money runs without --yes. The checkpoints come from
$ONVIZIT_GPU_CHECKPOINTS (``int4=<org>/<repo>@<revision>,fp8=…``) and the served name from
$ONVIZIT_LLM_MODEL (else a neutral name); there is no built-in model name.

    lambda_ctl.py types                       # prices and regions with capacity
    lambda_ctl.py list                        # our instances (name prefix onvizit-llm)
    lambda_ctl.py user-data --type gpu_1x_a10 # print rendered cloud-init (API key redacted)
    lambda_ctl.py launch --type gpu_1x_a10 --region us-east-1 --yes
    lambda_ctl.py terminate --all-ours --yes  # teardown: only instances named onvizit-llm*
"""

from __future__ import annotations

import argparse
import base64
import json
import os
import secrets
import sys
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parents[1] / "services" / "inference" / "src"))

from onvizit_inference.gpu.profiles import (  # noqa: E402
    LOGICAL_MODEL,
    PROFILES,
    CheckpointNotConfiguredError,
    parse_checkpoint_map,
    render_user_data,
)

PREFIX = os.environ.get("ONVIZIT_GPU_NAME_PREFIX", "onvizit-llm")
FS_NAME = os.environ.get("ONVIZIT_GPU_FILESYSTEM_NAME", "onvizit-models")
RULESET = os.environ.get("ONVIZIT_GPU_FIREWALL_RULESET_NAME", "onvizit-llm-https")
SSH_KEY = os.environ.get("ONVIZIT_GPU_SSH_KEY_NAME", "onvizit-llm")
TEMPLATE = HERE / "cloud-init.yaml.tmpl"
CHECKPOINTS = parse_checkpoint_map(os.environ.get("ONVIZIT_GPU_CHECKPOINTS", ""))
SERVED_MODEL = os.environ.get("ONVIZIT_LLM_MODEL", "") or LOGICAL_MODEL


def user_data(instance_type: str, api_key: str, filesystem: str) -> str:
    try:
        return render_user_data(
            TEMPLATE,
            instance_type=instance_type,
            api_key=api_key,
            filesystem=filesystem,
            checkpoints=CHECKPOINTS,
            served_model=SERVED_MODEL,
        )
    except CheckpointNotConfiguredError as exc:
        raise SystemExit(str(exc)) from exc


class Api:
    def __init__(self, key: str, base: str) -> None:
        self.base = base.rstrip("/") + "/api/v1"
        self.auth = "Basic " + base64.b64encode(f"{key}:".encode()).decode()

    def call(self, method: str, path: str, body: dict[str, Any] | None = None) -> Any:
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(  # noqa: S310 - fixed https base
            self.base + path,
            data=data,
            method=method,
            headers={
                "Authorization": self.auth,
                "Content-Type": "application/json",
                "Accept": "application/json",
                "User-Agent": "onvizit-lambda-ctl/1.0",
            },
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:  # noqa: S310
                return json.loads(resp.read() or b"{}").get("data")
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode(errors="replace")
            raise SystemExit(f"lambda api {exc.code}: {detail}") from exc


def ours(api: Api) -> list[dict[str, Any]]:
    return [i for i in api.call("GET", "/instances") or [] if str(i.get("name") or "").startswith(PREFIX)]


def ensure(api: Api, region: str, fs_name: str) -> str:
    if not any(k.get("name") == SSH_KEY for k in api.call("GET", "/ssh-keys") or []):
        api.call("POST", "/ssh-keys", {"name": SSH_KEY})  # generated pair; private key discarded
    if not any(f.get("name") == fs_name for f in api.call("GET", "/filesystems") or []):
        api.call("POST", "/filesystems", {"name": fs_name, "region": region})
    for rs in api.call("GET", "/firewall-rulesets") or []:
        if rs.get("name") == RULESET and (rs.get("region") or {}).get("name") == region:
            return str(rs["id"])
    created = api.call(
        "POST",
        "/firewall-rulesets",
        {
            "name": RULESET,
            "region": region,
            "rules": [
                {
                    "protocol": "tcp",
                    "port_range": [443, 443],
                    "source_network": "0.0.0.0/0",
                    "description": "onvizit vLLM over TLS (Caddy, tls-alpn-01)",
                }
            ],
        },
    )
    return str(created["id"])


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("types")
    sub.add_parser("list")
    ud = sub.add_parser("user-data")
    ud.add_argument("--type", default="gpu_1x_a10", choices=sorted(PROFILES))
    ud.add_argument("--fs", default=FS_NAME)
    la = sub.add_parser("launch")
    la.add_argument("--type", default="gpu_1x_a10", choices=sorted(PROFILES))
    la.add_argument("--region", default="us-east-1")
    la.add_argument("--fs", default="")
    la.add_argument("--yes", action="store_true")
    te = sub.add_parser("terminate")
    te.add_argument("--id", action="append", default=[])
    te.add_argument("--all-ours", action="store_true")
    te.add_argument("--yes", action="store_true")
    args = p.parse_args(argv)

    if args.cmd == "user-data":
        text = user_data(args.type, "R" * 32, args.fs)
        print(text.replace("R" * 32, "<generated-at-launch>"))
        return 0

    key = os.environ.get("LAMBDA_API_KEY", "")
    if not key:
        raise SystemExit("LAMBDA_API_KEY is not set")
    api = Api(key, os.environ.get("LAMBDA_BASE_URL", "https://cloud.lambdalabs.com"))

    if args.cmd == "types":
        for name, item in sorted((api.call("GET", "/instance-types") or {}).items()):
            if name in PROFILES:
                it = item["instance_type"]
                regions = [r["name"] for r in item.get("regions_with_capacity_available") or []]
                print(
                    f"{name:20s} ${it['price_cents_per_hour'] / 100:5.2f}/h  "
                    f"{it.get('gpu_description', '')}  {regions}"
                )
        return 0
    if args.cmd == "list":
        for i in ours(api):
            print(
                json.dumps(
                    {k: i.get(k) for k in ("id", "name", "status", "ip")}
                    | {
                        "type": (i.get("instance_type") or {}).get("name"),
                        "region": (i.get("region") or {}).get("name"),
                    }
                )
            )
        return 0
    if args.cmd == "launch":
        if ours(api):
            raise SystemExit("an onvizit-llm instance already exists; terminate it first (max one instance)")
        fs = args.fs or (FS_NAME if args.region == "us-east-1" else f"{FS_NAME}-{args.region}")
        if not args.yes:
            raise SystemExit(f"would launch {args.type} in {args.region} with filesystem {fs}; add --yes")
        api_key = os.environ.get("ONVIZIT_GPU_VLLM_API_KEY") or secrets.token_urlsafe(32)
        rendered = user_data(args.type, api_key, fs)  # fails closed before anything is created
        ruleset = ensure(api, args.region, fs)
        name = f"{PREFIX}-{datetime.now(UTC).strftime('%Y%m%d%H%M%S')}"
        data = api.call(
            "POST",
            "/instance-operations/launch",
            {
                "region_name": args.region,
                "instance_type_name": args.type,
                "ssh_key_names": [SSH_KEY],
                "file_system_names": [fs],
                "name": name,
                "tags": [{"key": "onvizit", "value": "llm"}],
                "firewall_rulesets": [{"id": ruleset}],
                "user_data": rendered,
            },
        )
        print(json.dumps({"instance_ids": data["instance_ids"], "name": name}))
        print("vLLM API key (store it in OpenBao, it is not shown again):", api_key, file=sys.stderr)
        return 0
    targets = ours(api) if args.all_ours else [i for i in ours(api) if i["id"] in set(args.id)]
    targets = [i for i in targets if i.get("status") not in {"terminated", "terminating"}]
    if not targets:
        print("nothing to terminate")
        return 0
    if not args.yes:
        raise SystemExit(f"would terminate {[i['name'] for i in targets]}; add --yes")
    api.call("POST", "/instance-operations/terminate", {"instance_ids": [i["id"] for i in targets]})
    print("terminating:", ", ".join(i["name"] for i in targets))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
