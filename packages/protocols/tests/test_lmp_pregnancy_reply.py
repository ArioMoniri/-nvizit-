"""C-SIM verify-5 finding 12 (#271 comment 8034890471): a reply that states the pregnancy.

"Hamileyim, 26 haftalığım." typed at the last-period question («Son adet kanamanız yaklaşık kaç gün önce
başladı?») was recorded as 26 days ("26 haftalığım" was not read as weeks), and "Gebelik takibi" to the visit
reason as "Gebelik isteği ya da gebe kalamama". Now the last-period question gets no day count from it (asked
again), the week is a told gestation_weeks 26, and a follow-up is "Kontrol ya da tarama". C-MED's condition:
the 26 weeks still makes the pre-eclampsia REDs fire. Reading only: no wording, rule or threshold changed.
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from eventlog import Log

from onvizit_protocols import PackRegistry, SessionEngine
from onvizit_protocols.answer_support import interpret_answer, item_terms
from onvizit_protocols.narrative_fill import reply_facts_from_text
from onvizit_protocols.understand import understand

REPLY = "Hamileyim, 26 haftalığım."


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def _terms(repo: PackRegistry, item_id: str) -> Any:
    return item_terms(repo.pack("kadin_dogum"), item_id)


def _spec(repo: PackRegistry, item_id: str) -> dict[str, Any]:
    item = repo.pack("kadin_dogum").items[item_id]
    return {"item_id": item_id, "kind": item.kind, "min": item.min, "max": item.max, "options": []}


@pytest.mark.parametrize("text", [REPLY, "26 haftalık hamileyim", "gebeyim, 26 haftalığım"])
def test_a_pregnancy_week_is_no_day_count(repo, text) -> None:
    terms = _terms(repo, "lmp_days_ago")
    got = understand(terms, text)
    assert got.candidates == () and got.abstain == "premise_correction"
    assert interpret_answer(terms, text) == []


@pytest.mark.parametrize(
    ("text", "days"),
    [
        ("20 gün önce", 20),
        ("3 haftadır gelmedi", 21),
        ("25", 25),
        # Verifier of finding 12: no pregnancy stated (denied, asked, a negative test, "karnımda" alone).
        ("hamile değilim, 10 gün önce", 10),
        ("karnımda ağrı var, 10 gün önce başladı", 10),
        ("Gebelik testim negatif, 12 gün önce", 12),
        ("hamile miyim bilmiyorum 40 gün önce", 40),
    ],
)
def test_days_are_still_read(repo, text, days) -> None:
    assert days in [u.value for u in understand(_terms(repo, "lmp_days_ago"), text).candidates]


@pytest.mark.parametrize("text", ["2 haftalığına gittim", "26 haftalığım"])
def test_a_week_word_with_an_ending_is_no_days_for_the_keyword_reader(repo, text) -> None:
    assert interpret_answer(_terms(repo, "lmp_days_ago"), text) == []


def test_the_reply_tells_the_week(repo) -> None:
    found = reply_facts_from_text(REPLY, [_spec(repo, "gestation_weeks")], answered="lmp_days_ago")
    assert [(i, v) for i, v, _ in found] == [("gestation_weeks", 26)]


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("Gebelik takibi, baş ağrısı ve ayak şişliği.", "kontrol"),
        ("gebelik takibi", "kontrol"),
        ("gebeyim, kontrole geldim", "kontrol"),
        ("gebe kalamıyorum", "gebelik_istegi"),
        # Verifier of finding 12: the wish to conceive in the option's own words is never a pregnancy.
        ("Gebelik isteği", "gebelik_istegi"),
        ("gebelik istiyorum", "gebelik_istegi"),
    ],
)
def test_the_visit_reason(repo, text, code) -> None:
    got = [u.value for u in understand(_terms(repo, "gyn_visit_reason"), text).candidates]
    assert code in got
    if code == "kontrol":
        assert "gebelik_istegi" not in got


@pytest.mark.parametrize(("weeks", "red"), [(26, True), (12, False)])
def test_the_told_week_still_fires_the_preeclampsia_red(repo, weeks, red) -> None:
    # C-MED: "26 haftalık" must still record gestation_weeks 26 and the pre-eclampsia REDs (>= 20 weeks) fire.
    found = reply_facts_from_text(
        f"Hamileyim, {weeks} haftalığım.", [_spec(repo, "gestation_weeks")], answered="lmp_days_ago"
    )
    (item_id, value, spans) = found[0]
    log = Log()
    log.add("session_started", department_booked="kadin_dogum", language="tr")
    log.add("consent_given", scopes=["care"], terms_version="v1")
    log.add("department_set", code="kadin_dogum")
    log.answer("sex", "kadin")
    log.answer("age_years", 29)
    log.answer("pregnancy", "yes")
    log.answer(item_id, value)
    log.answer("obs_severe_headache_vision", "yes")
    state = SessionEngine(repo).replay(log.events)
    assert ("r_obs_preeclampsia_headache_vision" in state.triage["rules_fired"]) is red
