"""Pack revision 7 (content/packs/SIGNOFF.md): the round-3 clinical sign-off
(docs/review/clinical-signoff-r3-2026-12-11.md), the rows approved as proposed that have one proposal.

- A1b, A5a, A7, A8, A4b, A6e, A6f: wording, labels and options, with the proposal's en/ar/ru texts.
- C1a-C1f: the new item field ``why_tr`` (and ``why`` in the translations), shown when the patient asks
  why a universal red flag is asked.
- A4a: the onset said in the story carries the unit and amount its own clause states; they are recorded
  only when the patient confirms that fact (never on reject, edit or a different start in another turn).
"""

from __future__ import annotations

from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.dsl import PackSpec
from onvizit_protocols.i18n import translation_problems


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


@pytest.fixture(scope="module")
def engine(repo: PackRegistry) -> SessionEngine:
    return SessionEngine(repo)


def texts(repo: PackRegistry, dept: str, lang: str, item_id: str) -> dict[str, Any]:
    loc = repo.localized(dept, lang)
    return {
        "text": loc.clips[f"item:{item_id}:text"].text,
        "label": loc.labels[item_id],
        "help": loc.help.get(item_id),
        "options": loc.options[item_id],
        "why": loc.why.get(item_id),
    }


# --------------------------------------------------------------------------- A: wording

WORDING = [
    # A1b: the severity scale names its subject (still "now"). Reworded in revision 9 (R7-4): "rahatsız
    # ediyor" and the "olabilecek en kötü" anchor fit a painless complaint.
    (
        "genel",
        "severity",
        {
            "tr": (
                "Şikâyetiniz şu anda sizi ne kadar rahatsız ediyor? "
                "0 hiç rahatsız etmiyor, 10 ise olabilecek en kötü demek."
            ),
            "en": (
                "How much is your problem bothering you right now? "
                "Zero means not at all, ten means the worst it could be."
            ),
            "ar": "إلى أي حد تزعجكم شكواكم الآن؟ صفر يعني لا تزعجكم أبدًا، وعشرة تعني أسوأ ما يمكن.",
            "ru": (
                "Насколько Вас беспокоит жалоба сейчас? "
                "Ноль значит совсем не беспокоит, десять значит хуже быть не может."
            ),
        },
    ),
    # A5a: episodic chest pain answers "yes".
    (
        "kardiyoloji",
        "chest_pain_present",
        {
            "tr": "Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile.",
            "en": (
                "Do you get pain, pressure or tightness in your chest? Even if you do not have it right now."
            ),
            "ar": "هل يحدث لكم ألم أو ضغط أو انقباض في الصدر؟ حتى لو لم يكن موجودًا الآن.",
            "ru": "Бывает ли у Вас боль, давление или сжатие в груди? Даже если сейчас этого нет.",
        },
    ),
    # A8: a seizure on an earlier day of the same illness counts.
    (
        "pediatri",
        "child_seizure",
        {
            "tr": (
                "Bu hastalık sırasında çocuğunuzda bilinç "
                "kaybıyla birlikte kasılma ya da titreme nöbeti oldu mu?"
            ),
            "en": (
                "During this illness, has your child had a "
                "fit, with stiffening or shaking and not responding?"
            ),
            "ar": "هل أُصيب طفلكم خلال هذا المرض بنوبة تشنج أو ارتعاش مع فقدان الوعي؟",
            "ru": "Были ли у ребёнка во время этой болезни судороги с потерей сознания?",
        },
    ),
    # A4b: the child's single onset question.
    (
        "pediatri",
        "onset",
        {
            "tr": "Çocuğunuzun bu şikâyeti ne zamandır var?",
            "en": "How long has your child had this problem?",
            "ar": "منذ متى يعاني طفلكم من هذه الشكوى؟",
            "ru": "Как давно ребёнка беспокоит эта жалоба?",
        },
    ),
]


@pytest.mark.parametrize(("dept", "item_id", "want"), WORDING)
@pytest.mark.parametrize("lang", ["tr", "en", "ar", "ru"])
def test_signed_question_texts(
    repo: PackRegistry, dept: str, item_id: str, want: dict[str, str], lang: str
) -> None:
    assert texts(repo, dept, lang, item_id)["text"] == want[lang]


