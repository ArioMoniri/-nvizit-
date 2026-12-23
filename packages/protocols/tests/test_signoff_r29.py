"""Clinical sign-off revision 29 (owner decision 130, 2026-12-22, clinician role; sim review r29,
docs/review/signoff-r29.md), the pack side.

- S2: the eight YELLOW rules raised by an unanswered red flag carry the staff line
  ``staff_note_tr: "Yanıtlanmadı: {yanitlar}"`` (the shorter option), in every pack file that has them; no
  rule's ``when`` or level changed; each edited pack's version is bumped and its en/ar/ru translations are
  re-pinned with no translated text changed. The rendered line is tested through the staff view in
  ``services/api/tests/test_signoff_r29_api.py``.
- S1 is a booth switch (``booth_service.R29_TOLD_INJURY_KEPT``), tested in
  ``services/api/tests/test_r29_flow.py``.
- L1 and the read-back line were not signed: no reader word and no patient-facing line was added.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_signoff_r33 import CURRENT_VERSIONS as R33_VERSIONS

from onvizit_protocols import PackRegistry
from onvizit_protocols.i18n import source_sha256

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
NOTE = "Yanıtlanmadı: {yanitlar}"
DEPARTMENTS_WITH_UNKNOWN_RULE = (
    "beyin_cerrahisi",
    "dahiliye",
    "dermatoloji",
    "dis_hekimligi",
    "endokrinoloji",
    "enfeksiyon_hastaliklari",
    "gastroenteroloji",
    "genel_cerrahi",
    "gogus_hastaliklari",
    "goz_hastaliklari",
    "kadin_dogum",
    "kalp_damar_cerrahisi",
    "kardiyoloji",
    "kulak_burun_bogaz",
    "noroloji",
    "ortopedi",
    "tibbi_onkoloji",
    "uroloji",
)
#: pack file -> (rule, version before revision 29, version of revision 29)
EDITED: dict[str, tuple[str, str, str]] = {
    "beyin_cerrahisi": ("y_red_flag_unknown", "0.1.5", "0.1.6"),
    "dahiliye": ("y_red_flag_unknown", "0.1.9", "0.1.10"),
    "dermatoloji": ("y_red_flag_unknown", "0.1.6", "0.1.7"),
    "dis_hekimligi": ("y_red_flag_unknown", "0.1.3", "0.1.4"),
    "endokrinoloji": ("y_red_flag_unknown", "0.1.6", "0.1.7"),
    "enfeksiyon_hastaliklari": ("y_red_flag_unknown", "0.1.3", "0.1.4"),
    "gastroenteroloji": ("y_red_flag_unknown", "0.1.5", "0.1.6"),
    "genel_cerrahi": ("y_red_flag_unknown", "0.1.5", "0.1.6"),
    "gogus_hastaliklari": ("y_red_flag_unknown", "0.1.8", "0.1.9"),
    "goz_hastaliklari": ("y_red_flag_unknown", "0.1.3", "0.1.4"),
    "kadin_dogum": ("y_red_flag_unknown", "0.1.5", "0.1.6"),
    "kalp_damar_cerrahisi": ("y_red_flag_unknown", "0.1.3", "0.1.4"),
    "kardiyoloji": ("y_red_flag_unknown", "0.1.10", "0.1.11"),
    "kulak_burun_bogaz": ("y_red_flag_unknown", "0.1.4", "0.1.5"),
    "noroloji": ("y_red_flag_unknown", "0.1.7", "0.1.8"),
    "ortopedi": ("y_red_flag_unknown", "0.1.11", "0.1.12"),
    "tibbi_onkoloji": ("y_red_flag_unknown", "0.1.3", "0.1.4"),
    "uroloji": ("y_red_flag_unknown", "0.1.11", "0.1.12"),
    "common": ("y_allergy_reaction_unknown", "0.1.13", "0.1.14"),
    "common_cocuk": ("y_child_red_flag_unknown", "0.1.6", "0.1.7"),
    "common_genel": ("y_self_harm_unknown", "0.1.2", "0.1.3"),
    "psikiyatri": ("y_harm_to_others_unknown", "0.1.3", "0.1.4"),
    "ddx_chest_pain": ("y_cp_ddx_red_flag_unknown", "0.1.2", "0.1.3"),
    "ddx_headache": ("y_ha_ddx_red_flag_unknown", "0.1.5", "0.1.6"),
    "ddx_abdominal_pain": ("y_abd_ddx_red_flag_unknown", "0.1.6", "0.1.7"),
}
RULES = frozenset(rule for rule, _, _ in EDITED.values())
#: Pack revision 30 (decision 131, the dahiliye cough red flags; test_signoff_r30) bumped these again.
#: Pack revision 31 (decision 134, the open sim findings; test_signoff_r31) bumped these again.
LATER = {"dahiliye": "0.1.12", "common": "0.1.16", "gogus_hastaliklari": "0.1.10"}
LATER |= {"common_cocuk": "0.1.8", "enfeksiyon_hastaliklari": "0.1.5", "uroloji": "0.1.13"}
#: Pack revision 33 (decision 155, signed in decision 160; test_signoff_r33): the new departments' unknown
#: rules.
R33_UNKNOWN = ("fiziksel_tip_rehabilitasyon", "hematoloji", "nefroloji", "psikiyatri", "romatoloji")
#: Pack revisions 34 and 35 (decisions 155 and 158, the pre-eclampsia hotfix) on the hospital line.
LATER |= {"kadin_dogum": "0.1.8"}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _leaves(when: dict[str, Any]) -> list[dict[str, Any]]:
    if "item" in when:
        return [when]
    return [leaf for child in when.get("any") or when.get("all") or () for leaf in _leaves(child)]


def test_the_list_is_the_signed_one() -> None:
    assert len(EDITED) == 25 and len(RULES) == 8
    files = {p.stem for p in REPO_PACKS.glob("*.yaml")}
    having = {
        name
        for name in files
        if any(r.get("id") == "y_red_flag_unknown" for r in _raw(name).get("yellow_rules") or ())
    }
    # Pack revision 31 (decision 134, N18) and pack revision 33 (decision 155, signed in decision 160): the
    # departments that gained the rule with the signed line (FTR in both; one rule since the draft revision
    # 38).
    assert having == set(DEPARTMENTS_WITH_UNKNOWN_RULE) | set(R33_UNKNOWN)


@pytest.mark.parametrize("name", sorted(EDITED))
def test_s2_each_rule_carries_the_shorter_staff_line(name: str) -> None:
    rule_id, _, version = EDITED[name]
    raw = _raw(name)
    # Pack revision 33 (decision 160; test_signoff_r33) changed every edited pack again.
    assert raw["version"] == R33_VERSIONS.get(name, LATER.get(name, version))
    rules = [r for r in raw["yellow_rules"] if r["id"] == rule_id]
    assert len(rules) == 1
    rule = rules[0]
    assert rule["staff_note_tr"] == NOTE
    # The rule still reads red flags left unknown only, and nothing else (no `when` changed).
    assert set(rule) == {"id", "staff_note_tr", "when"}
    assert all(leaf.get("eq") == "unknown" for leaf in _leaves(rule["when"]))
    assert "Pack revision 29" in (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")


def test_s2_only_the_eight_rules_gained_the_line() -> None:
    for path in sorted(REPO_PACKS.glob("*.yaml")):
        for kind in ("red_rules", "yellow_rules"):
            for rule in yaml.safe_load(path.read_text(encoding="utf-8")).get(kind) or ():
                if rule.get("staff_note_tr") == NOTE:
                    assert kind == "yellow_rules" and rule["id"] in RULES | {
                        "y_r33_red_flag_unknown",
                        "y_child_r33_red_flag_unknown",
                    }, (path.stem, rule["id"])
                    if path.stem in R33_UNKNOWN or rule["id"].startswith(("y_r33", "y_child_r33")):
                        continue  # pack revision 33 (decision 160): test_signoff_r33
                    assert EDITED[path.stem][0] == rule["id"]


def test_s2_every_department_rule_compiles_with_the_line(repo: PackRegistry) -> None:
    seen: set[str] = set()
    for dept in (d.code for d in repo.departments()):
        pack = repo.pack(dept)
        for rule in pack.yellow_rules:
            if rule.id in RULES:
                assert rule.staff_note_tr == NOTE, (dept, rule.id)
                seen.add(rule.id)
    assert seen == RULES


@pytest.mark.parametrize("name", sorted(EDITED))
def test_s2_translations_are_re_pinned_with_no_text_change(repo: PackRegistry, name: str) -> None:
    want = source_sha256(repo._specs[name])
    for lang in ("en", "ar", "ru"):
        raw = (REPO_PACKS / "i18n" / lang / f"{name}.yaml").read_text(encoding="utf-8")
        assert f"source_sha256: {want}\n" in raw, (lang, name)
        assert "Re-pinned to pack revision 29 (owner decision 130, 2026-12-22)" in raw
        assert "Yanıtlanmadı" not in raw  # staff text is never translated
    for lang in ("en", "ar", "ru"):
        assert repo.language_status(lang).complete, repo.language_status(lang).problems


def test_l1_and_the_read_back_line_are_not_built() -> None:
    from onvizit_protocols import item_vocab

    # L1 (revision 28, carried): "su içiyor" denies no part of child_dehydration.
    words = repr(getattr(item_vocab, "R28_PART_OPPOSITES", ""))
    assert "su içiyor" not in words and "su iciyor" not in words
    # The optional read-back line: no patient-facing text names it.
    for path in sorted(REPO_PACKS.rglob("*.yaml")):
        assert "Dizinizi burktuğunuzu söylediniz" not in path.read_text(encoding="utf-8"), path


def test_signoff_records_revision_29(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text for n in (29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # 30: the dahiliye cough red flags; 31: decision 134; 32: decision 140; 34, 35: pre-eclampsia
    head = text.split("## Status", 1)[0]
    assert (
        "revision 29 (the told injury kept and the unanswered red flag staff line) by the clinician "
        "(role only), recorded by Vivax Teknoloji on the clinical owner's instruction" in head
    )
    assert any(f"2026-12-22 (revisions 28–{n})" in head for n in (29, "30", "30 and 34", "31", "31 and 34"))
    row = next(line for line in text.splitlines() if line.startswith("| 29 |"))
    assert "decision 130" in row and NOTE in row and "R29_TOLD_INJURY_KEPT" in row
    assert row.endswith(
        "| The clinician (role only), 2026-12-22, decision 130; recorded by `Vivax Teknoloji` on the "
        "clinical owner's instruction |"
    )
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    signed = set(re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M))
    for dept in (d.code for d in repo.departments()):
        assert (dept, repo.pack_hash(dept)) in signed, dept
    # The revision-28 rows stay as history.
    assert ("pediatri", "f7a8a22c4577efb0c0ef67add89ac6f78aee78c49cb187d535bbdef078fc1e6d") in signed
