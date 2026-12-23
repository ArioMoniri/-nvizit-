"""Pack revision 23 (2026-12-19): the past and family history (owner decision 84), from the revision-23
drafts (scratchpad signoff-r23-history-drafts.md) approved in full by the clinical owner in the clinician role
(decisions 85 and 86 item 9): H1 to H9, the paediatric P1 to P3 and the extras O-1, O-2 and O-3, with the
pregnancy question for women from 18 to 60 (the owner's band). Signed by roles only (the clinician and Vivax
Teknoloji). The record is docs/review/clinical-signoff-r23-2026-12-19.md and content/packs/SIGNOFF.md.

* H1, H2: sisters and brothers; H3 to H6: for adults, whether there are children, how many by sex, a child's
  ongoing health problem and its list; H7, H8: the family history asked, with high blood pressure, stroke and
  cancer, and its detail; the family block last and outside the question budget; H9: the pregnancy question
  from 18 to 60;
* P1 to P3: the child's sisters and brothers, past history and family history, never asked of a child who
  answers;
* O-1: the bridge line; O-2: the abdominal gynaecology module to 60; O-3: the ectopic weight over 60.

On-prem (decision 1) there are no colour codes and no triage levels: these are record items; no RED or YELLOW
rule reads them.

The replies are realistic patient sentences, typed in ASCII and with Turkish letters."""

from __future__ import annotations

import re
from types import SimpleNamespace
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_r9_reader import REG, term
from test_signoff_r20_wiring import ENGINE, _proxy_log

from onvizit_protocols import PackRegistry, ddx
from onvizit_protocols.engine import SessionEngine
from onvizit_protocols.frontier import (
    HISTORY_BLOCK,
    FrontierInput,
    active_modules,
    compute_frontier,
    order_last_items,
)
from onvizit_protocols.narrative_fill import cue_facts_from_narrative
from onvizit_protocols.phrases import load_phrases
from onvizit_protocols.red_core import predicate_items, red_core_plan
from onvizit_protocols.story import NOTE_HEADINGS, note_step
from onvizit_protocols.triage import evaluate
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
PHRASES = REPO_PACKS.parent / "phrases"
WEIGHTS = REPO_PACKS.parent / "ddx" / "weights.yaml"
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r23-2026-12-19.md"
SECTION = "## Packs, DDx weights and UI phrases — revision 23"
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-19"}
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-19"}
PACK_VERSIONS = {"common": "0.1.13", "common_cocuk": "0.1.5", "ddx_abdominal_pain": "0.1.6"}

