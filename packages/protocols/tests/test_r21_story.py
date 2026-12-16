"""Simulation round 21 (rules only): what a story tells the rules-only reader. Each case replays a quoted
story turn (or reply) of the round-21 transcripts, typed as the patient typed it, against the real packs.

- C1: "sol bogrum" (ASCII for "sol böğrüm", my left flank) is the sided flank option ``sol_yan`` of pack
  revision 17, never the chest; the normaliser shows it "sol böğrüm". The dialect chest is "bağrım".
  The unsided "boğrum" stays the chest (the signed reconciliation, body-sites lexicon ``chest_or_flank``).
- C13: "geceden", "gecede" keep their stem "gece" (never "geçeden").
- C3/C8: a head strike (``fall_head_strike``), waking at night breathless (``pnd``), weight gain, a
  reliever that does not help (``reliever_failing``), a cold sweat beside a told chest pain
  (``cp_cold_sweat``) and a chest pain told lasting 20 minutes or more with no exertion word
  (``cp_rest_20min``): pending told facts, only a "yes" for the red flags.
- C5: a concern word in the clause of the bleeding ("kanamam var korktum cok") is its own clause.
- C11: burning on passing urine and smoking told in a reply.
- C15: "ateş yok" without a headache is the general fever item, never the headache set's fever.
- C16: a pregnancy or a story written for the mother tells the sex; a fever measured for her is kept.
"""

from __future__ import annotations

from typing import Any

import pytest
from test_r14_facts import _specs

from onvizit_protocols.narrative_fill import (
    CUE_RED_FLAGS,
    complaint_from_narrative,
    concerns_from_narrative,
    cue_facts_from_narrative,
    proxy_story,
    reply_facts_from_text,
)
from onvizit_protocols.normalise_tr import normalise_tr


def told(dept: str, turns: list[str], pediatric: bool | None = None) -> dict[str, Any]:
    """As the API reads a story: a proxy story (``proxy_story``) is read like a child's (pediatric)."""
    if pediatric is None:
        pediatric = proxy_story("\n".join(turns))
    out: dict[str, Any] = {}
    before = ""
    for text in turns:
        for item, value, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric, before):
            out.setdefault(item, value)
        before = f"{before}\n{text}"
    return out


def reply(dept: str, story: str, answered: str, text: str) -> dict[str, Any]:
    specs = [s for s in _specs(dept) if s["item_id"] != answered and not s.get("red_flag")]
    found = reply_facts_from_text(text, specs, proxy_story(story), story, None, answered)
    return {item: value for item, value, _ in found}


P1_HF = [
    "kızım getirdi beni. iki aydır aksamlari ayaklarim sisiyo, bilekler davul gibi oluyo aksama dogru",
    "bi de merdivende nefesim kesiliyo, iki kat cıkamıyom artık. geceleri uc yastıkla yatıyom, düz yatamıyom",
    "bazen gece uyanıyom bogulur gibi, kalkıp oturuyom pencereyi açıyom. kilo da aldım galiba, eteklerim dar "
    "geliyo. tansiyonum var ilacımı içiyom",
]
P2_PREG = ["merhaba 8 haftalik gebeyim, dun geceden beri kanamam var korktum cok"]
P3_FALL = [
    "babam icin yaziyorum, 80 yasinda. bu sabah bahcede dusmus, sag bilegi agriyor cok",
    "dusunce kafasini da merdiven basamagina vurmus. kan sulandirici kullaniyo coumadin",
    "bilegi sismis biraz, oynatamiyo. ne yapalim bilemedik getirdik",
]
P4_ASTHMA = [
    "astımım var. dünden beri nefesim daralıyo, ventolin kullanıyorum ama pek ise yaramiyo",
    "2 saatte bir sıkıyorum. gece de uyandım nefes alamadım. göğsüm sıkışıyo",
    "biraz da öksürük var. ates yok",
]
P5_CONFUSED = (
    "annem icin yaziyorum, 82 yasinda. dunden beri kafasi karisik, bi an beni tanimadi bile. cok korktuk"
)
P6_UROSEPSIS = [
    "4 gundur idrar yaparken yaniyor, cis yaparken cok aci veriyo. dun geceden beri de atesim cikti olctum "
    "39.2 cikti",
    "titreme de var, gece tir tir titredim yorganin altinda. bi de sol bogrum agriyor, sirtin yan tarafi",
]
P7_WRIST = [
    "dun bisikletten dustum elimin ustune dustum galiba, sol bilegim sismis cok agriyo",
    "bi sey tutunca daha cok aciyo, bardak bile tutamadim sabah. biraz da morardi",
    "kafami falan carpmadim kask vardi zaten. sadece bilek",
]
P8_ACS = ["gogsum sikisiyo 40 dakkadir, cok kotu", "soguk ter dokuyorum, sol koluma vuruyo agri"]


