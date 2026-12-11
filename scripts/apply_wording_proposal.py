#!/usr/bin/env python3
"""Apply a reviewed wording proposal (docs/review/wording-proposal-*.yaml) to content/packs.

Default is a dry run: the proposal is applied to a temporary copy of content/packs, every pack is
compiled, and the report lists what would change and the new pack hashes. Nothing in the repository
is written. ``--apply`` writes the same result into the repository. Run it only after the clinical
owner has approved the proposal; it never signs anything.

What ``--apply`` changes, following the sign-off procedure in content/packs/SIGNOFF.md (the same
steps revisions 3 and 4 took):

1. each ``current`` text is replaced by ``proposed`` in place (comments and layout are kept); the
   script refuses when a ``current`` no longer matches the pack (stale proposal) or when the edit
   would change anything other than that one string;
2. the ``version`` of every changed pack file is bumped (patch: 0.1.0 -> 0.1.1);
3. SIGNOFF.md: the next revision number gets a row marked **pending, not signed**, the *Status*
   section says which revision is pending, and every department whose ``PackRegistry.pack_hash``
   is no longer in *Signed pack hashes* is listed under *Pending re-signoff* (``| pack | sha | pending |``,
   read by ``onvizit_protocols.signoff.read_signoff_record``). Production refuses pending packs;
4. docs/review/pack-wording-2026-12.md is marked "awaiting clinical re-signoff" (the CI check for
   pending packs reads that file).

Not done here, and listed in the report: the en/ar/ru translations of a changed pack become stale
(their ``source_sha256`` no longer matches) and need re-translation and sign-off; new clips need
rendering (clipbuild) after sign-off.

Proposal format (one entry per text)::

    entries:
      - {pack: common, item: severity, field: text_tr, current: "...", proposed: "...", risk: none}

``field`` is one of ``text_tr``, ``help_tr``, ``label_tr``, ``option:<code>`` (an item's option),
``clarify`` (the clarify template of ``item``), ``red_script`` (``item`` is the script id),
``triage_text`` (``item`` is GREEN, YELLOW or RED) or ``section_title``/``module_title``/``group_title``.
An entry with ``status: rejected`` is skipped; ``--skip-review`` also skips ``risk: review`` entries.
"""

from __future__ import annotations

import argparse
import copy
import re
import shutil
import sys
import tempfile
import textwrap
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROPOSAL = ROOT / "docs" / "review" / "wording-proposal-2026-12.yaml"
RED_OPENING = "Lütfen hemen görevliye haber verin"
REVIEW_DOC = Path("docs") / "review" / "pack-wording-2026-12.md"
PENDING_MARK = "awaiting clinical re-signoff"


class ProposalError(ValueError):
    """The proposal does not apply cleanly (stale text, unknown target, unsafe wording)."""


@dataclass(frozen=True)
class Entry:
    pack: str
    item: str
    field: str
    current: str
    proposed: str
    risk: str = "none"
    status: str = "proposed"

    @property
    def where(self) -> str:
        return f"{self.pack}:{self.item}:{self.field}"


@dataclass
class Report:
    changed: dict[str, list[Entry]] = field(default_factory=dict)
    skipped: list[Entry] = field(default_factory=list)
    hashes: dict[str, str] = field(default_factory=dict)
    pending: dict[str, str] = field(default_factory=dict)
    stale_translations: list[str] = field(default_factory=list)
    revision: int = 0


# ------------------------------------------------------------------------------------ proposal
def load_proposal(path: Path) -> list[Entry]:
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    if not isinstance(doc, dict) or not isinstance(doc.get("entries"), list):
        raise ProposalError(f"{path}: no entries list")
    entries = []
    for raw in doc["entries"]:
        try:
            entries.append(
                Entry(
                    pack=str(raw["pack"]),
                    item=str(raw["item"]),
                    field=str(raw["field"]),
                    current=str(raw["current"]),
                    proposed=str(raw["proposed"]),
                    risk=str(raw.get("risk", "none")),
                    status=str(raw.get("status", "proposed")),
                )
            )
        except KeyError as exc:
            raise ProposalError(f"{path}: entry without {exc}: {raw!r}") from exc
    seen: set[str] = set()
    for e in entries:
        if e.where in seen:
            raise ProposalError(f"{e.where}: listed twice")
        seen.add(e.where)
    return entries


