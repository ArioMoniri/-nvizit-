"""Batch voice and video rendering on the pod (on-site report after the forms import, kit gf29989b003).

- 178 jobs started at once flooded the local speech server (74 % 500): every render passes one gate per
  kind and provider, ``media.render.max_parallel`` at once (2) and ``media.render.pace_ms`` apart;
- a line answered with a server error is tried again after a wait; one that still fails stays listed
  (``GET /media/failed``) until it is rendered again;
- the "Ses/video eksik" count saw only the database: a line whose lip-sync video is in the installed media
  pack (``line_videos.json`` next to its clip manifest) is neither counted nor planned.
"""

from __future__ import annotations

import asyncio
import json
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any

import pytest

from onvizit_api import media
from onvizit_api.catalogue import Media, shipped_videos
from onvizit_api.media import ProviderGate, Rendered
from tests.test_catalogue import BASE, DEPT, first_question, make_pod, signed_in
from tests.test_catalogue_media import ON_PREM_ONLY, FakeBackend, ask_quote, backend, set_setting

pytestmark = pytest.mark.integration


# --- the gate ----------------------------------------------------------------------------------------------


async def test_the_gate_holds_the_limit_per_provider_and_paces_the_starts():
    now = [0.0]
    slept: list[float] = []

    async def sleep(s: float) -> None:
        slept.append(round(s, 3))
        now[0] += s
        await asyncio.sleep(0)

    gate = ProviderGate(clock=lambda: now[0], sleep=sleep)
    gate.limit, gate.pace_s = 2, 0.25
    running = {"n": 0, "peak": 0}

    async def one(key: tuple[str, str]) -> None:
        await gate.acquire(key)
        running["n"] += 1
        running["peak"] = max(running["peak"], running["n"])
        await asyncio.sleep(0.01)
        running["n"] -= 1
        await gate.release(key)

    await asyncio.gather(*(one(("voice", "on_prem")) for _ in range(6)), one(("video", "on_prem")))
    assert gate.peak[("voice", "on_prem")] == 2 and gate.peak[("video", "on_prem")] == 1
    # Six starts at one provider, each 0.25 s after the one before (the first at once).
    assert slept[:1] == [0.25] and sum(slept) == pytest.approx(5 * 0.25)


# --- the runner --------------------------------------------------------------------------------------------


@dataclass
class SlowBackend(FakeBackend):
    """Counts the renders in flight; ``flaky``: text → how many server errors it answers before audio."""

    flaky: dict[str, int] = field(default_factory=dict)
    in_flight: int = 0
    peak: int = 0

    async def render(self, kind: str, provider: str, **kw: Any) -> Rendered:
        self.in_flight += 1
        self.peak = max(self.peak, self.in_flight)
        try:
            await asyncio.sleep(0.02)
            left = self.flaky.get(kw["text"], 0)
            if left:
                self.flaky[kw["text"]] = left - 1
                self.calls.append((kind, provider, kw["text"], kw["language"]))
                return Rendered.failed("server_error")
            return await super().render(kind, provider, **kw)
        finally:
            self.in_flight -= 1


@pytest.fixture
async def paced(db_url, tmp_path, issuer, inference):
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    runner = app.state.services.media
    runner.backend = SlowBackend(status=ON_PREM_ONLY)
    runner.retry_delays_s = (0.0, 0.0)
    runner.gate.pace_s = 0.0
    yield app, clock
    await runner.wait()
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def test_many_jobs_at_once_render_at_most_the_limit_and_retry_server_errors(paced):
    app, clock = paced
    slow: SlowBackend = backend(app)
    operator, oh = await signed_in(app, clock, "operator-p", "platform_operator")
    async with aclosing(operator):
        await set_setting(operator, oh, "media.render.pace_ms", 0)
        quotes = []
        for _ in range(4):  # four jobs of the department's missing voices, started together
            q = await ask_quote(operator, oh, stale_only=True)
            assert q.status_code == 200, q.text
            quotes.append(q.json())
        first = quotes[0]
        assert first["item_count"] >= 3
        jobs = []
        for q in quotes:
            r = await operator.post(
                f"{BASE}/media/regenerate", json={"confirm_token": q["confirm_token"]}, headers=oh
            )
            assert r.status_code == 202
            jobs.append(r.json()["id"])
        await app.state.services.media.wait()
        assert slow.peak <= 2 and app.state.services.media.gate.limit == 2

        # One line answers 500 once (tried again, rendered), another every time (failed, listed).
        await set_setting(operator, oh, "media.render.max_parallel", 1)
        question = first_question(app)
        key = f"item:{question['item_id']}:text"
        slow.peak = 0
        slow.flaky = {question["text_tr"]: 1}
        q = (await ask_quote(operator, oh, keys=[key])).json()
        r = await operator.post(
            f"{BASE}/media/regenerate", json={"confirm_token": q["confirm_token"]}, headers=oh
        )
        await app.state.services.media.wait()
        job = (await operator.get(f"{BASE}/media/jobs/{r.json()['id']}")).json()
        assert job["status"] == "done" and job["items"][0]["attempts"] == 2
        slow.flaky = {question["text_tr"]: 99}
        q = (await ask_quote(operator, oh, keys=[key])).json()
        r = await operator.post(
            f"{BASE}/media/regenerate", json={"confirm_token": q["confirm_token"]}, headers=oh
        )
        await app.state.services.media.wait()
        job = (await operator.get(f"{BASE}/media/jobs/{r.json()['id']}")).json()
        item = job["items"][0]
        assert (job["status"], item["status"], item["reason"], item["attempts"]) == (
            "failed",
            "failed",
            "server_error",
            3,
        )
        assert slow.peak == 1
        failed = (await operator.get(f"{BASE}/media/failed")).json()
        group = next(g for g in failed["groups"] if g["kind"] == "voice" and g["department"] == DEPT)
        assert key in group["keys"] and group["reasons"]["server_error"] >= 1 and failed["total"] >= 1
        # Rendered again from the panel's list: no longer listed.
        slow.flaky = {}
        q = (await ask_quote(operator, oh, keys=group["keys"])).json()
        await operator.post(
            f"{BASE}/media/regenerate", json={"confirm_token": q["confirm_token"]}, headers=oh
        )
        await app.state.services.media.wait()
        after = (await operator.get(f"{BASE}/media/failed")).json()
        assert all(key not in g["keys"] for g in after["groups"])


