"""Pack revision 10 (2026-12-12): the clinical owner's answers to the round-8 review items F1, F7, F10,
F12, F18 and F19, signed by Vivax Teknoloji on the clinical owner's instruction.

F1 scopes the chest-pain breathlessness RED and never loses a RED of the rest, crescendo or pain-now
combinations (P6); F7 puts a told item as a check from one signed template; F12 adds why-texts; F18 asks
the universal bleeding screen after the department's own red flags while the story told no bleeding;
F19 adds a staff prompt to the sudden-neuro REDs; F10 adds two record-only items."""

from __future__ import annotations

import itertools
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.narrative_fill import alert_fact_from_narrative
from onvizit_protocols.phrases import TOLD_CONFIRM, load_phrases, told_confirm_text
from onvizit_protocols.triage import evaluate

PHRASES = REPO_PACKS.parent / "phrases"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def fired(repo: PackRegistry, dept: str, answers: dict[str, Any]) -> tuple[str, set[str]]:
    got = evaluate(repo.pack(dept), answers)
    return got.level, set(got.rules_fired)


def start(dept: str, facts: dict[str, Any] | None = None, language: str = "tr") -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language=language)
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=600)
    log.add(
        "facts_extracted",
        text_ref="t1",
        source="typed",
        facts=[
            {"fact_id": f"s{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
            for n, (i, v) in enumerate((facts or {}).items())
        ],
    )
    return log


def default(repo: PackRegistry, dept: str, item_id: str) -> Any:
    item = repo.pack(dept).items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "metin"


def asked_in_order(
    engine: SessionEngine, log: Log, dept: str, answers: dict[str, Any], limit: int = 80
) -> list[str]:
    asked: list[str] = []
    state = engine.replay(log.events)
    for _ in range(limit):
        if state.screen != "question" or state.question is None:
            break
        item = state.question["item_id"]
        asked.append(item)
        log.answer(item, answers.get(item, default(engine.registry, dept, item)))
        state = engine.replay(log.events)
    return asked


# --------------------------------------------------------------------------- F1 chest pain


def test_f1_breathlessness_is_scoped_and_the_follow_up_is_the_red_flag(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    breathless, rest = pack.items["cp_breathless"], pack.items["cp_breathless_rest"]
    assert not breathless.red_flag and breathless.tier == "T0" and breathless.module == "chest_pain"
    assert (
        rest.red_flag
        and rest.tier == "T0"
        and rest.kind == "yes_no"
        and rest.module == "cp_breathless_detail"
    )
    assert rest.text_tr == "Bu nefes darlığı, durup dinlendiğiniz halde devam etti mi?"
    assert rest.label_tr == "Dinlenince geçmeyen nefes darlığı"
    trig = next(t for t in pack.triggers if "cp_breathless_detail" in t.activate_modules)
    assert trig.when.item == "cp_breathless" and trig.when.eq == "yes"


@pytest.mark.parametrize(
    "with_",
    [{"cp_rest_20min": "yes"}, {"pain_present": "yes"}, {"cp_crescendo": "yes"}],
    ids=["rest_pain", "pain_now", "crescendo"],
)
def test_f1_breathlessness_with_rest_now_or_crescendo_is_red(repo: PackRegistry, with_: dict) -> None:
    level, rules = fired(repo, "kardiyoloji", {"cp_breathless": "yes", **with_})
    assert level == "RED" and "r_cp_breathless" in rules


def test_f1_breathlessness_that_goes_on_at_rest_is_red(repo: PackRegistry) -> None:
    level, rules = fired(repo, "kardiyoloji", {"cp_breathless": "yes", "cp_breathless_rest": "yes"})
    assert level == "RED" and "r_cp_breathless_rest" in rules


def test_f1_exertional_breathlessness_that_clears_with_rest_is_yellow_with_a_staff_note(
    repo: PackRegistry,
) -> None:
    answers = {
        "cp_breathless": "yes",
        "cp_breathless_rest": "no",
        "cp_rest_20min": "no",
        "cp_crescendo": "no",
        "pain_present": "no",
        "cp_cold_sweat": "no",
        "syncope": "no",
    }
    level, rules = fired(repo, "kardiyoloji", answers)
    assert level == "YELLOW" and "y_cp_exertional_breathless" in rules
    rule = next(r for r in repo.pack("kardiyoloji").yellow_rules if r.id == "y_cp_exertional_breathless")
    # Pack revision 16 (sign-off item 7): "acil" dropped from the note (the rule is YELLOW).
    assert rule.staff_note_tr == "Efor dispnesi, istirahatle geçiyor: kardiyoloji değerlendirmesi önerilir"


def test_f1_an_unknown_follow_up_is_the_unknown_yellow(repo: PackRegistry) -> None:
    level, rules = fired(repo, "kardiyoloji", {"cp_breathless": "yes", "cp_breathless_rest": "unknown"})
    assert level == "YELLOW" and "y_red_flag_unknown" in rules
    level, rules = fired(repo, "kardiyoloji", {"cp_breathless": "unknown"})
    assert level == "YELLOW" and "y_red_flag_unknown" in rules


ITEMS = (
    "cp_breathless",
    "cp_rest_20min",
    "cp_crescendo",
    "pain_present",
    "cp_breathless_rest",
    "cp_cold_sweat",
    "syncope",
)
#: The revision-9 RED rules of kardiyoloji (each of these items "yes" alone was RED).
OLD_RED = ("cp_rest_20min", "cp_cold_sweat", "cp_breathless", "syncope", "cp_crescendo")


def test_f1_every_previous_red_path_still_fires(repo: PackRegistry) -> None:
    """P6 over every answer combination: a revision-9 RED stays RED unless its only reason was the
    breathlessness and it cleared with rest with no pain now (then YELLOW, never GREEN)."""
    pack = repo.pack("kardiyoloji")
    for values in itertools.product(("yes", "no", "unknown"), repeat=len(ITEMS)):
        answers = dict(zip(ITEMS, values, strict=True))
        if answers["cp_breathless"] != "yes":
            answers.pop("cp_breathless_rest")  # only asked after a "yes"
        old_red = any(answers.get(i) == "yes" for i in OLD_RED)
        got = evaluate(pack, answers)
        others = any(answers.get(i) == "yes" for i in OLD_RED if i != "cp_breathless")
        exertional_only = (
            old_red
            and not others
            and answers.get("pain_present") != "yes"
            and answers.get("cp_breathless_rest") != "yes"
        )
        if old_red and not exertional_only:
            assert got.level == "RED", answers
        if old_red:
            assert got.level != "GREEN", answers
        if exertional_only and answers.get("cp_breathless_rest") in {"no", "unknown"}:
            assert got.level == "YELLOW", answers
        if got.level == "RED":
            assert old_red or answers.get("cp_breathless_rest") == "yes", answers


def test_f1_clarify_texts_never_repeat_the_question(repo: PackRegistry) -> None:
    pack = repo.pack("kardiyoloji")
    assert (
        pack.clarify["cp_breathless"]
        == "Ağrı sırasında nefesiniz o kadar daraldı mı ki, dinlendiğiniz halde geçmedi?"
    )
    assert (
        pack.clarify["cp_cold_sweat"]
        == "Bu terleme ağrıyla birlikte, soğuk soğuk ve dinlenince geçmeden mi oldu?"
    )
    for item_id in ("cp_breathless", "cp_cold_sweat"):
        assert pack.clarify[item_id] != pack.items[item_id].text_tr


def test_f1_an_abstention_on_breathlessness_shows_the_clarify_text(engine: SessionEngine) -> None:
    log = start("kardiyoloji")
    log.answer("chest_pain_present", "yes")
    log.answer("cp_crescendo", "no")
    log.add("question_presented", item_id="cp_breathless")
    log.add("answer_recorded", item_id="cp_breathless", value="not_understood", skipped=False)
    state = engine.replay(log.events)
    assert state.question is not None and state.question["item_id"] == "cp_breathless"
    assert state.question["clarified"] is True
    assert state.question["text_tr"] == engine.registry.pack("kardiyoloji").clarify["cp_breathless"]


def test_f1_crescendo_is_asked_before_breathlessness_and_the_follow_up_right_after(
    engine: SessionEngine,
) -> None:
    log = start("kardiyoloji")
    asked = asked_in_order(
        engine,
        log,
        "kardiyoloji",
        {
            "chest_pain_present": "yes",
            "cp_breathless": "yes",
            "cp_breathless_rest": "no",
            "pain_present": "no",
            "onset": "months",  # decision 218: an exertional pain begun in the last days is RED by itself
        },
    )
    assert asked.index("cp_crescendo") < asked.index("cp_breathless") < asked.index("cp_breathless_rest")
    assert asked.index("cp_breathless_rest") < asked.index("cp_trigger")
    state = engine.replay(log.events)
    assert state.red is None and "y_cp_exertional_breathless" in state.triage["rules_fired"]


# --------------------------------------------------------------------------- F7 told confirm


def test_f7_the_template_is_signed_in_every_language() -> None:
    want = {
        "tr": "Anlattığınıza göre: {label}: {value}. Doğru mu?",
        "en": "From what you told me: {label}: {value}. Is that right?",
        "ar": "حسب ما ذكرتموه: {label}: {value}. هل هذا صحيح؟",
        "ru": "По Вашим словам: {label}: {value}. Это верно?",
    }
    for lang, text in want.items():
        found = {p.id: p for p in load_phrases(PHRASES, lang).phrases}
        assert found[TOLD_CONFIRM].text == text and found[TOLD_CONFIRM].template, lang
        assert not found[TOLD_CONFIRM].pending_review


def test_f7_a_told_yes_is_put_as_a_check_and_yes_answers_it(engine: SessionEngine) -> None:
    log = start("noroloji", {"sudden_one_side_weakness": "yes"})
    q = engine.replay(log.events).question
    assert q is not None and q["item_id"] == "sudden_one_side_weakness"
    # Pack revision 33 (decision 152, signed in decision 160; test_signoff_r33): a told red flag with its own
    # confirmation is put with that; the generic template stays for the others (below, the told choice).
    assert q["confirm_tr"] == engine.registry.pack("noroloji").items["sudden_one_side_weakness"].text_told_tr
    # The signed question and its options stay (P11); the answer path is the usual one.
    assert q["text_tr"] == engine.registry.pack("noroloji").items["sudden_one_side_weakness"].text_tr
    assert q["told"]["value"] == "yes" and q["told"]["fact_id"] == "s0"
    log.answer("sudden_one_side_weakness", q["told"]["value"])
    assert engine.replay(log.events).screen == "red"


def test_f7_no_rejects_the_told_fact_and_the_question_is_asked_as_usual(engine: SessionEngine) -> None:
    log = start("noroloji", {"sudden_one_side_weakness": "yes"})
    log.add("fact_decided", fact_id="s0", decision="reject")
    q = engine.replay(log.events).question
    assert q is not None and q["item_id"] == "sudden_one_side_weakness"
    assert q["told"] is None and q["confirm_tr"] is None
    log.answer("sudden_one_side_weakness", "no")
    state = engine.replay(log.events)
    assert state.red is None and "sudden_one_side_weakness" in state.answers


def test_f7_a_told_choice_is_put_with_its_signed_option_text(engine: SessionEngine) -> None:
    log = start("ortopedi", {"pain_location": "back"})
    q = engine.replay(log.events).question
    assert q is not None and q["item_id"] == "pain_location"
    assert q["confirm_tr"] == "Anlattığınıza göre: Ağrının yeri: Bel. Doğru mu?"
    assert q["told"]["value"] == "back"


def test_f7_a_told_no_on_a_yes_no_item_is_not_put_as_a_check(engine: SessionEngine) -> None:
    log = start("noroloji", {"sudden_one_side_weakness": "no"})
    q = engine.replay(log.events).question
    assert q is not None and q["item_id"] == "sudden_one_side_weakness"
    assert q["told"] is not None and q["confirm_tr"] is None


def test_f7_the_check_is_in_the_session_language(engine: SessionEngine) -> None:
    log = start("noroloji", {"sudden_one_side_weakness": "yes"}, language="en")
    q = engine.replay(log.events).question
    assert q is not None and q["confirm_tr"] is not None
    # Pack revision 33 (decision 152, signed in decision 160): the item's own English confirmation.
    assert q["confirm_tr"].startswith("You said ") and q["confirm_tr"].endswith(" Is that right?")


def test_f7_template_text_is_filled_verbatim(tmp_path: Path) -> None:
    assert (
        told_confirm_text(PHRASES, "tr", "Ağrının yeri", "Bel")
        == "Anlattığınıza göre: Ağrının yeri: Bel. Doğru mu?"
    )
    assert told_confirm_text(tmp_path, "tr", "a", "b") is None


# --------------------------------------------------------------------------- F12 why texts

WHY = {
    "previous_surgery": (
        "Geçirdiğiniz ameliyatlar şikâyetinizi anlamamıza yardımcı olur, bu yüzden soruyoruz."
    ),
    "family_history": "Bazı hastalıklar ailede daha sık görülür, bu yüzden soruyoruz.",
    "fall_risk": "Hastanede güvenliğiniz için soruyoruz. Gerekirse yürürken size yardımcı olabiliriz.",
    "blood_group": "Gerekirse işe yarayabileceği için soruyoruz. Bilmiyorsanız sorun değil.",
}


def test_f12_why_texts(repo: PackRegistry) -> None:
    for d in repo.departments():
        pack = repo.pack(d.code)
        for item_id, text in WHY.items():
            # Pack revision 23 (sign-off item P2): the child's surgery question has no why-line (as drafted).
            if item_id in pack.items and not (d.code == "pediatri" and item_id == "previous_surgery"):
                assert pack.items[item_id].why_tr == text, (d.code, item_id)
    child = repo.pack("pediatri").items["severe_bleeding"]
    assert child.why_tr == "Bu soruyu her çocuk için soruyoruz, acil bir durumu kaçırmamak için."
    for lang in ("en", "ar", "ru"):
        loc = repo.localized("dahiliye", lang)
        assert set(WHY) <= set(loc.why), lang


# --------------------------------------------------------------------------- F19 staff prompt

NEURO_NOTE = "Belirtilerin başlama saati / son normal görülme: hastaya sorun"
#: Pack revision 33 (decision 160; test_signoff_r33): the new RED rules' own staff notes.
R33_NOTES = {
    "r_retinal_detachment_signs",
    "r_fall_hip_cannot_bear",
    "r_uro_fever_colic",
    "r_colic_single_kidney",
}


def test_f19_sudden_neuro_reds_carry_the_staff_prompt(repo: PackRegistry) -> None:
    want = {
        "noroloji": {"r_sudden_weakness", "r_speech_difficulty"},
        "beyin_cerrahisi": {"r_sudden_one_side_weakness"},
    }
    for d in repo.departments():
        # Pack revision 33 (on-site sim item 2, signed in decision 160): the retinal rule's own staff note
        # (test_signoff_r33).
        notes = {r.id for r in repo.pack(d.code).red_rules if r.staff_note_tr} - R33_NOTES
        assert notes == want.get(d.code, set()), d.code
        for r in repo.pack(d.code).red_rules:
            if r.staff_note_tr and r.id not in R33_NOTES:
                assert r.staff_note_tr == NEURO_NOTE


# --------------------------------------------------------------------------- F18 bleeding screen order


def own_red_flags(repo: PackRegistry, code: str) -> set[str]:
    source = "common_cocuk" if code == "pediatri" else code
    spec = yaml.safe_load((REPO_PACKS / f"{source}.yaml").read_text(encoding="utf-8"))
    own = {i["id"] for i in spec.get("items", [])}
    return {i for i in own if repo.pack(code).items[i].red_flag and i != "severe_bleeding"}


WITH_OWN = sorted(
    {
        "beyin_cerrahisi", "dahiliye", "dermatoloji", "dis_hekimligi", "endokrinoloji",
        "enfeksiyon_hastaliklari",
        "gastroenteroloji", "genel_cerrahi", "gogus_hastaliklari", "goz_hastaliklari", "kadin_dogum",
        "kalp_damar_cerrahisi", "kardiyoloji", "kulak_burun_bogaz", "noroloji", "ortopedi", "pediatri",
        "psikiyatri", "tibbi_onkoloji", "uroloji",
    }
)  # fmt: skip


@pytest.mark.parametrize("code", WITH_OWN)
def test_f18_the_bleeding_screen_waits_for_the_departments_red_flags(repo: PackRegistry, code: str) -> None:
    pack = repo.pack(code)
    preds = set(pack.predecessors["severe_bleeding"])
    assert own_red_flags(repo, code) <= preds
    for before in preds:
        assert "severe_bleeding" in pack.precedence_waivers[(before, "severe_bleeding")]


#: Pack revision 15 (sign-off item 4): the bleeding screen is asked only with injury, bleeding or
#: blood-thinner context, except where a pack asks it always (hematoloji) and in the child pack.
BLEEDING_ALWAYS = {"hematoloji", "pediatri"}


@pytest.mark.parametrize("code", sorted({d.code for d in PackRegistry.load(REPO_PACKS).departments()}))
def test_f18_the_bleeding_screen_is_still_always_asked(engine: SessionEngine, code: str) -> None:
    """P6, as changed by pack revision 15 (item 4): a session that answers everything "no" (or the
    first option) asks the bleeding screen only where it is always asked; with a blood thinner (the
    API's medicine marker) every department asks it before it stops. Every red flag is answered."""
    log = start(code)
    asked = asked_in_order(engine, log, code, {})
    state = engine.replay(log.events)
    assert ("severe_bleeding" in asked) == (code in BLEEDING_ALWAYS) and state.screen != "question", code
    flags = [i for i in state.active_items if engine.registry.pack(code).items[i].red_flag]
    assert all(i in state.answers for i in flags), code
    if code == "pediatri" or "on_blood_thinner" not in engine.registry.pack(code).items:
        return
    log = start(code)
    log.answer("on_blood_thinner", "yes")
    asked = asked_in_order(engine, log, code, {})
    assert "severe_bleeding" in asked, code


def test_f18_noroloji_asks_its_red_flags_first(engine: SessionEngine) -> None:
    log = start("noroloji")
    log.answer("on_blood_thinner", "yes")  # pack revision 15 (item 4): the screen needs a context
    asked = asked_in_order(engine, log, "noroloji", {})
    for flag in ("sudden_one_side_weakness", "sudden_speech_difficulty", "headache_present"):
        assert asked.index(flag) < asked.index("severe_bleeding"), flag


def test_f18_bleeding_told_in_the_story_is_asked_first(engine: SessionEngine) -> None:
    for code in ("noroloji", "pediatri", "ortopedi"):
        state = engine.replay(start(code, {"severe_bleeding": "yes"}).events)
        assert state.question is not None and state.question["item_id"] == "severe_bleeding", code


def test_f18_an_injury_lifts_the_wait_in_ortopedi(engine: SessionEngine) -> None:
    log = start("ortopedi")
    log.answer("pain_location", "knee")
    log.answer("recent_injury", "yes")
    state = engine.replay(log.events)
    assert "severe_bleeding" in state.eligible
    assert state.question is not None and state.question["item_id"] == "severe_bleeding"


def test_f18_the_bleeding_alert_is_a_told_fact() -> None:
    cues = [("kanama", "durm"), ("durmayan", "kanama"), ("cok", "kan", "kaybed")]
    text = "Dün düştüm, kolumdan kanama durmuyor."
    got = alert_fact_from_narrative(text, "severe_bleeding", cues)
    assert got is not None and got[:2] == ("severe_bleeding", "yes")
    assert text[got[2] : got[3]] == "kolumdan kanama durmuyor"
    assert alert_fact_from_narrative("kanama durmuyor değil", "severe_bleeding", cues) is None
    assert alert_fact_from_narrative("babamın kanaması durmuyor", "severe_bleeding", cues) is None
    assert alert_fact_from_narrative("başım ağrıyor", "severe_bleeding", cues) is None


# --------------------------------------------------------------------------- F10 new items


def test_f10_back_pain_aggravating(repo: PackRegistry) -> None:
    item = repo.pack("ortopedi").items["back_pain_aggravating"]
    assert item.kind == "multi_choice" and item.tier == "T2" and item.module == "back_pain"
    assert [o.code for o in item.options] == ["sitting", "standing", "walking", "bending", "none"]
    level, rules = fired(repo, "ortopedi", {"back_pain_aggravating": ["sitting"]})
    assert level == "GREEN" and not rules  # record only


def test_f10_weight_loss_kg_only_after_weight_loss(engine: SessionEngine, repo: PackRegistry) -> None:
    item = repo.pack("dahiliye").items["weight_loss_kg"]
    assert (item.kind, item.tier, item.min, item.max, item.unit and item.unit.code) == (
        "number",
        "T2",
        0,
        50,
        "kg",
    )
    assert "weight_loss_kg" not in repo.pack("endokrinoloji").items
    log = start("dahiliye")
    log.answer("weight_loss", "no")
    assert "weight_loss_kg" not in engine.replay(log.events).active_items
    log = start("dahiliye")
    log.answer("weight_loss", "yes")
    assert "weight_loss_kg" in engine.replay(log.events).active_items


# --------------------------------------------------------------------------- record

CHANGED = (
    "beyin_cerrahisi", "common", "common_cocuk", "dahiliye", "dermatoloji", "dis_hekimligi", "endokrinoloji",
    "enfeksiyon_hastaliklari", "gastroenteroloji", "genel_cerrahi", "gogus_hastaliklari", "goz_hastaliklari",
    "kadin_dogum", "kalp_damar_cerrahisi", "kardiyoloji", "kulak_burun_bogaz", "noroloji", "ortopedi",
    "psikiyatri", "tibbi_onkoloji", "uroloji",
)  # fmt: skip


@pytest.mark.parametrize("lang", ["en", "ar", "ru"])
def test_translations_of_the_changed_packs_are_signed_for_revision_10(repo: PackRegistry, lang: str) -> None:
    signoff = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    section = signoff[
        signoff.index("## Lexicons, decision tables, staff text and UI strings — revision 10") :
    ]
    for pack in CHANGED:
        path = REPO_PACKS / "i18n" / lang / f"{pack}.yaml"
        raw = path.read_text(encoding="utf-8")
        doc = yaml.safe_load(raw)
        # Pack revisions 11, 12, 13 and 15 re-signed every translation whose Turkish pack they changed
        # (test_signoff_r11, test_signoff_r12, test_signoff_r13, test_signoff_r15).
        assert re.search(
            r"pack revision (1[0-35-9]|2[0-3]) and signed off by Vivax Teknoloji", raw.splitlines()[0]
        ), path
        assert doc["draft"] is False
        assert doc["signoff"]["by"] == "Vivax Teknoloji"
        assert doc["signoff"]["role"] == "clinical sign-off (organisation)"
        assert doc["signoff"]["at"] in (
            "2026-12-12",
            "2026-12-13",
            "2026-12-14",
            "2026-12-15",
            "2026-12-16",
            "2026-12-18",
            "2026-12-19",
        )
        assert f"`i18n/{lang}/{pack}.yaml`" in section, path
    assert repo.language_status(lang).complete


def test_signoff_records_revision_10(repo: PackRegistry) -> None:
    signoff = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    assert re.search(
        r"^\| 10 \| .*`Vivax Teknoloji`, 2026-12-12, on the clinical owner's instruction", signoff, re.M
    )
    for d in repo.departments():
        assert f"`{repo.pack_hash(d.code)}`" in signoff, d.code


def test_f1_breathless_answer_is_read_as_carefully_as_a_red_flag(repo: PackRegistry) -> None:
    """``cp_breathless`` is no longer a red flag, but a misread "no" would close the red-flag follow-up
    ``cp_breathless_rest``: its answer keeps the red-flag reading (a mixed reply abstains, evals r7-35)."""
    from onvizit_protocols.answer_support import item_terms
    from onvizit_protocols.understand import understand

    pack = repo.pack("kardiyoloji")
    terms = item_terms(pack, "cp_breathless")
    assert terms.red_flag and terms.past_event
    assert not item_terms(pack, "cp_relief_rest").red_flag
    got = understand(terms, "biraz nefesim daralayi merdivende. ter yok")
    assert got.abstain == "episodic" and not got.candidates