def wording_problems(e: Entry) -> list[str]:
    """Rules every proposed text must meet (pack authoring rules and TTS rules)."""
    text = e.proposed
    out = []
    if not text.strip() or text != text.strip():
        out.append("empty or padded text")
    if '"' in text or "\\" in text or "\n" in text:
        out.append("quote, backslash or newline")
    if re.search(r"[0-9]", text):
        out.append("digits (write numbers as words)")
    if re.search(r"[()/\[\]]", text):
        out.append("parentheses or slash")
    if not e.field.startswith("option:") and text.count("?") > 1:
        out.append("more than one question")
    if (e.field == "red_script" or (e.field == "triage_text" and e.item == "RED")) and not text.startswith(
        RED_OPENING
    ):
        out.append(f"must start with '{RED_OPENING}'")
    return [f"{e.where}: {p}" for p in out]


# ------------------------------------------------------------------------- semantic addressing
def _find(rows: list[dict[str, Any]], key: str, value: str, where: str) -> dict[str, Any]:
    for row in rows or []:
        if row.get(key) == value:
            return row
    raise ProposalError(f"{where}: not found in the pack")


def target(doc: dict[str, Any], e: Entry) -> tuple[dict[str, Any], str]:
    """(mapping, key) holding the text an entry addresses."""
    f = e.field
    if f in {"text_tr", "help_tr", "label_tr"}:
        return _find(doc.get("items", []), "id", e.item, e.where), f
    if f.startswith("option:"):
        item = _find(doc.get("items", []), "id", e.item, e.where)
        return _find(item.get("options", []), "code", f.split(":", 1)[1], e.where), "text_tr"
    if f == "clarify":
        return _find(doc.get("clarify_templates", []), "item_id", e.item, e.where), "text_tr"
    if f == "red_script":
        return _find(doc.get("red_scripts", []), "id", e.item, e.where), "text_tr"
    if f == "triage_text":
        texts = doc.get("triage_texts") or {}
        if e.item not in texts:
            raise ProposalError(f"{e.where}: not found in the pack")
        return texts, e.item
    titles = {"section_title": "sections", "module_title": "modules", "group_title": "groups"}
    if f in titles:
        return _find(doc.get(titles[f], []), "id", e.item, e.where), "title_tr"
    raise ProposalError(f"{e.where}: unknown field")


def _anchor(e: Entry) -> re.Pattern[str]:
    item = re.escape(e.item)
    if e.field == "clarify":
        return re.compile(rf"^\s*- item_id: {item}\s*$", re.M)
    if e.field == "triage_text":
        return re.compile(rf"^\s*{item}:", re.M)
    if e.field.endswith("_title"):
        return re.compile(rf"\{{id: {item},", re.M)
    return re.compile(rf"^\s*- id: {item}\s*$", re.M)


def replace_text(raw: str, e: Entry) -> str:
    """Replace the quoted ``current`` of ``e`` in the YAML source, keeping comments and layout."""
    quoted = f'"{e.current}"'
    count = raw.count(quoted)
    if count == 0:
        raise ProposalError(f"{e.where}: current text not found in the file")
    if count == 1:
        pos = raw.index(quoted)
    else:
        anchor = _anchor(e).search(raw)
        if anchor is None:
            raise ProposalError(f"{e.where}: anchor not found in the file")
        pos = raw.find(quoted, anchor.start())
        if pos < 0:
            raise ProposalError(f"{e.where}: current text not found after its anchor")
    return raw[:pos] + f'"{e.proposed}"' + raw[pos + len(quoted) :]


def bump_version(raw: str) -> str:
    m = re.search(r'^version: "(\d+)\.(\d+)\.(\d+)"$', raw, re.M)
    if m is None:
        raise ProposalError("pack without a version line")
    major, minor, patch = (int(x) for x in m.groups())
    return raw[: m.start()] + f'version: "{major}.{minor}.{patch + 1}"' + raw[m.end() :]