def test_a8_child_seizure_stays_an_explicit_red_flag(repo: PackRegistry) -> None:
    item = repo.pack("pediatri").items["child_seizure"]
    assert item.red_flag and item.kind == "yes_no" and item.tier == "T0"
    assert any(r.id == "r_child_seizure" for r in repo.pack("pediatri").red_rules)


def test_a7_pain_present_label_says_now(repo: PackRegistry) -> None:
    want = {"tr": "Şu anda ağrı", "en": "Pain right now", "ar": "ألم الآن", "ru": "Боль сейчас"}
    for lang, label in want.items():
        assert texts(repo, "genel", lang, "pain_present")["label"] == label, lang


def test_a4b_child_onset_help_and_derived_items(repo: PackRegistry) -> None:
    helps = {
        "tr": "Örneğin: dünden beri, 3 gündür, 2 haftadır.",
        "en": "For example, since yesterday, three days or two weeks.",
        "ar": "مثلًا منذ الأمس، أو منذ ثلاثة أيام، أو منذ أسبوعين.",
        "ru": "Например, со вчерашнего дня, три дня или две недели.",
    }
    for lang, help_text in helps.items():
        assert texts(repo, "pediatri", lang, "onset")["help"] == help_text, lang
    items = repo.pack("pediatri").items
    # Pack revision 17 (sign-off item 10): "Dün" added.
    assert [o.code for o in items["onset"].options] == ["today", "yesterday", "few_days", "weeks", "months"]
    adult = repo.pack("genel").items
    for item_id in ("onset_unit", "onset_amount"):
        assert items[item_id].derived_from == "onset", item_id
        assert items[item_id].model_dump(exclude={"text_tr"}) == adult[item_id].model_dump(
            exclude={"text_tr"}
        )


def test_a6e_a6f_daily_limits_options(repo: PackRegistry) -> None:
    want = {
        "tr": ("Oturmak ya da araç kullanmak", "Diğer", "Hiçbiri"),
        "en": ("Sitting or driving", "Other", "None of these"),
        "ar": ("الجلوس أو قيادة السيارة", "غير ذلك", None),
        "ru": ("Сидеть или водить машину", "Другое", None),
    }
    item = repo.pack("ortopedi").items["daily_limits"]
    assert [o.code for o in item.options][-3:] == ["sitting_driving", "other", "none"]
    for lang, (sitting, other, none) in want.items():
        options = texts(repo, "ortopedi", lang, "daily_limits")["options"]
        assert options["sitting_driving"] == sitting, lang
        assert options["other"] == other, lang
        if none is not None:
            assert options["none"] == none, lang


def test_a1b_severity_still_asks_about_now_and_keeps_its_rule(repo: PackRegistry) -> None:
    pack = repo.pack("genel")
    assert "şu anda" in pack.items["severity"].text_tr
    assert any(y.id == "y_high_severity" for y in pack.yellow_rules)


# --------------------------------------------------------------------------- C1: why_tr

# Pack revision 15: owner-approved wording 2026-12-14 (the bleeding question is asked with a context only).
WHY_ADULT = {
    "tr": "Anlattıklarınız kanama riskini artırabileceği için soruyoruz, acil bir durumu kaçırmamak için.",
    "en": "We ask because what you have told us may raise the risk of bleeding, so that we do not miss "
    "anything urgent.",
    "ar": "نسأل لأن ما ذكرتموه قد يزيد من خطر النزيف، حتى لا يفوتنا أي أمر عاجل.",
    "ru": "Мы спрашиваем, потому что то, что вы рассказали, может повышать риск кровотечения, чтобы не "
    "пропустить ничего срочного.",
}
WHY_CHILD = {
    "tr": "Bu soruyu her çocuk için soruyoruz, acil bir durumu kaçırmamak için.",
    "en": "We ask this about every child, so that we do not miss anything urgent.",
    "ar": "نطرح هذا السؤال عن كل طفل، حتى لا يفوتنا أي أمر عاجل.",
    "ru": "Мы задаём этот вопрос о каждом ребёнке, чтобы не пропустить ничего срочного.",
}
CHILD_RED_FLAGS = (
    "severe_bleeding",
    "child_lethargy",
    "child_breathing_difficulty",
    "child_dehydration",
    "child_seizure",
)


