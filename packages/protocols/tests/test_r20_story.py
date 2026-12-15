"""Simulation round 20 (rules only): what a story tells the rules-only reader. Each case replays a quoted
story turn of the round-20 transcripts (typed as the patient typed it), against the real packs.

- C1: "kanamam var" (my bleeding) is a possessive noun, never the negated verb "-mam": a pregnancy told
  and "bu sabahtan beri kanamam var" tell ``preg_vaginal_bleeding``; "kanamadı", "kanamam yok" do not.
- C2: orthopnoea told in the story ("3 yastıkla yatıyom düz yatamıyom") is ``orthopnea``; a breathless
  clause on the stairs names no chest pain (``alert_without_symptom``: the decision-table alert cue alone
  does not close the story).
- C7: an adult relative's story ("annem için yazıyorum", "babam için yazıyorum") is a proxy story: the
  reported fall ("düşmüş") is the patient's recent injury, the relative's age is the patient's and the
  fever measured for them is structured.
- C8: a headache that bursts on coughing (``ha_valsalva``) and starts on waking (``ha_morning_worse``).
- C9: the belly story opens without "karın": "göbeğimin etrafı ağrımaya başladı, şimdi sağ alt tarafa kaydı".
- C11: "midem de biraz bulanıyo" is the urology nausea item.
- Flow: "bayılmadı" is a told "no" for the faint before the fall; "tansiyon" named in the reply to the
  illness list is a told high blood pressure; "prostat" is a long-term illness; "kusmadım" in a belly
  story is a told "no" vomiting.
"""

from __future__ import annotations

from typing import Any

import pytest
from test_r14_facts import _specs

from onvizit_protocols.narrative_fill import (
    _denied,
    age_from_narrative,
    alert_without_symptom,
    cue_facts_from_narrative,
    proxy_story,
    reply_facts_from_text,
)


def told(dept: str, turns: list[str], pediatric: bool = False) -> dict[str, Any]:
    out: dict[str, Any] = {}
    before = ""
    for text in turns:
        for item, value, *_ in cue_facts_from_narrative(text, _specs(dept), pediatric, before):
            out.setdefault(item, value)
        before = f"{before}\n{text}"
    return out


def proxy_told(dept: str, turns: list[str]) -> dict[str, Any]:
    """As the API reads a story: a proxy story (``proxy_story``) is read like a child's (pediatric)."""
    return told(dept, turns, pediatric=proxy_story("\n".join(turns)))


P_PREG = [
    "7 haftalik gebeyim, bu sabahtan beri kanamam var kirmizi kirmizi, pıhtı da geliyo",
    "karnim da kasiliyo regl sancisi gibi ama daha kotu. ayaga kalkinca basim donuyo",
]
P_HF = [
    "merhaba kızım. bi ay buçuktur ayak bileklerim sisiyo aksamlari ayakkabiyi zor giyiyom. "
    "merdiven cikarken de nefesim kesiliyo",
    "geceleri de 3 yastikla yatiyom duz yatamiyom. bazen gece bogulur gibi uyaniyom, kalkip pencereyi aciyom",
]
P_FALL = [
    "merhaba annem icin yaziyorum, annem 83 yasinda. bu sabah mutfakta dusmus, sol bilegi cok agriyor "
    "sislik var",
    "kalp ritim bozuklugu var o yuzden kumadin kullaniyor. bayilmadi, ayagi kaymis galiba",
]
P_CONFUSED = [
    "merhaba babam icin yaziyorum, 85 yasinda. iki gundur bi tuhaf, kafasi karisik, bazen torunlarini "
    "tanimiyo",
    "bide cok sik tuvalete gidiyo, cis yapmaya. atesini olctuk 37.9 cikti",
    "sekeri var bide prostat. glifor kullaniyo bide prostat ilaci",
]
P_ICP = [
    "merhaba hocam 3 haftadir basim agriyo. sabahlari uyaninca basliyo hemen, gittikce artiyo valla "
    "her hafta daha kotu",
    "oksurunce de bi patliyo sanki kafam, daha cok vuruyo. iki sefer de sabah kustum",
]
P_APPY = [
    "merhaba, dun gece gobegimin etrafi agrimaya basladi, simdi sag alt tarafa kaydi gibi",
    "yururken daha cok aciyo. bu sabah 2 kere kustum, hic istahim yok",
]
P_PYELO = [
    "5 gundur idrar yaparken yaniyor surekli tuvalete gidiyorum az az geliyor",
    "dunden beri de atesim cikti 39a cikti titreme geliyor, sag tarafim belimin oralari agriyor",
    "midem de biraz bulaniyo, halsizim cok",
]


