"""Pack revision 15 (2026-12-14): the consolidated list of 35 items the clinical owner approved ("sign off
approved"), built as proposed and signed by roles only (the clinician, the pharmacist for the medicine and
allergen items, and Vivax Teknoloji) on the owner's instruction. One test (or more) per item; the item
numbers are those of docs/review/clinical-signoff-r15-2026-12-14.md. See content/packs/SIGNOFF.md."""

from __future__ import annotations

import hashlib
import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from test_signoff_r10 import asked_in_order, start
from test_story import a, brief

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.decision_model import (
    _MAX_MULTI_OPTIONS,
    HYPERGLYCAEMIA_CAP_ITEMS,
    MINOR_DISCRIMINATOR_CAP,
    load_tables,
)
from onvizit_protocols.frontier import order_last_items, protected_items, red_completing_items
from onvizit_protocols.medicines import load_lexicons, parse_conditions, parse_medicines
from onvizit_protocols.narrative_fill import OCCASIONAL_NOTE
from onvizit_protocols.red_core import RED_CORE_DEPARTMENT_SLOTS, red_core_plan
from onvizit_protocols.story import CHILD_TEMPLATES, TEMPLATES
from onvizit_protocols.understand import understand

REPO = REPO_PACKS.parent.parent
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
REVIEW = REPO / "docs" / "review" / "clinical-signoff-r15-2026-12-14.md"
SECTION = "## Packs, lexicons, decision tables, staff text and UI strings — revision 15"
NUMBER_SIGNOFF = {"by": "Vivax Teknoloji", "role": "clinician", "at": "2026-12-14"}
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-14"}
VERSIONS = {
    "beyin_cerrahisi": "0.1.5",
    "common": "0.1.7",
    "dahiliye": "0.1.6",
    "ddx_abdominal_pain": "0.1.3",
    "ddx_chest_pain": "0.1.2",
    "ddx_headache": "0.1.3",
    "dermatoloji": "0.1.5",
    "endokrinoloji": "0.1.5",
    "gastroenteroloji": "0.1.5",
    "genel_cerrahi": "0.1.4",
    "gogus_hastaliklari": "0.1.4",
    "hematoloji": "0.1.3",
    "kadin_dogum": "0.1.5",
    "kardiyoloji": "0.1.6",
    "noroloji": "0.1.6",
    "ortopedi": "0.1.5",
}
N, C = "needs_check", "confident"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _section() -> str:
    """The revision-15 section, its line breaks read as spaces."""
    text = SIGNOFF.read_text(encoding="utf-8")
    rest = text[text.index(SECTION) + 3 :]
    return " ".join(rest[: rest.index("\n## ")].split())


def _raw(name: str) -> dict[str, Any]:
    return yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))


