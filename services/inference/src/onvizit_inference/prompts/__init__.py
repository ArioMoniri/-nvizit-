"""Versioned system prompts. Files are ``<lane>.v<N>.md``; the highest version wins unless pinned
with ``ONVIZIT_PROMPT_<LANE>=v<N>`` or a version made in the admin panel is active (:func:`set_active`,
pulled from services/api every 15 s). The sha256 of the text is recorded in MEDLOG model_version.

``video_<plate>.v<N>.md`` are the video provider's prompts for the mascot's plates: listed and versioned
in the admin panel like the lanes' prompts, read by no lane."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from functools import cache
from pathlib import Path

from onvizit_inference.hashing import sha256_text

PROMPT_DIR = Path(__file__).parent
_NAME = re.compile(r"^(?P<lane>[a-z_]+)\.v(?P<version>\d+)\.md$")


@dataclass(frozen=True)
class Prompt:
    lane: str
    version: int
    text: str

    @property
    def sha256(self) -> str:
        return sha256_text(self.text)

    @property
    def tag(self) -> str:
        return f"{self.lane}.v{self.version}:{self.sha256[:12]}"


def available(lane: str, directory: Path = PROMPT_DIR) -> dict[int, Path]:
    out: dict[int, Path] = {}
    for path in directory.glob(f"{lane}.v*.md"):
        m = _NAME.match(path.name)
        if m and m.group("lane") == lane:
            out[int(m.group("version"))] = path
    return out


#: Versions made in the admin panel and active now, by lane.
_active: dict[str, Prompt] = {}
VIDEO_PREFIX = "video_"


def set_active(versions: dict[str, tuple[int, str]]) -> None:
    """Replace the panel's active versions (lane -> (version, text)); a lane left out uses its file."""
    _active.clear()
    _active.update({lane: Prompt(lane, version, text.strip()) for lane, (version, text) in versions.items()})


def baselines(directory: Path = PROMPT_DIR) -> list[dict[str, object]]:
    """Every prompt this release ships, at the version :func:`load_prompt` reads without the panel."""
    lanes = sorted({m.group("lane") for p in directory.glob("*.md") if (m := _NAME.match(p.name))})
    out = []
    for lane in lanes:
        prompt = _load(lane, max(available(lane, directory)), directory)
        kind = "video" if lane.startswith(VIDEO_PREFIX) else "lane"
        out.append({"id": lane, "kind": kind, "version": prompt.version, "text": prompt.text})
    return out


@cache
def _load(lane: str, version: int, directory: Path) -> Prompt:
    path = available(lane, directory)[version]
    return Prompt(lane, version, path.read_text(encoding="utf-8").strip())


def load_prompt(lane: str, directory: Path = PROMPT_DIR) -> Prompt:
    versions = available(lane, directory)
    if not versions:
        raise FileNotFoundError(f"no prompt files for lane {lane}")
    pinned = os.environ.get(f"ONVIZIT_PROMPT_{lane.upper()}", "").strip().lstrip("v")
    if not pinned and directory == PROMPT_DIR and lane in _active:
        return _active[lane]
    version = int(pinned) if pinned.isdigit() and int(pinned) in versions else max(versions)
    return _load(lane, version, directory)


def next_version_path(lane: str, directory: Path = PROMPT_DIR) -> Path:
    versions = available(lane, directory)
    return directory / f"{lane}.v{max(versions, default=0) + 1}.md"
