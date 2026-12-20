"""Resolve every merge-conflict hunk in the given files by keeping both sides: ours, then theirs.

For CHANGELOG.md, where two branches add bullets to the same section. Usage:
    python3 scripts/ops/changelog_union.py CHANGELOG.md
"""

import sys
from pathlib import Path


def union(text: str) -> str:
    out: list[str] = []
    mode: str | None = None
    for line in text.splitlines(keepends=True):
        if line.startswith("<<<<<<< "):
            mode = "ours"
            continue
        if mode and line.startswith("||||||| "):
            mode = "base"
            continue
        if mode and line.startswith("======="):
            mode = "theirs"
            continue
        if mode and line.startswith(">>>>>>> "):
            mode = None
            continue
        if mode != "base":
            out.append(line)
    return "".join(out)


if __name__ == "__main__":
    for name in sys.argv[1:]:
        path = Path(name)
        path.write_text(union(path.read_text(encoding="utf-8")), encoding="utf-8")
