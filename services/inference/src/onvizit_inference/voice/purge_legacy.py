"""One-off clean-up of clips rendered before session marking (compliance review A7).

    python -m onvizit_inference.voice.purge_legacy --manifest content/clips/manifest.json [--apply]

Before on-demand clips were marked as session clips (storage.py), ``POST /tts`` wrote them like static
clips, so the 30-day purge cannot see them and their text could come from a patient's session. This
deletes every clip object under the clip prefix that is

- not a static clip (its sha is not a key of ``content/clips/manifest.json``), and
- not session-marked (those are deleted by ``purge_session_clips`` after the retention period).

Dry run by default; ``--apply`` deletes. Prints counts only: never a clip's key, sha or text. Refuses to
run without a non-empty manifest, which would otherwise classify every static clip as legacy.
The store comes from the inference settings (ONVIZIT_CLIP_STORE, ONVIZIT_CLIP_FS_ROOT, ...).
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .storage import SHA_RE, ClipStore


class ManifestError(Exception):
    """The static clip manifest cannot be trusted to tell static clips apart."""


def static_shas(manifest: Path) -> set[str]:
    try:
        data = json.loads(manifest.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ManifestError("manifest is missing or not JSON") from exc
    if not isinstance(data, dict) or not data:
        raise ManifestError("manifest is empty or not an object")
    shas = set(data)
    if not all(isinstance(sha, str) and SHA_RE.match(sha) for sha in shas):
        raise ManifestError("manifest keys are not clip digests")
    return shas


async def run(store: ClipStore, manifest: Path, *, apply: bool) -> int:
    try:
        static = static_shas(manifest)
    except ManifestError as exc:
        print(f"purge_legacy: refused, {exc}; nothing deleted", file=sys.stderr)
        return 2
    clips = await store.list_clips()
    n_static = n_session = 0
    legacy: list[str] = []
    for sha in clips:
        if sha in static:
            n_static += 1
        elif await store.is_session(sha):
            n_session += 1
        else:
            legacy.append(sha)
    deleted = 0
    if apply:
        for sha in legacy:
            await store.delete(sha)
            deleted += 1
    print(f"clips: {len(clips)}  static: {n_static}  session: {n_session}  legacy: {len(legacy)}")
    if apply:
        print(f"deleted: {deleted}")
    else:
        print("deleted: 0 (dry run; run again with --apply to delete the legacy clips)")
    return 0


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(
        prog="python -m onvizit_inference.voice.purge_legacy", description=__doc__.split("\n\n")[0]
    )
    p.add_argument("--manifest", type=Path, required=True, help="content/clips/manifest.json")
    p.add_argument("--apply", action="store_true", help="delete (default: dry run, counts only)")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    from ..clipbuild import make_store
    from ..config import load_settings

    args = parse_args(argv)
    return asyncio.run(run(make_store(load_settings()), args.manifest, apply=args.apply))


if __name__ == "__main__":
    sys.exit(main())
