"""Clip build: pre-render every scripted Turkish text to an mp3 clip and record it in the manifest.

Sources: every ``text_tr`` string in content/packs/** (questions, options, help, RED scripts), the
fixed booth phrases in content/phrases/ui_phrases_tr.yaml and any ``--phrases`` files, and the signed,
active overlay lines (RB-22 opening and follow prompts, RB-47 parent and child wordings, RB-46 fixed
context-question lines; ``onvizit_protocols.overlay_texts``). Each text is
normalised with ``onvizit_protocols.to_spoken_tr`` and keyed by sha256 of the normalised text (P11, P12).
``--languages en,ar,ru`` adds the translations (content/packs/i18n/<lang>/ and
content/phrases/ui_phrases_<lang>.yaml), normalised with ``to_spoken(text, lang)`` and keyed by
sha256("<lang>:" + spoken). Missing non-Turkish clips are not an error: the booth falls back to on-demand TTS.

The ElevenLabs account is pay-as-you-go, so the build is explicit about spend:
already-rendered keys are skipped, the character total is printed first, ``--dry-run`` stops there,
and anything that would call ElevenLabs requires ``--yes`` (and stays under ``--max-chars``).

Manifest (content/clips/manifest.json):
``{sha256: {object_key, speaker, provider, voice_id, model_id, voice_settings, settings_sha, bytes,
audio_sha256, master[, alignment]}}``; object_key is relative to the store prefix. ``alignment`` (optional):
``{source, sha256}`` of the clip's letter timing kept next to it as ``<sha>.align.json``
(``voice/alignment.py``): ``provider`` when the provider returned it with the clip (``/with-timestamps``),
``forced`` when ``voice/align_clips.py`` computed it offline; absent, the booth estimates it.
``master`` (owner decision 110, ``voice/quality.py``) is the clip's master: ``{object_key, sha256, format,
sample_rate, bitrate, bytes}``, the best audio the account allows at ``--quality`` (default
``ONVIZIT_TTS_QUALITY``: studio), kept next to
the MP3 playback copy the booth plays (the entry's own object_key and audio_sha256); null for a clip
rendered before masters existed. ``--upgrade`` re-renders the clips whose master is below ``--quality``
(same text, same voice): both copies are replaced together. ``speaker``/``provider`` are the clip's
provenance (owner decision 103, ``onvizit_protocols.voices``): every text this build renders is a line of
the host, so its clips are Viva's (``viva``) in her cloud voice (``cloud``), which must be a female voice
(owner decision 164, ``voices.choose_voice``: a voice the catalogue knows to be male is refused before
anything is sent); Vela's phrases (``dialogue.VELA_PHRASES``) are left out. ``settings_sha`` is the voice
fingerprint (voice, model, output format, seed and the pinned ``voice_settings``, see ``Voice.fingerprint``):
an entry with another fingerprint is stale and is re-rendered, so changed voice settings never reuse old
audio. The key stays sha256(normalised text) (P11).

    python -m onvizit_inference.clipbuild --dry-run
    python -m onvizit_inference.clipbuild --yes
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from collections.abc import Callable, Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx
import yaml
from onvizit_protocols import PackRegistry, voices
from onvizit_protocols.dialogue import VELA_PHRASES
from onvizit_protocols.overlay_texts import signed_overlay_texts
from onvizit_protocols.phrases import load_phrases, phrases_dir_for

from onvizit_inference.config import Settings, load_settings
from onvizit_inference.egress import EgressPolicy, guarded_client, host_of
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.voice import mouth, quality
from onvizit_inference.voice.spoken import SpokenFn, resolve_spoken
from onvizit_inference.voice.storage import ClipStore, FsClipStore, S3ClipStore, object_key
from onvizit_inference.voice.tts import ElevenLabsTts, TtsError, Voice, keep_alignment

# A Turkish text, or (language, text) for a translation.
TextKey = str | tuple[str, str]
DEFAULT_MAX_CHARS = 60000


def repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in here.parents:
        if (parent / "content").is_dir() and (parent / "services").is_dir():
            return parent
    return Path.cwd()


UI_PHRASES = repo_root() / "content" / "phrases" / "ui_phrases_tr.yaml"


#: The pack and phrase fields that are spoken as clips: every ``text_tr`` and, since pack revision 20
#: (sign-off item 7: shown and spoken in a relative's session), the third-person wording of a question
#: (``text_proxy_tr``), and the told confirmations of decision 152 that the booth says when the patient's
#: story already answered a yes/no question (``text_told_tr``, a relative's ``text_told_proxy_tr``).
_SPOKEN_KEYS = frozenset({"text_tr", "text_proxy_tr", "text_told_tr", "text_told_proxy_tr"})
#: Owner decision 202: the told-confirmation fields. On the pod they are said live by Vida in his on-prem
#: voice, so the clip gate (scripts/verify_manifest.py) needs no clip of them there.
TOLD_KEYS = frozenset({"text_told_tr", "text_told_proxy_tr"})


def is_told_source(source: str) -> bool:
    """A source location (``<file>.items[..].text_told_tr``) of a told-confirmation field (decision 202)."""
    return source.rsplit(".", 1)[-1] in TOLD_KEYS


def _walk_text_tr(node: Any, path: str, out: dict[str, list[str]]) -> None:
    if isinstance(node, dict):
        if node.get("template") is True:
            # A template phrase (``{label}`` slots, e.g. told_confirm) is filled in per session and
            # spoken with on-demand TTS; it is never pre-rendered as a clip.
            return
        if node.get("id") in VELA_PHRASES and "text_tr" in node:
            # Vela's lines (owner decisions 103-105) are never the host's cloud clips.
            return
        for key, value in node.items():
            here = f"{path}.{key}" if path else str(key)
            if key in _SPOKEN_KEYS and isinstance(value, str) and value.strip():
                out.setdefault(value, []).append(here)
            else:
                _walk_text_tr(value, here, out)
    elif isinstance(node, list):
        for i, value in enumerate(node):
            _walk_text_tr(value, f"{path}[{i}]", out)


def collect_texts(packs_dir: Path, phrase_files: Iterable[Path]) -> dict[str, list[str]]:
    """text_tr → list of source locations: the packs, the phrase files and, with content/overlays beside
    the packs, the signed and active overlay lines (``overlay:<file>.<key>``, see
    ``onvizit_protocols.overlay_texts``) read through the engine's own loaders and sign-off gates."""
    out: dict[str, list[str]] = {}
    files = sorted([*packs_dir.rglob("*.yaml"), *packs_dir.rglob("*.yml")]) if packs_dir.is_dir() else []
    for path in [*files, *phrase_files]:
        for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")):
            _walk_text_tr(doc, path.name, out)
    if (packs_dir.parent / "overlays").is_dir():
        for text, sources in signed_overlay_texts(PackRegistry.load(packs_dir)).items():
            out.setdefault(text, []).extend(sources)
    return out