#: The adult wordings, word for word (item: label, text, relative's wording).
ADULT = {
    "siblings_sisters": ("Kız kardeş sayısı", "Kaç kız kardeşiniz var?", "Hastanın kaç kız kardeşi var?"),
    "siblings_brothers": (
        "Erkek kardeş sayısı",
        "Kaç erkek kardeşiniz var?",
        "Hastanın kaç erkek kardeşi var?",
    ),
    "children_any": ("Çocuk sahibi", "Çocuğunuz var mı?", "Hastanın çocuğu var mı?"),
    "children_daughters": ("Kız çocuk sayısı", "Kaç kız çocuğunuz var?", "Hastanın kaç kız çocuğu var?"),
    "children_sons": ("Erkek çocuk sayısı", "Kaç erkek çocuğunuz var?", "Hastanın kaç erkek çocuğu var?"),
    "children_health": (
        "Çocuklarda süregen sağlık sorunu",
        "Çocuklarınızdan birinin sürekli bir sağlık sorunu var mı?",
        "Hastanın çocuklarından birinin sürekli bir sağlık sorunu var mı?",
    ),
    "children_health_list": (
        "Çocuklardaki sağlık sorunları",
        "Hangi sağlık sorunu var? Hangi çocuğunuzda olduğunu da söyleyebilirsiniz.",
        "Hangi sağlık sorunu var? Hastanın hangi çocuğunda olduğunu da söyleyebilirsiniz.",
    ),
    "family_history": (
        "Ailede hastalık",
        "Anne, baba ya da kardeşlerinizde bunlardan biri var mı? Birden fazlasını seçebilirsiniz.",
        "Hastanın anne, baba ya da kardeşlerinde bunlardan biri var mı? Birden fazlasını seçebilirsiniz.",
    ),
    "family_history_detail": (
        "Ailedeki hastalık (ayrıntı)",
        "Hangi hastalık? Ailenizde kimde olduğunu da söyleyebilirsiniz.",
        "Hangi hastalık? Hastanın ailesinde kimde olduğunu da söyleyebilirsiniz.",
    ),
}
CHILD = {
    "siblings_sisters": "Çocuğunuzun kaç kız kardeşi var?",
    "siblings_brothers": "Çocuğunuzun kaç erkek kardeşi var?",
    "chronic_illness": (
        "Daha önce bir doktorun çocuğunuza söylediği, uzun süredir devam eden bir sağlık sorunu var mı?"
    ),
    "chronic_illness_list": (
        "Bu sağlık sorunlarının adını söyleyebilir misiniz? Hatırladığınız kadarı yeterli."
    ),
    "previous_surgery": "Çocuğunuz daha önce ameliyat oldu mu?",
    "surgery_list": "Hangi ameliyatları oldu? Hatırladığınız kadarını söylemeniz yeterli.",
    "family_history": (
        "Çocuğunuzun anne, baba ya da kardeşlerinde bunlardan biri var mı? Birden fazlasını seçebilirsiniz."
    ),
    "family_history_detail": "Hangi hastalık? Kimde olduğunu da söyleyebilirsiniz.",
}
BRIDGE = "Son olarak ailenizle ilgili birkaç kısa soru soracağım."
#: The new spoken Turkish texts (clips to render): 1,418 characters.
NEW_SPOKEN = [
    BRIDGE,
    *(t for _, text, proxy in ADULT.values() for t in (text, proxy) if t != ADULT["family_history"][1]),
    "Çocuğunuzun sürekli bir sağlık sorunu var mı?",
    "Anne ya da babanızda bunlardan biri var mı? Birden fazlasını seçebilirsiniz.",
    "İnme (felç)",
    "Kanser",
    *(t for k, t in CHILD.items() if k != "chronic_illness_list"),
    "Annesinde ya da babasında kalp krizi, stent ya da bypass",
]


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _signed_numbers(node: Any) -> list[dict[str, Any]]:
    if isinstance(node, dict):
        here = [node] if set(node) == {"value", "signoff"} else []
        return here + [m for v in node.values() for m in _signed_numbers(v)]
    if isinstance(node, list):
        return [m for v in node for m in _signed_numbers(v)]
    return []


def _frontier(dept: str, answers: dict[str, Any], waived: frozenset[str] = frozenset()) -> Any:
    return compute_frontier(
        REG.pack(dept),
        FrontierInput(
            answers=answers,
            skipped=frozenset(),
            planner_added=(),
            elapsed_s=0.0,
            questions_answered=0,
            finish_early=False,
            waived=waived,
        ),
    )


