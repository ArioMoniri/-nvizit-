"""Correction / premise denial (live booth, 2026-12-12): a question that presupposes a symptom ("Bel
ağrınızla birlikte …") answered with "basim agriyo dedim belim degil" is the patient correcting the
booth, never a "no" to the question and never "Sizi tam anlayamadım". The reader returns the
``premise_denied`` intent with the denied body part and the restated words; a real answer ("evet belim
ağrıyor ve idrarımı tutamıyorum", "yok dedim ya") is read as before.

Read against the real pack items as the booth reads them (the department decision table's alert cues
included)."""

from __future__ import annotations

from pathlib import Path

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import ItemTerms, item_terms
from onvizit_protocols.decision_model import load_tables, table_terms
from onvizit_protocols.understand import (
    PREMISE_DENIED,
    Premise,
    premise_label,
    presupposition,
    understand,
)

CONTENT = Path(__file__).resolve().parents[3] / "content"
REG = PackRegistry.load(CONTENT / "packs")
TABLES = load_tables(CONTENT / "decision")


def term(dept: str, item_id: str) -> ItemTerms:
    locs = [REG.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    t = item_terms(REG.pack(dept), item_id, locs)
    return table_terms(TABLES[dept], t) if t.red_flag and dept in TABLES else t


BLADDER = term("beyin_cerrahisi", "bladder_bowel_change")
BLADDER_ORTHO = term("ortopedi", "bladder_bowel_change")
BACK_FEVER = term("ortopedi", "fever")
COLD_SWEAT = term("kardiyoloji", "cp_cold_sweat")
CP_TRIGGER = term("kardiyoloji", "cp_trigger")
HOT_JOINT = term("ortopedi", "hot_swollen_joint")
NIGHT_PAIN = term("ortopedi", "night_pain")
HEADACHE_FREQ = term("noroloji", "headache_frequency")
BACK_PAIN = {"pain_present": "yes", "pain_sites": ["bel"]}


@pytest.mark.parametrize(
    ("question", "part"),
    [
        ("Bel ağrınızla birlikte idrarınızı ya da dışkınızı tutmakta yeni bir sorun başladı mı?", "bel"),
        ("Göğüs ağrınızla birlikte soğuk soğuk terlediğiniz oldu mu?", "gogus"),
        ("Peki, göğüs ağrınız daha çok ne zaman geliyor?", "gogus"),
        ("Baş ağrınız ne kadar sık oluyor?", "bas"),
        ("Bu baş ağrısı birden başlayan ve şimdiye kadarki en kötü baş ağrınız mı?", "bas"),
        ("Karın ağrınız birden başladı ve çok mu şiddetli?", "karin"),
        ("Ağrıyan yer şiş, kızarık ve dokununca sıcak mı?", "agri"),
        ("Ağrınız geceleri sizi uykudan uyandırıyor mu?", "agri"),
        # Not a presupposition: the question asks whether there is pain, or where the complaint is.
        ("Şu anda vücudunuzun herhangi bir yerinde ağrı var mı?", None),
        ("Göğsünüzde ağrı, baskı ya da sıkışma oluyor mu? Şu anda olmasa bile.", None),
        ("Peki, ağrınız ya da şikâyetiniz tam olarak nerede?", None),
        ("Son günlerde bayıldığınız ya da kısa bir süre kendinizden geçtiğiniz oldu mu?", None),
        ("", None),
    ],
)
def test_the_presupposition_is_read_from_the_signed_question(question, part):
    assert presupposition(question) == part


@pytest.mark.parametrize(
    ("part", "label", "matches"),
    [
        ("gogus", "Göğüs ağrısı", True),
        ("bas", "Baş ağrısı", True),
        ("bel", "Bel ağrısı", True),
        ("agri", "Şu anda ağrı", True),
        ("bel", "Bel ağrısıyla idrar veya dışkı tutmada yeni sorun", False),
        ("gogus", "Göğüs ağrısıyla soğuk ter", False),
        ("bas", "Göğüs ağrısı", False),
        ("agri", "Ağrının yeri", False),
    ],
)
def test_the_premise_item_is_the_one_whose_label_names_the_symptom(part, label, matches):
    assert premise_label(part, label) is matches


def premise(item: ItemTerms, text: str) -> Premise | None:
    got = understand(item, text)
    if got.intent != PREMISE_DENIED:
        return None
    assert not got.candidates and got.abstain is None
    return got.premise


def test_the_live_screenshot_is_a_premise_denial_with_the_restated_complaint():
    assert premise(BLADDER, "basim agriyo dedim belim degil") == Premise("bel", "basim agriyo")


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (BLADDER, "belim ağrımıyor ki", Premise("bel", "")),
        (BLADDER, "belim değil", Premise("bel", "")),
        (BLADDER, "bel ağrım yok, başım ağrıyor", Premise("bel", "basim agriyor")),
        (BLADDER, "benim belimde ağrı yok ki", Premise("bel", "")),
        (BLADDER_ORTHO, "Belim ağrımıyor, dizim ağrıyor", Premise("bel", "dizim agriyor")),
        (BACK_FEVER, "bel ağrım yok", Premise("bel", "")),
        (COLD_SWEAT, "göğsüm değil midem ağrıyor", Premise("gogus", "midem agriyor")),
        (CP_TRIGGER, "gogsum agrimiyo ki", Premise("gogus", "")),
        (HOT_JOINT, "ağrım yok ki", Premise("agri", "")),
        (NIGHT_PAIN, "hiç ağrım yok", Premise("agri", "")),
        # A restatement alone: the complaint said before, the presupposed part never affirmed.
        (BLADDER, "başım ağrıyor dedim", Premise(None, "basim agriyor")),
        (BLADDER, "dedim ya başım çatlıyor", Premise(None, "basim catliyor")),
        (HEADACHE_FREQ, "basim degil belim agriyo", Premise("bas", "belim agriyo")),
    ],
)
def test_premise_denials_and_restatements(item, text, expected):
    assert premise(item, text) == expected


