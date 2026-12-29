"""RB-47 (owner decision 75): who answers in a paediatric visit. The wording seam, the sign-off gate
of the parent and child drafts, the decorations and the child-reported marks."""

from __future__ import annotations

import datetime as dt
import re
from pathlib import Path
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine, onset_subject
from onvizit_protocols import answerer as an
from onvizit_protocols.dsl import SignOff
from onvizit_protocols.frontier import red_rule_inputs
from onvizit_protocols.registry import PackCompileError

OVERLAY = REPO_PACKS.parent / "overlays" / an.OVERLAY_FILE
SIGNOFF = SignOff(by="test clinician", role="paediatrics", at=dt.date(2026, 12, 19))


def approved(overlay: an.AnswererOverlay) -> an.AnswererOverlay:
    return overlay.model_copy(update={"approved": True, "signoff": SIGNOFF})


@pytest.fixture(scope="module")
def shipped() -> PackRegistry:
    """The repository's packs with the overlay exactly as shipped (signed, clinician, 2026-12-19)."""
    return PackRegistry.load(REPO_PACKS)


def unsigned(overlay: an.AnswererOverlay) -> an.AnswererOverlay:
    return overlay.model_copy(update={"approved": False, "signoff": None})


@pytest.fixture(scope="module")
def draft() -> PackRegistry:
    """The same packs with the overlay's gate closed again (what an unsigned draft gives)."""
    registry = PackRegistry.load(REPO_PACKS)
    overlay = an.load_overlay(OVERLAY)
    assert overlay is not None
    registry.use_answerer_overlay(unsigned(overlay))
    return registry


@pytest.fixture(scope="module")
def signed() -> PackRegistry:
    """The same packs with the drafts approved in memory (what a signed overlay would give)."""
    registry = PackRegistry.load(REPO_PACKS)
    draft = an.load_overlay(OVERLAY)
    assert draft is not None
    registry.use_answerer_overlay(approved(draft))
    return registry


def paediatric(answerer: str | None = None, reason: str = "start") -> Log:
    log = Log()
    log.add("session_started", department_booked="pediatri", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="pediatri")
    if answerer:
        log.add("answerer_set", answerer=answerer, reason=reason)
    log.add("narrative_submitted", text_ref="narr-1", source="typed")
    log.add("facts_extracted", facts=[], yellow_review=[])
    log.add("narrative_finished", reason="patient_done")
    return log


def ask(engine: SessionEngine, log: Log, item_id: str) -> dict[str, Any]:
    log.add("question_presented", item_id=item_id, chosen_by="static")
    question = engine.replay(log.events).question
    assert question is not None and question["item_id"] == item_id
    return question


# --- which packs are child packs ----------------------------------------------------------------------


def test_child_pack_comes_from_pack_metadata(shipped: PackRegistry):
    child = [d.code for d in shipped.departments() if an.child_pack(shipped.pack(d.code))]
    assert child == ["pediatri"]
    # The signed bound of the age item decides, not the department's name.
    assert shipped.pack("pediatri").items["age_years"].max == 17
    assert shipped.pack("dahiliye").items["age_years"].max >= an.ADULT_AGE


# --- the sign-off gate --------------------------------------------------------------------------------


def test_the_shipped_overlay_is_signed_by_role_for_exactly_the_reviewed_words(shipped: PackRegistry):
    """Owner decision 86 item 9: the reviewed parent and child wordings are signed (clinician, 2026-12-19),
    recorded by role, each entry with the hash of exactly the words signed."""
    overlay = an.load_overlay(OVERLAY)
    assert overlay is not None and overlay.approved is True and overlay.signoff is not None
    assert (overlay.signoff.role, overlay.signoff.at) == ("clinician", dt.date(2026, 12, 19))
    assert overlay.signoff.by == "Vivax Teknoloji"  # the organisation, never a person
    assert "PENDING CLINICIAN SIGN-OFF" not in OVERLAY.read_text(encoding="utf-8")
    # 34 since pack revision 31: the child form of the two-part dehydration question is out (decision 134,
    # L1) and the child forms of the new and split questions are in (decision 143); 33 since pack revision 38
    # (decision 201): the green-vomit child form is retired with its item; 34 since pack revision 40 (owner
    # decision 212): the child form of revision 33's green-vomit question; 37 since C-FLOW v1.0.1 (C-MED
    # draft 3, owner 2026-12-29): the child forms of three revision-33 red flags.
    assert len(overlay.items) == 37
    for entry in overlay.items.values():
        assert entry.approved_sha256 == an.wording_sha256(entry)
    assert shipped.answerer_overlay == overlay
    wordings = shipped.answerer_wordings
    assert set(wordings.child) == {i for i, e in overlay.items.items() if e.child_tr}
    assert set(wordings.parent) == {i for i, e in overlay.items.items() if e.parent_tr}


