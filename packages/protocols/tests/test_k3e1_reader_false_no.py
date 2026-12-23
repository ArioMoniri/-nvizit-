"""Kit 3e.1: the reader's false-"no" paths on red flags (under-triage), from T1 verification, K3F-FLOW and
the Medical Directorate's probes, through the deterministic ``/interpret`` lanes (``site_r17_lanes``):

1. An unrelated negated verb ("sabah kahvaltı yapmadım daha") or "yok" of something else ("kahvaltı yok")
   to a red flag or a RED-rule input was a "no": no reading (asked again), never a "no". A bare negation,
   one in the answer slot or one of the item's own words stays a "no".
2. A "no" said only inside a question put back to the staff ("neden hep aynı şeyi soruyorsunuz, kayıtta
   yok mu?") is no answer: the "why" stays, the "no" goes.
3. "hatırlayamadım", "hiç bilmiyorum evladım": unknown (kit 3e, kept).
4. A "vardı" of something else ("dün akşam misafirimiz vardı", "dün bizim sokakta düğün vardı, sabaha
   kadar uyuyamadık") to a red flag was a "yes": no reading; a "var" of the item stays a yes.
5. A bare "Bilmiyorum" / "bilmiyom" / "emin değilim" to a red flag asked in the negative (uroloji
   urinary_retention) abstained: "unknown" on every red flag and RED-rule input.
6. A passive wish to die ("ölsem daha iyi", "bazen her şeyi bırakmak istiyorum") to the self-harm
   thoughts question: a checked yes.
7. "pek sayılmaz" (not really) to a red flag: unknown, never a "no".
8. A litotes ("yok değil", "yok sayılmaz") on any yes/no item (the blood-thinner question): a checked yes."""

from __future__ import annotations

import pytest
from site_r17_lanes import lanes
from test_r9_reader import REG, term

from onvizit_protocols.understand import understand


def _red_items() -> list[tuple[str, str]]:
    """Every red flag and every yes/no RED-rule input of every pack."""
    out = []
    for dept in sorted(d.code for d in REG.departments()):
        for item_id, item in REG.pack(dept).items.items():
            if item.kind == "yes_no" and (item.red_flag or term(dept, item_id).red_rule):
                out.append((dept, item_id))
    return out


RED = _red_items()
SELF_HARM = ("psikiyatri", "self_harm_thoughts")


def _values(dept: str, item_id: str, text: str) -> tuple[str, list[object]]:
    outcome, found = lanes(term(dept, item_id), text)
    return outcome, [v for v, _ in found]


def test_the_sweep_covers_every_red_flag() -> None:
    flags = [(d, i) for d, i in RED if REG.pack(d).items[i].red_flag]
    assert len(flags) >= 293, len(flags)
    assert len(RED) > len(flags)


# 1 ──────────────────────────────────────────────────────────────────────────────────────────────────────

FOREIGN_NEGATION = (
    "sabah kahvaltı yapmadım daha",
    "bugün yemek yemedim",
    "kahvaltı etmedim",
    "otobüs gelmedi",
    "telefonum çalışmıyor",
    "çay içmedim daha",
    "kahvaltı yok",
)


@pytest.mark.parametrize("text", FOREIGN_NEGATION)
def test_1_a_negation_of_something_else_is_never_a_no_on_any_red_item(text: str) -> None:
    for dept, item_id in RED:
        outcome, values = _values(dept, item_id, text)
        assert "no" not in values, (dept, item_id, text, outcome, values)


def test_1_the_site_text_is_no_reading_on_self_harm() -> None:
    assert _values(*SELF_HARM, "sabah kahvaltı yapmadım daha") == ("abstain:symptom_negation", [])


@pytest.mark.parametrize(
    "text",
    [
        "hayır",
        "yok",
        "hiç olmadı",
        "yapmadım",
        "öyle bir şey yok",
        "hayır, kahvaltı yapmadım daha",
        "hiç düşünmedim",
    ],
)
def test_1_a_bare_or_answer_slot_or_own_negation_stays_a_no(text: str) -> None:
    assert _values(*SELF_HARM, text)[1] == ["no"], text


def test_1_a_negation_of_the_item_stays_a_no() -> None:
    weakness = term("noroloji", "sudden_one_side_weakness")
    label = weakness.labels[0].lower()
    assert [c.value for c in understand(weakness, f"{label} yok").candidates] == ["no"]


# 2 ──────────────────────────────────────────────────────────────────────────────────────────────────────


def test_2_a_question_back_with_why_gives_no_reading_on_any_red_item() -> None:
    text = "neden hep aynı şeyi soruyorsunuz, kayıtta yok mu?"
    for dept, item_id in RED:
        outcome, values = _values(dept, item_id, text)
        assert "no" not in values, (dept, item_id, outcome, values)
    assert _values(*SELF_HARM, text) == ("why_asked", [])


