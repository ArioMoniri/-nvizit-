"""Sim review round 11b (pack revision 11, rules-only path): the deterministic answer reader.

* C1: a number belongs to the unit word said with it ("bi iki aydır dedim ya, 6 7 hafta" to the cough
  weeks item was 2 weeks and dropped the signed ``y_long_cough``); a spoken range offers its upper end
  first.
* C2: a reply that starts with an explicit yes is never a "no"; "hiç olmamıştı" / "ilk defa" answer a
  "farklı mı / yeni mi" question yes.
* M5: a leading explicit no followed by clauses about something else is a checked no, not an abstention;
  the abstention stays when the item is affirmed for another time.
* M2: "kolestrol" reads as "kolesterol" in every reader.
* m2: an inferred "0" never comes before a number the patient said (reversed by sim review r12, M12:
  the now value first on a question about now).
* m5: "öyle bir ağrı değil", "bilmiyorum. yok galiba" (hedged), "sezaryen oldum".

Every quoted reply is the simulated patient's own, as typed, read against the real pack items.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from test_r9_reader import REG, TABLES, term
from test_r10_reader import _cues

from onvizit_protocols.answer_support import ItemTerms, interpret_answer, item_terms
from onvizit_protocols.normalise_tr import normalise_tr, respell_folded
from onvizit_protocols.understand import duration_groups, novelty_question, tokens, understand

N = "needs_check"
C = "confident"
PACKS = Path(__file__).resolve().parents[3] / "content" / "packs"


def read(item: ItemTerms, text: str) -> list[tuple[object, str]]:
    return [(c.value, c.confidence) for c in understand(item, text).candidates]


def values(item: ItemTerms, text: str) -> list[object]:
    return [c.value for c in understand(item, text).candidates]


COUGH_WEEKS = term("gogus_hastaliklari", "cough_weeks")
FEVER_DAYS = term("dahiliye", "fever_days")
SEVERITY = term("kardiyoloji", "severity")
PATTERN = term("beyin_cerrahisi", "ha_pattern_change")
CRESCENDO = term("kardiyoloji", "cp_crescendo")
PAIN_NOW = term("genel", "pain_present")
CHEST = term("kardiyoloji", "chest_pain_present")
BREATHLESS = term("kardiyoloji", "cp_breathless")
BREATHLESS_REST = term("gogus_hastaliklari", "breathless_at_rest")
REST_20 = term("kardiyoloji", "cp_rest_20min")
SUDDEN_ABDOMEN = term("dahiliye", "abd_sudden_severe")
ABD_FAINT = term("dahiliye", "abd_faint")
DKA_VOMITING = term("dahiliye", "dka_vomiting")
WEAKNESS = term("noroloji", "sudden_one_side_weakness")
CHOLESTEROL = term("dahiliye", "high_cholesterol")
SURGERY = term("dahiliye", "previous_surgery")
ONSET_AMOUNT = ItemTerms("onset_amount", "number", unit="gun", min=1, max=100)


# --------------------------------------------------------------------------- C1 numbers and units


@pytest.mark.parametrize("text", ["bi iki aydir dedim ya, 6 7 hafta", "bi iki aydir, 6 7 hafta"])  # P6
def test_c1_the_number_of_the_items_own_unit_wins(text: str) -> None:
    got = read(COUGH_WEEKS, text)
    assert got == [(7, N), (6, N)], text
    assert 2 not in values(COUGH_WEEKS, text) and 1 not in values(COUGH_WEEKS, text)
    assert got[0][0] >= 3  # the signed y_long_cough (cough_weeks gte 3) fires on what is proposed


def test_c1_another_unit_is_converted_into_the_items_unit() -> None:
    assert read(COUGH_WEEKS, "2 ay") == [(8, N)]
    assert read(COUGH_WEEKS, "bir yıl") == [(52, N)]
    assert read(FEVER_DAYS, "36 saattir") == [(1.5, N)]
    assert read(FEVER_DAYS, "3 saattir") == []  # never "3 days"


def test_c1_a_range_in_another_unit_keeps_both_ends_upper_first_and_the_hedge() -> None:
    got = understand(COUGH_WEEKS, "4 5 ay olur heralde").candidates
    assert [(c.value, c.confidence) for c in got] == [(20, N), (16, N)]
    assert all(c.hedged for c in got)
    assert values(ONSET_AMOUNT, "4 5 ay olur heralde") == [5, 4]


@pytest.mark.parametrize(
    ("item", "text", "expected"),
    [
        (COUGH_WEEKS, "6 7 hafta", [7, 6]),
        (COUGH_WEEKS, "3-4 haftadır", [4, 3]),
        (SEVERITY, "7 8", [8, 7]),  # y_high_severity reads gte 8
        (SEVERITY, "yedi sekiz", [8, 7]),
        (FEVER_DAYS, "2 3 gündür", [3, 2]),
    ],
)
def test_c1_a_spoken_range_offers_its_upper_end_first(item: ItemTerms, text: str, expected: list) -> None:
    got = read(item, text)
    assert [v for v, _ in got] == expected and {c for _, c in got} == {N}, text


def test_c1_one_number_in_its_own_unit_is_unchanged() -> None:
    assert read(COUGH_WEEKS, "3 haftadir") == [(3, C)]
    assert read(COUGH_WEEKS, "bi ay oldu galiba") == [(4, N)]  # r10 m7


def test_c1_duration_groups_keep_each_unit() -> None:
    got = duration_groups("bir iki aydır dedim ya, 6 7 hafta")
    assert [(g.unit, g.amount, g.amount_high) for g in got] == [("month", 1, 2), ("week", 6, 7)]
    assert [(g.unit, g.amount) for g in duration_groups("bi iki aydir, 6 7 hafta")] == [
        ("month", 2),
        ("week", 6),
    ]


def test_c1_the_keyword_reader_drops_a_number_bound_to_another_unit() -> None:
    assert [c.value for c in interpret_answer(COUGH_WEEKS, "bi iki aydir dedim ya, 6 7 hafta")] == [6, 7]
    assert interpret_answer(COUGH_WEEKS, "2 ay") == []
    assert [c.value for c in interpret_answer(COUGH_WEEKS, "5 hafta")] == [5]


# --------------------------------------------------------------------------- C2 yes + novelty


@pytest.mark.parametrize(
    "text",
    [
        "evet boyle hic olmamisti",  # P7, as typed
        "evet böyle hiç olmamıştı",
        "ilk defa böyle",
        "ilk kez oluyor",
        "daha önce hiç böyle olmadı",
        "böyle ağrımamıştı hiç",
    ],
)
def test_c2_never_like_this_before_is_a_yes_to_the_novelty_question(text: str) -> None:
    assert read(PATTERN, text) == [("yes", N)], text


@pytest.mark.parametrize("text", ["hayır hep böyle olur", "hayir hep boyle", "yok her zaman böyle"])
def test_c2_always_like_this_is_a_no(text: str) -> None:
    assert read(PATTERN, text) == [("no", N)], text


@pytest.mark.parametrize("text", ["hayır, hiç böyle olmamıştı", "yok ilk defa değil, hep böyle"])
def test_c2_contradictory_or_denied_novelty_is_never_a_yes(text: str) -> None:
    assert "yes" not in values(PATTERN, text), text


def test_c2_the_novelty_question_is_read_from_the_wording() -> None:
    novel = set()
    for dept in ("beyin_cerrahisi", "noroloji", "kardiyoloji", "dahiliye", "ortopedi", "pediatri"):
        pack = REG.pack(dept)
        novel |= {i for i in pack.items if novelty_question(item_terms(pack, i))}
    assert novel == {"ha_pattern_change"}  # "yeni bir sorun başladı mı?" asks about an event, not novelty


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (PATTERN, "evet boyle hic olmamisti"),
        (PATTERN, "evet hep böyle"),
        (CHEST, "evet yok"),
        (WEAKNESS, "evet hiç olmadı"),
        (SURGERY, "evet olmadı"),
        (DKA_VOMITING, "evet kusmadım"),
    ],
)
def test_c2_a_reply_that_starts_with_yes_is_never_a_no(item: ItemTerms, text: str) -> None:
    u = understand(item, text)
    assert "no" not in [c.value for c in u.candidates], text
    if not u.candidates:
        assert u.abstain is not None, text  # the keyword reader never gets to say "no"
    assert "no" not in [c.value for c in interpret_answer(item, text)], text


# --------------------------------------------------------------------------- M5 clear negatives


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CRESCENDO, "yok, ayni gibi"),  # P1
        (BREATHLESS_REST, "yok su an oturunca iyiyim, gece oluyo daha cok"),  # P6
        (SUDDEN_ABDOMEN, "yok yok, yavas yavas…"),  # P8
        (SUDDEN_ABDOMEN, "yok yok, yavas yavas"),
        (ABD_FAINT, "bayilmak yok. sadece yorgun"),  # P8
        (DKA_VOMITING, "kusmak yok. biraz mide bulanti bazen"),  # P8
        (DKA_VOMITING, "simdi sordun, kusmadim dedim"),  # P8
    ],
)
def test_m5_a_leading_no_then_something_else_is_a_checked_no(item: ItemTerms, text: str) -> None:
    u = understand(item, text)
    assert read(item, text) == [("no", N)] and u.abstain is None, text


def test_m5_the_item_affirmed_for_another_time_on_a_now_item_still_abstains() -> None:
    text = "simdi yok, merdivende oluyi dedim"  # P1
    assert understand(PAIN_NOW, text).abstain == "episodic"
    assert "no" not in values(CHEST, text)  # "Şu anda olmasa bile": never a no


@pytest.mark.parametrize(
    ("item", "text"),
    [
        (CHEST, "yok, bazen oluyor"),
        (CHEST, "yok ama yokuşta ağırlaşıyor"),
        (CHEST, "şimdi yok, merdiven çıkınca sıkışıyor"),
        (BREATHLESS, "yok pek. merdivende biraz soluk soluga kaliyrum o kadar"),  # r10-01
        (REST_20, "yok, durunca da gecmez, merdivende"),  # a denied relief is the flag's finding
        (WEAKNESS, "hayır, şimdi yok"),  # past event (R2-M6)
        (WEAKNESS, "yok, ama elim tutmadı bi ara"),
        (BREATHLESS_REST, "yok, gece oturunca da oluyor"),
        (CRESCENDO, "yok, eskisinden daha sık geliyor"),
        (SUDDEN_ABDOMEN, "yok yok, birden başladı"),
    ],
)
def test_m5_a_real_yes_for_another_time_is_never_a_no(item: ItemTerms, text: str) -> None:
    assert "no" not in values(item, text), text


def test_m5_not_fine_is_never_a_no() -> None:
    assert "no" not in values(term("dahiliye", "rapid_breathing"), "nefes normal değil")


# --------------------------------------------------------------------------- M2 kolestrol


@pytest.mark.parametrize(
    ("word", "expected"),
    [
        ("kolestrol", "kolesterol"),
        ("kolestrolum", "kolesterolum"),
        ("kolestirol", "kolesterol"),
        ("kolesterol", "kolesterol"),
        ("kolon", "kolon"),
    ],
)
def test_m2_the_misspelt_stem_is_respelt(word: str, expected: str) -> None:
    assert respell_folded(word) == expected


def test_m2_every_reader_sees_the_standard_stem() -> None:
    assert tokens("kolestrol yuksek") == ["kolesterol", "yuksek"]
    assert tokens("Kölesterol") == ["kolesterol"]
    assert normalise_tr("kolestrol yuksek") == "kolesterol yüksek"
    assert normalise_tr("kölesterol") == "kolesterol"
    assert normalise_tr("kolestrol ilaci ator") == "kolesterol ilacı ator"


@pytest.mark.parametrize(
    "text", ["kolestrol yuksek", "tansiyon, bi de kolestrol yuksek", "kolestrolum var"]
)  # P1
def test_m2_the_cholesterol_question_reads_the_misspelling(text: str) -> None:
    assert read(CHOLESTEROL, text) == [("yes", N)], text


@pytest.mark.parametrize("text", ["kolestrol yüksek değil", "kolesterol yok", "babamın kolestrolu yüksek"])
def test_m2_a_denied_or_someone_elses_cholesterol_is_never_a_yes(text: str) -> None:
    assert "yes" not in values(CHOLESTEROL, text), text


def test_m2_the_story_fill_sees_the_misspelling() -> None:
    assert _cues("kolestrolum var").get("chronic_illness") == "yes"


# --------------------------------------------------------------------------- m2 now and peak


# Sim review r12 (M12) reverses the order of the first two cases: the severity question asks about now
# ("Şikâyetiniz şu anda …") and "şimdi bir şey yok" says it, so the 0 comes first; every number the patient
# said stays a candidate, all checked, and the peak is kept with a confirmed 0 (``peak_from_reply``).
@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("simdi bisey yok, merdivende 6 7 olur", [0, 7, 6]),  # P1, as typed
        ("şimdi bir şey yok, ağrı tutunca 7", [0, 7]),
        ("şimdi bir şey yok", [0]),
        ("şu an 4 diyim ama ağrı tuttuğu zaman 8 9 oluyo", [4, 9, 8]),  # a said "now" stays first
    ],
)
def test_m2_an_inferred_zero_never_comes_before_a_said_number(text: str, expected: list) -> None:
    got = read(SEVERITY, text)
    assert [v for v, _ in got] == expected and {c for _, c in got} == {N}, text


# --------------------------------------------------------------------------- m5 smaller gaps


@pytest.mark.parametrize("item", [CHEST, PAIN_NOW])
def test_m5_yok_then_not_such_a_pain_is_a_no(item: ItemTerms) -> None:
    assert read(item, "yok bilmeyrum, oyle bi agri degil") == [("no", N)]


def test_m5_a_hedged_no_stays_checked_and_says_so() -> None:
    got = understand(SURGERY, "bilmiyorum. yok galiba").candidates
    assert [(c.value, c.confidence, c.hedged) for c in got] == [("no", N, True)]
    plain = understand(SURGERY, "yok").candidates
    assert [(c.value, c.hedged) for c in plain] == [("no", False)]


@pytest.mark.parametrize(
    "text", ["sezaryen oldum bi kere", "sezeryan oldum", "fıtık ameliyatı oldum", "bademciklerimi aldırdım"]
)
def test_m5_a_procedure_named_is_a_yes_to_previous_surgery(text: str) -> None:
    assert read(SURGERY, text) == [("yes", N)], text


@pytest.mark.parametrize(
    "text", ["fıtığım var ama ameliyat olmadım", "annem sezaryen oldu", "sezaryen olmadım"]
)
def test_m5_a_condition_or_someone_elses_operation_is_never_a_yes(text: str) -> None:
    assert "yes" not in values(SURGERY, text), text


def test_tables_are_loaded() -> None:
    assert TABLES  # the red flags above are read with their department table's cues