def test_a_word_changed_after_the_signoff_is_not_used(shipped: PackRegistry):
    overlay = shipped.answerer_overlay
    assert overlay is not None
    edited = overlay.items["cough"].model_copy(update={"child_tr": "Çok öksürüyor musun?"})
    added = overlay.items["rash"].model_copy(update={"approved_sha256": None})
    items = {**overlay.items, "cough": edited, "rash": added}
    wordings = an.active_wordings(overlay.model_copy(update={"items": items}), [shipped.pack("pediatri")])
    assert "cough" not in wordings.child and "rash" not in wordings.child
    assert "ear_side" in wordings.child


@pytest.mark.parametrize("answerer", ["parent", "child"])
def test_an_unapproved_draft_never_reaches_a_session(draft: PackRegistry, answerer: str):
    """With the gate closed (approved: false, no sign-off record) every question of a paediatric session
    is a signed pack text."""
    assert draft.answerer_wordings == an.EMPTY_WORDINGS
    shipped = draft
    pack = shipped.pack("pediatri")
    engine = SessionEngine(shipped)
    drafts = {t for e in shipped.answerer_overlay.items.values() for t in (e.parent_tr, e.child_tr) if t}
    # Kit 3f.2e: the onset question names the complaint in the signed onset table (C-MED gate 3f.2e).
    signed_texts = {c.text_tr for c in pack.clips.values()} | onset_subject.SIGNED_TR
    log = paediatric(answerer)
    seen = 0
    while (state := engine.replay(log.events)).screen == "question":
        question = state.question
        assert question is not None
        assert question["text_tr"] in signed_texts and question["text_tr"] not in drafts
        assert question["wording"] in ("signed", "proxy")
        # C-FLOW v1.0.1 (owner's option (a)): child_colour is always the parent's question.
        assert question["audience"] == ("parent" if question["item_id"] in an.PARENT_ONLY_ITEMS else answerer)
        for option in question["options"]:
            assert option["text_tr"] in signed_texts
        item = pack.items[question["item_id"]]
        value: Any = (
            "no"
            if item.kind == "yes_no"
            else item.options[0].code
            if item.kind == "single_choice"
            else [item.options[-1].code]
            if item.kind == "multi_choice"
            else 2
            if item.kind in ("number", "scale")
            else "narr-x"
        )
        log.answer(item.id, value)
        seen += 1
    assert seen >= 10


def test_approval_needs_a_signoff_record(tmp_path: Path):
    body = yaml.safe_load(OVERLAY.read_text(encoding="utf-8"))
    path = tmp_path / an.OVERLAY_FILE
    no_record = {**body, "approved": True, "signoff": None}
    path.write_text(yaml.safe_dump(no_record, allow_unicode=True), encoding="utf-8")
    with pytest.raises(an.OverlayError):
        an.load_overlay(path)
    signed_body = {
        **body,
        "approved": True,
        "signoff": {"by": "c", "role": "paediatrics", "at": "2026-12-19"},
    }
    path.write_text(yaml.safe_dump(signed_body, allow_unicode=True), encoding="utf-8")
    loaded = an.load_overlay(path)
    assert loaded is not None and loaded.approved
    unsigned_with_record = {**signed_body, "approved": False}
    path.write_text(yaml.safe_dump(unsigned_with_record, allow_unicode=True), encoding="utf-8")
    with pytest.raises(an.OverlayError):
        an.load_overlay(path)


def test_a_malformed_overlay_stops_the_registry(tmp_path: Path):
    packs = tmp_path / "packs"
    packs.symlink_to(REPO_PACKS)
    (tmp_path / "overlays").mkdir()
    (tmp_path / "overlays" / an.OVERLAY_FILE).write_text("overlay_version: 9\n", encoding="utf-8")
    with pytest.raises(PackCompileError):
        PackRegistry.load(packs)


