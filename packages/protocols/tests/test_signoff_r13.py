"""Pack revision 13 (2026-12-13): the clinical owner's decisions on the sim review r12 findings C3 (ii)/(iii),
M7, M10, M5, M9 and the minor joint-swelling finding, built and signed in the roles of revision 11 (the
clinician, the pharmacist and Vivax Teknoloji, roles only) on the owner's instruction. See
content/packs/SIGNOFF.md."""

from __future__ import annotations

import re

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log
from test_signoff_r12 import _session, _specs

from onvizit_protocols import PackRegistry, SessionEngine, ddx
from onvizit_protocols.body_sites import load_body_sites
from onvizit_protocols.decision_model import load_tables
from onvizit_protocols.frontier import protected_items
from onvizit_protocols.i18n import RED_OPENING, RED_SCRIPT_OPENING
from onvizit_protocols.medicines import load_lexicons, parse_medicines

REPO = REPO_PACKS.parent.parent
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
WEIGHTS = REPO / "content" / "ddx" / "weights.yaml"
SECTION = "## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 13"
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-13"}
NEW_HA = ("ha_morning_worse", "ha_vomiting", "ha_visual")
RAISED = ("ha_wakes_from_sleep", "ha_positional", "ha_valsalva", *NEW_HA)
SKIN = (
    "skin_sites",
    "skin_appearance",
    "skin_spreading",
    "skin_itch",
    "skin_new_contact",
    "skin_wet_work",
    "atopy_history",
)
# Every pack with a RED script (revision 13 changed each), plus the packs with new items.
VERSIONS = {
    "beyin_cerrahisi": "0.1.4",
    "common": "0.1.6",
    "common_cocuk": "0.1.3",
    "common_genel": "0.1.2",
    "dahiliye": "0.1.5",
    "ddx_abdominal_pain": "0.1.2",
    "ddx_chest_pain": "0.1.1",
    "ddx_headache": "0.1.2",
    "dermatoloji": "0.1.4",
    "dis_hekimligi": "0.1.3",
    "endokrinoloji": "0.1.4",
    "enfeksiyon_hastaliklari": "0.1.3",
    "gastroenteroloji": "0.1.4",
    "genel_cerrahi": "0.1.3",
    "gogus_hastaliklari": "0.1.3",
    "goz_hastaliklari": "0.1.3",
    "kadin_dogum": "0.1.4",
    "kalp_damar_cerrahisi": "0.1.3",
    "kardiyoloji": "0.1.5",
    "kulak_burun_bogaz": "0.1.3",
    "noroloji": "0.1.5",
    "ortopedi": "0.1.4",
    "psikiyatri": "0.1.3",
    "tibbi_onkoloji": "0.1.3",
    "uroloji": "0.1.3",
}
STAFF_WORDING = "Doğrulanmamış kırmızı bayrak (hikâyeden)"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def _section() -> str:
    text = SIGNOFF.read_text(encoding="utf-8")
    section = text[text.index(SECTION) :]
    return section[: section.index("\n## ", 1)]


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_13(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert re.search(
        r"^\| 13 \| .*`Vivax Teknoloji`, 2026-12-13, on the clinical owner's instruction", text, re.M
    )
    # revision 14: lexicons; revision 15: the 2026-12-14 approved list
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (
            13,
            14,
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
    )
    section = _section()
    for words in (
        "ha_morning_worse",
        "y_ha_new_pattern_raised_pressure",
        "p_skin_wet_work_hand",
        "Görevliye haber verildi.",
        "glukofen",
        "joint_swelling",
        STAFF_WORDING,
    ):
        assert words in section, words
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    # Roles only: nobody is named for revision 13; the pharmacist signs the medicine lexicon line.
    row = next(line for line in text.splitlines() if line.startswith("| 13 |"))
    assert "ArioMoniri" not in row and "ArioMoniri" not in section
    assert "pharmacist" in row and "pharmacist" in section
    assert repo.unsigned_values() == []


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_13_are_signed(repo: PackRegistry, lang: str) -> None:
    section = _section()
    for name in VERSIONS:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        # Pack revision 15 re-signed every translation whose Turkish pack it changed (test_signoff_r15).
        assert re.search(r"pack revision (1[35-9]|2[0-3])", raw.splitlines()[0]), path
        doc = yaml.safe_load(raw)
        assert doc["draft"] is False and doc["signoff"] in (
            ROLE,
            {**ROLE, "at": "2026-12-14"},
            {**ROLE, "at": "2026-12-15"},
            {**ROLE, "at": "2026-12-16"},
            {**ROLE, "at": "2026-12-18"},
            {**ROLE, "at": "2026-12-19"},
        ), path
        assert f"`i18n/{lang}/{name}.yaml`" in section, path
    assert repo.language_status(lang).complete


def test_pack_versions_are_bumped() -> None:
    for name, version in VERSIONS.items():
        doc = yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))
        # Pack revision 15 bumped some again (test_signoff_r15): at least the revision-13 version.
        have = tuple(int(x) for x in doc["version"].split("."))
        assert have >= tuple(int(x) for x in version.split(".")), name