# ------------------------------------------------------------------ C1: "bogrum" is the flank


def test_c1_the_r21_left_flank_is_the_sided_flank_never_the_chest() -> None:
    facts = told("uroloji", P6_UROSEPSIS)
    assert "sol_yan" in facts.get("pain_sites", []), facts
    assert "gogus" not in facts.get("pain_sites", []), facts
    assert "chest_pain_present" not in facts, facts
    assert facts.get("fever_present") == "yes" and facts.get("chills") == "yes", facts


@pytest.mark.parametrize(
    ("text", "code"),
    [
        ("sol bogrum agriyor", "sol_yan"),
        ("sag bogrumda agri var", "sag_yan"),
        ("sol böğrüm ağrıyor", "sol_yan"),
    ],
)
def test_c1_a_sided_flank_word_is_the_sided_flank(text: str, code: str) -> None:
    facts = told("uroloji", [text])
    assert facts.get("pain_sites") == [code], facts
    assert "chest_pain_present" not in facts, facts


def test_c1_the_unsided_dialect_chest_stays_the_chest() -> None:
    # The signed reconciliation (body-sites lexicon ``chest_or_flank``): an unsided "boğrum" is the chest.
    assert told("kardiyoloji", ["merdiven cikarken bogrum sikisiyi"]).get("chest_pain_present") == "yes"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("sol bogrum agriyor", "sol böğrüm ağrıyor"),
        ("bi de sol bogrum agriyor, sirtin yan tarafi", "bir de sol böğrüm ağrıyor"),
        ("sag bogrumda agri", "sağ böğrümde ağrı"),
        ("bagrim agriyor", "göğsüm ağrıyor"),
        ("bagrimda sikisma", "göğsümde sıkışma"),
    ],
)
def test_c1_the_normaliser_shows_the_flank_and_the_dialect_chest(text: str, expected: str) -> None:
    assert normalise_tr(text).startswith(expected), normalise_tr(text)


def test_c1_the_unsided_form_keeps_its_signed_reading() -> None:
    assert normalise_tr("bogrum sikisiyi") == "göğsüm sıkışıyor"


# ------------------------------------------------------------------ C13: "geceden" keeps "gece"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("dun geceden beri", "dün geceden beri"),
        ("o gecede", "o gecede"),
        (
            "merhaba 8 haftalik gebeyim, dun geceden beri kanamam var",
            "merhaba 8 haftalık gebeyim, dün geceden",
        ),
    ],
)
def test_c13_geceden_keeps_its_stem(text: str, expected: str) -> None:
    assert normalise_tr(text).startswith(expected), normalise_tr(text)


@pytest.mark.parametrize(("text", "expected"), [("gecti", "geçti"), ("geciyor", "geçiyor")])
def test_c13_the_verb_gec_is_still_restored(text: str, expected: str) -> None:
    assert normalise_tr(text) == expected


# ------------------------------------------------------------------ C3: head strike


def test_c3_the_r21_head_strike_written_by_the_son_is_told() -> None:
    assert told("ortopedi", P3_FALL).get("fall_head_strike") == "yes"


@pytest.mark.parametrize(
    "turns",
    [["dustum kafami vurdum"], ["merdivenden dustum, basimi carptim"], ["kafami duvara vurdum dun"]],
)
def test_c3_an_own_head_strike_is_told(turns: list[str]) -> None:
    assert told("ortopedi", turns).get("fall_head_strike") == "yes"


@pytest.mark.parametrize(
    "turns",
    [
        ["annem dusmus kafasini vurmus. benim de dizim agriyor"],  # not written for her: someone else's
        ["basim agriyor, ensemden basima vuruyor"],  # a pain spreading, no blow
        ["merdiven basamagina takildim"],
    ],
)
def test_c3_no_head_strike_without_an_own_blow(turns: list[str]) -> None:
    assert "fall_head_strike" not in told("ortopedi", turns)


def test_c3_the_r21_denied_head_strike_is_a_told_no() -> None:
    facts = told("ortopedi", P7_WRIST)
    assert facts.get("fall_head_strike") == "no", facts
    assert facts.get("recent_injury") == "yes", facts


def test_c3_a_head_strike_told_anywhere_wins_over_a_denial() -> None:
    facts = told("ortopedi", ["dustum kafami vurdum", "ama kafami carpmadim sandim once"])
    assert facts.get("fall_head_strike") == "yes", facts


