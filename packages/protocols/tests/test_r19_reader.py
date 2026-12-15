"""Simulation round 19 (rules only), the reply reader. Each case replays a quoted reply of the round-19
transcripts (or is a probe next to one), read against the real pack items as the booth reads them.

* M2: a "no" whose clause names the asked item's own subject ("zikzak yok", "kanama yok"), beside a clause
  that names another finding ("gözüm bulanıklaşıyo", "morluk var"), is a checked no that waits in the end
  check; a bare "yok" beside another symptom too, but never on a red flag or an item that guards one. The
  other clause goes to the reply facts (the booth). An alarm word, the flag's own cue or the item's own
  word in the other clause keeps the abstention.
* M6: a chronic-illness reply that names a lexicon condition is a yes ("dizlerum kireçlenmiş dediler,
  başka bişey bilmeyrum"): the "başka … bilmiyorum" tail is about other illnesses.
* m1: "sabahları" is a peak cue: in "6 diyim, sabahlari 8 oluyo" the number for now is 6.
* M7: "böğrün" (the flank's) is never read as the chest ("boğrum" alias); the alias itself stays the chest
  (the signed reconciliation: chest is the safer reading, asked once).
"""

from __future__ import annotations

import pytest
from test_r9_reader import read, term

from onvizit_protocols.edit_reading import read_choice_edit
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import peak_from_reply
from onvizit_protocols.understand import understand

N, C = "needs_check", "confident"

AURA = term("noroloji", "aura_present")
BLEEDING = term("ortopedi", "severe_bleeding")
CHEST_K = term("kardiyoloji", "chest_pain_present")
WORST = term("noroloji", "worst_headache")
CHRONIC_O = term("ortopedi", "chronic_illness")
CHRONIC_D = term("dahiliye", "chronic_illness")
SEVERITY_N = term("noroloji", "severity")
SEVERITY_K = term("kardiyoloji", "severity")
SITES_U = term("uroloji", "pain_sites")


def end_checked(item, text: str) -> list[tuple[object, str, bool]]:
    return [(c.value, c.confidence, c.end_check) for c in understand(item, text).candidates]


# --------------------------------------------------------------------------- M2


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (AURA, "zikzak yok ama arada gozum bulaniklasiyo dedim ya"),  # P1, live: abstained (episodic)
        (BLEEDING, "kanama yok. morluk var sadece buyuyo"),  # P2, live: abstained
        (CHEST_K, "yok ama nefesim daralıyo"),  # P5, live: abstained
        (BLEEDING, "kanama yok, morluk var"),
        (AURA, "zikzak olmuyo ama gözüm bulanıklaşıyo bazen"),
    ],
)
def test_m2_a_no_beside_another_finding_is_a_checked_no_for_the_end_check(item, text: str) -> None:
    assert end_checked(item, text) == [("no", N, True)]


@pytest.mark.parametrize(
    ("item", "text"),
    [
        # Red flag: a bare "yok" names nothing of the flag; the other clause may be the flag itself.
        (BLEEDING, "yok. morluk var sadece buyuyo"),
        # The flag's own cue in the other clause.
        (BLEEDING, "kanama yok ama kanama durmuyor"),
        # The item's own word affirmed in the other clause.
        (CHEST_K, "yok ama göğsüm sıkışıyo merdivende"),
        # An alarm word on a red flag.
        (BLEEDING, "kanama yok ama bayıldım"),
        # Nothing of another finding: "yavaş yavaş arttı" is the same complaint.
        (AURA, "zikzak yok ama arada oluyo"),
    ],
)
def test_m2_a_no_beside_the_item_or_an_alarm_still_abstains(item, text: str) -> None:
    assert "no" not in [v for v, _ in read(item, text)], read(item, text)


def test_m2_a_yes_is_never_turned_into_a_no() -> None:
    assert read(AURA, "evet zikzak oluyo, gözüm de bulanıklaşıyo") != [("no", N)]
    assert ("no", N) not in read(BLEEDING, "kanama var, morluk da var")


def test_m2_worst_headache_with_a_negated_birden_still_abstains() -> None:
    # The signed deny-cue row of worst_headache lists "birden" as a finding, negated or not (noroloji
    # decision table 0.1.3): this reply stays an abstention until that row is narrowed (sign-off).
    assert "no" not in [v for v, _ in read(WORST, "yok birden olmadi, yavas yavas artti")]


# --------------------------------------------------------------------------- M6


LEX = load_lexicons()


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CHRONIC_D, "dizlerum kireçlenmiş dediler, başka bişey bilmeyrum"),  # P8, live: "Bilmiyorum"
        (CHRONIC_D, "şekerim var, başka bilmiyorum"),
        (CHRONIC_O, "kalp var tansiyon var"),  # P2
        (CHRONIC_O, "var. kalp ile tansiyon"),  # P2
    ],
)
def test_m6_a_named_condition_is_a_yes(item, text: str) -> None:
    values = [c.value for c in understand(item, text, lexicon=LEX).candidates]
    assert values == ["yes"], values


@pytest.mark.parametrize(
    "text",
    [
        "bilmiyorum",
        "şeker mi bilmiyorum",
        "bilmiyorum, şeker olabilir",
        "annemde şeker var, bende bilmiyorum",
        "şekerim yok, başka bilmiyorum",
    ],
)
def test_m6_not_knowing_without_an_own_named_condition_is_never_a_yes(text: str) -> None:
    values = [c.value for c in understand(CHRONIC_D, text, lexicon=LEX).candidates]
    assert "yes" not in values, values


# --------------------------------------------------------------------------- m1


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (SEVERITY_N, "6 diyim, sabahlari 8 oluyo"),  # P1, live: 8 was offered first
        (SEVERITY_N, "simdi 6, sabahlari 8"),  # P1's end-check edit (m2)
        (SEVERITY_K, "6 diyim, merdiven çıkınca 8 oluyo"),
        (SEVERITY_K, "6, yürürken 8 oluyo"),
    ],
)
def test_m1_the_number_for_now_comes_first_and_the_other_is_the_peak(item, text: str) -> None:
    assert [c.value for c in understand(item, text).candidates][0] == 6
    assert peak_from_reply(text, 6) == 8


# --------------------------------------------------------------------------- M7


@pytest.mark.parametrize("text", ["Sol bel, böğrün arkası", "böğrünün yanı", "bogrunde"])
def test_m7_the_flank_word_is_never_the_chest(text: str) -> None:
    assert "gogus" not in [v for v, _ in read(SITES_U, text)]
    assert "gogus" not in read_choice_edit(SITES_U, ["bel"], text).codes


def test_m7_sol_bel_bogrun_arkasi_keeps_the_low_back() -> None:
    edit = read_choice_edit(SITES_U, ["bel"], "Sol bel, böğrün arkası")
    assert edit.codes == ["bel"], edit
    assert "böğrün arkası" in edit.unmatched, edit


def test_m7_the_signed_alias_is_still_the_chest() -> None:
    # The signed alias "boğrum" (also "böğrüm", my flank) stays the chest (the signed reconciliation: the
    # safer reading); making it ask needs the flank option (sign-off). Eval r9-09 keeps it confident.
    assert [v for v, _ in read(SITES_U, "boğrum ağrıyor")] == ["gogus"]
    assert "gogus" in read_choice_edit(SITES_U, ["bel"], "boğrum").codes
    assert read(SITES_U, "göğsüm ağrıyor") == [("gogus", C)]