def test_no_overlay_file_means_no_overlay(tmp_path: Path):
    assert an.load_overlay(tmp_path / "missing.yaml") is None
    assert an.active_wordings(None, []) == an.EMPTY_WORDINGS


def test_a_stale_or_foreign_entry_is_not_used(shipped: PackRegistry):
    draft = an.load_overlay(OVERLAY)
    assert draft is not None
    pack = shipped.pack("pediatri")
    entry = draft.items["cough"]
    items = {
        **draft.items,
        "cough": entry.model_copy(update={"source_sha256": "0" * 64}),
        "ear_side": draft.items["ear_side"].model_copy(update={"child_options_tr": {"ust": "Üst"}}),
        "no_such_item": entry,
    }
    wordings = an.active_wordings(approved(draft.model_copy(update={"items": items})), [pack])
    assert "cough" not in wordings.child and "no_such_item" not in wordings.child
    assert "ear_side" not in wordings.child and "ear_side" not in wordings.parent
    assert "rash" in wordings.child


def test_an_entry_rewords_only_the_signed_text_it_names(signed: PackRegistry):
    """Item ids are shared between packs: the child wording of the child core's ``allergies`` is never
    used for the adult core's ``allergies``, whose signed text is another one."""
    assert (
        signed.pack("dahiliye").items["allergies"].text_tr
        != signed.pack("pediatri").items["allergies"].text_tr
    )
    loc = SessionEngine(signed)._localized("dahiliye", "tr")
    for who in ("parent", "child"):
        got = an.select_wording(loc, "allergies", "item:allergies:text", who, signed.answerer_wordings)
        # The adult item keeps its own signed wordings (the parent path: its signed relative's wording).
        assert got.source in ("signed", "proxy")
        assert got.text in {c.text_tr for c in signed.pack("dahiliye").clips.values()}


# --- the drafts ---------------------------------------------------------------------------------------


def test_the_drafts_cover_every_question_a_paediatric_session_can_ask(shipped: PackRegistry):
    draft = an.load_overlay(OVERLAY)
    assert draft is not None
    pack = shipped.pack("pediatri")
    askable = [i for i in pack.item_order if pack.items[i].derived_from is None]
    texts = {i: pack.items[i].text_tr for i in pack.item_order}
    assert an.stale_entries(draft, texts) == []
    assert set(draft.items) <= set(askable)
    # The only question with no child form is asked about a baby, who never answers; pack revision 23's
    # family and past history (P1 to P3) have no child form signed (O-6 was not approved): a child who
    # answers hears the signed wording, which addresses the parent (the question order is the same, P16).
    r23 = {"siblings_sisters", "siblings_brothers", "chronic_illness", "chronic_illness_list"}
    r23 |= {"previous_surgery", "surgery_list", "family_history", "family_history_detail"}
    # Pack revision 31 (decisions 134 and 143): the child RED core's closing question is addressed to the
    # parent (the RED core is never in child wording); the new questions have their signed child forms.
    r31 = {"red_core_anything_else"}
    no_child_form = set(askable) - {i for i, e in draft.items.items() if e.child_tr}
    # Pack revision 33 (decision 160): the new red flags' child forms were not signed with it; C-FLOW v1.0.1
    # (C-MED draft 3, owner 2026-12-29) signed three of them; `child_colour` is always asked of the parent.
    r33 = {"child_colour"}
    assert no_child_form == {"infant_under_3_months"} | r23 | (r31 & set(askable)) | r33
    for item_id in askable:
        signed_text = pack.items[item_id].text_tr
        entry = draft.items.get(item_id)
        parent = (entry.parent_tr if entry else None) or signed_text
        # Every parent form addresses the parent formally.
        assert re.search(r"[Çç]ocuğunuz|[Bb]ebeğiniz|iniz\b|ınız\b|unuz\b|ünüz\b", parent), item_id


