"""Simulation round 22 (rules only), the reply reader. Each case replays a quoted reply of the round-22
transcripts (or a probe next to one), read against the real pack items as the booth reads them.

* C4: a per-week count ("haftada kaç kez?") said as a rate is converted: "N saatte bir" is
  round(24/N × 7) a week (24 hours a day since pack revision 20 item 4; it was 16 waking
  hours), "günde N" 7N, "haftada N" N; rates that
  disagree abstain (``conflicting_options``), never the first number. Above the signed maximum: the
  maximum, checked.
* C5: days to a weeks item: under 7 days is 0 (checked), more is the nearest whole week; "bir haftadan
  az" is never 1.
* C7: an affirmative pain verb with "başka (yer) yok" is a yes.
* C8: "ayak bileği" is the ankle, never a wrist (a reply or an end-check edit); an end-check edit whose one
  compound ("kol bileği") reads as two new options is held for a check (``ambiguous``).
* Minor: "hayır kusmadım" / "hayir kanama yok" (no word + the asked verb or noun negated) is a
  confident no; a leading "evet"/"yok" wins over a later negation that agrees with it; "çok değil" to a
  "çok …?" question is a checked no; "icmiyorum hic" is "never" smoking; a hedged class-only medicine
  ("tansiyon hapi var galiba") stays ``uncertain``.
"""

from __future__ import annotations

import pytest
from test_r9_reader import term

from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.understand import understand

N, C = "needs_check", "confident"
LEX = load_lexicons()

RELIEVER = term("gogus_hastaliklari", "reliever_per_week")
NIGHTS = term("gogus_hastaliklari", "night_waking_per_week")
COUGH_WEEKS = term("gogus_hastaliklari", "cough_weeks")
RELIEVER_FAILING = term("gogus_hastaliklari", "reliever_failing")
BREATHLESS = term("gogus_hastaliklari", "breathless_at_rest")
SMOKING = term("gogus_hastaliklari", "smoking")
PAIN_NOW = term("ortopedi", "pain_present")
SITES = term("ortopedi", "pain_sites")
VOMIT = term("ortopedi", "head_injury_vomiting")
BLEEDING = term("ortopedi", "severe_bleeding")
DROWSY = term("ortopedi", "head_injury_drowsy")


def read(item, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


def abstain(item, text: str) -> object:
    return understand(item, text, lexicon=LEX).abstain


# --------------------------------------------------------------------------- C4


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("2 saatte bir", 84),  # 24 / 2 × 7 (pack revision 20 item 4, owner-approved: it was 56 over 16 hours)
        ("2 saatte bi sikiyorum", 84),
        ("günde 10", 70),
        ("gunde 10 kere falan", 70),
        ("4 saatte bir", 42),
        ("haftada 3", 3),
        ("her saat", 100),  # 168 a week: above the signed maximum 100, the maximum
    ],
)
def test_c4_a_rate_is_read_as_a_weekly_count(text: str, value: int) -> None:
    got = read(RELIEVER, text)
    assert got and got[0][0] == value, got
    assert 2 not in [v for v, _ in got] or value == 2


def test_c4_a_daily_range_offers_its_weekly_upper_end_first() -> None:
    assert [v for v, _ in read(RELIEVER, "günde 3-4")] == [28, 21]


def test_c4_rates_that_disagree_abstain() -> None:
    text = "dedim ya 2 saatte bir, gunde 10 kere falan"  # P5, live: "Yani: 2 kez" (true ~56-70)
    assert read(RELIEVER, text) == []
    assert abstain(RELIEVER, text) == "conflicting_options"


def test_c4_a_plain_count_is_unchanged() -> None:
    assert read(NIGHTS, "3 bu hafta, soyledim") == [(3, C)]  # P5
    assert read(RELIEVER, "3") == [(3, C)]


def test_c4_every_night_is_seven() -> None:
    assert read(NIGHTS, "her gece") == [(7, N)]


# --------------------------------------------------------------------------- C5


@pytest.mark.parametrize("text", ["hafta degil 3 gundur", "3 gun", "bir haftadan az"])
def test_c5_under_a_week_is_zero_weeks(text: str) -> None:
    # P5, live: "hafta degil 3 gundur" and "3 gun" not understood, "bir haftadan az" read as 1 week.
    assert read(COUGH_WEEKS, text) == [(0, N)]


def test_c5_days_round_to_the_nearest_week() -> None:
    assert read(COUGH_WEEKS, "10 gundur") == [(1, N)]
    assert read(COUGH_WEEKS, "20 gundur") == [(3, N)]
    assert read(COUGH_WEEKS, "2 haftadir") == [(2, C)]  # unchanged