def _read(dept: str, item_id: str, text: str) -> tuple[list[tuple[object, str]], object]:
    got = understand(term(dept, item_id), text)
    return [(c.value, c.confidence) for c in got.candidates], got.abstain


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_23_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (23, 24, 25, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # 24: the reading words
    row = next(line for line in text.splitlines() if line.startswith("| 23 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-19, on the clinical owner's instruction (clinician and Vivax Teknoloji,"
        " roles only) |"
    )
    record = REVIEW.read_text(encoding="utf-8")
    assert "Signed by roles only: the clinician and Vivax Teknoloji" in record
    assert "No person's name is recorded" in record
    for doc in (record, text[text.index(SECTION) :][:6000]):
        assert "ArioMoniri" not in doc
    # Every shipped hash is signed: the last row of each department in the table is its current hash
    # (revision 38's since decision 201; test_signoff_r38).
    before = text[: text.index("## Pending re-signoff")]
    last = dict(re.findall(r"^\| `(\w+)` \| `([0-9a-f]{64})` \|$", before, re.M))
    for d in repo.departments():
        digest = repo.pack_hash(d.code)
        assert last[d.code] == digest, d.code
    assert repo.unsigned_values() == []


@pytest.mark.parametrize(("name", "version"), sorted(PACK_VERSIONS.items()))
def test_changed_packs_carry_their_revision_23_version_and_translations(
    repo: PackRegistry, name: str, version: str
) -> None:
    raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
    # Pack revision 28 (decision 128): the child unknowns (test_r28_safety); pack revision 29 (decision
    # 130): the S2 staff line in all three (test_signoff_r29); pack revision 30 (decision 131): common, the
    # moved coughing_blood (test_signoff_r30); pack revision 31 (decision 134): common and common_cocuk
    # (test_signoff_r31); pack revision 33 (decision 160; test_signoff_r33): all three again; the draft
    # revision 38
    # (test_signoff_r38): common and common_cocuk.
    # Revision 41 (owner decision 214; test_signoff_r41): common 0.1.19.
    later = {"common": "0.1.19", "common_cocuk": "0.1.9", "ddx_abdominal_pain": "0.1.8"}
    assert yaml.safe_load(raw)["version"] == later.get(name, version)
    assert "Pack revision 23" in raw
    section = SIGNOFF.read_text(encoding="utf-8").split(SECTION, 1)[1]
    for lang in ("en", "ar", "ru"):
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        text = path.read_text(encoding="utf-8")
        assert "pack revision 23 and signed off by Vivax Teknoloji" in text.splitlines()[0], path
        doc = yaml.safe_load(text)
        assert doc["draft"] is False and doc["signoff"] == ROLE, path
        assert f"`i18n/{lang}/{name}.yaml`" in section, path
        status = repo.language_status(lang)
        assert status.complete and status.reviewed, status.problems


def test_no_other_pack_file_carries_revision_23() -> None:
    for path in sorted(REPO_PACKS.glob("*.yaml")):
        assert ("Pack revision 23" in path.read_text(encoding="utf-8")) == (path.stem in PACK_VERSIONS), path


def test_new_numbers_are_signed_by_role() -> None:
    marks = [
        m["value"]
        for name in PACK_VERSIONS
        for m in _signed_numbers(_raw(name))
        if m["signoff"].get("at") == "2026-12-19"
    ]
    # H9 18 and 60; H3 18; the one-child variant 1, 1, 0, 1, 1, 0; the no-sibling variant 0, 0; O-2 60.
    assert sorted(marks) == sorted([18, 60, 18, 1, 1, 0, 1, 1, 0, 0, 0, 60])
    assert all(
        m["signoff"] == NUMBER_SIGNOFF
        for name in PACK_VERSIONS
        for m in _signed_numbers(_raw(name))
        if m["signoff"].get("at") == "2026-12-19"
    )


def test_no_rule_reads_the_new_items(repo: PackRegistry) -> None:
    """Record items only: no RED or YELLOW rule, staff line or alert reads them (on-prem: nothing in the
    red column)."""
    new = HISTORY_BLOCK | set(CHILD)
    for d in repo.departments():
        pack = repo.pack(d.code)
        base = {"severe_bleeding": "no"}
        said = {
            **base,
            "family_history": ["cancer", "stroke"],
            "children_health": "yes",
            "siblings_sisters": 3,
        }
        assert evaluate(pack, said).rules_fired == evaluate(pack, base).rules_fired, d.code
        for rule in (*pack.red_rules, *pack.yellow_rules):
            assert not new & predicate_items(rule.when), (d.code, rule.id)


# --------------------------------------------------------------------------- H1 to H8


@pytest.mark.parametrize("item_id", sorted(ADULT))
def test_adult_items_are_the_signed_words(item_id: str) -> None:
    label, text, proxy = ADULT[item_id]
    for d in REG.departments():
        if d.code == "pediatri":
            continue
        item = REG.pack(d.code).items[item_id]
        assert (item.label_tr, item.text_tr, item.text_proxy_tr) == (label, text, proxy), d.code
        # Pack revision 33 (decision 151, signed in decision 160; test_signoff_r33): asked only where the
        # department needs it (its `tier_overrides`, T1). Pack revision 31 (decision 134, D6): the sister,
        # brother
        # and children counts are optional (T2) elsewhere; the draft revision 38 keeps both
        # (test_signoff_r38).
        d6 = item_id in ("siblings_sisters", "siblings_brothers", "children_any")
        assert item.tier == ("T2" if d6 and item.doctor_completes else "T1") and not item.red_flag
        assert item.section == "history"


def test_adult_item_details() -> None:
    pack = REG.pack("dahiliye")
    items = pack.items
    assert (items["siblings_sisters"].min, items["siblings_sisters"].max) == (0, 20)
    assert (items["children_sons"].min, items["children_sons"].max) == (0, 15)
    assert (
        items["siblings_sisters"].help_tr
        == "Ablalarınızı da sayın. Kız kardeşiniz yoksa sıfır diyebilirsiniz."
    )
    assert (
        items["siblings_brothers"].why_tr
        == "Bazı hastalıklar ailede daha sık görülür, bu yüzden ailenizi de soruyoruz."
    )
    assert items["children_daughters"].help_tr == "Kız çocuğunuz yoksa sıfır diyebilirsiniz."
    assert items["children_health_list"].allow_skip and items["family_history_detail"].allow_skip
    assert [v.text_tr for v in items["children_health"].text_variants or ()] == [
        "Çocuğunuzun sürekli bir sağlık sorunu var mı?"
    ]
    assert [v.text_tr for v in items["family_history"].text_variants or ()] == [
        "Anne ya da babanızda bunlardan biri var mı? Birden fazlasını seçebilirsiniz."
    ]
    options = {o.code: o.text_tr for o in items["family_history"].options}
    assert list(options) == ["diabetes", "hypertension", "early_heart", "stroke", "cancer", "other", "none"]
    assert (options["hypertension"], options["stroke"], options["cancer"]) == (
        "Yüksek tansiyon",
        "İnme (felç)",
        "Kanser",
    )
    common = _raw("common")
    family = next(i for i in common["items"] if i["id"] == "family_history")
    aliases = {o["code"]: o.get("aliases_tr") for o in family["options"]}
    assert aliases["hypertension"] == ["tansiyon", "tansiyonu var", "tansiyon hastası"]
    assert aliases["stroke"] == ["felç", "felç geçirdi", "inme geçirdi", "beyin kanaması", "beyin pıhtısı"]
    assert aliases["cancer"] == ["kanserdi", "kanserden", "tümör", "ur"]


def test_children_only_for_adults_and_details_after_a_yes() -> None:
    def active(answers: dict[str, Any]) -> set[str]:
        # Pack revision 33 (decision 151, signed in decision 160): the children block is kadin_dogum's only
        # (test_signoff_r33).
        return set(_frontier("kadin_dogum", answers).active)

    adult = {"age_years": 30, "sex": "kadin"}
    assert "children_any" in active(adult)
    assert "children_any" not in active({"age_years": 17, "sex": "kadin"})
    assert "children_any" not in active({"age_years": "unknown", "sex": "kadin"})
    assert "children_daughters" not in active(adult)
    assert {"children_daughters", "children_sons", "children_health"} <= active(
        {**adult, "children_any": "yes"}
    )
    assert "children_health_list" in active({**adult, "children_any": "yes", "children_health": "yes"})
    assert "family_history_detail" not in active({**adult, "family_history": ["diabetes"]})
    for code in ("other", "cancer"):
        assert "family_history_detail" in active({**adult, "family_history": [code]})


def test_the_family_block_is_last_and_outside_the_budget() -> None:
    pack = REG.pack("kardiyoloji")
    assert set(ADULT) <= order_last_items(pack, {"age_years": 30})
    assert set(CHILD) <= order_last_items(REG.pack("pediatri"), {"age_years": 6})
    # Pack revision 32 (decisions 140, 141; test_signoff_r32): smoking, alcohol and fall risk join the block.
    assert HISTORY_BLOCK == frozenset(ADULT) | {"smoking", "alcohol_use", "fall_risk"}
    answers = {"age_years": 50, "sex": "erkek", "chest_pain_present": "yes"}
    frontier = _frontier("kardiyoloji", answers)
    eligible = list(frontier.eligible)
    assert eligible and not set(eligible[:1]) & HISTORY_BLOCK
    # The department's optional questions keep their room: the block's nine T1 items take none of it.
    assert frontier.t2_allowed


def test_no_children_asks_no_childs_health() -> None:
    acc = SimpleNamespace(waived={}, answerer=None, answers={})
    assert "children_health" not in SessionEngine._waived(acc)
    acc.answers = {"children_daughters": {"value": 0}, "children_sons": {"value": 0}}
    assert "children_health" in SessionEngine._waived(acc)
    acc.answers = {"children_daughters": {"value": 0}, "children_sons": {"value": 1}}
    assert "children_health" not in SessionEngine._waived(acc)


def test_a_relatives_session_asks_the_relatives_wording_before_a_variant() -> None:
    log = _proxy_log("dahiliye")
    seen: dict[str, str] = {}
    for _ in range(80):
        state = ENGINE.replay(log.events)
        if state.screen != "question":
            break
        q = state.question
        seen[q["item_id"]] = q["text_tr"]
        kind = q["kind"]
        value: Any = {"age_years": 40, "sex": "erkek", "siblings_sisters": 0, "siblings_brothers": 0}.get(
            q["item_id"]
        )
        if value is None:
            value = (
                "no"
                if kind == "yes_no"
                else "bilmiyorum"
                if kind == "free_text"
                else q["options"][0]["code"]
                if kind == "single_choice"
                else [q["options"][-1]["code"]]
                if kind == "multi_choice"
                else q["min"] or 0
            )
        log.answer(q["item_id"], value)
    # No sister and no brother: the variant's condition holds, yet a relative gets the relative's wording.
    assert seen["family_history"] == ADULT["family_history"][2]
    # Pack revision 33 (decision 151, signed in decision 160): no adult sibling counts any more
    # (test_signoff_r33).
    assert "siblings_sisters" not in seen


def test_the_story_files_the_block_under_soygecmis() -> None:
    for item_id in (*ADULT, "siblings_sisters"):
        assert NOTE_HEADINGS[note_step(item_id, "history")] == "Soygeçmiş", item_id
    for item_id in ("chronic_illness", "previous_surgery"):
        assert NOTE_HEADINGS[note_step(item_id, "history")] == "Özgeçmiş", item_id


@pytest.mark.parametrize(
    ("story", "codes"),
    [
        ("babam felç geçirdi, annemde de tansiyon var", ["hypertension", "stroke"]),
        ("annem kanserden öldü", ["cancer"]),
        ("babam şeker hastası", ["diabetes"]),
    ],
)
def test_the_story_reads_the_new_family_codes(story: str, codes: list[str]) -> None:
    pack = REG.pack("dahiliye")
    specs = [
        {"item_id": i, "options": [{"code": o.code} for o in it.options], "kind": it.kind}
        for i, it in pack.items.items()
    ]
    found = {i: v for i, v, *_ in cue_facts_from_narrative(story, specs)}
    assert found.get("family_history") == codes


# --------------------------------------------------------------------------- the replies


@pytest.mark.parametrize(
    ("item_id", "text", "want"),
    [
        ("siblings_sisters", "iki tane", [(2, "confident")]),
        ("siblings_sisters", "yok", [(0, "needs_check")]),
        ("siblings_sisters", "hic yok", [(0, "needs_check")]),
        ("siblings_sisters", "kız kardeşim yok", [(0, "needs_check")]),
        ("siblings_sisters", "ben tek çocuğum", [(0, "needs_check")]),
        ("siblings_sisters", "iki ablam bir abim var", [(2, "needs_check")]),
        ("siblings_brothers", "iki ablam bir abim var", [(1, "needs_check")]),
        ("siblings_sisters", "3 kardeşiz", []),
        ("children_any", "evet var", [("yes", "confident")]),
        ("children_any", "çocuğum olmadı", [("no", "confident")]),
        ("children_any", "bir cocugum vardi vefat etti", []),
        ("children_any", "torunum var", []),
        ("children_daughters", "kizim yok iki oglum var", [(0, "needs_check")]),
        ("children_sons", "kizim yok iki oglum var", [(2, "needs_check")]),
        ("children_daughters", "iki oğlum var", []),
        ("children_daughters", "2 kız 1 erkek", [(2, "needs_check")]),
        ("children_sons", "2 kız 1 erkek", [(1, "needs_check")]),
        ("children_health", "yok hepsi saglikli", [("no", "confident")]),
        ("children_health", "kızım şeker hastası", [("yes", "needs_check")]),
        ("children_health", "oglumda epilepsi var", [("yes", "confident")]),
        ("pregnancy", "menopozdayım", [("no", "needs_check")]),
        ("pregnancy", "adetten kesildim çoktan", [("no", "needs_check")]),
        ("pregnancy", "rahmim alındı", [("no", "needs_check")]),
        ("pregnancy", "kızım hamile", []),
    ],
)
def test_count_and_history_replies(item_id: str, text: str, want: list[tuple[object, str]]) -> None:
    got, _ = _read("dahiliye", item_id, text)
    assert got == want, text


def test_a_child_who_died_and_a_we_are_three_ask_again() -> None:
    assert _read("dahiliye", "children_any", "bir çocuğum vardı vefat etti") == ([], "past_event")
    assert _read("dahiliye", "siblings_brothers", "3 kardesiz")[0] == []


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("annemde seker babamda tansiyon var", ["diabetes", "hypertension"]),
        ("annemde seker yok babamda tansiyon var", ["hypertension"]),
        ("babam felc gecirdi", ["stroke"]),
        ("amcam değil babam inme geçirdi", ["stroke"]),
        ("babam kanserden öldü", ["cancer"]),
        ("babam şeker hastası", ["diabetes"]),
        ("babam tansiyon hastası", ["hypertension"]),
        ("abim 45 yasinda bypass oldu", ["early_heart"]),
        ("yok", ["none"]),
    ],
)
def test_family_history_replies(text: str, codes: list[str]) -> None:
    got, _ = _read("dahiliye", "family_history", text)
    assert [v for v, _ in got] == codes, text
    assert all(c == "needs_check" for _, c in got), text


