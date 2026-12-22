"""A pod for the load test on the build machine (issue 15, docs/runbooks/load-test.md): the API in the on-prem
profile with the real engine and packs, exactly as ``tests/pod.py`` builds it, served by one uvicorn process
over TLS on loopback, with the stand-in appointment server and an inference double.

    cd services/api && ONVIZIT_TEST_PG=postgresql://... uv run python -m tests.load_pod \\
        --port 18443 --patients 10 --identities /tmp/ids.json [--model-slots 2 --model-ms 900]

then ``scripts/ops/load_test.py --booth-url https://127.0.0.1:18443 --identities /tmp/ids.json --force``.

``--model-slots`` and ``--model-ms`` make the double answer the model lanes (the note, the story, the ICD
council, the interpretation) like the on-site model server: at most that many calls at once, each taking
that long, the rest waiting. Synthetic identities only, made at run time; a fresh database each run.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import subprocess
import tempfile
import uuid
from collections import Counter
from pathlib import Path

import asyncpg
import httpx
import uvicorn
from onvizit_devtools.appointment import LOOKUP_PATH, AppointmentStub
from onvizit_devtools.identities import IdentityGenerator
from onvizit_protocols import PackRegistry, SessionEngine

from onvizit_api.app import create_app
from onvizit_api.appointments import STUB_FIELD_MAP, HttpAppointmentLookup
from onvizit_api.db import upgrade_head
from tests.conftest import ADMIN_DSN, IssuerDouble, make_settings
from tests.pod import PACKS, PodInference, case
from tests.stubs import network

#: Lanes the on-site model server answers (its slots are shared by all of them).
MODEL_LANES = ("/internal/note", "/internal/story", "/internal/icd", "/internal/interpret", "/internal/rank")


class SlottedInference(PodInference):
    """The pod's inference double behind the model server's slots: ``slots`` calls at once, ``ms`` each,
    a call that waits longer than ``queue_ms`` for a slot refused with ``queue_timeout`` as the inference
    service's pool refuses it (``model.queue_timeout_ms.interactive``; 0: no bound). Calls are counted
    per lane and outcome (``GET /load/model`` on the pod)."""

    def __init__(self, slots: int, ms: float, queue_ms: float = 0.0) -> None:
        super().__init__(texts="on")
        self._slots = asyncio.Semaphore(slots) if slots > 0 else None
        self._s = ms / 1000
        self._queue_s = queue_ms / 1000
        self.counts: Counter[str] = Counter()

    async def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if self._slots is None or not path.startswith(MODEL_LANES):
            return await super().handle(request)
        try:
            if self._queue_s:
                await asyncio.wait_for(self._slots.acquire(), self._queue_s)
            else:
                await self._slots.acquire()
        except TimeoutError:
            self.counts[f"{path} queue_timeout"] += 1
            return httpx.Response(503, json={"error": {"code": "queue_timeout", "retryable": True}})
        try:
            await asyncio.sleep(self._s)
            self.counts[f"{path} ok"] += 1
            return await super().handle(request)
        finally:
            self._slots.release()


def _cert(folder: Path) -> tuple[str, str]:
    key, crt = folder / "key.pem", folder / "crt.pem"
    argv = ["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes", "-days", "1"]
    argv += ["-subj", "/CN=127.0.0.1", "-keyout", str(key), "-out", str(crt)]
    subprocess.run(argv, check=True, capture_output=True)  # noqa: S603 - a dev tool on the build machine
    return str(key), str(crt)


async def _database() -> tuple[str, str]:
    name = f"onvizit_load_{uuid.uuid4().hex[:8]}"
    conn = await asyncpg.connect(ADMIN_DSN)
    try:
        await conn.execute(f"CREATE DATABASE {name}")
    finally:
        await conn.close()
    base = ADMIN_DSN.rsplit("/", 1)[0]
    raw = f"{base}/{name}"
    sa = raw.replace("postgresql://", "postgresql+asyncpg://", 1)
    await asyncio.to_thread(upgrade_head, sa)
    return sa, raw


async def main(args: argparse.Namespace) -> None:
    folder = Path(tempfile.mkdtemp(prefix="onvizit-load-"))
    db_url, _ = await _database()
    gen = IdentityGenerator(seed=args.seed)
    cases = [case(gen, "dahiliye", age=30 + i, sex="F" if i % 2 else "M") for i in range(args.patients)]
    args.identities.write_text(json.dumps({f"p{i}": {"tc": c.person.tc} for i, c in enumerate(cases)}))
    registry = PackRegistry.load(PACKS)
    issuer = IssuerDouble()
    double = SlottedInference(args.model_slots, args.model_ms, args.queue_ms)
    app = create_app(
        make_settings(
            db_url,
            folder,
            packs_dir=str(PACKS),
            decision_model=False,
            deployment="onprem",
            keycloak_admin_client_id="",
            appointments_adapter="http",
            appointments_url="http://127.0.0.1:8090/lookup",
            previsit_retry_interval_s=0.0,
            env="dev",
        ),
        engine=SessionEngine(registry),
        registry=registry,
        http_client=network(issuer, double),
        telemetry=False,
    )
    stub = AppointmentStub(cases=cases)
    wire = httpx.AsyncClient(transport=httpx.ASGITransport(app=stub.asgi))
    app.state.services.lookup.adapter = HttpAppointmentLookup(
        "http://stub.invalid" + LOOKUP_PATH, client=wire, field_map=STUB_FIELD_MAP
    )

    @app.get("/load/model")
    async def model_counts() -> dict[str, int]:
        return dict(double.counts)

    key, crt = _cert(folder)
    config = uvicorn.Config(
        app, host="127.0.0.1", port=args.port, ssl_keyfile=key, ssl_certfile=crt, log_level="warning",
        access_log=False, proxy_headers=False,
    )  # fmt: skip
    print(f"ready https://127.0.0.1:{args.port} ({args.patients} patients)", flush=True)
    await uvicorn.Server(config).serve()


def cli(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="load_pod", description=__doc__)
    parser.add_argument("--port", type=int, default=18443)
    parser.add_argument("--patients", type=int, default=10)
    parser.add_argument("--identities", type=Path, required=True)
    parser.add_argument("--seed", type=int, default=1515)
    parser.add_argument("--model-slots", type=int, default=0, help="0: the model lanes answer at once")
    parser.add_argument("--model-ms", type=float, default=0.0)
    parser.add_argument("--queue-ms", type=float, default=0.0, help="the pool's interactive wait bound")
    asyncio.run(main(parser.parse_args(argv)))


if __name__ == "__main__":
    cli()
