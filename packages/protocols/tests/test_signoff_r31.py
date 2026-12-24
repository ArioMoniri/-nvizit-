"""Clinical sign-off revision 31 (owner decision 134, 2026-12-22, clinician role; the open findings of sim
review r30 (c), docs/review/signoff-r31.md, all eleven items as recommended), the pack side.

- R3.1 ``pediatri``: module ``child_belly``, the told belly ache and its four questions; RED on green vomit
  or a swollen belly, YELLOW on blood in the stool or a migrating pain; the red flags left unknown in
  ``y_child_red_flag_unknown``.
- R3.2 ``common_cocuk``: the child RED core's closing question in the signed relative's words.
- R9: the relative's line of ``fever_present``. N18: the ortopedi back module in fiziksel_tip_rehabilitasyon.
- L1 (option b): ``child_dehydration`` split, ``child_dry_mouth`` RED like it. R6, R10: reader words.
- D6: the family counts T2. M4: the allergy reason. M2, N6 and L1's "çişi normal" are the reader and the
  engine (``test_r31_reader.py``); the booth order is in ``services/api/tests/test_r31_flow.py``.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_signoff_r33 import CURRENT_VERSIONS

from onvizit_protocols import PackRegistry
from onvizit_protocols.i18n import source_sha256
from onvizit_protocols.triage import evaluate

SIGNOFF = REPO_PACKS / "SIGNOFF.md"
#: pack file -> (version before revision 31, version of revision 31)
EDITED = {
    "pediatri": ("0.1.2", "0.1.3"),
    "common_cocuk": ("0.1.7", "0.1.8"),
    "common": ("0.1.15", "0.1.16"),
    "dahiliye": ("0.1.11", "0.1.12"),
    "enfeksiyon_hastaliklari": ("0.1.4", "0.1.5"),
    "uroloji": ("0.1.12", "0.1.13"),
    "fiziksel_tip_rehabilitasyon": ("0.1.1", "0.1.2"),
}
#: The signed lines of decision 134, word for word.
LINES = {
    "child_belly_pain": "Çocuğunuzun karnı ağrıyor mu?",
    "child_bilious_vomit": "Çocuğunuz yeşil renkte kustu mu?",
    "child_stool_blood": "Çocuğunuzun kakasında kan ya da kapkara renk gördünüz mü?",
    "child_belly_distension": "Çocuğunuzun karnında belirgin bir şişlik ya da gerginlik var mı?",
    "child_pain_migration": (
        "Çocuğunuzun ağrısı önce göbeğinin çevresinde başlayıp sonra sağ alt tarafa mı geçti?"
    ),
}
CLOSING = "Hasta hakkında eklemek istediğiniz başka bir şey var mı?"
FEVER_PROXY = "Hastanın ateşi var mı, ya da son günlerde ateşlendi mi?"
DRY_MOUTH = "Çocuğunuzun ağzı çok kuru mu, ya da ağlarken gözyaşı gelmiyor mu?"
WHY_ALLERGIES = "Size zarar verebilecek bir ilacın ya da yiyeceğin verilmemesi için soruyoruz."


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _by_id(rows: list[dict[str, Any]] | None) -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in rows or ()}


@pytest.mark.parametrize("name", sorted(EDITED))
def test_each_edited_pack_carries_its_revision_31_version(name: str) -> None:
    text = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
    # Revision 38 (the reconciliation with revision 33, decision 201; test_signoff_r38) is one step on.
    assert _raw(name)["version"] == CURRENT_VERSIONS.get(name, EDITED[name][1])
    assert "Pack revision 31" in text and "decision 134" in text


def test_r3_1_the_child_belly_module(repo: PackRegistry) -> None:
    raw = _raw("pediatri")
    assert _by_id(raw["modules"])["child_belly"] == {"id": "child_belly", "title_tr": "Karın ağrısı"}
    items = _by_id(raw["items"])
    # Revision 38 (decision 201; test_signoff_r38): green vomit is asked once, by revision 33's always-asked
    # `child_green_vomit`; this revision's after-belly-ache `child_bilious_vomit` is retired.
    assert "child_bilious_vomit" not in items and items["child_green_vomit"]["red_flag"]
    for item_id, text in LINES.items():
        if item_id == "child_bilious_vomit":
            continue
        assert items[item_id]["text_tr"] == text, item_id
        assert items[item_id]["module"] == "child_belly", item_id
    flags = {i for i in LINES if i in items and items[i].get("red_flag")}
    # Blood in the stool is YELLOW (decision 134), so a T0 question and not a red flag (every red flag
    # has a RED rule, test_content_packs); left unknown it raises the YELLOW all the same.
    assert flags == {"child_belly_distension"}
    assert items["child_stool_blood"]["tier"] == "T0" and not items["child_stool_blood"].get("red_flag")
    # T1 since the draft revision 38 (was T2): revision 33's child red flags fill the question budget, so a T2
    # told check waited behind the bleeding screen (test_signoff_r38).
    assert items["child_belly_pain"]["tier"] == "T1" and items["child_pain_migration"]["tier"] == "T1"
    assert _by_id(raw["triggers"])["t_child_belly"] == {
        "id": "t_child_belly",
        "when": {"item": "child_belly_pain", "eq": "yes"},
        "activate_modules": ["child_belly"],
    }
    for flag in flags:
        assert {"before": flag, "after": "severe_bleeding", "unless_told": ["severe_bleeding"]} in raw[
            "precedence"
        ]
    reds = _by_id(raw["red_rules"])
    assert {r["script_id"] for r in reds.values()} == {"s_red_child"}
    # Revision 33's must-add child red flags (decision 155, signed in decision 160) sit beside it since
    # revision 38 (decision 201; test_signoff_r38); `r_child_green_vomit` replaces `r_child_bilious_vomit`.
    r33 = {"r_child_face_swelling", "r_child_colour", "r_child_green_vomit", "r_child_testicular_pain"}
    assert set(reds) == {"r_child_belly_distension", *r33, "r_child_ingestion"}
    assert set(_by_id(raw["yellow_rules"])) >= {"y_child_stool_blood", "y_child_pain_migration"}
    unknown = _by_id(_raw("common_cocuk")["yellow_rules"])["y_child_red_flag_unknown"]["when"]["any"]
    for flag in (*flags, "child_stool_blood", "child_dry_mouth"):
        assert {"item": flag, "eq": "unknown"} in unknown, flag
    # The swollen-belly label is the signed adult one.
    assert (
        items["child_belly_distension"]["label_tr"]
        == _by_id(_raw("ddx_abdominal_pain")["items"])["abd_distension"]["label_tr"]
    )


def test_r3_2_the_child_core_closes_with_the_signed_relative_line(repo: PackRegistry) -> None:
    item = _by_id(_raw("common_cocuk")["items"])["red_core_anything_else"]
    assert (
        item["text_tr"]
        == CLOSING
        == _by_id(_raw("common")["items"])["red_core_anything_else"]["text_proxy_tr"]
    )
    from onvizit_protocols.red_core import red_core_closing

    assert red_core_closing(repo.pack("pediatri")) == "red_core_anything_else"


@pytest.mark.parametrize("name", ["dahiliye", "enfeksiyon_hastaliklari", "uroloji"])
def test_r9_the_relatives_fever_line(name: str) -> None:
    item = _by_id(_raw(name)["items"])["fever_present"]
    assert item["text_proxy_tr"] == FEVER_PROXY
    assert item["text_tr"] == "Ateşiniz var mı, ya da son günlerde ateşlendiniz mi?"


def test_n18_ftr_has_the_signed_ortopedi_back_module() -> None:
    ftr, orto = _raw("fiziksel_tip_rehabilitasyon"), _raw("ortopedi")
    copied = ("bladder_bowel_change", "saddle_anaesthesia", "leg_weakness", "leg_numbness")

    def signed(item: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in item.items() if k != "module"}

    for item_id in copied:
        assert signed(_by_id(ftr["items"])[item_id]) == signed(_by_id(orto["items"])[item_id]), item_id
    # The draft revision 38 (test_signoff_r38): revision 33's module and trigger hold them, a back pain opens
    # it as here (and a leg pain, as revision 33), and revision 33's script has the same signed RED text.
    assert {_by_id(ftr["items"])[i]["module"] for i in copied} == {"back_pain_screen"}
    sites = _by_id(ftr["triggers"])["t_back_pain_screen"]["when"]["any"]
    assert {"item": "pain_sites", "contains": "bel"} in sites
    for rule in ("r_bladder_bowel_change", "r_saddle_anaesthesia"):
        assert _by_id(ftr["red_rules"])[rule]["when"] == _by_id(orto["red_rules"])[rule]["when"]
    assert (
        _by_id(ftr["red_scripts"])["s_red_fiziksel_tip_rehabilitasyon"]["text_tr"]
        == _by_id(orto["red_scripts"])["s_red_ortho"]["text_tr"]
    )
    assert (
        _by_id(ftr["yellow_rules"])["y_leg_weakness"]["when"]
        == _by_id(orto["yellow_rules"])["y_leg_weakness"]["when"]
    )


def test_l1_the_dehydration_question_is_split() -> None:
    items = _by_id(_raw("common_cocuk")["items"])
    assert items["child_dehydration"]["text_tr"] == "Çocuğunuz her zamankinden çok daha az çiş yapıyor mu?"
    assert items["child_dry_mouth"]["text_tr"] == DRY_MOUTH
    assert items["child_dry_mouth"]["red_flag"] and items["child_dry_mouth"]["tier"] == "T0"
    reds = _by_id(_raw("common_cocuk")["red_rules"])
    assert reds["r_child_dry_mouth"]["script_id"] == reds["r_child_dehydration"]["script_id"] == "s_red_child"


def test_r6_r10_m4_d6_in_common() -> None:
    items = _by_id(_raw("common")["items"])
    hic = next(o for o in items["alcohol_use"]["options"] if o["code"] == "hic")
    assert {"yok", "hayır", "hiç", "kullanmıyorum", "içmiyorum"} <= set(hic["aliases_tr"])
    cok = next(o for o in items["severity_verbal"]["options"] if o["code"] == "cok")
    assert {"çok şiddetli", "şiddetli", "kıvranıyorum", "çok kötü"} <= set(cok["aliases_tr"])
    assert items["allergies"]["why_tr"] == WHY_ALLERGIES
    for item_id in ("siblings_sisters", "siblings_brothers", "children_any"):
        assert items[item_id]["tier"] == "T2", item_id
    block = _by_id(_raw("common")["order_last"])["ol_family_block"]["items"]
    assert {"siblings_sisters", "siblings_brothers", "children_any"} <= set(block)


@pytest.mark.parametrize(
    ("dept", "answers", "level", "rule"),
    [
        (
            "pediatri",
            # Revision 38 (decision 201): green vomit is the always-asked `child_green_vomit`.
            {"child_belly_pain": "yes", "child_green_vomit": "yes"},
            "RED",
            "r_child_green_vomit",
        ),
        (
            "pediatri",
            {"child_belly_pain": "yes", "child_belly_distension": "yes"},
            "RED",
            "r_child_belly_distension",
        ),
        (
            "pediatri",
            {"child_belly_pain": "yes", "child_stool_blood": "yes"},
            "YELLOW",
            "y_child_stool_blood",
        ),
        (
            "pediatri",
            {"child_belly_pain": "yes", "child_pain_migration": "yes"},
            "YELLOW",
            "y_child_pain_migration",
        ),
        (
            "pediatri",
            {"child_belly_pain": "yes", "child_stool_blood": "unknown"},
            "YELLOW",
            "y_child_red_flag_unknown",
        ),
        ("pediatri", {"child_dry_mouth": "yes"}, "RED", "r_child_dry_mouth"),
        ("pediatri", {"child_dry_mouth": "unknown"}, "YELLOW", "y_child_red_flag_unknown"),
        ("fiziksel_tip_rehabilitasyon", {"bladder_bowel_change": "yes"}, "RED", "r_bladder_bowel_change"),
        ("fiziksel_tip_rehabilitasyon", {"saddle_anaesthesia": "yes"}, "RED", "r_saddle_anaesthesia"),
        ("fiziksel_tip_rehabilitasyon", {"saddle_anaesthesia": "unknown"}, "YELLOW", "y_red_flag_unknown"),
    ],
)
def test_the_signed_levels(
    repo: PackRegistry, dept: str, answers: dict[str, str], level: str, rule: str
) -> None:
    result = evaluate(repo.pack(dept), {**answers, "severity": 3})
    assert result.level == level, result
    assert rule in result.rules_fired, result


@pytest.mark.parametrize("name", sorted(EDITED))
def test_translations_are_re_pinned_and_complete(repo: PackRegistry, name: str) -> None:
    want = source_sha256(repo._specs[name])
    for lang in ("en", "ar", "ru"):
        raw = (REPO_PACKS / "i18n" / lang / f"{name}.yaml").read_text(encoding="utf-8")
        assert f"source_sha256: {want}\n" in raw, (lang, name)
        assert "Re-pinned to pack revision 31 (owner decision 134, 2026-12-22)" in raw, (lang, name)
    for lang in ("en", "ar", "ru"):
        assert repo.language_status(lang).complete, repo.language_status(lang).problems


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_copied_lines_carry_the_signed_translations(lang: str) -> None:
    def load(name: str) -> dict[str, Any]:
        return yaml.safe_load((REPO_PACKS / "i18n" / lang / f"{name}.yaml").read_text(encoding="utf-8"))

    ftr, orto = load("fiziksel_tip_rehabilitasyon"), load("ortopedi")
    for item_id in ("bladder_bowel_change", "saddle_anaesthesia", "leg_weakness", "leg_numbness"):
        assert ftr["items"][item_id] == orto["items"][item_id], item_id
    # The draft revision 38: revision 33's script id, the same signed text (test_signoff_r38).
    assert ftr["red_scripts"]["s_red_fiziksel_tip_rehabilitasyon"] == orto["red_scripts"]["s_red_ortho"]
    assert (
        load("common_cocuk")["items"]["red_core_anything_else"]["text"]
        == load("common")["items"]["red_core_anything_else"]["proxy"]
    )


def test_signoff_records_revision_31(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text for n in (31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # or a later revision
    head = text.split("## Status", 1)[0]
    # On the hospital line the date row also names revision 34 (the pre-eclampsia hotfix).
    assert "revision 31 (the open sim findings" in head
    assert any(f"2026-12-22 (revisions 28–31{s})" in head for s in ("", " and 34"))
    status = text.split("## Status", 1)[1].split("## Signed pack hashes", 1)[0]
    para = next(p for p in status.split("\n\n") if p.startswith("Revision 31 "))
    assert (
        "owner decision 134" in para
        and "owner decision 143" in para
        and all(line in para for line in (*LINES.values(), CLOSING, FEVER_PROXY))
    )
    row = next(line for line in text.splitlines() if line.startswith("| 31 |"))
    assert "decision 134" in row and row.endswith(
        "| The clinician (role only), 2026-12-22, decisions 134 and 143; recorded by `Vivax Teknoloji` on "
        "the clinical owner's instruction |"
    )
    table = text.split("## Signed pack hashes", 1)[1].split("## Pending re-signoff", 1)[0]
    signed = set(re.findall(r"^\| `([a-z_]+)` \| `([0-9a-f]{64})` \|$", table, re.M))
    for dept in (d.code for d in repo.departments()):
        assert (dept, repo.pack_hash(dept)) in signed, dept
    # The revision-30 rows stay as history.
    assert ("dahiliye", "f55fb60598ba4843ac3320b7db4d651e63a69cbfa34757dfc121aa2cea7a5220") in signed


def test_the_signed_draft_and_decision_are_untouched() -> None:
    root = Path(REPO_PACKS).parents[1]
    draft = (root / "docs" / "review" / "signoff-r31.md").read_text(encoding="utf-8")
    assert "owner decision 134, as revision 31" in draft.split("\n\n", 2)[1]
    decisions = (root / "docs" / "handoff" / "owner-decisions.md").read_text(encoding="utf-8")
    assert "134. (owner, 2026-12-22, clinician role) Signed revision 31" in decisions
    assert "143. (owner, 2026-12-22, clinician role) Revision 31 amended" in decisions