def test_c3_no_head_strike_outside_the_packs_that_have_it() -> None:
    assert "fall_head_strike" not in told("kardiyoloji", ["dustum kafami vurdum"])


# ------------------------------------------------------------------ C8: heart failure story


def test_c8_the_r21_heart_failure_story_tells_pnd_and_weight_gain() -> None:
    facts = told("kardiyoloji", P1_HF)
    for item in ("leg_swelling", "exertional_dyspnea", "orthopnea", "hypertension"):
        assert facts.get(item) == "yes", (item, facts)
    assert facts.get("pnd") == "yes", facts
    assert facts.get("weight_gain") == "yes", facts


@pytest.mark.parametrize(
    "text",
    [
        "gece bogulur gibi uyaniyom",
        "uyanıyom bogulur gibi gece",
        "geceleri uyanıp pencereyi açıyorum",
        "gece nefes alamayip uyaniyorum",
        "gece uyaninca kalkip oturuyom",
    ],
)
def test_c8_pnd_in_any_order_within_a_sentence(text: str) -> None:
    assert told("kardiyoloji", [text]).get("pnd") == "yes"


@pytest.mark.parametrize(
    "text",
    [
        "gece rahat uyuyorum",
        "gece uyanmiyorum, bogulma yok",
        "gece uyaniyorum tuvalete",
        "bogulur gibi oluyorum",
    ],
)
def test_c8_no_pnd_without_waking_breathless_at_night(text: str) -> None:
    assert "pnd" not in told("kardiyoloji", [text])


@pytest.mark.parametrize(
    "text", ["kilo aldım", "kilom arttı son ayda", "pantolonum dar geliyor artik", "3 kilo aldim bu ay"]
)
def test_c8_weight_gain_wordings(text: str) -> None:
    assert told("kardiyoloji", [text]).get("weight_gain") == "yes"


@pytest.mark.parametrize("text", ["kilo verdim", "kilo almadım", "ayakkabim dar geliyor aksamlari"])
def test_c8_no_weight_gain_from_a_loss_a_denial_or_swollen_feet(text: str) -> None:
    assert "weight_gain" not in told("kardiyoloji", [text])


def test_c8_weight_loss_stays_its_own() -> None:
    facts = told("dahiliye", ["son 3 ayda alti kilo verdim"])
    assert facts.get("weight_loss_kg") == 6, facts
    assert "weight_loss_kg" not in told("dahiliye", ["alti kilo aldim"])


# ------------------------------------------------------------------ C3: asthma reliever failing


def test_c3_the_r21_reliever_that_does_not_help_is_told() -> None:
    assert told("gogus_hastaliklari", P4_ASTHMA[:1]).get("reliever_failing") == "yes"


def test_c3_the_reliever_every_two_hours_is_told() -> None:
    facts = told("gogus_hastaliklari", ["astımım var. ventolin kullanıyorum", "2 saatte bir sıkıyorum"])
    assert facts.get("reliever_failing") == "yes", facts


@pytest.mark.parametrize(
    "turns",
    [
        ["ventolin kullanıyorum, işe yarıyor"],
        ["ventolin kullanıyorum", "6 saatte bir sıkıyorum"],
        ["2 saatte bir öksürük krizi geliyor"],
        ["babamin ventolini ise yaramiyo"],
    ],
)
def test_c3_no_reliever_failing_without_its_words(turns: list[str]) -> None:
    assert "reliever_failing" not in told("gogus_hastaliklari", turns)


# ------------------------------------------------------------------ C3: chest pain red flags


def test_c3_the_r21_chest_story_tells_the_cold_sweat_and_the_rest_pain() -> None:
    facts = told("kardiyoloji", P8_ACS)
    assert facts.get("chest_pain_present") == "yes", facts
    assert facts.get("cp_cold_sweat") == "yes", facts
    assert facts.get("cp_rest_20min") == "yes", facts
    assert "cp_cold_sweat" in CUE_RED_FLAGS and "cp_rest_20min" in CUE_RED_FLAGS


@pytest.mark.parametrize(
    "text",
    ["gogsum agriyor yarim saattir", "göğsüm sıkışıyor 1 saattir geçmedi", "gogsumde baski var 40 dakkadir"],
)
def test_c3_a_chest_pain_of_twenty_minutes_or_more_is_the_rest_pain(text: str) -> None:
    assert told("kardiyoloji", [text]).get("cp_rest_20min") == "yes"


