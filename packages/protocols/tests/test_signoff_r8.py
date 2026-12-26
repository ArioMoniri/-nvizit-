"""Pack revision 8 (content/packs/SIGNOFF.md): the round-4 clinical sign-off
(docs/review/clinical-signoff-r4-2026-12-11.md). The pharmacist, the clinician and Vivax Teknoloji signed
every row as its "Evidence favours" option. Built here are the rows whose favoured option, with the row's
proposed text, fully determines the item: text and translations, shape, tier, and rule or no rule.

- B2 ``cp_duration``: "Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?", ``number``, unit
  ``dakika``, 0 to 1440, T1, module ``chest_pain``, no rule.
- C4 ``pain_sites`` options ``sag_ayak`` "Sağ ayak" and ``sol_ayak`` "Sol ayak" (the favoured "two
  options"), with the code-side mapping of a foot said with its side.
- A14 (a) is staff text only (``staff_view.handoff``); its test is in services/api.

Every other row is open or decided "keep as today"; nothing here changes a triage rule, a red flag, a
decision table or the lexicon.
"""

from __future__ import annotations

import re
from typing import Any

import pytest
import yaml
from conftest import REPO_PACKS
from test_signoff_r33 import R38_TABLE_VERSIONS
from test_signoff_r33 import TABLE_VERSIONS as R33_TABLE_VERSIONS

from onvizit_protocols import PackRegistry
from onvizit_protocols.answer_support import item_terms
from onvizit_protocols.edit_reading import read_choice_edit
from onvizit_protocols.narrative_fill import cue_facts_from_narrative
from onvizit_protocols.understand import understand

ROOT = REPO_PACKS.parents[1]
C, N = "confident", "needs_check"


@pytest.fixture(scope="module")
def repo() -> PackRegistry:
    return PackRegistry.load(REPO_PACKS)


def texts(repo: PackRegistry, dept: str, lang: str, item_id: str) -> dict[str, Any]:
    loc = repo.localized(dept, lang)
    return {
        "text": loc.clips[f"item:{item_id}:text"].text,
        "label": loc.labels[item_id],
        "unit": loc.units.get(item_id),
        "options": loc.options[item_id],
    }


def _rule_items(node: Any) -> set[str]:
    if isinstance(node, dict):
        found = {node["item"]} if isinstance(node.get("item"), str) else set()
        for v in node.values():
            found |= _rule_items(v)
        return found
    if isinstance(node, list):
        return set().union(*(_rule_items(v) for v in node)) if node else set()
    return set()


# --------------------------------------------------------------------------- B2: cp_duration

B2_TEXT = {
    "tr": "Göğüs ağrınız geldiğinde genellikle kaç dakika sürüyor?",
    "en": "When your chest pain comes, how many minutes does it usually last?",
    "ar": "عندما يأتي ألم الصدر، كم دقيقة يستمر عادةً؟",
    "ru": "Когда начинается боль в груди, сколько минут она обычно длится?",
}
B2_LABEL = {
    "tr": "Göğüs ağrısının süresi",
    "en": "How long the chest pain lasts",
    "ar": "مدة ألم الصدر",
    "ru": "Сколько длится боль в груди",
}
# The unit word of each language, as the signed question text itself says it.
B2_UNIT = {"tr": "dakika", "en": "minutes", "ar": "دقيقة", "ru": "минут"}


@pytest.mark.parametrize("lang", ["tr", "en", "ar", "ru"])
def test_b2_cp_duration_texts(repo: PackRegistry, lang: str) -> None:
    got = texts(repo, "kardiyoloji", lang, "cp_duration")
    assert got["text"] == B2_TEXT[lang]
    assert got["label"] == B2_LABEL[lang]
    assert got["unit"] == B2_UNIT[lang]
    assert B2_UNIT[lang] in B2_TEXT[lang]


def test_b2_cp_duration_shape_tier_and_module(repo: PackRegistry) -> None:
    item = repo.pack("kardiyoloji").items["cp_duration"]
    # Revision 11, shorten the core: optional, asked by the hidden DDx inside the question budget.
    assert item.kind == "number" and item.tier == "T2"
    assert item.module == "chest_pain" and item.section == "details"
    assert item.unit is not None and item.unit.code == "dakika"
    assert (item.min, item.max) == (0, 1440)
    assert not item.red_flag and item.derived_from is None


def test_b2_no_rule_reads_cp_duration() -> None:
    raw = yaml.safe_load((REPO_PACKS / "kardiyoloji.yaml").read_text(encoding="utf-8"))
    read = _rule_items(raw.get("red_rules")) | _rule_items(raw.get("yellow_rules"))
    assert "cp_duration" not in read
    assert "cp_duration" not in _rule_items(raw.get("triggers"))