# --------------------------------------------------------------------------- C3: headache


def test_new_raised_pressure_items(repo: PackRegistry) -> None:
    for d in repo.departments():
        if d.code == "pediatri":
            continue
        pack = repo.pack(d.code)
        for item in NEW_HA:
            it = pack.items[item]
            assert it.kind == "yes_no" and it.tier == "T2" and it.module == "ha_ddx", (d.code, item)
            assert not it.red_flag and it.text_tr.count("?") == 1, item
        tier = "T1" if d.code in {"noroloji", "beyin_cerrahisi"} else "T2"
        assert pack.items["ha_progressive"].tier == tier, d.code


def test_a_progressive_or_new_headache_protects_all_six(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    for answers in ({"ha_progressive": "yes"}, {"ha_pattern_change": "yes"}):
        assert set(RAISED) <= protected_items(pack, answers)
    assert not set(RAISED) & protected_items(pack, {"ha_progressive": "no", "ha_pattern_change": "no"})


def test_the_gates_come_before_the_raised_pressure_questions(repo: PackRegistry) -> None:
    pack = repo.pack("noroloji")
    for item in RAISED:
        assert {"ha_progressive", "ha_pattern_change"} <= set(pack.predecessors.get(item, ())), item


@pytest.mark.parametrize(
    ("answers", "level"),
    [
        ({"ha_pattern_change": "yes", "ha_morning_worse": "yes"}, "YELLOW"),
        ({"ha_pattern_change": "yes", "ha_vomiting": "unknown"}, "YELLOW"),
        ({"ha_pattern_change": "yes", "ha_positional": "yatinca_artar"}, "YELLOW"),
        ({"ha_pattern_change": "yes", "ha_wakes_from_sleep": "unknown"}, "YELLOW"),
        ({"ha_pattern_change": "yes", "ha_visual": "yes"}, "YELLOW"),
        ({"ha_pattern_change": "yes", "ha_valsalva": "yes"}, "YELLOW"),
        ({"ha_pattern_change": "yes", "ha_positional": "degismiyor", "ha_vomiting": "no"}, "GREEN"),
        ({"ha_pattern_change": "no", "ha_morning_worse": "yes", "ha_vomiting": "unknown"}, "GREEN"),
    ],
)
def test_a_new_headache_with_a_raised_pressure_answer_is_yellow(
    engine: SessionEngine, answers: dict[str, str], level: str
) -> None:
    log = Log().start("noroloji")
    log.answer("headache_present", "yes")
    for item, value in answers.items():
        log.answer(item, value)
    triage = engine.replay(log.events).triage
    assert triage["level"] == level, triage
    assert ("y_ha_new_pattern_raised_pressure" in triage["rules_fired"]) == (level == "YELLOW")


def test_headache_ddx_features_for_the_new_items(repo: PackRegistry) -> None:
    model = ddx.load_model(WEIGHTS)
    headache = next(cs for cs in model.sets if cs.id == "headache")
    read = {f.id: f for f in headache.features}
    for fid, item in (
        ("ha_f_morning_worse", "ha_morning_worse"),
        ("ha_f_vomiting", "ha_vomiting"),
        ("ha_f_visual", "ha_visual"),
    ):
        assert fid in read, fid
        assert read[fid].weights.get("mass_raised_icp", 0) > 0, fid
        assert item in read[fid].items, fid
    for dept in ("noroloji", "beyin_cerrahisi"):
        assert ddx.validate_model(model, repo.pack(dept), ["headache"], strict=False) == []
    weights = yaml.safe_load(WEIGHTS.read_text(encoding="utf-8"))
    assert (weights["signoff"]["revision"], weights["version"]) in ((13, "0.1.1"), (23, "0.1.2"))  # 23: O-3


P7_STORY = "basim agriyor, sabahlari daha kotu, her gun artiyor, midem bulaniyor"


def test_owner_case_p7_new_morning_headache_is_yellow(engine: SessionEngine) -> None:
    """Sim review r12 P7: a 45-year-old woman in beyin_cerrahisi, a new morning-predominant headache came
    out GREEN; the progressive question was never asked. Now it is asked before the raised-pressure
    questions, the new ones are asked, and the visit is YELLOW."""
    answers = {
        "headache_present": "yes",
        "ha_pattern_change": "yes",
        "ha_morning_worse": "yes",
        "ha_valsalva": "unknown",
    }
    asked, state = _session(engine, "beyin_cerrahisi", P7_STORY, answers)
    assert state.screen == "summary"
    assert "ha_progressive" in asked
    assert set(RAISED) <= set(asked), asked
    first_raised = min(asked.index(i) for i in RAISED)
    assert asked.index("ha_progressive") < first_raised, asked
    assert state.triage["level"] == "YELLOW"
    assert "y_ha_new_pattern_raised_pressure" in state.triage["rules_fired"]


# --------------------------------------------------------------------------- M7: dermatology


def test_dermatology_table_has_likelihoods_for_the_skin_items(repo: PackRegistry) -> None:
    table = load_tables(REPO / "content" / "decision")["dermatoloji"]
    for item in SKIN:
        assert item in table.items, item
    raw = yaml.safe_load((REPO / "content" / "decision" / "dermatoloji.yaml").read_text(encoding="utf-8"))
    assert raw["version"] >= "0.1.2" and raw["signoff"]["revision"] in (
        13,
        15,
        33,
    )  # 15: weal split (r15-20); 33: decision 160
    lk = raw["likelihoods"]
    assert lk["skin_wet_work"]["p_yes"]["eczema_dermatitis"] > lk["skin_wet_work"]["p_yes"]["default"]
    atopy = lk["atopy_history"]["p_yes"]
    assert atopy["eczema_dermatitis"] > atopy["default"] and atopy["urticaria_allergy"] > atopy["default"]
    look = lk["skin_appearance"]
    pullu = look["options"].index("pullu")
    assert max(look["p_each"], key=lambda h: look["p_each"][h][pullu]) == "psoriasis"
    weal = look["options"].index("kabarik")  # r15: kirmizi_kabarik split into kirmizi and kabarik
    assert max(look["p_each"], key=lambda h: look["p_each"][h][weal]) == "urticaria_allergy"
    dry = look["options"].index("kuru_catlak")
    assert max(look["p_each"], key=lambda h: look["p_each"][h][dry]) == "eczema_dermatitis"


def test_wet_work_is_required_for_a_hand_rash(repo: PackRegistry) -> None:
    pack = repo.pack("dermatoloji")
    assert "skin_wet_work" in protected_items(pack, {"skin_sites": ["sag_el"]})
    assert "skin_wet_work" in protected_items(pack, {"skin_sites": ["yuz", "sol_el"]})
    assert "skin_wet_work" not in protected_items(pack, {"skin_sites": ["yuz"]})
    assert "skin_wet_work" not in protected_items(pack, {})


def test_owner_case_p2_hand_dermatitis_is_asked_about_wet_work(engine: SessionEngine) -> None:
    """Sim review r12 P2: a 35-year-old woman with a hand rash was not asked about wet work or atopy."""
    asked, state = _session(
        engine,
        "dermatoloji",
        "iki elimde kızarıklık var, kaşıntı var, çatlıyor, iki haftadır",
        {"age_years": 35, "skin_sites": ["sag_el", "sol_el"]},
    )
    assert state.screen == "summary"
    assert "skin_wet_work" in asked, asked


def test_both_hands_and_finger_webs_are_read() -> None:
    from onvizit_protocols.narrative_fill import site_facts_from_text

    sites = load_body_sites()
    assert sites.version in ("0.4.0", "0.5.0") and sites.status == "draft"  # 0.5.0: revision 24 W6
    specs = _specs(PackRegistry.load(REPO_PACKS).pack("dermatoloji"))
    for text in ("iki elde de kaşıntı var", "ellerde kızarıklık var", "iki elimde kızarıklık var"):
        filled = {i: v for i, v, *_ in site_facts_from_text(text, specs).facts}
        assert sorted(filled.get("skin_sites", [])) == ["sag_el", "sol_el"], text
    # "elde etmek" is never the hand.
    filled = {i: v for i, v, *_ in site_facts_from_text("işi elde ettim, kızarıklık var", specs).facts}
    assert "skin_sites" not in filled
    hits = sites.sites_in(["parmak", "aralarinda"])
    assert [h.code for h in hits] == ["hand"]


# --------------------------------------------------------------------------- M10: RED wording


def test_every_red_script_says_the_staff_have_been_told(repo: PackRegistry) -> None:
    for d in repo.departments():
        pack = repo.pack(d.code)
        for sid, text in pack.red_scripts.items():
            assert text.startswith(RED_SCRIPT_OPENING["tr"]) or (
                f" {RED_SCRIPT_OPENING['tr']} " in text and text.startswith("Bunu bizimle paylaştığınız")
            ), sid
            assert RED_OPENING["tr"] not in text, sid
            for lang in ("en", "ar", "ru"):
                local = repo.localized(d.code, lang).red_scripts[sid]
                assert RED_SCRIPT_OPENING[lang] in local and RED_OPENING[lang] not in local, (lang, sid)
    standard = "Görevliye haber verildi. Birisi hemen yanınıza gelecek. Bu arada oturup dinlenin."
    assert repo.pack("kardiyoloji").red_scripts["s_red_cardiac"] == standard
    assert repo.pack("genel").red_scripts["s_red_bleeding"] == standard
    assert (
        repo.pack("pediatri").red_scripts["s_red_child"].endswith("Lütfen çocuğunuzun yanından ayrılmayın.")
    )


# --------------------------------------------------------------------------- M5: medicine lexicon


def test_glukofen_is_glucophage() -> None:
    lex = load_lexicons()
    # revision 14 (TİTCK list and ATC codes) signed 1.1.0 by the pharmacist and clinician roles
    assert lex.medicines.version == "1.1.0" and lex.medicines.signoff["revision"] == 14
    assert lex.medicines.signoff["role"] == "pharmacist and clinician"
    for said in ("glukofen", "glikofen 1000", "sabah bir glukofen içiyorum"):
        [entry] = parse_medicines(said)
        assert (entry.name, entry.ingredient, entry.match) == ("Glucophage", "metformin", "exact"), said
    [entry] = parse_medicines("Glucobay")
    assert entry.ingredient == "akarboz"


# --------------------------------------------------------------------------- joint swelling


def test_joint_swelling_item(repo: PackRegistry) -> None:
    pack = repo.pack("ortopedi")
    it = pack.items["joint_swelling"]
    assert it.kind == "yes_no" and it.tier == "T2" and it.text_tr == "Ekleminizde şişlik oluyor mu?"
    assert "hot_swollen_joint" in pack.predecessors.get("joint_swelling", ())
    raw = yaml.safe_load((REPO / "content" / "decision" / "ortopedi.yaml").read_text(encoding="utf-8"))
    assert raw["signoff"]["revision"] in (
        13,
        17,
        18,
        19,
        33,
    )  # pack revisions 17 (item 16), 18 (item 6), 19 (item 11) and 33 (decision 160)
    p = raw["likelihoods"]["joint_swelling"]["p_yes"]
    assert p["osteoarthritis"] > p["default"] and p["inflammatory_arthritis"] > p["osteoarthritis"]
    assert {
        "when": {"item": "hot_swollen_joint", "eq": "yes"},
        "item": "joint_swelling",
        "value": "yes",
    } in raw["dedupe"]["implies"]
    for lang in ("en", "ar", "ru"):
        doc = yaml.safe_load((REPO_PACKS / "i18n" / lang / "ortopedi.yaml").read_text(encoding="utf-8"))
        assert (
            doc["items"]["joint_swelling"]["text"].count("?")
            + doc["items"]["joint_swelling"]["text"].count("؟")
            == 1
        )


# --------------------------------------------------------------------------- M9: staff wording


def test_the_staff_pre_alert_wording_is_signed() -> None:
    assert f"“{STAFF_WORDING}: " in _section() or f'"{STAFF_WORDING}: ' in _section()
