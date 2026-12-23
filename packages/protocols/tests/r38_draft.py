"""Pack revision 38 is a DRAFT pending the owner's sign-off (test_signoff_r38): the reconciliation of the
signed revisions 31 and 33, which were drafted apart. Its pack hashes are listed under *Pending re-signoff*
in SIGNOFF.md and the packs both revisions edited are one version step on. The tests of the signed
revisions accept exactly that, and nothing else."""

from __future__ import annotations

import re

from conftest import REPO_PACKS

SIGNOFF = REPO_PACKS / "SIGNOFF.md"

#: The packs both revision 31 and revision 33 edited: their revision-38 version (one step on).
VERSIONS = {
    "common": "0.1.18",
    "common_cocuk": "0.1.9",
    "dahiliye": "0.1.13",
    "enfeksiyon_hastaliklari": "0.1.6",
    "fiziksel_tip_rehabilitasyon": "0.1.3",
    "pediatri": "0.1.4",
    "uroloji": "0.1.14",
}

#: Revision 31's split dehydration items: their told confirmations are re-drafted for the owner
#: (docs/review/signoff-r38.md) and not in the packs, so a told "yes" gets the generic told check.
TOLD_PENDING = frozenset({"child_dehydration", "child_dry_mouth"})


def pending_hashes() -> set[tuple[str, str]]:
    text = SIGNOFF.read_text(encoding="utf-8")
    table = text.split("## Pending re-signoff", 1)[1].split("## Revisions", 1)[0]
    return set(re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \| pending \|$", table, re.M))


def signed_or_pending(dept: str, digest: str, signed: set[tuple[str, str]]) -> bool:
    """The hash is signed, or it is the revision-38 draft awaiting sign-off."""
    return (dept, digest) in signed or (dept, digest) in pending_hashes()


def version(name: str, signed: str) -> str:
    """The version a pack has now: revision 38's for the packs it edited, else the signed one."""
    return VERSIONS.get(name, signed)
