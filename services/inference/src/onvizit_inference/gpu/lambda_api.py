"""Minimal Lambda Cloud REST client (API v1).

Only operations the GPU controller needs. The account is a shared workspace: this client refuses to
terminate any instance whose name does not start with the configured prefix, and it never touches
the account-global firewall rules (only our own per-region ruleset is created).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import httpx

from onvizit_inference.provider_keys import KeyRef, key_value

TAG = {"key": "onvizit", "value": "llm"}


class LambdaApiError(Exception):
    def __init__(self, status: int, code: str, message: str = "") -> None:
        super().__init__(f"lambda api {status} {code}")
        self.status = status
        self.code = code
        self.message = message

    @property
    def capacity(self) -> bool:
        return self.code.endswith("insufficient-capacity")

    @property
    def rate_limited(self) -> bool:
        return self.status == 429


@dataclass(frozen=True)
class Instance:
    id: str
    name: str
    status: str
    ip: str | None
    region: str
    instance_type: str
    price_cents_per_hour: int

    @classmethod
    def parse(cls, raw: dict[str, Any]) -> Instance:
        itype = raw.get("instance_type") or {}
        return cls(
            id=str(raw.get("id", "")),
            name=str(raw.get("name") or ""),
            status=str(raw.get("status", "")),
            ip=raw.get("ip") or None,
            region=str((raw.get("region") or {}).get("name", "")),
            instance_type=str(itype.get("name", "")),
            price_cents_per_hour=int(itype.get("price_cents_per_hour") or 0),
        )


@dataclass(frozen=True)
class Offer:
    instance_type: str
    price_cents_per_hour: int
    regions: tuple[str, ...]


class LambdaCloud:
    def __init__(self, client: httpx.AsyncClient, base_url: str, api_key: KeyRef, name_prefix: str) -> None:
        self._client = client
        self._base = base_url.rstrip("/") + "/api/v1"
        self._key = api_key  # re-read per request: a key rotated in the ops panel applies at once
        self.name_prefix = name_prefix

    async def _request(self, method: str, path: str, json: dict[str, Any] | None = None) -> Any:
        resp = await self._client.request(
            method, self._base + path, json=json, auth=httpx.BasicAuth(key_value(self._key), ""), timeout=20.0
        )
        if resp.status_code >= 400:
            code, message = "unknown", ""
            try:
                err = resp.json().get("error", {})
                code, message = str(err.get("code", code)), str(err.get("message", ""))
            except ValueError:
                message = ""
            raise LambdaApiError(resp.status_code, code, message)
        return resp.json().get("data")

    async def offers(self) -> dict[str, Offer]:
        data = await self._request("GET", "/instance-types") or {}
        out: dict[str, Offer] = {}
        for name, item in data.items():
            itype = item.get("instance_type") or {}
            regions = tuple(r.get("name", "") for r in item.get("regions_with_capacity_available") or [])
            out[name] = Offer(name, int(itype.get("price_cents_per_hour") or 0), regions)
        return out

    async def list_instances(self) -> list[Instance]:
        return [Instance.parse(raw) for raw in await self._request("GET", "/instances") or []]

    async def list_own_instances(self) -> list[Instance]:
        return [i for i in await self.list_instances() if i.name.startswith(self.name_prefix)]

    async def get_instance(self, instance_id: str) -> Instance | None:
        try:
            return Instance.parse(await self._request("GET", f"/instances/{instance_id}") or {})
        except LambdaApiError as exc:
            if exc.status == 404:
                return None
            raise

    async def launch(
        self,
        *,
        name: str,
        region: str,
        instance_type: str,
        ssh_key_name: str,
        user_data: str,
        file_system_names: list[str],
        firewall_ruleset_id: str | None,
        image_id: str | None = None,
    ) -> str:
        if not name.startswith(self.name_prefix) or len(name) > 64:
            raise ValueError("instance name must start with the onvizit prefix and be at most 64 chars")
        body: dict[str, Any] = {
            "region_name": region,
            "instance_type_name": instance_type,
            "ssh_key_names": [ssh_key_name],
            "file_system_names": file_system_names,
            "name": name,
            "user_data": user_data,
            "tags": [TAG],
        }
        if firewall_ruleset_id:
            body["firewall_rulesets"] = [{"id": firewall_ruleset_id}]
        if image_id:
            body["image"] = {"id": image_id}
        data = await self._request("POST", "/instance-operations/launch", json=body)
        ids = (data or {}).get("instance_ids") or []
        if not ids:
            raise LambdaApiError(500, "launch/no-instance-id")
        return str(ids[0])

    async def terminate(self, instance: Instance) -> None:
        if not instance.name.startswith(self.name_prefix):
            raise PermissionError("refusing to terminate an instance that is not ours")
        await self._request("POST", "/instance-operations/terminate", json={"instance_ids": [instance.id]})

    async def ensure_ssh_key(self, name: str) -> str:
        keys = await self._request("GET", "/ssh-keys") or []
        if any(k.get("name") == name for k in keys):
            return name
        # Lambda generates the pair; the private key in the response is discarded: nobody SSHes in.
        await self._request("POST", "/ssh-keys", json={"name": name})
        return name

    async def ensure_filesystem(self, name: str, region: str) -> str:
        filesystems = await self._request("GET", "/filesystems") or []
        for fs in filesystems:
            if fs.get("name") == name and (fs.get("region") or {}).get("name") == region:
                return name
        await self._request("POST", "/filesystems", json={"name": name, "region": region})
        return name

    async def ensure_firewall_ruleset(self, name: str, region: str, source_network: str) -> str:
        rulesets = await self._request("GET", "/firewall-rulesets") or []
        for rs in rulesets:
            if rs.get("name") == name and (rs.get("region") or {}).get("name") == region:
                return str(rs["id"])
        created = await self._request(
            "POST",
            "/firewall-rulesets",
            json={
                "name": name,
                "region": region,
                "rules": [
                    {
                        "protocol": "tcp",
                        "port_range": [443, 443],
                        "source_network": source_network,
                        "description": "onvizit vLLM over TLS (Caddy, tls-alpn-01)",
                    }
                ],
            },
        )
        return str(created["id"])