def test_b2_only_kardiyoloji_asks_it(repo: PackRegistry) -> None:
    for d in repo.departments():
        assert ("cp_duration" in repo.pack(d.code).items) == (d.code == "kardiyoloji"), d.code


def _duration_terms(repo: PackRegistry):
    locs = [repo.localized("kardiyoloji", lang) for lang in ("tr", "en", "ar", "ru")]
    return item_terms(repo.pack("kardiyoloji"), "cp_duration", locs)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5 dakika", [(5, C)]),
        ("bes dakkada", [(5, C)]),  # r6 P1's own words
        ("durunca geciyi bes dakkada", [(5, C)]),
        ("on beş dakika kadar", [(15, C)]),
        ("20 dk", [(20, C)]),
        ("iki üç dakika", [(3, N), (2, N)]),  # r11b C1: a range's upper end first
        # A duration said in hours is never read as that many minutes ("yarım" is not 0.5 minutes).
        ("yarım saat", [(30, N)]),
        ("bir saat kadar", [(60, N)]),
        ("1-2 saat", [(60, N), (120, N)]),
        # Days are out of the item's bounds: nothing, never "2 minutes".
        ("2 gün sürüyor", []),
        ("bilmiyorum", [("unknown", C)]),
    ],
)
def test_b2_minutes_reader(repo: PackRegistry, text: str, expected: list[tuple[object, str]]) -> None:
    got = [(c.value, c.confidence) for c in understand(_duration_terms(repo), text).candidates]
    assert got == expected


def test_b2_this_morning_is_no_minute_count(repo: PackRegistry) -> None:
    """ "bu sabah" says when, not how long: never 0 minutes."""
    got = [c.value for c in understand(_duration_terms(repo), "bu sabah").candidates]
    assert 0 not in got


# --------------------------------------------------------------------------- C4: foot options

C4_OPTIONS = {
    "tr": {"sag_ayak": "Sağ ayak", "sol_ayak": "Sol ayak"},
    "en": {"sag_ayak": "Right foot", "sol_ayak": "Left foot"},
    "ar": {"sag_ayak": "القدم اليمنى", "sol_ayak": "القدم اليسرى"},
    "ru": {"sag_ayak": "Правая стопа", "sol_ayak": "Левая стопа"},
}


@pytest.mark.parametrize("lang", ["tr", "en", "ar", "ru"])
def test_c4_foot_options_texts(repo: PackRegistry, lang: str) -> None:
    for dept in ("genel", "ortopedi", "kardiyoloji"):
        options = texts(repo, dept, lang, "pain_sites")["options"]
        for code, text in C4_OPTIONS[lang].items():
            assert options[code] == text, (dept, code)


def test_c4_foot_options_follow_the_leg_options(repo: PackRegistry) -> None:
    codes = [o.code for o in repo.pack("genel").items["pain_sites"].options]
    assert codes.index("sag_ayak") == codes.index("sol_bacak") + 1
    assert codes.index("sol_ayak") == codes.index("sag_ayak") + 1
    assert "ayak" not in codes  # the one-option variant was not chosen
    assert codes[-1] == "diger"


def test_c4_pain_sites_shape_is_unchanged(repo: PackRegistry) -> None:
    item = repo.pack("genel").items["pain_sites"]
    assert item.kind == "multi_choice" and item.tier == "T1" and item.module == "pain"
    assert not item.red_flag


def _specs(repo: PackRegistry, dept: str) -> list[dict[str, Any]]:
    pack = repo.pack(dept)
    return [
        {
            "item_id": i,
            "kind": it.kind,
            "red_flag": it.red_flag,
            "derived_from": it.derived_from,
            "options": [{"code": o.code} for o in it.options],
        }
        for i, it in pack.items.items()
    ]


@pytest.mark.parametrize(
    ("text", "sites"),
    [
        ("sag ayagim agriyor", ["sag_ayak"]),
        ("sol ayağım ağrıyo", ["sol_ayak"]),
        ("sag ayak agrisi", ["sag_ayak"]),
        ("belim ve sag ayagim agriyor", ["bel", "sag_ayak"]),
        ("sag bacagim agriyor", ["sag_bacak"]),
        # A foot with no side is no option: never guessed as one foot or the other.
        ("ayagim agriyor", None),
    ],
)
def test_c4_story_foot_with_its_side(repo: PackRegistry, text: str, sites: list[str] | None) -> None:
    got = {item: value for item, value, _, _ in cue_facts_from_narrative(text, _specs(repo, "ortopedi"))}
    assert got.get("pain_sites") == sites


