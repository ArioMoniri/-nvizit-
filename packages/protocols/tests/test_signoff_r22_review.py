"""Pack revision 22, the independent review of the build (2026-12-19): the readings the reviewer found wrong,
each fixed in the reader with the reviewer's own sentences (docs/review/clinical-signoff-r22-2026-12-19.md,
"Independent review"). No yes or "unsure" is turned into a confident no on a red flag or a time window.

On-prem (decision 1) a story alert only orders the flag's question first; a RED only sets the red column."""

from __future__ import annotations

from typing import Any

import pytest
from test_signoff_r22 import TABLES, _reply, _told

from onvizit_protocols.decision_model import match_alerts

N, C = "needs_check", "confident"


def _alerted(dept: str, story: str, item_id: str) -> bool:
    return item_id in match_alerts(TABLES[dept], story) or _told(dept, story, item_id)


# --------------------------------------------------------------------------- SC8: the check of a told "no"


@pytest.mark.parametrize("text", ["evet ateş", "he ateşim", "evet ateşim", "he ateş var"])
def test_sc8_naming_the_item_without_a_negation_is_a_yes(text: str) -> None:
    for dept in ("uroloji", "dahiliye"):
        assert _reply(dept, "fever_present", text, told_value="no") == [("yes", N)], (dept, text)


@pytest.mark.parametrize("text", ["evet", "he", "evet evet", "aynen öyle", "aynen"])
def test_sc8_without_the_check_shown_a_yes_word_is_a_yes(text: str) -> None:
    """The API passes the told "no" only when the check was shown; the plain question reads a yes."""
    for dept in ("uroloji", "dahiliye"):
        assert [v for v, _ in _reply(dept, "fever_present", text)] == ["yes"], (dept, text)


@pytest.mark.parametrize(
    "text", ["evet", "he", "evet evet", "aynen öyle", "evet ateşim yok", "doğru, ateş yok"]
)
def test_sc8_with_the_check_shown_a_confirmation_is_the_no_checked(text: str) -> None:
    # Pack revision 33 (decision 160): uroloji's fever now guards red flags (r_uro_fever_colic); see below.
    assert _reply("enfeksiyon_hastaliklari", "fever_present", text, told_value="no") == [("no", N)], text


def test_sc8_an_item_that_guards_a_red_flag_is_asked_as_its_own_question() -> None:
    """dahiliye's fever opens the red flag low_urine (SC2): a told "no" is never put as the calm check."""
    from test_signoff_r22 import ENGINE  # noqa: PLC0415

    pack = ENGINE.registry.pack("dahiliye")
    told = {"value": "no", "label_tr": "Ateş", "value_tr": "Hayır"}
    assert ENGINE._confirm_text(pack.items["fever_present"], told, "tr", pack) is None
    # Pack revision 33 (on-site round 4, signed in decision 160): uroloji's fever is read by r_uro_fever_colic
    # now, so it guards its red flags too; enfeksiyon_hastaliklari's fever is read by no RED rule and keeps
    # the calm check.
    uro = ENGINE.registry.pack("uroloji")
    assert ENGINE._confirm_text(uro.items["fever_present"], told, "tr", uro) is None
    inf = ENGINE.registry.pack("enfeksiyon_hastaliklari")
    assert ENGINE._confirm_text(inf.items["fever_present"], told, "tr", inf)


# --------------------------------------------------------------------------- P1: the subject stems


@pytest.mark.parametrize(
    "story",
    [
        "çocuğum hasta, sabahtan beri kıpırdamıyor yatıyor",
        "çocuğumun bacağı hareket etmiyor düştü",
        "yavru kedim hareket etmiyor",
        "torunum hiç oynamıyor hasta",
        "ikizlerin biri hiç oynamıyor ateşli",
        "çocuk parkta oynamıyo",
        "çocuk parkta oynamıyo, ben de yorgunum",
        "torunum okulda oynamıyor",
        "hamileyim, çocuğumun kolu hareket etmiyor düştü",
        "hamileyim, yavru kedim hareket etmiyor",
        "hamileyim çocuğum okulda oynamıyor",
    ],
)
def test_p1_a_born_child_or_an_animal_tells_nothing(story: str) -> None:
    assert not _alerted("kadin_dogum", story, "preg_reduced_movements"), story


@pytest.mark.parametrize(
    "story",
    [
        "hamileyim çocuğum 2 gündür kıpırdamıyor",
        "34 haftalığım, dünden beri hiç kıpırdamıyor",
        "çocuğum karnımda hiç tekme atmıyor",
        "32 haftalık gebeyim, yavrum sabahtan beri hiç oynamıyor",
        "ikiz gebeyim, ikizlerden biri hareket etmiyor",
        "torunum karnında hareket etmiyormuş gelinim hamile",
        "bebiş hiç kıpırdamıyo",
        "bebeğim kıpırdamıyor",
    ],
)
def test_p1_the_unborn_baby_with_the_pregnancy_stated_is_told(story: str) -> None:
    assert _told("kadin_dogum", story, "preg_reduced_movements"), story


@pytest.mark.parametrize("story", ["ikizlerden biri hareket etmiyor", "yavrum sabahtan beri hiç oynamıyor"])
def test_p1_the_limit_no_pregnancy_in_the_story(story: str) -> None:
    """Proposed for the next revision: these close nothing until the pregnancy is said."""
    assert not _alerted("kadin_dogum", story, "preg_reduced_movements"), story