# Spoken fields of a translation file (content/packs/i18n/<lang>/<pack>.yaml): the same texts that
# carry ``text_tr`` in the Turkish pack (question, option, clarify template, RED script, told confirmation).
def _walk_translation(doc: dict[str, Any], where: str, out: dict[TextKey, list[str]], lang: str) -> None:
    for item_id, item in (doc.get("items") or {}).items():
        # ``proxy``: the relative's wording (pack revision 20, sign-off item 7), spoken like the question;
        # ``told``/``told_proxy``: the told confirmations (decision 152), spoken like ``text_told_tr``.
        texts = {
            "text": item.get("text"),
            "clarify": item.get("clarify"),
            "proxy": item.get("proxy"),
            "told": item.get("told"),
            "told_proxy": item.get("told_proxy"),
        }
        texts |= {f"options.{code}": text for code, text in (item.get("options") or {}).items()}
        for field_name, text in texts.items():
            if isinstance(text, str) and text.strip():
                out.setdefault((lang, text), []).append(f"{where}.items.{item_id}.{field_name}")
    for sid, text in (doc.get("red_scripts") or {}).items():
        if isinstance(text, str) and text.strip():
            out.setdefault((lang, text), []).append(f"{where}.red_scripts.{sid}")


def collect_localized(packs_dir: Path, languages: Iterable[str]) -> dict[TextKey, list[str]]:
    """(language, text) → sources, for the pack translations and the translated booth phrases."""
    out: dict[TextKey, list[str]] = {}
    for lang in languages:
        if lang == "tr":
            continue
        for path in sorted((packs_dir / "i18n" / lang).glob("*.yaml")):
            _walk_translation(
                yaml.safe_load(path.read_text(encoding="utf-8")), f"{lang}/{path.name}", out, lang
            )
        for phrase in load_phrases(phrases_dir_for(packs_dir), lang).phrases:
            if phrase.template or phrase.id in VELA_PHRASES:
                continue
            out.setdefault((lang, phrase.text), []).append(f"ui_phrases_{lang}.yaml:{phrase.id}")
    return out


@dataclass
class PlanItem:
    sha: str
    spoken: str
    sources: list[str]
    language: str = "tr"


