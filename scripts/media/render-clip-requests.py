#!/usr/bin/env python3
"""Render a clip request of the admin panel into a media delta, on a machine with internet.

The pod has no internet: a wording changed in the panel is spoken live there until Viva's clip for it is
made here. "Klip talebi dışa aktar" in the panel (Soru yönetimi › Klipler) writes the request: line ids
(clip keys), the signed or approved text and its spoken form, and the voice and lip-sync settings the
shipped clips were made with. No patient data is in it.

This script renders it exactly as the existing clips were made: ElevenLabs text to speech of the spoken
form with the request's voice, model, settings and output format (``mp3_44100_128``, the booth's copy), and
Higgsfield lip-sync (``sync_so``, ``bounce``) of the silent speaking plate of each line's expression with
that clip; the video's own sound is dropped and its last frame held 300 ms. It writes a media delta that
"Medya paketini içe aktar" in the panel checks (every line asked for, its wording unchanged, every hash)
and stores.

Spend is explicit. The plan and the quote (characters, lines, lip-sync credits) are always printed first.
Without ``--confirm`` nothing is sent to any provider (a dry run). With it, ``--max-chars`` and
``--max-credits`` must cover the quote.

    uv run python scripts/media/render-clip-requests.py klip-talebi-0193.json
    export ELEVENLABS_API_KEY=… HIGGSFIELD_API_KEY=<id>:<secret>
    uv run python scripts/media/render-clip-requests.py klip-talebi-0193.json --confirm \\
        --max-chars 2000 --max-credits 200 --plates assets/mascot/plates \\
        --video-model <model path from the provider console> --out delta.json

Keys come from the environment only and are never printed.
"""

from __future__ import annotations

import argparse
import asyncio
import base64
import hashlib
import json
import os
import sys
import tempfile
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

REQUEST_FORMAT = "onvizit.clip-request"
DELTA_FORMAT = "onvizit.media-delta"
VERSION = 1
#: Credits one lip-synced line costs on sync_so (measured on the approved lines, owner decision 93).
CREDITS_PER_LINE = 18.48
ELEVENLABS = "https://api.elevenlabs.io"


class KitError(Exception):
    """A request or an option that cannot be used; the message is safe to print."""


def canonical(body: Mapping[str, Any]) -> bytes:
    return json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


def load_request(path: Path) -> dict[str, Any]:
    try:
        body = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise KitError(f"{path.name}: not a readable JSON file") from exc
    if not isinstance(body, dict) or body.get("format") != REQUEST_FORMAT or body.get("version") != VERSION:
        raise KitError(f"{path.name}: not a clip request of the admin panel")
    lines = body.get("lines")
    if not isinstance(lines, list) or not lines:
        raise KitError(f"{path.name}: the request has no lines")
    for line in lines:
        if not isinstance(line, dict) or not all(
            isinstance(line.get(k), str) for k in ("line_id", "spoken", "key")
        ):
            raise KitError(f"{path.name}: a line is malformed")
    return body


@dataclass(frozen=True)
class Quote:
    lines: int
    characters: int
    video_lines: int
    credits: float

    def text(self) -> str:
        return (
            f"{self.lines} line(s), {self.characters} ElevenLabs character(s); "
            f"{self.video_lines} lip-sync video(s), about {self.credits:.2f} Higgsfield credits"
        )


def quote(request: Mapping[str, Any], *, video: bool) -> Quote:
    lines = request["lines"]
    videos = sum(bool(x.get("video")) for x in lines) if video else 0
    return Quote(
        len(lines), sum(len(x["spoken"]) for x in lines), videos, round(videos * CREDITS_PER_LINE, 2)
    )


class VoiceRenderer(Protocol):
    async def __call__(self, spoken: str, voice: Mapping[str, Any]) -> bytes: ...


class VideoRenderer(Protocol):
    async def __call__(self, clip: bytes, expression: str) -> tuple[bytes, int]: ...


def is_mp3(data: bytes) -> bool:
    return data[:3] == b"ID3" or data[:2] in (b"\xff\xfb", b"\xff\xf3", b"\xff\xf2")


