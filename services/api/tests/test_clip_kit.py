"""Clip kits: a wording changed in the panel is spoken live at once and marked "Klip güncel değil"; its clip
request is exported (no patient data), rendered on a connected machine by
scripts/media/render-clip-requests.py
and imported back as a media delta whose every hash is checked. Providers are fakes; nothing is spent."""

from __future__ import annotations

import asyncio
import base64
import importlib.util
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from contextlib import aclosing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from onvizit_api.media import Rendered
from tests.test_catalogue import BASE, DEPT, approved_overlay, code_of, make_pod, signed_in
from tests.test_catalogue_media import FakeBackend
from tests.test_local_auth import _rows

pytestmark = pytest.mark.integration
REPO = Path(__file__).resolve().parents[3]
SPEC = importlib.util.spec_from_file_location(
    "render_clip_requests", REPO / "scripts/media/render-clip-requests.py"
)
assert SPEC and SPEC.loader
render_kit = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = render_kit
SPEC.loader.exec_module(render_kit)

KEY = "item:smoking:text"
NEW_TEXT = "Sigara ya da tütün kullanıyor musunuz?"
MP3 = b"ID3" + b"\x00" * 4000
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100


@dataclass
class KitBackend(FakeBackend):
    stored: list[dict[str, Any]] = field(default_factory=list)

    async def store(self, kind: str, clip_sha256: str, **fields: Any) -> Rendered:
        self.stored.append({"kind": kind, "clip_sha256": clip_sha256, **fields})
        data = base64.b64decode(fields["data_b64"])
        self.files[(kind, clip_sha256)] = (data, "audio/mpeg" if kind == "voice" else "video/mp4")
        return Rendered(
            True, None, fields.get("fingerprint") or "v" * 16, len(data), 1000, "standard", None, None
        )


@pytest.fixture
async def pod(db_url, tmp_path, issuer, inference):
    app, clock, net = make_pod(db_url, tmp_path, issuer, inference)
    app.state.services.media.backend = KitBackend()
    yield app, clock
    await app.state.services.media.wait()
    await app.state.services.db_engine.dispose()
    await net.aclose()


async def fake_voice(spoken: str, voice: dict[str, Any]) -> bytes:
    return MP3


async def fake_video(clip: bytes, expression: str) -> tuple[bytes, int]:
    return MP4, 1300


def line_of(tree: dict[str, Any], key: str) -> dict[str, Any]:
    return next(x for i in tree["items"] for x in i["lines"] if x["key"] == key)