@pytest.mark.parametrize("lang", ["tr", "en", "ar", "ru"])
def test_c1_why_texts(repo: PackRegistry, lang: str) -> None:
    for d in repo.departments():
        if d.code == "pediatri":
            continue
        assert texts(repo, d.code, lang, "severe_bleeding")["why"] == WHY_ADULT[lang], d.code
    for item_id in CHILD_RED_FLAGS:
        assert texts(repo, "pediatri", lang, item_id)["why"] == WHY_CHILD[lang], item_id


REVISION_15_WHY = frozenset({"high_cholesterol", "hypertension", "diabetes", "periods_stopped"})


def test_c1_only_the_signed_rows_carry_a_why(repo: PackRegistry) -> None:
    """C1g (self-harm) was left open in revision 7; revision 9 (C6) reuses its help text as `why_tr`."""
    for d in repo.departments():
        pack = repo.pack(d.code)
        carried = {i for i, item in pack.items.items() if item.why_tr}
        want = set(CHILD_RED_FLAGS) if d.code == "pediatri" else {"severe_bleeding"}
        if d.code != "pediatri":  # pack revision 10 (round-8 F12): four common history items
            want |= {"previous_surgery", "family_history", "fall_risk", "blood_group"}
            want |= {"onset_days_count", "alcohol_use"}  # pack revision 11 (ddx-depth EHR core)
            want |= REVISION_15_WHY & set(pack.items)  # pack revision 15 (sign-off item 7)
        if "self_harm_thoughts" in pack.items and d.code != "pediatri":
            want.add("self_harm_thoughts")
        # Pack revision 23 (sign-off items H1, H2, H6, P3): the siblings, a child's health and the child's
        # family history carry the signed why-line.
        adult_why = {"siblings_sisters", "siblings_brothers", "children_health"}
        want |= {"family_history"} if d.code == "pediatri" else adult_why
        # Pack revision 31 (decision 134): the split dehydration question's second half carries the child
        # red flags' why-line (L1), the allergy question its own reason (M4); test_signoff_r31.
        want |= {"child_dry_mouth"} if d.code == "pediatri" else {"allergies"}
        assert carried == want, d.code


def test_c1_question_carries_why_in_the_session_language(engine: SessionEngine) -> None:
    for lang, want in WHY_ADULT.items():
        log = Log()
        log.add("session_started", department_booked="genel", language=lang)
        log.add("consent_given", scopes=["care"], terms_version="v1")
        log.add("department_set", code="genel")
        log.add("narrative_submitted", text_ref="narr-1", source="typed")
        log.add("facts_extracted", facts=[], yellow_review=[])
        # Pack revision 15 (sign-off item 4): the bleeding screen is asked with a blood thinner (the
        # API's medicine marker) or injury or bleeding context only.
        log.answer("on_blood_thinner", "yes")
        state = engine.replay(log.events)
        for _ in range(60):
            q = state.question
            assert q is not None
            if q["item_id"] == "severe_bleeding":
                assert q["why_tr"] == want
                break
            # Pack revision 15 (sign-off item 7): four history rows carry a why too.
            if q["item_id"] not in REVISION_15_WHY:
                assert q["why_tr"] is None, q["item_id"]
            log.answer(q["item_id"], _safe(q))
            state = engine.replay(log.events)
        else:
            pytest.fail("severe_bleeding never asked")


def test_c1_why_gets_a_verbatim_clip(repo: PackRegistry) -> None:
    assert repo.pack("genel").clips["item:severe_bleeding:why"].text_tr == WHY_ADULT["tr"]
    assert repo.localized("genel", "en").clips["item:severe_bleeding:why"].text == WHY_ADULT["en"]


def test_c1_a_translation_must_carry_the_why() -> None:
    spec = PackSpec.model_validate(yaml.safe_load((REPO_PACKS / "common.yaml").read_text(encoding="utf-8")))
    raw = yaml.safe_load((REPO_PACKS / "i18n" / "en" / "common.yaml").read_text(encoding="utf-8"))
    del raw["items"]["severe_bleeding"]["why"]
    from onvizit_protocols.i18n import PackTranslation

    problems = translation_problems(spec, PackTranslation.model_validate(raw))
    assert any("why missing" in p for p in problems), problems