# --------------------------------------------------------------------------- SC2: "az" is not "azalmadı"


@pytest.mark.parametrize(
    "story",
    [
        "idrarım azalmadı ama ateşim var",
        "geçen yıl idrarım azalmıştı şimdi iyi",
        "cisim azalmadi",
        "idrarım azalmadı",
        "şekerim var, idrarım azalmadı ama susuzum",
    ],
)
def test_sc2_a_negated_or_past_decrease_tells_nothing(story: str) -> None:
    assert not _alerted("dahiliye", story, "low_urine"), story


@pytest.mark.parametrize(
    "story",
    [
        "idrarım azaldı",
        "idrarım azalıyor",
        "idrarım azalmış rengi koyu",
        "ateşim var idrarım da az",
        "kusuyorum idrar da az",
    ],
)
def test_sc2_a_decrease_now_is_still_told(story: str) -> None:
    assert _told("dahiliye", story, "low_urine"), story


# --------------------------------------------------------------------------- P2: "suyu geldi"


@pytest.mark.parametrize(
    "story",
    [
        "evin suyu geldi sonunda",
        "yeğenimin suyu geldi dün doğurdu",
        "musluğun suyu geldi",
        "çorbanın suyu geldi",
        "domatesin suyu geldi",
        "komşunun suyu geldi",
        "kardeşimin suyu geldi",
        "annemin suyu geldi kesildi faturayı ödedik",
        "hamileyim, evin suyu geldi sonunda",
    ],
)
def test_p2_suyu_geldi_of_another_owner_tells_nothing(story: str) -> None:
    assert not _alerted("kadin_dogum", story, "preg_fluid_leak"), story


@pytest.mark.parametrize(
    "story", ["eşim hamile, suyu geldi", "kızım hamile suyu geldi", "gelinim hamile, suyu geliyo"]
)
def test_p2_suyu_geldi_with_the_pregnancy_stated_is_told(story: str) -> None:
    assert _told("kadin_dogum", story, "preg_fluid_leak", pediatric=True), story


def test_p2_the_limit_a_relatives_report_with_no_pregnancy_said() -> None:
    """Proposed for the next revision: "karımın suyu geldi" alone names no pregnancy."""
    assert not _alerted("kadin_dogum", "karımın suyu geldi", "preg_fluid_leak")


# --------------------------------------------------------------------------- SC4: past breathlessness


@pytest.mark.parametrize(
    "story",
    [
        "geçen kış konuşurken nefesim yetmiyordu şimdi iyiyim",
        "geçen kış konuşurken nefesim yetmiyordu, şimdi iyiyim",
    ],
)
def test_sc4_past_breathlessness_now_well_tells_nothing(story: str) -> None:
    assert not _alerted("gogus_hastaliklari", story, "breathless_at_rest"), story


@pytest.mark.parametrize(
    "story", ["konuşurken nefesim yetmiyor", "dünden beri konuşurken nefesim yetmiyordu, şimdi de yetmiyor"]
)
def test_sc4_breathlessness_now_is_still_told(story: str) -> None:
    assert _told("gogus_hastaliklari", story, "breathless_at_rest"), story


# --------------------------------------------------------------------------- minor readings


@pytest.mark.parametrize("text", ["dikkat etmedim", "fark etmedim"])
def test_low_urine_not_noticed_is_unknown_never_no(text: str) -> None:
    assert _reply("dahiliye", "low_urine", text) == [("unknown", N)]
    assert _reply("uroloji", "uro_low_urine", text) == [("unknown", N)]


@pytest.mark.parametrize("text", ["termometre yok", "termometrem yok evde"])
def test_fever_no_thermometer_is_unknown(text: str) -> None:
    assert _reply("dahiliye", "fever_present", text) == [("unknown", N)]


def test_breathless_reply_konusurken_yetmiyor_is_a_checked_yes() -> None:
    assert _reply("gogus_hastaliklari", "breathless_at_rest", "konuşurken yetmiyor") == [("yes", N)]


@pytest.mark.parametrize(
    ("text", "want"),
    [
        ("pek içmem ama her akşam bir bira", [("ara_sira", N)]),
        ("her gün içmem ama hafta sonu çok içerim", [("ara_sira", N)]),
        ("bazen içerim, çok içmem", [("ara_sira", C)]),
        ("içmem dersem yalan olur", []),
        ("içmem mi? içerim", []),
        ("pek içmem", [("ara_sira", C)]),
        ("içmem", [("hic", C)]),
    ],
)
def test_sc9_icmem_with_more_said(text: str, want: list[Any]) -> None:
    assert _reply("dahiliye", "alcohol_use", text) == want


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("3 gün içinde", "days_1_3"),
        ("2 günde", "days_1_3"),
        ("1 hafta", "week_1"),
        ("5 günde", "week_1"),
        ("15 günde", "weeks_2_plus"),
        ("2 haftada", "weeks_2_plus"),
        ("1 ayda", "weeks_2_plus"),
    ],
)
def test_sc5_a_period_in_digits_is_read_checked(text: str, code: str) -> None:
    assert _reply("kardiyoloji", "weight_gain_period", text) == [(code, N)]
