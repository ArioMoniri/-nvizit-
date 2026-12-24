"""The pod's voice clips and lip-synced line videos, kept outside the releases.

Clips and videos are not in git, so a bundle built without them (the one CI builds) gets them from a
media pack: ``onvizit-media-<clip manifest sha>.tar``, made by ``scripts/bundle/media_pack.sh``::

    onvizit-media-<sha12>/MEDIA.json            {"schema": 1, "clip_manifest_sha256", "line_videos_sha256",
                                                 "clips": N, "videos": N}
    onvizit-media-<sha12>/clips-manifest.json   the signed clip manifest the clips were checked against
    onvizit-media-<sha12>/line_videos.json      the video index the videos were checked against (with videos)
    onvizit-media-<sha12>/clips/<sha>.mp3       every clip of that manifest
    onvizit-media-<sha12>/mascot/lines/...      <text sha>.mp4 and the booth's index.json (with videos)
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
    onvizit-media-delta-<from12>-<to12>/SHA256SUMS            every other file

It applies only to the pack whose clip manifest is ``from``, and the result must be exactly the manifest
``to`` (the clip build's serialisation), so a delta can never mix manifests. The pack stays bound to the
release it was imported for (``release_clip_manifest_sha256`` in ``MEDIA.json``). The folder is rebuilt
beside ``var/media`` and checked whole before it replaces it in one rename: a refused delta leaves the
media untouched, and the same delta again changes nothing.
"""

from __future__ import annotations

import contextlib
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
#: The speech service keeps the clips it renders as ``<[paths] clip_store>/clips/<sha>.mp3``.
CLIP_PREFIX = "clips/"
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
    manifest the booth speaks those lines live at once; ``health`` (voice.clips) says what is missing."""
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


def served_paths(cfg: Bootstrap) -> list[str]:
    """Where the services read and write the voice, as the running configuration resolves it (paths only):
    for ``media status``, since the speech service's own environment is not readable on a pod."""
    clips, manifest = clip_paths(cfg)
    lines = booth_lines(cfg)
    source = "the media pack" if active(cfg) is not None else "the release"
    return [
        f"  pre-rendered clips : {clips}/<sha>.mp3 ({source}; read only)",
        f"  clip manifest      : {manifest}",
        f"  rendered clips     : {cfg.clip_store}/{CLIP_PREFIX}<sha>.mp3 (live text, regenerated voices)",
        f"  line videos        : {lines if lines is not None else 'none mounted'}",
    ]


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


def apply_delta(cfg: Bootstrap, source: IO[bytes]) -> tuple[bool, Media, int]:
    """Add a media delta read from ``source`` to the media in place. (changed, now in place, clips added)."""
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
        if now.clip_manifest_sha256 == goal:
            return False, check(cfg.media), 0
        if now.clip_manifest_sha256 != start:
            raise MediaError(
                f"this delta is for clip manifest {start[:12]}; "
                f"the media in place is {now.clip_manifest_sha256[:12]}"
            )
        entries = _json(delta / DELTA_ENTRIES)
        manifest = _json(cfg.media / CLIP_MANIFEST)
        if not isinstance(entries, dict) or not entries or not isinstance(manifest, dict):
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
        manifest.update(entries)
        text = manifest_text(manifest)
        if hashlib.sha256(text.encode("utf-8")).hexdigest() != goal:
            raise MediaError(f"the delta does not make clip manifest {goal[:12]}")
        _write(work / CLIP_MANIFEST, text)
        media_info = _json(work / INFO)
        binding = media_info.get("release_clip_manifest_sha256") or media_info.get("clip_manifest_sha256")
        served = media_info.get("served_clip_manifests")
        passed = {*(served if isinstance(served, list) else []), start}
        media_info.update(
            clip_manifest_sha256=goal,
            release_clip_manifest_sha256=binding,
            served_clip_manifests=sorted(passed - {goal, binding}),
            clips=len(manifest),
            masters=int(media_info.get("masters", 0)) + sum(1 for k in added if k.startswith("masters/")),
            deltas=[*media_info.get("deltas", []), delta.name],
        )
        _write(work / INFO, json.dumps(media_info, indent=1, sort_keys=True) + "\n")
        sums = {**_listed_lines(cfg.media), **added, CLIP_MANIFEST: goal, INFO: _sha256(work / INFO)}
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
        return True, result, len(entries)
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