# --- the installed media pack ------------------------------------------------------------------------------


def test_the_pack_video_index_is_read_next_to_its_clip_manifest(tmp_path):
    manifest = tmp_path / "clips-manifest.json"
    manifest.write_text("{}")
    assert shipped_videos(str(manifest)) == {}
    (tmp_path / "line_videos.json").write_text(
        json.dumps({"lines": {"a" * 64: {"video_sha256": "b" * 64}, "x": 1}})
    )
    shipped_videos.cache_clear()
    assert shipped_videos(str(manifest)) == {"a" * 64: {"video_sha256": "b" * 64}}
    assert Media({}, {}, {}, shipped_videos(str(manifest))).has_video("a" * 64)
    (tmp_path / "line_videos.json").write_text("not json")
    shipped_videos.cache_clear()
    assert shipped_videos(str(manifest)) == {}
    shipped_videos.cache_clear()


async def test_a_line_whose_video_is_in_the_installed_pack_is_not_missing(
    db_url, tmp_path, issuer, inference
):
    """A pack line video lip-synced to the clip the booth plays counts as made; one made from another take
    of the voice is "video yeniden gerekli"."""
    pack = tmp_path / "media"
    pack.mkdir()
    manifest = pack / "clips-manifest.json"
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference, clips_manifest=str(manifest))
    app.state.services.media.backend = FakeBackend(status=ON_PREM_ONLY)
    try:
        question = first_question(app)
        sha = question["clip_sha256"]
        manifest.write_text(
            json.dumps({sha: {"settings_sha": "aa11", "bytes": 900, "audio_sha256": "c" * 64}})
        )
        operator, oh = await signed_in(app, clock, "operator-v", "platform_operator")
        async with aclosing(operator):
            before = (await operator.get(f"{BASE}/media/missing")).json()
            (pack / "line_videos.json").write_text(
                json.dumps({"lines": {sha: {"video_sha256": "d" * 64, "audio_sha256": "c" * 64}}})
            )
            shipped_videos.cache_clear()
            after = (await operator.get(f"{BASE}/media/missing")).json()
            assert after["total"] == before["total"] - 1
            assert after["paid_connected"] == {"voice": False, "video": False}
            row = lambda body: next(r for r in body["departments"] if r["department"] == DEPT)  # noqa: E731
            assert row(after)["missing"] == row(before)["missing"] - 1
            quote = await ask_quote(
                operator, oh, kind="video", keys=[f"item:{question['item_id']}:text"], stale_only=True
            )
            assert quote.status_code in (409, 422)  # nothing to make for it (or no video provider)
            (pack / "line_videos.json").write_text(
                json.dumps({"lines": {sha: {"video_sha256": "d" * 64, "audio_sha256": "e" * 64}}})
            )
            shipped_videos.cache_clear()
            redo = (await operator.get(f"{BASE}/media/missing")).json()
            assert redo["total"] == before["total"] and redo["video_redo"] == before["video_redo"] + 1
    finally:
        shipped_videos.cache_clear()
        await app.state.services.media.wait()
        await app.state.services.db_engine.dispose()
        await net.aclose()


def test_media_failed_reasons_include_server_errors():
    assert "server_error" in media.FAILURES and media.Rendered.failed("server_error").reason == "server_error"
