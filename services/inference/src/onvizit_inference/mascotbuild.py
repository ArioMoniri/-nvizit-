"""Mascot build: plan and render one lip-synced video per fixed signed line, and keep the video index.

Sources are the same texts as the audio build (``clipbuild``). A line is planned only when it is a fixed
signed line (never an option label, a template with per-session slots, a follow-up phrased at run time or
the patient story) and has an approved audio clip rendered with the configured voice. Each line is tagged
with an expression by rule, keyed (``mascot.keys.video_key``) and skipped when the index already has it.

Spend is explicit. The plan is always printed first: count, seconds and estimated credits. ``--dry-run``
stops there and spends nothing. Anything else needs ``--yes`` and a ``--max-credits`` ceiling, an approval
record for the character revision, and the approved base frame at the configured path. The only generator
in this repository is the dry-run one, which makes no call and costs nothing.

    python -m onvizit_inference.mascotbuild --dry-run
    python -m onvizit_inference.mascotbuild --dry-run --stage 1
    python -m onvizit_inference.mascotbuild --check

Output names hashes and classes only, never the wording of a line.
"""

from __future__ import annotations

import argparse
import asyncio
import html
import json
import os
import sys
from collections import Counter
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from onvizit_inference.clipbuild import UI_PHRASES, load_manifest, repo_root
from onvizit_inference.config import Settings, load_settings
from onvizit_inference.hashing import clip_key, sha256_bytes
from onvizit_inference.mascot import keys, manifest, qc
from onvizit_inference.mascot.generator import (
    DryRunGenerator,
    MascotJob,
    MascotVideoGenerator,
    await_result,
    estimate_credits,
)
from onvizit_inference.mascot.lines import Line, collect_lines, eligible, expression_of, line_class
from onvizit_inference.voice.spoken import SpokenFn, resolve_spoken
from onvizit_inference.voice.storage import object_key
from onvizit_inference.voice.tts import Voice

LANGUAGE = "tr"
RATE = 1.0  # baked into the audio; the booth changes speed at play time
SPEAKING = "speaking"
# Planning figures for the estimate only; the ceiling is what limits a run.
DEFAULT_CREDITS_PER_SECOND = 3.6
DEFAULT_RETAKE_FACTOR = 1.1
STAGE_CLASSES = {1: ("phrase", "red_script"), 2: ("clarify_template",), 3: ()}
RENDER_CLASSES = ("phrase", "red_script", "clarify_template", "question")
GENERATORS = {"dry-run": DryRunGenerator}
DEFAULT_INDEX = repo_root() / "assets" / "mascot" / "video_manifest.json"


def clip_seconds(size: int, output_format: str) -> float:
    """Length of a constant-bitrate clip from its size, e.g. ``mp3_44100_128`` is 128 kbit/s."""
    codec, _, rest = output_format.partition("_")
    kbps = rest.rpartition("_")[2]
    if codec != "mp3" or not kbps.isdigit() or not int(kbps):
        raise ValueError(f"cannot tell the bitrate of {output_format}")
    return size * 8 / (int(kbps) * 1000)


@dataclass(frozen=True)
class PlanLine:
    text: str  # for the local contact sheet only; never printed
    text_sha256: str
    klass: str
    expression: str
    video_key: str
    seconds: float
    audio_sha256: str


@dataclass
class Plan:
    render: list[PlanLine] = field(default_factory=list)
    total: int = 0
    not_eligible: int = 0
    not_selected: int = 0
    no_audio: int = 0
    present: int = 0

    @property
    def seconds(self) -> float:
        return sum(i.seconds for i in self.render)


def top_questions(frequency: Mapping[str, Any], candidates: set[str], top: int) -> set[str]:
    """The ``top`` most often served question hashes (content hashes only, from simulator runs)."""
    ranked = sorted((h for h in frequency if h in candidates), key=lambda h: (-int(frequency[h]), h))
    return set(ranked[:top])