def apply_to_file(path: Path, entries: list[Entry]) -> None:
    """Apply entries to one pack file; refuse unless only the addressed strings changed."""
    raw = path.read_text(encoding="utf-8")
    before = yaml.safe_load(raw)
    expected = copy.deepcopy(before)
    for e in entries:
        mapping, key = target(before, e)
        if mapping[key] != e.current:
            raise ProposalError(f"{e.where}: stale, the pack says {mapping[key]!r}")
        exp_map, _ = target(expected, e)
        exp_map[key] = e.proposed
        raw = replace_text(raw, e)
    raw = bump_version(raw)
    major, minor, patch = (int(x) for x in str(before["version"]).split("."))
    expected["version"] = f"{major}.{minor}.{patch + 1}"
    if yaml.safe_load(raw) != expected:
        raise ProposalError(f"{path.name}: the edit changed more than the proposed texts")
    path.write_text(raw, encoding="utf-8")


# ---------------------------------------------------------------------------------- SIGNOFF.md
def _section_bounds(lines: list[str], title: str) -> tuple[int, int]:
    start = next((i for i, ln in enumerate(lines) if ln.strip().lower() == f"## {title}".lower()), None)
    if start is None:
        raise ProposalError(f"SIGNOFF.md: no '## {title}' section")
    end = next((i for i in range(start + 1, len(lines)) if lines[i].startswith("## ")), len(lines))
    return start, end


def next_revision(text: str) -> int:
    lines = text.splitlines()
    start, end = _section_bounds(lines, "Revisions")
    numbers = [int(m.group(1)) for ln in lines[start:end] if (m := re.match(r"^\| (\d+) \|", ln))]
    return max(numbers, default=0) + 1


def update_signoff(text: str, pending: dict[str, str], revision: int, change: str) -> str:
    """Pending rows, a pending revision row and a status note, as for revisions 3 and 4."""
    lines = text.splitlines()
    # Pending re-signoff: one row per department whose hash is not signed (older pending rows replaced).
    start, end = _section_bounds(lines, "Pending re-signoff")
    body = lines[start + 1 : end]
    row = re.compile(r"^\| `([a-z_]+)` \| `[0-9a-f]{64}` \|")
    keep_rows = [ln for ln in body if (m := row.match(ln)) and m.group(1) not in pending]
    rows = sorted(keep_rows + [f"| `{code}` | `{sha}` | pending |" for code, sha in pending.items()])
    prose = [ln for ln in body if ln.strip() and not ln.startswith("|") and ln.strip() != "None."]
    new_body = ["", "| Pack | SHA-256 | Status |", "| --- | --- | --- |", *rows, ""]
    if prose:
        new_body += [*prose, ""]
    lines[start + 1 : end] = new_body
    # Revisions: add the pending row once.
    start, end = _section_bounds(lines, "Revisions")
    if not any(re.match(rf"^\| {revision} \|", ln) for ln in lines[start:end]):
        last = max(i for i in range(start, end) if lines[i].startswith("|"))
        lines.insert(last + 1, f"| {revision} | {change} | **pending, not signed** |")
    # Status: say which revision is pending.
    start, end = _section_bounds(lines, "Status")
    note = f"**Pending re-signoff (revision {revision}).**"
    if not any(note in ln for ln in lines[start:end]):
        paragraph = (
            f"{note} {change}. The packs carry the *pending* hashes below, which nobody has signed yet. "
            "Production refuses to start while any shipped pack hash is not in the signed table; staging "
            "and dev start and log a warning."
        )
        lines[start + 1 : start + 1] = ["", *textwrap.wrap(paragraph, width=110, break_on_hyphens=False)]
    return "\n".join(lines) + "\n"


def mark_review_doc(path: Path, revision: int, proposal: str) -> None:
    if not path.is_file():
        raise ProposalError(f"{path}: missing (CI reads it while packs are pending)")
    text = path.read_text(encoding="utf-8")
    if PENDING_MARK in text:
        return
    lines = text.splitlines()
    note = f"**Revision {revision} ({proposal}): {PENDING_MARK}.**"
    lines[1:1] = ["", note]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")


# ------------------------------------------------------------------------------------- driver
def _registry(packs: Path) -> Any:
    from onvizit_protocols import PackRegistry

    return PackRegistry.load(packs)


