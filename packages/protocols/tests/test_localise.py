"""Localising a complaint told without a body site (live bug, owner 2026-12-12).

"ağrım var", "agrim var", "kızarıklık var", "şişlik var", "uyuşma var": the booth either never asked
where or assumed a site ("ağrı" read as "bağrım", the chest; a site item filled from a symptom word).
Patients often name the site only later ("dizim", "karın, biraz", "iki elimde") or in colloquial words
("gotum agriyor"). Read against the real packs (ortopedi, dermatoloji, dahiliye, noroloji,
beyin_cerrahisi) and the draft body-site table (``content/lexicon/body_sites_tr.yaml``, doctor panel)."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import item_terms, supports
from onvizit_protocols.body_sites import load_body_sites
from onvizit_protocols.decision_model import load_tables, table_terms
from onvizit_protocols.narrative_fill import (
    cue_facts_from_narrative,
    reply_facts_from_text,
    site_facts_from_text,
    site_unsupported,
)
from onvizit_protocols.understand import PREMISE_DENIED, tokens, understand

CONTENT = Path(__file__).resolve().parents[3] / "content"
REG = PackRegistry.load(CONTENT / "packs")
TABLES = load_tables(CONTENT / "decision")
SITES = load_body_sites()
DEPTS = ("ortopedi", "dermatoloji", "dahiliye", "noroloji", "beyin_cerrahisi")
VAGUE = ("ağrım var", "agrim var", "kızarıklık var", "şişlik var", "uyuşma var")


def term(dept: str, item_id: str):
    locs = [REG.localized(dept, lang) for lang in ("tr", "en", "ar", "ru")]
    t = item_terms(REG.pack(dept), item_id, locs)
    return table_terms(TABLES[dept], t) if t.red_flag and dept in TABLES else t


def specs(dept: str) -> list[dict[str, Any]]:
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in REG.pack(dept).items.items()
    ]


def filled(reading) -> dict[str, Any]:
    return {f[0]: f[1] for f in reading.facts}


# --------------------------------------------------------------------------- the table


def test_the_table_is_draft_and_never_signed_on_anyones_behalf():
    assert SITES.status == "draft" and SITES.signoff is None


@pytest.mark.parametrize(
    ("text", "site"),
    [
        ("gotum agriyor", "perianal"),
        ("kıçım ağrıyor", "buttock"),
        ("popomda şişlik", "buttock"),
        ("makatımda kaşıntı", "perianal"),
        ("kaba etimde ağrı", "buttock"),
        ("bağrım sıkışıyor", "chest"),
        ("boğrum ağrıyor", "chest_or_flank"),
        ("kafam ağrıyor", "head"),
        ("iki elimde", "hand"),
        ("dizlerim sızlıyor", "knee"),
        ("kuyruk sokumum ağrıyor", "coccyx"),
        ("apış aramda uyuşma", "perineum"),
    ],
)
def test_colloquial_and_dialect_forms_name_their_site(text, site):
    assert site in {h.code for h in SITES.sites_in(tokens(text))}


@pytest.mark.parametrize(
    "text",
    [
        "ağrım var",
        "götürdüler",
        "ayakta durunca ağrıyor",
        "başım dönüyor",
        "kafam karışık",
        "başta dedim",
        "kolay",
    ],
)
def test_look_alikes_and_symptom_words_name_no_site(text):
    assert SITES.sites_in(tokens(text)) == []


def test_a_side_is_read_for_a_limb():
    [hit] = SITES.sites_in(tokens("sağ dizim"))
    assert hit.code == "knee" and hit.sides == {"sag"}
    [hit] = SITES.sites_in(tokens("ellerim"))
    assert hit.sides == {"sag", "sol"}


# --------------------------------------------------------------------------- repro: story and reply


@pytest.mark.parametrize("dept", DEPTS)
@pytest.mark.parametrize("text", VAGUE)
def test_a_vague_complaint_fills_no_site_item_in_the_story(dept, text):
    site_items = SITES.site_items()
    cue = {i for i, *_ in cue_facts_from_narrative(text, specs(dept))}
    reading = site_facts_from_text(text, specs(dept))
    assert not (cue & site_items)
    assert not (set(filled(reading)) & site_items)
    assert reading.pending  # the site is still owed


@pytest.mark.parametrize("dept", ["ortopedi", "dahiliye", "noroloji", "dermatoloji", "beyin_cerrahisi"])
def test_pain_without_a_site_is_a_pain_now_only(dept):
    reading = site_facts_from_text("ağrım var", specs(dept))
    assert filled(reading) == {"pain_present": "yes"}
    assert reading.pending == ("pain",)


@pytest.mark.parametrize("dept", DEPTS)
@pytest.mark.parametrize("text", ["ağrım var", "agrim var", "ağrım", "kızarıklık var"])
def test_a_vague_reply_is_never_a_site_option(dept, text):
    for item_id in ("pain_sites", "pain_location"):
        if item_id in REG.pack(dept).items:
            assert understand(term(dept, item_id), text).candidates == ()


@pytest.mark.parametrize("dept", DEPTS)
def test_the_reply_reader_never_reads_agrim_as_bagrim(dept):
    # Before: "ağrım var" to "Ağrınız nerede?" offered "Göğüs" (a typo of the signed alias "bağrım").
    assert [c.value for c in understand(term(dept, "pain_sites"), "agrim var").candidates] == []


def test_ağrı_is_not_throbbing():
    features = term("noroloji", "headache_features")
    assert understand(features, "ağrım var").candidates == ()
    assert supports(features, ["throbbing"], "ağrım var") is None
    assert [c.value for c in understand(features, "zonklayarak ağrıyor").candidates] == ["throbbing"]


@pytest.mark.parametrize(
    ("item_id", "value", "quote", "dropped"),
    [
        ("pain_location", "back", "ağrım var", True),
        ("pain_location", "back", "karnım ağrıyor", True),
        ("pain_location", "back", "belim ağrıyor", False),
        ("headache_present", "yes", "ağrım var", True),
        ("headache_present", "yes", "başım ağrıyor", False),
        ("pain_sites", ["gogus"], "agrim var", True),
        ("pain_sites", ["diger"], "gotum agriyor", False),
        # Words that name neither a site nor a symptom word are left to the other guards.
        ("chest_pain_present", "yes", "merdiven çıkarken sıkışıyor", False),
        ("pain_present", "yes", "ağrım var", False),
    ],
)
def test_a_model_fact_for_a_site_item_needs_its_site(item_id, value, quote, dropped):
    assert site_unsupported(item_id, value, quote) is dropped


# --------------------------------------------------------------------------- localisation


@pytest.mark.parametrize(
    ("dept", "story", "later", "expected"),
    [
        ("ortopedi", "ağrım var", "dizim", {"pain_location": "knee"}),
        ("dahiliye", "ağrım var", "karın, biraz", {"pain_sites": ["karin"], "abdominal_pain": "yes"}),
        ("noroloji", "uyuşma var", "iki elimde", {"numbness_tingling": "yes"}),
        ("noroloji", "ağrım var", "başım", {"pain_sites": ["bas"], "headache_present": "yes"}),
        ("beyin_cerrahisi", "ağrım var", "belim", {"pain_sites": ["bel"]}),
        ("ortopedi", "şişlik var", "sağ dizimde", {"pain_location": "knee"}),
    ],
)
def test_a_site_named_later_localises_the_pending_symptom(dept, story, later, expected):
    first = site_facts_from_text(story, specs(dept))
    second = site_facts_from_text(later, specs(dept), first.pending)
    assert filled(second) == expected
    assert second.pending == ()


@pytest.mark.parametrize(
    ("dept", "story", "expected"),
    [
        ("dahiliye", "gotum agriyor", {"pain_sites": ["diger"]}),
        (
            "ortopedi",
            "gotum agriyor",
            {"pain_location": "other", "pain_sites": ["diger"]},
        ),
        ("ortopedi", "dizim ağrıyor", {"pain_location": "knee"}),
        ("ortopedi", "ağrım var, dizimde", {"pain_location": "knee"}),
        ("noroloji", "ellerim uyuşuyor", {"numbness_tingling": "yes"}),
        (
            "dahiliye",
            "karnım ağrıyor",
            {"pain_sites": ["karin"], "abdominal_pain": "yes"},
        ),
    ],
)
def test_a_site_in_the_same_story_fills_the_site_items(dept, story, expected):
    reading = site_facts_from_text(story, specs(dept))
    assert filled(reading) == expected and reading.pending == ()


def test_an_ambiguous_site_is_never_settled_silently():
    reading = site_facts_from_text("arkam ağrıyor", specs("ortopedi"))
    assert "pain_location" not in filled(reading) and reading.pending == ("pain",)
    assert ("pain", "back", "back_vague") in reading.unsettled
    # Sign-off revision 24 W6: "midem" is the abdomen (test_signoff_r24); "kursağım" is still asked.
    crop = site_facts_from_text("kursağım ağrıyor", specs("dahiliye"))
    assert "pain_sites" not in filled(crop) and crop.unsettled[0][1] == "epigastrium"


def test_boğrum_keeps_the_chest_and_is_asked_once():
    reading = site_facts_from_text("boğrum ağrıyor", specs("kardiyoloji"))
    assert filled(reading)["chest_pain_present"] == "yes"
    assert ("pain", "chest_flank", "chest_or_flank") in reading.unsettled


def test_a_denied_or_someone_elses_site_is_not_the_patients():
    assert filled(site_facts_from_text("dizim ağrımıyor", specs("ortopedi"))) == {}
    assert filled(site_facts_from_text("annemin dizi ağrıyor", specs("ortopedi"))) == {}


def test_a_correction_moves_the_site():
    told = {"pain_location": "back"}
    reading = site_facts_from_text("dizim dedim", specs("ortopedi"), (), ("pain",), told)
    assert reading.facts == (("pain_location", "knee", 0, 11, True),)
    reading = site_facts_from_text("belim değil dizim", specs("ortopedi"), (), ("pain",), told)
    assert filled(reading) == {"pain_location": "knee"} and reading.facts[0][4] is True
    # Without a correction a told site is never told again with another value.
    assert site_facts_from_text("dizim", specs("ortopedi"), (), ("pain",), told).facts == ()


def test_a_reply_that_volunteers_a_site_fills_it():
    found = {i: v for i, v, _ in reply_facts_from_text("evet, dizim ağrıyor", specs("ortopedi"))}
    assert found.get("pain_location") is None  # the cue fill is unchanged; the API adds the site fill
    reading = site_facts_from_text("evet, dizim ağrıyor", specs("ortopedi"))
    assert filled(reading)["pain_location"] == "knee"


# --------------------------------------------------------------------------- replies to location questions


@pytest.mark.parametrize(
    ("dept", "item_id", "text", "values"),
    [
        ("ortopedi", "pain_location", "dizim", ["knee"]),
        ("dahiliye", "pain_sites", "gotum", ["diger"]),
        ("dahiliye", "pain_sites", "sağ bacağım", ["sag_bacak"]),
        ("dahiliye", "pain_sites", "gotum dedim ya", ["diger"]),
        ("ortopedi", "pain_location", "arkam", []),
    ],
)
def test_a_site_reply_to_the_location_question(dept, item_id, text, values):
    found = understand(term(dept, item_id), text).candidates
    assert [c.value for c in found] == values
    assert all(c.confidence == "needs_check" for c in found)


# --------------------------------------------------------------------------- restatement (panel section 5)


def test_a_restated_complaint_is_not_a_not_understood_and_never_an_answer():
    reading = understand(term("dahiliye", "diabetes"), "dedim ya gotum agriyo diye basta")
    assert reading.intent == PREMISE_DENIED and reading.candidates == ()
    assert reading.premise is not None and reading.premise.denied is None
    assert reading.premise.said == "gotum agriyo"


@pytest.mark.parametrize(
    ("text", "value"),
    [("yok dedim ya", "no"), ("şekerim var dedim", "yes")],
)
def test_a_real_answer_with_dedim_is_still_the_answer(text, value):
    reading = understand(term("dahiliye", "diabetes"), text)
    assert reading.intent is None and [c.value for c in reading.candidates] == [value]


# ------------------------------------------------------------------ sim round 10 (C2, M1, M5, m1, m7, m8)


@pytest.mark.parametrize(
    ("text", "before", "sites"),
    [
        # Pack revision 12 (sim review r11b m1): the knee and the shoulder have sided options of their own.
        ("ağrım var. sağ dizim", "", ["sag_diz"]),
        ("sağ dizim", "ağrım var", ["sag_diz"]),
        ("göğsümün ortası", "bir de ağrı var", ["gogus"]),
        ("başım çatlıyor 5 gündür", "", ["bas"]),
        ("sol omzum ağrıyor", "", ["sol_omuz"]),
        ("sağ dirseğim ağrıyor", "", ["sag_kol"]),
    ],
)
def test_r10_pain_is_carried_to_a_later_site_only_clause_or_turn(text, before, sites):
    found = {i: v for i, v, _a, _b in cue_facts_from_narrative(text, specs("dahiliye"), before=before)}
    assert found.get("pain_sites") == sites


def test_r12_a_joint_falls_back_to_its_limb_where_the_pack_has_no_joint_option():
    """A pack whose ``pain_sites`` has no knee or shoulder option keeps the limb (round-10 M5)."""
    limbs = [
        {**c, "options": [o for o in c["options"] if not o["code"].endswith(("_diz", "_omuz"))]}
        if c["item_id"] == "pain_sites"
        else c
        for c in specs("dahiliye")
    ]
    found = {i: v for i, v, _a, _b in cue_facts_from_narrative("sağ dizim ağrıyor", limbs)}
    assert found.get("pain_sites") == ["sag_bacak"]
    found = {i: v for i, v, _a, _b in cue_facts_from_narrative("sol omzum ağrıyor", limbs)}
    assert found.get("pain_sites") == ["sol_kol"]


def test_r10_a_carried_site_is_never_read_from_a_reply_or_a_skin_crack():
    found = {
        i
        for i, *_ in cue_facts_from_narrative("sağ kolum", specs("dahiliye"), before="ağrım var", reply=True)
    }
    assert "pain_sites" not in found  # "sağ kolum" to the weakness question is not a pain site
    assert cue_facts_from_narrative("ellerimde çatlak var", specs("dahiliye")) == []


@pytest.mark.parametrize("text", ["ağrım var", "bir de ağrı var", "sızlıyor", "sancım var"])
def test_r10_a_vague_pain_is_a_told_pain_now(text):
    assert filled(site_facts_from_text(text, specs("dahiliye"))).get("pain_present") == "yes"


@pytest.mark.parametrize(
    ("text", "value"),
    [
        ("karin, biraz", "yes"),
        ("karnım biraz", "yes"),
        ("karnım", None),
        ("karnım ağrımıyor", "no"),
        ("annemin karnı biraz", None),
    ],
)
def test_r10_m7_a_site_and_biraz_to_a_site_pain_question_is_a_checked_yes(text, value):
    got = understand(term("dahiliye", "abdominal_pain"), text).candidates
    assert (got[0].value if got else None) == value
    if value == "yes":
        assert got[0].confidence == "needs_check"


def test_r10_m5_one_where_concept_and_no_pain_now_question_after_a_site():
    from onvizit_protocols.told_derivations import site_covers, told_derivations

    pack = REG.pack("ortopedi")
    base = {"screen": "question", "active_items": list(pack.items), "presented": [], "answers": {}}
    state = {**base, "answers": {"pain_location": {"value": "knee"}}}
    assert site_covers(pack, state) == [("pain_sites", ("pain_location",))]
    assert all(i != "pain_present" for i, _v, _s in told_derivations(pack, state))  # a swelling is no pain
    assert ("pain_present", "yes", "pain_sites") in told_derivations(
        pack, {**base, "answers": {"pain_sites": {"value": ["bel"]}}}
    )
    head = {**base, "answers": {"pain_sites": {"value": ["bas"]}}}
    assert site_covers(pack, head) == [("pain_location", ("pain_sites",))]
    leg = {**base, "answers": {"pain_sites": {"value": ["sag_bacak"]}}}
    assert site_covers(pack, leg) == []  # the knee, the hip … still to pin
    assert site_covers(pack, {**state, "final_check": True}) == []


def test_r10_m5_the_side_is_kept_beside_the_orthopaedic_site():
    reading = site_facts_from_text("sağ dizim ağrıyor", specs("ortopedi"))
    assert filled(reading)["pain_location"] == "knee"
    found = {i: v for i, v, _a, _b in cue_facts_from_narrative("sağ dizim ağrıyor", specs("ortopedi"))}
    assert found.get("pain_sites") == ["sag_diz"]  # pack revision 12: the knee by side


def test_r10_m1_a_vulgar_form_is_never_quoted():
    assert not SITES.speakable(tokens("gotum agriyor"))
    assert SITES.speakable(tokens("kaburgaların altı, ortası"))


def test_location_items_for_a_symptom():
    assert SITES.location_items_for(["pain"]) == {"pain_location", "pain_sites"}
    # Pack revision 12: dermatoloji's skin_sites takes a rash, redness or itch too.
    assert SITES.location_items_for(["rash"]) == {"pain_location", "skin_sites"}
