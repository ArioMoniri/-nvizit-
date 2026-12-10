"""SIGNOFF.md parsing: signed, pending and unsigned pack wording."""

from __future__ import annotations

from pathlib import Path

from onvizit_protocols.signoff import read_signoff_record, wording_status

A, B, C = "a" * 64, "b" * 64, "c" * 64
RECORD = f"""# Clinical sign-off

## Signed pack hashes

| Pack | SHA-256 |
| --- | --- |
| `kardiyoloji` | `{A}` |

## Pending re-signoff

| Pack | SHA-256 | Status |
| --- | --- | --- |
| `kardiyoloji` | `{B}` | pending |

## Revisions

| `noise` | `{C}` |
"""


def test_signed_pending_and_unsigned(tmp_path: Path) -> None:
    path = tmp_path / "SIGNOFF.md"
    path.write_text(RECORD, encoding="utf-8")
    record = read_signoff_record(path)
    assert record.signed == {"kardiyoloji": frozenset({A})}
    assert record.pending == {"kardiyoloji": frozenset({B})}
    assert wording_status({"kardiyoloji": A}, record) == {"kardiyoloji": "signed"}
    assert wording_status({"kardiyoloji": B}, record) == {"kardiyoloji": "pending"}
    assert wording_status({"kardiyoloji": C, "noise": C}, record) == {
        "kardiyoloji": "unsigned",
        "noise": "unsigned",
    }


def test_missing_record_signs_nothing(tmp_path: Path) -> None:
    record = read_signoff_record(tmp_path / "nope.md")
    assert wording_status({"genel": A}, record) == {"genel": "unsigned"}
