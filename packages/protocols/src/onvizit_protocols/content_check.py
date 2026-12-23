"""The content a service reads at run time, loaded once at start: the lexicons and, when given, the packs.

On the pod a lane that reads a lexicon (extraction's body sites, the medicine and allergy readers) failed
with an HTTP 500 when the file was not where the process looked for it. Each service runs this at start and
logs what it cannot read; ``onvizitctl health`` runs it with each process's own environment, from another
working directory, and fails with ``content_unreadable``.

    python -I -m onvizit_protocols.content_check [--packs DIR] [--json]

Exit 0 when everything loads, 1 otherwise. Names files and error classes only.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Problem:
    file: str  # the file (or folder) name, relative to its content folder
    error: str  # the error class


def check(packs_dir: str | Path | None = None, lexicon_dir: str | Path | None = None) -> list[Problem]:
    """Every lexicon (and the packs, when ``packs_dir`` is given) loaded and validated, as the lanes
    load them; the problems, empty when all is readable."""
    from onvizit_protocols import body_sites, medicine_clarify, medicines

    problems: list[Problem] = []
    root = Path(lexicon_dir) if lexicon_dir is not None else medicines.default_lexicon_dir()
    if not root.is_dir():
        return [Problem("lexicon/", "FileNotFoundError")]
    lexicons = None
    try:
        lexicons = medicines.load_lexicons(root)
    except Exception as exc:  # noqa: BLE001 - every failure is reported, by class
        problems.append(Problem("lexicon/medicines_tr.yaml", type(exc).__name__))
    try:
        body_sites.load_body_sites(root / "body_sites_tr.yaml")
    except Exception as exc:  # noqa: BLE001
        problems.append(Problem("lexicon/body_sites_tr.yaml", type(exc).__name__))
    if lexicons is not None and (root / "medicine_checks_tr.yaml").is_file():
        try:
            medicine_clarify.load_checks(lexicons, root)
        except Exception as exc:  # noqa: BLE001
            problems.append(Problem("lexicon/medicine_checks_tr.yaml", type(exc).__name__))
    if packs_dir is not None:
        from onvizit_protocols import PackRegistry

        try:
            PackRegistry.load(Path(packs_dir))
        except Exception as exc:  # noqa: BLE001
            problems.append(Problem("packs/", type(exc).__name__))
    return problems


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="content_check", description=__doc__.split("\n\n")[0])
    parser.add_argument("--packs", help="also load the packs of this folder (default ONVIZIT_PACKS_DIR)")
    parser.add_argument("--no-packs", action="store_true", help="the lexicons only")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    packs = None if args.no_packs else (args.packs or os.environ.get("ONVIZIT_PACKS_DIR") or None)
    problems = check(packs)
    if args.json:
        doc = {"ok": not problems, "problems": [{"file": p.file, "error": p.error} for p in problems]}
        sys.stdout.write(json.dumps(doc) + "\n")
    else:
        for p in problems:
            sys.stdout.write(f"content_unreadable {p.file} {p.error}\n")
        if not problems:
            sys.stdout.write("content: ok\n")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