def _fires(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> tuple[str, set[str]]:
    from onvizit_protocols.triage import evaluate

    result = evaluate(repo.pack(dept), answers)
    return result.level, set(result.rules_fired)


def _ask(engine: SessionEngine, dept: str, answers: dict[str, Any]) -> list[str]:
    log = start(dept)
    for item, value in answers.items():
        log.answer(item, value)
    return asked_in_order(engine, log, dept, {})


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_15_by_role_only(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (
            15,
            16,
            17,
            18,
            19,
            20,
            21,
            22,
            23,
            24,
            25,
            28,
            29,
            30,
            31,
            32,
            33,
            34,
            35,
            36,
            37,
            38,
            39,
            40,
            41,
        )
    )  # 16, 17: the 2026-12-15 lists
    row = next(line for line in text.splitlines() if line.startswith("| 15 |"))
    assert row.endswith(
        "| `Vivax Teknoloji`, 2026-12-14, on the clinical owner's instruction (clinician, pharmacist and"
        " Vivax Teknoloji, roles only) |"
    )
    section = _section()
    owner = re.search(r"Revisions 1–2: `([^`]+)`", text)
    assert owner is not None
    for where in (row, section, " ".join(REVIEW.read_text(encoding="utf-8").split())):
        assert owner.group(1) not in where
        assert "sign off approved" in where
    assert "No person's name is recorded" in section and "pharmacist" in section
    # Every shipped pack's hash is signed; no number is left unsigned.
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    assert repo.unsigned_values() == []
    # The two items outside this revision are named, never signed.
    assert "ethics approval reference" in section and "legal questions for counsel" in section


def test_review_document_has_one_row_per_item() -> None:
    doc = REVIEW.read_text(encoding="utf-8")
    rows = re.findall(r"^\| (\d+) \|", doc, re.M)
    assert [int(n) for n in rows] == list(range(1, 36))
    assert "2026-12-14" in doc and "sign off approved" in doc


@pytest.mark.parametrize(("name", "version"), sorted(VERSIONS.items()))
def test_changed_packs_carry_their_revision_15_version(name: str, version: str) -> None:
    # Pack revision 16 bumped some again (test_signoff_r16): at least the revision-15 version.
    have = tuple(int(x) for x in _raw(name)["version"].split("."))
    assert have >= tuple(int(x) for x in version.split("."))


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_15_are_signed(repo: PackRegistry, lang: str) -> None:
    section = _section()
    for name in VERSIONS:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        # Pack revision 16 re-signed some of them (test_signoff_r16).
        assert re.search(
            r"pack revision (1[5-9]|2[0-3]) and signed off by Vivax Teknoloji", raw.splitlines()[0]
        ), path
        doc = yaml.safe_load(raw)
        assert doc["draft"] is False and doc["signoff"] in (
            ROLE,
            {**ROLE, "at": "2026-12-15"},
            {**ROLE, "at": "2026-12-16"},
            {**ROLE, "at": "2026-12-18"},
            {**ROLE, "at": "2026-12-19"},
        ), path
        assert f"`i18n/{lang}/{name}.yaml`" in section, path
    status = repo.language_status(lang)
    assert status.complete, status.problems


def _signed_numbers(node: Any) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if isinstance(node, dict):
        if set(node) == {"value", "signoff"}:
            out.append(node["signoff"])
        for v in node.values():
            out += _signed_numbers(v)
    elif isinstance(node, list):
        for v in node:
            out += _signed_numbers(v)
    return out


def test_new_numbers_are_signed_by_role() -> None:
    marks = [m for name in VERSIONS for m in _signed_numbers(_raw(name)) if m.get("at") == "2026-12-14"]
    assert marks and all(m == NUMBER_SIGNOFF for m in marks)


# --------------------------------------------------------------------------- A. safety


def test_item_1_allergy_group_clash_opens_the_reaction_red_flags(repo: PackRegistry) -> None:
    pack = repo.pack("dahiliye")
    clash = pack.items["allergy_group_clash"]
    assert clash.derived_from == "medicine_list" and clash.derived_also_from == ["allergy_list"]
    assert clash.staff_only
    for item_id in ("allergy_hives", "sudden_face_swelling", "breathless_at_rest"):
        item = pack.items[item_id]
        assert item.red_flag and item.tier == "T0" and item.module == "allergy_reaction", item_id
    assert (
        pack.items["allergy_hives"].text_tr
        == "Şu anda vücudunuzda kurdeşen, yani kaşıntılı kabarıklıklar var mı?"
    )
    trig = next(t for t in pack.triggers if t.id == "t_allergy_reaction")
    assert trig.when.item == "allergy_group_clash" and trig.activate_modules == ["allergy_reaction"]
    # A clash alone is at least YELLOW, with the staff note.
    level, fired = _fires(repo, "dahiliye", {"allergy_group_clash": "yes"})
    assert level == "YELLOW" and "y_allergy_group_clash" in fired
    rule = next(r for r in pack.yellow_rules if r.id == "y_allergy_group_clash")
    assert rule.staff_note_tr == (
        "Alerji grubu ile kullanılan ilaç çakışıyor: alerjik tepki açısından değerlendirin"
    )
    # A current reaction is RED with the allergy script.
    for item_id, rule_id in (
        ("allergy_hives", "r_allergy_hives"),
        ("sudden_face_swelling", "r_sudden_face_swelling"),
        ("breathless_at_rest", "r_breathless_at_rest"),
    ):
        level, fired = _fires(repo, "dahiliye", {"allergy_group_clash": "yes", item_id: "yes"})
        assert level == "RED" and rule_id in fired, item_id
    level, fired = _fires(repo, "dahiliye", {"allergy_group_clash": "yes", "allergy_hives": "unknown"})
    assert level == "YELLOW" and "y_allergy_reaction_unknown" in fired
    assert pack.red_scripts["s_red_allergy"] == (
        "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."
    )


def test_item_1_the_clash_asks_the_reaction_questions(engine: SessionEngine) -> None:
    asked = _ask(engine, "dahiliye", {"allergy_group_clash": "yes"})
    for item_id in ("allergy_hives", "sudden_face_swelling", "breathless_at_rest"):
        assert item_id in asked, item_id
    plain = _ask(engine, "dahiliye", {})
    assert "allergy_hives" not in plain


def test_item_1_the_dermatology_and_chest_red_flags_are_still_always_asked(repo: PackRegistry) -> None:
    for dept, item_id in (
        ("dermatoloji", "sudden_face_swelling"),
        ("gogus_hastaliklari", "breathless_at_rest"),
    ):
        pack = repo.pack(dept)
        assert item_id in pack.items and pack.items[item_id].red_flag
        assert pack.items[item_id].module is None, dept  # ask_always: never behind a module
        level, _ = _fires(repo, dept, {item_id: "yes"})
        assert level == "RED", dept


def test_item_1_the_clash_marker_reads_the_signed_allergy_groups() -> None:
    lex = load_lexicons()
    checks = mc.load_checks(lex)
    meds = [e.ingredient for e in parse_medicines("Largopen kullanıyorum", lex) if e.ingredient]
    assert meds
    assert mc.allergy_group_clash(meds, ["penisilin"], lex, checks)
    assert not mc.allergy_group_clash(meds, ["fistik"], lex, checks)
    assert mc.BLOOD_THINNER_CLASSES == frozenset({"antiplatelet", "anticoagulant"})


def test_item_2_a_t1_input_that_completes_a_red_rule_is_asked_first(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    # Pack revision 19 (sign-off item 1): T2 inputs too (test_signoff_r19).
    assert pack.red_completion_tiers == frozenset({"T1", "T2"})
    # r_cp_breathless: breathlessness confirmed, pain now (T1) would complete the rule.
    assert pack.items["pain_present"].tier == "T1"
    assert red_completing_items(pack, {"cp_breathless": "yes"}, ["pain_present"]) == {"pain_present"}
    assert red_completing_items(pack, {"cp_breathless": "no"}, ["pain_present"]) == frozenset()
    assert red_completing_items(pack, {}, ["pain_present"]) == frozenset()
    # Only listed tiers are lifted (a T0 input is asked first anyway).
    assert red_completing_items(pack, {"cp_breathless": "yes"}, ["cp_crescendo"]) == frozenset()


def test_item_3_exertional_chest_pain_protects_radiation_and_duration(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    row = {"cp_trigger": "exertion", "cp_relief_rest": "yes"}
    assert {"cp_radiation", "cp_duration"} <= protected_items(pack, row)
    assert "cp_radiation" not in protected_items(pack, {"cp_trigger": "exertion", "cp_relief_rest": "no"})
    raw = next(p for p in _raw("kardiyoloji")["protected"] if p["id"] == "p_cp_exertional_core")
    assert raw["items"] == ["cp_radiation", "cp_duration"]


# --------------------------------------------------------------------------- B. gating


def test_item_4_the_bleeding_screen_needs_a_context(repo: PackRegistry, engine: SessionEngine) -> None:
    pack = repo.pack("genel")
    assert pack.items["severe_bleeding"].module == "bleeding_screen"
    assert (
        pack.items["on_blood_thinner"].staff_only
        and pack.items["on_blood_thinner"].derived_from == "medicine_list"
    )
    assert "severe_bleeding" not in _ask(engine, "genel", {})
    assert "severe_bleeding" in _ask(engine, "genel", {"on_blood_thinner": "yes"})
    # Injury or bleeding answers of a department open it too; hematoloji always asks it.
    openers = {
        "ortopedi": "recent_injury",
        "dahiliye": "blood_vomit_stool",
        "gastroenteroloji": "blood_vomit_stool",
    }
    for dept, item_id in openers.items():
        p = repo.pack(dept)
        assert any(t.when.item == item_id and "bleeding_screen" in t.activate_modules for t in p.triggers), (
            dept
        )
    assert repo.pack("hematoloji").items["severe_bleeding"].module is None  # ask_always
    # Its why line, owner-approved wording 2026-12-14 (no longer "we ask everyone"), in every language.
    why = {
        "tr": "Anlattıklarınız kanama riskini artırabileceği için soruyoruz, acil bir durumu kaçırmamak "
        "için.",
        "en": "We ask because what you have told us may raise the risk of bleeding, so that we do not miss "
        "anything urgent.",
        "ar": "نسأل لأن ما ذكرتموه قد يزيد من خطر النزيف، حتى لا يفوتنا أي أمر عاجل.",
        "ru": "Мы спрашиваем, потому что то, что вы рассказали, может повышать риск кровотечения, чтобы не "
        "пропустить ничего срочного.",
    }
    assert pack.items["severe_bleeding"].why_tr == why["tr"]
    for lang in ("en", "ar", "ru"):
        assert repo.localized("genel", lang).why["severe_bleeding"] == why[lang], lang
    assert "herkese" not in pack.items["severe_bleeding"].why_tr
    review = REVIEW.read_text(encoding="utf-8")
    assert "| 4a |" in review and "owner-approved wording 2026-12-14" in review
    # Its RED rule is unchanged (P6 for the screen when it is asked).
    level, _ = _fires(repo, "genel", {"severe_bleeding": "yes"})
    assert level == "RED"


def test_item_5_the_risk_screen_is_last_under_40_outside_three_departments(repo: PackRegistry) -> None:
    items = {"high_cholesterol", "hypertension", "diabetes"}
    young = {"age_years": 35}
    assert items <= order_last_items(repo.pack("dahiliye"), young)
    # Pack revision 23: the family block is last at every age (``ol_family_block``; test_signoff_r23).
    assert not items & order_last_items(repo.pack("dahiliye"), {"age_years": 40})
    for dept in ("kardiyoloji", "endokrinoloji", "nefroloji"):
        assert not (items & order_last_items(repo.pack(dept), young)), dept
    row = _raw("common")["order_last"][0]
    assert row["when"]["lt"] == {"value": 40, "signoff": NUMBER_SIGNOFF}
    assert row["except_departments"] == ["kardiyoloji", "endokrinoloji", "nefroloji"]


def test_item_5_the_risk_screen_waits_behind_the_other_questions(engine: SessionEngine) -> None:
    older = _ask(engine, "dahiliye", {"age_years": 50, "sex": "erkek"})
    younger = _ask(engine, "dahiliye", {"age_years": 30, "sex": "erkek"})
    assert "high_cholesterol" in older
    risk = {"high_cholesterol", "hypertension", "diabetes"}
    asked = [i for i in younger if i in risk]
    # Under 40 the screen comes after every other question (or is left out by the budget).
    assert all(younger.index(i) >= len(younger) - len(asked) for i in asked), younger


def test_item_6_the_menopause_item_from_45_or_with_a_gynaecological_complaint(repo: PackRegistry) -> None:
    pack = repo.pack("dermatoloji")
    assert "periods_stopped" in protected_items(pack, {"age_years": 45})
    assert "periods_stopped" not in protected_items(pack, {"age_years": 44})
    trig = next(t for t in _raw("common")["triggers"] if t["id"] == "t_ddx_menstrual")
    assert {"item": "age_years", "gte": {"value": 45, "signoff": NUMBER_SIGNOFF}} in trig["when"]["all"]
    gyn = repo.pack("kadin_dogum")
    assert any(t.id == "t_ddx_menstrual_gyn" for t in gyn.triggers)
    abd = repo.pack("dahiliye")
    t = next(t for t in abd.triggers if t.id == "t_ddx_menstrual_abd_bleeding")
    assert t.when.item == "abd_vaginal_bleeding" and t.activate_modules == ["ddx_menstrual"]


WHY = {
    "diabetes": "Şeker hastalığı birçok şikâyeti etkileyebilir, bu yüzden soruyoruz.",
    "hypertension": "Yüksek tansiyon birçok şikâyeti etkileyebilir, bu yüzden soruyoruz.",
    "high_cholesterol": (
        "Kolesterol, kalp ve damar sağlığınızı değerlendirmek için önemli bir bilgi, bu yüzden soruyoruz."
    ),
    "periods_stopped": (
        "Adetlerin durumu bazı şikâyetleri doğru anlamamıza yardımcı olur, bu yüzden soruyoruz."
    ),
}


@pytest.mark.parametrize(("item_id", "why"), sorted(WHY.items()))
def test_item_7_why_lines(repo: PackRegistry, item_id: str, why: str) -> None:
    assert repo.pack("dahiliye").items[item_id].why_tr == why
    for lang in ("en", "ar", "ru"):
        assert repo.localized("dahiliye", lang).why.get(item_id), (lang, item_id)


# --------------------------------------------------------------------------- C. new questions

NEW_ITEMS = {
    ("ddx_headache", "ha_nausea"): "Baş ağrınızla birlikte mide bulantınız oluyor mu?",
    ("gogus_hastaliklari", "reliever_per_week"): (
        "Nefes açıcı (kurtarıcı) spreyinizi haftada kaç kez kullanıyorsunuz?"
    ),
    ("gogus_hastaliklari", "night_waking_per_week"): (
        "Nefes darlığı, öksürük ya da hırıltı yüzünden haftada kaç gece uyanıyorsunuz?"
    ),
    ("dahiliye", "nocturia"): "Gece idrara çıkmak için uykudan kalkıyor musunuz?",
    ("endokrinoloji", "dry_mouth"): "Ağzınızda sık sık kuruluk oluyor mu?",
    ("gogus_hastaliklari", "wheeze"): (
        "Nefes alıp verirken göğsünüzden hırıltı ya da ıslık gibi bir ses geliyor mu?"
    ),
    ("common", "allergy_more"): "Başka alerjiniz var mı? Varsa adını söyleyebilirsiniz.",
}


@pytest.mark.parametrize(("where", "text"), sorted(NEW_ITEMS.items()))
def test_items_8_to_13_new_questions(repo: PackRegistry, where: tuple[str, str], text: str) -> None:
    source, item_id = where
    dept = {"ddx_headache": "noroloji", "common": "genel"}.get(source, source)
    item = repo.pack(dept).items[item_id]
    assert item.text_tr == text and not item.red_flag and item.tier in ("T1", "T2")


def test_item_8_headache_nausea_is_in_the_headache_set(repo: PackRegistry) -> None:
    item = repo.pack("noroloji").items["ha_nausea"]
    assert item.module == "ha_ddx" and item.kind == "yes_no" and item.label_tr == "Baş ağrısıyla bulantı"


def test_item_9_asthma_frequencies_are_signed_numbers(repo: PackRegistry) -> None:
    pack = repo.pack("gogus_hastaliklari")
    reliever, nights = pack.items["reliever_per_week"], pack.items["night_waking_per_week"]
    assert (reliever.kind, reliever.min, reliever.max) == ("number", 0, 100)
    assert (nights.kind, nights.min, nights.max) == ("number", 0, 7)
    assert reliever.help_tr == "Kullanmıyorsanız sıfır deyin."
    assert reliever.module == nights.module == "asthma_control"
    trig = next(t for t in pack.triggers if t.id == "t_asthma_control")
    assert "asthma_control" in trig.activate_modules


def test_item_10_nocturia_and_dry_mouth_in_the_hyperglycaemia_set(repo: PackRegistry) -> None:
    for dept in ("dahiliye", "endokrinoloji"):
        pack = repo.pack(dept)
        for item_id in ("nocturia", "dry_mouth", "polyphagia"):
            # Pack revision 43 (test_urine_screen): dahiliye asks it only after frequent urination.
            module = "nocturia_detail" if (dept, item_id) == ("dahiliye", "nocturia") else "hyperglycaemia"
            assert pack.items[item_id].module == module and pack.items[item_id].tier == "T2", dept


def test_item_12_worst_severity_is_asked_when_not_told(repo: PackRegistry) -> None:
    pack = repo.pack("genel")
    item = pack.items["severity_worst"]
    assert item.kind == "scale" and item.label_tr == "En kötü anındaki şiddet (sorulan)"
    assert item.text_tr == pack.items["severity_peak"].text_tr
    trig = next(t for t in pack.triggers if t.id == "t_severity_worst")
    assert trig.activate_modules == ["severity_worst"]


def test_item_13_another_allergy_follows_the_allergy_list(repo: PackRegistry) -> None:
    pack = repo.pack("genel")
    item = pack.items["allergy_more"]
    assert item.kind == "free_text" and item.allow_skip
    assert "allergy_list" in pack.predecessors["allergy_more"]


# --------------------------------------------------------------------------- D. wording

CLARIFY = {
    ("genel", "pain_present"): "Şu an, bu anda, vücudunuzun bir yeri ağrıyor mu?",
    ("dahiliye", "abd_sudden_severe"): "Karın ağrınız bir anda mı başladı ve çok mu kuvvetli?",
    ("gastroenteroloji", "abd_sudden_severe"): "Karnınızdaki ağrı bir anda mı başladı ve çok mu kuvvetli?",
    ("dermatoloji", "rash_fever_widespread"): "Hem vücudunuzda yaygın bir döküntü hem de ateşiniz var mı?",
    ("dahiliye", "drowsy_confused"): "Kafanız karışık mı, ya da uyanık kalmakta çok mu zorlanıyorsunuz?",
    ("dahiliye", "chronic_conditions"): (
        "Bir doktor size bu hastalıklardan birinin olduğunu söyledi mi? Olanları seçebilirsiniz."
    ),
    ("dahiliye", "abd_no_stool_gas"): (
        "Ağrınız başladığından beri gazınız hiç çıkmadı mı, ya da hiç tuvalete çıkamadınız mı?"
    ),
}


@pytest.mark.parametrize(("where", "text"), sorted(CLARIFY.items()))
def test_item_14_clarify_templates(repo: PackRegistry, where: tuple[str, str], text: str) -> None:
    dept, item_id = where
    assert repo.pack(dept).clarify[item_id] == text


SIMPLE = {
    ("dahiliye", "blood_vomit_stool"): (
        "Kustuğunuzda kan geldi mi, ya da büyük tuvalette kan ya da kapkara bir kaka gördünüz mü?"
    ),
    ("dahiliye", "drowsy_confused"): (
        "Son günlerde çok uykulu oldunuz mu, ya da ne yaptığınızı, nerede olduğunuzu karıştırdınız mı?"
    ),
    ("ortopedi", "bladder_bowel_change"): (
        "Bel ağrınızla birlikte çişinizi ya da büyük tuvaletinizi tutmakta yeni bir sorun başladı mı?"
    ),
    ("dahiliye", "abd_no_stool_gas"): (
        "Ağrı başladığından beri hiç gaz çıkaramıyor ya da hiç büyük tuvalete çıkamıyor musunuz?"
    ),
}


@pytest.mark.parametrize(("where", "text"), sorted(SIMPLE.items()))
def test_item_15_plain_wording(repo: PackRegistry, where: tuple[str, str], text: str) -> None:
    dept, item_id = where
    assert repo.pack(dept).items[item_id].text_simple_tr == text


def test_item_15_not_understood_shows_the_plain_wording_first(engine: SessionEngine) -> None:
    log = Log().start("dahiliye")
    log.answer("blood_vomit_stool", "not_understood")
    q = engine.replay(log.events).question
    assert q is not None and q["item_id"] == "blood_vomit_stool"
    assert q["text_tr"] == SIMPLE[("dahiliye", "blood_vomit_stool")]


def test_item_16_recent_onset_variant(engine: SessionEngine, repo: PackRegistry) -> None:
    item = repo.pack("noroloji").items["ha_progressive"]
    assert item.text_tr == (
        "Baş ağrınız son günlerde ya da haftalarda giderek daha sık ya da daha şiddetli hâle geldi mi?"
    )
    assert item.text_variants and item.text_variants[0].text_tr == (
        "Baş ağrınız başladığından bu yana giderek daha sık ya da daha şiddetli hâle geldi mi?"
    )
    pack = repo.pack("noroloji")
    variants = pack.variants["ha_progressive"]
    from onvizit_protocols.triage import evaluate_predicate

    assert evaluate_predicate(variants[0].when, {"onset": "today"})
    assert evaluate_predicate(variants[0].when, {"onset_unit": "gun", "onset_amount": 5})
    assert not evaluate_predicate(variants[0].when, {"onset_unit": "hafta", "onset_amount": 3})


def test_item_17_medicines_said_readback() -> None:
    assert TEMPLATES["patient"]["tr"]["medicines_said"] == "Kullandığınız ilaçlar: {value}."
    assert TEMPLATES["staff"]["tr"]["medicines_said"] == "Kullandığını söylediği ilaçlar: {value}."
    assert CHILD_TEMPLATES["patient"]["tr"]["medicines_said"] == ("Çocuğunuzun kullandığı ilaçlar: {value}.")
    for lang in ("en", "ar", "ru"):
        assert "{value}" in TEMPLATES["patient"][lang]["medicines_said"], lang
    regular = brief("kardiyoloji", {"current_medicines": a("yes"), "medicine_list": a("Beloc")})
    said = brief("kardiyoloji", {"current_medicines": a("no"), "medicine_list": a("Beloc")})
    assert "Düzenli olarak şu ilaçları kullanıyorsunuz: Beloc" in regular
    assert "Kullandığınız ilaçlar: Beloc" in said


# --------------------------------------------------------------------------- E. options and lexicons


def test_item_20_the_weal_option_is_split(repo: PackRegistry) -> None:
    item = repo.pack("dermatoloji").items["skin_appearance"]
    codes = [o.code for o in item.options]
    assert "kirmizi_kabarik" not in codes and {"kirmizi", "kabarik"} <= set(codes)
    texts = {o.code: o.text_tr for o in item.options}
    assert texts["kirmizi"] == "Kırmızı" and texts["kabarik"] == "Kabarık"
    terms = item_terms(repo.pack("dermatoloji"), "skin_appearance")
    got = understand(terms, "kırmızı ve kabarık")
    assert [c.value for c in got.candidates] == ["kirmizi", "kabarik"]
    got = understand(terms, "kirmizi, bi de kuruyup catliyo")
    assert {c.value for c in got.candidates} == {"kirmizi", "kuru_catlak"}


def test_item_21_animal_label(repo: PackRegistry) -> None:
    item = next(
        i
        for i in repo.pack("gogus_hastaliklari").items.values()
        if any(o.code == "animals" for o in i.options or ())
    )
    assert (
        next(o.text_tr for o in item.options if o.code == "animals") == "Kedi, köpek, kuş ya da başka hayvan"
    )


def test_item_22_quality_aliases(repo: PackRegistry) -> None:
    pack = repo.pack("genel")
    terms = item_terms(pack, "pain_qualities")
    assert "batici" in [c.value for c in understand(terms, "batıyo").candidates]
    # Pack revision 16 (item 6): "sızlıyor" moved from "Diğer" to its own option "Sızlayıcı".
    assert "sizlayici" in [c.value for c in understand(terms, "sızlıyor").candidates]
    derm = item_terms(repo.pack("dermatoloji"), "skin_appearance")
    assert "kirmizi" in [c.value for c in understand(derm, "kızarık").candidates]


def test_item_23_kirec_is_osteoarthritis() -> None:
    lex = load_lexicons()
    assert lex.conditions.version == "1.1.1" and lex.conditions.signoff["revision"] == 15
    assert lex.conditions.signoff["at"] == "2026-12-14" and lex.conditions.signoff["role"] == "clinician"
    found = [e.name for e in parse_conditions("dizimde kireç var", lex) if e.name]
    assert found == ["Kireçlenme"]
    digest = hashlib.sha256((REPO / "content" / "lexicon" / "conditions_tr.yaml").read_bytes()).hexdigest()
    assert digest in _section()


@pytest.mark.parametrize(
    "text",
    ["duzenli yok, agrı kesici iciyom arada", "ara sıra içiyorum", "lazım olunca ağrı kesici içiyorum"],
)
def test_item_24_as_needed_use_is_a_checked_yes(repo: PackRegistry, text: str) -> None:
    terms = item_terms(repo.pack("ortopedi"), "current_medicines")
    assert [(c.value, c.confidence) for c in understand(terms, text).candidates] == [("yes", N)]


def test_item_24_the_note_and_the_denials_stay(repo: PackRegistry) -> None:
    from onvizit_protocols.narrative_fill import medicine_facts_from_narrative

    assert OCCASIONAL_NOTE == "Ara sıra"
    terms = item_terms(repo.pack("ortopedi"), "current_medicines")
    assert [c.value for c in understand(terms, "hayır, ilaç kullanmıyorum").candidates] == ["no"]
    assert understand(terms, "annem ara sıra ağrı kesici içiyor").abstain == "other_person"
    specs = [
        {"item_id": i, "kind": k, "label_tr": i}
        for i, k in (("medicine_list", "free_text"), ("current_medicines", "yes_no"))
    ]
    facts = {
        i: v
        for i, v, _ in medicine_facts_from_narrative(
            "agri kesici iciyom arada", specs, False, load_lexicons()
        )
    }
    assert facts.get("current_medicines") == "yes"
    assert facts.get("medicine_list") == f"{OCCASIONAL_NOTE}: ağrı kesici"


# --------------------------------------------------------------------------- F. decision tables and flow


def test_item_25_hyperglycaemia_caps_the_abdominal_discriminators() -> None:
    assert HYPERGLYCAEMIA_CAP_ITEMS == ("polyuria", "polydipsia")
    assert MINOR_DISCRIMINATOR_CAP == 2


def test_item_26_atopy_before_surgery_in_dermatology(repo: PackRegistry) -> None:
    raw = _raw("dermatoloji")
    assert {"before": "atopy_history", "after": "previous_surgery"} in raw["precedence"]
    assert "atopy_history" in repo.pack("dermatoloji").predecessors["previous_surgery"]


def test_item_26_the_dermatology_table_keeps_the_old_likelihoods() -> None:
    path = REPO / "content" / "decision" / "dermatoloji.yaml"
    raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    # Pack revision 33 (decision 155, signed in decision 160; test_signoff_r33): one alert row more,
    # likelihoods unchanged; the table is signed again in revision 33.
    assert raw["version"] == "0.1.4" and raw["signoff"] == {
        "role": "clinician",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-23",
        "revision": 33,
        "decision": 160,
    }
    look = raw["likelihoods"]["skin_appearance"]
    red, raised = look["options"].index("kirmizi"), look["options"].index("kabarik")
    for row in look["p_each"].values():
        assert row[red] == row[raised]
    assert load_tables(REPO / "content" / "decision")["dermatoloji"]
    assert _MAX_MULTI_OPTIONS == 7


def test_item_28_gastro_red_core_asks_the_orthostatic_item(repo: PackRegistry) -> None:
    # Pack revision 19 (sign-off item 12): kardiyoloji's radiation and nausea slots (test_signoff_r19).
    assert RED_CORE_DEPARTMENT_SLOTS["gastroenteroloji"] == (("abd_faint",),)
    assert set(RED_CORE_DEPARTMENT_SLOTS) == {"gastroenteroloji", "kardiyoloji"}
    assert ["abd_faint"] in red_core_plan(repo.pack("gastroenteroloji"))
    assert ["abd_faint"] not in red_core_plan(repo.pack("dahiliye"))


@pytest.mark.parametrize("dept", ["noroloji", "beyin_cerrahisi"])
def test_item_29_fingerstick_glucose_note(repo: PackRegistry, dept: str) -> None:
    rule = next(r for r in repo.pack(dept).yellow_rules if r.id == "y_neuro_red_diabetes_glucose")
    assert rule.staff_note_tr == (
        "Kapiller kan şekeri: şeker hastası, nörolojik acil belirti (düşük şeker inmeyi taklit edebilir)"
    )


def test_item_30_cap_constants_and_age_cost_are_signed_as_they_stand() -> None:
    from onvizit_protocols import decision_model as dm

    assert dm.MINOR_DISCRIMINATOR_CAP == 2 and dm._MILD_SEVERITY_BELOW == 7
    assert dm._AGE_COSTS == {"periods_stopped": (40.0, 600.0)}
    assert "MINOR_DISCRIMINATOR_CAP = 2" in _section()


# --------------------------------------------------------------------------- G. earlier lists


def test_item_31_round_14_items(repo: PackRegistry) -> None:
    assert repo.pack("dahiliye").items["blood_vomit_stool"].label_tr == (
        "Kusmukta kan / dışkıda kan ya da kapkara (siyah) dışkı"
    )
    assert repo.pack("kardiyoloji").items["chronic_cough"].text_tr == (
        "Haftalardır ya da daha uzun süredir devam eden bir öksürüğünüz var mı?"
    )
    act = repo.pack("ortopedi").items["aggravating_activity"]
    assert act.kind == "multi_choice" and [o.text_tr for o in act.options] == [
        "Yürürken",
        "Merdiven çıkarken ya da inerken",
        "Oturduğum yerden kalkarken",
        "Bir şey kaldırırken",
        "Dinlenirken de artıyor",
        "Hiçbiri",
    ]
    sites = repo.pack("dermatoloji").items["skin_sites"]
    assert ("parmak_arasi", "El parmak araları") in [(o.code, o.text_tr) for o in sites.options]
    # "glifo" (round-14 m7) already reads Glifor, checked: the medicine lexicon is unchanged.
    entry = next(e for e in parse_medicines("glifo", load_lexicons()) if e.name)
    assert entry.name == "Glifor" and entry.status == "check"


def test_item_33_allergen_lexicon_is_signed_by_the_pharmacist() -> None:
    a = load_lexicons().allergens
    assert a is not None and a.status == "signed" and a.version == "1.1.0"
    assert a.signoff == {
        "role": "pharmacist",
        "recorded_by": "Vivax Teknoloji",
        "on_instruction_of": "clinical owner",
        "at": "2026-12-14",
        "revision": 15,
    }
    digest = hashlib.sha256((REPO / "content" / "lexicon" / "allergens_tr.yaml").read_bytes()).hexdigest()
    assert digest in _section()


def test_items_18_19_32_34_35_are_recorded() -> None:
    section = _section()
    for words in (
        "Yaklaşık {n} soru kaldı.",  # 18
        "({complaint} için)",  # 19
        "(hasta {what} olmadığını belirtti)",  # 32
        "`siteAsk`",  # 34
        "`research.*`",  # 35
    ):
        assert words in section, words