def test_draft_wording_rules(shipped: PackRegistry):
    draft = an.load_overlay(OVERLAY)
    assert draft is not None
    pack = shipped.pack("pediatri")
    formal = re.compile(
        r"[Çç]ocuğunuz|\b[Ss]iz\b|sınız\b|siniz\b|sunuz\b|sünüz\b|ınız\b|iniz\b|unuz\b|ünüz\b"
    )
    for item_id, entry in draft.items.items():
        item = pack.items[item_id]
        for text in (entry.parent_tr, entry.child_tr):
            if text:
                # One question per screen, exactly as the signed text has it.
                assert text.count("?") == item.text_tr.count("?") == 1, item_id
                assert text == text.strip() and "  " not in text
        if entry.child_tr:
            assert not formal.search(entry.child_tr), item_id  # informal "sen" throughout
            assert not formal.search(entry.child_help_tr or ""), item_id
            # Numbers a signed text shows stay the same numbers.
            assert re.findall(r"\d+", entry.child_tr) == re.findall(r"\d+", item.text_tr), item_id
        if entry.child_options_tr:
            assert set(entry.child_options_tr) <= {o.code for o in item.options}, item_id


def test_red_flag_child_drafts_keep_the_alarm_words(shipped: PackRegistry):
    """A red-flag question keeps its meaning exactly: the sign it asks about is named, not softened."""
    draft = an.load_overlay(OVERLAY)
    assert draft is not None
    must_name = {
        "severe_bleeding": ("durmayan", "kanama"),
        "child_lethargy": ("uykulu", "gevşek", "uyandırmak"),
        "child_breathing_difficulty": ("Nefes", "zorlanıyor", "kaburga", "içeri çekiliyor"),
        "child_seizure": ("kendinden geç", "kasıl", "titre", "nöbet"),
        # Pack revision 31 (decision 143): the split dehydration question and the belly red flags.
        "child_dehydration": ("daha az çiş",),
        "child_dry_mouth": ("çok kuru", "gözyaşın gelmiyor"),
        # Revision 38 (decision 201): `child_bilious_vomit` and its child form are retired (green vomit is
        # asked once, by revision 33's `child_green_vomit`, which has no child form).
        "child_belly_distension": ("şişlik", "gerginlik"),
        # Pack revision 40 (owner decision 212): the past and the present.
        "child_green_vomit": ("Yeşil", "kustun", "kusuyor"),
        "child_stiff_neck": ("Ateşinle", "ense", "sertleşti", "öne eğmekte"),
        "child_non_fading_rash": ("Ateşinle", "solmayan", "morumsu", "döküntü"),
        # C-FLOW v1.0.1 (C-MED draft 3, signed by the owner 2026-12-29).
        "child_face_swelling": ("Yüzün", "dudakların", "dilin", "şişti"),
        "child_testicular_pain": ("torbada", "birden", "çok kötü", "ağrı"),
        "child_ingestion": ("ilaç", "temizlik malzemesi", "pil", "yuttun", "yutmuş"),
    }
    pack = shipped.pack("pediatri")
    # Pack revision 33 (decision 160): the new red flags had no signed child form; `child_colour` never gets
    # one (always asked of the parent, answerer.PARENT_ONLY_ITEMS).
    r33 = {"child_colour"}
    assert set(must_name) == {i for i, item in pack.items.items() if item.red_flag} - r33
    for item_id, words in must_name.items():
        child = draft.items[item_id].child_tr
        assert child is not None
        for word in words:
            assert word in child, (item_id, word)
        for softener in ("biraz", "galiba", "belki", "sanki", "küçük bir"):
            assert softener not in child.lower(), (item_id, softener)


# --- the one seam -------------------------------------------------------------------------------------


def test_wording_by_answerer(signed: PackRegistry):
    engine = SessionEngine(signed)
    pack = signed.pack("pediatri")
    draft = signed.answerer_overlay
    assert draft is not None
    by = {who: ask(engine, paediatric(who), "allergies") for who in (None, "parent", "child")}
    assert by[None]["text_tr"] == pack.items["allergies"].text_tr
    assert "audience" not in by[None] and "wording" not in by[None]  # no answerer: as before
    # The signed text already addresses the parent: with no parent draft it is the parent's wording.
    assert by["parent"]["text_tr"] == pack.items["allergies"].text_tr
    assert (by["parent"]["audience"], by["parent"]["wording"]) == ("parent", "signed")
    assert by["child"]["text_tr"] == draft.items["allergies"].child_tr
    assert (by["child"]["audience"], by["child"]["wording"]) == ("child", "child")
    assert by["child"]["clip_sha256"] != by["parent"]["clip_sha256"]
    assert by["child"]["why_tr"] is None

    parent_list = ask(engine, paediatric("parent").answer("allergies", "yes"), "allergy_list")
    assert parent_list["text_tr"] == draft.items["allergy_list"].parent_tr
    assert (parent_list["audience"], parent_list["wording"]) == ("parent", "parent")


