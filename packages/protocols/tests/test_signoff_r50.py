"""Clinical sign-off revision 50 (C-FLOW v1.0.1, 2026-12-29): the harm-word tables and the 8 decision tables
that carry the patient's own first-person self-harm cues.

Recorded by C-FLOW on the instruction relayed by the orchestrator, not signed by C-FLOW or C-MED:

* the first-person table, signed by the clinical owner (content sha256 ``2cecd54c…d319``);
* the relative's table, signed as drafted (note sha256 ``5b9ed525…e9fb``) with owner ruling (B) for its scope
  and harm-to-others guard;
* the 8 decision tables (versions moved, each ``signoff`` record the one signed before): the five-cue row
  unchanged, psikiyatri's signed guard; the story-only second row listed separately as placement per C-MED
  ruling (a), no phrase change.

No pack changed. The en/ar/ru drafts of the relative's wording stay pending.
"""

from __future__ import annotations

import hashlib

import yaml
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry, handover
from onvizit_protocols.decision_model import alert_rows, load_tables
from onvizit_protocols.signoff import read_signoff_record

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
DECISION = REPO_PACKS.parent / "decision"
HARM = DECISION / "harm_words"
SECTION = "## Harm-word tables and decision tables — revision 50 (C-FLOW v1.0.1, 2026-12-29)"
FIRST_PERSON = "2cecd54c8108d5312a4edcb313aa4f22203e1f427052cdebcbd3ef7edd23d319"
RELATIVE_NOTE = "5b9ed52516828ab205b00084e0a0010dd8df797bd8cf9ea0783b09fb7d3ae9fb"
#: Old → new version of each decision table revision 50 records.
TABLE_VERSIONS = {
    "endokrinoloji": ("0.1.2", "0.1.3"),
    "fiziksel_tip_rehabilitasyon": ("0.1.2", "0.1.3"),
    "genel": ("0.1.1", "0.1.2"),
    "hematoloji": ("0.1.2", "0.1.3"),
    "nefroloji": ("0.1.2", "0.1.3"),
    "plastik_cerrahi": ("0.1.1", "0.1.2"),
    "psikiyatri": ("0.1.2", "0.1.3"),
    "romatoloji": ("0.1.2", "0.1.3"),
}


def _text() -> str:
    return SIGNOFF.read_text(encoding="utf-8")


def _section() -> str:
    text = _text()
    start = text.index(SECTION)
    return text[start : text.index("\n## ", start + 1)]


def _sha(path) -> str:  # type: ignore[no-untyped-def]
    return hashlib.sha256(path.read_bytes()).hexdigest()


def test_revision_50_row_states_the_source_honestly() -> None:
    (row,) = [line for line in _text().splitlines() if line.startswith("| 50 |")]
    assert "Signed by the clinical owner 2026-12-29, relayed by the orchestrator" in row
    assert "owner ruling (B), 2026-12-29, relayed" in row
    assert "recorded by C-FLOW, not signed by C-FLOW or C-MED" in row
    assert "placement per C-MED ruling (a), 2026-12-29; no phrase change" in row
    assert "no pack changed" in row
    read_signoff_record(SIGNOFF)  # the record parses


def test_the_harm_word_tables_are_recorded_with_their_signed_sources() -> None:
    section = _section()
    fp, rel = HARM / "firstperson_selfharm.yaml", HARM / "proxy_selfharm.yaml"
    assert f"`content/decision/harm_words/firstperson_selfharm.yaml` (sha256\n`{_sha(fp)}`)" in section
    assert "signed by the clinical owner 2026-12-29, relayed by the orchestrator; content sha256" in section
    assert FIRST_PERSON in section
    assert f"`content/decision/harm_words/proxy_selfharm.yaml` (sha256\n`{_sha(rel)}`)" in section
    assert RELATIVE_NOTE in section and "owner ruling (B), 2026-12-29, relayed" in section
    assert "not signed by C-FLOW or C-MED" in section
    assert FIRST_PERSON in fp.read_text(encoding="utf-8") and RELATIVE_NOTE in rel.read_text(encoding="utf-8")


def test_each_decision_table_is_listed_with_its_old_and_new_version_and_hash() -> None:
    section = _section()
    for name, (old, new) in TABLE_VERSIONS.items():
        path = DECISION / f"{name}.yaml"
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert data["version"] == new and data["status"] == "signed", name
        assert f"| `content/decision/{name}.yaml` | {old} → {new} | `{_sha(path)}` |" in section, name
        assert data["signoff"]["revision"] != 50, name  # the record signed before stays
    listed = {line.split("`")[1] for line in section.splitlines() if line.startswith("| `content/decision/")}
    assert listed == {f"content/decision/{n}.yaml" for n in TABLE_VERSIONS}


