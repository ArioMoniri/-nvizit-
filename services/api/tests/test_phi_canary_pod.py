"""The PHI canary on the pod's flow (safety property N9): a whole visit started from a lookup, with the
canary as the patient's identity number, name and words, a red answer, the story decision, ICD
suggestions and a failed write that is retried. Afterwards the three values exist only where the
contract allows them: the pre-visit row, its revisions and the lookup ticket.

The new columns and keys of the write path are covered by the default rule of the scan: every column of
every table is read, and a place that is not in ``ALLOWED_COLUMNS`` is a finding."""

from __future__ import annotations

import dataclasses
import json
from pathlib import Path
from typing import Any

import asyncpg
import httpx
import pytest
from onvizit_devtools.identities import IdentityGenerator

from onvizit_api import previsit_output
from tests.phi_canary import (
    ALLOWED_COLUMNS,
    SCRUB_LIST_FIELDS,
    Canary,
    CanaryScan,
    capture_error_reports,
    capture_logs,
    capture_spans,
    make_canary,
)
from tests.pod import PodInference, case

pytestmark = pytest.mark.integration

RED_ITEM = "blood_vomit_stool"


@pytest.fixture
def canary() -> Canary:
    return make_canary()


async def test_a_visit_on_the_pod_leaves_the_canary_only_in_the_row_and_the_ticket(
    canary: Canary,
    pod_factory: Any,
    raw_dsn: str,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capfd: pytest.CaptureFixture[str],
) -> None:
    made = case(IdentityGenerator(seed=canary.seed), "dahiliye", age=54, sex="F")
    person = dataclasses.replace(
        made.person, tc=canary.tc, first_name=canary.first_name, last_name=canary.last_name
    )
    one = dataclasses.replace(made, person=person)
    scan = CanaryScan(canary)
    urls: list[str] = []
    outbound: list[str] = []

    async def record(request: httpx.Request) -> None:
        urls.append(request.url.raw_path.decode("ascii", "replace"))

    async def record_outbound(request: httpx.Request) -> None:
        outbound.append(str(request.url))

    with capture_logs() as records, capture_spans() as spans, capture_error_reports() as reports:
        pod = pod_factory(one, inference=PodInference(texts="lane"))
        pod.services.http.event_hooks["request"].append(record_outbound)
        pod.client.event_hooks["request"].append(record)
        await pod.enable_icd()

        # The first write fails with a message that carries all three values; the retry writes the row.
        real = previsit_output.write_output
        failures: list[int] = []

        async def failing(*args: Any, **kwargs: Any) -> Any:
            if not failures:
                failures.append(1)
                raise RuntimeError(f"row of {canary.tc} {canary.last_name}: {canary.phrase}")
            return await real(*args, **kwargs)

        monkeypatch.setattr(previsit_output, "write_output", failing)
        sid, state = await pod.begin(canary.tc)
        state = await pod.narrate(sid, canary.phrase)
        answers = {RED_ITEM: "yes", "chief_complaint": canary.phrase}
        state = await pod.drive(sid, state, answers)
        # Booth latency: the note and the story are made in the background, then the row is written.
        await pod.settle()
        assert state["screen"] == "story" and failures
        assert canary.kinds_in(json.dumps(state, ensure_ascii=False)) <= {"phrase"}
        assert await pod.services.previsit.retry_pending() == 1
        story = (await pod.story(sid)).json()
        # A fact corrected with the patient's words, then the new story approved.
        r = await pod.client.put(
            f"/api/v1/sessions/{sid}/answers/chief_complaint",
            json={"value": f"{canary.phrase} Numaram {canary.tc}.", "mode": "typed", "client_ts": "fix"},
        )
        assert r.status_code == 200, r.status_code
        await pod.settle()  # the corrected story is made in the background (booth latency)
        story = (await pod.story(sid)).json()
        assert canary.kinds_in(story["text"]) <= {"phrase"}, "an identity number said aloud is masked"
        r = await pod.decide(sid, story["story_sha256"])
        assert r.status_code == 200, r.status_code
        await pod.settle()
        assert (await pod.client.get(f"/api/v1/sessions/{sid}/done")).status_code == 200
        health = (await pod.client.get("/healthz/profile")).text
        assert canary.kinds_in(health) == set()
        scan.metrics((await pod.client.get("/metrics")).text)

        conn = await asyncpg.connect(raw_dsn)
        try:
            await scan.database(conn)
            row = await conn.fetchrow("SELECT * FROM previsit_record WHERE tc = $1", canary.tc)
        finally:
            await conn.close()

    out = capfd.readouterr()
    scan.process_output(out.out, out.err)
    scan.logs(records)
    scan.spans(spans)
    scan.error_reports(reports)
    scan.urls(urls + outbound)
    scan.file_names(tmp_path)
    scan.model_requests(pod.inference.calls, scrub_list=SCRUB_LIST_FIELDS)

    # The visit did what it was meant to: a red, approved, written row with suggestions.
    assert row is not None and row["status"] == "filled" and row["red"] is True
    assert row["patient_story_approved_at"] is not None and row["revision"] >= 3
    content = json.loads(row["content_json"])
    assert content["_onvizit"]["icd_suggestions"]["status"] == "ok"
    # The identity number is in its two homes and nowhere in what was written beside it.
    assert {("previsit_record", "tc", "tc"), ("lookup_ticket", "tc", "tc")} <= scan.allowed_hits
    for column in ("identifiers", "content_json", "html", "patient_story"):
        assert "tc" not in canary.kinds_in(str(row[column])), column
    # The hover card carries no identity (owner decision 118): what the appointment service passes is in
    # the EHR already, so the name is in the row's identifiers and JSON, never in its page.
    assert ("previsit_record", "html", "name") not in scan.allowed_hits
    assert "name" not in canary.kinds_in(str(row["html"]))
    assert ("previsit_record", "content_json", "phrase") in scan.allowed_hits
    assert ("previsit_record", "patient_story", "phrase") in scan.allowed_hits
    assert set(ALLOWED_COLUMNS) >= {(t, c) for t, c, _ in scan.allowed_hits}
    # RB-50: the conversation trace keeps the patient's words, de-identified, never the name or the number.
    assert ("conversation_trace_event", "data", "phrase") in scan.allowed_hits
    # The inference lanes were sent the patient's words and never the identity number, in any field.
    calls = pod.inference.calls
    assert {"/internal/note", "/internal/story", "/internal/icd"} <= {path for path, _ in calls}
    assert any("phrase" in canary.kinds_in(json.dumps(body, ensure_ascii=False)) for _, body in calls)
    assert all("tc" not in canary.kinds_in(json.dumps(body, ensure_ascii=False)) for _, body in calls)
    assert any(r.name.startswith("onvizit") for r in records), "service log lines were captured"
    assert len(urls) > 15
    scan.assert_clean()