def test_child_option_labels_change_but_codes_never_do(signed: PackRegistry):
    engine = SessionEngine(signed)
    pack = signed.pack("pediatri")
    child = ask(engine, paediatric("child"), "sex")
    parent = ask(engine, paediatric("parent"), "sex")
    assert [o["code"] for o in child["options"]] == [o["code"] for o in parent["options"]]
    assert [o["code"] for o in child["options"]] == [o.code for o in pack.items["sex"].options]
    assert [o["text_tr"] for o in child["options"]] == ["Kızım", "Erkeğim", "Söylemek istemiyorum"]
    assert [o["text_tr"] for o in parent["options"]] == [o.text_tr for o in pack.items["sex"].options]


def test_never_a_mix_inside_one_question(signed: PackRegistry):
    """Child wording brings its own help and option labels; a question with no child wording keeps the
    signed text, help and labels together."""
    engine = SessionEngine(signed)
    pack = signed.pack("pediatri")
    draft = signed.answerer_overlay
    assert draft is not None
    complaint = pack.items["chief_complaint"]
    log = Log()
    log.add("session_started", department_booked="pediatri", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="pediatri")
    log.add("answerer_set", answerer="child", reason="start")
    loc = engine._localized("pediatri", "tr")
    child = an.select_wording(
        loc, "chief_complaint", "item:chief_complaint:text", "child", signed.answerer_wordings
    )
    assert child.help == draft.items["chief_complaint"].child_help_tr != complaint.help_tr
    baby = an.select_wording(
        loc, "infant_under_3_months", "item:infant_under_3_months:text", "child", signed.answerer_wordings
    )
    assert (baby.text, baby.source, baby.options) == (
        pack.items["infant_under_3_months"].text_tr,
        "signed",
        None,
    )
    # A clarify rephrasing the engine chose stays the signed one, whoever answers.
    clarified = an.select_wording(
        loc, "severe_bleeding", "clarify:severe_bleeding", "child", signed.answerer_wordings
    )
    assert (clarified.text, clarified.source) == (pack.clarify["severe_bleeding"], "signed")


def test_parent_falls_back_to_the_signed_relative_wording(signed: PackRegistry):
    """Outside the child packs some items carry the signed relative's wording (``text_proxy_tr``): the
    parent path uses it when there is no parent wording."""
    pack = signed.pack("dahiliye")
    item_id = next(i for i, item in pack.items.items() if item.text_proxy_tr)
    loc = SessionEngine(signed)._localized("dahiliye", "tr")
    key = f"item:{item_id}:text"
    parent = an.select_wording(loc, item_id, key, "parent", signed.answerer_wordings)
    assert (parent.text, parent.source, parent.audience) == (
        pack.items[item_id].text_proxy_tr,
        "proxy",
        "parent",
    )
    assert parent.sha256 == pack.clips[f"item:{item_id}:proxy"].sha256
    child = an.select_wording(loc, item_id, key, "child", signed.answerer_wordings)
    patient = an.select_wording(loc, item_id, key, "patient", signed.answerer_wordings)
    assert child.text == patient.text == pack.items[item_id].text_tr
    assert (child.source, child.audience, patient.audience) == ("signed", "child", "patient")


def test_the_overlay_is_turkish_only(signed: PackRegistry):
    if not signed.language_status("en").complete:
        pytest.skip("no complete English translation")
    loc = signed.localized("pediatri", "en")
    child = an.select_wording(loc, "cough", "item:cough:text", "child", signed.answerer_wordings)
    assert (child.text, child.source) == (loc.clips["item:cough:text"].text, "signed")


def test_answerer_outside_a_child_pack_is_refused(signed: PackRegistry):
    engine = SessionEngine(signed)
    log = Log()
    log.add("session_started", department_booked="dahiliye", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="dahiliye")
    before = engine.replay(log.events)
    log.add("answerer_set", answerer="child", reason="start")
    after = engine.replay(log.events)
    assert after.rejected_events[-1]["reason"] == "answerer_not_applicable"
    assert after.answerer is None and after.answerer_log == []
    assert after.screen == before.screen


