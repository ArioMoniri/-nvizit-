"""MEDLOG client: one record per lane call, written through services/api.

Records hold hashes and ids only (input_ref/output_ref are sha256 of the canonical input/output);
never prompt text, patient text or model output.
"""

from __future__ import annotations

import logging
from dataclasses import asdict, dataclass

import httpx

from onvizit_inference.metrics import Metrics

log = logging.getLogger(__name__)


@dataclass(frozen=True)
class MedlogRecord:
    run_id: str
    lane: str
    model_id: str
    model_version: str
    input_ref: str
    output_ref: str
    schema_valid: bool
    latency_ms: int
    outcome: str  # ok | invalid | rejected | partial | timeout | error | degraded | short_circuit
    session_id: str | None = None


class MedlogWriter:
    def __init__(self, client: httpx.AsyncClient, api_base_url: str, token: str, metrics: Metrics) -> None:
        self._client = client
        self._url = api_base_url.rstrip("/") + "/internal/medlog"
        self._headers = {"Authorization": f"Bearer {token}"} if token else {}
        self._metrics = metrics

    async def write(self, record: MedlogRecord) -> bool:
        try:
            resp = await self._client.post(self._url, json=asdict(record), headers=self._headers, timeout=3.0)
            resp.raise_for_status()
        except httpx.HTTPError as exc:
            self._metrics.medlog_failures.inc()
            log.warning(
                "medlog write failed", extra={"run_id": record.run_id, "error_type": type(exc).__name__}
            )
            return False
        return True