@pytest.mark.parametrize("text", ["bende tansiyon var", "hastası", "kanser değil"])
def test_family_history_must_not_read(text: str) -> None:
    got, _ = _read("dahiliye", "family_history", text)
    assert got == [], text


# --------------------------------------------------------------------------- H9, O-2, O-3


@pytest.mark.parametrize(
    ("age", "asked"),
    [(17, False), (18, True), (45, True), (58, True), (60, True), (61, False), ("unknown", True)],
)
def test_h9_the_pregnancy_question_from_18_to_60(age: object, asked: bool) -> None:
    modules, _ = active_modules(REG.pack("dahiliye"), {"sex": "kadin", "age_years": age})
    assert ("pregnancy" in modules) is asked, age
    modules, _ = active_modules(REG.pack("dahiliye"), {"sex": "erkek", "age_years": 30})
    assert "pregnancy" not in modules


def test_h9_paediatrics_keeps_girls_from_12() -> None:
    modules, _ = active_modules(REG.pack("pediatri"), {"sex": "kadin", "age_years": 13})
    assert "pregnancy" in modules


def test_o2_and_o3_the_abdominal_gynaecology_module_and_the_ectopic_weight_to_60() -> None:
    raw = _raw("ddx_abdominal_pain")
    gate = next(t for t in raw["triggers"] if t["id"] == "t_abd_ddx_gyn")
    ages = [p for p in gate["when"]["all"] if p.get("item") == "age_years"]
    assert [p.get("gte", p.get("lte"))["value"] for p in ages] == [12, 60]
    weights = yaml.safe_load(WEIGHTS.read_text(encoding="utf-8"))
    assert weights["version"] == "0.1.2" and weights["signoff"]["revision"] == 23
    model = ddx.load_model(WEIGHTS)
    text = WEIGHTS.read_text(encoding="utf-8")
    assert "abd_f_age_over_60" in text and "abd_f_age_over_55" not in text
    assert model.sha256


