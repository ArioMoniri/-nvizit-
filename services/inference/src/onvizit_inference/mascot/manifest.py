"""The generated mascot video index (``assets/mascot/video_manifest.json``).

It lives outside signed content: it lists files, not wording. Its link to signed content is by hash: each
entry names the text hash and the ``audio_sha256`` of the approved clip it was rendered against, and
``check_index`` verifies both against the signed clip manifest (``content/clips/manifest.json``).

    {"schema": 1, "character": {"rev": "m1"},
     "format": {...},
     "posters": {"<expression>": asset}, "plates": {"<expression>": asset},
     "loops": {"<state>" or "<state>.<expression>": asset},
     "clips": {"<video_key>": entry}}

``asset`` is ``{object_key, bytes, sha256}``. A pod-local overlay index has the same shape and is looked
up first, so a video made later on the pod wins over the shipped one. The index holds hashes and
closed-set names only: no wording, nothing from a session.
"""

from __future__ import annotations

import json
import os
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from onvizit_protocols.expression import EXPRESSIONS
from onvizit_protocols.mascot_states import LOOP_STATES

from onvizit_inference.hashing import sha256_bytes
from onvizit_inference.mascot import keys

SCHEMA = 1
# Output of the dry-run generator: kept in an index for end-to-end tests, never served.
STUB_PROFILE = "dry-run"
DEFAULT_FORMAT = {
    "container": "mp4",
    "video": "h264",
    "audio": "none",
    "width": 720,
    "height": 960,
    "fps": 24,
}
_KEY_FIELDS = (
    "text_sha256",
    "language",
    "voice_fingerprint",
    "rate",
    "state",
    "expression",
    "character_rev",
)
_LOOPS = frozenset(s.value for s in LOOP_STATES)

Index = dict[str, Any]


def empty_index(character_rev: str) -> Index:
    return {
        "schema": SCHEMA,
        "character": {"rev": character_rev},
        "format": dict(DEFAULT_FORMAT),
        "posters": {},
        "plates": {},
        "loops": {},
        "clips": {},
    }


def load_index(path: Path, character_rev: str) -> Index:
    if not path.is_file():
        return empty_index(character_rev)
    return json.loads(path.read_text(encoding="utf-8"))