def build_plan(
    lines: Mapping[str, Line],
    spoken: SpokenFn,
    audio: Mapping[str, Any],
    voice: Voice,
    indexes: list[manifest.Index],
    *,
    character_rev: str,
    classes: tuple[str, ...] = RENDER_CLASSES,
    stage: int | None = None,
    frequency: Mapping[str, Any] | None = None,
    top: int = 100,
    allow_stub: bool = False,
) -> Plan:
    """``allow_stub`` counts dry-run generator output as present. Only a rehearsal render may set it: an
    estimate, and a run with any other generator, plan every line that has no real clip."""
    plan = Plan()
    wanted: dict[str, tuple[Line, str]] = {}
    for line in lines.values():
        try:
            normalised = " ".join(spoken(line.text).split())
        except (ValueError, KeyError):
            normalised = ""
        if not normalised or any(ch.isdigit() for ch in normalised):
            plan.total += 1
            plan.no_audio += 1  # the audio build reports the reason; no clip, so no video
            continue
        sha = clip_key(normalised, LANGUAGE)
        if sha in wanted:
            wanted[sha][0].sources.extend(line.sources)
        else:
            wanted[sha] = (Line(line.text, list(line.sources)), sha)
    plan.total += len(wanted)
    questions = {
        sha for sha, (line, _) in wanted.items() if eligible(line) and line_class(line) == "question"
    }
    frequent = top_questions(frequency or {}, questions, top)
    for sha, (line, _) in wanted.items():
        if not eligible(line):
            plan.not_eligible += 1
            continue
        klass = line_class(line)
        if stage is None:
            selected = klass in classes
        elif klass == "question":
            selected = (stage == 2 and sha in frequent) or (stage == 3 and sha not in frequent)
        else:
            selected = klass in STAGE_CLASSES[stage]
        if not selected:
            plan.not_selected += 1
            continue
        entry = audio.get(sha)
        if not isinstance(entry, dict) or entry.get("settings_sha") != voice.fingerprint:
            plan.no_audio += 1
            continue
        fields = dict(
            text_sha256=sha,
            language=LANGUAGE,
            voice_fingerprint=voice.fingerprint,
            rate=RATE,
            state=SPEAKING,
            expression=expression_of(line),
            character_rev=character_rev,
        )
        if manifest.lookup(indexes, allow_stub=allow_stub, **fields):
            plan.present += 1
            continue
        plan.render.append(
            PlanLine(
                text=line.text,
                text_sha256=sha,
                klass=klass,
                expression=fields["expression"],
                video_key=keys.video_key(**fields),
                seconds=clip_seconds(int(entry.get("bytes") or 0), voice.output_format),
                audio_sha256=str(entry.get("audio_sha256") or ""),
            )
        )
    plan.render.sort(key=lambda i: (RENDER_CLASSES.index(i.klass), i.video_key))
    return plan


def approval_problem(record_path: Path, character_rev: str, base_frame: Path | None) -> str | None:
    """Why this character revision may not be rendered, or None when it is approved and the configured
    base frame is the approved image."""
    record: dict[str, Any] = {}
    if record_path.is_file():
        record = (json.loads(record_path.read_text(encoding="utf-8")).get("revisions") or {}).get(
            character_rev
        ) or {}
    if not record.get("base_frame_sha256") or not record.get("approved_by_role"):
        return f"no approval record for character revision {character_rev} in {record_path}"
    if base_frame is None:
        return "no base frame configured (--base-frame or ONVIZIT_MASCOT_BASE_FRAME)"
    if not base_frame.is_file():
        return f"base frame not found: {base_frame}"
    if sha256_bytes(base_frame.read_bytes()) != record["base_frame_sha256"]:
        return "the configured base frame is not the approved one (sha256 differs from the approval record)"
    return None


def contact_sheet(rev: str, rendered: list[tuple[PlanLine, dict[str, Any]]]) -> str:
    """A local page with every new clip, for a human to flag a wrong expression before the index is
    committed. It shows signed wording, so it stays next to the files and is not printed or logged."""
    rows = []
    for item, entry in rendered:
        src = html.escape(entry["object_key"].removeprefix(f"{keys.PREFIX}{rev}/"))
        rows.append(
            f'<figure><video src="{src}" controls muted playsinline width="240"></video>'
            f"<figcaption><b>{html.escape(item.expression)}</b> · {html.escape(item.klass)} · "
            f"<code>{item.text_sha256[:12]}</code><br>{html.escape(item.text)}</figcaption></figure>"
        )
    return (
        '<!doctype html><html lang="tr"><meta charset="utf-8">'
        f"<title>Mascot contact sheet {html.escape(rev)}</title>"
        "<style>body{font:14px sans-serif;display:flex;flex-wrap:wrap;gap:16px}"
        "figure{margin:0;width:240px}</style>\n" + "\n".join(rows) + "\n</html>\n"
    )


def _write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


