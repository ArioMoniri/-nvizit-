"""Sign-off revision 24 (2026-12-21): the round-25 reading words W1 to W6, signed word for word by the
clinical owner in the clinician role (decision 114; scratchpad r25-words-for-signoff.md). Signed by role
only (the clinician). The record is docs/review/clinical-signoff-r24-2026-12-21.md and
content/packs/SIGNOFF.md, revision 24.

* W1: "başım dönüyo / döndü / dönmesi" in the story is dizziness told (checked at the end);
* W2: "midem ağrıyo / sancı" in the story is abdominal pain told;
* W3: "dalga dalga" to the pain-frequency question is "Gelip gidiyor" (checked);
* W4: "burkuldu / incindi / sakatlandım / çarptım" (affirmed) to the recent-injury question is a checked yes;
* W5: "ağzı (da) ıslak" denies "ağzı çok kuru" in ``child_dehydration`` (a checked "no" for that part);
* W6: "mide" is the body site karın (``content/lexicon/body_sites_tr.yaml``) as a pain site.

W7 (a bare "dönüyo" after "başım kötü") is not added. No pack changed: no RED or YELLOW rule, no question,
no option and no patient-facing text. Each case replays a quoted turn of the round-25 transcripts
(scratchpad sim/runs-r25.json) or the example of the sign-off list, typed as the patient typed it."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest
from test_localise import filled, specs
from test_r9_reader import term
from test_r22_story import told_story

from onvizit_protocols import item_vocab
from onvizit_protocols.body_sites import default_body_sites_path, load_body_sites
from onvizit_protocols.medicines import load_lexicons
from onvizit_protocols.narrative_fill import site_facts_from_text
from onvizit_protocols.understand import understand

ROOT = Path(__file__).resolve().parents[3]
SIGNOFF = ROOT / "content" / "packs" / "SIGNOFF.md"
REVIEW = ROOT / "docs" / "review" / "clinical-signoff-r24-2026-12-21.md"
SECTION = "## Reader words and body-site lexicon — revision 24"
LEX = load_lexicons()
N = "needs_check"


def read(item, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text, lexicon=LEX).candidates]


# --------------------------------------------------------------------------- the record


def test_the_words_are_read_without_a_flag() -> None:
    assert not hasattr(item_vocab, "R25_WORDS_SIGNED")


def test_signoff_records_revision_24_by_role_only() -> None:
    text = SIGNOFF.read_text(encoding="utf-8")
    assert any(
        f"**Signed (revision {n}).**" in text
        for n in (24, 25, 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40, 41)
    )  # 25: the colic pain score
    row = next(line for line in text.splitlines() if line.startswith("| 24 |"))
    assert row.endswith("| The clinician (role only), 2026-12-21, decision 114 |")
    section = text[text.index(SECTION) :].split("\n## ", 1)[0]
    record = REVIEW.read_text(encoding="utf-8")
    assert "Signed by role only: the clinician" in record and "No person's name is recorded" in record
    for doc in (record, section):
        assert "ArioMoniri" not in doc
        assert "W7" in doc
    # The body-site lexicon stays a draft file; its signed W6 line is recorded with the file's hash.
    sites = load_body_sites()
    assert sites.status == "draft" and sites.signoff is None
    digest = hashlib.sha256(default_body_sites_path().read_bytes()).hexdigest()
    assert digest in section and "v0.5.0" in section


# --------------------------------------------------------------------------- W1 and W2, the story


@pytest.mark.parametrize(
    ("dept", "text", "item"),
    [
        ("noroloji", "3 gundur basim donuyo. ayaga kalkinca oluyo", "dizziness"),
        ("noroloji", "başım dönüyor", "dizziness"),
        ("noroloji", "dün akşam başım döndü", "dizziness"),
        ("noroloji", "başımın dönmesi var 2 gündür", "dizziness"),
        ("dahiliye", "1 haftadir midem agriyo, yanma gibi", "abdominal_pain"),
        ("dahiliye", "midem sancılanıyor yemekten sonra", "abdominal_pain"),
    ],
)
def test_w1_w2_the_dialect_cues_are_told_yes(dept: str, text: str, item: str) -> None:
    assert told_story(dept, [text]).get(item) == "yes", text


@pytest.mark.parametrize(
    "text",
    [
        "başım dönmüyor, sadece ağrıyor",
        "3 gundur basim kotu, donuyo. ayaga kalkinca oluyo",  # W7: the bare "dönüyo" is not added
        "eve dönüyorum, başım ağrıyor",
    ],
)
def test_w1_a_denied_or_bare_turn_is_never_dizziness_told(text: str) -> None:
    assert told_story("noroloji", [text]).get("dizziness") != "yes", text


def test_w2_a_sick_stomach_is_never_abdominal_pain() -> None:
    assert told_story("dahiliye", ["midem bulaniyo bi kere kustum"]).get("abdominal_pain") != "yes"


# --------------------------------------------------------------------------- W3, a reply


def test_w3_in_waves_is_coming_and_going() -> None:
    item = term("uroloji", "pain_frequency")
    assert read(item, "dalga dalga geliyo") == [("aralikli", N)]
    assert [v for v, _ in read(item, "dalga dalga gelmiyo, hep ayni")] == ["surekli"]
    assert read(item, "dalga dalga geliyo hep ayni") == []  # both said: asked again (revision 22 SC9)


# --------------------------------------------------------------------------- W4, a reply


@pytest.mark.parametrize(
    "text",
    [
        "yok düşmedim ki, sadece ayağım burkuldu. kafamı vurmadım",
        "düşmedim, ayağım burkuldu",
        "hayır, ayağım incindi",
        "düşmedim ama maçta sakatlandım",
        "yok düşmedim, kapıya çarptım",
        "maçta sakatlandım",
        "ayağım burkuldu",
    ],
)
def test_w4_an_affirmed_injury_verb_is_a_checked_recent_injury(text: str) -> None:
    assert read(term("ortopedi", "recent_injury"), text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text", ["burkuldu mu bilmiyorum", "ayağım burkuldu mu?", "annemin ayağı burkuldu", "yok, sakatlanmadım"]
)
def test_w4_never_a_yes_from_a_question_a_doubt_or_a_relative(text: str) -> None:
    assert "yes" not in [v for v, _ in read(term("ortopedi", "recent_injury"), text)], text


@pytest.mark.parametrize("text", ["yok düşmedim", "hayır", "yok burkulmadı da düşmedi de"])
def test_w4_a_plain_denial_is_still_a_no(text: str) -> None:
    assert [v for v, _ in read(term("ortopedi", "recent_injury"), text)] == ["no"], text


# --------------------------------------------------------------------------- W5, a reply


# Pack revision 31 (decision 134, L1 option b): the question is split. The urine said normal is now a
# full answer to `child_dehydration`; the wet-mouth reading of W5 is `child_dry_mouth`'s.
@pytest.mark.parametrize("text", ["ağzı da ıslak", "agzi da islak", "ağzı ıslak"])
def test_w5_a_wet_mouth_denies_the_dry_mouth(text: str) -> None:
    assert "yes" not in [v for v, _ in read(term("pediatri", "child_dry_mouth"), text)], text


@pytest.mark.parametrize("text", ["çişi normal, ağzı da ıslak", "cisi normal agzi da islak", "çişi normal"])
def test_w5_the_urine_said_normal_denies_the_urine_question(text: str) -> None:
    assert read(term("pediatri", "child_dehydration"), text) == [("no", N)], text


@pytest.mark.parametrize("text", ["ağzı ıslak değil", "gözü ıslak"])
def test_w5_never_a_no_without_the_part_denied(text: str) -> None:
    assert "no" not in [v for v, _ in read(term("pediatri", "child_dry_mouth"), text)], text


def test_w5_the_affirmed_part_is_still_a_yes() -> None:
    assert read(term("pediatri", "child_dehydration"), "bugün az yaptı") == [("yes", N)]
    assert read(term("pediatri", "child_dry_mouth"), "ağzı kurumuş") == [("yes", N)]


# --------------------------------------------------------------------------- W6, the body site


@pytest.mark.parametrize("text", ["midem ağrıyor", "midem agriyo", "midemde bi sancı var"])
def test_w6_the_stomach_is_the_abdomen_as_a_pain_site(text: str) -> None:
    reading = site_facts_from_text(text, specs("dahiliye"))
    assert filled(reading) == {"pain_sites": ["karin"], "abdominal_pain": "yes"}, text
    assert reading.unsettled == ()


def test_w6_the_story_of_round_25_names_the_abdomen() -> None:
    reading = site_facts_from_text("1 haftadir midem agriyo, yanma gibi", specs("dahiliye"))
    assert filled(reading)["pain_sites"] == ["karin"]


@pytest.mark.parametrize("text", ["midem bulanıyor", "midem bozuldu", "midem şişti"])
def test_w6_the_stomach_is_no_site_but_for_pain(text: str) -> None:
    assert filled(site_facts_from_text(text, specs("dahiliye"))) == {}, text


def test_w6_the_crop_is_still_asked() -> None:
    reading = site_facts_from_text("kursağım ağrıyor", specs("dahiliye"))
    assert "pain_sites" not in filled(reading) and reading.unsettled[0][1] == "epigastrium"