@pytest.mark.parametrize(
    ("item", "text", "values"),
    [
        # A real yes: the presupposed part affirmed, the question's own content said.
        (BLADDER, "evet belim ağrıyor ve idrarımı tutamıyorum", ["yes"]),
        # "dedim ya" with a plain yes/no: the content is read, never a correction.
        (COLD_SWEAT, "yok dedim ya", ["no"]),
        (BACK_FEVER, "evet dedim ya", ["yes"]),
        (BLADDER, "hayır dedim ya", ["no"]),
    ],
)
def test_real_answers_are_read_as_before(item, text, values):
    got = understand(item, text)
    assert got.intent is None and got.premise is None
    assert [c.value for c in got.candidates] == values


@pytest.mark.parametrize(
    ("item", "text"),
    [
        # The question's own content beside the denial: never passed over (red flag, P6).
        (BLADDER, "belim ağrımıyor ama idrarımı tutamıyorum"),
        (BLADDER, "belim değil ama tuvaletimi tutamıyorum"),
        # A yes word with the denial is no clear correction.
        (BLADDER, "evet belim değil"),
        # Someone else's back.
        (BLADDER, "annemin beli ağrıyor benim değil"),
        # The restated part is the presupposed one.
        (BLADDER, "belim ağrıyor dedim"),
        # No presupposition in the question: an ordinary reply.
        (term("kardiyoloji", "chest_pain_present"), "göğsüm değil midem ağrıyor"),
    ],
)
def test_no_premise_denial_when_the_reply_answers_or_affirms(item, text):
    assert understand(item, text).intent != PREMISE_DENIED


# --------------------------------------------------------------------------- engine: not applicable


from eventlog import Log  # noqa: E402

from onvizit_protocols import SessionEngine  # noqa: E402
from onvizit_protocols.engine import premise_skip_allowed  # noqa: E402

ENGINE = SessionEngine(REG)


def _default(dept: str, item_id: str, given: dict) -> object:
    if item_id in given:
        return given[item_id]
    item = REG.pack(dept).items[item_id]
    if item.kind == "yes_no":
        return "no"
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[-1].code]
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    return "metin"


def asked_until(dept: str, target: str, given: dict, limit: int = 80) -> tuple[Log, object]:
    log = Log().start(dept)
    state = ENGINE.replay(log.events)
    for _ in range(limit):
        assert state.screen == "question" and state.question is not None
        item = state.question["item_id"]
        if item == target:
            log.add("question_presented", item_id=item, chosen_by="static")
            return log, state
        log.answer(item, _default(dept, item, given))
        state = ENGINE.replay(log.events)
    raise AssertionError(f"{target} never asked")


def test_a_premise_denial_passes_an_ordinary_item_over_as_not_applicable_never_a_no():
    # "Bel ağrınızla birlikte ateşiniz var mı?" (ortopedi, T1, no skip allowed otherwise).
    log, _ = asked_until("ortopedi", "fever", {"pain_location": "back"})
    log.add("answer_recorded", item_id="fever", value=None, skipped=True, not_applicable=True)
    state = ENGINE.replay(log.events)
    assert "fever" in state.skipped and "fever" not in state.answers
    assert not state.rejected_events
    assert state.question is None or state.question["item_id"] != "fever"
    # Replay is stable (P15).
    assert ENGINE.replay(log.events) == state


def test_a_plain_skip_of_the_same_item_is_still_refused():
    log, _ = asked_until("ortopedi", "fever", {"pain_location": "back"})
    log.add("answer_recorded", item_id="fever", value=None, skipped=True)
    state = ENGINE.replay(log.events)
    assert "fever" not in state.skipped
    assert [r["reason"] for r in state.rejected_events] == ["skip_not_allowed"]