def run(
    root: Path,
    proposal: Path,
    *,
    apply: bool = False,
    skip_review: bool = False,
    registry_loader: Callable[[Path], Any] = _registry,
) -> Report:
    from onvizit_protocols.signoff import read_signoff_record

    entries = load_proposal(proposal)
    problems = [p for e in entries for p in wording_problems(e)]
    if problems:
        raise ProposalError("unsafe wording:\n" + "\n".join(problems))
    report = Report()
    chosen: list[Entry] = []
    for e in entries:
        if e.status == "rejected" or (skip_review and e.risk == "review") or e.current == e.proposed:
            report.skipped.append(e)
        else:
            chosen.append(e)
    packs = root / "content" / "packs"
    for e in chosen:
        report.changed.setdefault(e.pack, []).append(e)
    unknown = sorted(p for p in report.changed if not (packs / f"{p}.yaml").is_file())
    if unknown:
        raise ProposalError(f"unknown packs: {', '.join(unknown)}")
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp) / "packs"
        shutil.copytree(packs, work)
        for pack, items in sorted(report.changed.items()):
            apply_to_file(work / f"{pack}.yaml", items)
        registry = registry_loader(work)  # compiles and validates every pack
        report.hashes = {d.code: registry.pack_hash(d.code) for d in registry.departments()}
        record = read_signoff_record(packs / "SIGNOFF.md")
        report.pending = {
            code: sha
            for code, sha in report.hashes.items()
            if sha not in record.signed.get(code, frozenset())
        }
        signoff_text = (packs / "SIGNOFF.md").read_text(encoding="utf-8")
        report.revision = next_revision(signoff_text)
        for lang_dir in sorted((packs / "i18n").glob("*")):
            report.stale_translations += [
                f"{lang_dir.name}/{p}.yaml"
                for p in sorted(report.changed)
                if (lang_dir / f"{p}.yaml").is_file()
            ]
        if apply and report.changed:
            for pack in sorted(report.changed):
                shutil.copyfile(work / f"{pack}.yaml", packs / f"{pack}.yaml")
            change = (
                f"Patient wording made more natural for speech (see docs/review/{proposal.stem}.md); "
                "no rule, id, option code or number changed"
            )
            (packs / "SIGNOFF.md").write_text(
                update_signoff(signoff_text, report.pending, report.revision, change), encoding="utf-8"
            )
            mark_review_doc(root / REVIEW_DOC, report.revision, f"docs/review/{proposal.stem}.md")
    return report


def render(report: Report, *, applied: bool) -> str:
    out = ["APPLIED" if applied else "DRY RUN (nothing written; use --apply after clinical approval)"]
    total = sum(len(v) for v in report.changed.values())
    out.append(f"{total} text(s) in {len(report.changed)} pack file(s); {len(report.skipped)} skipped")
    for pack, items in sorted(report.changed.items()):
        out.append(f"  {pack}.yaml: {len(items)} text(s), version patch bump")
        for e in items:
            out.append(f"    {e.item} {e.field} [{e.risk}]")
            out.append(f"      - {e.current}")
            out.append(f"      + {e.proposed}")
    out.append(
        f"SIGNOFF.md revision {report.revision}: {len(report.pending)} pack hash(es) pending re-signoff"
    )
    for code, sha in sorted(report.pending.items()):
        out.append(f"  {code} {sha}")
    if report.stale_translations:
        out.append("Translations that become stale (re-translate and re-sign before serving):")
        out += [f"  content/packs/i18n/{t}" for t in report.stale_translations]
    out.append("After sign-off: render the new clips (clipbuild) and regenerate the normalise_tr lexicon.")
    return "\n".join(out)


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0] if __doc__ else None)
    p.add_argument("--proposal", type=Path, default=DEFAULT_PROPOSAL)
    p.add_argument("--root", type=Path, default=ROOT, help="repository root (default: this checkout)")
    p.add_argument("--apply", action="store_true", help="write the packs and SIGNOFF.md (default: dry run)")
    p.add_argument("--skip-review", action="store_true", help="leave out entries with risk: review")
    args = p.parse_args(argv)
    try:
        report = run(args.root, args.proposal, apply=args.apply, skip_review=args.skip_review)
    except ProposalError as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    print(render(report, applied=args.apply))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
