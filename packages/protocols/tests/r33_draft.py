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
    """A pack or decision table that revision 33 changed (its header names revision 33, pending sign-off)."""
    text = path.read_text(encoding="utf-8")
    return "revision 33" in text and "pending" in text and "sign-off" in text


def bumped(have: str, want: str) -> bool:
    """``have`` is ``want`` or the one revision-33 step after it."""
    a, b = (tuple(int(x) for x in v.split(".")) for v in (have, want))
    return a == b or (a[:2] == b[:2] and a[2] == b[2] + 1)


#: The yes/no items revision 33 adds (decision 155, on-site rounds; test_signoff_r33).
NEW_YES_NO = frozenset(
    {
        "sudden_vision_double", "sudden_breathless_onset", "hernia_incarcerated", "priapism",
        "sudden_hearing_loss", "penetrating_eye_injury", "retinal_detachment_signs", "shoulder_tip_pain",
        "child_face_swelling", "child_colour", "child_green_vomit", "child_testicular_pain",
        "child_ingestion",
        "self_harm_act", "skin_spreading_painful", "rising_pain_after_injury", "open_fracture", "hypo_now",
        "dialysis_missed", "sickle_crisis", "mscc_symptoms", "gca_visual", "aaa_pain", "on_dialysis",
        "low_immunity", "sickle_cell", "single_kidney",
    }
)  # fmt: skip