def test_c4_foot_without_pain_word_is_no_site(repo: PackRegistry) -> None:
    """Numbness of the foot is not pain: it fills no pain site (A8, the numbness split, stays open)."""
    got = {
        item: value
        for item, value, _, _ in cue_facts_from_narrative("sag ayak uyusuyo", _specs(repo, "ortopedi"))
    }
    assert "pain_sites" not in got


def test_c4_end_check_edit_keeps_the_foot(repo: PackRegistry) -> None:
    sites = item_terms(repo.pack("genel"), "pain_sites")
    edit = read_choice_edit(sites, ["gogus"], "bel, sag bacak, sag ayak")
    assert edit.codes == ["gogus", "bel", "sag_bacak", "sag_ayak"]
    assert edit.unmatched == ()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("sağ ayak", [("sag_ayak", C)]),
        ("sol ayak ve sol kol", [("sol_kol", C), ("sol_ayak", C)]),
        # A possessive limb is read with the body-site table (live bug 2026-12-12), always checked.
        ("sag ayagim", [("sag_ayak", "needs_check")]),
    ],
)
def test_c4_reply_names_the_foot(repo: PackRegistry, text: str, expected: list[tuple[str, str]]) -> None:
    sites = item_terms(repo.pack("kardiyoloji"), "pain_sites")
    assert [(c.value, c.confidence) for c in understand(sites, text).candidates] == expected


def test_c4_a_foot_alone_is_never_a_confident_side(repo: PackRegistry) -> None:
    sites = item_terms(repo.pack("kardiyoloji"), "pain_sites")
    got = understand(sites, "ayak ve sol kol").candidates
    assert all(c.confidence == N for c in got)
    assert ("sol_kol", N) in [(c.value, c.confidence) for c in got]


# --------------------------------------------------------------------------- the record


def test_revision_8_is_recorded() -> None:
    signoff = (REPO_PACKS / "SIGNOFF.md").read_text(encoding="utf-8")
    row = next(line for line in signoff.splitlines() if line.startswith("| 8 |"))
    assert "docs/review/clinical-signoff-r4-2026-12-11.md" in row
    assert "`Vivax Teknoloji`, 2026-12-11, on the clinical owner's instruction" in row
    for built in ("B2", "C4", "A14"):
        assert built in row, built
    assert "D2 not adopted (unsafe)" in row
    assert "keep as today" in row
    assert re.search(r"\*\*Signed \(revision (8|9|1\d|2[0-589]|3[0-9]|4[01])\)\.\*\*", signoff)
    # Roles only: no person is named for revision 8.
    assert "ArioMoniri" not in row


def test_no_unsigned_values_remain(repo: PackRegistry) -> None:
    assert repo.unsigned_values() == []


def test_decision_tables_and_lexicon_changed_only_in_revision_9() -> None:
    """Revision 8 changed no decision table or lexicon. Revision 9 (2026-12-12) changed the kardiyoloji,
    noroloji and ortopedi tables and the medicine lexicon (P5); every other table keeps revision 7."""
    for path in sorted((ROOT / "content" / "decision").glob("*.yaml")):
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
        want = 9 if path.stem in {"kardiyoloji", "noroloji", "ortopedi"} else 7
        if path.stem in {"kardiyoloji", "dahiliye", "gastroenteroloji", "genel_cerrahi"}:
            want = 11  # pack revision 11 (ddx-depth C12): covers and implies; see test_signoff_r11
        if path.stem in {"dermatoloji", "ortopedi"}:
            want = 13  # pack revision 13 (sim review r12): skin and joint-swelling rows; test_signoff_r13
        if path.stem == "dermatoloji":
            want = 15  # pack revision 15 (2026-12-14): skin_appearance split; test_signoff_r15
        if path.stem in {"dahiliye", "kardiyoloji", "noroloji", "beyin_cerrahisi"}:
            want = 16  # pack revision 16 (2026-12-15): implies and deny cues; test_signoff_r16
        if path.stem in {"dahiliye", "kardiyoloji", "noroloji", "kadin_dogum", "ortopedi"}:
            want = 17  # pack revision 17 (2026-12-15): alert cues and implies; test_signoff_r17
        if path.stem in {"kardiyoloji", "ortopedi"}:
            want = 18  # pack revision 18 (2026-12-16): alert cues and yes codes; test_signoff_r18
        if path.stem in {"dahiliye", "ortopedi", "uroloji"}:
            want = 19  # pack revision 19 (2026-12-18): alert and stone cues, covers; test_signoff_r19
        if path.stem in {"kadin_dogum", "gogus_hastaliklari"}:
            want = 21  # pack revisions 20, 21 (2026-12-19): obstetric and reliever rows; test_signoff_r21
        if path.stem in {"dahiliye", "gogus_hastaliklari", "kadin_dogum", "uroloji"}:
            want = 22  # pack revision 22 (2026-12-19): SC2-SC4 and P1-P5 rows; test_signoff_r22
        if path.stem == "uroloji":
            want = 25  # pack revision 25 (2026-12-21): the pain-score cover removed; test_signoff_r25
        if path.stem in R33_TABLE_VERSIONS:
            want = 33  # pack revision 33 (decision 160): told-flag alert rows; test_signoff_r33
        if path.stem in R38_TABLE_VERSIONS:
            want = 38  # pack revision 38 (decision 201): the tears cue; test_signoff_r38
        if path.stem == "goz_hastaliklari":
            want = 39  # revisions 33 and 39 combined at integration (0.1.3); test_signoff_r39
        assert doc["signoff"]["revision"] == want, path.name
    lex = yaml.safe_load((ROOT / "content" / "lexicon" / "medicines_tr.yaml").read_text(encoding="utf-8"))
    assert lex["version"] == "1.1.0" and lex["signoff"]["revision"] == 14  # 13: "glukofen"; 14: ATC codes


