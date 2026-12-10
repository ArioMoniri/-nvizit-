#!/usr/bin/env python3
"""CI gate for content/clips/manifest.json. Never calls ElevenLabs.

Checks (P11/P12):
  1. every scripted text (packs' text_tr + fixed booth phrases) normalises without numerals and its
     sha256(normalised text) has a manifest entry with the configured voice and model;
  2. every manifest entry is well-formed (sha256 key, object key derived from it, sizes, audio hash);
  3. with --check-objects, the stored audio bytes hash to audio_sha256 (filesystem or S3 store).

Exit 0 when clean, 1 otherwise. ``--allow-missing`` downgrades (1) to a warning for branches where
clips have not been rendered yet.

A missing clip is also only a warning for wording that is awaiting clinical review: texts of packs
listed under *Pending re-signoff* in SIGNOFF.md (production refuses to serve those packs) and booth
phrases marked ``review: pending``. Clips are rendered after sign-off; until then the booth uses
on-demand TTS. Translations (en/ar/ru) are not gated here for the same reason.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path

from onvizit_inference.clipbuild import UI_PHRASES, collect_texts, load_manifest, make_store, repo_root
from onvizit_inference.config import load_settings
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.voice.spoken import SpokenFn, resolve_spoken
from onvizit_inference.voice.storage import ClipStore, object_key

SHA = re.compile(r"^[0-9a-f]{64}$")


def awaiting_review(packs: Path) -> dict[str, set[str]]:
    """Pack file stems and phrase texts whose wording is pending clinical re-signoff."""
    from onvizit_protocols.phrases import PhraseFileError, load_phrases

    try:
        found = load_phrases(UI_PHRASES.parent, "tr").phrases
    except PhraseFileError:
        found = ()
    phrases = {p.text for p in found if p.pending_review}
    try:
        from onvizit_protocols import PackRegistry
        from onvizit_protocols.signoff import read_signoff_record, wording_status

        registry = PackRegistry.load(packs)
        hashes = {d.code: registry.pack_hash(d.code) for d in registry.departments()}
    except (ImportError, ValueError, OSError):
        return {"files": set(), "phrases": phrases}
    status = wording_status(hashes, read_signoff_record(packs / "SIGNOFF.md"))
    # A pending pack hash covers every pack file it is built from (its includes).
    files = {
        source
        for code, state in status.items()
        if state == "pending"
        for source in getattr(registry.pack(code), "source_pack_ids", (code, "common"))
    }
    return {"files": files, "phrases": phrases}


async def verify(
    packs: Path,
    manifest_path: Path,
    phrase_files: list[Path],
    spoken: SpokenFn,
    *,
    voice_id: str,
    model_id: str,
    prefix: str,
    store: ClipStore | None = None,
    allow_missing: bool = False,
) -> list[str]:
    problems: list[str] = []
    warnings: list[str] = []
    manifest = load_manifest(manifest_path)
    awaiting = awaiting_review(packs)
    for text, sources in collect_texts(packs, [UI_PHRASES, *phrase_files]).items():
        normalised = " ".join(spoken(text).split())
        if any(ch.isdigit() for ch in normalised):
            problems.append(f"{sources[0]}: numeral survives normalisation")
            continue
        sha = clip_key(normalised)
        entry = manifest.get(sha)
        if entry is None:
            pending = text in awaiting["phrases"] or all(
                src.split(".yaml", 1)[0] in awaiting["files"] for src in sources
            )
            note = " (awaiting clinical review)" if pending else ""
            (warnings if allow_missing or pending else problems).append(
                f"{sources[0]}: no clip for {sha[:12]}{note}"
            )
        elif entry.get("voice_id") != voice_id or entry.get("model_id") != model_id:
            (warnings if allow_missing else problems).append(
                f"{sources[0]}: clip {sha[:12]} has another voice/model"
            )
    for sha, entry in manifest.items():
        if not SHA.match(sha):
            problems.append(f"manifest key is not a sha256: {sha!r}")
            continue
        if entry.get("object_key") != object_key("", sha):
            problems.append(f"{sha[:12]}: object_key does not match its hash")
        if not isinstance(entry.get("bytes"), int) or entry["bytes"] <= 0:
            problems.append(f"{sha[:12]}: bad byte count")
        if not SHA.match(str(entry.get("audio_sha256", ""))):
            problems.append(f"{sha[:12]}: bad audio_sha256")
            continue
        if store is not None:
            data = await store.get(sha)
            if data is None:
                problems.append(f"{sha[:12]}: object missing from store")
            elif sha256_bytes(data) != entry["audio_sha256"] or len(data) != entry["bytes"]:
                problems.append(f"{sha[:12]}: stored audio does not match manifest")
    for w in warnings:
        print(f"WARN {w}", file=sys.stderr)
    return problems


def main(argv: list[str] | None = None, spoken: SpokenFn | None = None) -> int:
    root = repo_root()
    p = argparse.ArgumentParser(description="Verify the clip manifest without calling ElevenLabs")
    p.add_argument("--packs", type=Path, default=root / "content" / "packs")
    p.add_argument("--manifest", type=Path, default=root / "content" / "clips" / "manifest.json")
    p.add_argument("--phrases", type=Path, action="append", default=[])
    p.add_argument("--check-objects", action="store_true")
    p.add_argument("--allow-missing", action="store_true")
    args = p.parse_args(argv)
    settings = load_settings()
    store = make_store(settings) if args.check_objects else None
    problems = asyncio.run(
        verify(
            args.packs,
            args.manifest,
            args.phrases,
            spoken or resolve_spoken(),
            voice_id=settings.tts_voice_id,
            model_id=settings.tts_model_id,
            prefix=settings.clip_prefix,
            store=store,
            allow_missing=args.allow_missing,
        )
    )
    for problem in problems:
        print(f"FAIL {problem}", file=sys.stderr)
    print("verify_manifest: " + ("FAIL" if problems else "OK"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
