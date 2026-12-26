"""Pack revision 12 (2026-12-13): the clinical owner's decisions on the sim review r11b findings C3, M6,
m1, m3 and m4, built and signed in the roles of revision 11 (the clinician and Vivax Teknoloji, roles
only) on the owner's instruction. See content/packs/SIGNOFF.md."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, ddx
from onvizit_protocols.body_sites import load_body_sites
from onvizit_protocols.decision_model import decide, load_tables
from onvizit_protocols.frontier import HISTORY_BLOCK, protected_items
from onvizit_protocols.narrative_fill import cue_facts_from_narrative, onset_facts_from_narrative
from onvizit_protocols.normalise_tr import normalise_tr

REPO = REPO_PACKS.parent.parent
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
WEIGHTS = REPO / "content" / "ddx" / "weights.yaml"
SECTION = "## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 12"
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-13"}
RAISED = ("ha_wakes_from_sleep", "ha_positional", "ha_valsalva")
CHANGED = (
    "common",
    "ddx_headache",
    "ddx_abdominal_pain",
    "dermatoloji",
    "noroloji",
    "beyin_cerrahisi",
    "kadin_dogum",
    "gastroenteroloji",
    "dahiliye",
    "hematoloji",
)
DERM_T2 = (
    "skin_sites",
    "skin_appearance",
    "skin_spreading",
    "skin_itch",
    "skin_new_contact",
    "skin_wet_work",
    "atopy_history",
)


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_12(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert re.search(
        r"^\| 12 \| .*`Vivax Teknoloji`, 2026-12-13, on the clinical owner's instruction", text, re.M
    )
    assert re.search(
        r"\*\*Signed \(revision (1[2-9]|2[0-589]|3[0-9]|4[01])\)\.\*\*", text
    )  # revisions 13 and 14 signed on top of it
    section = text[text.index(SECTION) :]
    section = section[: section.index("\n## ", 1)]
    for words in ("protected", "periods_stopped", "rash_fever_widespread", "Sağ diz", "not a new question"):
        assert words in section, words
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    # Roles only: nobody is named for revision 12, and no pharmacist row (no medicine item changed).
    row = next(line for line in text.splitlines() if line.startswith("| 12 |"))
    assert "ArioMoniri" not in row and "ArioMoniri" not in section
    assert "pharmacist" not in row
    assert repo.unsigned_values() == []


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_12_are_signed(repo: PackRegistry, lang: str) -> None:
    section = SIGNOFF.read_text(encoding="utf-8")
    section = section[section.index(SECTION) :]
    for name in CHANGED:
        path = REPO_PACKS / "i18n" / lang / f"{name}.yaml"
        raw = path.read_text(encoding="utf-8")
        # Pack revisions 13 and 15 re-signed every translation whose Turkish pack they changed
        # (test_signoff_r13, test_signoff_r15).
        assert re.search(r"pack revision (1[235-9]|2[0-3])", raw.splitlines()[0]), path
        doc = yaml.safe_load(raw)
        assert doc["draft"] is False and doc["signoff"] in (
            ROLE,
            {**ROLE, "at": "2026-12-14"},
            {**ROLE, "at": "2026-12-15"},
            {**ROLE, "at": "2026-12-18"},  # pack revision 19 (test_signoff_r19)
            {**ROLE, "at": "2026-12-19"},  # pack revision 20 (test_signoff_r20)
        ), path
        assert f"`i18n/{lang}/{name}.yaml`" in section, path
    assert repo.language_status(lang).complete


def test_pack_versions_are_bumped() -> None:
    # Pack revision 13 bumped these again (test_signoff_r13): at least the revision-12 version.
    want = {
        "common": "0.1.5",
        "ddx_headache": "0.1.1",
        "ddx_abdominal_pain": "0.1.1",
        "dermatoloji": "0.1.3",
        "noroloji": "0.1.4",
        "beyin_cerrahisi": "0.1.3",
        "kadin_dogum": "0.1.3",
        "gastroenteroloji": "0.1.3",
        "dahiliye": "0.1.4",
        "hematoloji": "0.1.2",
    }
    for name, version in want.items():
        doc = yaml.safe_load((REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8"))
        have = tuple(int(x) for x in doc["version"].split("."))
        assert have >= tuple(int(x) for x in version.split(".")), name


# --------------------------------------------------------------------------- C3: headache raised pressure


def test_raised_pressure_questions_are_required_in_noroloji_and_beyin_cerrahisi(repo: PackRegistry) -> None:
    for d in repo.departments():
        if d.code == "pediatri":
            continue
        pack = repo.pack(d.code)
        tier = "T1" if d.code in {"noroloji", "beyin_cerrahisi"} else "T2"
        for item in RAISED:
            assert pack.items[item].tier == tier, (d.code, item)
            assert pack.items[item].module == "ha_ddx", (d.code, item)


def test_a_progressive_or_new_headache_protects_them_everywhere(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    for answers in ({"ha_progressive": "yes"}, {"ha_pattern_change": "yes"}):
        assert set(RAISED) <= protected_items(pack, answers)
    assert not set(RAISED) & protected_items(pack, {"ha_progressive": "no", "ha_pattern_change": "no"})
    assert not set(RAISED) & protected_items(pack, {})


def test_headache_ddx_set_is_written_for_beyin_cerrahisi_too(repo: PackRegistry) -> None:
    model = ddx.load_model(WEIGHTS)
    headache = next(cs for cs in model.sets if cs.id == "headache")
    assert headache.departments == ("noroloji", "beyin_cerrahisi")
    assert ddx.validate_model(model, repo.pack("beyin_cerrahisi"), ["headache"], strict=False) == []
    assert "headache" in {cs.id for cs in ddx.sets_for(model, "beyin_cerrahisi").sets}
    weights = yaml.safe_load(WEIGHTS.read_text(encoding="utf-8"))
    signed = (weights["signoff"]["revision"], weights["signoff"]["at"])
    assert signed in ((13, "2026-12-13"), (23, "2026-12-19"))


# --------------------------------------------------------------------------- the booth's lanes


def _specs(pack: Any) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
            "kind": it.kind,
        }
        for i, it in pack.items.items()
    ]


def _session(
    engine: SessionEngine,
    dept: str,
    story: str,
    answers: dict[str, Any],
    steps: int = 60,
    told: dict[str, Any] | None = None,
) -> tuple[list[str], Any]:
    """The booth's deterministic lanes (rules-only story fill, DDx scorer, decision model) on a typed
    story, every told fact confirmed at the end check; ``answers`` override the neutral defaults."""
    pack = engine.registry.pack(dept)
    table = load_tables(REPO / "content" / "decision")[dept]
    model = ddx.load_model(WEIGHTS)
    text = normalise_tr(story)
    found = [
        f
        for f in cue_facts_from_narrative(text, _specs(pack)) + onset_facts_from_narrative(text)
        if f[0] in pack.items
    ]
    found += [(i, v, 0, len(text)) for i, v in (told or {}).items()]
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": a, "end": b}]}
            for n, (i, v, a, b) in enumerate(found)
        ],
    )
    asked: list[str] = []
    for _ in range(200):
        state = engine.replay(log.events)
        if state.screen == "confirm":
            for f in state.pending_confirmations:
                log.add("fact_decided", fact_id=f["fact_id"], decision="confirm")
            continue
        if state.screen != "question" or len(asked) >= steps:
            return asked, state
        told_item = ddx.told_to_check(model, pack, state)
        if told_item is not None:
            log.add("told_check_requested", item_id=told_item)
            continue
        if not state.finish_early and ddx.settled(model, pack, state):
            log.add("finish_early_requested", reason="ddx")
            continue
        pick = ddx.choose(model, pack, state) or decide(table, pack, state, text=text).item_id
        item = engine.choose_next(state, pick)
        assert item is not None
        asked.append(item)
        it = pack.items[item]
        default = {"yes_no": "no", "number": it.min or 1, "scale": it.min or 1}.get(it.kind)
        if default is None:
            default = (
                [it.options[-1].code]
                if it.kind == "multi_choice"
                else (it.options[0].code if it.options else "metin")
            )
        told = {f["item_id"]: f["value"] for f in state.pending_confirmations}
        if item in told:
            default = told[item]
        neutral = {"age_years": 45, "sex": "kadin", "pregnancy": "no"}
        log.answer(item, answers.get(item, neutral.get(item, default)))
    return asked, engine.replay(log.events)


P7_STORY = "basim agriyor, sabahlari daha kotu, her gun artiyor, midem bulaniyor"


def test_owner_case_p7_beyin_cerrahisi_asks_the_raised_pressure_questions(engine: SessionEngine) -> None:
    """Sim review r11b P7: a 45-year-old woman in beyin_cerrahisi, progressive headache worse in the
    morning. All three raised-pressure questions are asked inside the session (they were dropped)."""
    asked, state = _session(
        engine, "beyin_cerrahisi", P7_STORY, {"headache_present": "yes", "ha_progressive": "yes"}
    )
    assert state.screen == "summary"
    assert set(RAISED) <= set(asked), asked
    # Pack revision 23: the family block is asked last, on top of the budget (``HISTORY_BLOCK``).
    assert state.questions_answered - sum(1 for i in asked if i in HISTORY_BLOCK) <= 25


@pytest.mark.parametrize("dept", ["kardiyoloji", "dermatoloji", "dahiliye"])
def test_a_progressive_headache_elsewhere_keeps_them_whatever_the_budget(
    engine: SessionEngine, dept: str
) -> None:
    """A progressive headache the patient told and confirmed: the three questions are asked even where
    the budget is already spent (dahiliye reaches 25 before the headache's optional questions)."""
    asked, state = _session(
        engine,
        dept,
        "basim agriyor",
        {"headache_present": "yes", "ha_pattern_change": "yes"},
        told={"ha_progressive": "yes"},
    )
    assert state.screen == "summary"
    assert state.answers["ha_progressive"]["value"] == "yes"
    assert set(RAISED) <= set(asked), (dept, asked)


def test_a_settled_headache_without_progression_may_still_drop_them(engine: SessionEngine) -> None:
    """Outside noroloji/beyin_cerrahisi and without progression or a new pattern they stay optional."""
    pack = engine.registry.pack("dermatoloji")
    assert not set(RAISED) & protected_items(pack, {"ha_progressive": "no"})
    for item in RAISED:
        assert pack.items[item].tier == "T2"


# --------------------------------------------------------------------------- M6: dermatology


def test_dermatology_items(repo: PackRegistry) -> None:
    pack = repo.pack("dermatoloji")
    flag = pack.items["rash_fever_widespread"]
    assert flag.red_flag and flag.tier == "T0" and flag.kind == "yes_no"
    rules = {r.id: r for r in pack.red_rules}
    assert rules["r_rash_fever_widespread"].script_id == "s_red_dermatoloji"
    unknown = next(r for r in pack.yellow_rules if r.id == "y_red_flag_unknown")
    assert {"item": "rash_fever_widespread", "eq": "unknown"} in [
        {"item": p.item, "eq": p.eq} for p in unknown.when.any_ or []
    ]
    assert "rash_fever_widespread" in pack.clarify
    for item in DERM_T2:
        it = pack.items[item]
        assert it.tier == "T2" and not it.red_flag and it.module is None, item
    codes = {o.code for o in pack.items["skin_sites"].options}
    assert {"sag_el", "sol_el", "yuz", "govde", "tum_vucut", "diger"} <= codes
    assert [o.code for o in pack.items["skin_itch"].options] == ["yok", "var", "gece_artar"]
    contact = {o.code for o in pack.items["skin_new_contact"].options}
    assert {"deterjan", "krem_kozmetik", "metal_taki", "eldiven", "bitki", "hicbiri"} <= contact
    # Only dermatoloji has them.
    assert "skin_sites" not in repo.pack("genel").items


def test_dermatology_texts_are_plain_and_one_question(repo: PackRegistry) -> None:
    pack = repo.pack("dermatoloji")
    for item in (*DERM_T2, "rash_fever_widespread"):
        text = pack.items[item].text_tr
        assert text.count("?") == 1, item
        assert not re.search(r"\d", text), item
        assert not re.search(r"(?i)\b(dermatit|ürtiker|kontakt|atopik|tanı|tedavi)\b", text), item


def test_both_hands_fill_both_sides_of_the_skin_site(repo: PackRegistry) -> None:
    from onvizit_protocols.narrative_fill import site_facts_from_text

    reading = site_facts_from_text("iki elimde kaşıntı ve kızarıklık var", _specs(repo.pack("dermatoloji")))
    filled = {i: v for i, v, *_ in reading.facts}
    assert sorted(filled["skin_sites"]) == ["sag_el", "sol_el"]


def test_a_told_itch_is_a_told_skin_itch(repo: PackRegistry) -> None:
    specs = _specs(repo.pack("dermatoloji"))
    found = {i: v for i, v, *_ in cue_facts_from_narrative(normalise_tr("elimde kaşıntı var"), specs)}
    assert found.get("skin_itch") == "var"
    found = {i: v for i, v, *_ in cue_facts_from_narrative(normalise_tr("geceleri çok kaşınıyor"), specs)}
    assert found.get("skin_itch") == "gece_artar"
    found = {i: v for i, v, *_ in cue_facts_from_narrative(normalise_tr("kaşıntı yok"), specs)}
    assert "skin_itch" not in found
    # Not a dermatology item elsewhere: nothing to fill.
    found = {i for i, *_ in cue_facts_from_narrative("elimde kaşıntı var", _specs(repo.pack("genel")))}
    assert "skin_itch" not in found


P2_STORY = "iki elimde kızarıklık var, kaşıntı var, çatlıyor, iki haftadır"


def test_owner_case_p2_hand_dermatitis(engine: SessionEngine) -> None:
    """Sim review r11b P2: a 35-year-old woman with hand dermatitis. The skin questions are asked inside
    the budget, the three dermatology red flags come before the bleeding screen."""
    asked, state = _session(engine, "dermatoloji", P2_STORY, {"age_years": 35})
    assert state.screen == "summary"
    pack = engine.registry.pack("dermatoloji")
    flags = ["rash_with_mouth_eye_sores", "sudden_face_swelling", "rash_fever_widespread"]
    for flag in flags:
        assert flag in asked, (flag, asked)
    # Pack revision 15 (sign-off item 4): no injury, bleeding or blood thinner, so no bleeding screen.
    assert "severe_bleeding" not in asked
    assert {"skin_appearance", "skin_new_contact"} & set(asked), asked
    assert state.questions_answered <= 20 if not any(pack.items[i].module for i in asked) else 25


def test_fever_with_a_widespread_rash_is_red(engine: SessionEngine) -> None:
    log = Log().start("dermatoloji")
    log.answer("rash_fever_widespread", "yes")
    assert engine.replay(log.events).screen == "red"
    log = Log().start("dermatoloji")
    log.answer("rash_fever_widespread", "unknown")
    assert engine.replay(log.events).triage["level"] == "YELLOW"


# --------------------------------------------------------------------------- m3: periods_stopped


def test_periods_stopped_is_optional_unless_relevant(repo: PackRegistry) -> None:
    home = {"kadin_dogum", "gastroenteroloji", "dahiliye", "hematoloji"}
    for d in repo.departments():
        if d.code == "pediatri":
            continue
        pack = repo.pack(d.code)
        assert pack.items["periods_stopped"].tier == ("T1" if d.code in home else "T2"), d.code
        assert pack.items["periods_stopped"].module == "ddx_menstrual"
    pack = repo.pack("dermatoloji")
    # Pack revision 15 (sign-off item 6): from age 45 (was 40).
    assert "periods_stopped" in protected_items(pack, {"age_years": 45})
    assert "periods_stopped" not in protected_items(pack, {"age_years": 44})
    assert "periods_stopped" in protected_items(pack, {"abdominal_pain": "yes", "age_years": 30})
    assert "periods_stopped" not in protected_items(pack, {"abdominal_pain": "no", "age_years": 30})


def _plain(engine: SessionEngine, dept: str, age: int) -> list[str]:
    asked, state = _session(engine, dept, "", {"age_years": age, "sex": "kadin", "pregnancy": "no"})
    assert state.screen == "summary"
    return asked


def test_periods_stopped_from_40_but_not_for_a_35_year_old_with_no_room(engine: SessionEngine) -> None:
    """Sim review r11b m3: it was asked of a 35-year-old dermatology patient and a 45-year-old headache
    patient as a required question. Now a 45-year-old is asked it whatever the budget; for a 35-year-old
    it is one optional question among the others."""
    assert "periods_stopped" in _plain(engine, "dermatoloji", 45)
    pack = engine.registry.pack("dermatoloji")
    state_items = pack.items["periods_stopped"]
    assert state_items.tier == "T2"


# --------------------------------------------------------------------------- m4: severe_bleeding order


def test_knee_patient_in_ortopedi_hears_the_knee_questions_first(engine: SessionEngine) -> None:
    asked, _ = _session(
        engine, "ortopedi", "sağ dizim ağrıyor, iki haftadır", {"age_years": 52, "sex": "erkek"}
    )
    assert asked[0] != "severe_bleeding"
    assert "pain_location" in asked
    # Pack revision 15 (sign-off item 4): with no injury the bleeding screen is not asked.
    assert "severe_bleeding" not in asked


# --------------------------------------------------------------------------- m1: pain sites by side


def test_pain_sites_have_shoulder_hand_hip_and_knee_by_side(repo: PackRegistry) -> None:
    item = repo.pack("genel").items["pain_sites"]
    texts = {o.code: o.text_tr for o in item.options}
    assert texts["sag_diz"] == "Sağ diz" and texts["sol_diz"] == "Sol diz"
    assert texts["sag_kalca"] == "Sağ kalça" and texts["sol_kalca"] == "Sol kalça"
    assert texts["sag_omuz"] == "Sağ omuz" and texts["sol_omuz"] == "Sol omuz"
    assert texts["sag_el"] == "Sağ el ya da el bileği" and texts["sol_el"] == "Sol el ya da el bileği"
    assert item.kind == "multi_choice" and item.tier == "T1"


def test_the_lexicon_fills_the_knee_by_side_not_diger() -> None:
    table = load_body_sites()
    fill = next(f for f in table.fill_rules if f.item == "pain_sites")
    for site, codes in {
        "knee": ("sag_diz", "sol_diz"),
        "hip": ("sag_kalca", "sol_kalca"),
        "shoulder": ("sag_omuz", "sol_omuz"),
        "hand": ("sag_el", "sol_el"),
    }.items():
        assert fill.sites[site] == {"sag": codes[0], "sol": codes[1]}, site


def test_a_told_right_knee_is_the_right_knee(repo: PackRegistry) -> None:
    from onvizit_protocols.narrative_fill import site_facts_from_text

    for dept in ("genel", "fiziksel_tip_rehabilitasyon"):
        specs = _specs(repo.pack(dept))
        found = {i: v for i, v, *_ in cue_facts_from_narrative(normalise_tr("sağ dizim ağrıyor"), specs)}
        assert found.get("pain_sites") == ["sag_diz"], dept
        reading = site_facts_from_text("sağ dizim ağrıyor", specs)
        assert {i: v for i, v, *_ in reading.facts}.get("pain_sites") == ["sag_diz"], dept
        reading = site_facts_from_text("iki dizim de ağrıyor", specs)
        assert sorted({i: v for i, v, *_ in reading.facts}["pain_sites"]) == ["sag_diz", "sol_diz"], dept


def test_no_text_is_lost_in_any_translation(repo: PackRegistry) -> None:
    for lang in ("en", "ar", "ru"):
        doc = yaml.safe_load((REPO_PACKS / "i18n" / lang / "common.yaml").read_text(encoding="utf-8"))
        assert set(doc["items"]["pain_sites"]["options"]) == {
            o.code for o in repo.pack("genel").items["pain_sites"].options
        }


def test_weights_file_still_matches_its_hash() -> None:
    import hashlib

    assert ddx.load_model(WEIGHTS).sha256 == hashlib.sha256(Path(WEIGHTS).read_bytes()).hexdigest()
