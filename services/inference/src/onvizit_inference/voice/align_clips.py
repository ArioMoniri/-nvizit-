"""Backfill the letter timing of the shipped clips, offline, in the bundle build.

Clips rendered before the provider's timing was asked for (the r27/r28 voice packs) have no
``<sha>.align.json``. This command gives each clip of the manifest one, best source first:

1. ``provider``: a file already next to the clip (``/with-timestamps``) is kept as it is;
2. ``forced``: the clip's audio and its known spoken text (the same texts and normalisers as clipbuild)
   through a CTC forced aligner: torchaudio's ``MMS_FA`` acoustic model (wav2vec2 trained for forced
   alignment, 1100+ languages over romanised letters, CC-BY-NC 4.0 weights) gives per-frame letter scores and
   ``alignment.ctc_viterbi`` the best path through the text's letters (Turkish letters romanised:
   ç→c, ğ→g, ı→i, ö→o, ş→s, ü→u);
3. otherwise nothing is written: the booth estimates the timing from the clip's length (``estimated``).

Why MMS_FA: it is the one openly available CTC aligner that covers Turkish, Arabic and Russian with a
single model, runs on a CPU (a few hundred short clips in minutes) and needs no transcription step, since
the text of every clip is known. It runs only here: torch and torchaudio are installed in the build
environment (``pip install torch torchaudio``), the weights are fetched once into ``TORCH_HOME`` before
the build goes offline, and the pod never runs it (the files travel in the media pack beside the clips).

    python -m onvizit_inference.voice.align_clips --store DIR [--manifest FILE] [--dry-run] [--force]

``--store`` is a filesystem clip store (``<DIR>/<prefix><sha>.mp3``, ``ONVIZIT_CLIP_FS_ROOT``). Each file
written is recorded in the manifest entry as ``alignment: {source, sha256}``. Output is counts and
12-character hash prefixes. Exit 0 when every clip has a file or was left to the estimate, 2 when the
acoustic model is not installed (nothing written).
"""

from __future__ import annotations

import argparse
import json
import subprocess  # noqa: S404 - ffmpeg decodes the clip to 16 kHz mono samples
import sys
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any

from onvizit_inference.clipbuild import (
    UI_PHRASES,
    collect_localized,
    collect_texts,
    load_manifest,
    repo_root,
    save_manifest,
    spoken_items,
)
from onvizit_inference.hashing import sha256_bytes
from onvizit_inference.voice import alignment
from onvizit_inference.voice.spoken import resolve_spoken
from onvizit_inference.voice.storage import FsClipStore, alignment_key, object_key

SAMPLE_RATE = 16_000
MODEL_NAME = "torchaudio.MMS_FA"

#: (16 kHz mono float samples) → (frames x labels log probabilities, ms per frame, label → index, blank).
Emissions = Callable[[list[float]], tuple[list[list[float]], float, Mapping[str, int], int]]


class ModelMissing(Exception):
    """The acoustic model is not installed in this environment."""


def decode(mp3: bytes) -> list[float]:
    """The clip as 16 kHz mono float samples (ffmpeg)."""
    import array

    out = subprocess.run(  # noqa: S603 - fixed argv, no shell
        [  # noqa: S607 - ffmpeg from PATH, as voice/quality.py runs it
            "ffmpeg",
            "-v",
            "error",
            "-i",
            "pipe:0",
            "-ac",
            "1",
            "-ar",
            str(SAMPLE_RATE),
            "-f",
            "f32le",
            "pipe:1",
        ],
        input=mp3,
        capture_output=True,
        check=True,
    ).stdout
    samples = array.array("f")
    samples.frombytes(out[: len(out) - len(out) % 4])
    return samples.tolist()


def mms_emissions() -> Emissions:
    """torchaudio's MMS_FA as an emission function; raises :class:`ModelMissing` without torch."""
    try:
        import torch  # type: ignore[import-not-found]
        import torchaudio  # type: ignore[import-not-found]
    except ImportError as exc:
        raise ModelMissing("torch and torchaudio are not installed") from exc
    bundle = torchaudio.pipelines.MMS_FA
    model = bundle.get_model(with_star=False)
    model.eval()
    labels = {label: i for i, label in enumerate(bundle.get_labels(star=None))}

    def run(samples: list[float]) -> tuple[list[list[float]], float, Mapping[str, int], int]:
        wave = torch.tensor(samples, dtype=torch.float32).unsqueeze(0)
        with torch.inference_mode():
            emission, _ = model(wave)
            emission = torch.log_softmax(emission, dim=-1)
        frames = emission.size(1)
        frame_ms = 1000.0 * len(samples) / SAMPLE_RATE / max(1, frames)
        return emission[0].tolist(), frame_ms, labels, labels.get("-", 0)

    return run