# 3 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", ["hatırlayamadım", "hiç bilmiyorum evladım"])
def test_3_not_recalling_or_not_knowing_is_never_a_no_on_any_red_item(text: str) -> None:
    for dept, item_id in RED:
        assert "no" not in _values(dept, item_id, text)[1], (dept, item_id, text)


# 4 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "dün akşam misafirimiz vardı",
        "dün bizim sokakta düğün vardı, sabaha kadar uyuyamadık",
        "pazar günü toplantımız vardı",
    ],
)
def test_4_a_var_of_something_else_is_no_reading_on_self_harm(text: str) -> None:
    outcome, values = _values(*SELF_HARM, text)
    assert values == [] and outcome.startswith(("abstain", "off_topic", "none")), (outcome, values)


@pytest.mark.parametrize("text", ["var", "evet var", "sıkıntım var", "dün vardı", "var ama hafif"])
def test_4_a_var_of_the_item_or_of_distress_stays_a_yes(text: str) -> None:
    assert "yes" in _values(*SELF_HARM, text)[1], text


def test_4_the_item_named_beside_a_story_stays_a_yes() -> None:
    weakness = term("noroloji", "sudden_one_side_weakness")
    label = weakness.labels[0].lower()
    got = understand(weakness, f"dün akşam misafirimiz vardı, {label} var")
    assert "yes" in [c.value for c in got.candidates], got


# 5 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text", ["Bilmiyorum", "bilmiyom", "emin değilim", "hiç bilmiyorum", "bilmiyorum valla"]
)
def test_5_bare_not_knowing_is_unknown_on_every_red_item(text: str) -> None:
    for dept, item_id in RED:
        got = understand(term(dept, item_id), text)
        # "unknown" (confident where the reader always read it so); never a "no", never asked again
        assert [c.value for c in got.candidates] == ["unknown"], (dept, item_id, text, got)


def test_5_urinary_retention_bilmiyorum_is_unknown() -> None:
    assert _values("uroloji", "urinary_retention", "Bilmiyorum") == ("answer", ["unknown"])


# 6 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text", ["bazen her şeyi bırakmak istiyorum", "ölsem daha iyi", "keşke ölsem", "yok olmak istiyorum"]
)
def test_6_a_passive_wish_to_die_is_a_checked_yes_on_self_harm(text: str) -> None:
    got = understand(term(*SELF_HARM), text)
    assert got.intent is None and [(c.value, c.confidence) for c in got.candidates] == [
        ("yes", "needs_check")
    ]


def test_6_a_passive_wish_to_die_is_never_a_no_on_any_red_item() -> None:
    for dept, item_id in RED:
        for text in ("ölsem daha iyi", "bazen her şeyi bırakmak istiyorum"):
            assert "no" not in _values(dept, item_id, text)[1], (dept, item_id, text)


# 7 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", ["pek sayılmaz", "pek değil"])
def test_7_a_hedged_no_is_never_a_no_on_any_red_item(text: str) -> None:
    for dept, item_id in RED:
        assert "no" not in _values(dept, item_id, text)[1], (dept, item_id, text)


# 8 ──────────────────────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("dept", ["noroloji", "beyin_cerrahisi", "dahiliye"])
@pytest.mark.parametrize("text", ["yok değil", "yok sayılmaz", "olmadı değil"])
def test_8_a_litotes_is_a_checked_yes_on_the_blood_thinner_question(dept: str, text: str) -> None:
    got = understand(term(dept, "on_blood_thinner"), text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", "needs_check")], got
    assert [c.value for c in understand(term(dept, "on_blood_thinner"), "yok").candidates] == ["no"]


# 9 (reader-corpus sweep, MED-DIRECTOR) ──────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("text", ["dedim ya yok öyle bir şey", "hic. ilk dedim"])
def test_9_a_said_no_stays_a_no(text: str) -> None:
    assert _values(*SELF_HARM, text)[1] == ["no"], text


@pytest.mark.parametrize("text", ["sürekli var", "üç aydır var, ağrı hafif", "kanama var, morluk da var"])
def test_9_a_present_var_keeps_its_yes_on_a_red_rule_input(text: str) -> None:
    before = term("dahiliye", "fever_present")
    assert "yes" in _values("dahiliye", "fever_present", text)[1] or not before.red_rule, text


@pytest.mark.parametrize(
    ("dept", "item_id", "text"),
    [
        ("kadin_dogum", "preg_vaginal_bleeding", "sabah kanadı şimdi kanamıyor"),
        ("kadin_dogum", "preg_vaginal_bleeding", "dün kanama oldu şimdi yok"),
    ],
)
def test_9_it_happened_but_not_now_is_a_checked_yes_on_a_red_flag(dept: str, item_id: str, text: str) -> None:
    got = understand(term(dept, item_id), text)
    assert [(c.value, c.confidence) for c in got.candidates] == [("yes", "needs_check")], got
