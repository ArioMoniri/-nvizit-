"""The pod's voice clips and lip-synced line videos, kept outside the releases.

Clips and videos are not in git, so a bundle built without them (the one CI builds) gets them from a
media pack: ``onvizit-media-<clip manifest sha>.tar``, made by ``scripts/bundle/media_pack.sh``::

    onvizit-media-<sha12>/MEDIA.json            {"schema": 1, "clip_manifest_sha256", "line_videos_sha256",
                                                 "clips": N, "videos": N}
    onvizit-media-<sha12>/clips-manifest.json   the signed clip manifest the clips were checked against
    onvizit-media-<sha12>/line_videos.json      the video index the videos were checked against (with videos)
    onvizit-media-<sha12>/clips/<sha>.mp3       every clip of that manifest
    onvizit-media-<sha12>/mascot/lines/...      <text sha>.mp4 and the booth's index.json (with videos)
    onvizit-media-<sha12>/mascot/mouth/...      <clip sha>.json, each clip's mouth envelope (with videos;
                                                 services/inference voice/mouth.py), naming its audio
    onvizit-media-<sha12>/masters/clips|videos/ the original masters (owner decision 110), for every entry
                                                 whose manifest or index line names one:
                                                 "master": {"object_key": "<file name>", "sha256": "<hex>"}
    onvizit-media-<sha12>/SHA256SUMS            every other file

``onvizitctl media import FILE`` (``-``: standard input) checks every hash, then puts the pack in place as
``var/media`` in one rename. The pack is used only while its clip manifest is the one the current
release was built for (``clip_manifest_sha256`` in ``BUNDLE.json``); after an upgrade to a release with
another manifest the pod falls back to that release's own clips until the matching pack is imported.
Importing the same pack again changes nothing.

A media delta adds clips to the pack in place, without a whole new pack (``onvizitctl media apply-delta``)::

    onvizit-media-delta-<from12>-<to12>/DELTA.json            {"schema": 1, "from_clip_manifest_sha256",
                                                              "to_clip_manifest_sha256", "clips": N}
    onvizit-media-delta-<from12>-<to12>/manifest-entries.json the new clip manifest entries
    onvizit-media-delta-<from12>-<to12>/clips/<sha>.mp3       their clips
    onvizit-media-delta-<from12>-<to12>/masters/clips/<name>  a master that is not the clip file itself
    onvizit-media-delta-<from12>-<to12>/mascot/mouth/<sha>.json  mouth envelopes (DELTA.json ``mouth``: N)
    onvizit-media-delta-<from12>-<to12>/SHA256SUMS            every other file

A delta may carry mouth envelopes only (``from`` = ``to``, ``clips`` 0; named ``…-<sha12>-<sha12>-mouth``): it
adds or replaces the envelopes of clips already in the pack. Every envelope must belong to a clip of the
resulting manifest and name that clip's ``audio_sha256``.

It applies only to the pack whose clip manifest is ``from``, and the result must be exactly the manifest
``to`` (the clip build's serialisation), so a delta can never mix manifests. The pack stays bound to the
release it was imported for (``release_clip_manifest_sha256`` in ``MEDIA.json``). The folder is rebuilt
beside ``var/media`` and checked whole before it replaces it in one rename: a refused delta leaves the
media untouched, and the same delta again changes nothing.
"""

from __future__ import annotations

import hashlib
import json
import os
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
MOUTH = "mascot/mouth/"
_MOUTH_FILE = re.compile(r"^mascot/mouth/([0-9a-f]{64})\.json$")
_SHA = re.compile(r"^[0-9a-f]{64}$")
_SUM_LINE = re.compile(r"^([0-9a-f]{64})  (\S+)$")


class MediaError(Exception):
    """A pack or a media folder that cannot be used; the message is safe to print."""


@dataclass(frozen=True)
class Media:
    clips: int
    videos: int
    clip_manifest_sha256: str
    masters: int = 0


def master_name(entry: object) -> tuple[str, str] | None:
    """(file name, sha256) of an entry's original master, or None when it names none."""
    master = entry.get("master") if isinstance(entry, dict) else None
    if not isinstance(master, dict):
        return None
    name, digest = str(master.get("object_key", "")), str(master.get("sha256", ""))
    if not name or Path(name).name != name or name.startswith(".") or not _SHA.match(digest):
        raise MediaError(f"malformed master entry {name[:24]!r}")
    return name, digest


def _check_master(listed: dict[str, str], kind: str, key: str, entry: object) -> int:
    found = master_name(entry)
    if found is None:
        return 0
    if listed.get(f"masters/{kind}/{found[0]}") != found[1]:
        raise MediaError(f"the master of {kind[:-1]} {key[:12]} is missing or differs from its entry")
    return 1


