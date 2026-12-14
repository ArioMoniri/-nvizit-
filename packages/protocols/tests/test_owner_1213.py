"""Owner report 2026-12 (round 13): three booth defects, rules only.

* Wrong topic lead-in: told diabetes and high blood pressure no longer lead into the dermatology
  atopy question ("Diyabet (şeker hastalığı) hakkında birkaç şey daha soracağım." then eczema/asthma):
  the section fallback of the lead-in applies to a topical section only (``pain``).
* Out-of-range numbers ("age 567: ask again"): never offered by a reader, never told, never recorded.
* The end-check read-back is a brief history of today's visit, never the raw story or a name.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
from eventlog import Log
from test_r9_reader import REG, term

from onvizit_protocols import SessionEngine
from onvizit_protocols.answer_support import interpret_answer
from onvizit_protocols.engine import _predicate_items
from onvizit_protocols.understand import understand

ENGINE = SessionEngine(REG)


def _safe(item: Any) -> Any:
    if item.kind == "yes_no":
        return "no"
    if item.kind in ("number", "scale"):
        return item.min if item.min is not None else 1
    if item.kind == "single_choice":
        return item.options[0].code
    if item.kind == "multi_choice":
        return [item.options[0].code]
    return "x"


def _told(dept: str, facts: dict[str, Any]) -> Log:
    log = Log()
    log.add("session_started", department_booked=dept, language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code=dept)
    log.add("narrative_submitted", text_ref="t1", source="typed", max_turns=1, time_cap_s=180)
    log.add(
        "facts_extracted",
        facts=[
            {"fact_id": f"f{n}", "item_id": i, "value": v, "spans": [{"start": 0, "end": 4}]}
            for n, (i, v) in enumerate(facts.items())
        ],
    )
    return log


def _questions(dept: str, facts: dict[str, Any], limit: int = 80) -> list[dict[str, Any]]:
    log = _told(dept, facts)
    pack = REG.pack(dept)
    seen: list[dict[str, Any]] = []
    for _ in range(limit):
        state = ENGINE.replay(log.events)
        if state.screen != "question" or state.question is None:
            break
        q = state.question
        seen.append(q)
        log.answer(q["item_id"], _safe(pack.items[q["item_id"]]))
    return seen


def test_owner_lead_in_told_diabetes_never_leads_into_the_atopy_question() -> None:
    seen = _questions("dermatoloji", {"diabetes": "yes", "hypertension": "yes"})
    atopy = [q for q in seen if q["item_id"] == "atopy_history"]
    assert atopy, [q["item_id"] for q in seen]
    assert atopy[0]["context"] is None


def test_owner_lead_in_names_a_topic_only_for_a_real_follow_up() -> None:
    """Every lead-in names a fact of the same module, a fact that opened the item, or a told pain
    beside a pain question; never a generic history neighbour."""
    for dept in ("dermatoloji", "dahiliye", "noroloji"):
        pack = REG.pack(dept)
        told = {"diabetes": "yes", "hypertension": "yes", "chronic_illness": "yes", "chief_complaint": "x"}
        for q in _questions(dept, told):
            ctx = q["context"]
            if ctx is None:
                continue
            item, about = pack.items[q["item_id"]], pack.items[ctx["about_item"]]
            openers = {
                i
                for t in pack.triggers
                if item.module in t.activate_modules or q["item_id"] in t.activate_items
                for i in _predicate_items(t.when)
            }
            assert (
                (item.module is not None and item.module == about.module)
                or ctx["about_item"] in openers
                or item.section == about.section == "pain"
                or (
                    ctx["about_item"] == "chief_complaint"
                    and q["item_id"] in {"onset", "severity", "severity_peak"}
                )
            ), (dept, q["item_id"], ctx)


# --------------------------------------------------------------------------- out-of-range numbers
#
# Owner report 2026-12 ("if they wrote sth wrong like age 567 ask again"): a number outside the item's
# own signed min / max is never offered, never told, never recorded.

AGE = term("dermatoloji", "age_years")


@pytest.mark.parametrize("text", ["567", "yaşım 567", "567 yaşındayım", "150", "yaşım 150 galiba"])
def test_owner_range_no_reader_offers_an_age_out_of_range(text: str) -> None:
    assert [c.value for c in interpret_answer(AGE, text)] == []
    assert [c.value for c in understand(AGE, text).candidates] == []


def test_owner_range_the_keyword_reader_keeps_to_the_item_bounds() -> None:
    """The keyword reader capped numbers at 200 only: 150 years or 45 pregnancies were offered."""
    assert [c.value for c in interpret_answer(term("kadin_dogum", "gravida"), "45 kere")] == []


def test_owner_range_an_age_in_range_is_still_read() -> None:
    assert 56 in [c.value for c in interpret_answer(AGE, "56")]


def test_owner_range_the_engine_refuses_an_out_of_range_answer() -> None:
    log = _told("dermatoloji", {})
    state = ENGINE.replay(log.events)
    assert not ENGINE.validate_answer(state, "age_years", 567)
    assert ENGINE.validate_answer(state, "age_years", 56)
    log.answer("age_years", 567)
    assert "age_years" not in ENGINE.replay(log.events).answers


def test_owner_range_a_told_age_out_of_range_is_never_told() -> None:
    state = ENGINE.replay(_told("dermatoloji", {"age_years": 567, "diabetes": "yes"}).events)
    told = {f["item_id"] for f in state.pending_confirmations}
    assert "age_years" not in told and "diabetes" in told


# --------------------------------------------------------------------------- the brief read-back
#
# Owner report 2026-12 ("the text should be a brief history of the patient for that day, not a random
# text, and should not be so long, so the user doesn't churn"). The P5 story of sim round 13: the chief
# complaint was the raw story with the grandson's name, the onset read four times.

P5_STORY = (
    "merhaba kızım, torunum Emre getirdi beni, çok iyi çocuktur üniversitede okuyor. 3 hafta oldu "
    "yemekten sonra şu kaburganın altı yanıyor, ateş gibi. şişkinlik de var karnımda balon gibi"
)


def _a(value: Any) -> dict[str, Any]:
    return {"value": value, "evidence": [{"kind": "answer", "ref": "event:1"}]}


P5 = {
    "chief_complaint": _a(P5_STORY),
    "onset": _a("weeks"),
    "onset_amount": _a(3),
    "onset_unit": _a("hafta"),
    "onset_weeks_count": _a(3),
    "severity": _a(6),
    "pain_present": _a("yes"),
    "pain_sites": _a(["karin"]),
    "pain_qualities": _a(["yanici"]),
    "abdominal_pain": _a("yes"),
    "abd_after_fatty_meal": _a("yes"),
    "abd_distension": _a("yes"),
    "abd_vomiting": _a("no"),
    "abd_jaundice": _a("no"),
    "severe_bleeding": _a("no"),
    "age_years": _a(74),
    "sex": _a("kadin"),
    "chronic_illness": _a("yes"),
    "chronic_illness_list": _a("Diyabet"),
    "diabetes": _a("yes"),
    "current_medicines": _a("yes"),
    "medicine_list": _a("Aspirin, Arveles, Glucophage, Lansor"),
    "allergies": _a("yes"),
    "allergy_list": _a("penisilin"),
    "smoking": _a("never"),
}


def _p5(lang: str = "tr") -> dict[str, Any]:
    from onvizit_protocols.summary import build_patient_summary

    localized = REG.localized("gastroenteroloji", lang) if lang != "tr" else None
    return build_patient_summary(REG.pack("gastroenteroloji"), list(P5), P5, [], set(), "GREEN", localized)


def test_owner_brief_never_reads_the_raw_story_or_a_name() -> None:
    text = _p5()["readback_text_tr"]
    folded = text.casefold()
    assert "emre" not in folded and "torun" not in folded and "üniversite" not in folded
    assert "kendi sözlerinizle" not in text  # the complaint sentence of the raw story


def test_owner_brief_says_the_onset_once() -> None:
    text = _p5()["readback_text_tr"]
    assert text.count("3 hafta önce") == 1 and text.count("hafta") == 1
    assert "Başlayalı" not in text


@pytest.mark.parametrize("lang", ["tr", "en", "ar", "ru"])
def test_owner_brief_is_short(lang: str) -> None:
    text = _p5(lang)["readback_text_tr"]
    assert text
    sentences = re.split(r"(?<=\.)\s+(?=[A-ZÇĞİÖŞÜА-ЯЁ\u0600-\u06FF])", text)
    assert len(sentences) <= 5, text
    assert len(text.split()) <= 60, (len(text.split()), text)


def test_owner_brief_is_today_s_history_from_signed_sentences() -> None:
    assert _p5()["readback_text_tr"] == (
        "Karın ağrısı olduğunu belirttiniz. "
        "Şikâyetiniz 3 hafta önce başladı. "
        "Ayrıca yağlı ya da ağır yemekten sonra gelen ağrı ve karında belirgin şişlik olduğunu belirttiniz. "
        "Düzenli olarak şu ilaçları kullanıyorsunuz: Aspirin, Arveles, Glucophage, Lansor. "
        "Şunlara alerjiniz olduğunu söylediniz: penisilin."
    )


@pytest.mark.parametrize(
    ("dept", "answers", "opening"),
    [
        (
            "kardiyoloji",
            {"chest_pain_present": "yes", "palpitations": "no"},
            "Göğüs ağrısı olduğunu belirttiniz.",
        ),
        (
            "kardiyoloji",
            {"chest_pain_present": "no", "palpitations": "yes"},
            "Çarpıntı olduğunu belirttiniz.",
        ),
        ("dermatoloji", {"skin_sites": ["sag_el"]}, "Deri sorununun yeri: sağ el."),
    ],
)
def test_owner_brief_names_today_s_complaint_first(dept: str, answers: dict[str, Any], opening: str) -> None:
    """Coordinator follow-up 2026-12: "Şikâyetiniz bugün başladı. Ayrıca çarpıntı …" never said what the
    complaint was; the brief opens with the complaint's own signed label, then the onset."""
    from onvizit_protocols.summary import build_patient_summary

    stored = {k: _a(v) for k, v in {"chief_complaint": "torunum Emre", "onset": "today", **answers}.items()}
    text = build_patient_summary(REG.pack(dept), list(stored), stored, [], set(), "GREEN")["readback_text_tr"]
    assert text.startswith(opening), text
    assert "Şikâyetiniz bugün başladı." in text and "Emre" not in text


def test_owner_brief_keeps_every_fact_in_the_rows_to_check() -> None:
    """Only the narrative is brief: every answer is still a summary row the patient checks and edits."""
    rows = {i["item_id"]: i for s in _p5()["sections"] for i in s["items"]}
    assert set(P5) <= set(rows)
    assert all(rows[i]["status"] == "answered" for i in P5)


def test_owner_brief_staff_keep_the_full_story() -> None:
    from onvizit_protocols.summary import build_patient_summary

    staff = build_patient_summary(
        REG.pack("gastroenteroloji"), list(P5), P5, [], set(), "GREEN", voice="staff"
    )["readback_text_tr"]
    assert "Diyabet" in staff and "olmadığını belirtiyor" in staff