# ── an upgrade keeps the voice (#430) ────────────────────────────────────────────────────────────────


def _bundle_manifest_sha(release: Path) -> str:
    try:
        info = json.loads((release / "BUNDLE.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    value = info.get("clip_manifest_sha256", "") if isinstance(info, dict) else ""
    return value if isinstance(value, str) and _SHA.match(value) else ""


def _release_serves(release: Path) -> bool:
    """The release carries its own clips: a non-empty clip manifest and every clip it names."""
    try:
        manifest = json.loads(
            (release / "knowledge" / "content" / "clips" / "manifest.json").read_text("utf-8")
        )
    except (OSError, ValueError):
        return False
    folder = release / "media" / "clips"
    return (
        isinstance(manifest, dict)
        and bool(manifest)
        and all((folder / f"{k}.mp3").is_file() for k in manifest)
    )


def migrate_rendered(cfg: Bootstrap, *releases: Path) -> int:
    """Move the clips the speech service rendered before #430 (``<clip folder>/clips/``, inside the media
    pack or a release) to ``[paths] clip_store``. The pack folder is then exactly its SHA256SUMS again,
    and an import or a delta never removes a rendered clip. A clip already in the store stays."""
    target = cfg.clip_store / CLIP_PREFIX.rstrip("/")
    moved = 0
    for legacy in (cfg.media / "clips" / "clips", *(r / "media" / "clips" / "clips" for r in releases)):
        if legacy.is_symlink() or not legacy.is_dir():
            continue
        target.mkdir(parents=True, exist_ok=True)
        for path in sorted(legacy.rglob("*")):
            if not path.is_file():
                continue
            dest = target / path.relative_to(legacy)
            if dest.exists():
                with contextlib.suppress(OSError):
                    path.unlink()
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            try:
                shutil.move(path, dest)
            except OSError:  # a folder the service account cannot change (an old release): copy
                shutil.copy2(path, dest)
            moved += 1
        shutil.rmtree(legacy, ignore_errors=True)
    return moved


def carry_plan(cfg: Bootstrap, old: str, new: str) -> dict[str, Any]:
    """How the voice the pod serves now carries into release ``new`` (an upgrade without ``--media``).

    ``plan``: ``pack`` (the media pack in place fits ``new`` and every hash checks), ``release`` (``new``
    carries its own clips), ``copy`` (``old``'s own clips fit ``new``: the installer links them in),
    ``none`` (no pre-rendered voice before either), ``lost`` (the voice served now would not be served by
    ``new``: the installer refuses to switch) or ``damaged`` (the pack that fits does not check)."""
    old_dir, new_dir = cfg.prefix / old, cfg.prefix / new
    old_sha, new_sha = _bundle_manifest_sha(old_dir), _bundle_manifest_sha(new_dir)
    try:
        info = json.loads((cfg.media / INFO).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        info = None
    bindings = _bindings(info) if isinstance(info, dict) else set()
    pack = str(info.get("clip_manifest_sha256", ""))[:12] if isinstance(info, dict) else ""
    doc: dict[str, Any] = {"pack": pack, "needs": new_sha[:12]}
    if new_sha and new_sha in bindings:
        try:
            found = check(cfg.media)
        except MediaError as exc:
            return {**doc, "plan": "damaged", "reason": str(exc)}
        return {**doc, "plan": "pack", "clips": found.clips, "videos": found.videos}
    if _release_serves(new_dir):
        return {**doc, "plan": "release"}
    if old_sha and old_sha in bindings:
        return {**doc, "plan": "lost", "before": "pack"}
    if _release_serves(old_dir):
        if old_sha and old_sha == new_sha:
            return {**doc, "plan": "copy"}
        return {**doc, "plan": "lost", "before": "release"}
    return {**doc, "plan": "none"}
