#!/usr/bin/env python3
"""CI gate for content/clips/manifest.json. Never calls ElevenLabs.

Checks (P11/P12):
  1. every scripted text (packs' text_tr + fixed booth phrases) normalises without numerals and its
     sha256(normalised text) has a manifest entry with the configured voice and model;
  2. every manifest entry is well-formed (sha256 key, object key derived from it, sizes, audio hash);
  3. with --check-objects, the stored audio bytes hash to audio_sha256 (filesystem or S3 store);
  4. every scripted text's clip was rendered with the configured voice settings: its ``settings_sha``
     equals the fingerprint of the configured voice (``Voice.fingerprint``: voice, model, output
     format, seed, stability/similarity/style/speaker boost/speed);
  5. every entry records its provenance (owner decision 103, ``onvizit_protocols.voices``): ``speaker``
     (viva, vida or vela) and ``provider`` (cloud or on_prem) with its voice; a cloud-voiced speaker
     (Viva, Vida) never has an on_prem clip; Vela's cloud clips (owner decision 181, played on the cloud
     profile only) are under her own key (``clip_key(..., "vela")``), never the host's; each cloud speaker
     has one voice and no two speakers share one; a line of Vela's (``dialogue.VELA_PHRASES``) is never
     another speaker's clip; a character's cloud voice is of the character's sex (owner decision 164,
     ``voices.sex_problems``: the other sex fails, an unknown sex warns);
  6. every entry's ``master`` (owner decision 110, ``voice/quality.py``) is null (a clip rendered before
     masters existed) or a well-formed record; with --check-objects its bytes hash to its sha256 (a master
     that is the playback copy itself must have the playback copy's hash).
  7. an entry's optional ``alignment`` (``voice/alignment.py``) is ``{source: provider|forced, sha256}``;
     with --check-objects the ``<sha>.align.json`` next to the clip hashes to it.

Owner decision 202: in the on-prem profile a told confirmation (a pack's ``text_told_tr`` /
``text_told_proxy_tr``, decisions 152 and 201) needs no clip: the booth routes it to Vida
(``voices.TOLD_CONFIRM_SPEAKER``), who says it live in his on-prem voice. A line is exempt only when every
source of it is such a field, the live route names Vida and the profile is ``onprem``; the count is printed
("N told lines live via Vida"). Every other line, and every told line in the cloud profile, still needs its
clip.

Exit 0 when clean, 1 otherwise. ``--allow-missing`` downgrades (1) to a warning for branches where
clips have not been rendered yet.

A missing clip is also only a warning for wording that is awaiting clinical review: texts of packs
listed under *Pending re-signoff* in SIGNOFF.md (production refuses to serve those packs) and booth
phrases marked ``review: pending``. Clips are rendered after sign-off; until then the booth uses
on-demand TTS. Translations (en/ar/ru) are not gated here for the same reason.

A clip with a stale fingerprint (rendered before the voice settings were pinned, or with other
settings) is a warning by default, so changing the settings does not break CI before the clips are
re-rendered (``python -m onvizit_inference.clipbuild --dry-run`` prints the character cost, ``--yes``
renders). ``--strict-settings`` makes a stale clip of signed wording a failure, like a missing clip.
"""

from __future__ import annotations

import argparse
import asyncio
import re
import sys
from pathlib import Path

