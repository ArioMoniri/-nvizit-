"""Sim review round 12 (rules only, the GPU warming all round), M1 code parts, M4 and two minor items:
what the patient told is not asked again, and what a reply says beside its answer is kept.

- M1 (i): the onset count items (``onset_{days,weeks,months}_count``) are filled from the story's own
  amount ("2 aydır" → 2 months), so "Yaklaşık kaç ay önce başladı?" is not asked again.
- M1 (ii): new contacts ("yeni deterjan ve yumuşatıcı") and thirst ("su çok içmek") are told.
- M1 (iii): a denied, non-red-flag story cue ("ateş de yok") is a told "no" (checked at the end like a
  told "yes"); never a red flag, never a hedge, a "now" or a degree ("şu an yok", "çok değil").
- M1 (iv): "kolesterol" said in a reply about past illnesses is a told ``high_cholesterol``; "ateş yok"
  to the combined fever-and-stiff-neck question is a told "no" for ``ha_fever``.
- M4: a medicine named in any reply ("tansiyon hapının adı belok") is read with the lexicon.
- minor: the chronic-illness residue keeps every clause ("şeker var" is the answer's content).
"""

from __future__ import annotations

from typing import Any

import pytest
from conftest import REPO_PACKS

from onvizit_protocols import PackRegistry
from onvizit_protocols.item_vocab import CUE_STEMS, ITEM_SYNONYMS
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import (
    cue_facts_from_narrative,
    medicine_names_from_reply,
    onset_facts_from_narrative,
    reply_facts_from_text,
    reply_residue,
)

_REPO = PackRegistry.load(REPO_PACKS)
LEX = load_lexicons()


