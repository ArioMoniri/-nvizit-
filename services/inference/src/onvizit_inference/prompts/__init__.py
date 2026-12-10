"""Versioned system prompts. Files are ``<lane>.v<N>.md``; the highest version wins unless pinned
with ``ONVIZIT_PROMPT_<LANE>=v<N>``. The sha256 of the file is recorded in MEDLOG model_version."""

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


@cache
def _load(lane: str, version: int, directory: Path) -> Prompt:
    path = available(lane, directory)[version]
    return Prompt(lane, version, path.read_text(encoding="utf-8").strip())


def load_prompt(lane: str, directory: Path = PROMPT_DIR) -> Prompt:
    versions = available(lane, directory)
    if not versions:
        raise FileNotFoundError(f"no prompt files for lane {lane}")
    pinned = os.environ.get(f"ONVIZIT_PROMPT_{lane.upper()}", "").strip().lstrip("v")
    version = int(pinned) if pinned.isdigit() and int(pinned) in versions else max(versions)
    return _load(lane, version, directory)


def next_version_path(lane: str, directory: Path = PROMPT_DIR) -> Path:
    versions = available(lane, directory)
    return directory / f"{lane}.v{max(versions, default=0) + 1}.md"