@pytest.mark.parametrize(
    ("dept", "item", "given", "premise_item"),
    [
        # The live screenshot: the red flag, once opened (pack revision 11: by a back or leg pain), is
        # never passed over (P6).
        ("beyin_cerrahisi", "bladder_bowel_change", BACK_PAIN, None),
        ("beyin_cerrahisi", "bladder_bowel_change", BACK_PAIN, "pain_present"),
        # Opened by the pain location, not by a denied yes/no premise.
        ("ortopedi", "bladder_bowel_change", {"pain_location": "back"}, None),
        # The patient confirmed chest pain: the red flag it opened is asked.
        ("kardiyoloji", "cp_cold_sweat", {"chest_pain_present": "yes"}, "chest_pain_present"),
    ],
)
def test_a_red_flag_is_never_passed_over_unless_its_opening_premise_is_denied(
    dept, item, given, premise_item
):
    log, _ = asked_until(dept, item, given)
    log.add(
        "answer_recorded",
        item_id=item,
        value=None,
        skipped=True,
        not_applicable=True,
        premise_item=premise_item,
    )
    state = ENGINE.replay(log.events)
    assert item not in state.skipped
    assert [r["reason"] for r in state.rejected_events] == ["skip_not_allowed"]
    assert state.question is not None and state.question["item_id"] == item


def test_the_red_flag_rule_reads_the_opening_trigger_and_the_denied_premise():
    pack = REG.pack("kardiyoloji")
    # The chest-pain red flags are opened by chest_pain_present: passed over only with that denied.
    assert premise_skip_allowed(pack, "cp_cold_sweat", "chest_pain_present", {}, {"chest_pain_present": "no"})
    assert premise_skip_allowed(pack, "cp_cold_sweat", "chest_pain_present", {"chest_pain_present": "no"}, {})
    assert not premise_skip_allowed(pack, "cp_cold_sweat", "chest_pain_present", {}, {})
    assert not premise_skip_allowed(
        pack,
        "cp_cold_sweat",
        "chest_pain_present",
        {"chest_pain_present": "yes"},
        {"chest_pain_present": "no"},
    )
    assert not premise_skip_allowed(pack, "cp_cold_sweat", None, {}, {})
    # A syncope red flag is opened by nothing: never.
    assert not premise_skip_allowed(pack, "syncope", "chest_pain_present", {}, {"chest_pain_present": "no"})
    # cp_breathless is no red flag but a RED rule reads it: the same rule.
    assert not premise_skip_allowed(pack, "cp_breathless", None, {}, {})
    # Decision 218: cp_trigger is a RED-rule input now (new exertional chest pain), so like the red flags
    # it is passed over only with the chest pain denied; an ordinary item is passed over always.
    assert not premise_skip_allowed(pack, "cp_trigger", None, {}, {})
    assert premise_skip_allowed(pack, "cp_trigger", "chest_pain_present", {}, {"chest_pain_present": "no"})
    assert premise_skip_allowed(pack, "cp_relief_rest", None, {}, {})
    assert not premise_skip_allowed(
        pack, "cp_trigger", "chest_pain_present", {"chest_pain_present": "yes"}, {}
    )


def test_a_confirmed_premise_puts_the_passed_over_item_back():
    log, _ = asked_until("ortopedi", "fever", {"pain_location": "back"})
    log.add(
        "answer_recorded",
        item_id="fever",
        value=None,
        skipped=True,
        not_applicable=True,
        premise_item="pain_present",
    )
    assert "fever" in ENGINE.replay(log.events).skipped
    log.answer("pain_present", "yes")
    state = ENGINE.replay(log.events)
    assert "fever" not in state.skipped


# --------------------------------------------------------------------------- the reply's phrases


from onvizit_protocols.phrases import LANGUAGES, load_phrases  # noqa: E402

CORRECTION_PHRASES = ("correction_ack", "correction_noted", "correction_skip", "correction_still_ask")


@pytest.mark.parametrize("lang", LANGUAGES)
def test_the_correction_reply_is_fixed_text_signed_in_every_language(lang):
    found = {p.id: p for p in load_phrases(CONTENT / "phrases", lang).phrases}
    for key in CORRECTION_PHRASES:
        # Signed off 2026-12-12 (content/phrases/SIGNOFF.md); in Turkish the clip phrases keep the clip
        # gate's review marker until rendered (read for every language), like the other signed UI phrases.
        assert found[key].pending_review is (key != "correction_noted"), key
        assert found[key].template is (key == "correction_noted"), key
    assert "{said}" in found["correction_noted"].text
    tr = {p.id: p.text for p in load_phrases(CONTENT / "phrases", "tr").phrases}
    assert tr["correction_ack"] == "Haklısınız, kusura bakmayın."
    assert tr["correction_noted"] == "{said} olarak not aldım."