@pytest.mark.parametrize(
    "turns",
    [
        ["gogsum agriyor 5 dakikadir"],
        ["merdiven cikarken gogsum sikisiyor, 30 dakika surdu"],
        ["gogsum agriyor, 2 saatte bir geliyor"],
        ["nefesim daraliyor 1 saattir"],
    ],
)
def test_c3_no_rest_pain_when_short_on_exertion_or_no_chest(turns: list[str]) -> None:
    assert "cp_rest_20min" not in told("kardiyoloji", turns)


@pytest.mark.parametrize(
    "turns",
    [["soguk ter dokuyorum"], ["gogsum agriyor, soguk ter yok"], ["gogsum agriyor", "terlik giydim"]],
)
def test_c3_no_cold_sweat_without_a_told_chest_pain_or_when_denied(turns: list[str]) -> None:
    # Only ever a told "yes": a denied cold sweat is never a confident "no" on the red flag.
    assert "cp_cold_sweat" not in told("kardiyoloji", turns)


def test_c3_the_chest_red_flags_are_never_told_from_a_reply() -> None:
    assert "cp_cold_sweat" not in reply("kardiyoloji", P8_ACS[0], "age_years", "61, soguk ter de var")


# ------------------------------------------------------------------ C5: a concern beside the bleeding


def test_c5_the_r21_bleeding_beside_a_concern_word_is_the_red_flag() -> None:
    facts = told("kadin_dogum", P2_PREG)
    assert facts.get("preg_vaginal_bleeding") == "yes", facts
    assert facts.get("pregnancy") == "yes", facts


@pytest.mark.parametrize(
    "text",
    [
        "8 haftalik gebeyim, kanamam var endiseliyim",
        "8 haftalik gebeyim, dun aksamdan beri kanamam var cok korkuyorum",
    ],
)
def test_c5_concern_words_are_their_own_clause(text: str) -> None:
    assert told("kadin_dogum", [text]).get("preg_vaginal_bleeding") == "yes"


def test_c5_the_concern_is_only_the_concern_words_and_the_complaint_keeps_the_bleeding() -> None:
    assert concerns_from_narrative(P2_PREG[0]) == ["korktum cok"]
    complaint = complaint_from_narrative(P2_PREG[0])
    assert complaint is not None and "kanamam var" in complaint[0], complaint


def test_c5_a_concern_alone_stays_whole() -> None:
    assert concerns_from_narrative("bu tümör mü diye korkuyorum") == ["bu tümör mü diye korkuyorum"]


# ------------------------------------------------------------------ C11: lost details in replies


def test_c11_burning_on_passing_urine_told_in_a_reply_for_the_mother() -> None:
    facts = reply(
        "dahiliye",
        P5_CONFUSED,
        "blood_vomit_stool",
        "yok gormedik. ama asil idrar yaparken yaniyo diyo bi de atesi var 38.1 olctuk",
    )
    assert facts.get("urination_change") == "yes", facts
    # C16: the fever measured for the mother is kept.
    assert facts.get("fever_max") == 38.1 and facts.get("fever_present") == "yes", facts


def test_c11_smoking_told_in_the_illness_reply() -> None:
    assert (
        reply("kardiyoloji", P8_ACS[0], "chronic_illness", "seker var. sigara da iciyom").get("smoking")
        == "current"
    )


# ------------------------------------------------------------------ C15: the headache set's fever


def test_c15_the_r21_denied_fever_without_a_headache_is_the_general_fever() -> None:
    facts = told("gogus_hastaliklari", P4_ASTHMA)
    assert "ha_fever" not in facts, facts
    assert facts.get("fever") == "no", facts


def test_c15_a_denied_fever_beside_a_headache_is_still_the_headache_fever() -> None:
    assert told("noroloji", ["3 gundur basim agriyor, ates yok"]).get("ha_fever") == "no"


# ------------------------------------------------------------------ C16: told sex


def test_c16_a_story_for_the_mother_tells_the_sex() -> None:
    assert told("dahiliye", [P5_CONFUSED]).get("sex") == "kadin"


def test_c16_a_told_pregnancy_tells_the_sex() -> None:
    assert told("kadin_dogum", P2_PREG).get("sex") == "kadin"


@pytest.mark.parametrize(
    "turns", [P3_FALL, ["annem de seker hastasi, benim basim agriyor"], ["kizim icin yaziyorum 6 yasinda"]]
)
def test_c16_no_female_sex_from_a_father_a_mention_or_a_child(turns: list[str]) -> None:
    assert told("dahiliye", turns).get("sex") != "kadin"
