"""Staff-only RED handoff detail (sim review r10 M4): the patient's own clause behind a story red flag,
the episode's time, duration and course, and the side and body part. Deterministic, the patient's own
words only (never model text), never triage."""

from __future__ import annotations

from hypothesis import given
from hypothesis import strategies as st

from onvizit_protocols.red_detail import red_detail

TIA = "bu sabah sağ elim tutmadı, konuşamadım. 15 dakika sürdü sonra geçti"


def span(text: str, words: str) -> tuple[int, int]:
    start = text.index(words)
    return start, start + len(words)


def test_the_tia_story_gives_the_clause_the_episode_and_the_side() -> None:
    d = red_detail(TIA, [span(TIA, "sağ elim tutmadı")])
    assert d.quote == "bu sabah sağ elim tutmadı"
    assert d.episode == "bu sabah · 15 dakika sürdü · geçti"
    assert d.side == "sağ elim"


def test_a_speech_clause_quotes_its_own_clause_and_shares_the_episode() -> None:
    d = red_detail(TIA, [span(TIA, "konuşamadım")])
    assert d.quote == "konuşamadım"
    assert d.episode == "bu sabah · 15 dakika sürdü · geçti"
    # the side is read from the red-flag sentence when the clause itself names none
    assert d.side == "sağ elim"


def test_yesterday_and_a_left_leg() -> None:
    text = "dün akşam sol bacağım uyuştu, yarım saat sürdü. hala biraz var"
    d = red_detail(text, [span(text, "sol bacağım uyuştu")])
    assert d.quote == "dün akşam sol bacağım uyuştu"
    assert d.side == "sol bacağım"
    assert d.episode == "dün akşam · yarım saat sürdü · hala biraz var"


def test_time_ago_is_when_not_how_long() -> None:
    text = "2 saat önce yüzümün sağ tarafı kaydı"
    d = red_detail(text, [span(text, "yüzümün sağ tarafı kaydı")])
    assert d.episode == "2 saat önce"
    assert d.side == "sağ tarafı"


def test_an_unrelated_later_sentence_is_not_the_episode() -> None:
    text = "dışkım kömür gibi kapkaraydı. midem de 3 gündür yanıyor ama"
    d = red_detail(text, [span(text, "dışkım kömür gibi kapkaraydı")])
    assert d.quote == "dışkım kömür gibi kapkaraydı"
    # the next sentence names another symptom: its duration is not the red flag's
    assert d.episode is None
    assert d.side is None


def test_no_span_and_no_matcher_gives_nothing() -> None:
    d = red_detail(TIA, [])
    assert d.quote is None and d.episode is None and d.side is None


def test_a_clause_matcher_stands_in_for_spans() -> None:
    d = red_detail(TIA, [], lambda clause: "konuş" in clause)
    assert d.quote == "konuşamadım"
    assert d.episode == "bu sabah · 15 dakika sürdü · geçti"


def test_words_that_only_start_like_a_body_part_are_not_one() -> None:
    text = "sağ olsun kolay geçti, elbette sol"
    d = red_detail(text, [(0, len(text))])
    assert d.side is None


@given(st.text(max_size=200), st.lists(st.tuples(st.integers(-5, 210), st.integers(-5, 210)), max_size=3))
def test_never_raises_and_only_quotes_the_text(text: str, spans: list[tuple[int, int]]) -> None:
    d = red_detail(text, spans)
    for part in (d.quote, d.side):
        assert part is None or part in text or all(p.strip() in text for p in part.split(" … "))
    if d.episode is not None:
        assert all(p in text for p in d.episode.split(" · "))