# ------------------------------------------------------------------ C1: "kanamam" is my bleeding


def test_c1_the_r20_pregnancy_bleeding_turn_tells_the_red_flag() -> None:
    facts = told("kadin_dogum", P_PREG[:1])
    assert facts.get("preg_vaginal_bleeding") == "yes", facts
    assert facts.get("pregnancy") == "yes", facts


@pytest.mark.parametrize(
    "turns",
    [
        ["7 haftalik gebeyim, kanamam oluyor"],
        ["7 haftalik gebeyim", "bu sabah kanamam var"],
        ["7 haftalik gebeyim, pıhtı geliyor"],
        ["hamileyim. dunden beri kanamam var"],
    ],
)
def test_c1_possessive_bleeding_wordings(turns: list[str]) -> None:
    assert told("kadin_dogum", turns).get("preg_vaginal_bleeding") == "yes"


@pytest.mark.parametrize(
    "turns",
    [
        ["7 haftalik gebeyim, kanamadi"],
        ["7 haftalik gebeyim, kanamam yok"],
        ["7 haftalik gebeyim, kanama falan olmadi"],
        ["7 haftalik gebeyim. burnum kanamam var gibi"],
    ],
)
def test_c1_no_pregnancy_bleeding_when_denied_or_elsewhere(turns: list[str]) -> None:
    assert told("kadin_dogum", turns).get("preg_vaginal_bleeding") != "yes"


@pytest.mark.parametrize(
    ("words", "denied"),
    [
        (["bu", "sabahtan", "beri", "kanamam", "var", "kirmizi", "kirmizi"], False),
        (["kanamam", "oluyor"], False),
        (["kanamam", "yok"], True),
        (["kanamadi"], True),
        (["hic", "kanamam"], True),
        (["icmiyorum"], True),  # a real negated verb stays one
    ],
)
def test_c1_denied_reads_the_possessive_noun(words: list[str], denied: bool) -> None:
    assert _denied(words) is denied


# ------------------------------------------------------------------ C2: heart failure story


def test_c2_orthopnoea_told_in_the_story() -> None:
    facts = told("kardiyoloji", P_HF)
    assert facts.get("orthopnea") == "yes", facts
    assert facts.get("leg_swelling") == "yes" and facts.get("exertional_dyspnea") == "yes", facts


@pytest.mark.parametrize(
    "text",
    [
        "geceleri iki yastikla yatiyom",
        "duz yatamiyorum nefesim daraliyo",
        "3 yastıkla yatıyorum",
        "yuksek yastikla yatiyom",
    ],
)
def test_c2_orthopnoea_wordings(text: str) -> None:
    assert told("kardiyoloji", ["ayaklarim sisiyo", text]).get("orthopnea") == "yes"


@pytest.mark.parametrize(
    "text", ["tek yastikla yatiyom", "duz yatabiliyorum", "yastik yorgan aldim", "esim duz yatamiyor"]
)
def test_c2_no_orthopnoea_without_its_words(text: str) -> None:
    assert told("kardiyoloji", [text]).get("orthopnea") != "yes"


def test_c2_orthopnoea_only_where_the_pack_has_it() -> None:
    assert "orthopnea" not in told("noroloji", P_HF)


