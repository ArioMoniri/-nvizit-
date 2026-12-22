"""scripts/media/render-clip-requests.py: a clip request of the admin panel rendered into a media delta on a
connected machine. A dry run and a quote come first; nothing is sent to a provider without --confirm and caps
that cover the quote. Providers here are fakes: no network, no key, no spend."""

from __future__ import annotations

import asyncio
import base64
import hashlib
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any

import pytest

REPO = Path(__file__).resolve().parents[2]
SPEC = importlib.util.spec_from_file_location(
    "render_clip_requests", REPO / "scripts" / "media" / "render-clip-requests.py"
)
assert SPEC and SPEC.loader
kit = importlib.util.module_from_spec(SPEC)
sys.modules[SPEC.name] = kit  # the dataclasses of the script look their module up
SPEC.loader.exec_module(kit)

MP3 = b"ID3" + b"\x00" * 4000
MP4 = b"\x00\x00\x00\x18ftypmp42" + b"\x00" * 100


def request(tmp_path: Path, **over: Any) -> Path:
    body = {
        "format": "onvizit.clip-request",
        "version": 1,
        "request_id": "0193d2c4-7a10-7c3e-9b1a-5f2e8c4d6a0d",
        "created_at": "2026-12-22T10:00:00Z",
        "voice": {
            "speaker": "viva",
            "provider": "elevenlabs",
            "voice_id": "v1",
            "model_id": "m1",
            "voice_settings": {"stability": 0.5},
            "settings_sha": "008b12e1c85864c4",
            "output_format": "mp3_44100_128",
        },
        "video": {
            "provider": "higgsfield",
            "model": "sync_so",
            "sync_mode": "bounce",
            "tail_ms": 300,
            "strip_audio": True,
        },
        "lines": [
            {
                "line_id": "a" * 64,
                "department": "kardiyoloji",
                "language": "tr",
                "key": "item:smoking:text",
                "text": "Sigara kullanıyor musunuz?",
                "spoken": "Sigara kullanıyor musunuz?",
                "expression": "neutral",
                "video": True,
            },
            {
                "line_id": "b" * 64,
                "department": "kardiyoloji",
                "language": "tr",
                "key": "item:smoking:option:yes",
                "text": "Evet",
                "spoken": "Evet",
                "expression": "neutral",
                "video": False,
            },
        ],
        **over,
    }
    path = tmp_path / "klip-talebi.json"
    path.write_text(json.dumps(body, ensure_ascii=False), encoding="utf-8")
    return path


class Fakes:
    def __init__(self) -> None:
        self.voice_calls: list[tuple[str, dict[str, Any]]] = []
        self.video_calls: list[str] = []

    async def voice(self, spoken: str, voice: dict[str, Any]) -> bytes:
        self.voice_calls.append((spoken, voice))
        return MP3

    async def video(self, clip: bytes, expression: str) -> tuple[bytes, int]:
        self.video_calls.append(expression)
        return MP4, 550


def test_the_quote_counts_characters_lines_and_credits(tmp_path):
    body = kit.load_request(request(tmp_path))
    q = kit.quote(body, video=True)
    assert (q.lines, q.characters, q.video_lines, q.credits) == (2, 30, 1, 18.48)
    assert kit.quote(body, video=False).credits == 0


def test_a_dry_run_spends_nothing_and_writes_nothing(tmp_path, capsys):
    fakes = Fakes()
    path = request(tmp_path)
    assert kit.main([str(path)], voice=fakes.voice, video=fakes.video) == 0
    out = capsys.readouterr().out
    assert "30 ElevenLabs character(s)" in out and "18.48 Higgsfield credits" in out and "Dry run" in out
    assert fakes.voice_calls == [] and fakes.video_calls == []
    assert [p.name for p in tmp_path.iterdir()] == ["klip-talebi.json"]


def test_confirm_needs_caps_that_cover_the_quote_and_the_keys(tmp_path, capsys):
    fakes = Fakes()
    path = request(tmp_path)
    assert kit.main([str(path), "--confirm"], voice=fakes.voice, video=fakes.video) == 2
    assert "--max-chars 30" in capsys.readouterr().err
    assert kit.main([str(path), "--confirm", "--max-chars", "30"], voice=fakes.voice, video=fakes.video) == 2
    assert "--max-credits 18.48" in capsys.readouterr().err
    assert kit.main([str(path), "--confirm", "--max-chars", "30", "--max-credits", "20"], env={}) == 2
    assert "ELEVENLABS_API_KEY" in capsys.readouterr().err
    assert fakes.voice_calls == []


def test_confirm_renders_a_delta_whose_hashes_the_panel_checks(tmp_path):
    fakes = Fakes()
    path = request(tmp_path)
    out = tmp_path / "delta.json"
    args = [str(path), "--confirm", "--max-chars", "30", "--max-credits", "20", "--out", str(out)]
    assert kit.main(args, voice=fakes.voice, video=fakes.video) == 0
    # Exactly as the shipped clips: the spoken form, the request's voice, model, settings and format.
    assert [s for s, _ in fakes.voice_calls] == ["Sigara kullanıyor musunuz?", "Evet"]
    assert fakes.voice_calls[0][1]["voice_id"] == "v1" and fakes.video_calls == ["neutral"]
    delta = json.loads(out.read_text(encoding="utf-8"))
    assert delta["format"] == "onvizit.media-delta" and delta["request_id"].startswith("0193d2c4")
    assert delta["request_sha256"] == hashlib.sha256(kit.canonical(json.loads(path.read_text()))).hexdigest()
    assert [(i["line_id"][0], i["kind"]) for i in delta["items"]] == [
        ("a", "voice"),
        ("a", "video"),
        ("b", "voice"),
    ]
    for i in delta["items"]:
        data = base64.b64decode(i["data_b64"])
        assert hashlib.sha256(data).hexdigest() == i["sha256"] and len(data) == i["bytes"]
    assert delta["items"][0]["fingerprint"] == "008b12e1c85864c4" and delta["items"][1]["duration_ms"] == 550


def test_voice_only_and_a_failed_line_is_left_out(tmp_path):
    async def flaky(spoken: str, voice: dict[str, Any]) -> bytes:
        return b"<html>quota</html>" if spoken == "Evet" else MP3

    delta = asyncio.run(kit.render(kit.load_request(request(tmp_path)), flaky, None, log=lambda _: None))
    assert [(i["line_id"][0], i["kind"]) for i in delta["items"]] == [("a", "voice")]


@pytest.mark.parametrize(
    "over", [{"format": "other"}, {"version": 2}, {"lines": []}, {"lines": [{"line_id": 1}]}]
)
def test_anything_but_a_clip_request_is_refused(tmp_path, over, capsys):
    assert kit.main([str(request(tmp_path, **over))]) == 2
    assert "error:" in capsys.readouterr().err