from onvizit_inference.clipbuild import (
    UI_PHRASES,
    collect_texts,
    is_told_source,
    load_manifest,
    make_store,
    repo_root,
)
from onvizit_inference.config import load_settings
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.voice.quality import master_problems
from onvizit_inference.voice.spoken import SpokenFn, resolve_spoken
from onvizit_inference.voice.storage import ClipStore, object_key
from onvizit_inference.voice.tts import Voice
from onvizit_protocols import dialogue, voices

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
    store: ClipStore | None = None,
    allow_missing: bool = False,
    settings_sha: str | None = None,
    strict_settings: bool = False,
    deployment: str = "cloud",
    told_speaker: str = voices.TOLD_CONFIRM_SPEAKER,
) -> list[str]:
    """``settings_sha``: the configured voice fingerprint; None skips check (4). ``deployment`` and
    ``told_speaker`` decide the told-confirmation exemption (owner decision 202, module docstring)."""
    problems: list[str] = []
    warnings: list[str] = []
    stale: list[str] = []
    manifest = load_manifest(manifest_path)
    awaiting = awaiting_review(packs)
    vela_texts = {dialogue.LINES_TR[p] for p in dialogue.VELA_PHRASES}
    told_live = deployment == "onprem" and told_speaker == "vida"
    live_by_vida = 0
    for text, sources in collect_texts(packs, [UI_PHRASES, *phrase_files]).items():
        if told_live and sources and all(is_told_source(s) for s in sources):
            live_by_vida += 1  # said live by Vida on the pod: no clip (owner decision 202)
            continue
        normalised = " ".join(spoken(text).split())
        if any(ch.isdigit() for ch in normalised):
            problems.append(f"{sources[0]}: numeral survives normalisation")
            continue
        sha = clip_key(normalised)
        entry = manifest.get(sha)
        pending = text in awaiting["phrases"] or all(
            src.split(".yaml", 1)[0] in awaiting["files"] for src in sources
        )
        if entry is None:
            note = " (awaiting clinical review)" if pending else ""
            (warnings if allow_missing or pending else problems).append(
                f"{sources[0]}: no clip for {sha[:12]}{note}"
            )
        elif entry.get("voice_id") != voice_id or entry.get("model_id") != model_id:
            (warnings if allow_missing else problems).append(
                f"{sources[0]}: clip {sha[:12]} has another voice/model"
            )
        elif settings_sha is not None and entry.get("settings_sha") != settings_sha:
            stale.append(
                f"{sources[0]}: clip {sha[:12]} rendered with other voice settings "
                f"({entry.get('settings_sha') or 'none'} != {settings_sha})"
            )
            if strict_settings and not (allow_missing or pending):
                problems.append(stale[-1])
    for text in sorted(vela_texts):
        # Vela's lines (owner decisions 103-105) are never in the shipped manifest as another speaker's.
        sha = clip_key(" ".join(spoken(text).split()))
        entry = manifest.get(sha)
        if isinstance(entry, dict) and voices.Provenance.of_entry(entry).speaker != voices.OFFSCREEN:
            problems.append(f"{sha[:12]}: a line of Vela's has another speaker's clip")
        elif isinstance(entry, dict) and entry.get("provider") == "cloud":
            # Owner decision 181: her cloud clips have a key of their own (clip_key(..., "vela")), so they
            # never take the host's key of the same text.
            problems.append(f"{sha[:12]}: Vela's cloud clip is under the host's key, not her own")
    for sha, entry in manifest.items():
        if not SHA.match(sha):
            problems.append(f"manifest key is not a sha256: {sha!r}")
            continue
        if entry.get("object_key") != object_key("", sha):
            problems.append(f"{sha[:12]}: object_key does not match its hash")
        if not isinstance(entry.get("bytes"), int) or entry["bytes"] <= 0:
            problems.append(f"{sha[:12]}: bad byte count")
        problems.extend(f"{sha[:12]}: {code}" for code in voices.entry_problems(entry))
        master = entry.get("master")
        master_bad = master_problems(master)
        problems.extend(f"{sha[:12]}: {p}" for p in master_bad)
        timing = entry.get("alignment")
        timing_bad = timing is not None and not (
            isinstance(timing, dict)
            and timing.get("source") in ("provider", "forced")
            and SHA.match(str(timing.get("sha256", "")))
        )
        if timing_bad:
            problems.append(f"{sha[:12]}: bad alignment record")
        if not SHA.match(str(entry.get("audio_sha256", ""))):
            problems.append(f"{sha[:12]}: bad audio_sha256")
            continue
        if store is not None and isinstance(timing, dict) and not timing_bad:
            body = await store.get_alignment(sha)
            if body is None or sha256_bytes(body) != timing["sha256"]:
                problems.append(f"{sha[:12]}: stored letter timing does not match manifest")
        if store is not None:
            data = await store.get(sha)
            if data is None:
                problems.append(f"{sha[:12]}: object missing from store")
            elif sha256_bytes(data) != entry["audio_sha256"] or len(data) != entry["bytes"]:
                problems.append(f"{sha[:12]}: stored audio does not match manifest")
            if master and not master_bad:
                problems.extend(await _master_matches(store, sha, entry, master))
    entries = {k: v for k, v in manifest.items() if isinstance(v, dict)}
    problems.extend(voices.manifest_problems(entries))
    # Owner decision 164: a character's clips are in a voice of the character's sex.
    for check in voices.sex_problems(entries):
        (problems if check.severity == "error" else warnings).append(check.message)
    if told_live:
        print(f"verify_manifest: {live_by_vida} told lines live via Vida (owner decision 202, on-prem)")
    for w in warnings:
        print(f"WARN {w}", file=sys.stderr)
    if stale:
        # One summary line (not one per clip): after a settings change every clip is stale.
        print(
            f"WARN {len(stale)} clip(s) are stale for the configured voice settings ({settings_sha}), "
            f"e.g. {stale[0]}; re-render: python -m onvizit_inference.clipbuild --dry-run, then --yes",
            file=sys.stderr,
        )
    return problems


