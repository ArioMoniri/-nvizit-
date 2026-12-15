"""Simulation round 19 (rules only): what a story tells the rules-only reader. Each case replays a quoted
story turn of the round-19 transcripts (typed as the patient typed it), against the real packs.

- C1: "karnım ağrımaya başladı" is no headache: "başladı" is never the head ("baş"), so the abdominal story
  fills no headache item (``ha_vomiting``, ``ha_valsalva``).
- M3: story stems for a headache worse every week (``ha_progressive``), blurred vision (``ha_visual``),
  swollen feet (``leg_swelling``) and a parent's heart attack (``family_history``).
- M1: told red flags across clauses: a pregnancy told anywhere plus spotting or bleeding in an own clause
  (``preg_vaginal_bleeding``); an exertional chest pain plus a later episode at rest (``cp_crescendo``).
  Only ever a told "yes" (checked by the patient, P2), never a "no".
- M5: where the belly pain is now and that it moved (``abd_location``, ``abd_migration``).
- M8: a gestational age is no onset; "dün" is one day ago.
- m5: chills and fever clauses stay in the complaint.
- m7: the read-back starts with the complaint's site and symptom.
- m9: "hamileyim" tells the pregnancy and the sex (checked).
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS
from test_r14_facts import _specs

from onvizit_protocols import PackRegistry
from onvizit_protocols.narrative_fill import (
    complaint_from_narrative,
    cue_facts_from_narrative,
    onset_facts_from_narrative,
)

REG = PackRegistry.load(REPO_PACKS)


def told(dept: str, turns: list[str], pediatric: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    before = ""
    for text in turns:
        for item, value, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric, before):
            out.setdefault(item, value)
        before = f"{before}\n{text}"
    return out


P1 = [
    "merhaba, 2 haftadir basim agriyo her gun. parol iciyom ama gecmiyo hic",
    "sabahlari kalkinca daha cok oluyo, oksurunce egilince de artiyo. her hafta daha kotu oluyo valla",
    "bi de arada gozum bulaniklasiyo, ogretmenim tahtaya bakarken fark ettim",
]
P2 = [
    "banyoda kaydim dustum 2 gun once. sol kalcam agriyo",
    "bastonla zor yuruyom. kumadin kullaniyorum kalp icin. morluk da var buyuyo gibi",
]
P3 = [
    "merhaba, 4 gündür idrar yaparken yanıyo, sık sık tuvalete gidiyorum. dünden beri de ateşim çıktı, "
    "38.8 ölçtüm",
    "bir de titreme geliyo, üşüyorum titriyorum. sol tarafta belimin yanında arkada ağrı var",
]
P4 = [
    "dun aksam karnim agrimaya basladi gobek etrafi, simdi sag alta kaydi gibi",
    "yururken oksururken daha cok aciyo. bi kere kustum gece, hic istahim yok",
    "atesim de var gibi olcmedim ama. apandisit mi acaba",
]
P5 = [
    "merhaba kızım, bir aydır ayaklarım şişiyo, akşama doğru ayakkabıya sığmıyo ayaklarım",
    "bi de merdiven çıkarken nefesim daralıyo, eskiden böyle değildim. geceleri de son zamanlar iki yastıkla "
    "yatıyom yoksa rahat edemiyom",
]
P6 = [
    "merhaba, 9 haftalik hamileyim. bu sabahtan beri lekelenme oldu, biraz kanama gibi",
    "bir de altta hafif kasilma var, kramp gibi. cok degil ama korktum",
]
P7 = [
    "gogsumde sikisma var 3 haftadir, yokusu cikarken basliyo, durunca 5 dk da geciyo. acele edin isim var",
    "bugun sabah otururken de geldi bu sefer, 10 dakka kadar surdu. ondan geldim zaten",
    "sigara iciyorum gunde 1 paket. babam da 60inda kalp krizi gecirdi",
]


# ------------------------------------------------------------------ C1: "başladı" is no head


@pytest.mark.parametrize("dept", ["genel_cerrahi", "gastroenteroloji", "noroloji"])
def test_c1_an_abdominal_story_fills_no_headache_item(dept: str) -> None:
    facts = told(dept, P4)
    assert not [i for i in facts if i.startswith("ha_")], facts
    assert "headache_present" not in facts, facts


@pytest.mark.parametrize(
    "text",
    ["karnım ağrımaya başladı, kustum", "agrimaya basladi dun, oksurunce artiyo", "ağrı başladı, kusuyorum"],
)
def test_c1_basladi_beside_a_pain_word_is_no_headache(text: str) -> None:
    facts = told("noroloji", [text])
    assert not [i for i in facts if i.startswith("ha_")], facts


def test_c1_valsalva_needs_a_told_headache() -> None:
    facts = told("noroloji", ["belim agriyo", "oksurunce egilince daha cok artiyo"])
    assert "ha_valsalva" not in facts, facts


@pytest.mark.parametrize(
    "turns",
    [
        ["bas agrim var 2 haftadir", "sabahlari kusuyorum"],
        ["basimin arkasi agriyo", "bi kere kustum"],
        ["başım ağrıyor", "kustum dün"],
    ],
)
def test_c1_a_real_headache_still_anchors_the_headache_items(turns: list[str]) -> None:
    assert told("noroloji", turns).get("ha_vomiting") == "yes"


def test_c1_the_r18_headache_story_is_unchanged() -> None:
    facts = told(
        "noroloji",
        ["basim agriyo hocam 10 gundur gecmiyo", "sabah kalkinca daha cok oluyo, egilince de artiyo"],
    )
    assert facts.get("ha_morning_worse") == "yes" and facts.get("ha_valsalva") == "yes", facts


# ------------------------------------------------------------------ M3: story stems


def test_m3_headache_worse_every_week_and_blurred_vision() -> None:
    facts = told("noroloji", P1)
    assert facts.get("ha_progressive") == "yes", facts
    assert facts.get("ha_visual") == "yes", facts


@pytest.mark.parametrize(
    "text",
    ["haftadan haftaya artiyo", "gün geçtikçe kötüleşiyor", "her hafta daha da artiyo", "gunden gune artti"],
)
def test_m3_progressive_wordings(text: str) -> None:
    assert told("noroloji", ["basim agriyo", text]).get("ha_progressive") == "yes"


@pytest.mark.parametrize(
    "turns",
    [
        ["2 haftadir basim agriyo, cok kotu"],  # bad, not worse each week
        ["basim agriyo", "sabahlari daha kotu oluyo"],  # the morning item, not progression
        ["belim agriyo", "her hafta daha kotu oluyo"],  # no headache told
    ],
)
def test_m3_no_progression_without_its_words_or_a_headache(turns: list[str]) -> None:
    assert "ha_progressive" not in told("noroloji", turns)


def test_m3_blurred_vision_needs_a_headache() -> None:
    assert "ha_visual" not in told("noroloji", ["dizim agriyo", "arada gozum bulaniklasiyo"])


def test_m3_swollen_feet_tell_leg_swelling() -> None:
    assert told("kardiyoloji", P5).get("leg_swelling") == "yes"


@pytest.mark.parametrize(
    "text",
    ["aksamlari ayakkabiya sigmiyo ayaklarim", "bileklerim sisiyo", "bacaklarim sismis", "ayagim sisti"],
)
def test_m3_leg_swelling_wordings(text: str) -> None:
    assert told("kardiyoloji", [text]).get("leg_swelling") == "yes"


@pytest.mark.parametrize("text", ["ayaklarim sismiyor", "bacagimda sislik yok", "esimin ayaklari sisiyo"])
def test_m3_no_swelling_is_never_a_yes(text: str) -> None:
    assert told("kardiyoloji", [text]).get("leg_swelling") != "yes"


def test_m3_a_fathers_heart_attack_at_60_is_kept_as_another_family_illness() -> None:
    # The signed option "early_heart" is before 55 for a man: a father at 60 is another illness.
    assert told("kardiyoloji", P7).get("family_history") == ["other"]


@pytest.mark.parametrize(
    ("text", "codes"),
    [
        ("babam 50 yasinda kalp krizi gecirdi", ["early_heart"]),
        ("annem 60inda enfarktus gecirdi", ["early_heart"]),
        ("babama stent takildi", ["early_heart"]),
        ("abime bypass yapildi 45 yasinda", ["early_heart"]),
        ("annemde seker var, babam kalp krizi gecirdi 70 yasinda", ["diabetes", "other"]),
    ],
)
def test_m3_family_heart_wordings(text: str, codes: list[str]) -> None:
    assert told("kardiyoloji", ["gogsum agriyo", text]).get("family_history") == codes


def test_m3_a_heart_attack_of_the_patient_is_no_family_history() -> None:
    assert "family_history" not in told("kardiyoloji", ["gogsum agriyo", "2 sene once kalp krizi gecirdim"])


# ------------------------------------------------------------------ M1: told red flags across clauses


def test_m1_pregnancy_and_spotting_in_two_clauses_tell_pregnancy_bleeding() -> None:
    facts = told("kadin_dogum", P6)
    assert facts.get("preg_vaginal_bleeding") == "yes", facts


def test_m1_pregnancy_and_bleeding_in_two_turns() -> None:
    facts = told("kadin_dogum", ["9 haftalik gebeyim", "bu sabah biraz kaniyor"])
    assert facts.get("preg_vaginal_bleeding") == "yes", facts


@pytest.mark.parametrize(
    "turns",
    [
        ["hamile degilim. lekelenme oldu"],
        ["9 haftalik hamileyim. kanama yok, sadece kasilma var"],
        ["hamileyim. burnum kaniyor"],
        ["hamileyim. dis etim kaniyor"],
        ["hamile miyim acaba. lekelenme oldu"],
        ["hamileyim. kanama olur mu diye korkuyorum"],
        ["lekelenme oldu", "kizim hamile"],
        ["hamile kalmaya calisiyoruz. lekelenme oldu"],
    ],
)
def test_m1_no_pregnancy_bleeding_without_both_told(turns: list[str]) -> None:
    assert "preg_vaginal_bleeding" not in told("kadin_dogum", turns)


def test_m1_exertional_pain_then_an_episode_at_rest_tells_crescendo() -> None:
    facts = told("kardiyoloji", P7)
    assert facts.get("cp_crescendo") == "yes", facts


@pytest.mark.parametrize(
    "turns",
    [
        ["gogsumde sikisma var, yokus cikarken basliyo", "otururken geciyo"],  # relief at rest
        ["gogsumde sikisma var otururken de oluyo"],  # no exertion told
        ["gogsumde sikisma var, yokus cikarken basliyo", "otururken nefesim daraliyo"],  # another symptom
        ["gogsumde sikisma var, yokus cikarken basliyo", "otururken hic gelmedi"],  # denied
        ["babamin gogsu yokus cikarken sikisiyo", "otururken de geldi"],  # someone else's
    ],
)
def test_m1_no_crescendo_without_exertion_then_rest(turns: list[str]) -> None:
    assert "cp_crescendo" not in told("kardiyoloji", turns)


def test_m1_never_a_no_and_only_where_the_pack_has_it() -> None:
    assert "cp_crescendo" not in told("noroloji", P7)
    assert "preg_vaginal_bleeding" not in told("noroloji", P6)
    for dept, turns in (("kadin_dogum", ["9 haftalik hamileyim. kanamam yok"]), ("kardiyoloji", P7[:1])):
        facts = told(dept, turns)
        assert facts.get("preg_vaginal_bleeding") in (None, "yes") and facts.get("cp_crescendo") in (
            None,
            "yes",
        )


# ------------------------------------------------------------------ M5: belly pain site and migration


def test_m5_belly_pain_around_the_navel_moved_to_the_lower_right() -> None:
    facts = told("genel_cerrahi", P4)
    assert facts.get("abd_migration") == "yes", facts
    assert facts.get("abd_location") == ["sag_alt"], facts
    assert facts.get("abd_vomiting") == "yes", facts


def test_m5_a_belly_site_without_a_move_is_where_it_hurts() -> None:
    facts = told("genel_cerrahi", ["karnim agriyo, gobegimin etrafi"])
    assert facts.get("abd_location") == ["gobek_cevresi"], facts
    assert "abd_migration" not in facts


@pytest.mark.parametrize(
    "turns",
    [
        ["dizim agriyo, sag alt tarafi"],  # no belly pain
        ["karnim agriyo", "sag alta kaymadi"],  # denied move
    ],
)
def test_m5_no_belly_site_or_migration_outside_a_belly_story(turns: list[str]) -> None:
    assert "abd_migration" not in told("genel_cerrahi", turns)
    assert "sag_alt" not in (told("genel_cerrahi", turns).get("abd_location") or [])


# ------------------------------------------------------------------ M8: onset


def test_m8_a_gestational_age_is_no_onset() -> None:
    got = {i: v for i, v, *_ in onset_facts_from_narrative(P6[0])}
    assert got.get("onset") == "today", got
    assert "onset_amount" not in got and "onset_weeks_count" not in got, got


def test_m8_yesterday_evening_is_a_few_days_bucket() -> None:
    # "dün" → onset_days_count 1 is not filled: test_narrative_first pins "dün başladı" to the onset alone
    # (left to the parent; see the round-19 report). The bucket wording is a sign-off item.
    got = {i: v for i, v, *_ in onset_facts_from_narrative(P4[0])}
    assert got.get("onset") == "few_days", got


# ------------------------------------------------------------------ m5: the complaint keeps its clauses


def test_m5_chills_stay_in_the_complaint() -> None:
    found = complaint_from_narrative(P3[1], history_alone=False)
    assert found is not None and "titreme" in found[0], found


def test_m5_a_fever_clause_stays_in_the_complaint() -> None:
    found = complaint_from_narrative(P4[2], history_alone=False)
    assert found is not None and "atesim" in found[0], found


# ------------------------------------------------------------------ m9: pregnancy and sex told


def test_m9_hamileyim_tells_the_pregnancy_and_the_sex() -> None:
    facts = told("kadin_dogum", P6)
    assert facts.get("pregnancy") == "yes", facts
    assert facts.get("sex") == "kadin", facts


@pytest.mark.parametrize(
    "text", ["hamile miyim bilmiyorum", "hamile degilim", "esim hamile", "hamile olabilirim"]
)
def test_m9_no_pregnancy_without_a_first_person_statement(text: str) -> None:
    facts = told("kadin_dogum", [text])
    assert "pregnancy" not in facts and "sex" not in facts, facts


# ------------------------------------------------------------------ m7: the read-back leads


def _span(ref: str) -> dict[str, Any]:
    return {"kind": "narrative_span", "ref": ref}


def _brief(dept: str, answers: dict[str, Any]) -> str:
    from onvizit_protocols.summary import build_patient_summary

    summary = build_patient_summary(REG.pack(dept), list(answers), answers, [], set(), "GREEN", None)
    return str(summary["readback_text_tr"])


def _a(value: Any, *evidence: dict[str, Any]) -> dict[str, Any]:
    return {"value": value, "evidence": list(evidence) or [{"kind": "answer", "ref": "event:9"}]}


def test_m7_a_fall_readback_starts_with_the_hip() -> None:
    text = _brief(
        "ortopedi",
        {
            "chief_complaint": _a("banyoda kaydım düştüm, sol kalçam ağrıyor", _span("t1#0-40")),
            "onset": _a("few_days", _span("t1#0-30")),
            "onset_days_count": _a(2, _span("t1#0-30")),
            "pain_present": _a("yes", _span("t1#30-50")),
            "pain_sites": _a(["sol_kalca"], _span("t1#30-50")),
            "recent_injury": _a("yes"),
        },
    )
    assert text.startswith("Ağrının yeri olarak şunları gösterdiniz: sol kalça."), text
    assert "yaralanma" in text, text


def test_m7_a_swelling_readback_starts_with_the_swelling() -> None:
    text = _brief(
        "kardiyoloji",
        {
            "chief_complaint": _a("bir aydır ayaklarım şişiyo", _span("t1#0-30")),
            "onset": _a("months", _span("t1#0-30")),
            "leg_swelling": _a("yes", _span("t1#10-30")),
            "exertional_dyspnea": _a("yes", _span("t2#0-30")),
        },
    )
    assert text.startswith("Bacaklarda şişlik"), text
    assert "nefes" in text, text


def test_m7_a_sided_hip_is_the_pain_site_where_the_pack_has_it() -> None:
    assert told("ortopedi", P2).get("pain_sites") == ["sol_kalca"]
    # "kalça" names no limb (doctor panel 1.2): no hip option, no site.
    codes = {o["code"] for s in _specs("noroloji") if s["item_id"] == "pain_sites" for o in s["options"]}
    if "sol_kalca" not in codes:
        assert "pain_sites" not in told("noroloji", ["sol kalcam agriyo"])