def item(
    line_id: str, kind: str, data: bytes, *, fingerprint: str = "", duration_ms: int = 0
) -> dict[str, Any]:
    return {
        "line_id": line_id,
        "kind": kind,
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "duration_ms": duration_ms,
        "fingerprint": fingerprint,
        "data_b64": base64.b64encode(data).decode("ascii"),
    }


async def render(
    request: Mapping[str, Any],
    voice: VoiceRenderer,
    video: VideoRenderer | None,
    log: Callable[[str], None] = print,
) -> dict[str, Any]:
    """The media delta of ``request``: a clip per line and, where asked and ``video`` is given, its video.
    A line that fails is left out (and said); the panel then keeps it live."""
    settings = request["voice"]
    items: list[dict[str, Any]] = []
    for line in request["lines"]:
        try:
            clip = await voice(line["spoken"], settings)
        except Exception as exc:  # noqa: BLE001 - one failed line never stops the rest
            log(f"  {line['line_id'][:12]} voice failed: {type(exc).__name__}")
            continue
        if not is_mp3(clip):
            log(f"  {line['line_id'][:12]} voice failed: not an MP3")
            continue
        items.append(
            item(line["line_id"], "voice", clip, fingerprint=str(settings.get("settings_sha") or ""))
        )
        if video is not None and line.get("video"):
            try:
                mp4, ms = await video(clip, str(line.get("expression") or "neutral"))
            except Exception as exc:  # noqa: BLE001
                log(f"  {line['line_id'][:12]} video failed: {type(exc).__name__}")
                continue
            items.append(item(line["line_id"], "video", mp4, duration_ms=ms))
        log(f"  {line['line_id'][:12]} {line['key']}: done")
    return {
        "format": DELTA_FORMAT,
        "version": VERSION,
        "request_id": request["request_id"],
        "request_sha256": hashlib.sha256(canonical(request)).hexdigest(),
        "items": items,
    }


# --- the real providers ---------------------------------------------------------------------------------


def elevenlabs_voice(api_key: str, base_url: str = ELEVENLABS) -> VoiceRenderer:
    import httpx

    async def speak(spoken: str, voice: Mapping[str, Any]) -> bytes:
        voice_id = voice.get("voice_id")
        if not voice_id:
            raise KitError("the request names no voice; pass --voice-id")
        async with httpx.AsyncClient(timeout=120.0) as client:
            resp = await client.post(
                f"{base_url}/v1/text-to-speech/{voice_id}",
                params={"output_format": voice.get("output_format") or "mp3_44100_128"},
                headers={"xi-api-key": api_key, "Accept": "audio/mpeg"},
                json={
                    "text": spoken,
                    "model_id": voice.get("model_id"),
                    "voice_settings": voice.get("voice_settings") or {},
                },
            )
        if resp.status_code != 200:
            raise KitError(f"ElevenLabs answered {resp.status_code}")
        return resp.content

    return speak


def higgsfield_video(api_key: str, plates: Path, model: str, sync_mode: str) -> VideoRenderer:
    """Lip-sync through the repository's own Higgsfield adapter (``services/inference``), as the pod does."""
    import httpx
    from onvizit_inference.egress import EgressPolicy
    from onvizit_inference.mascot.generator import MascotJob, await_result
    from onvizit_inference.mascot.higgsfield import BASE_URL, HiggsfieldLipSync

    settings = {"media.video.cloud_model": model, "media.video.cloud_sync_mode": sync_mode}

    async def lip_sync(clip: bytes, expression: str) -> tuple[bytes, int]:
        plate = plates / f"plate.speaking.{expression}.mp4"
        if not plate.is_file():
            raise KitError(f"no plate for {expression}")
        async with httpx.AsyncClient(timeout=120.0) as client:
            generator = HiggsfieldLipSync(
                client, EgressPolicy([BASE_URL.split("//", 1)[1]]), api_key=api_key, settings=settings
            )
            with tempfile.TemporaryDirectory() as scratch:
                audio = Path(scratch) / "clip.mp3"
                audio.write_bytes(clip)
                job = MascotJob(
                    video_key=hashlib.sha256(clip).hexdigest(),
                    expression=expression,
                    state="speaking",
                    plate_path=plate,
                    audio_path=audio,
                    audio_sha256=hashlib.sha256(clip).hexdigest(),
                    audio_ms=max(1, round(len(clip) * 8 * 1000 / 128_000)),
                )
                result = await await_result(
                    generator, await generator.submit(job), max_polls=240, sleep_s=3.0
                )
        if result.status != "done" or result.video is None or result.duration_ms is None:
            raise KitError(f"lip-sync failed: {result.error_code}")
        return result.video, result.duration_ms

    return lip_sync