def _check_mouths(folder: Path, listed: dict[str, str], manifest: dict[str, Any]) -> int:
    """Every ``mascot/mouth/<sha>.json`` belongs to a clip of ``manifest`` and names that clip's audio."""
    count = 0
    for rel in sorted(r for r in listed if r.startswith(MOUTH)):
        found = _MOUTH_FILE.match(rel)
        entry = manifest.get(found.group(1)) if found else None
        if not isinstance(entry, dict):
            raise MediaError(f"mouth envelope {rel[len(MOUTH) :][:12]} has no clip in the manifest")
        doc = _json(folder / rel)
        if (
            not isinstance(doc, dict)
            or doc.get("schema") != SCHEMA
            or doc.get("audio_sha256") != entry.get("audio_sha256")
        ):
            raise MediaError(f"mouth envelope {found.group(1)[:12]} is not the one of its clip")  # type: ignore[union-attr]
        count += 1
    return count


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
    masters = 0
    for sha, entry in manifest.items():
        rel = f"clips/{sha}.mp3"
        if not isinstance(entry, dict) or entry.get("object_key") != f"{sha}.mp3":
            raise MediaError(f"{CLIP_MANIFEST}: malformed entry {str(sha)[:12]}")
        if listed.get(rel) != entry.get("audio_sha256"):
            raise MediaError(f"clip {sha[:12]} is missing or is not the one in the manifest")
        masters += _check_master(listed, "clips", sha, entry)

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
            masters += _check_master(listed, "videos", sha, entry)
            videos += 1
    _check_mouths(folder, listed, manifest)
    if (info.get("clips"), info.get("videos"), info.get("masters", 0)) != (len(manifest), videos, masters):
        raise MediaError(f"{INFO}: the counts do not match the files")
    return Media(len(manifest), videos, manifest_sha, masters)