# --------------------------------------------------------------------------- P1 to P3


@pytest.mark.parametrize("item_id", sorted(CHILD))
def test_paediatric_items_are_the_signed_words(item_id: str) -> None:
    item = REG.pack("pediatri").items[item_id]
    assert item.text_tr == CHILD[item_id] and item.tier == "T1" and item.section == "history"


def test_paediatric_history_is_asked_whoever_answers_and_never_in_the_red_core() -> None:
    """No child wording is signed for P1 to P3 (O-6 was not approved): a child who answers is asked them in
    the signed words, which address the parent; who answers never changes the questions (RB-47, P16)."""
    for answerer in ("child", "parent", None):
        acc = SimpleNamespace(waived={}, answerer=answerer, answers={})
        assert not set(CHILD) & SessionEngine._waived(acc)
    frontier = _frontier("pediatri", {"age_years": 9, "sex": "erkek"})
    assert set(CHILD) - {"chronic_illness_list", "surgery_list", "family_history_detail"} <= set(
        frontier.active
    )
    assert all("chronic_illness" not in s for s in red_core_plan(REG.pack("pediatri")))
    early = {o.code: o.text_tr for o in REG.pack("pediatri").items["family_history"].options}["early_heart"]
    assert early == "Annesinde ya da babasında kalp krizi, stent ya da bypass"


# --------------------------------------------------------------------------- O-1 and the clips


def test_o1_the_bridge_line_in_every_language() -> None:
    raw = (PHRASES / "ui_phrases_tr.yaml").read_text(encoding="utf-8")
    phrase = next(p for p in yaml.safe_load(raw)["phrases"] if p["id"] == "family_bridge")
    assert phrase["text_tr"] == BRIDGE and phrase["kind"] == "transition"
    for lang in ("en", "ar", "ru"):
        found = {p.id: p.text for p in load_phrases(PHRASES, lang).phrases}
        assert found["family_bridge"].strip(), lang
    assert "`family_bridge`" in (PHRASES / "SIGNOFF.md").read_text(encoding="utf-8")


def test_the_new_spoken_text_is_1418_characters() -> None:
    assert len(NEW_SPOKEN) == len(set(NEW_SPOKEN)) == 30
    assert sum(len(t) for t in NEW_SPOKEN) == 1418
    assert "1,418 characters" in REVIEW.read_text(encoding="utf-8")