# --------------------------------------------------------------------------- C7


def test_c7_a_pain_verb_beside_nothing_else_is_a_yes() -> None:
    # P7, live: "Yani: Hayır" (needs_check), confirmed: "no pain now" after severity 6.
    assert [v for v, _ in read(PAIN_NOW, "bilegim agriyor ya zaten, baska yer yok")] == ["yes"]
    assert [v for v, _ in read(PAIN_NOW, "ayagim agriyo, baska bi yer yok")] == ["yes"]


def test_c7_a_plain_no_stays_no() -> None:
    assert read(PAIN_NOW, "yok, ağrı yok dedim") == [("no", C)]  # P6


# --------------------------------------------------------------------------- C8


@pytest.mark.parametrize(
    "text", ["Sag ayak bilegi", "ayak bilegi dedim ya, sag ayak bilegi", "sağ ayak bileğim"]
)
def test_c8_the_ankle_is_never_a_wrist(text: str) -> None:
    got = [v for v, _ in read(SITES, text)]
    assert "sag_el" not in got and "sag_ayak" in got, got  # P7, live: sag_ayak + sag_el


def test_c8_the_wrist_is_still_the_hand() -> None:
    assert [v for v, _ in read(SITES, "sol el bilegi")] == ["sol_el"]
    assert [v for v, _ in read(SITES, "sag bilegim")] == ["sag_el"]


# --------------------------------------------------------------------------- minors


@pytest.mark.parametrize(("item", "text"), [(VOMIT, "hayır kusmadım"), (BLEEDING, "hayir kanama yok")])
def test_minor_a_no_with_the_asked_verb_negated_is_confident(item, text: str) -> None:
    assert read(item, text) == [("no", C)]  # P2, P7: live "Yani: Hayır" asked again


def test_minor_a_leading_no_with_an_agreeing_negation_is_a_no() -> None:
    assert [v for v, _ in read(DROWSY, "yok uykulu degil, konusuyo normal")] == ["no"]  # P1, live: episodic


def test_minor_a_leading_yes_with_an_agreeing_failure_verb_is_a_yes() -> None:
    assert [v for v, _ in read(RELIEVER_FAILING, "evet dedim ya ise yaramiyo")] == ["yes"]  # P5


def test_minor_not_much_to_a_much_question_is_a_checked_no() -> None:
    assert read(BREATHLESS, "biraz var, cok degil. konusabiliyorum") == [("no", N)]  # P5, live: episodic
    assert read(BREATHLESS, "hayir cok degil") == [("no", N)]


def test_minor_a_yes_after_the_no_is_never_read_no() -> None:
    assert "no" not in [v for v, _ in read(VOMIT, "hayır kusmadım ama midem bulanıyor, bir kere kustum")]
    assert "no" not in [v for v, _ in read(DROWSY, "yok uykulu degil ama kafasi karisik")]


def test_minor_never_smoked_in_any_word_order() -> None:
    assert [v for v, _ in read(SMOKING, "icmiyorum hic")] == ["never"]  # P5, live: not understood
    assert [v for v, _ in read(SMOKING, "hic icmedim")] == ["never"]


# --------------------------------------------------------------------------- C8 (end-check edits)


def test_c8_an_ankle_edit_is_the_foot_only() -> None:
    from onvizit_protocols.edit_reading import read_choice_edit

    # P7, live: "Sag ayak bilegi" on "Ağrının yeri: Sağ ayak" became [sag_ayak, sag_el], committed.
    edit = read_choice_edit(SITES, ["sag_ayak"], "Sag ayak bilegi")
    assert edit.codes == ["sag_ayak"] and not edit.ambiguous, edit


def test_c8_one_compound_read_as_two_new_sites_is_held_for_a_check() -> None:
    from onvizit_protocols.edit_reading import read_choice_edit

    # "kol bileği" is one place (the wrist), never the arm and the wrist added together.
    edit = read_choice_edit(SITES, ["sag_ayak"], "sag kol bilegi")
    assert edit.ambiguous, edit
    # Two places said as two words stay two ("sağ kol, omuz").
    assert not read_choice_edit(SITES, ["sag_ayak"], "sag kol omuz").ambiguous


def test_minor_a_hedged_class_only_medicine_stays_uncertain() -> None:
    from onvizit_protocols.medicines import parse_medicines

    # P8, live: "şeker hapı, tansiyon hapı" recorded as certain.
    said = "seker hapi iste adini bilmiyorum, bi de tansiyon hapi var galiba"
    marks = {e.heard: e.uncertain for e in parse_medicines(said, LEX)}
    assert marks == {"seker hapi": False, "tansiyon hapi": True}, marks