# --- command line ---------------------------------------------------------------------------------------


def main(
    argv: list[str] | None = None,
    *,
    voice: VoiceRenderer | None = None,
    video: VideoRenderer | None = None,
    env: Mapping[str, str] = os.environ,
    run: Callable[[Awaitable[dict[str, Any]]], dict[str, Any]] = asyncio.run,
) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("request", type=Path, help="the clip request exported from the admin panel")
    ap.add_argument("--out", type=Path, help="where to write the media delta (default: beside the request)")
    ap.add_argument("--confirm", action="store_true", help="render: without it nothing is spent (dry run)")
    ap.add_argument("--max-chars", type=int, default=0, help="ElevenLabs characters allowed (with --confirm)")
    ap.add_argument(
        "--max-credits", type=float, default=0.0, help="Higgsfield credits allowed (with --confirm)"
    )
    ap.add_argument(
        "--no-video", action="store_true", help="voice clips only (the booth shows the generic plate)"
    )
    ap.add_argument("--plates", type=Path, help="folder with plate.speaking.<expression>.mp4 (silent)")
    ap.add_argument("--video-model", default="", help="the lip-sync model path from the provider console")
    ap.add_argument("--voice-id", default="", help="the ElevenLabs voice when the request names none")
    args = ap.parse_args(argv)
    try:
        request = load_request(args.request)
        if args.voice_id:
            request = {**request, "voice": {**request["voice"], "voice_id": args.voice_id}}
        wanted = quote(request, video=not args.no_video)
        print(f"Clip request {str(request['request_id'])[:8]}: {wanted.text()}")
        for line in request["lines"]:
            where = f"{line['department']}/{line['language']} {line['key']}"
            print(f"  {line['line_id'][:12]} {where} ({len(line['spoken'])} chars)")
        if not args.confirm:
            print("Dry run: nothing was sent to any provider.")
            print("Add --confirm with --max-chars and --max-credits to render.")
            return 0
        if wanted.characters > args.max_chars:
            raise KitError(f"the quote needs --max-chars {wanted.characters} or more")
        if wanted.credits > args.max_credits:
            raise KitError(f"the quote needs --max-credits {wanted.credits:.2f} or more")
        if voice is None:
            key = env.get("ELEVENLABS_API_KEY", "")
            if not key:
                raise KitError("ELEVENLABS_API_KEY is not set")
            voice = elevenlabs_voice(key)
        if video is None and wanted.video_lines:
            key = env.get("HIGGSFIELD_API_KEY", "")
            if not key or not args.plates or not args.video_model:
                raise KitError(
                    "lip-sync needs HIGGSFIELD_API_KEY, --plates and --video-model (or --no-video)"
                )
            video = higgsfield_video(
                key, args.plates, args.video_model, str(request["video"].get("sync_mode") or "bounce")
            )
        delta = run(render(request, voice, video if wanted.video_lines else None))
    except KitError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    out = args.out or args.request.with_name(f"medya-paketi-{str(request['request_id'])[:8]}.json")
    out.write_bytes(canonical(delta))
    kinds = [i["kind"] for i in delta["items"]]
    print(f"Wrote {out.name}: {kinds.count('voice')} clip(s), {kinds.count('video')} video(s).")
    print("Import it in the panel: Soru yönetimi › Klipler › Medya paketini içe aktar.")
    return 0 if delta["items"] else 1


if __name__ == "__main__":
    sys.exit(main())