async def test_a_changed_line_goes_out_as_a_clip_request_and_comes_back_current(pod, raw_dsn, tmp_path):
    app, clock = pod
    approval = await approved_overlay(app, clock, KEY, NEW_TEXT)
    clip = approval["clip_sha256"]
    catalogue = app.state.services.catalogue
    assert not catalogue.clip_offered(clip, shipped=True)  # spoken live at once: nothing breaks
    author, ah = await signed_in(app, clock, "yazar-k", "content_author")
    auditor, xh = await signed_in(app, clock, "denetci-k", "auditor")
    async with aclosing(author), aclosing(auditor):
        listed = (await author.get(f"{BASE}/clips")).json()
        assert listed["count"] == 1 and listed["outdated"][0]["key"] == KEY
        assert code_of(await auditor.post(f"{BASE}/clips/request", json={}, headers=xh)) == (403, "forbidden")
        r = await author.post(f"{BASE}/clips/request", json={}, headers=ah)
        assert r.status_code == 200 and "attachment" in r.headers["content-disposition"]
        request = r.json()
        assert request["format"] == "onvizit.clip-request" and request["video"]["model"] == "sync_so"
        (line,) = request["lines"]
        assert line["line_id"] == clip and line["text"] == NEW_TEXT and line["key"] == KEY
        assert set(line) == {
            "line_id",
            "department",
            "language",
            "key",
            "text",
            "spoken",
            "expression",
            "video",
        }

        # On the connected machine: dry run first, then render with --confirm (fake providers).
        path = tmp_path / "klip-talebi.json"
        path.write_bytes(r.content)
        assert render_kit.main([str(path)], voice=fake_voice, video=fake_video) == 0
        out = tmp_path / "delta.json"
        args = [str(path), "--confirm", "--max-chars", "100", "--max-credits", "50", "--out", str(out)]
        ran = render_kit.main(args, voice=fake_voice, video=fake_video, run=lambda c: _run(c))
        assert ran == 0
        delta = json.loads(out.read_text(encoding="utf-8"))

        # A tampered file and a line nobody asked for are refused; the rest is stored.
        bad = json.loads(json.dumps(delta))
        bad["items"][0]["sha256"] = "0" * 64
        bad["items"].append({**delta["items"][0], "line_id": "e" * 64})
        result = (await author.post(f"{BASE}/clips/delta", json=bad, headers=ah)).json()
        reasons = sorted(x["reason"] or "" for x in result["results"])
        assert "hash_mismatch" in reasons and "not_requested" in reasons
        result = (await author.post(f"{BASE}/clips/delta", json=delta, headers=ah)).json()
        assert result["refused"] == 0 and result["accepted"] == len(delta["items"])
        assert {s["kind"] for s in app.state.services.media.backend.stored} >= {"voice"}
        assert catalogue.clip_offered(clip, shipped=True)  # the booth now plays Viva's clip
        tree = (await author.get(f"{BASE}/departments/{DEPT}/tree")).json()
        assert line_of(tree, KEY)["clip"]["state"] == "current"
        alerts = (await author.get(f"{BASE}/alerts")).json()
        assert alerts["counts"]["outdated_clips"] == 0 and alerts["last_kit"]["lines"] == 1
        assert alerts["counts"]["signed_since_kit"] == 0
        not_ours = {**delta, "request_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d"}
        assert code_of(await author.post(f"{BASE}/clips/delta", json=not_ours, headers=ah)) == (
            422,
            "unknown_request",
        )
        assert code_of(await author.post(f"{BASE}/clips/delta", json={"x": 1}, headers=ah)) == (
            422,
            "invalid_delta",
        )
        assert code_of(await author.post(f"{BASE}/clips/request", json={}, headers=ah)) == (
            409,
            "nothing_outdated",
        )
    rows = await _rows(raw_dsn, "SELECT direction, lines, details FROM clip_kit ORDER BY created_at")
    assert [r["direction"] for r in rows] == ["export", "import", "import"]
    assert NEW_TEXT not in json.dumps([dict(r) for r in rows], default=str, ensure_ascii=False)
    audit = await _rows(
        raw_dsn, "SELECT action FROM audit_log WHERE action LIKE 'question_admin.%' ORDER BY id"
    )
    assert [a["action"] for a in audit] == [
        "question_admin.clip_request_exported",
        "question_admin.media_delta_imported",
        "question_admin.media_delta_imported",
    ]


async def test_a_clip_for_wording_changed_again_since_the_request_is_refused(pod):
    app, clock = pod
    await approved_overlay(app, clock, KEY, NEW_TEXT)
    author, ah = await signed_in(app, clock, "yazar-l", "content_author")
    approver, ph = await signed_in(app, clock, "onayci-l", "clinical_approver")
    async with aclosing(author), aclosing(approver):
        request = (await author.post(f"{BASE}/clips/request", json={}, headers=ah)).json()
        delta = await render_kit.render(request, fake_voice, None, log=lambda _: None)
        body = {"department": DEPT, "language": "tr", "key": KEY}
        assert (await approver.post(f"{BASE}/rollback", json=body, headers=ph)).status_code == 200
        result = (await author.post(f"{BASE}/clips/delta", json=delta, headers=ah)).json()
        assert result["accepted"] == 0 and result["results"][0]["reason"] == "text_changed"


def _run(coro):
    """The script's own event loop, in a thread beside the test's running loop."""
    with ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()
