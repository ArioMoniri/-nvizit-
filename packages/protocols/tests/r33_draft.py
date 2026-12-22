"""Pack revision 33 is a DRAFT pending the owner's sign-off (test_signoff_r33): its pack hashes are listed
under *Pending re-signoff* in SIGNOFF.md, its pack versions are one step on, and its decision tables carry new
alert rows. The tests of the signed revisions accept exactly that, and nothing else."""

from __future__ import annotations

import re
from pathlib import Path

from conftest import REPO_PACKS

SIGNOFF = REPO_PACKS / "SIGNOFF.md"


def pending_hashes() -> set[tuple[str, str]]:
    text = SIGNOFF.read_text(encoding="utf-8")
    table = text.split("## Pending re-signoff", 1)[1].split("## Revisions", 1)[0]
    return set(re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \| pending \|$", table, re.M))


def signed_or_pending(dept: str, digest: str, signed: set[tuple[str, str]]) -> bool:
    """The hash is signed, or it is the revision-33 draft awaiting sign-off."""
    return (dept, digest) in signed or (dept, digest) in pending_hashes()


def draft_file(path: Path) -> bool:
    """A pack or decision table that revision 33 changed (its draft header)."""
    text = path.read_text(encoding="utf-8")
    return (
        "revision 33 (DRAFT" in text or "Pack revision 33 (DRAFT" in text or "pack revision 33, DRAFT" in text
    )


def bumped(have: str, want: str) -> bool:
    """``have`` is ``want`` or the one revision-33 step after it."""
    a, b = (tuple(int(x) for x in v.split(".")) for v in (have, want))
    return a == b or (a[:2] == b[:2] and a[2] == b[2] + 1)
