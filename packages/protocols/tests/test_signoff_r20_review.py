"""Pack revision 20, the review of the build (two reviewers, 2026-12-19): the fixes that stay inside the 11
approved items. No signed cue, question, rule or number is changed here: the fetal-movement forms the signed
cues do not say are read by code (``item_vocab``: the second layer the drafts of item 1 name), an affirmative
"-mış" past never matches a negated cue stem, and the 24-hour count of item 4 reads only what the patient
does now. The sentences are the reviewers'. What needs signed content is listed as new sign-off items in
docs/review/clinical-signoff-r20-2026-12-19.md, not built."""

from __future__ import annotations

import pytest
from conftest import REPO_PACKS
from test_r9_reader import term

from onvizit_protocols.decision_model import alert_cues, load_tables, match_alerts, table_terms
from onvizit_protocols.narrative_fill import alert_fact_from_narrative, story_symptom_fact
from onvizit_protocols.normalise_tr import stem_said
from onvizit_protocols.understand import understand

TABLES = load_tables(REPO_PACKS.parent / "decision")
OBS = TABLES["kadin_dogum"]
CHEST = TABLES["gogus_hastaliklari"]
MOVEMENTS = table_terms(OBS, term("kadin_dogum", "preg_reduced_movements"))
RELIEVER = term("gogus_hastaliklari", "reliever_per_week")
FLAG = "preg_reduced_movements"


def read(item: object, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]  # type: ignore[arg-type]


def story_says(text: str) -> bool:
    """The story tells the reduced-movements flag: by the signed table cue or by the code layer."""
    signed = FLAG in match_alerts(OBS, text) and alert_fact_from_narrative(text, FLAG, alert_cues(OBS, FLAG))
    return bool(signed) or story_symptom_fact(text, FLAG) is not None


# --- item 1, the movement row: the forms the signed present-tense cues do not say


@pytest.mark.parametrize(
    "text",
    [
        "hamileyim. bebek sabahtan beri hiç hareket etmedi",
        "34 haftalık hamileyim, bebek dünden beri hiç kıpırdamadı",
        "bebek bugün hiç oynamadı",
        "bebek bugun hic tekme atmadi",
        "hamileyim bebeğin hareketleri çok azaldı",
        "bebek kımıldamıyor",
        "hamileyim, bebekte hareket yok",
        "bebek hareketlerinde azalma var",
        "bebeğin hareketleri azalmış",
        "bebeği hissetmiyorum",
        "bebek hareket etmez oldu",
        "bebeğim hareketsiz",
        "bebek az kıpırdıyor",
        # The two past forms the old stems "bebek kipirda" and "bebegim hareket" closed the story on.
        "bebek kıpırdamadı",
        "bebeğim hareket etmedi",
        # The round-23 sentences still tell it.
        "hamileyim. sabahtan beri bebek kipirdamiyo",
        "bebegim hic hareket etmiyor",
        "bebek oynamiyo",
        "bebek tekme atmiyo",
        "bebek hareketleri azaldi",
        "bebegimin hareketini hissetmiyorum",
    ],
)
def test_item_1_a_baby_that_does_not_move_is_told_in_every_tense(text: str) -> None:
    assert story_says(text), text


@pytest.mark.parametrize(
    "text",
    [
        # The affirmative "-mış" past is no negated stem ("oynami" + "s", "etmi" + "sti").
        "hamileyim. bebek sabah hareket etmişti, kontrol için geldim",
        "hamileyim, bebek bugün çok oynamış",
        "spiralim yerinden oynamış galiba",
        "bebek dün gece çok tekme atmıştı",
        # The tested "no alert" sentences of the approved item.
        "bebeğim hareket ediyor",
        "bebegim hareket ediyor iyi",
        "bebek kipirdiyor",
        "bebegin hareketleri azalmadi",
        "bebek kipirdamiyo degil",
        "bebek hareketlerinde azalma yok",
        # The code layer needs the baby or the pregnancy in the words, and reads no first person.
        "dizim ağrıyor, hareketlerim çok azaldı",
        "hamileyim, belim tutuldu yerimden kıpırdamadım",
        "bebeğim hareket etmiyor mu diye korkuyorum",
    ],
)
def test_item_1_a_moving_baby_is_not_told(text: str) -> None:
    assert not story_says(text), text