def align_one(text: str, mp3: bytes, emissions: Emissions) -> alignment.CharAlignment:
    samples = decode(mp3)
    log_probs, frame_ms, labels, blank = emissions(samples)
    duration = 1000.0 * len(samples) / SAMPLE_RATE
    return alignment.forced(
        text, log_probs, frame_ms, labels, blank=blank, model=MODEL_NAME, duration_ms=duration
    )


def texts_by_key(packs: Path, languages: list[str]) -> dict[str, str]:
    """Clip key → the spoken text the clip says, for every text clipbuild renders."""
    texts: dict[Any, list[str]] = dict(collect_texts(packs, [UI_PHRASES]))
    texts |= collect_localized(packs, languages)
    return {sha: item.spoken for sha, item in spoken_items(texts, resolve_spoken()).items()}


def run(
    store: FsClipStore,
    manifest: dict[str, Any],
    texts: Mapping[str, str],
    emissions: Emissions | None,
    *,
    dry_run: bool = False,
    force: bool = False,
    log: Callable[[str], None] = print,
) -> dict[str, int]:
    counts = {"provider": 0, "forced": 0, "estimated": 0, "no_text": 0, "no_audio": 0, "failed": 0}
    for sha in sorted(manifest):
        entry = manifest[sha]
        side = store.root / alignment_key(store.prefix, sha)
        clip = store.root / object_key(store.prefix, sha)
        kept = _read(side)
        if kept is not None and (kept.source == "provider" or (kept.source == "forced" and not force)):
            counts[kept.source] += 1
            entry["alignment"] = {"source": kept.source, "sha256": sha256_bytes(side.read_bytes())}
            continue
        text = texts.get(sha)
        if text is None:
            counts["no_text"] += 1
            continue
        if not clip.is_file():
            counts["no_audio"] += 1
            continue
        if emissions is None or dry_run:
            counts["estimated"] += 1
            continue
        try:
            aligned = align_one(text, clip.read_bytes(), emissions)
        except (alignment.AlignmentError, subprocess.CalledProcessError) as exc:
            counts["failed"] += 1
            log(f"{sha[:12]}: left to the estimate ({type(exc).__name__})")
            continue
        body = json.dumps(aligned.as_json(), ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        side.parent.mkdir(parents=True, exist_ok=True)
        side.write_bytes(body)
        entry["alignment"] = {"source": "forced", "sha256": sha256_bytes(body)}
        counts["forced"] += 1
    return counts


def _read(path: Path) -> alignment.CharAlignment | None:
    try:
        return alignment.CharAlignment.from_json(json.loads(path.read_text(encoding="utf-8")))
    except (OSError, ValueError):
        return None


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    root = repo_root()
    p = argparse.ArgumentParser(prog="align_clips", description=__doc__.split("\n\n")[0])
    p.add_argument("--store", type=Path, required=True, help="filesystem clip store root")
    p.add_argument("--prefix", default="clips/")
    p.add_argument("--manifest", type=Path, default=root / "content" / "clips" / "manifest.json")
    p.add_argument("--packs", type=Path, default=root / "content" / "packs")
    p.add_argument("--languages", default="en,ar,ru")
    p.add_argument("--dry-run", action="store_true", help="count what would be aligned, write nothing")
    p.add_argument("--force", action="store_true", help="re-align clips that already have a forced timing")
    return p.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    try:
        emissions = None if args.dry_run else mms_emissions()
    except ModelMissing as exc:
        print(f"align_clips: {exc}; install them in the build environment (nothing written)", file=sys.stderr)
        return 2
    manifest = load_manifest(args.manifest)
    languages = [c.strip() for c in args.languages.split(",") if c.strip()]
    texts = texts_by_key(args.packs, languages)
    store = FsClipStore(args.store, args.prefix)
    counts = run(store, manifest, texts, emissions, dry_run=args.dry_run, force=args.force)
    if not args.dry_run:
        save_manifest(args.manifest, manifest)
    print("align_clips: " + "  ".join(f"{k}: {v}" for k, v in counts.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