@dataclass
class Plan:
    render: list[PlanItem] = field(default_factory=list)
    present: int = 0
    stale: int = 0  # of ``render``: rendered before, with another voice fingerprint
    upgrade: int = 0  # of ``render``: present, with a master below the quality asked for
    invalid: list[tuple[str, str]] = field(default_factory=list)  # (source, reason)
    orphans: list[str] = field(default_factory=list)

    @property
    def characters(self) -> int:
        return sum(len(i.spoken) for i in self.render)


def spoken_items(
    texts: Mapping[TextKey, list[str]],
    spoken: SpokenFn,
    spoken_for: Callable[[str], SpokenFn] | None = None,
    invalid: list[tuple[str, str]] | None = None,
) -> dict[str, PlanItem]:
    """Clip key → the spoken text it is the clip of (with its sources). Texts that do not normalise go
    to ``invalid`` as (source, reason). Also used by ``voice/align_clips.py`` to find a clip's text."""
    wanted: dict[str, PlanItem] = {}
    for key, sources in texts.items():
        lang, text = key if isinstance(key, tuple) else ("tr", key)
        try:
            fn = spoken if lang == "tr" else (spoken_for or resolve_spoken)(lang)
            normalised = " ".join(fn(text).split())
        except (ValueError, KeyError) as exc:
            if invalid is not None:
                invalid.append((sources[0], f"normaliser_error:{type(exc).__name__}"))
            continue
        if any(ch.isdigit() for ch in normalised):
            if invalid is not None:
                invalid.append((sources[0], "numeral_after_normalisation"))
            continue
        sha = clip_key(normalised, lang)
        if sha in wanted:
            wanted[sha].sources.extend(sources)
            continue
        wanted[sha] = PlanItem(sha, normalised, list(sources), lang)
    return wanted


async def build_plan(
    texts: Mapping[TextKey, list[str]],
    spoken: SpokenFn,
    manifest: dict[str, Any],
    voice: Voice,
    store: ClipStore,
    spoken_for: Callable[[str], SpokenFn] | None = None,
    upgrade_to: str | None = None,
) -> Plan:
    """``upgrade_to``: also re-render present clips whose master is below this quality."""
    plan = Plan()
    wanted = spoken_items(texts, spoken, spoken_for, plan.invalid)
    for sha, item in wanted.items():
        entry = manifest.get(sha)
        fresh = (
            entry
            and entry.get("voice_id") == voice.voice_id
            and entry.get("model_id") == voice.model_id
            and entry.get("settings_sha") == voice.fingerprint
        )
        if fresh and await store.exists(sha) and not below(entry, upgrade_to):
            plan.present += 1
        else:
            plan.stale += bool(entry and not fresh)
            plan.upgrade += bool(fresh)
            plan.render.append(item)
    plan.orphans = sorted(set(manifest) - set(wanted))
    return plan


def below(entry: Mapping[str, Any] | None, wanted: str | None) -> bool:
    """The entry's master is below quality ``wanted`` (no master counts as ``standard``)."""
    if not entry or wanted is None:
        return False
    master = entry.get("master")
    try:
        have = quality.achieved(quality.describe(str(master["format"]))) if master else "standard"
    except ValueError:
        have = "standard"
    return quality.QUALITIES.index(have) < quality.QUALITIES.index(wanted)