def test_switch_is_recorded_and_answers_keep_who_gave_them(signed: PackRegistry):
    engine = SessionEngine(signed)
    log = paediatric("child").answer("cough", "yes")
    log.add("answerer_set", answerer="parent", reason="menu")
    log.add("answerer_set", answerer="parent", reason="menu")  # no change: not logged twice
    log.answer("rash", "no")
    state = engine.replay(log.events)
    assert state.answerer == "parent"
    assert [(r["answerer"], r["reason"]) for r in state.answerer_log] == [
        ("child", "start"),
        ("parent", "menu"),
    ]
    assert state.answers["cough"]["by"] == "child" and state.answers["rash"]["by"] == "parent"
    plain = engine.replay(paediatric().answer("cough", "yes").events)
    assert "by" not in plain.answers["cough"] and plain.answerer is None


def test_red_core_is_adult_wording_addressed_to_the_parent(signed: PackRegistry):
    engine = SessionEngine(signed)
    pack = signed.pack("pediatri")
    log = paediatric("child").answer("severe_bleeding", "yes")
    slots = [["allergies"], ["current_medicines"]]
    log.add("red_core_started", slots=slots, max_questions=2)
    state = engine.replay(log.events)
    assert state.screen == "red_core" and state.question is not None
    assert state.question["item_id"] == "allergies"
    assert state.question["text_tr"] == pack.items["allergies"].text_tr  # the signed adult wording
    assert (state.question["audience"], state.question["wording"]) == ("parent", "signed")
    assert state.red is not None and state.red["text_tr"] == pack.red_scripts["s_red_child"]


# --- bands, decorations, child-reported ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("age", "band", "mode"),
    [(None, "unknown", "teen"), (3, "none", "off"), (5, "none", "off"), (6, "playful", "playful")]
    + [(8, "playful", "playful"), (10, "playful", "playful"), (12, "playful", "playful")]
    + [(13, "teen", "teen"), (15, "teen", "teen"), (17, "teen", "teen")],
)
def test_age_bands(age: int | None, band: str, mode: str):
    assert an.age_band(age, 6, 12) == band
    assert an.child_mode("child", band) == mode
    assert an.child_mode("parent", band) == an.child_mode("patient", band) == "off"


def test_decorations_come_from_the_closed_vocabulary(shipped: PackRegistry):
    pack = shipped.pack("pediatri")
    serious = {i for i, item in pack.items.items() if item.red_flag} | set(red_rule_inputs(pack))
    for item_id in pack.item_order:
        assert an.decoration(pack, item_id, "off") is None
        playful = an.decoration(pack, item_id, "playful")
        teen = an.decoration(pack, item_id, "teen")
        assert playful is not None and teen is not None
        for d in (playful, teen):
            assert set(d) == {"topic", "emoji", "reward", "mascot_expression"}
            assert d["reward"] in an.REWARDS and d["mascot_expression"] in an.MASCOT_EXPRESSIONS
            assert d["emoji"] is None or d["emoji"] == an.EMOJI[d["topic"]]
        # A teenager gets no emoji and no reward on any question.
        assert (teen["emoji"], teen["reward"]) == (None, "none")
        if item_id in serious:
            # Nothing playful on a red-flag question or an input of a RED rule.
            assert (playful["emoji"], playful["reward"], playful["mascot_expression"]) == (
                None,
                "none",
                "care",
            )
        else:
            assert playful["reward"] == "star"
    assert an.decoration(pack, "ear_pain", "playful")["emoji"] == "👂"
    assert an.decoration(pack, "medicine_list", "playful")["topic"] == "medicine"


@pytest.mark.parametrize(
    ("mode", "setting", "red", "expected"),
    [
        ("off", "full", False, (None, None)),
        ("off", None, True, (None, None)),
        ("playful", None, False, ("full", "clap")),
        ("playful", "subtle", False, ("full", "clap")),
        ("playful", "full", False, ("full", "clap")),
        ("playful", "nonsense", False, ("full", "clap")),
        ("playful", "off", False, ("off", None)),
        ("playful", None, True, ("off", None)),
        ("teen", None, False, ("subtle", None)),
        ("teen", "full", False, ("subtle", None)),
        ("teen", "off", False, ("off", None)),
        ("teen", None, True, ("off", None)),
    ],
)
def test_celebration_level_and_the_child_cheer(mode: str, setting: object, red: bool, expected: tuple):
    """Child mode uses ``full`` (playful, with the clap clip) or ``subtle`` (teen); ``celebrations.level``
    is read defensively and only its ``off`` is obeyed; nothing celebrates after a red-flag fact."""
    level, cheer = an.celebration(mode, setting, red)
    assert (level, cheer) == expected
    assert level is None or level in an.CELEBRATION_LEVELS
    assert cheer is None or cheer in an.MASCOT_EXPRESSIONS