def test_c2_a_breathless_clause_names_no_chest_pain() -> None:
    # The kardiyoloji alert cue "nefesim kesil" (chest_pain_present) alone: no chest pain named.
    assert alert_without_symptom("chest_pain_present", P_HF[0], "")
    assert not alert_without_symptom("chest_pain_present", "gogsum sikisiyo, nefesim kesiliyo", "")
    assert not alert_without_symptom("chest_pain_present", "nefesim kesiliyo", "gogsum agriyo 2 gundur")
    assert alert_without_symptom("chest_pain_present", "gogsum agrimiyo ama nefesim kesiliyo", "")
    # Other alerts are left alone (the table cue is the red flag's own words).
    assert not alert_without_symptom("blood_vomit_stool", "dışkım kömür gibi kapkaraydı", "")


# ------------------------------------------------------------------ C7: adult proxy stories


@pytest.mark.parametrize(
    "text",
    [
        "merhaba annem icin yaziyorum, annem 83 yasinda",
        "merhaba babam icin yaziyorum, 85 yasinda",
        "esim adina yaziyorum",
        "dedem icin soruyorum",
        "kayinvalidem icin geldik",
        "oglum icin yaziyorum 16 yasinda",  # the r18 child proxy is kept
    ],
)
def test_c7_proxy_story_for_relatives(text: str) -> None:
    assert proxy_story(text)


@pytest.mark.parametrize(
    "text", ["annem de seker hastasi", "babam icin endiseleniyorum, kalp krizi gecirdi", "merhaba annecim"]
)
def test_c7_no_proxy_without_writing_for_them(text: str) -> None:
    assert not proxy_story(text)


def test_c7_the_fall_written_by_the_daughter_is_the_patients_injury() -> None:
    facts = proxy_told("ortopedi", P_FALL)
    assert facts.get("recent_injury") == "yes", facts
    assert facts.get("fall_fainted") == "no", facts


def test_c7_the_relatives_age_is_the_patients_in_a_proxy_story() -> None:
    assert age_from_narrative(P_FALL[0], 0, 120, pediatric=proxy_story(P_FALL[0]))[0] == 83  # type: ignore[index]


def test_c7_the_fever_measured_for_the_father_is_structured() -> None:
    facts = proxy_told("dahiliye", P_CONFUSED)
    assert facts.get("fever_present") == "yes" and facts.get("fever_max") == 37.9, facts


def test_c7_outside_a_proxy_story_a_relatives_fall_is_not_the_patients() -> None:
    facts = told("ortopedi", ["annem dusmus, sol bilegi agriyor", "benim de dizim agriyo"])
    assert "recent_injury" not in facts, facts


@pytest.mark.parametrize(
    "text",
    ["bu sabah mutfakta dustum, sol bilegim agriyor", "merdivenden kaydim dustum", "dizimi masaya carptim"],
)
def test_c7_an_own_fall_is_a_recent_injury(text: str) -> None:
    assert told("ortopedi", [text]).get("recent_injury") == "yes"


@pytest.mark.parametrize(
    "text",
    [
        "ateşim düştü",
        "tansiyonum dustu",
        "elimden bardak dustu dizim agriyo",
        "dusmedim, kendiliginden agriyo",
    ],
)
def test_c7_no_injury_without_a_fall(text: str) -> None:
    assert told("ortopedi", [text]).get("recent_injury") != "yes"


# ------------------------------------------------------------------ C8: raised-pressure headache stems


def test_c8_valsalva_and_morning_headache_from_the_r20_story() -> None:
    facts = told("noroloji", P_ICP)
    assert facts.get("ha_valsalva") == "yes", facts
    assert facts.get("ha_morning_worse") == "yes", facts


@pytest.mark.parametrize(
    "turns",
    [
        ["belim agriyo", "oksurunce de bi patliyo sanki"],  # no headache told
        ["basim agriyo", "oksurunce gecmiyo"],
        ["basim agriyo", "oksurunce artmiyo"],
    ],
)
def test_c8_no_valsalva_without_its_words_or_a_headache(turns: list[str]) -> None:
    assert told("noroloji", turns).get("ha_valsalva") != "yes"


@pytest.mark.parametrize(
    "turns",
    [
        ["basim agriyo", "sabahlari uyaninca gecmis oluyo"],
        ["belim agriyo", "sabahlari uyaninca basliyo"],
        ["basim agriyo", "sabahlari uyaninca baslamiyo"],
    ],
)
def test_c8_no_morning_headache_without_its_words_or_a_headache(turns: list[str]) -> None:
    assert told("noroloji", turns).get("ha_morning_worse") != "yes"