def save_index(path: Path, index: Index) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(index, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def make_entry(
    *,
    audio_sha256: str,
    video: bytes,
    duration_ms: int,
    generator_profile: str,
    qc_reasons: Sequence[str] = (),
    **fields: Any,
) -> tuple[str, dict[str, Any]]:
    """(video_key, index entry) for one rendered line."""
    key_fields = keys.key_fields(**fields)
    key = keys.sha256_json(key_fields)
    return key, {
        **key_fields,
        "audio_sha256": audio_sha256,
        "object_key": keys.line_object_key(key_fields["character_rev"], key),
        "bytes": len(video),
        "video_sha256": sha256_bytes(video),
        "duration_ms": duration_ms,
        "generator_profile": generator_profile,
        "qc": {"passed": not qc_reasons, "reasons": list(qc_reasons)},
    }


def _entry_key(entry: Mapping[str, Any]) -> str | None:
    try:
        return keys.video_key(**{f: entry[f] for f in _KEY_FIELDS})
    except (KeyError, ValueError, TypeError):
        return None


def lookup(indexes: Sequence[Index], *, allow_stub: bool = False, **fields: Any) -> dict[str, Any] | None:
    """The entry for these key fields in the first index that has a usable one (overlay first).

    A video rendered for another voice, rate, expression, state or character has another key, so it is
    never returned. An entry that failed QC, was made by the dry-run generator, or sits under a key that
    does not match its own fields is skipped."""
    key = keys.video_key(**fields)
    for index in indexes:
        entry = (index.get("clips") or {}).get(key)
        if not isinstance(entry, dict) or _entry_key(entry) != key:
            continue
        if not (entry.get("qc") or {}).get("passed"):
            continue
        if entry.get("generator_profile") == STUB_PROFILE and not allow_stub:
            continue
        return entry
    return None


def _asset_problems(name: str, asset: Any) -> list[str]:
    if not isinstance(asset, dict):
        return [f"{name}: not an object"]
    out = []
    if not isinstance(asset.get("object_key"), str) or not asset["object_key"].startswith(keys.PREFIX):
        out.append(f"{name}: bad object_key")
    if not isinstance(asset.get("bytes"), int) or asset["bytes"] <= 0:
        out.append(f"{name}: bad bytes")
    if not keys.SHA_RE.match(str(asset.get("sha256", ""))):
        out.append(f"{name}: bad sha256")
    return out


def validate_index(index: Index) -> list[str]:
    """Structural problems; empty when the index is well-formed."""
    if not isinstance(index, dict) or index.get("schema") != SCHEMA:
        return ["unsupported schema"]
    problems: list[str] = []
    rev = (index.get("character") or {}).get("rev", "")
    for group in ("posters", "plates"):
        for name, asset in (index.get(group) or {}).items():
            if name not in EXPRESSIONS:
                problems.append(f"{group}: unknown expression {name}")
            problems += _asset_problems(f"{group}.{name}", asset)
    for name, asset in (index.get("loops") or {}).items():
        state, _, expression = name.partition(".")
        if state not in _LOOPS or (expression and expression not in EXPRESSIONS):
            problems.append(f"loops: unknown loop {name}")
        problems += _asset_problems(f"loops.{name}", asset)
    for key, entry in (index.get("clips") or {}).items():
        short = key[:12]
        if not isinstance(entry, dict) or _entry_key(entry) != key:
            problems.append(f"{short}: key does not match the entry's fields")
            continue
        if entry["character_rev"] != rev:
            problems.append(f"{short}: character revision is not the index's")
        if entry.get("object_key") != keys.line_object_key(entry["character_rev"], key):
            problems.append(f"{short}: object_key is not derived from the key")
        if not isinstance(entry.get("bytes"), int) or entry["bytes"] <= 0:
            problems.append(f"{short}: bad bytes")
        for name in ("video_sha256", "audio_sha256"):
            if not keys.SHA_RE.match(str(entry.get(name, ""))):
                problems.append(f"{short}: bad {name}")
        if not isinstance(entry.get("duration_ms"), int) or entry["duration_ms"] <= 0:
            problems.append(f"{short}: bad duration_ms")
        if not entry.get("generator_profile") or not isinstance((entry.get("qc") or {}).get("passed"), bool):
            problems.append(f"{short}: no generator_profile or qc result")
        problems += [f"{short}: {p}" for p in _master_problems(entry.get("master"))]
    return problems


#: What a line video's master may be kept at (owner decision 110, ``media.video.quality``).
MASTER_FORMATS = ("720", "1080", "original")


def _master_problems(master: Any) -> list[str]:
    """A line video's ``master``: absent or null (made before masters existed) or
    ``{object_key, sha256, format, bytes}``; ``object_key`` and ``sha256`` are what the media pack reads."""
    if master is None:
        return []
    if not isinstance(master, dict):
        return ["master: not an object"]
    out = []
    if not isinstance(master.get("object_key"), str) or not master["object_key"].startswith(keys.PREFIX):
        out.append("master: bad object_key")
    if not keys.SHA_RE.match(str(master.get("sha256", ""))):
        out.append("master: bad sha256")
    if master.get("format") not in MASTER_FORMATS:
        out.append("master: unknown format")
    if not isinstance(master.get("bytes"), int) or master["bytes"] <= 0:
        out.append("master: bad bytes")
    return out


def character_gaps(index: Index) -> list[str]:
    """What the character still lacks before lines can be played or rendered: a loop for every state
    but speaking, and a speaking plate and a poster for every expression."""
    loops = {name.partition(".")[0] for name in (index.get("loops") or {})}
    gaps = [f"no loop for state {s.value}" for s in LOOP_STATES if s.value not in loops]
    gaps += [
        f"no speaking plate for expression {e}" for e in EXPRESSIONS if e not in (index.get("plates") or {})
    ]
    gaps += [f"no poster for expression {e}" for e in EXPRESSIONS if e not in (index.get("posters") or {})]
    return gaps


def check_index(index: Index, audio_manifest: Mapping[str, Any], root: Path) -> list[str]:
    """The index against the files under ``root`` and the signed clip manifest. Empty when clean.

    Fails on: a malformed entry; a missing file; a file whose size or hash differs; an entry whose
    approved audio is gone, changed, or was rendered with another voice; a line video on disk that no
    entry names (an orphan). Messages carry hash prefixes only."""
    problems = validate_index(index)
    if problems:
        return problems
    known: set[Path] = set()
    for key, entry in index["clips"].items():
        short = entry["text_sha256"][:12]
        path = root / entry["object_key"]
        known.add(path)
        if not path.is_file():
            problems.append(f"{short}: missing file for {key[:12]}")
        else:
            data = path.read_bytes()
            if len(data) != entry["bytes"] or sha256_bytes(data) != entry["video_sha256"]:
                problems.append(f"{short}: file does not match its bytes and sha256 for {key[:12]}")
        audio = audio_manifest.get(entry["text_sha256"])
        if not isinstance(audio, dict):
            problems.append(f"{short}: no approved audio in the clip manifest")
        elif audio.get("audio_sha256") != entry["audio_sha256"]:
            problems.append(f"{short}: approved audio changed since the video was rendered")
        elif audio.get("settings_sha") != entry["voice_fingerprint"]:
            problems.append(f"{short}: approved audio was rendered with another voice")
        master = entry.get("master")
        if isinstance(master, dict) and master["object_key"] != entry["object_key"]:
            found = root / master["object_key"]
            if not found.is_file() or sha256_bytes(found.read_bytes()) != master["sha256"]:
                problems.append(f"{short}: master missing or does not match its sha256 for {key[:12]}")
    rev = index["character"]["rev"]
    lines_dir = root / keys.PREFIX / rev / "lines"
    if lines_dir.is_dir():
        for path in sorted(lines_dir.rglob("*")):
            if path.is_file() and path not in known:
                problems.append(f"orphan file: {path.relative_to(root).as_posix()}")
    return problems
