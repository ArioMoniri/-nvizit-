"""Medicine clarification (medicine_clarify): options for a name the lexicon is not sure of, the "what is
it for?" check of a pick, narrowing questions, the cap, the unconfirmed result for staff, and the
staff-only allergy and condition checks. Deterministic (P15), never a confirmed medicine unless picked
and consistent (P2)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
import yaml

from onvizit_protocols import medicine_clarify as mc
from onvizit_protocols.medicines import LexiconError, default_lexicon_dir, load_lexicons, parse_medicines

LEX = load_lexicons()
CHECKS = mc.load_checks(LEX)


def entry(text: str) -> dict[str, Any]:
    found = [e.as_dict() for e in parse_medicines(text, LEX)]
    if found:
        return found[0]
    described = mc.described_entry(text)
    assert described is not None, text
    return described


def step(e: dict[str, Any], history: list[dict[str, Any]], mode: str = "dig") -> mc.Step:
    return mc.next_step(e, history, LEX, CHECKS, mode)


def names(s: mc.Step) -> list[str]:
    return [o.name for o in s.options]


def ingredients(s: mc.Step) -> list[str]:
    return [o.ingredient for o in s.options]


def pick(s: mc.Step, ingredient: str) -> dict[str, Any]:
    return {"step": "options", "offered": ingredients(s), "answer": ingredient}


def none(s: mc.Step) -> dict[str, Any]:
    return {"step": "options", "offered": ingredients(s), "answer": "none"}


def q(qid: str, answer: Any) -> dict[str, Any]:
    return {"step": "question", "id": qid, "answer": answer}


# --------------------------------------------------------------------------- the checks file


def test_checks_load_with_fixed_codes_and_lexicon_classes() -> None:
    assert tuple(CHECKS.indications) == mc.INDICATION_CODES
    assert tuple(CHECKS.prescribers) == mc.PRESCRIBER_CODES
    assert CHECKS.indications["blood_pressure"] >= {"antihypertensive"}
    assert {g.id for g in CHECKS.allergy_groups} >= {"penicillin"}


def _write(tmp: Path, change: dict[str, Any]) -> Path:
    data = yaml.safe_load((default_lexicon_dir() / "medicine_checks_tr.yaml").read_text("utf-8"))
    data.update(change)
    (tmp / "medicine_checks_tr.yaml").write_text(yaml.safe_dump(data, allow_unicode=True), "utf-8")
    return tmp


@pytest.mark.parametrize(
    "change",
    [
        {"schema": "x"},
        {"status": "signed", "signoff": None},
        {"status": "draft", "signoff": {"role": "pharmacist", "recorded_by": "x", "at": "2026-12-12"}},
        {"indications": {"blood_pressure": ["antihypertensive"]}},
        {"prescribers": {**{c: [] for c in mc.PRESCRIBER_CODES}, "cardiology": ["no_such_class"]}},
        {"allergy_groups": [{"id": "x", "label_tr": "x", "ingredients": ["no such drug"]}]},
        # a drug allergen is the allergen lexicon's: a code it does not have, or one that is not a drug
        {"allergy_groups": [{"id": "x", "label_tr": "x", "allergens": ["no_such_allergen"]}]},
        {"allergy_groups": [{"id": "x", "label_tr": "x", "allergens": ["tomato"]}]},
        # never the allergen lexicon's ingredient a second time
        {
            "allergy_groups": [
                {"id": "x", "label_tr": "x", "allergens": ["penicillin"], "ingredients": ["penisilin"]}
            ]
        },
        {"condition_checks": [{"id": "x", "classes": ["nsaid"], "conditions": ["nope"], "text_tr": "x"}]},
        {"forms": {"insulin": ["pill"]}},
    ],
)
def test_checks_loader_refuses_a_bad_file(tmp_path: Path, change: dict[str, Any]) -> None:
    with pytest.raises(LexiconError):
        mc.load_checks(LEX, _write(tmp_path, change))


# --------------------------------------------------------------------------- options


@pytest.mark.parametrize(
    ("said", "brand", "ingredient"),
    [
        ("kopersil", "Coversyl", "perindopril"),  # misspelt brand, fuzzy
        ("augmantin", "Augmentin", "amoksisilin + klavulanik asit"),
        ("lusral", "Lustral", "sertralin"),
        ("glif", "Glifor", "metformin"),  # partial
        ("dilatrent", "Dilatrend", "karvedilol"),  # above the take score, still verified
    ],
)
def test_a_misspelt_or_partial_brand_gives_its_option_chip(said: str, brand: str, ingredient: str) -> None:
    e = entry(said)
    assert mc.eligible(e) == "dig"
    first = step(e, [])
    assert first.kind == "options"
    assert (first.options[0].name, first.options[0].ingredient) == (brand, ingredient)
    assert len(first.options) <= mc.MAX_OPTIONS


def test_an_exact_hit_is_only_verified_and_a_long_list_skips_it() -> None:
    e = entry("Beloc")
    assert mc.eligible(e) == "verify"
    assert mc.clarify_modes([e]) == ["verify"]
    assert mc.clarify_modes([e] * 4) == [None] * 4
    # the "what is it for?" check; the name stands, then how often and how much (owner, 2026-12-24)
    assert step(e, [], "verify").question == "indication"
    history = [q("indication", "blood_pressure")]
    assert step(e, history, "verify").question == "times"
    history.append(q("times", "1"))
    assert step(e, history, "verify").question == "dose"
    history.append(q("dose", {"text": "50"}))
    done = step(e, history, "verify")
    assert (done.kind, done.outcome, done.picked) == ("done", "picked", "metoprolol")
    # how often and how much are kept, never checked against the name that stood
    assert (
        step(e, [history[0], q("times", "4"), q("dose", {"text": "1000"})], "verify").picked == "metoprolol"
    )
    # "Bilmiyorum" to the use keeps the exact name (and still asks how often)
    assert step(e, [q("indication", "unknown")], "verify").question == "times"


def test_a_denial_or_a_sentence_is_never_a_described_medicine() -> None:
    assert mc.described_entry("ilaç kullanmıyorum") is None
    assert mc.described_entry("yok") is None
    assert mc.described_entry("bugün sabah erkenden kalktım çok yorgunum") is None
    assert mc.described_entry("beyaz küçük hap kullanıyorum") is not None


# --------------------------------------------------------------------------- verification


def test_a_partial_name_is_confirmed_through_its_use() -> None:
    e = entry("glif")
    first = step(e, [])
    history = [pick(first, "metformin")]
    asked = step(e, history)
    assert (asked.kind, asked.question) == ("question", "indication")
    history.append(q("indication", "diabetes"))
    assert step(e, history).question == "times"
    history += [q("times", "2"), q("dose", {"text": "1000"})]
    done = step(e, history)
    assert (done.outcome, done.picked) == ("picked", "metformin")
    res = mc.result(e, history, LEX, CHECKS, name="Glifor")
    assert (res["outcome"], res["name"], res["ingredient"]) == ("picked", "Glifor", "metformin")
    assert res["details"]["indication"] == "diabetes" and res["conflicts"] == []
    assert res["details"]["times"] == "2" and res["details"]["dose"] == {"text": "1000"}


def test_an_indication_mismatch_rejects_the_pick_and_re_ranks() -> None:
    e = entry("glif")
    first = step(e, [])
    history = [pick(first, "metformin"), q("indication", "blood_pressure")]
    again = step(e, history)
    assert again.kind == "options"
    assert "metformin" not in ingredients(again)
    classes = {o.drug_class for o in again.options}
    assert classes <= CHECKS.indications["blood_pressure"]


def test_tansiyon_ilaci_with_answers_re_ranks_to_antihypertensives() -> None:
    # a class word: the names of that class at once, the use never asked
    e = entry("tansiyon ilacı")
    assert mc.known_answers(e, CHECKS)["indication"] == "blood_pressure"
    first = step(e, [])
    assert first.kind == "options"
    # revision 14: the class word's own class leads, then the classes of its use take turns
    assert [o.drug_class for o in first.options[:2]] == ["antihypertensive", "antihypertensive"]
    assert {o.drug_class for o in first.options} <= CHECKS.indications["blood_pressure"]
    nxt = step(e, [none(first)])
    # no name, only its class: its look next (owner, 2026-12-24)
    assert (nxt.kind, nxt.question) == ("question", "appearance")
    # a described pill: "tansiyon" as the answer narrows to the antihypertensives, offered as options
    e = entry("beyaz küçük hap")
    assert step(e, []).question == "indication"
    history = [q("indication", "blood_pressure")]
    again = step(e, history)
    assert again.kind == "options"
    assert {o.drug_class for o in again.options} <= CHECKS.indications["blood_pressure"]
    # a medicine without a name: its look comes next (owner, 2026-12-24), then how often
    history.append(none(again))
    assert step(e, history).question == "appearance"
    history.append(q("appearance", {"shape": "round", "colour": "white"}))
    assert step(e, history).question == "times"


def test_an_already_known_indication_is_not_asked_again() -> None:
    e = entry("tansiyon ilacı")
    seen = []
    history: list[dict[str, Any]] = []
    for _ in range(mc.MAX_TURNS + 1):
        s = step(e, history)
        if s.kind == "done":
            break
        seen.append(s.question)
        history.append(
            none(s)
            if s.kind == "options"
            else q(str(s.question), "unknown" if s.question != "prescriber" else "family")
        )
    assert "indication" not in seen


def test_a_frequency_said_with_the_name_is_not_asked() -> None:
    e = {
        **entry("beyaz küçük hap"),
        "frequency": {"times": 1, "per": "day", "when": ["morning"], "food": "fasting"},
    }
    assert mc.known_answers(e, CHECKS)["times"] == "1"
    asked = []
    history: list[dict[str, Any]] = [q("indication", "other")]
    for _ in range(mc.MAX_TURNS):
        s = step(e, history)
        if s.kind == "done":
            break
        if s.kind == "options":
            history.append(none(s))
            continue
        asked.append(s.question)
        history.append(
            q(
                str(s.question),
                "family"
                if s.question == "prescriber"
                else {"text": "50"}
                if s.question == "dose"
                else {"shape": "round"}
                if s.question == "appearance"
                else "years",
            )
        )
    assert asked == ["appearance", "dose", "prescriber", "duration"]


def test_bilmiyorum_ends_the_loop_gracefully() -> None:
    e = entry("kopersil")
    first = step(e, [])
    done = step(e, [{"step": "options", "offered": ingredients(first), "answer": "unknown"}])
    assert (done.kind, done.outcome) == ("done", "dont_know")
    # two "Bilmiyorum" in a row to the questions end it too
    e = entry("beyaz küçük hap")
    done = step(e, [q("indication", "unknown"), q("prescriber", "unknown")])
    assert (done.kind, done.outcome) == ("done", "dont_know")
    res = mc.result(e, [q("indication", "unknown"), q("prescriber", "unknown")], LEX, CHECKS)
    assert res["name"] is None and res["ingredient"] is None and res["details"] == {}


def test_the_cap_is_respected() -> None:
    e = entry("beyaz küçük hap")
    history: list[dict[str, Any]] = []
    answers: dict[str, Any] = {
        "indication": "other",
        "appearance": {"shape": "round"},
        "times": "2",
        "dose": {"text": "50"},
        "prescriber": "other",
        "timing": {"when": ["morning"], "food": None},
    }
    for _ in range(20):
        s = step(e, history)
        if s.kind == "done":
            break
        history.append(none(s) if s.kind == "options" else q(str(s.question), answers[str(s.question)]))
    assert len(history) == mc.MAX_TURNS
    assert step(e, history).outcome == "cap"
    # a booth sending more taps than the cap is cut to it
    assert len(mc.clean_history(history + [q("duration", "years")] * 3, LEX)) == mc.MAX_TURNS


# --------------------------------------------------------------------------- the unconfirmed result


def test_an_unconfirmed_entry_keeps_every_detail_for_staff() -> None:
    e = entry("beyaz küçük hap")
    history = [
        q("indication", "blood_pressure"),
    ]
    s = step(e, history)
    history.append(none(s))
    history += [
        q("prescriber", "cardiology"),
        q("times", "1"),
        q("timing", {"when": ["morning"], "food": "fasting"}),
    ]
    res = mc.result(e, history, LEX, CHECKS)
    assert res["outcome"] == "cap" and res["name"] is None
    line = mc.unidentified_line_tr(e["said"], res["details"])
    assert line == (
        "Tanımlanamayan ilaç: “beyaz küçük hap” — tansiyon için, günde 1 kez · sabah · aç karnına, "
        "kardiyoloji yazmış"
    )


def test_an_unresolved_mismatch_keeps_a_staff_note() -> None:
    e = entry("glif")
    first = step(e, [])
    history = [pick(first, "metformin"), q("indication", "blood_pressure")]
    history.append({"step": "options", "offered": ingredients(step(e, history)), "answer": "unknown"})
    res = mc.result(e, history, LEX, CHECKS)
    assert res["outcome"] == "mismatch" and res["name"] is None
    [conflict] = res["conflicts"]
    assert conflict["ingredient"] == "metformin" and conflict["kinds"] == ["indication"]
    assert mc.mismatch_note_tr(conflict, res["details"]) == (
        "Belirtilen kullanım amacı (tansiyon) ile seçilen ilaç (Glifor, metformin) uyuşmuyor — doğrulayınız"
    )


def test_a_form_mismatch_is_not_confirmed() -> None:
    e = entry("Lantus")
    history = [q("indication", "diabetes"), q("times", "1"), q("dose", {"text": "100"})]
    assert step(e, history, "verify").outcome == "picked"
    assert mc.mismatches("insülin glarjin", "insulin", {"appearance": {"shape": "round"}}, CHECKS) == ["form"]
    assert mc.mismatches("atorvastatin", "statin", {"times": "3"}, CHECKS) == ["times"]
    assert mc.mismatches("metformin", "antidiabetic", {"prescriber": "psychiatry"}, CHECKS) == ["prescriber"]
    assert (
        mc.mismatches("metformin", "antidiabetic", {"indication": "other", "prescriber": "family"}, CHECKS)
        == []
    )


def test_a_forged_pick_is_dropped() -> None:
    e = entry("glif")
    forged = [
        {"step": "options", "offered": ["metformin"], "answer": "varfarin"},
        q("indication", "nonsense"),
    ]
    assert mc.clean_history(forged, LEX) == []
    res = mc.result(e, forged, LEX, CHECKS, name="Coumadin")
    assert res["name"] is None


# --------------------------------------------------------------------------- deterministic replay, P15


def test_replay_is_deterministic() -> None:
    e = entry("tansiyon ilacı")
    history = [none(step(e, [])), q("prescriber", "cardiology")]
    runs = {repr(step(e, history).as_dict()) for _ in range(5)}
    assert len(runs) == 1
    assert mc.result(e, history, LEX, CHECKS) == mc.result(e, list(history), LEX, CHECKS)


# --------------------------------------------------------------------------- staff-only checks


def test_allergy_groups_reuse_the_allergen_lexicon() -> None:
    """The penicillin group's drug allergens are the allergen lexicon's (``medicine:`` of its
    ``penicillin`` and ``amoxicillin``), not a list of their own."""
    group = next(g for g in CHECKS.allergy_groups if g.id == "penicillin")
    assert group.allergens == {"penicillin", "amoxicillin"}
    medicine_of = {a.code: a.medicine for a in LEX.allergens.allergens}
    assert {medicine_of["penicillin"], medicine_of["amoxicillin"]} <= group.ingredients
    assert group.ingredients >= {"penisilin", "amoksisilin", "ampisilin", "amoksisilin + klavulanik asit"}
    # a told allergy given by its allergen code is in the group too
    lines = mc.staff_checks(
        [mc.Named("amoksisilin + klavulanik asit", "Augmentin", False)],
        [mc.Named("penicillin", "Penisilin", True)],
        [],
        LEX,
        CHECKS,
    )
    assert lines == [
        "Doktor dikkatine: penisilin grubu alerjisi bildirildi (Penisilin); "
        "kullandığı ilaç aynı grupta: Augmentin (doğrulanmadı)"
    ]


def test_penicillin_allergy_and_amoxicillin_give_a_staff_flag() -> None:
    lines = mc.staff_checks(
        [mc.Named("amoksisilin", "Largopen", True)],
        [mc.Named("penisilin", "penisilin", True)],
        [],
        LEX,
        CHECKS,
    )
    assert lines == [
        "Doktor dikkatine: penisilin grubu alerjisi bildirildi (penisilin); "
        "kullandığı ilaç aynı grupta: Largopen"
    ]


def test_an_nsaid_with_a_told_ulcer_is_flagged_unconfirmed() -> None:
    lines = mc.staff_checks(
        [mc.Named("flurbiprofen", "Majezik", True)], [], [mc.Named("gastritis", "ülser", False)], LEX, CHECKS
    )
    assert lines == [
        "Doktor dikkatine: NSAİİ grubu ilaç ve mide (gastrit, ülser, reflü) öyküsü: "
        "Majezik / Gastrit (doğrulanmadı)"
    ]
    assert (
        mc.staff_checks(
            [mc.Named("metformin", "Glifor", True)], [], [mc.Named("gastritis", "x", True)], LEX, CHECKS
        )
        == []
    )


def test_a_later_pick_is_checked_again_after_one_stood() -> None:
    """Verifier note: a name that stood does not wave a later, different pick through."""
    e = entry("belok")
    first = step(e, [])
    history = [pick(first, "metoprolol"), q("indication", "blood_pressure")]
    assert step(e, history).question == "times"
    history.append({"step": "options", "offered": ["metformin"], "answer": "metformin"})
    history += [q("times", "1"), q("dose", {"text": "5"})]
    res = mc.result(e, history, LEX, CHECKS)
    assert res["ingredient"] != "metformin", res


def test_known_how_often_and_how_much_are_not_asked_after_the_name() -> None:
    e = {**entry("Beloc"), "frequency": {"times": 1, "per": "day"}, "dose": 50}
    done = step(e, [q("indication", "blood_pressure")], "verify")
    assert (done.kind, done.outcome, done.picked) == ("done", "picked", "metoprolol")