# --------------------------------------------------------------------------- A4a: onset precision

TWO_MONTHS = [{"item_id": "onset_unit", "value": "ay"}, {"item_id": "onset_amount", "value": 2}]


def story(facts: list[dict[str, Any]], dept: str = "genel") -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="narr-1", source="typed", max_turns=4, time_cap_s=180)
    log.add("facts_extracted", facts=facts, yellow_review=[])
    return log


def onset_fact(fid: str = "o1", value: str = "months", related: Any = None) -> dict[str, Any]:
    fact: dict[str, Any] = {
        "fact_id": fid,
        "item_id": "onset",
        "value": value,
        "spans": [{"start": 0, "end": 6}],
    }
    if related is not None:
        fact["related"] = related
    return fact


def test_a4a_pending_onset_shows_the_stated_duration(engine: SessionEngine) -> None:
    state = engine.replay(story([onset_fact(related=TWO_MONTHS)]).events)
    pending = {p["item_id"]: p for p in state.pending_confirmations}
    assert pending["onset"]["value"] == "months"
    assert pending["onset"]["value_tr"] == "Birkaç ay önce ya da daha da önce (2 ay önce)"
    assert pending["onset"]["related"] == TWO_MONTHS
    assert not {"onset_unit", "onset_amount"} & set(state.answers)  # P2: nothing before the check


def test_a4a_confirm_records_unit_and_amount_with_the_story_evidence(engine: SessionEngine) -> None:
    log = story([onset_fact(related=TWO_MONTHS)])
    log.add("fact_decided", fact_id="o1", decision="confirm")
    state = engine.replay(log.events)
    assert engine.replay(log.events) == state  # P15
    evidence = state.answers["onset"]["evidence"]
    assert state.answers["onset_unit"] == {"value": "ay", "source": "narrative", "evidence": evidence}
    assert state.answers["onset_amount"] == {"value": 2, "source": "narrative", "evidence": evidence}
    values = {
        i["item_id"]: i["value_tr"] for s in engine.patient_summary(state)["sections"] for i in s["items"]
    }
    assert values["onset"] == "2 ay önce"


def test_a4a_reject_records_nothing(engine: SessionEngine) -> None:
    log = story([onset_fact(related=TWO_MONTHS)])
    log.add("fact_decided", fact_id="o1", decision="reject")
    state = engine.replay(log.events)
    assert not {"onset", "onset_unit", "onset_amount"} & set(state.answers)


def test_a4a_edit_records_only_the_edits_own_words(engine: SessionEngine) -> None:
    log = story([onset_fact(related=TWO_MONTHS)])
    log.add("fact_decided", fact_id="o1", decision="edit", value="weeks")
    state = engine.replay(log.events)
    assert state.answers["onset"]["value"] == "weeks"
    assert not {"onset_unit", "onset_amount"} & set(state.answers)
    log = story([onset_fact(related=TWO_MONTHS)])
    three_weeks = [{"item_id": "onset_unit", "value": "hafta"}, {"item_id": "onset_amount", "value": 3}]
    log.add("fact_decided", fact_id="o1", decision="edit", value="weeks", related=three_weeks)
    state = engine.replay(log.events)
    assert state.answers["onset_amount"]["value"] == 3


def test_a4a_a_different_start_in_another_turn_drops_the_duration(engine: SessionEngine) -> None:
    log = story([onset_fact(related=TWO_MONTHS)])
    log.add("narrative_submitted", text_ref="narr-2", source="typed")
    log.add("facts_extracted", facts=[onset_fact("o2", value="few_days")], yellow_review=[])
    state = engine.replay(log.events)
    pending = {p["item_id"]: p for p in state.pending_confirmations}
    assert pending["onset"]["related"] == []
    # Sim review r8 F9: the told display keeps the amount the first clause said (with the conflict
    # flag); A4a's rule is about recording, and nothing of it is recorded on confirm.
    assert pending["onset"]["conflict"] is True and "(2 ay önce)" in pending["onset"]["value_tr"]
    log.add("fact_decided", fact_id="o1", decision="confirm")
    state = engine.replay(log.events)
    assert not {"onset_unit", "onset_amount"} & set(state.answers)