def test_item_1_the_mis_past_matches_no_negated_stem_of_any_table() -> None:
    assert match_alerts(OBS, "bebek bugün çok oynamış") == ()
    assert match_alerts(OBS, "bebek sabah hareket etmişti") == ()
    assert match_alerts(CHEST, "sprey işe yaramıştı") == ()
    assert match_alerts(CHEST, "ventolin fayda etmişti") == ()
    # The negated forms are the cue, in every person and tense the stem starts.
    assert FLAG in match_alerts(OBS, "bebek oynamıyor")
    assert FLAG in match_alerts(OBS, "bebek hiç hareket etmiyo")
    assert "reliever_failing" in match_alerts(CHEST, "sprey işe yaramıyor")
    # A noun that only ends like such a stem keeps matching ("lösemisi var": stem "losemi").
    assert stem_said("losemisi", "losemi") and stem_said("aritmisi", "aritmi")
    assert not stem_said("oynamis", "oynami") and not stem_said("etmisti", "etmi")
    assert not stem_said("yaramislar", "yarami") and stem_said("oynamiyo", "oynami")


# --- item 1, the reply reader


@pytest.mark.parametrize(
    "text",
    [
        "kımıldamıyor",
        "yok kımıldamıyor",
        "hissetmiyorum",
        "hayır hissetmiyorum",
        "hissetmedim bugün",
        "hayır durdu tamamen",
        "azalmadı durdu",
        "yok azaldı",
        "yok az kıpırdıyor",
        "azalmak ne hic kipirdamiyo diyorum sabahtan beri",
        "hic kipirdamiyo",
        "bebek hic oynamiyo",
        "evet hic kipirdamiyo",
    ],
)
def test_item_1_a_reply_that_says_the_baby_moves_less_is_never_a_no(text: str) -> None:
    assert read(MOVEMENTS, text) == [("yes", "needs_check")], text


@pytest.mark.parametrize(
    "text",
    ["hareketi azaldı mı bilmiyorum ama bugün hissetmedim", "oynuyor ama eskisi gibi değil"],
)
def test_item_1_an_unsure_reply_is_never_a_no(text: str) -> None:
    got = read(MOVEMENTS, text)
    assert all(value != "no" for value, _ in got), (text, got)
    assert all(conf == "needs_check" for _, conf in got), (text, got)


@pytest.mark.parametrize(
    "text",
    [
        "yok sabah hareket etmişti",
        "azalmadı, normal oynuyor",
        "yok iyi hareket ediyor",
        "yok, hareket ediyor",
        "hayır azalmadı",
        "hareketlerinde azalma yok",
    ],
)
def test_item_1_a_moving_baby_is_a_no(text: str) -> None:
    assert [value for value, _ in read(MOVEMENTS, text)] == ["no"], text


def test_item_1_the_mis_past_after_a_no_is_never_a_yes() -> None:
    assert all(v != "yes" for v, _ in read(MOVEMENTS, "yok, az önce tekme atmıştı"))
    assert all(v != "yes" for v, _ in read(MOVEMENTS, "yok sabah hareket etmişti"))


# --- item 4: the 24-hour count reads only what the patient does now


def told(text: str) -> dict[str, object]:
    from test_r22_story import told_story

    return told_story("gogus_hastaliklari", [text], pediatric=False)


@pytest.mark.parametrize(
    "text",
    [
        "astımım var. doktor ventolini 2 saatte bir sık dedi ama ben günde 2 kez sıkıyorum",
        "astımım var. geçen sene krizde 2 saatte bir ventolin sıkıyordum, şimdi iyiyim",
        "astımım var. kötüleşirsem 2 saatte bir ventolin sıkarım",
        "astımım var. ventolin sıkınca 2 saatte bir rahatlıyorum",
    ],
)
def test_item_4_a_reported_past_or_conditional_rate_is_not_told(text: str) -> None:
    found = told(text)
    assert found.get("reliever_per_week") != 84, found
    assert found.get("reliever_failing") != "yes", found