def load_manifest(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else {}


def save_manifest(path: Path, manifest: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".json.tmp")
    tmp.write_text(
        json.dumps(dict(sorted(manifest.items())), ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    os.replace(tmp, path)


async def render(
    plan: Plan,
    tts: ElevenLabsTts,
    store: ClipStore,
    voice: Voice,
    manifest: dict[str, Any],
    manifest_path: Path,
    formats: list[str] | None = None,
    to_playback: quality.ToPlayback = quality.ffmpeg_playback,
    timed: bool = False,
) -> int:
    """``formats``: the provider formats to ask for, best first (``quality.ladder``). ``timed``: also ask for
    the provider's letter timing and keep it next to the clip (``<sha>.align.json``, voice/alignment.py)."""
    done = 0
    for item in plan.render:
        timing: dict[str, Any] | None = None
        if timed:
            data, fmt, timing = await tts.synthesize_best_timed(
                item.spoken, voice, item.language, formats or [voice.output_format]
            )
        else:
            data, fmt = await tts.synthesize_best(
                item.spoken, voice, item.language, formats or [voice.output_format]
            )
        described = quality.describe(fmt)
        master = quality.Master(quality.as_file(data, described), described)
        audio = await master.playback(to_playback)
        old = (manifest.get(item.sha) or {}).get("master")
        if master.is_playback:
            master_entry = master.entry(object_key("", item.sha))
        else:
            key = await store.put_master(master.name(item.sha), master.data)
            master_entry = master.entry(key[len(store.prefix) :])
        await store.put(item.sha, audio, voice.fingerprint)
        aligned = await keep_alignment(store, item.sha, item.spoken, timing, voice.model_id)
        if isinstance(old, dict) and old.get("object_key") not in (master_entry["object_key"], None):
            if str(old["object_key"]).startswith("masters/"):
                await store.delete_master(str(old["object_key"]))
        manifest[item.sha] = {
            # Relative to the store's prefix, so one manifest serves every bucket/prefix layout.
            "object_key": object_key("", item.sha),
            # Owner decision 103: the build renders the host's lines in her cloud voice.
            "speaker": "viva",
            "provider": "cloud",
            "voice_id": voice.voice_id,
            "model_id": voice.model_id,
            "voice_settings": voice.request_settings,
            "settings_sha": voice.fingerprint,
            "bytes": len(audio),
            "audio_sha256": sha256_bytes(audio),
            "master": master_entry,
        }
        if aligned:
            body = await store.get_alignment(item.sha)
            if body is not None:
                manifest[item.sha]["alignment"] = {"source": "provider", "sha256": sha256_bytes(body)}
        save_manifest(manifest_path, manifest)  # persist progress clip by clip
        done += 1
        print(f"rendered {done}/{len(plan.render)} {item.sha[:12]} ({len(item.spoken)} chars)")
    return done


async def read_openbao_key(client: httpx.AsyncClient, addr: str, token: str, path: str) -> str:
    """KV v2: ``<mount>/<path>`` → field ``api_key``."""
    mount, _, rest = path.partition("/")
    resp = await client.get(f"{addr.rstrip('/')}/v1/{mount}/data/{rest}", headers={"X-Vault-Token": token})
    resp.raise_for_status()
    return str(resp.json()["data"]["data"]["api_key"])


def make_store(settings: Settings) -> ClipStore:
    if settings.clip_store == "s3":
        import boto3

        client = boto3.client(
            "s3", region_name=settings.s3_region, endpoint_url=settings.s3_endpoint_url or None
        )
        return S3ClipStore(client, settings.clip_bucket, settings.clip_prefix)
    return FsClipStore(settings.clip_fs_root, settings.clip_prefix)


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    root = repo_root()
    p = argparse.ArgumentParser(prog="onvizit-clipbuild", description=__doc__.split("\n\n")[0])
    p.add_argument("--packs", type=Path, default=root / "content" / "packs")
    p.add_argument("--phrases", type=Path, action="append", default=[], help="extra phrase YAML files")
    p.add_argument("--manifest", type=Path, default=root / "content" / "clips" / "manifest.json")
    p.add_argument(
        "--dry-run", action="store_true", help="print the plan and character total, render nothing"
    )
    p.add_argument("--yes", action="store_true", help="confirm ElevenLabs spend")
    p.add_argument("--max-chars", type=int, default=DEFAULT_MAX_CHARS)
    p.add_argument("--prune", action="store_true", help="drop manifest entries no longer referenced")
    p.add_argument(
        "--languages",
        default="",
        help="also render these translations, e.g. en,ar,ru (default: Turkish only)",
    )
    p.add_argument(
        "--quality",
        choices=quality.QUALITIES,
        default=None,
        help="quality of each clip's master (default ONVIZIT_TTS_QUALITY); the playback copy stays MP3",
    )
    p.add_argument("--upgrade", action="store_true", help="re-render clips whose master is below --quality")
    p.add_argument(
        "--no-timestamps",
        action="store_true",
        help="do not ask for the letter timing of each clip (default: ONVIZIT_TTS_TIMESTAMPS)",
    )
    p.add_argument("--openbao-path", default=os.environ.get("ONVIZIT_ELEVENLABS_OPENBAO_PATH", ""))
    p.add_argument(
        "--mouth",
        type=Path,
        default=None,
        help="also write each clip's mouth envelope (<sha>.json, voice/mouth.py) to this folder; no spend",
    )
    return p.parse_args(argv)


async def build_mouths(manifest: Mapping[str, Any], store: ClipStore, out: Path) -> tuple[int, int, int]:
    """The mouth envelope of every clip of the manifest that is in the store (voice/mouth.py): the booth opens
    the character's mouth with the voice of a line that has no lip-synced video. Returns (written, current,
    not in the store)."""
    found: list[tuple[str, bytes]] = []
    missing = 0
    for sha in sorted(manifest):
        data = await store.get(sha)
        if data is None:
            missing += 1
        else:
            found.append((sha, data))
    written, kept = await mouth.build(found, out)
    return written, kept, missing


async def run(
    args: argparse.Namespace,
    settings: Settings,
    *,
    spoken: SpokenFn | None = None,
    store: ClipStore | None = None,
    spoken_for: Callable[[str], SpokenFn] | None = None,
    to_playback: quality.ToPlayback = quality.ffmpeg_playback,
) -> int:
    spoken = spoken or resolve_spoken()
    voice = Voice.from_settings(settings)
    try:
        # Owner decision 164: every clip this build renders is Viva's, so its voice is a female one.
        voices.choose_voice("viva", "cloud", voice.voice_id)
    except voices.VoiceSexError as exc:
        print(f"refused: {exc}", file=sys.stderr)
        return 2
    store = store or make_store(settings)
    texts: dict[TextKey, list[str]] = dict(collect_texts(args.packs, [UI_PHRASES, *args.phrases]))
    languages = [c.strip() for c in getattr(args, "languages", "").split(",") if c.strip()]
    texts |= collect_localized(args.packs, languages)
    manifest = load_manifest(args.manifest)
    wanted = getattr(args, "quality", None) or settings.tts_quality
    formats = quality.ladder(wanted, quality.parse_formats(settings.tts_quality_formats))
    upgrade_to = wanted if getattr(args, "upgrade", False) else None
    plan = await build_plan(texts, spoken, manifest, voice, store, spoken_for, upgrade_to)
    print(
        f"texts: {len(texts)}  present: {plan.present}  "
        f"to render: {len(plan.render)}  orphans: {len(plan.orphans)}"
    )
    print(f"voice: {voice.voice_id}  model: {voice.model_id}  seed: {voice.seed}")
    print(f"voice settings: {json.dumps(voice.settings.as_json())}  fingerprint: {voice.fingerprint}")
    print(f"master quality: {wanted} ({', '.join(formats)})")
    if plan.upgrade:
        print(f"to re-render at a higher quality (same text and voice): {plan.upgrade}")
    if plan.stale:
        print(f"stale (rendered with other voice settings, to re-render): {plan.stale}")
    print(f"characters to send to ElevenLabs: {plan.characters}")
    for source, reason in plan.invalid:
        print(f"INVALID {source}: {reason}", file=sys.stderr)
    if plan.invalid:
        return 3
    if args.prune and plan.orphans:
        for sha in plan.orphans:
            manifest.pop(sha, None)
        if not args.dry_run:
            save_manifest(args.manifest, manifest)
        print(f"pruned {len(plan.orphans)} orphan entries")
    out_mouth = getattr(args, "mouth", None)
    if args.dry_run or not plan.render:
        if out_mouth is not None and not args.dry_run:
            print(
                "mouth envelopes: {} written, {} current, {} clips not in the store".format(
                    *await build_mouths(manifest, store, out_mouth)
                )
            )
        return 0
    if plan.characters > args.max_chars:
        print(f"refusing: {plan.characters} characters exceeds --max-chars {args.max_chars}", file=sys.stderr)
        return 4
    if not args.yes:
        print("re-run with --yes to render (this spends ElevenLabs characters)", file=sys.stderr)
        return 2
    policy = EgressPolicy.from_settings(settings)
    vault_addr = os.environ.get("VAULT_ADDR", "")
    if vault_addr:
        policy.allow_dynamic(host_of(vault_addr))
    async with guarded_client(policy, timeout=60.0) as client:
        key = settings.elevenlabs_api_key
        if not key and args.openbao_path and vault_addr:
            key = await read_openbao_key(
                client, vault_addr, os.environ.get("VAULT_TOKEN", ""), args.openbao_path
            )
        tts = ElevenLabsTts(client, settings.elevenlabs_base_url, key)
        try:
            timed = settings.tts_timestamps and not getattr(args, "no_timestamps", False)
            count = await render(
                plan, tts, store, voice, manifest, args.manifest, formats, to_playback, timed=timed
            )
        except TtsError as exc:
            print(f"render stopped: {exc.code} (progress saved to manifest)", file=sys.stderr)
            return 5
    print(f"rendered {count} clips; manifest: {args.manifest}")
    if out_mouth is not None:
        print(
            "mouth envelopes: {} written, {} current, {} clips not in the store".format(
                *await build_mouths(manifest, store, out_mouth)
            )
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    settings = load_settings()
    return asyncio.run(run(args, settings))


if __name__ == "__main__":
    raise SystemExit(main())