async def _master_matches(store: ClipStore, sha: str, entry: dict, master: dict) -> list[str]:
    key = str(master["object_key"])
    if key == entry.get("object_key"):
        same = master["sha256"] == entry["audio_sha256"]
        return [] if same else [f"{sha[:12]}: master is the playback copy but its hash differs"]
    try:
        data = await store.get_master(key)
    except ValueError:
        return [f"{sha[:12]}: master object_key is not a master name"]
    if data is None:
        return [f"{sha[:12]}: master missing from store"]
    if sha256_bytes(data) != master["sha256"] or len(data) != master["bytes"]:
        return [f"{sha[:12]}: stored master does not match manifest"]
    return []


def canonical_problems(path: Path) -> list[str]:
    """The committed manifest must be byte for byte what the clip build writes (``clipbuild.save_manifest``:
    keys sorted, two-space indent): media deltas name the manifest by its sha256, so the same content in
    another key order (a merge) would not take a delta."""
    import json

    try:
        raw = path.read_text(encoding="utf-8")
        manifest = json.loads(raw)
    except (OSError, ValueError):
        return []  # missing or unreadable: verify() says so
    want = json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, indent=2) + "\n"
    if raw != want:
        return [f"{path.name}: not in the clip build's own form (sorted keys); re-save it with save_manifest"]
    return []


def main(argv: list[str] | None = None, spoken: SpokenFn | None = None) -> int:
    root = repo_root()
    p = argparse.ArgumentParser(description="Verify the clip manifest without calling ElevenLabs")
    p.add_argument("--packs", type=Path, default=root / "content" / "packs")
    p.add_argument("--manifest", type=Path, default=root / "content" / "clips" / "manifest.json")
    p.add_argument("--phrases", type=Path, action="append", default=[])
    p.add_argument("--check-objects", action="store_true")
    p.add_argument("--allow-missing", action="store_true")
    p.add_argument(
        "--strict-settings",
        action="store_true",
        help="fail (not warn) when signed wording has a clip rendered with other voice settings",
    )
    p.add_argument(
        "--profile",
        choices=("cloud", "onprem"),
        default=None,
        help="the deployment the clips are for (default: ONVIZIT_DEPLOYMENT); on-prem told lines are "
        "Vida's, live",
    )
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
            store=store,
            allow_missing=args.allow_missing,
            settings_sha=Voice.from_settings(settings).fingerprint,
            strict_settings=args.strict_settings,
            deployment=args.profile or settings.deployment,
        )
    )
    if args.manifest.resolve() == (root / "content" / "clips" / "manifest.json").resolve():
        # The committed manifest (the one media deltas name by its sha256) is in the clip build's own form.
        problems += canonical_problems(args.manifest)
    for problem in problems:
        print(f"FAIL {problem}", file=sys.stderr)
    print("verify_manifest: " + ("FAIL" if problems else "OK"))
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