def test_the_story_only_row_is_listed_separately_as_placement() -> None:
    section = _section()
    signed, placement = section.split("**Placement per C-MED ruling (a), 2026-12-29; no phrase change", 1)
    assert "not part of the owner's" in placement.split("\n\n", 1)[0].replace("\n", " ")
    assert "reader: false" not in signed and "reader: false" in placement
    tables = load_tables(DECISION)
    fp = yaml.safe_load((HARM / "firstperson_selfharm.yaml").read_text(encoding="utf-8"))
    signed_cues = sorted(c.rstrip("*") for c in fp["items"]["self_harm_thoughts"]["cues"])
    for name in TABLE_VERSIONS:
        first, second = alert_rows(tables[name], "self_harm_thoughts")
        assert first.reader and not second.reader, name
        cues = sorted(" ".join(c) for row in (first, second) for c in row.cues)
        assert cues == signed_cues, name  # word for word the signed document's 49 cues


def test_psikiyatris_guard_is_the_signed_documents() -> None:
    fp = yaml.safe_load((HARM / "firstperson_selfharm.yaml").read_text(encoding="utf-8"))
    (row,) = alert_rows(load_tables(DECISION)["psikiyatri"], "harm_to_others")
    assert tuple(row.not_after) == tuple(fp["items"]["harm_to_others"]["not_after"]) == ("kendimi", "kendini")


def test_no_pack_changed_and_nothing_unsigned_went_in() -> None:
    """Revision 50 records tables only. The pack hashes of the relative's Turkish wording are signed with
    revisions 44 to 47 (C-MED gate and revision 45 signed, 2026-12-30); only the en/ar/ru drafts stay under
    Pending re-signoff; drafts 3 and 4 (child forms, handover texts) have their own signed sections."""
    text = _text()
    pending = text.split("## Pending re-signoff", 1)[1].split("## Revisions", 1)[0]
    reg = PackRegistry.load(REPO_PACKS)
    signed = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    assert f"\n| `dahiliye` | `{reg.pack_hash('dahiliye')}` |\n" in signed
    assert reg.pack_hash("dahiliye") not in pending and "| pending |" not in pending
    # C-MED ruling 2026-12-29: draft 4 (handover and «Dikkat» texts) is signed, recorded on its own.
    assert "Sıradaki soruyu hastanın kendisine" not in pending and "Yakını bilmediğini" not in pending
    assert "## Handover, «Dikkat» lines and the relative's questions (C-MED draft 4, 2026-12-29)" in text
    # C-MED ruling 2026-12-29: draft 3 (child forms, child_colour to the parent) is signed, on its own.
    assert "child_face_swelling" not in pending and "child_colour" not in pending
    assert "## Paediatric child forms and child_colour (C-MED draft 3, 2026-12-29)" in text
    assert "i18n_drafts/proxy.yaml" in pending
    section = _section()
    assert reg.pack_hash("dahiliye") not in section and "| pending |" not in section


#: C-MED draft 4, signed 2026-12-29: the sha256 of exactly the Turkish words signed (SIGNOFF.md, its section).
DRAFT4_TEXT_SHA256 = {
    "HANDOVER_TEXT_TR": "f4c487ff97aae3a5f76cff3175cc5630ac49ba8019c48c593a3a5db190e76d28",
    "ACCEPT_TR": "5fd2c718659de166d4908d64c755aff4c0968aa6850679973418912901e4253f",
    "DECLINE_TR": "e30b84f29671c335316ce48a5e071e948c794c9cac9b6e063a300f83f560c6ed",
    "RETURN_TEXT_TR": "65cbc5dc22578b26c743a8831c95f9ed2e6bf1b56fa41b517a2c406dbadcdd37",
    "_UNASKED_TR": "83c8634b7d909af0d3d5d0de62425af12f95312e5e018812117bac9733432715",
    "_UNKNOWN_TR": "c1de975b44430d4d5aa884f0b218e00a5f0fbf26b49110612e6d54f639777172",
}


def test_the_draft_4_texts_are_the_signed_words() -> None:
    """A changed handover or «Dikkat» text no longer matches its signed hash, which is also in SIGNOFF.md."""
    text = _text()
    for name, digest in DRAFT4_TEXT_SHA256.items():
        assert hashlib.sha256(getattr(handover, name).encode("utf-8")).hexdigest() == digest, name
        assert digest in text, name
