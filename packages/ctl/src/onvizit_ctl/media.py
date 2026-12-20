"""The pod's voice clips and lip-synced line videos, kept outside the releases.

Clips and videos are not in git, so a bundle built without them (the one CI builds) gets them from a
media pack: ``onvizit-media-<clip manifest sha>.tar``, made by ``scripts/bundle/media_pack.sh``::

    onvizit-media-<sha12>/MEDIA.json            {"schema": 1, "clip_manifest_sha256", "line_videos_sha256",
                                                 "clips": N, "videos": N}
    onvizit-media-<sha12>/clips-manifest.json   the signed clip manifest the clips were checked against
    onvizit-media-<sha12>/line_videos.json      the video index the videos were checked against (with videos)
    onvizit-media-<sha12>/clips/<sha>.mp3       every clip of that manifest
    onvizit-media-<sha12>/mascot/lines/...      <text sha>.mp4 and the booth's index.json (with videos)
    onvizit-media-<sha12>/SHA256SUMS            every other file

``onvizitctl media import FILE`` (``-``: standard input) checks every hash, then puts the pack in place as
``var/media`` in one rename. The pack is used only while its clip manifest is the one the current
release was built for (``clip_manifest_sha256`` in ``BUNDLE.json``); after an upgrade to a release with
another manifest the pod falls back to that release's own clips until the matching pack is imported.
Importing the same pack again changes nothing.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import IO, TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .config import Bootstrap

SCHEMA = 1
SUMS = "SHA256SUMS"
INFO = "MEDIA.json"
CLIP_MANIFEST = "clips-manifest.json"
LINE_VIDEOS = "line_videos.json"
_SHA = re.compile(r"^[0-9a-f]{64}$")
_SUM_LINE = re.compile(r"^([0-9a-f]{64})  (\S+)$")


class MediaError(Exception):
    """A pack or a media folder that cannot be used; the message is safe to print."""


@dataclass(frozen=True)
class Media:
    clips: int
    videos: int
    clip_manifest_sha256: str


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(1 << 20):
            digest.update(chunk)
    return digest.hexdigest()


def _json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise MediaError(f"{path.name} cannot be read ({type(exc).__name__})") from None


def release_manifest_sha(cfg: Bootstrap) -> str:
    """The clip manifest the current release was built for; empty for a release that does not say."""
    try:
        info = json.loads((cfg.prefix / "current" / "BUNDLE.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = info.get("clip_manifest_sha256", "") if isinstance(info, dict) else ""
    return value if isinstance(value, str) and _SHA.match(value) else ""


def check(folder: Path) -> Media:
    """Every hash of a pack (or of ``var/media``). Raises MediaError on the first kind of problem."""
    sums = folder / SUMS
    if not sums.is_file():
        raise MediaError(f"{SUMS} is missing")
    listed: dict[str, str] = {}
    for line in sums.read_text(encoding="utf-8").splitlines():
        match = _SUM_LINE.match(line)
        rel = match.group(2) if match else ""
        if not match or rel.startswith("/") or ".." in Path(rel).parts or rel == SUMS:
            raise MediaError(f"{SUMS} has a malformed line")
        listed[rel] = match.group(1)
    present = {p.relative_to(folder).as_posix() for p in folder.rglob("*") if not p.is_dir()} - {SUMS}
    if present != set(listed):
        extra, missing = sorted(present - set(listed)), sorted(set(listed) - present)
        raise MediaError(f"files differ from {SUMS}: {len(missing)} missing, {len(extra)} not listed")
    changed = [rel for rel, digest in sorted(listed.items()) if _sha256(folder / rel) != digest]
    if changed:
        raise MediaError(f"{len(changed)} files differ from {SUMS} (first: {changed[0]})")

    info = _json(folder / INFO)
    if not isinstance(info, dict) or info.get("schema") != SCHEMA:
        raise MediaError(f"{INFO}: unsupported schema")
    manifest_sha = str(info.get("clip_manifest_sha256", ""))
    if listed.get(CLIP_MANIFEST) != manifest_sha:
        raise MediaError(f"{CLIP_MANIFEST} is not the manifest named in {INFO}")
    manifest = _json(folder / CLIP_MANIFEST)
    if not isinstance(manifest, dict):
        raise MediaError(f"{CLIP_MANIFEST}: not an object")
    for sha, entry in manifest.items():
        rel = f"clips/{sha}.mp3"
        if not isinstance(entry, dict) or entry.get("object_key") != f"{sha}.mp3":
            raise MediaError(f"{CLIP_MANIFEST}: malformed entry {str(sha)[:12]}")
        if listed.get(rel) != entry.get("audio_sha256"):
            raise MediaError(f"clip {sha[:12]} is missing or is not the one in the manifest")

    videos = 0
    index_rel = "mascot/lines/index.json"
    if index_rel in listed:
        if listed.get(LINE_VIDEOS) != info.get("line_videos_sha256"):
            raise MediaError(f"{LINE_VIDEOS} is not the video index named in {INFO}")
        lines = _json(folder / LINE_VIDEOS).get("lines", {})
        for sha, entry in lines.items():
            if listed.get(f"mascot/lines/{sha}.mp4") != entry.get("video_sha256"):
                raise MediaError(f"video {sha[:12]} is missing or differs from {LINE_VIDEOS}")
            if (manifest.get(sha) or {}).get("audio_sha256") != entry.get("audio_sha256"):
                raise MediaError(f"video {sha[:12]} was lip-synced to another voice than its clip")
            videos += 1
    if (info.get("clips"), info.get("videos")) != (len(manifest), videos):
        raise MediaError(f"{INFO}: the counts do not match the files")
    return Media(len(manifest), videos, manifest_sha)


def active(cfg: Bootstrap) -> Media | None:
    """The imported media when it belongs to the current release (``MEDIA.json`` only: cheap)."""
    want = release_manifest_sha(cfg)
    try:
        info = json.loads((cfg.media / INFO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not want or not isinstance(info, dict) or info.get("clip_manifest_sha256") != want:
        return None
    return Media(int(info.get("clips", 0)), int(info.get("videos", 0)), want)


def clip_paths(cfg: Bootstrap) -> tuple[Path, Path]:
    """(clip folder, clip manifest) the services use: the imported media's, else the release's."""
    if active(cfg) is not None:
        return cfg.media / "clips", cfg.media / CLIP_MANIFEST
    return cfg.clips, cfg.knowledge / "content" / "clips" / "manifest.json"


def import_pack(cfg: Bootstrap, source: IO[bytes]) -> tuple[bool, Media]:
    """Check a pack read from ``source`` and put it in place. (changed, what is now in place)."""
    want = release_manifest_sha(cfg)
    if not want:
        raise MediaError("the installed release does not name its clip manifest; upgrade it first")
    staging = cfg.media.parent / ".media-import"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        try:
            with tarfile.open(fileobj=source, mode="r|*") as archive:
                archive.extractall(staging, filter="data")
        except (tarfile.TarError, OSError) as exc:
            raise MediaError(f"the pack cannot be read as a tar archive ({type(exc).__name__})") from None
        tops = list(staging.iterdir())
        if len(tops) != 1 or not tops[0].is_dir() or not tops[0].name.startswith("onvizit-media-"):
            raise MediaError("the pack must hold exactly one onvizit-media-<sha> folder")
        pack = tops[0]
        media = check(pack)
        if media.clip_manifest_sha256 != want:
            raise MediaError(
                f"this pack is for clip manifest {media.clip_manifest_sha256[:12]}; "
                f"the installed release needs {want[:12]}"
            )
        if (cfg.media / SUMS).is_file() and (cfg.media / SUMS).read_bytes() == (pack / SUMS).read_bytes():
            try:
                check(cfg.media)
                return False, media
            except MediaError:
                pass  # the folder in place was damaged: replace it
        old = cfg.media.parent / ".media-old"
        shutil.rmtree(old, ignore_errors=True)
        if cfg.media.exists():
            cfg.media.rename(old)
        pack.rename(cfg.media)
        shutil.rmtree(old, ignore_errors=True)
        return True, media
    finally:
        shutil.rmtree(staging, ignore_errors=True)
