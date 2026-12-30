"""Clinical sign-off revision 30 (owner decision 131, 2026-12-22, clinician role; sim review r30 T1,
docs/review/signoff-r30.md), the pack side.

- A1 ``dahiliye``: a told cough is recorded on the signed gogus_hastaliklari item ``cough_present`` (module
  ``cough_told``, asked only as its told-check); ``t_cough_breathing`` asks ``breathless_at_rest``,
  ``chest_pain_present`` and ``coughing_blood``; both red flags before the bleeding screen unless told;
  ``y_red_flag_unknown`` also reads ``coughing_blood`` = unknown.
- A2 ``common``: ``coughing_blood`` and ``r_coughing_blood`` moved from gogus_hastaliklari (module
  ``cough_red_flags``, opened by no common trigger; script ``s_red_cough``, the signed RED script text).
- A3 ``gogus_hastaliklari``: the item and rule removed; still always asked (``tier_overrides``).
- A4: translations moved with the items, no new translated text, ``source_sha256`` re-pinned.
- A5 (optional alert rows) was not part of the signed T1: the dahiliye decision table is unchanged.

The booth order is tested over the API in ``services/api/tests/test_r30_flow.py``.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from signoff_pending import pending_table_hashes
from test_signoff_r33 import CURRENT_VERSIONS as R33_VERSIONS
from test_signoff_r51 import R51_TABLE_HASHES

from onvizit_protocols import PackRegistry
from onvizit_protocols.i18n import source_sha256
from onvizit_protocols.triage import evaluate

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
DECISION = REPO_PACKS.parent / "decision"
RED_TEXT = "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."
#: pack file -> (version before revision 30, version of revision 30)
EDITED = {
    "dahiliye": ("0.1.10", "0.1.11"),
    "common": ("0.1.14", "0.1.15"),
    "gogus_hastaliklari": ("0.1.9", "0.1.10"),
}
SIGNED_BLOOD = {
    "kind": "yes_no",
    "tier": "T0",
    "red_flag": True,
    "section": "warning_signs",
    "label_tr": "Öksürükle kan gelmesi",
    "text_tr": "Öksürürken ağzınızdan kan geldi mi?",
}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _by_id(rows: list[dict[str, Any]] | None, key: str = "id") -> dict[str, dict[str, Any]]:
    return {r[key]: r for r in rows or ()}


#: Pack revision 31 (decision 134, the open sim findings; test_signoff_r31) bumped these again.
LATER = {"dahiliye": "0.1.12", "common": "0.1.16"}


@pytest.mark.parametrize("name", sorted(EDITED))
def test_each_edited_pack_carries_its_revision_30_version(name: str) -> None:
    # Pack revision 31 (decision 134, test_signoff_r31) bumped common and dahiliye, pack revision 32 (decision
    # 140,
    # test_signoff_r32) common again, pack revision 33 (decision 160, test_signoff_r33) all three; the current
    # versions (the draft revision 38's where it edited a pack) are test_signoff_r33's.
    assert _raw(name)["version"] == R33_VERSIONS.get(name, LATER.get(name, EDITED[name][1]))
    assert "Pack revision 30" in (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
    assert "decision 131" in (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")


def test_a1_dahiliye_module_item_trigger_precedence_and_unknown_rule() -> None:
    raw = _raw("dahiliye")
    assert _by_id(raw["modules"])["cough_told"] == {"id": "cough_told", "title_tr": "Öksürük"}
    item = _by_id(raw["items"])["cough_present"]
    assert item == {
        "id": "cough_present",
        "kind": "yes_no",
        "tier": "T2",
        "module": "cough_told",
        "section": "complaint",
        "label_tr": "Öksürük",
        "text_tr": "Öksürüğünüz var mı?",
    }
    gogus = _by_id(_raw("gogus_hastaliklari")["items"])["cough_present"]
    assert (item["label_tr"], item["text_tr"]) == (gogus["label_tr"], gogus["text_tr"])  # the signed words
    trigger = _by_id(raw["triggers"])["t_cough_breathing"]
    assert trigger == {
        "id": "t_cough_breathing",
        "when": {"item": "cough_present", "eq": "yes"},
        "activate_modules": ["cough_told"],
        "activate_items": ["breathless_at_rest", "chest_pain_present", "coughing_blood"],
    }
    for flag in ("breathless_at_rest", "coughing_blood"):
        assert {"before": flag, "after": "severe_bleeding", "unless_told": ["severe_bleeding"]} in raw[
            "precedence"
        ]
    unknown = _by_id(raw["yellow_rules"])["y_red_flag_unknown"]
    assert {"item": "coughing_blood", "eq": "unknown"} in unknown["when"]["any"]
    assert unknown["staff_note_tr"] == "Yanıtlanmadı: {yanitlar}"
    # No new RED rule in dahiliye: the two REDs are the signed common ones.
    assert not {"r_coughing_blood", "r_breathless_at_rest"} & set(_by_id(raw["red_rules"]))


def test_a2_coughing_blood_and_its_rule_moved_to_common_unchanged() -> None:
    raw = _raw("common")
    assert _by_id(raw["modules"])["cough_red_flags"] == {"id": "cough_red_flags", "title_tr": "Öksürük"}
    item = _by_id(raw["items"])["coughing_blood"]
    # Pack revision 33 (decision 152, signed in decision 160): the told confirmation beside the signed fields
    # (test_signoff_r33).
    item = {k: v for k, v in item.items() if k not in ("text_told_tr", "text_told_proxy_tr")}
    # C-FLOW v1.0.1 (C-MED draft 2 row 2, owner 2026-12-29): the relative's wording, nothing else changed.
    assert item == {
        "id": "coughing_blood",
        "module": "cough_red_flags",
        **SIGNED_BLOOD,
        "text_proxy_tr": "Hastanın öksürürken ağzından kan geldi mi?",
    }
    # No common trigger opens the module, and no common trigger asks the item.
    for trigger in raw["triggers"]:
        assert "cough_red_flags" not in (trigger.get("activate_modules") or ()), trigger["id"]
        assert "coughing_blood" not in (trigger.get("activate_items") or ()), trigger["id"]
    assert _by_id(raw["red_rules"])["r_coughing_blood"] == {
        "id": "r_coughing_blood",
        "when": {"item": "coughing_blood", "eq": "yes"},
        "script_id": "s_red_cough",
    }
    scripts = _by_id(raw["red_scripts"])
    assert scripts["s_red_cough"]["text_tr"] == RED_TEXT
    assert _by_id(_raw("gogus_hastaliklari")["red_scripts"])["s_red_chest"]["text_tr"] == RED_TEXT
    assert _by_id(_raw("dahiliye")["red_scripts"])["s_red_internal"]["text_tr"] == RED_TEXT


def test_a3_gogus_keeps_it_always_asked_and_s_red_chest() -> None:
    raw = _raw("gogus_hastaliklari")
    assert "coughing_blood" not in _by_id(raw["items"])
    assert "r_coughing_blood" not in _by_id(raw["red_rules"])
    assert {"item": "coughing_blood", "tier": "T0", "ask_always": True} in raw["tier_overrides"]
    assert {
        "before": "coughing_blood",
        "after": "severe_bleeding",
        "unless_told": ["severe_bleeding"],
    } in raw["precedence"]
    assert {"item": "coughing_blood", "eq": "unknown"} in _by_id(raw["yellow_rules"])["y_red_flag_unknown"][
        "when"
    ]["any"]
    # s_red_chest stays for r_reliever_failing_severe.
    assert _by_id(raw["red_rules"])["r_reliever_failing_severe"]["script_id"] == "s_red_chest"


def test_the_compiled_packs(repo: PackRegistry) -> None:
    for dept in (d.code for d in repo.departments()):
        if dept == "pediatri":
            continue
        pack = repo.pack(dept)
        assert pack.items["coughing_blood"].red_flag, dept
        assert pack.items["coughing_blood"].text_tr == SIGNED_BLOOD["text_tr"], dept
        assert {r.id for r in pack.red_rules} >= {"r_coughing_blood", "r_breathless_at_rest"}, dept
    gogus = repo.pack("gogus_hastaliklari")
    assert gogus.items["coughing_blood"].tier == "T0"
    dahiliye = repo.pack("dahiliye")
    assert dahiliye.items["cough_present"].tier == "T2"
    assert dahiliye.items["cough_present"].module == "cough_told"


@pytest.mark.parametrize(
    ("dept", "answers", "level", "rule"),
    [
        ("dahiliye", {"cough_present": "yes", "coughing_blood": "yes"}, "RED", "r_coughing_blood"),
        ("dahiliye", {"cough_present": "yes", "breathless_at_rest": "yes"}, "RED", "r_breathless_at_rest"),
        ("dahiliye", {"cough_present": "yes", "coughing_blood": "unknown"}, "YELLOW", "y_red_flag_unknown"),
        ("gogus_hastaliklari", {"coughing_blood": "yes"}, "RED", "r_coughing_blood"),
        ("gogus_hastaliklari", {"coughing_blood": "unknown"}, "YELLOW", "y_red_flag_unknown"),
    ],
)
def test_the_signed_levels(
    repo: PackRegistry, dept: str, answers: dict[str, str], level: str, rule: str
) -> None:
    result = evaluate(repo.pack(dept), {**answers, "severity": 3})
    assert result.level == level, result
    assert rule in result.rules_fired, result


@pytest.mark.parametrize("name", sorted(EDITED))
def test_a4_translations_are_moved_and_re_pinned(repo: PackRegistry, name: str) -> None:
    want = source_sha256(repo._specs[name])
    for lang in ("en", "ar", "ru"):
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        assert f"source_sha256: {want}\n" in raw, (lang, name)
        assert "Re-pinned to pack revision 30 (owner decision 131, 2026-12-22)" in raw, (lang, name)
    for lang in ("en", "ar", "ru"):
        assert repo.language_status(lang).complete, repo.language_status(lang).problems


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_a4_no_new_translated_text(lang: str) -> None:
    def load(name: str) -> dict[str, Any]:
        return yaml.safe_load((REPO_PACKS / "i18n" / lang / f"{name}.yaml").read_text(encoding="utf-8"))

    common, dahiliye, gogus = load("common"), load("dahiliye"), load("gogus_hastaliklari")
    assert "coughing_blood" not in gogus["items"]
    # The texts are the signed gogus ones: the cough module title, the cough item and the RED script.
    title = gogus["modules"]["cough"]
    assert common["modules"]["cough_red_flags"] == title == dahiliye["modules"]["cough_told"]
    assert dahiliye["items"]["cough_present"] == gogus["items"]["cough_present"]
    assert common["red_scripts"]["s_red_cough"] == gogus["red_scripts"]["s_red_chest"]
    assert common["red_scripts"]["s_red_cough"] == common["red_scripts"]["s_red_allergy"]
    # The coughing-blood text is unchanged from the last signed gogus translation (git history pin).
    assert set(common["items"]["coughing_blood"]) - {"told", "told_proxy"} == {
        "label",
        "text",
    }  # + rev 33 (decision 160)


def test_a5_the_optional_alert_rows_are_not_built() -> None:
    table = yaml.safe_load((DECISION / "dahiliye.yaml").read_text(encoding="utf-8"))
    assert table["version"] in (
        "0.1.7",
        "0.1.8",
    )  # 0.1.8: pack revision 33, decision 160 (a confusion row only)
    text = (DECISION / "dahiliye.yaml").read_text(encoding="utf-8")
    # The breathlessness row of option A5 is proposed as an unsigned draft (SIGNOFF.md *Pending re-signoff*):
    # not built in the signed table; the cough rows stay unbuilt.
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    # Revision 51 (test_signoff_r51) signed that row ("nefes alamiyor"); the cough rows stay unbuilt.
    draft = pending_table_hashes().get("dahiliye") == digest or R51_TABLE_HASHES["dahiliye"][1] == digest
    for cue in ("kan tukur", "oksurunce kan", *(() if draft else ("nefes alamiyor",))):
        assert cue not in text, cue


def test_no_new_clip_text(repo: PackRegistry) -> None:
    for dept in ("dahiliye", "gogus_hastaliklari"):
        pack = repo.pack(dept)
        assert pack.red_scripts["s_red_cough"] == RED_TEXT, dept
        rule = next(r for r in pack.red_rules if r.id == "r_coughing_blood")
        assert pack.red_scripts[rule.script_id] == RED_TEXT, dept


def test_signoff_records_revision_30(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text for n in (30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # 31: decision 134; 32: decision 140; 33: decision 160; 34, 35: pre-eclampsia
    head = text.split("## Status", 1)[0]
    assert (
        "revision 30 (the dahiliye cough red flags) by the clinician (role only), recorded by Vivax "
        "Teknoloji on the clinical owner's instruction" in head
    )
    assert any(f"2026-12-22 (revisions 28–{n})" in head for n in ("30", "30 and 34", "31", "31 and 34"))
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 30 "))
    assert "owner decision 131" in para and "No new patient-facing wording" in para
    row = next(line for line in text.splitlines() if line.startswith("| 30 |"))
    assert "decision 131" in row and "t_cough_breathing" in row and "s_red_cough" in row
    assert row.endswith(
        "| The clinician (role only), 2026-12-22, decision 131; recorded by `Vivax Teknoloji` on the "
        "clinical owner's instruction |"
    )
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    signed = set(re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M))
    for dept in (d.code for d in repo.departments()):
        assert (dept, repo.pack_hash(dept)) in signed, dept
    # The revision-29 rows stay as history.
    assert ("dahiliye", "dbae5d0f200e1f5bd2e9f119e10b9abe0d4e7d4ac32fe7f9428b81915de5d89e") in signed
    assert (
        "gogus_hastaliklari",
        "42719e79428a972dcff6ee4c243ad978cb37a8bec41b977a3154c201999ab74e",
    ) in signed


def test_the_signed_draft_and_decision_are_untouched() -> None:
    root = Path(REPO_PACKS).parents[1]
    draft = (root / "docs" / "review" / "signoff-r30.md").read_text(encoding="utf-8")
    assert draft.startswith("# Sign-off draft: sim round 30 (T1)")
    assert "owner decision 131, as revision 30" in draft
    decisions = (root / "docs" / "handoff" / "owner-decisions.md").read_text(encoding="utf-8")
    assert "131. (owner, 2026-12-22, clinician role) Signed revision 30 T1" in decisions
