"""Clinical sign-off revision 51 (C-FLOW v1.0.1 re-ask lexicon, 2026-12-29): four decision tables.

Recorded by C-FLOW on the instruction relayed by the orchestrator via C-MED, not signed by C-FLOW or C-MED:
the clinical owner signed the lexicon proposal "Sign as drafted" on 2026-12-29 (signing note sha256
``970412bc…5b8``) and ruled "Leave it" on gogus_hastaliklari «nefesim kesil» (that table unchanged).

* ``beyin_cerrahisi`` and ``noroloji``: the one-sided numbness row for ``sudden_one_side_weakness``;
* ``dahiliye``, ``kardiyoloji`` and ``noroloji``: the signed gogus_hastaliklari cue "nefes alamiyor" for
  ``breathless_at_rest``.

The files are byte for byte the signed ones (C-MED ruling: no version, ``status`` or ``signoff`` line
changed), so each table keeps its version and the ``signoff`` record signed before. No pack changed.
"""

from __future__ import annotations

import hashlib

import yaml
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.decision_model import alert_rows, load_tables, validate_table
from onvizit_protocols.signoff import read_signoff_record

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
DECISION = REPO_PACKS.parent / "decision"
SECTION = "## Decision tables — revision 51 (C-FLOW v1.0.1 re-ask lexicon, 2026-12-29)"
NOTE = "970412bc8be6c4c5364bf39eda80afc246fcf8fdbf685dde92e737ca427155b8"
#: Each table revision 51 records: its version (unchanged) and its signed content sha256 (= its file sha256).
R51_TABLE_HASHES = {
    "beyin_cerrahisi": ("0.1.2", "8e3d38da34a64eb64d3b36d3356b3de082eb321b4be8cec3300def57e65c0e1f"),
    "dahiliye": ("0.1.7", "3bebbb91d3c622d1701c732f134e96c15a18e65408cdea3b5f84125c98b6891c"),
    "kardiyoloji": ("0.1.6", "d70672931020e41aa8ab7dac78a184a3057eaccbab54e4bbf36dd8ab2197b0c9"),
    "noroloji": ("0.1.5", "0c8cf4a85185ab439bca052519f906522b8ad1d8d81a4667128e9031c059bf5d"),
}
#: The last signed file each replaces, and the revision whose ``signoff`` record the table still carries.
REPLACES = {
    "beyin_cerrahisi": ("87e6693026ee4b75a183a7aa360a7a78bed22b066e517d9f1e03919991c592d4", 16),
    "dahiliye": ("11a009429f221e4252c907e8d9500bdd8d8c9e61f050926e785f2664fe33c8fb", 22),
    "kardiyoloji": ("8eee8bf6c96204e2ce193f1672ee9e07e119dad64261a7f407b848c69819a987", 18),
    "noroloji": ("5045d80c1d83c87fb16eb3876d7e31bd4d0979a93a6a46cf2f4fad7da7ce5d03", 33),
}
NUMBNESS = sorted(
    f"{part} {verb}"
    for part in ("kolum", "bacagim", "yuzum")
    for verb in ("uyustu", "uyusuyor", "uyusuyo", "uyusmus", "uyusuk")
) + sorted(f"{part} uyusma" for part in ("kolumda", "bacagimda", "yuzumde"))
BREATH = "breathless_at_rest"
BREATH_TABLES = ("dahiliye", "kardiyoloji", "noroloji")
NUMBNESS_TABLES = ("beyin_cerrahisi", "noroloji")


def _text() -> str:
    return SIGNOFF.read_text(encoding="utf-8")


def _section() -> str:
    text = _text()
    start = text.index(SECTION)
    return text[start : text.index("\n## ", start + 1)]


def _sha(name: str) -> str:
    return hashlib.sha256((DECISION / f"{name}.yaml").read_bytes()).hexdigest()


def test_revision_51_row_states_the_source_honestly() -> None:
    (row,) = [line for line in _text().splitlines() if line.startswith("| 51 |")]
    assert (
        'Signed by the clinical owner 2026-12-29 ("Sign as drafted"), relayed by the orchestrator via C-MED; '
        f"signing note sha256 `{NOTE}`" in row
    )
    assert "recorded by C-FLOW, not signed by C-FLOW or C-MED" in row
    assert 'owner ruling "Leave it" (gogus_hastaliklari «nefesim kesil»), 2026-12-29, relayed' in row
    assert "no pack changed" in row and "For v1.0.1 only" in row
    read_signoff_record(SIGNOFF)  # the record parses