def test_a4a_the_same_start_again_keeps_the_duration(engine: SessionEngine) -> None:
    log = story([onset_fact(related=TWO_MONTHS)])
    log.add("narrative_submitted", text_ref="narr-2", source="typed")
    log.add("facts_extracted", facts=[onset_fact("o2", value="months")], yellow_review=[])
    log.add("fact_decided", fact_id="o1", decision="confirm")
    state = engine.replay(log.events)
    assert state.answers["onset_amount"]["value"] == 2


@pytest.mark.parametrize(
    "related",
    [
        [{"item_id": "pain_present", "value": "yes"}],  # not derived from onset
        [{"item_id": "onset_amount", "value": 500}],  # out of range
        [{"item_id": "onset_unit", "value": "decade"}],  # not an option
        [{"item_id": "onset_amount", "value": "unknown"}],
    ],
)
def test_a4a_invalid_related_values_are_dropped(engine: SessionEngine, related: list[Any]) -> None:
    log = story([onset_fact(related=related)])
    state = engine.replay(log.events)
    assert state.pending_confirmations[0]["related"] == []
    assert "related_dropped" in [r["reason"] for r in state.rejected_events]
    log.add("fact_decided", fact_id="o1", decision="confirm")
    state = engine.replay(log.events)
    assert set(state.answers) >= {"onset"}
    assert not {"onset_unit", "onset_amount", "pain_present"} & set(state.answers)


def test_a4a_related_only_rides_on_a_source_item_fact(engine: SessionEngine) -> None:
    fact = {"fact_id": "p1", "item_id": "pain_present", "value": "yes", "spans": [], "related": TWO_MONTHS}
    log = story([fact])
    log.add("fact_decided", fact_id="p1", decision="confirm")
    state = engine.replay(log.events)
    assert not {"onset_unit", "onset_amount"} & set(state.answers)


def test_a4a_old_logs_without_related_replay_unchanged(engine: SessionEngine) -> None:
    log = story([onset_fact()])
    log.add("fact_decided", fact_id="o1", decision="confirm")
    state = engine.replay(log.events)
    assert state.answers["onset"]["value"] == "months"
    assert not {"onset_unit", "onset_amount"} & set(state.answers)
    assert state.rejected_events == []


def test_a4a_works_for_the_child_onset(engine: SessionEngine) -> None:
    log = story(
        [
            onset_fact(
                value="few_days",
                related=[{"item_id": "onset_unit", "value": "gun"}, {"item_id": "onset_amount", "value": 3}],
            )
        ],
        dept="pediatri",
    )
    log.add("fact_decided", fact_id="o1", decision="confirm")
    state = engine.replay(log.events)
    assert state.answers["onset_amount"]["value"] == 3


def test_a4a_readme_rule_is_amended() -> None:
    readme = (REPO_PACKS / "README.md").read_text(encoding="utf-8")
    assert "Narrative and reply facts never fill it" not in readme
    assert "Reply facts never fill it. A narrative fact fills it only together with its source" in readme


def _safe(q: dict[str, Any]) -> Any:
    if q["kind"] == "yes_no":
        return "no"
    if q["kind"] in {"single_choice", "multi_choice"}:
        code = q["options"][0]["code"]
        return [code] if q["kind"] == "multi_choice" else code
    if q["kind"] in {"number", "scale"}:
        return q["min"] if q["min"] is not None else 1
    return "yok"


def test_a7_the_now_label_still_names_pain_and_never_the_time_word(repo: PackRegistry) -> None:
    """The label "Şu anda ağrı" names the item by "ağrı" as "Ağrı" did; the time words of a label
    ("şu anda", "right now", "сейчас", "الآن") never name an item on their own."""
    from onvizit_protocols.answer_support import item_terms
    from onvizit_protocols.item_mentions import term_score, tokens

    locs = [repo.localized("genel", lang) for lang in ("tr", "en", "ar", "ru")]
    terms = item_terms(repo.pack("genel"), "pain_present", locs)
    assert term_score(terms, tokens("merdivende agriyo")) > 0
    for text in ("şu anda iyiyim", "right now fine", "сейчас хорошо", "الآن بخير"):
        assert term_score(terms, tokens(text)) == 0, text