async def render(
    plan: Plan,
    generator: MascotVideoGenerator,
    index: manifest.Index,
    args: argparse.Namespace,
    settings: Settings,
    voice: Voice,
) -> int:
    rev, out = args.character_rev, args.out
    clip_root = Path(settings.clip_fs_root)
    spent = 0.0
    rendered: list[tuple[PlanLine, dict[str, Any]]] = []
    rejected: list[tuple[PlanLine, list[str]]] = []
    stopped = False
    for item in plan.render:
        job = MascotJob(
            video_key=item.video_key,
            expression=item.expression,
            state=SPEAKING,
            plate_path=out / keys.plate_object_key(rev, item.expression),
            audio_path=clip_root / object_key(settings.clip_prefix, item.text_sha256),
            audio_sha256=item.audio_sha256,
            audio_ms=round(item.seconds * 1000),
        )
        if generator.needs_inputs and not (job.plate_path.is_file() and job.audio_path.is_file()):
            rejected.append((item, ["missing_input"]))
            continue
        reasons: list[str] = []
        for _attempt in range(2):  # one retake, then a human looks
            cost = generator.quote(item.seconds)
            if spent + cost > args.max_credits:
                stopped = True
                break
            spent += cost
            result = await await_result(
                generator, await generator.submit(job), max_polls=args.max_polls, sleep_s=args.poll_seconds
            )
            reasons = qc.check(result, job)
            if not reasons:
                assert result.video is not None and result.duration_ms is not None  # qc passed
                key, entry = manifest.make_entry(
                    text_sha256=item.text_sha256,
                    language=LANGUAGE,
                    voice_fingerprint=voice.fingerprint,
                    rate=RATE,
                    state=SPEAKING,
                    expression=item.expression,
                    character_rev=rev,
                    audio_sha256=item.audio_sha256,
                    video=result.video,
                    duration_ms=result.duration_ms,
                    generator_profile=generator.profile,
                )
                _write(out / entry["object_key"], result.video)
                index["clips"][key] = entry
                manifest.save_index(args.index, index)  # persist progress clip by clip
                rendered.append((item, entry))
                print(f"rendered {len(rendered)}/{len(plan.render)} {key[:12]} {item.expression}")
                break
        if stopped:
            print(
                f"stopping: the next clip would pass --max-credits {args.max_credits:g} "
                f"(spent about {spent:g}; progress saved)",
                file=sys.stderr,
            )
            break
        if reasons:
            rejected.append((item, reasons))
    if rendered:
        sheet = out / keys.PREFIX / rev / "contact-sheet.html"
        _write(sheet, contact_sheet(rev, rendered).encode("utf-8"))
        print(f"contact sheet: {sheet}")
    for item, reasons in rejected:
        print(f"REJECTED {item.video_key[:12]} {item.klass}: {','.join(reasons)}", file=sys.stderr)
    print(f"rendered {len(rendered)} clips, rejected {len(rejected)}; credits spent: {spent:g}")
    return 4 if stopped else 5 if rejected else 0


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    root = repo_root()
    env = os.environ.get
    p = argparse.ArgumentParser(prog="onvizit-mascotbuild", description=__doc__.split("\n\n")[0])
    p.add_argument("--packs", type=Path, default=root / "content" / "packs")
    p.add_argument("--booth-phrases", type=Path, default=UI_PHRASES)
    p.add_argument("--phrases", type=Path, action="append", default=[], help="extra phrase YAML files")
    p.add_argument("--audio-manifest", type=Path, default=root / "content" / "clips" / "manifest.json")
    p.add_argument("--index", type=Path, default=DEFAULT_INDEX)
    p.add_argument("--approval", type=Path, default=root / "assets" / "mascot" / "approval.json")
    p.add_argument(
        "--base-frame",
        type=Path,
        default=Path(env("ONVIZIT_MASCOT_BASE_FRAME", "")) if env("ONVIZIT_MASCOT_BASE_FRAME") else None,
        help="the approved base frame image (not kept in the repository)",
    )
    p.add_argument(
        "--out",
        type=Path,
        default=Path(env("ONVIZIT_MASCOT_ROOT", "")) if env("ONVIZIT_MASCOT_ROOT") else None,
        help="mascot file root; files go under <out>/mascot/<rev>/",
    )
    p.add_argument("--character-rev", default="m1")
    p.add_argument("--dry-run", action="store_true", help="print count, seconds and credits; render nothing")
    p.add_argument("--yes", action="store_true", help="confirm the spend")
    p.add_argument("--max-credits", type=float, default=None, help="ceiling for this run; no default")
    p.add_argument("--credits-per-second", type=float, default=DEFAULT_CREDITS_PER_SECOND)
    p.add_argument("--retake-factor", type=float, default=DEFAULT_RETAKE_FACTOR)
    p.add_argument("--stage", type=int, choices=sorted(STAGE_CLASSES), default=None)
    p.add_argument("--classes", default=",".join(RENDER_CLASSES), help="line classes to plan")
    p.add_argument(
        "--top", type=int, default=100, help="stage 2 takes this many of the most frequent questions"
    )
    p.add_argument("--frequency", type=Path, default=None, help="JSON {text hash: times served}")
    p.add_argument("--generator", choices=sorted(GENERATORS), default="dry-run")
    p.add_argument(
        "--check", action="store_true", help="verify the index against files and the clip manifest"
    )
    p.add_argument("--max-polls", type=int, default=120)
    p.add_argument("--poll-seconds", type=float, default=2.0)
    return p.parse_args(argv)