def test_the_section_states_the_source_and_the_ruling() -> None:
    section = " ".join(_section().split())
    assert (
        'Signed by the clinical owner 2026-12-29 ("Sign as drafted"), relayed by the orchestrator via C-MED; '
        f"signing note sha256 `{NOTE}`" in section
    )
    assert "Recorded by C-FLOW on that instruction; not signed by C-FLOW or C-MED." in section
    assert 'Owner ruling "Leave it" (gogus_hastaliklari «nefesim kesil»), 2026-12-29, relayed.' in section
    assert "No change to `content/decision/gogus_hastaliklari.yaml`." in section
    assert "The note's known gaps are accepted by the owner." in section


def test_each_table_is_byte_for_byte_the_signed_file_with_its_record_unchanged() -> None:
    section = _section()
    for name, (version, digest) in R51_TABLE_HASHES.items():
        assert _sha(name) == digest, name  # the signed content hash is the file hash
        data = yaml.safe_load((DECISION / f"{name}.yaml").read_text(encoding="utf-8"))
        old, revision = REPLACES[name]
        assert data["version"] == version and data["status"] == "signed", name
        assert data["signoff"]["revision"] == revision, name  # the record signed before stays
        listing = f"| `content/decision/{name}.yaml` | {version} (unchanged) | `{digest}` |"
        assert f"{listing} `{old}` (revision {revision}) |" in section, name
    listed = {line.split("`")[1] for line in section.splitlines() if line.startswith("| `content/decision/")}
    assert listed == {f"content/decision/{n}.yaml" for n in R51_TABLE_HASHES}


def test_the_signed_rows() -> None:
    tables = load_tables(DECISION)
    reg = PackRegistry.load(REPO_PACKS)
    for name in BREATH_TABLES:
        rows = [r for r in alert_rows(tables[name], BREATH) if r.items == (BREATH,)]
        assert [[" ".join(c) for c in r.cues] for r in rows] == [["nefes alamiyor"]], name
    for name in NUMBNESS_TABLES:
        rows = [
            r
            for r in alert_rows(tables[name], "sudden_one_side_weakness")
            if any(" ".join(c) == "kolum uyustu" for c in r.cues)
        ]
        assert len(rows) == 1 and rows[0].items == ("sudden_one_side_weakness",), name
        assert sorted(" ".join(c) for c in rows[0].cues) == sorted(NUMBNESS), name
    for name in R51_TABLE_HASHES:
        assert validate_table(tables[name], reg.pack(name)) == [], name
    for name in R51_TABLE_HASHES:  # "nefesim kesil" is in no alert row of these tables
        for row in yaml.safe_load((DECISION / f"{name}.yaml").read_text(encoding="utf-8"))["alerts"]:
            assert not any("nefesim kesil" in cue for cue in row["cues"]), name


def test_gogus_hastaliklari_keeps_its_signed_nefesim_kesil_cue() -> None:
    """Owner ruling "Leave it": the signed row is kept, over-reading accepted."""
    (row,) = [
        r
        for r in alert_rows(load_tables(DECISION)["gogus_hastaliklari"], "breathless_at_rest")
        if any(" ".join(c) == "nefesim kesil" for c in r.cues)
    ]
    signed = ["nefes alamiyor", "nefesim kesil", "boguluyor", "otururken nefes"]
    assert [" ".join(c) for c in row.cues] == signed


def test_nothing_is_pending_and_no_pack_changed() -> None:
    text = _text()
    pending = text.split("## Pending re-signoff", 1)[1].split("## Revisions", 1)[0].strip()
    # Merged with proxy-child (revision 50, C-FLOW v1.0.1): Pending may hold another revision's items (the
    # relative's en/ar/ru drafts), never anything of revision 51: no mention, no table, no table hash.
    assert "revision 51" not in pending.lower()
    assert all(f"content/decision/{name}.yaml" not in pending for name in R51_TABLE_HASHES)
    assert all(digest not in pending for _version, digest in R51_TABLE_HASHES.values())
    assert "UNSIGNED DRAFT" not in pending
    reg = PackRegistry.load(REPO_PACKS)
    section = _section()
    signed = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    for name in R51_TABLE_HASHES:
        # Each pack signed (a row of the signed table, never a pending row); revision 51 changed no pack.
        assert f"\n| `{name}` | `{reg.pack_hash(name)}` |\n" in signed, name
        assert reg.pack_hash(name) not in pending, name
        assert reg.pack_hash(name) not in section, name
