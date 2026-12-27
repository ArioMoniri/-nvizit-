"""The decision-table hashes listed under *Pending re-signoff* of ``content/packs/SIGNOFF.md`` as an UNSIGNED
draft (edited, awaiting the clinical owner's sign-off). A signed-revision test accepts such a hash in place of
its signed one: the table's signed state stays the hash recorded in its revision, and nothing here signs."""

from __future__ import annotations

import re

from conftest import REPO_PACKS

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
DRAFT = "**UNSIGNED DRAFT"


def pending_section() -> str:
    text = SIGNOFF.read_text(encoding="utf-8")
    return text.split("## Pending re-signoff", 1)[1].split("## Revisions", 1)[0].strip()


def pending_table_hashes() -> dict[str, str]:
    """``{table name: sha256}`` of the unsigned draft entries; empty when the section is "None."."""
    section = pending_section()
    if not section.startswith(DRAFT) or "NOT signed" not in section.split("\n", 1)[0]:
        return {}
    return dict(
        re.findall(r"`content/decision/([a-z_]+)\.yaml` v[0-9.]+ \(sha256 `([0-9a-f]{64})`\)", section)
    )