# ------------------------------------------------------------------ C9: the belly without "karın"


def test_c9_navel_pain_moved_to_the_lower_right_without_karin() -> None:
    facts = told("genel_cerrahi", P_APPY)
    assert facts.get("abd_migration") == "yes", facts
    assert facts.get("abd_location") == ["sag_alt"], facts
    assert facts.get("abd_vomiting") == "yes", facts


def test_c9_the_lower_right_with_pain_alone_is_the_site() -> None:
    assert told("genel_cerrahi", ["sag alt tarafim agriyo"]).get("abd_location") == ["sag_alt"]


@pytest.mark.parametrize(
    "turns", [["sol alt disim agriyo"], ["sag alt bacagim agriyo"], ["gobegimin etrafi kasiniyo"]]
)
def test_c9_no_belly_gate_outside_the_belly(turns: list[str]) -> None:
    assert "abd_location" not in told("genel_cerrahi", turns)


# ------------------------------------------------------------------ C11: urology nausea


def test_c11_urology_nausea_from_the_story() -> None:
    assert told("uroloji", P_PYELO).get("uro_nausea") == "yes"


@pytest.mark.parametrize("text", ["idrarim bulanik geliyo", "midem bulanmiyor", "esimin midesi bulaniyo"])
def test_c11_no_nausea_from_cloudy_urine_or_a_denial(text: str) -> None:
    assert told("uroloji", [text]).get("uro_nausea") != "yes"


# ------------------------------------------------------------------ flow and minor


def test_flow_bayilmadim_is_a_told_no_for_the_faint_before_the_fall() -> None:
    assert told("ortopedi", ["merdivenden dustum, bayilmadim ayagim kaydi"]).get("fall_fainted") == "no"


@pytest.mark.parametrize(
    "turns",
    [
        ["merdivenden dustum, bayilmadim ama basim dondu"],
        ["merdivenden dustum, basim donuyordu", "bayilmadim"],
        ["merdivenden dustum, bayildim mi bilmiyorum"],
    ],
)
def test_flow_no_told_no_for_the_faint_beside_dizziness_or_a_hedge(turns: list[str]) -> None:
    assert told("ortopedi", turns).get("fall_fainted") != "no"


def _reply(dept: str, answered: str, text: str) -> dict[str, Any]:
    specs = [s for s in _specs(dept) if s["item_id"] != answered]
    return {i: v for i, v, _ in reply_facts_from_text(text, specs, False, "", None, answered)}


def test_flow_tansiyon_in_the_illness_list_reply_is_a_high_blood_pressure() -> None:
    got = _reply("ortopedi", "chronic_illness_list", "kalp ritim bozuklugu iste, bir de tansiyon")
    assert got.get("hypertension") == "yes", got


@pytest.mark.parametrize("text", ["tansiyonum dusuk", "tansiyon yok, kalp ritim bozuklugu", "dusuk tansiyon"])
def test_flow_no_high_blood_pressure_from_a_low_or_denied_tansiyon(text: str) -> None:
    assert _reply("ortopedi", "chronic_illness_list", text).get("hypertension") != "yes"


def test_minor_prostat_is_a_long_term_illness_in_the_list() -> None:
    facts = proxy_told("dahiliye", P_CONFUSED)
    assert facts.get("chronic_illness") == "yes", facts
    assert "prostat" in str(facts.get("chronic_illness_list") or "").lower(), facts


def test_minor_kusmadim_in_a_belly_story_is_a_told_no_vomiting() -> None:
    facts = told("genel_cerrahi", ["karnim agriyo sag altta", "midem bulaniyo ama kusmadim"])
    assert facts.get("abd_vomiting") == "no", facts


def test_minor_a_vomiting_told_anywhere_wins_over_kusmadim() -> None:
    facts = told("genel_cerrahi", ["karnim agriyo, dun kustum", "bugun kusmadim"])
    assert facts.get("abd_vomiting") == "yes", facts