def active(cfg: Bootstrap) -> Media | None:
    """The imported media when it belongs to the current release (``MEDIA.json`` only: cheap)."""
    want = release_manifest_sha(cfg)
    try:
        info = json.loads((cfg.media / INFO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not want or not isinstance(info, dict) or want not in _bindings(info):
        return None
    return Media(int(info.get("clips", 0)), int(info.get("videos", 0)), str(info["clip_manifest_sha256"]))


def _bindings(info: dict[str, Any]) -> set[str]:
    """The release manifests a pack in place serves: its own, the one it was imported for, and every one a
    delta extended on the way (``served_clip_manifests``). A delta only adds clips, so the media still holds
    every clip of each. 12-24: a pack imported for df07, extended df07 -> 082b -> da5b, was bound to {df07,
    da5b} only, and the 082b release found no media."""
    served = info.get("served_clip_manifests")
    extra = {str(s) for s in served} if isinstance(served, list) else set()
    named = {str(info.get("clip_manifest_sha256", "")), str(info.get("release_clip_manifest_sha256", ""))}
    return (named | extra) - {""}


def pack_mascot(cfg: Bootstrap) -> Path | None:
    """The imported media's mascot folder when it fits the release: the gateway serves it at /media/mascot."""
    folder = cfg.media / "mascot"
    return folder if active(cfg) is not None and folder.is_dir() else None


def booth_lines(cfg: Bootstrap) -> Path | None:
    """The ``lines`` folder of what the booth gateway serves at /media/mascot (the imported media's, else
    the bootstrap mount); None when the booth mounts no mascot folder."""
    mascot = pack_mascot(cfg) or cfg.booth_mascot
    return mascot / "lines" if mascot is not None else None


def clip_paths(cfg: Bootstrap) -> tuple[Path, Path]:
    """(clip folder, clip manifest) the services use: the imported media's, else the release's."""
    if active(cfg) is not None:
        return cfg.media / "clips", cfg.media / CLIP_MANIFEST
    return cfg.clips, cfg.knowledge / "content" / "clips" / "manifest.json"


def expected_pack_hint(manifest_sha: str) -> str:
    """The line that names the pack a release pairs with and how to fetch it on a connected machine."""
    short = manifest_sha[:12]
    return (
        f"This kit expects media pack onvizit-media-{short}.tar; download it with "
        f"scripts/ops/move-kit.sh --media {short}"
    )


NO_CLIPS = "clips-manifest-none.json"


def unserved(cfg: Bootstrap) -> tuple[int, int]:
    """(clips the clip manifest in use names, how many of them its clip folder lacks)."""
    clips, manifest_path = clip_paths(cfg)
    try:
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0, 0
    if not isinstance(manifest, dict):
        return 0, 0
    return len(manifest), sum(1 for key in manifest if not (clips / f"{key}.mp3").is_file())


def api_manifest(cfg: Bootstrap) -> Path:
    """The clip manifest the api offers clip URLs from: the one in use (``clip_paths``) when its folder
    holds every clip it names, else an empty one (12-23: a release whose manifest named 893 clips and no
    media pack in place had every clip of whole visits answered 404, then spoken live). With the empty
    manifest the booth speaks those lines live at once."""
    _, manifest = clip_paths(cfg)
    named, missing = unserved(cfg)
    if not named or not missing:
        return manifest
    empty = cfg.run_dir / NO_CLIPS
    try:
        if not empty.is_file():
            empty.parent.mkdir(parents=True, exist_ok=True)
            empty.write_text("{}\n", encoding="utf-8")
    except OSError:
        return manifest  # a folder this user cannot write: the manifest as before
    return empty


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
                f"the installed release needs {want[:12]}. {expected_pack_hint(want)}"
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


DELTA = "DELTA.json"
DELTA_ENTRIES = "manifest-entries.json"


def manifest_text(manifest: dict[str, Any]) -> str:
    """The clip manifest as the clip build writes it (``onvizit_inference.clipbuild.save_manifest``)."""
    return json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, indent=2) + "\n"


def _listed(folder: Path) -> dict[str, str]:
    """``SHA256SUMS`` of a folder, every file checked and none left out."""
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
        raise MediaError(f"files differ from {SUMS}")
    changed = [rel for rel, digest in sorted(listed.items()) if _sha256(folder / rel) != digest]
    if changed:
        raise MediaError(f"{len(changed)} files differ from {SUMS} (first: {changed[0]})")
    return listed


def _write(path: Path, text: str) -> None:
    """Write as a new file (never through a hard link shared with the folder in place)."""
    tmp = path.with_name(path.name + ".new")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


@dataclass(frozen=True)
class Applied:
    """What a media delta did: ``changed`` (False: already applied), the media now in place, the clips and
    the mouth envelopes it added or replaced."""

    changed: bool
    media: Media
    clips: int
    mouths: int = 0


def _mouths_of(listed: dict[str, str]) -> dict[str, str]:
    """The delta's mouth envelopes: ``mascot/mouth/<sha>.json`` -> sha256 of the file."""
    out = {}
    for rel, digest in listed.items():
        if rel.startswith(MOUTH):
            if not _MOUTH_FILE.match(rel):
                raise MediaError(f"the delta has a malformed mouth envelope name ({rel[len(MOUTH) :][:24]})")
            out[rel] = digest
    return out


def apply_delta(cfg: Bootstrap, source: IO[bytes]) -> Applied:
    """Add a media delta read from ``source`` to the media in place: new clips (with their masters and mouth
    envelopes), or mouth envelopes only (``from`` = ``to``). Refused whole, or applied whole in one rename;
    the same delta again changes nothing."""
    now = active(cfg)
    if now is None:
        raise MediaError("no media pack in use for this release: import the full pack first (media import)")
    staging = cfg.media.parent / ".media-delta"
    shutil.rmtree(staging, ignore_errors=True)
    staging.mkdir(parents=True)
    try:
        unpacked = staging / "delta"
        try:
            with tarfile.open(fileobj=source, mode="r|*") as archive:
                archive.extractall(unpacked, filter="data")
        except (tarfile.TarError, OSError) as exc:
            raise MediaError(f"the delta cannot be read as a tar archive ({type(exc).__name__})") from None
        tops = list(unpacked.iterdir()) if unpacked.is_dir() else []
        if len(tops) != 1 or not tops[0].is_dir() or not tops[0].name.startswith("onvizit-media-delta-"):
            raise MediaError("the delta must hold exactly one onvizit-media-delta-<from>-<to> folder")
        delta = tops[0]
        listed = _listed(delta)
        info = _json(delta / DELTA)
        if not isinstance(info, dict) or info.get("schema") != SCHEMA:
            raise MediaError(f"{DELTA}: unsupported schema")
        start, goal = (
            str(info.get("from_clip_manifest_sha256", "")),
            str(info.get("to_clip_manifest_sha256", "")),
        )
        if not (_SHA.match(start) and _SHA.match(goal)):
            raise MediaError(f"{DELTA}: malformed manifest hashes")
        mouths = _mouths_of(listed)
        if int(info.get("mouth", 0) or 0) != len(mouths):
            raise MediaError(f"{DELTA}: the mouth envelopes do not match its count")
        if now.clip_manifest_sha256 not in (start, goal):
            raise MediaError(
                f"this delta is for clip manifest {start[:12]}; "
                f"the media in place is {now.clip_manifest_sha256[:12]}"
            )
        in_place = _listed_lines(cfg.media)
        # Its clips are in place already (applied before, or a delta of envelopes only).
        clips_done = now.clip_manifest_sha256 == goal
        if clips_done and all(in_place.get(rel) == digest for rel, digest in mouths.items()):
            return Applied(False, check(cfg.media), 0, 0)
        if start == goal and (info.get("clips") or not mouths):
            raise MediaError(f"{DELTA}: a delta within one clip manifest carries mouth envelopes only")
        manifest = _json(cfg.media / CLIP_MANIFEST)
        if not isinstance(manifest, dict):
            raise MediaError(f"{CLIP_MANIFEST}: not an object")
        entries: dict[str, Any] = {}
        if not clips_done:
            entries = _json(delta / DELTA_ENTRIES)
            if not isinstance(entries, dict) or not entries:
                raise MediaError(f"{DELTA_ENTRIES}: no entries")
            if info.get("clips") != len(entries) or set(entries) & set(manifest):
                raise MediaError(f"{DELTA_ENTRIES}: the entries do not match {DELTA} or are already in place")
        work = staging / "media"
        shutil.copytree(cfg.media, work, copy_function=os.link)  # hard links: no second copy of the pack
        added: dict[str, str] = {}
        for sha, entry in entries.items():
            if not (_SHA.match(sha) and isinstance(entry, dict) and entry.get("object_key") == f"{sha}.mp3"):
                raise MediaError(f"{DELTA_ENTRIES}: malformed entry {str(sha)[:12]}")
            rel = f"clips/{sha}.mp3"
            if listed.get(rel) != entry.get("audio_sha256"):
                raise MediaError(f"clip {sha[:12]} is missing from the delta or is not the one in its entry")
            shutil.copyfile(delta / rel, work / rel)
            added[rel] = listed[rel]
            found = master_name(entry)
            if found is not None:
                name, digest = found
                origin = f"masters/clips/{name}" if f"masters/clips/{name}" in listed else rel
                if listed.get(origin) != digest:
                    raise MediaError(f"the master of clip {sha[:12]} is missing from the delta")
                (work / "masters" / "clips").mkdir(parents=True, exist_ok=True)
                shutil.copyfile(delta / origin, work / "masters" / "clips" / name)
                added[f"masters/clips/{name}"] = digest
        if entries:  # else the manifest in place is ``goal`` already (checked above), left as it is
            manifest.update(entries)
            text = manifest_text(manifest)
            if hashlib.sha256(text.encode("utf-8")).hexdigest() != goal:
                raise MediaError(f"the delta does not make clip manifest {goal[:12]}")
            _write(work / CLIP_MANIFEST, text)
        # Mouth envelopes: each one of a clip of the resulting manifest, naming that clip's audio (check()
        # reads them again). A file in place is replaced, never written through its hard link.
        _check_mouths(delta, mouths, manifest)
        for rel, digest in mouths.items():
            target = work / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.unlink(missing_ok=True)
            shutil.copyfile(delta / rel, target)
            added[rel] = digest
        media_info = _json(work / INFO)
        binding = media_info.get("release_clip_manifest_sha256") or media_info.get("clip_manifest_sha256")
        mouth_count = len({r for r in in_place if r.startswith(MOUTH)} | set(mouths))
        served = media_info.get("served_clip_manifests")
        passed = {*(served if isinstance(served, list) else []), start}
        media_info.update(
            clip_manifest_sha256=goal,
            release_clip_manifest_sha256=binding,
            served_clip_manifests=sorted(passed - {goal, binding}),
            clips=len(manifest),
            masters=int(media_info.get("masters", 0)) + sum(1 for k in added if k.startswith("masters/")),
            mouth=mouth_count,
            deltas=[*media_info.get("deltas", []), delta.name],
        )
        _write(work / INFO, json.dumps(media_info, indent=1, sort_keys=True) + "\n")
        sums = {**in_place, **added, CLIP_MANIFEST: goal, INFO: _sha256(work / INFO)}
        _write(work / SUMS, "".join(f"{digest}  {rel}\n" for rel, digest in sorted(sums.items())))
        result = check(work)
        old = cfg.media.parent / ".media-old"
        shutil.rmtree(old, ignore_errors=True)
        cfg.media.rename(old)
        try:
            work.rename(cfg.media)
        except OSError:
            old.rename(cfg.media)  # put the media in place back
            raise
        shutil.rmtree(old, ignore_errors=True)
        return Applied(True, result, len(entries), len(mouths))
    finally:
        shutil.rmtree(staging, ignore_errors=True)


def _listed_lines(folder: Path) -> dict[str, str]:
    """``SHA256SUMS`` as it stands (already checked by ``check``)."""
    out: dict[str, str] = {}
    for line in (folder / SUMS).read_text(encoding="utf-8").splitlines():
        match = _SUM_LINE.match(line)
        if match:
            out[match.group(2)] = match.group(1)
    return out