def test_rows_open_in_revision_8_are_built_in_revision_9(repo: PackRegistry) -> None:
    """The rows left open in revision 8 were built in revision 9 (owner approval 2026-12-12), except those
    revision 9 leaves out: B21 is built as option aliases (no `photophobia` item) and A14 (b) is not built."""
    items = {i for d in repo.departments() for i in repo.pack(d.code).items}
    for item_id in (
        "cp_cold_sweat", "cp_breathless", "child_stiff_neck", "child_non_fading_rash", "rapid_breathing",
        "drowsy_confused", "saddle_anaesthesia", "weakness_progressive", "leg_numbness", "cp_crescendo",
        "aura_present", "cp_relief_rest", "smoking_years", "polyuria", "polydipsia", "family_history",
        "ear_pain", "child_vaccines", "headache_side", "severity_peak", "analgesic_days_month",
        "antipyretic_given", "hormonal_contraception",
    ):  # fmt: skip
        assert item_id in items, item_id
    for item_id in ("photophobia", "orthostatic_dizziness", "cp_sweat_breath"):
        assert item_id not in items, item_id


def test_proposal_decision_boxes_match_the_record() -> None:
    doc = (ROOT / "docs" / "review" / "clinical-signoff-r4-2026-12-11.md").read_text(encoding="utf-8")
    decisions: dict[str, str] = {}
    current = None
    for line in doc.splitlines():
        m = re.match(r"^#{3,4} ([A-Z]\d+[a-z]?)\. ", line)
        if m:
            current = m.group(1)
        d = re.match(r"^- \*\*Decision:\*\* (.*)$", line)
        if d and current:
            decisions[current] = d.group(1)
    assert len(decisions) == 65  # every row, the shared C3 question included
    assert "[ ]" not in "".join(decisions.values())
    for row in ("A14", "B2", "C4"):
        assert decisions[row] == "Approve (revision 8)", row
    for row in ("A15", "C2"):
        assert decisions[row].startswith("Keep as today"), row
    assert decisions["D2"].startswith("Not adopted, unsafe"), decisions["D2"]
    built_or_closed = {"A14", "B2", "C4", "A15", "C2", "D2"}
    for row, decision in decisions.items():
        if row not in built_or_closed:
            assert decision.startswith("Open: "), (row, decision)
            assert len(decision) > len("Open: ") + 10, row


@pytest.mark.parametrize(
    ("value", "quote", "supported"),
    [
        ("sag_ayak", "sağ ayağım ağrıyor", True),  # k softens to ğ before a vowel ending
        ("sag_ayak", "sag ayagim agriyo", True),
        ("sol_ayak", "sol ayağı ağrıyor", True),
        ("sag_ayak", "sağ ayak ağrıyor", True),
        ("sag_ayak", "sol ayağım ağrıyor", False),  # the side must match
        ("sag_ayak", "sağ bacağım ağrıyor", False),
    ],
)
def test_c4_model_lane_quote_supports_the_foot(
    repo: PackRegistry, value: str, quote: str, supported: bool
) -> None:
    """A story fact from the model lane is kept only when its quote supports the value (answer_support)."""
    from onvizit_protocols.answer_support import supports

    sites = item_terms(repo.pack("genel"), "pain_sites")
    assert (supports(sites, [value], quote, quote) is not None) == supported