def test_item_4_the_use_said_beside_a_reported_rate_is_kept() -> None:
    text = "astımım var. doktor ventolini 2 saatte bir sık dedi ama ben günde 2 kez sıkıyorum"
    assert told(text).get("reliever_per_week") == 14


@pytest.mark.parametrize(
    ("text", "count"),
    [
        ("astımım var. 2 saatte bir ventolin cekiyorum", 84),  # round-23 P3
        ("ventolini 2 saatte bi sikiyorum", 84),
        ("ventolini 4 saatte bir sikiyorum", 42),
        ("ventolini gunde 2 kez sikiyorum", 14),
        ("ventolini haftada 3 kere sikiyorum", 3),
        # A range is read on its frequent end, as a count is on its higher one.
        ("ventolini 2-3 saatte bir sıkıyorum", 84),
        ("ventolini 2 3 saatte bir sikiyorum", 84),
        ("ventolini 3-4 saatte bir sikiyorum", 56),
    ],
)
def test_item_4_the_use_now_is_counted_over_24_hours(text: str, count: int) -> None:
    assert told(text).get("reliever_per_week") == count


def test_item_4_now_and_then_is_no_count() -> None:
    assert told("ventolini ara sıra sıkıyorum").get("reliever_per_week") is None


@pytest.mark.parametrize(
    ("text", "value"),
    [("2-3 saatte bir", 84), ("2 3 saatte bir", 84), ("3-4 saatte bir", 56), ("2 saatte bir", 84)],
)
def test_item_4_the_reply_reader_takes_the_frequent_end_of_a_range(text: str, value: int) -> None:
    got = read(RELIEVER, text)
    assert got and got[0] == (value, "needs_check"), got


@pytest.mark.parametrize("text", ["ventolin 2 saatte geçiyor etkisi", "2 saatte etkisi bitiyor"])
def test_item_4_hours_without_bir_are_no_rate(text: str) -> None:
    """ "2 saatte geçiyor" says how long the effect lasts, not how often the reliever is used."""
    assert read(RELIEVER, text) == [], read(RELIEVER, text)  # neither 84 nor "2 uses a week": asked again


@pytest.mark.parametrize(
    ("text", "value"), [("günde 2 kez", 14), ("haftada 3", 3), ("her saat", 100), ("her 2 saatte", 84)]
)
def test_item_4_the_other_rates_read_as_before(text: str, value: int) -> None:
    got = read(RELIEVER, text)
    assert got and got[0][0] == value, got


# --- the records


@pytest.mark.parametrize("language", ["en", "ar", "ru"])
def test_the_translated_phrase_files_carry_the_date_of_their_newest_signed_phrases(language: str) -> None:
    """Three phrases signed 2026-12-19 were added to each file: its ``signoff.at`` is that date (the form of
    revision 10, which moved it with ``told_confirm``)."""
    import yaml

    doc = yaml.safe_load((REPO_PACKS.parent / "phrases" / f"ui_phrases_{language}.yaml").read_text("utf-8"))
    ids = {p["id"] for p in doc["phrases"]}
    assert {"red_core_bridge", "confirm_absent_ending", "confirm_present_ending"} <= ids
    assert doc["signoff"]["at"] == "2026-12-19" and doc["draft"] is False


def test_the_record_states_what_is_partly_built_and_claims_no_owner_read_through() -> None:
    root = REPO_PACKS.parent.parent
    record = (root / "docs" / "review" / "clinical-signoff-r20-2026-12-19.md").read_text(encoding="utf-8")
    signoff = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    for doc in (record, signoff):
        assert "all 11 built" not in doc and "All 11 items built" not in doc
        assert "owner check found" not in doc and "the owner check marked" not in doc
        assert "one question beyond the six" not in doc
    assert "items 5, 6 and 10 partly built" in signoff
    rows = {ln.split("|")[1].strip(): ln for ln in record.splitlines() if ln.startswith("| ")}
    for n in ("5", "6", "10"):
        assert "| Partly built" in rows[n], n
    for n in ("N1", "N2", "N3", "N4"):
        assert f"**{n}." in record, n
    contracts = root / "docs" / "contracts"
    for name in ("api.md", "safety-properties.md"):
        text = (contracts / name).read_text(encoding="utf-8")
        assert "beyond that limit" not in text and "or the six\n   are reached" not in text