def test_child_reported_items(shipped: PackRegistry):
    pack = shipped.pack("pediatri")
    marked = {i for i in pack.item_order if an.child_reported(pack, i)}
    assert {i for i, item in pack.items.items() if item.red_flag} <= marked
    assert {"allergies", "allergy_list", "current_medicines", "medicine_list"} <= marked
    assert {
        "antipyretic_given",
        "antipyretic_hours_ago",
        "child_fever_max",
        "severity",
        "age_years",
    } <= marked
    assert {"child_fever", "infant_under_3_months"} <= marked  # inputs of the RED rule r_infant_fever
    assert not {"cough", "rash", "ear_pain", "onset", "chief_complaint", "child_vaccines"} & marked
    assert not an.child_reported(pack, "no_such_item")


def test_parent_check_lists_the_childs_red_flag_medicine_and_allergy_answers(signed: PackRegistry):
    engine = SessionEngine(signed)
    pack = signed.pack("pediatri")
    log = paediatric("child").answer("cough", "yes").answer("allergies", "no").answer("child_lethargy", "no")
    log.add("answerer_set", answerer="parent", reason="menu")
    log.answer("current_medicines", "no").answer("child_seizure", "no")
    state = engine.replay(log.events)
    assert an.parent_check_items(pack, state.answers) == ["allergies", "child_lethargy"]
    assert (
        an.parent_check_items(pack, engine.replay(paediatric().answer("allergies", "no").events).answers)
        == []
    )


def test_child_reported_line():
    assert an.child_reported_line([]) is None
    assert an.child_reported_line(["Alerji", "Ateş."]) == "Çocuk bildirdi: Alerji; Ateş."
    assert an.child_reported_line(["Alerji"], confirmed=True) == "Çocuk bildirdi, ebeveyn onayladı: Alerji."


#: Pack revision 31 (decision 143): the signed child ("sen") forms of the new paediatric questions (the
#: green-vomit one retired with its item in revision 38, decision 201).
R31_CHILD = {
    "child_belly_pain": "Karnın ağrıyor mu?",
    "child_stool_blood": "Kakanda kan ya da kapkara renk gördün mü?",
    "child_belly_distension": "Karnında belirgin bir şişlik ya da gerginlik var mı?",
    "child_pain_migration": "Ağrın önce göbeğinin çevresinde başlayıp sonra sağ alt tarafa mı geçti?",
    "child_dehydration": "Her zamankinden çok daha az çiş yapıyor musun?",
    "child_dry_mouth": "Ağzın çok kuru mu, ya da ağlarken gözyaşın gelmiyor mu?",
}


@pytest.mark.parametrize("item_id", sorted(R31_CHILD))
def test_r31_a_child_hears_the_signed_sen_form_and_a_parent_the_siz_form(signed: PackRegistry, item_id: str):
    pack = signed.pack("pediatri")
    loc = SessionEngine(signed)._localized("pediatri", "tr")
    key = f"item:{item_id}:text"
    child = an.select_wording(loc, item_id, key, "child", signed.answerer_wordings)
    parent = an.select_wording(loc, item_id, key, "parent", signed.answerer_wordings)
    assert (child.text, child.audience) == (R31_CHILD[item_id], "child")
    assert child.source != "signed"  # the overlay's signed child form, not the pack text
    assert parent.text == pack.items[item_id].text_tr and parent.audience == "parent"
    assert re.search(r"[Çç]ocuğunuz", parent.text) and "Çocuğunuz" not in child.text
    # The RED core is always adult wording, addressed to the parent, whoever answers.
    core = an.select_wording(loc, item_id, key, "child", signed.answerer_wordings, red_core=True)
    assert core.text == pack.items[item_id].text_tr


def test_only_child_colour_is_asked_of_the_parent_whoever_answers() -> None:
    """C-MED (addendum 7): the audience "parent" for a child answering applies to ``child_colour`` only (the
    owner's option (a)); every other item keeps the answerer's audience."""
    assert an.PARENT_ONLY_ITEMS == frozenset({"child_colour"})