def _specs(dept: str) -> list[dict[str, Any]]:
    pack = _REPO.pack(dept)
    return [
        {
            "item_id": i,
            "label_tr": it.label_tr,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in pack.items.items()
    ]


def _cues(text: str, dept: str, before: str = "", reply: bool = False) -> dict[str, Any]:
    return {i: v for i, v, _s, _e in cue_facts_from_narrative(text, _specs(dept), before=before, reply=reply)}


# ---------------------------------------------------------------- M1 (i) onset counts


@pytest.mark.parametrize(
    ("story", "item", "count"),
    [
        ("sag dizim. 2 aydir agriyo merdivende beter", "onset_months_count", 2),
        ("ellerimde kizariklik var, cok kasiniyo. 3 hafta oldu", "onset_weeks_count", 3),
        ("basim catliyo 5 gundur", "onset_days_count", 5),
        ("2 yıldır dizim ağrıyor", "onset_months_count", 24),
    ],
)
def test_m1_the_story_amount_fills_the_onset_count(story: str, item: str, count: int) -> None:
    found = {i: v for i, v, _s, _e in onset_facts_from_narrative(story)}
    assert found[item] == count
    pack = _REPO.pack("dahiliye")
    lo, hi = pack.items[item].min, pack.items[item].max
    assert lo is not None and hi is not None and lo <= count <= hi


def test_m1_no_count_without_a_whole_amount_in_its_own_bucket() -> None:
    assert [i for i, *_ in onset_facts_from_narrative("birkaç aydır ağrıyor")] == ["onset"]
    # "15 gündür" reads as weeks: a count in days is not the weeks count (never converted)
    found = [i for i, *_ in onset_facts_from_narrative("15 gündür ağrıyor")]
    assert not any(i.endswith("_count") for i in found), found


# ---------------------------------------------------------------- M1 (ii) cue stems


def test_m1_a_new_contact_in_the_story_is_told() -> None:
    found = _cues("yeni deterjan ve yumusatici aldiydim ondan sonra basladi galiba", "dermatoloji")
    assert found["skin_new_contact"] == ["deterjan"]
    found = _cues("nikel kupe takinca kulaklarim kizariyo, yeni bi krem de surdum", "dermatoloji")
    assert found["skin_new_contact"] == ["metal_taki", "krem_kozmetik"]
    assert "skin_new_contact" not in _cues("deterjan kullanmadim", "dermatoloji")


@pytest.mark.parametrize(
    "text", ["yok, biraz agri. ben su cok icmek asil", "cok susuyorum", "agzim kuru kuru"]
)
def test_m1_thirst_is_told(text: str) -> None:
    assert _cues(text, "dahiliye")["polydipsia"] == "yes"


@pytest.mark.parametrize("text", ["şu an ilaç içiyorum çok", "su içmiyorum pek", "suyu az içerim"])
def test_m1_thirst_needs_water_drunk_a_lot(text: str) -> None:
    assert _cues(text, "dahiliye").get("polydipsia") != "yes"


def test_m1_new_cue_stems_are_item_synonyms() -> None:
    for item_id in ("skin_new_contact", "polydipsia", "high_cholesterol"):
        assert item_id in CUE_STEMS and item_id in ITEM_SYNONYMS, item_id


# ---------------------------------------------------------------- M1 (iii) denied story cues


def test_m1_a_denied_fever_in_the_story_is_a_told_no() -> None:
    found = _cues("bi yere carpmadim ates de yok", "beyin_cerrahisi", before="basim catliyo 5 gundur")
    assert found["ha_fever"] == "no"


@pytest.mark.parametrize(
    "text",
    [
        "su an ates yok",  # now only: the question asks whether there was one
        "ates var mi bilmiyorum",  # not knowing
        "ates cok degil",  # a degree, not a denial
        "basim agriyor ates yok sanmam",  # a hedge
        "ates olcturmedim",  # not measured: unknown, never a no
    ],
)
def test_m1_a_hedged_or_partial_denial_is_never_a_told_no(text: str) -> None:
    assert "ha_fever" not in _cues(text, "beyin_cerrahisi", before="basim agriyor")


def test_m1_someone_elses_denied_fever_is_never_told() -> None:
    assert "ha_fever" not in _cues("atesi yok", "beyin_cerrahisi", before="basim agriyor")
    assert "ha_fever" not in _cues("annemin atesi yok", "beyin_cerrahisi", before="basim agriyor")


def test_m1_a_told_yes_wins_over_a_later_denial() -> None:
    found = _cues("ates var dun. bugun ates yok", "beyin_cerrahisi", before="basim agriyor")
    assert found["ha_fever"] == "yes"
    assert "ha_fever" not in _cues("ates yok", "beyin_cerrahisi", before="basim agriyor, atesim de var")


def test_m1_a_denied_red_flag_is_never_told() -> None:
    # the one-sided weakness is a red flag the cue fill names: a denial leaves it to its question
    found = _cues("elim tutmadi degil, kolum gucsuz degil", "noroloji")
    assert "sudden_one_side_weakness" not in found
    specs = [{**s, "red_flag": True} if s["item_id"] == "ha_fever" else s for s in _specs("beyin_cerrahisi")]
    assert not any(i == "ha_fever" for i, *_ in cue_facts_from_narrative("ates de yok", specs))


def test_m1_the_denial_belongs_to_the_cue_it_follows() -> None:
    found = _cues("basim agriyor ates yok", "beyin_cerrahisi")
    assert found.get("ha_fever") == "no" and "headache_present" not in found
    assert _cues("basim agrimiyor", "beyin_cerrahisi")["headache_present"] == "no"


# ---------------------------------------------------------------- M1 (iv) list-reply residue → items


def test_m1_cholesterol_in_the_heart_history_reply_is_told() -> None:
    specs = [s for s in _specs("kardiyoloji") if s["item_id"] != "heart_history"]
    found = {i: v for i, v, _ in reply_facts_from_text("tansiyon. bi de kolestrol yuksek dedi doktor", specs)}
    assert found["high_cholesterol"] == "yes"


def test_m1_no_fever_said_to_the_combined_question_is_a_told_no() -> None:
    specs = [s for s in _specs("beyin_cerrahisi") if s["item_id"] != "ha_fever_stiff_neck"]
    found = {i: v for i, v, _ in reply_facts_from_text("ates yok dedim, ensem de sert degil", specs)}
    assert found["ha_fever"] == "no"


# ---------------------------------------------------------------- M4 medicines in any reply


def test_m4_a_medicine_named_in_any_reply_is_read() -> None:
    text = "simdi yok. ha aklima geldi, tansiyon hapinin adi belok, sabah bir tane iciyrum"
    names = medicine_names_from_reply(text, LEX)
    assert [n.casefold() for n in names] == ["beloc"], names
    assert medicine_names_from_reply("yok dedum", LEX) == []
    # someone else's or a stopped medicine is never the patient's
    assert medicine_names_from_reply("annem belok iciyor", LEX) == []
    assert medicine_names_from_reply("belok iciyordum biraktim", LEX) == []


# ---------------------------------------------------------------- minor: chronic-illness residue


@pytest.mark.parametrize(
    ("text", "kept"),
    [
        ("seker var, bi de dizlerim kirecli", "seker var; bi de dizlerim kirecli"),
        ("tansiyon var, seker var", "tansiyon var; seker var"),
    ],
)
def test_minor_the_chronic_illness_residue_keeps_every_clause(text: str, kept: str) -> None:
    labels = ["Bilinen uzun süreli hastalık", "Daha önce bir doktorun size söylediği … sorununuz var mı?"]
    assert reply_residue(text, "chronic_illness", labels, "yes_no", "yes") == kept
    # a plain yes still has nothing left
    assert reply_residue("evet var", "chronic_illness", labels, "yes_no", "yes") is None


# ---------------------------------------------------------------- M4 engine: adding to an answered list


def _medicines_answered() -> Any:
    from eventlog import Log

    log = Log().start("dahiliye")
    log.answer("medicine_list", "tansiyon hapı işte, adını bilmiyorum")
    return log


def _added(fid: str, value: str, appends: bool = True) -> dict[str, Any]:
    span = [{"start": 0, "end": 5}]
    return {"fact_id": fid, "item_id": "medicine_list", "value": value, "spans": span, "appends": appends}


def test_m4_a_medicine_named_later_is_added_to_the_answered_list_once_confirmed() -> None:
    from onvizit_protocols import SessionEngine

    engine = SessionEngine(_REPO)
    log = _medicines_answered()
    merged = "tansiyon hapı işte, adını bilmiyorum, Beloc"
    log.add("facts_extracted", origin="reply", text_ref="r1", source="typed", facts=[_added("m1", merged)])
    state = engine.replay(log.events)
    pending = [f for f in state.pending_confirmations if f["item_id"] == "medicine_list"]
    assert [f["value"] for f in pending] == [merged]
    assert state.answers["medicine_list"]["value"] == "tansiyon hapı işte, adını bilmiyorum"  # P2
    log.add("fact_decided", fact_id="m1", decision="confirm")
    state = engine.replay(log.events)
    answer = state.answers["medicine_list"]
    assert answer["value"] == merged and answer["source"] != "narrative"
    assert len(answer["evidence"]) >= 2  # the answer's own evidence is kept


def test_m4_a_rejected_addition_leaves_the_answer() -> None:
    from onvizit_protocols import SessionEngine

    engine = SessionEngine(_REPO)
    log = _medicines_answered()
    facts = [_added("m1", "x, Beloc")]
    log.add("facts_extracted", origin="reply", text_ref="r1", source="typed", facts=facts)
    log.add("fact_decided", fact_id="m1", decision="reject")
    state = engine.replay(log.events)
    assert state.answers["medicine_list"]["value"] == "tansiyon hapı işte, adını bilmiyorum"


def test_m4_an_addition_needs_an_answered_free_text_item() -> None:
    from eventlog import Log

    from onvizit_protocols import SessionEngine

    engine = SessionEngine(_REPO)
    log = Log().start("dahiliye")
    log.add("facts_extracted", origin="reply", text_ref="r1", source="typed", facts=[_added("m1", "Beloc")])
    state = engine.replay(log.events)
    assert not state.pending_confirmations
    assert any(r["reason"] == "nothing_to_append" for r in state.rejected_events)
    # without the flag, an answered item is still covered
    log = _medicines_answered()
    log.add("facts_extracted", origin="reply", facts=[_added("m2", "Beloc", appends=False)])
    state = engine.replay(log.events)
    assert any(r["reason"] == "item_covered" for r in state.rejected_events)