async def run(
    args: argparse.Namespace,
    settings: Settings,
    *,
    spoken: SpokenFn | None = None,
    generator: MascotVideoGenerator | None = None,
) -> int:
    voice = Voice.from_settings(settings)
    audio = load_manifest(args.audio_manifest)
    index = manifest.load_index(args.index, args.character_rev)
    if args.check:
        if args.out is None:
            print("--check needs --out or ONVIZIT_MASCOT_ROOT", file=sys.stderr)
            return 2
        problems = manifest.check_index(index, audio, args.out)
        for problem in problems:
            print(f"INDEX {problem}", file=sys.stderr)
        for gap in manifest.character_gaps(index):
            print(f"note: {gap}")
        print(f"index: {len(index.get('clips') or {})} clips, {len(problems)} problems")
        return 1 if problems else 0
    classes = tuple(c.strip() for c in args.classes.split(",") if c.strip())
    unknown = set(classes) - set(RENDER_CLASSES)
    if unknown:
        print(f"unknown class: {','.join(sorted(unknown))}", file=sys.stderr)
        return 2
    lines = collect_lines(args.packs, [args.booth_phrases, *args.phrases])
    frequency = json.loads(args.frequency.read_text(encoding="utf-8")) if args.frequency else {}
    generator = generator or GENERATORS[args.generator]()
    rehearsal = generator.profile == manifest.STUB_PROFILE
    plan = build_plan(
        lines,
        spoken or resolve_spoken(),
        audio,
        voice,
        [index],
        character_rev=args.character_rev,
        classes=classes,
        stage=args.stage,
        frequency=frequency,
        top=args.top,
        allow_stub=rehearsal and not args.dry_run,
    )
    credits = estimate_credits(
        plan.seconds, per_second=args.credits_per_second, retake_factor=args.retake_factor
    )
    print(
        f"texts: {plan.total}  not rendered as video: {plan.not_eligible}  "
        f"not selected: {plan.not_selected}  without approved audio: {plan.no_audio}  "
        f"present: {plan.present}  to render: {len(plan.render)}"
    )
    print(
        f"character: {args.character_rev}  voice fingerprint: {voice.fingerprint}  "
        f"rate: {keys.format_rate(RATE)}"
    )
    by_class = Counter(i.klass for i in plan.render)
    by_expression = Counter(i.expression for i in plan.render)
    print("by class: " + (", ".join(f"{k} {v}" for k, v in sorted(by_class.items())) or "none"))
    print("by expression: " + (", ".join(f"{k} {v}" for k, v in sorted(by_expression.items())) or "none"))
    print(f"seconds to render: {plan.seconds:.1f}")
    print(
        f"estimated credits: {credits} "
        f"({args.credits_per_second:g} per second, retakes x{args.retake_factor:g}; planning figures)"
    )
    if args.dry_run:
        print("dry run: nothing rendered, nothing spent")
        return 0
    if not plan.render:
        return 0
    if not args.yes:
        print("re-run with --yes and --max-credits N to render (this can spend credits)", file=sys.stderr)
        return 2
    if args.max_credits is None:
        print("refusing: a run needs a --max-credits ceiling", file=sys.stderr)
        return 2
    if args.out is None:
        print("refusing: set --out or ONVIZIT_MASCOT_ROOT", file=sys.stderr)
        return 2
    if rehearsal and args.index.resolve() == DEFAULT_INDEX.resolve():
        print(
            "refusing: the dry-run generator does not write to the repository index; give a scratch --index",
            file=sys.stderr,
        )
        return 2
    if credits > args.max_credits:
        print(f"refusing: {credits} credits exceeds --max-credits {args.max_credits:g}", file=sys.stderr)
        return 4
    problem = approval_problem(args.approval, args.character_rev, args.base_frame)
    if problem:
        print(f"refusing: {problem}", file=sys.stderr)
        return 6
    return await render(plan, generator, index, args, settings, voice)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)
    return asyncio.run(run(args, load_settings()))


if __name__ == "__main__":
    raise SystemExit(main())
