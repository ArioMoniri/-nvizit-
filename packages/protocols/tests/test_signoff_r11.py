"""Pack revision 11 (2026-12-12): the ddx-depth proposal signed on the clinical owner's explicit instruction
("sign all as before"; roles only), the shortened core (C1-C13), the hidden DDx scorer on, and the owner's
two follow-up decisions: the bladder/bowel red flag in beyin_cerrahisi "only with back pain", and the
complaint sets "follow the complaint" into every adult department. See content/packs/SIGNOFF.md."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, ddx
from onvizit_protocols.decision_model import decide, load_tables
from onvizit_protocols.narrative_fill import cue_facts_from_narrative, onset_facts_from_narrative
from onvizit_protocols.normalise_tr import normalise_tr

REPO = REPO_PACKS.parent.parent
SIGNOFF = REPO_PACKS / "SIGNOFF.md"
WEIGHTS = REPO / "content" / "ddx" / "weights.yaml"
DDX_PACKS = ("ddx_chest_pain", "ddx_headache", "ddx_abdominal_pain", "ddx_obgyn")
ROLE = {"by": "Vivax Teknoloji", "role": "clinical sign-off (organisation)", "at": "2026-12-12"}


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


# --------------------------------------------------------------------------- the record


def test_signoff_records_revision_11(repo: PackRegistry) -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert re.search(
        r"^\| 11 \| .*`Vivax Teknoloji`, 2026-12-12, on the clinical owner's explicit instruction", text, re.M
    )
    assert "**Signed (revision 11).**" in text
    section = text[
        text.index("## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 11") :
    ]
    for words in ("only with back pain", "follow the complaint", "question bank", "never shown"):
        assert words in section, words
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in text, d.code
    # Roles only: nobody is named for revision 11.
    row = next(line for line in text.splitlines() if line.startswith("| 11 |"))
    assert "ArioMoniri" not in row and "ArioMoniri" not in section


def test_the_proposal_is_signed_and_moved(repo: PackRegistry) -> None:
    assert not (REPO / "content" / "proposals" / "ddx-depth").exists()
    assert repo.unsigned_values() == []
    for name in DDX_PACKS:
        raw = (REPO_PACKS / f"{name}.yaml").read_text(encoding="utf-8")
        assert "DRAFT" not in raw and "requires clinical sign-off" not in raw, name
        assert "revision 11" in raw.splitlines()[0], name
    weights = yaml.safe_load(WEIGHTS.read_text(encoding="utf-8"))
    assert weights["status"] == "signed" and weights["signoff"]["revision"] == 11
    assert weights["signoff"]["on_instruction_of"] == "clinical owner"


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_revision_11_are_signed(repo: PackRegistry, lang: str) -> None:
    section = SIGNOFF.read_text(encoding="utf-8")
    section = section[
        section.index("## Lexicons, decision tables, DDx weights, staff text and UI strings — revision 11") :
    ]
    for path in sorted((REPO_PACKS / "i18n" / lang).glob("*.yaml")):
        raw = path.read_text(encoding="utf-8")
        if "pack revision 11" not in raw.splitlines()[0]:
            continue
        doc = yaml.safe_load(raw)
        assert doc["draft"] is False and doc["signoff"] == ROLE, path
        assert f"`i18n/{lang}/{path.name}`" in section, path
    for name in DDX_PACKS:
        assert (REPO_PACKS / "i18n" / lang / f"{name}.yaml").is_file()
    assert repo.language_status(lang).complete


# --------------------------------------------------------------------------- C12: a shorter core


def test_c12_core_tiers(repo: PackRegistry) -> None:
    pack = repo.pack("dahiliye")
    for item in ("fall_risk", "height_cm", "weight_kg", "smoking", "onset_days_count", "pregnancy_confirmed"):
        assert pack.items[item].tier == "T1", item
    for item in ("pain_frequency", "pain_qualities", "alcohol_use", "high_cholesterol"):
        assert pack.items[item].tier == "T2", item
    assert repo.pack("noroloji").items["dizziness"].tier == "T2"
    for dept in ("genel_cerrahi", "beyin_cerrahisi", "ortopedi", "kadin_dogum"):
        assert repo.pack(dept).items["blood_group"].tier == "T1", dept
    assert repo.pack("dahiliye").items["blood_group"].tier == "T2"


# --------------------------------------------------------------------------- owner decision: back pain


def test_bladder_bowel_red_flag_only_with_back_or_leg_pain(repo: PackRegistry) -> None:
    for dept in ("beyin_cerrahisi", "ortopedi"):
        item = repo.pack(dept).items["bladder_bowel_change"]
        assert item.red_flag and item.module is not None, dept
        rules = {r.id for r in repo.pack(dept).red_rules}
        assert "r_bladder_bowel_change" in rules
    opener = next(t for t in repo.pack("beyin_cerrahisi").triggers if t.id == "t_back_pain_screen")
    assert {p.contains for p in opener.when.any_ or []} == {"bel", "sag_bacak", "sol_bacak"}
    back = next(t for t in repo.pack("ortopedi").triggers if t.id == "t_back_pain")
    assert {(p.item, p.eq or p.contains) for p in back.when.any_ or []} == {
        ("pain_location", "back"),
        ("pain_sites", "bel"),
    }


# --------------------------------------------------------------------------- owner decision: complaints


def test_complaint_items_live_in_their_sets_and_are_asked_at_home(repo: PackRegistry) -> None:
    home = {
        "chest_pain_present": {"kardiyoloji"},
        "headache_present": {"noroloji"},
        "abdominal_pain": {"dahiliye", "gastroenteroloji", "genel_cerrahi"},
    }
    for d in repo.departments():
        if d.code == "pediatri":
            continue
        pack = repo.pack(d.code)
        for item, where in home.items():
            assert pack.items[item].tier == "T0"
            assert (pack.items[item].module is None) == (d.code in where), (d.code, item)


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
    engine: SessionEngine, dept: str, story: str, answers: dict[str, Any], steps: int = 40
) -> tuple[list[str], Any]:
    """The booth's lanes on a typed story: the rules-only story fill, the DDx scorer, then the decision
    model, every told fact confirmed at the end check."""
    pack = engine.registry.pack(dept)
    table = load_tables(REPO / "content" / "decision")[dept]
    model = ddx.load_model(WEIGHTS)
    text = normalise_tr(story)
    found = [
        f
        for f in cue_facts_from_narrative(text, _specs(pack)) + onset_facts_from_narrative(text)
        if f[0] in pack.items
    ]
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
        log.answer(item, answers.get(item, {"age_years": 45, "sex": "erkek"}.get(item, default)))
    return asked, engine.replay(log.events)


def test_owner_story_basim_catliyo_in_beyin_cerrahisi(engine: SessionEngine) -> None:
    """The live-booth case: "basim catliyo" in beyin_cerrahisi opened no headache question and was asked
    the back-pain bladder/bowel red flag. Now the told headache is checked first, its red flags follow,
    the hidden differential picks the headache questions, and the back-pain red flag is never asked."""
    asked, state = _session(
        engine, "beyin_cerrahisi", "basim catliyo, 3 gündür, ateşim de var", {"headache_present": "yes"}
    )
    assert asked[0] == "headache_present"
    assert {"ha_thunderclap", "ha_fever_stiff_neck"} <= set(asked[:6])
    assert "bladder_bowel_change" not in asked and "bladder_bowel_change" not in state.active_items
    assert sum(i.startswith("ha_") for i in asked[:25]) >= 10
    told = {f["item_id"] for f in state.pending_confirmations}
    assert "ha_fever" in told or state.answers.get("ha_fever", {}).get("value") == "yes"


def test_back_pain_in_beyin_cerrahisi_still_asks_the_red_flag(engine: SessionEngine) -> None:
    asked, state = _session(
        engine,
        "beyin_cerrahisi",
        "belim çok ağrıyor, bacağıma vuruyor",
        {"pain_present": "yes", "pain_sites": ["bel"]},
    )
    assert "bladder_bowel_change" in asked
    assert asked.index("bladder_bowel_change") < asked.index("previous_surgery")


def test_a_chest_pain_story_in_dermatoloji_opens_the_chest_pain_red_flags(engine: SessionEngine) -> None:
    asked, _ = _session(engine, "dermatoloji", "göğsüm sıkışıyor", {"chest_pain_present": "yes"}, steps=8)
    assert asked[0] == "chest_pain_present" and "cp_abrupt_tearing" in asked


def test_the_scorer_picks_across_tiers_after_red_flags(engine: SessionEngine, repo: PackRegistry) -> None:
    asked, _ = _session(engine, "dahiliye", "karnım ağrıyor, iki gündür", {"abdominal_pain": "yes"})
    pack = repo.pack("dahiliye")
    flags = [i for i in asked if pack.items[i].red_flag]
    first_targeted = next(i for i in asked if i.startswith("abd_") and not pack.items[i].red_flag)
    assert all(asked.index(f) < asked.index(first_targeted) for f in flags)
    # A T2 discriminator comes before a remaining T1 core question.
    t2_before = [i for i in asked[: asked.index("previous_surgery")] if pack.items[i].tier == "T2"]
    assert t2_before


def test_unasked_items_never_count_and_replay_is_equal(engine: SessionEngine) -> None:
    """P9: an item not asked adds nothing to the differential; P15: the same log replays the same."""
    model = ddx.load_model(WEIGHTS)
    assert ddx.scores(model, {"chest_pain_present": "yes"}) == ddx.scores(
        model, {"chest_pain_present": "yes", "cp_pleuritic": "unknown"}
    )
    _, a = _session(
        engine, "kardiyoloji", "merdiven çıkarken göğsüm sıkışıyor", {"chest_pain_present": "yes"}
    )
    _, b = _session(
        engine, "kardiyoloji", "merdiven çıkarken göğsüm sıkışıyor", {"chest_pain_present": "yes"}
    )
    assert a.answers == b.answers


def test_weights_hash_is_stable(repo: PackRegistry) -> None:
    raw = Path(WEIGHTS).read_bytes()
    import hashlib

    assert ddx.load_model(WEIGHTS).sha256 == hashlib.sha256(raw).hexdigest()
